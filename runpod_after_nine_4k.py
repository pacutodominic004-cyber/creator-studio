#!/usr/bin/env python3
import base64, json, os, re, signal, subprocess, sys, time, urllib.error, urllib.request

PODS_URL = "https://api.runpod.io/v2/pods"
TMP = os.path.expanduser("~/studio/tmp")
RCLONE_CONF = os.path.expanduser("~/.config/rclone/rclone.conf")
os.makedirs(TMP, exist_ok=True)

def find_api_key():
    if os.environ.get("RUNPOD_API_KEY"):
        return os.environ["RUNPOD_API_KEY"].strip()
    paths = [
        "~/studio/.env", "~/.env", "~/.bashrc", "~/.profile",
        "~/studio/scripts/runpod_runner.sh", "~/.config/runpod/config.toml",
    ]
    for p in paths:
        fp = os.path.expanduser(p)
        if os.path.isfile(fp):
            txt = open(fp, encoding="utf-8", errors="ignore").read()
            m = re.search(r'(?:RUNPOD_API_KEY|apikey)\s*=\s*["\']?([A-Za-z0-9_\-]{20,})["\']?', txt)
            if m:
                return m.group(1).strip()
    raise SystemExit("RUNPOD_API_KEY not found. Run: export RUNPOD_API_KEY='your_key' and retry.")

def find_pytorch_image():
    rp = os.path.expanduser("~/studio/scripts/runpod_runner.sh")
    if os.path.isfile(rp):
        m = re.search(r'runpod/pytorch:[A-Za-z0-9._\-]+', open(rp, encoding="utf-8", errors="ignore").read())
        if m:
            return m.group(0)
    return "runpod/pytorch:2.4.0-py3.11-cuda12.4.1-devel-ubuntu22.04"

def api(method, url, key, body=None, retries=5):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    for attempt in range(1, retries + 1):
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "User-Agent": "AfterNineStudio/2.0",
        })
        try:
            with urllib.request.urlopen(req, timeout=45) as r:
                raw = r.read().decode("utf-8").strip()
                return r.status, (json.loads(raw) if raw else {})
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", errors="ignore")
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            if attempt == retries:
                raise
            print(f"  [net retry {attempt}/{retries}] {e}...", flush=True)
            time.sleep(3)

def terminate_pod(pod_id, key):
    if not pod_id:
        return
    code, resp = api("DELETE", f"{PODS_URL}/{pod_id}", key)
    if code in (200, 202, 204, 404):
        print(f"[TERMUX] Pod {pod_id} terminated cleanly (HTTP {code}).", flush=True)
    else:
        print(f"[WARN] Terminate returned HTTP {code}: {resp} — run 'rkill'!", flush=True)

def main():
    assert os.path.isfile(RCLONE_CONF), f"Missing {RCLONE_CONF}"
    key = find_api_key()
    image = find_pytorch_image()
    b64_rc = base64.b64encode(open(RCLONE_CONF, "rb").read()).decode("ascii")
    job_id = "an4k_" + time.strftime("%Y%m%d_%H%M%S", time.gmtime())

    # Reset remote status & log markers on Drive
    st_loc = os.path.join(TMP, ".an4k_runpod_status.json")
    lg_loc = os.path.join(TMP, ".an4k_runpod.log")
    open(st_loc, "w").write(json.dumps({"job_id": job_id, "done": False}))
    open(lg_loc, "w").write("")
    subprocess.run(["rclone", "copyto", st_loc, "gdrive:Studio/inbox/.an4k_runpod_status.json", "--retries", "5"], check=True)
    subprocess.run(["rclone", "copyto", lg_loc, "gdrive:Studio/inbox/.an4k_runpod.log", "--retries", "5"], check=True)

    # Self-contained pod script with live Drive log sync + v2 self-termination
    boot_script = r'''LOG=/tmp/an4k.log
STATUS=/tmp/an4k_status.json
echo "$RCLONE_CONF_B64" | base64 -d > /tmp/rclone.conf
RC="rclone --config /tmp/rclone.conf"
finish() {
  EC=$?
  echo "=== POD EXIT CODE: $EC ($(date -u +%H:%M:%SZ)) ===" >> "$LOG"
  if command -v rclone >/dev/null 2>&1; then
    $RC copyto "$LOG" gdrive:Studio/inbox/.an4k_runpod.log --retries 3 >/dev/null 2>&1 || true
    printf '{"job_id":"%s","exit_code":%d,"done":true}\n' "$JOB_ID" "$EC" > "$STATUS"
    $RC copyto "$STATUS" gdrive:Studio/inbox/.an4k_runpod_status.json --retries 3 >/dev/null 2>&1 || true
  fi
  sleep 2
  if [ -n "${RUNPOD_POD_ID:-}" ] && [ -n "${RUNPOD_API_KEY:-}" ]; then
    curl -sS -X DELETE -H "Authorization: Bearer $RUNPOD_API_KEY" "https://api.runpod.io/v2/pods/$RUNPOD_POD_ID" >/dev/null 2>&1 || true
  fi
}
trap finish EXIT
{
  echo "=== BOOTING RUNPOD 4K WORKER ($JOB_ID) ==="
  export DEBIAN_FRONTEND=noninteractive
  apt-get -qq update && apt-get -qq install -y ffmpeg rclone curl && python3 -m pip install -q pillow || exit 1
  $RC copyto gdrive:Studio/scripts/after_nine_cloud_4k_worker.py /tmp/w.py --retries 5 || exit 1
  ( while true; do sleep 15; $RC copyto "$LOG" gdrive:Studio/inbox/.an4k_runpod.log >/dev/null 2>&1 || true; done ) &
  MON_PID=$!
  timeout 2700 python3 -u /tmp/w.py /tmp/rclone.conf
  EC=$?
  kill "$MON_PID" 2>/dev/null || true
  exit $EC
} > "$LOG" 2>&1
'''

    # Cheapest NVENC-capable GPUs (skips A100/H100 which lack NVENC hardware)
    nvenc_gpus = [
        "NVIDIA RTX A4000",
        "NVIDIA RTX 2000 Ada Generation",
        "NVIDIA RTX 4000 Ada Generation",
        "NVIDIA GeForce RTX 3090",
        "NVIDIA L4",
        "NVIDIA RTX A4500",
        "NVIDIA RTX A5000",
        "NVIDIA GeForce RTX 4090",
    ]

    pod_id = None
    print("=== Deploying NVENC GPU Pod via RunPod API v2 (65 GB scratch disk)... ===", flush=True)
    for cloud in ("COMMUNITY", "SECURE"):
        for gpu_id in nvenc_gpus:
            payload = {
                "name": f"after-nine-4k-{job_id[-6:]}",
                "image": image,
                "cloud": cloud,
                "gpu": {"id": gpu_id, "count": 1},
                "disk": 65,
                "entrypoint": ["/bin/bash", "-c"],
                "cmd": [boot_script],
                "restarts": {"policy": "NEVER", "terminateOnExit": True},
                "env": {
                    "NVIDIA_DRIVER_CAPABILITIES": "all",
                    "RCLONE_CONF_B64": b64_rc,
                    "JOB_ID": job_id,
                    "RUNPOD_API_KEY": key,
                },
            }
            code, resp = api("POST", PODS_URL, key, payload)
            if code in (200, 201) and isinstance(resp, dict) and resp.get("id"):
                pod_id = resp["id"]
                rate = resp.get("costPerHr") or resp.get("pricePerHr") or "?"
                print(f"POD LIVE -> ID: {pod_id} | Cloud: {cloud} | GPU: {gpu_id} | Rate: ${rate}/hr", flush=True)
                print("(Triple auto-termination armed: v2 terminateOnExit + pod EXIT + Termux CTRL+C)", flush=True)
                break
            short_err = str(resp).replace("\n", " ")[:140]
            print(f"  skip {cloud:9s} | {gpu_id} -> HTTP {code}: {short_err}", flush=True)
            if code in (401, 403):
                raise SystemExit("API key rejected (401/403). Check RUNPOD_API_KEY permissions.")
        if pod_id:
            break

    if not pod_id:
        raise SystemExit("No NVENC GPU pod could be placed. Check RunPod balance or error lines above.")

    def on_sig(signum, frame):
        print("\nInterrupted — terminating pod immediately...", flush=True)
        terminate_pod(pod_id, key)
        sys.exit(130)
    signal.signal(signal.SIGINT, on_sig)
    signal.signal(signal.SIGTERM, on_sig)

    printed_lines = 0
    try:
        while True:
            time.sleep(15)
            subprocess.run(["rclone", "copyto", "gdrive:Studio/inbox/.an4k_runpod.log", lg_loc],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if os.path.isfile(lg_loc):
                lines = open(lg_loc, encoding="utf-8", errors="ignore").read().splitlines()
                if len(lines) > printed_lines:
                    for ln in lines[printed_lines:]:
                        print(f"[POD] {ln}", flush=True)
                    printed_lines = len(lines)

            subprocess.run(["rclone", "copyto", "gdrive:Studio/inbox/.an4k_runpod_status.json", st_loc],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if os.path.isfile(st_loc):
                try:
                    st = json.load(open(st_loc))
                except Exception:
                    st = {}
                if st.get("job_id") == job_id and st.get("done"):
                    print(f"\n=== POD FINISHED (exit_code={st.get('exit_code')}) ===", flush=True)
                    break

            try:
                code, info = api("GET", f"{PODS_URL}/{pod_id}", key)
                st_val = str(info.get("status", "")).upper() if isinstance(info, dict) else ""
                if code == 404 or st_val in ("TERMINATED", "EXITED"):
                    print(f"\n=== Pod ended ({st_val or '404'}) — verifying Google Drive output ===", flush=True)
                    break
            except Exception as e:
                print(f"[TERMUX] Transient 4G poll hiccup ({e}) — pod still running safely...", flush=True)
    finally:
        terminate_pod(pod_id, key)

    print("\n=== FINAL 4K GOOGLE DRIVE VERIFICATION ===", flush=True)
    raw = subprocess.check_output(["rclone", "lsjson", "gdrive:Studio/exports/After_Nine_2160p/"], text=True)
    fs = sorted(json.loads(raw), key=lambda x: x["Name"])
    singles = sum(f["Size"] for f in fs if f["Name"].endswith("_FINAL.mp4"))
    mix = next((f["Size"] for f in fs if f["Name"].startswith("After_Nine_NonStop")), 0)
    for f in fs:
        print("  %7.1f MB | %s" % (f["Size"] / 1048576.0, f["Name"]))
    print("\nFILES: %d / 14 | 12 SINGLES: %.2f GB | MIX #13: %.2f GB" % (
        len(fs), singles / 1073741824.0, mix / 1073741824.0
    ))

if __name__ == "__main__":
    main()
