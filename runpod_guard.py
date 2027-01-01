#!/usr/bin/env python3
"""RunPod SRE Watchdog (Arcade Babysitter) & Spend Ledger (Piggy Bank)."""
import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import net_session

EAT = timezone(timedelta(hours=3))
SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_LEDGER = Path.home() / "studio" / "research" / "runpod_spend_ledger.jsonl"
API_BASE = "https://api.runpod.io/v2"

GPU_HOURLY_RATES = {
    "NVIDIA L4": 0.44,
    "NVIDIA GeForce RTX 4090": 0.59,
    "NVIDIA RTX A4000": 0.25,
    "NVIDIA RTX A5000": 0.36,
    "NVIDIA RTX A6000": 0.79,
    "NVIDIA A40": 0.69,
    "NVIDIA L40S": 1.14,
    "NVIDIA A100 80GB PCIe": 1.64,
}
DEFAULT_HOURLY_RATE = 0.50


def now_eat():
    return datetime.now(EAT)


def _parse_eat(raw_ts):
    ts = datetime.fromisoformat(raw_ts)
    return ts.replace(tzinfo=EAT) if ts.tzinfo is None else ts


def lookup_hourly_rate(gpu_name, override=None):
    if override is not None:
        return max(0.0, float(override))
    low = str(gpu_name or "").lower()
    for name, rate in GPU_HOURLY_RATES.items():
        if low and (name.lower() in low or low in name.lower()):
            return rate
    return DEFAULT_HOURLY_RATE


def estimate_cost_usd(duration_sec, gpu_name=None, hourly_rate=None):
    rate = lookup_hourly_rate(gpu_name, override=hourly_rate)
    return round((max(0.0, float(duration_sec)) / 3600.0) * rate, 4)


def load_api_key(env_path=None):
    key = os.environ.get("RUNPOD_API_KEY", "").strip()
    if key:
        return key
    paths = [env_path] if env_path else [
        SCRIPT_DIR / ".env",
        Path.home() / ".config/studio/runpod.env",
        Path.home() / ".config/studio/.env",
    ]
    for cand in paths:
        p = Path(cand).expanduser()
        if not p.is_file():
            continue
        for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
            s = line.strip().removeprefix("export ").strip()
            if s.startswith("RUNPOD_API_KEY="):
                val = s.split("=", 1)[1].strip().strip("\"'")
                if val:
                    return val
    return ""


def append_ledger(
    pod_id, gpu_name, job_name, duration_sec, status="completed",
    hourly_rate=None, notes="", ledger_path=DEFAULT_LEDGER,
):
    path = Path(ledger_path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    rate = lookup_hourly_rate(gpu_name, override=hourly_rate)
    rec = {
        "at": now_eat().isoformat(timespec="seconds"),
        "pod_id": str(pod_id or "unknown"),
        "gpu": str(gpu_name or "unknown"),
        "job": str(job_name or "unspecified"),
        "duration_min": round(max(0.0, float(duration_sec)) / 60.0, 2),
        "rate_usd_hr": rate,
        "est_cost_usd": estimate_cost_usd(duration_sec, gpu_name=gpu_name, hourly_rate=rate),
        "status": status,
        "notes": str(notes or "")[:160],
    }
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, sort_keys=True) + "\n")
        f.flush()
        os.fsync(f.fileno())
    return rec


def load_ledger(ledger_path=DEFAULT_LEDGER, days=30):
    path = Path(ledger_path).expanduser()
    if not path.is_file():
        return []
    cutoff = now_eat() - timedelta(days=days) if days else None
    out = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw.strip():
            continue
        try:
            rec = json.loads(raw)
            if cutoff and rec.get("at") and _parse_eat(rec["at"]) < cutoff:
                continue
            out.append(rec)
        except Exception:
            continue
    return out


def summarize_spend(records, daily_warn_usd=5.0, single_warn_usd=2.0):
    total_usd = round(sum(float(r.get("est_cost_usd", 0.0)) for r in records), 4)
    total_min = round(sum(float(r.get("duration_min", 0.0)) for r in records), 2)
    killed = sum(1 for r in records if r.get("status") == "watchdog_killed")
    day_cut, last_24h, alerts = now_eat() - timedelta(hours=24), 0.0, []
    for r in records:
        c = float(r.get("est_cost_usd", 0.0))
        if c >= single_warn_usd:
            alerts.append(f"High-cost run: {r.get('job')} (${c:.2f})")
        try:
            if _parse_eat(r["at"]) >= day_cut:
                last_24h += c
        except Exception:
            pass
    if last_24h >= daily_warn_usd:
        alerts.append(f"24h spend ${last_24h:.2f} >= ${daily_warn_usd:.2f} threshold")
    return {
        "runs": len(records), "total_min": total_min, "total_usd": total_usd,
        "last_24h_usd": round(last_24h, 4), "watchdog_killed": killed, "alerts": alerts,
    }


def _pod_uptime_min(pod, now_utc=None):
    for src in (pod, pod.get("runtime") or {}):
        for k in ("uptimeInSeconds", "uptimeSeconds"):
            if isinstance(src.get(k), (int, float)):
                return float(src[k]) / 60.0
    ts = pod.get("lastStartedAt") or pod.get("startedAt") or pod.get("createdAt")
    if ts:
        try:
            started = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
            ref = now_utc or datetime.now(timezone.utc)
            return max(0.0, (ref - started).total_seconds() / 60.0)
        except Exception:
            pass
    return 0.0


def _pod_gpu_name(pod):
    gpu_obj = pod.get("gpu") if isinstance(pod.get("gpu"), dict) else {}
    mach = pod.get("machine") if isinstance(pod.get("machine"), dict) else {}
    return (
        gpu_obj.get("displayName") or gpu_obj.get("type") or gpu_obj.get("id")
        or mach.get("gpuDisplayName") or pod.get("gpuTypeId") or "unknown"
    )


def _extract_pods(raw):
    if isinstance(raw, list):
        return raw
    if isinstance(raw, dict):
        for k in ("pods", "data", "items"):
            if isinstance(raw.get(k), list):
                return raw[k]
    return []


def sweep_pods(api_key, max_mins=45.0, enforce=False, session=None, ledger_path=DEFAULT_LEDGER):
    if not api_key:
        raise ValueError("RUNPOD_API_KEY not found in env or .env")
    sess = session or net_session.make_studio_session(quiet=True)
    hdrs = {"Authorization": f"Bearer {api_key}", "User-Agent": "creator-studio-guard/2.0"}
    resp = net_session.request_with_retry(sess, "GET", f"{API_BASE}/pods", headers=hdrs, deadline=20)
    if net_session.classify_http_status(resp.status_code) != "ok":
        raise RuntimeError(f"RunPod API error HTTP {resp.status_code}: {resp.text[:160]}")
    pods = _extract_pods(resp.json())
    report = {"checked": 0, "over_limit": [], "terminated": [], "dry_run": not enforce}
    for pod in pods:
        if str(pod.get("status") or pod.get("desiredStatus") or "").upper() != "RUNNING":
            continue
        report["checked"] += 1
        pid, name = pod.get("id", "unknown"), pod.get("name", pod.get("id", "unknown"))
        gpu, mins = _pod_gpu_name(pod), round(_pod_uptime_min(pod), 2)
        if mins >= float(max_mins):
            report["over_limit"].append({"id": pid, "name": name, "gpu": gpu, "uptime_min": mins})
            if enforce:
                dresp = net_session.request_with_retry(sess, "DELETE", f"{API_BASE}/pods/{pid}", headers=hdrs, deadline=20)
                if net_session.classify_http_status(dresp.status_code) == "ok":
                    report["terminated"].append(pid)
                    append_ledger(pid, gpu, name, mins * 60.0, status="watchdog_killed",
                                  notes=f"Exceeded {max_mins}m cap", ledger_path=ledger_path)
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description="RunPod SRE Watchdog & Spend Ledger")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_sw = sub.add_parser("sweep", help="Inspect running pods; terminate if --enforce")
    p_sw.add_argument("--max-mins", type=float, default=45.0)
    p_sw.add_argument("--enforce", action="store_true")
    p_lg = sub.add_parser("log", help="Record a RunPod job in spend ledger")
    p_lg.add_argument("--pod-id", required=True)
    p_lg.add_argument("--gpu", default="NVIDIA L4")
    p_lg.add_argument("--job", required=True)
    p_lg.add_argument("--mins", type=float, required=True)
    p_lg.add_argument("--status", default="completed")
    p_lg.add_argument("--rate", type=float, default=None)
    p_lg.add_argument("--notes", default="")
    p_rp = sub.add_parser("report", help="Show RunPod spend summary")
    p_rp.add_argument("--days", type=int, default=30)
    args = ap.parse_args(argv)
    if args.cmd == "log":
        rec = append_ledger(args.pod_id, args.gpu, args.job, args.mins * 60.0, args.status, args.rate, args.notes)
        print(f"[LEDGER] {rec['job']} ({rec['gpu']}): {rec['duration_min']}m -> ${rec['est_cost_usd']:.4f}")
    elif args.cmd == "report":
        s = summarize_spend(load_ledger(days=args.days))
        print(f"=== RUNPOD SPEND ({args.days}d) ===")
        print(f"Runs: {s['runs']} | GPU mins: {s['total_min']} | Est USD: ${s['total_usd']:.2f} | 24h: ${s['last_24h_usd']:.2f} | Watchdog kills: {s['watchdog_killed']}")
        for a in s["alerts"]:
            print(f"  [ALERT] {a}")
    elif args.cmd == "sweep":
        rep = sweep_pods(load_api_key(), max_mins=args.max_mins, enforce=args.enforce)
        mode = "ENFORCE" if args.enforce else "DRY-RUN"
        print(f"[GUARD:{mode}] Running: {rep['checked']} | Over {args.max_mins}m: {len(rep['over_limit'])} | Killed: {len(rep['terminated'])}")
        for o in rep["over_limit"]:
            print(f"  -> {o['id']} ({o['name']} / {o['gpu']}): {o['uptime_min']}m")


if __name__ == "__main__":
    main()
