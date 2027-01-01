#!/usr/bin/env python3
import base64, json, os, re, signal, subprocess, sys, time, urllib.error, urllib.request

BASE = "https://api.runpod.io/v2"
PODS_URL = f"{BASE}/pods"
TMP = os.path.expanduser("~/studio/tmp")
REL = os.path.expanduser("~/studio/release_packs")
RCLONE_CONF = os.path.expanduser("~/.config/rclone/rclone.conf")
YT_TOKEN    = os.path.expanduser("~/.config/studio/yt_token.json")
MODE        = sys.argv[1] if len(sys.argv) > 1 else "mix"  # "mix" (Video #13) or "all"
os.makedirs(TMP, exist_ok=True)
os.makedirs(REL, exist_ok=True)

def find_api_key():
    if os.environ.get("RUNPOD_API_KEY"):
        return os.environ["RUNPOD_API_KEY"].strip()
    for p in ("~/studio/.env", "~/.env", "~/.bashrc", "~/.profile", "~/studio/scripts/runpod_runner.sh"):
        fp = os.path.expanduser(p)
        if os.path.isfile(fp):
            m = re.search(r'(?:RUNPOD_API_KEY|apikey)\s*=\s*["\']?([A-Za-z0-9_\-]{20,})["\']?', open(fp, errors="ignore").read())
            if m:
                return m.group(1).strip()
    raise SystemExit("RUNPOD_API_KEY not found.")

def api(method, url, key, body=None, retries=5):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    for attempt in range(1, retries + 1):
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "User-Agent": "AfterNineYT/2.0",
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
    try:
        code, _ = api("DELETE", f"{PODS_URL}/{pod_id}", key)
        print(f"[TERMUX] Pod {pod_id} terminated cleanly (HTTP {code}).", flush=True)
    except Exception as e:
        print(f"[WARN] Could not confirm termination ({e}) — run 'rkill'!", flush=True)

def main():
    assert os.path.isfile(RCLONE_CONF), f"Missing {RCLONE_CONF}"
    assert os.path.isfile(YT_TOKEN), f"Missing {YT_TOKEN}"
    key = find_api_key()
    b64_rc = base64.b64encode(open(RCLONE_CONF, "rb").read()).decode("ascii")
    b64_yt = base64.b64encode(open(YT_TOKEN, "rb").read()).decode("ascii")
    job_id = "ytup_" + time.strftime("%Y%m%d_%H%M%S", time.gmtime())

    st_loc = os.path.join(TMP, ".ytup_status.json")
    lg_loc = os.path.join(TMP, ".ytup.log")
    open(st_loc, "w").write(json.dumps({"job_id": job_id, "done": False}))
    open(lg_loc, "w").write("")
    subprocess.run(["rclone", "copyto", st_loc, "gdrive:Studio/inbox/.ytup_status.json", "--retries", "5"], check=True)
    subprocess.run(["rclone", "copyto", lg_loc, "gdrive:Studio/inbox/.ytup.log", "--retries", "5"], check=True)

    boot_script = r'''LOG=/tmp/ytup.log
STATUS=/tmp/ytup_status.json
# Hard 60-minute pod self-destruct timer (fires even if apt-get hangs)
( sleep 3600; [ -n "${RUNPOD_POD_ID:-}" ] && [ -n "${RUNPOD_API_KEY:-}" ] && curl -sS -X DELETE -H "Authorization: Bearer $RUNPOD_API_KEY" "https://api.runpod.io/v2/pods/$RUNPOD_POD_ID" >/dev/null 2>&1 || true ) &
KILL_PID=$!

echo "$RCLONE_CONF_B64" | base64 -d > /tmp/rclone.conf
echo "$YT_TOKEN_B64" | base64 -d > /tmp/yt_token.json
RC="rclone --config /tmp/rclone.conf"
finish() {
  EC=$?
  kill "$KILL_PID" 2>/dev/null || true
  echo "=== POD EXIT CODE: $EC ($(date -u +%H:%M:%SZ)) ===" >> "$LOG"
  if command -v rclone >/dev/null 2>&1; then
    $RC copyto "$LOG" gdrive:Studio/inbox/.ytup.log --retries 3 >/dev/null 2>&1 || true
    printf '{"job_id":"%s","exit_code":%d,"done":true}\n' "$JOB_ID" "$EC" > "$STATUS"
    $RC copyto "$STATUS" gdrive:Studio/inbox/.ytup_status.json --retries 3 >/dev/null 2>&1 || true
  fi
  sleep 2
  if [ -n "${RUNPOD_POD_ID:-}" ] && [ -n "${RUNPOD_API_KEY:-}" ]; then
    curl -sS -X DELETE -H "Authorization: Bearer $RUNPOD_API_KEY" "https://api.runpod.io/v2/pods/$RUNPOD_POD_ID" >/dev/null 2>&1 || true
  fi
}
trap finish EXIT
{
  echo "=== BOOTING HEADLESS YOUTUBE UPLOADER ($JOB_ID | mode=$YT_MODE) ==="
  export DEBIAN_FRONTEND=noninteractive
  NEED=""
  command -v rclone >/dev/null 2>&1 || NEED="$NEED rclone"
  command -v curl >/dev/null 2>&1 || NEED="$NEED curl ca-certificates"
  command -v python3 >/dev/null 2>&1 || NEED="$NEED python3 python3-requests"
  if [ -n "$NEED" ]; then
    echo "Installing minimal packages:$NEED"
    timeout 180 apt-get -qq update || exit 1
    timeout 180 apt-get -qq install -y -o Dpkg::Options::="--force-confdef" -o Dpkg::Options::="--force-confold" $NEED || exit 1
  fi
  $RC copyto "$LOG" gdrive:Studio/inbox/.ytup.log >/dev/null 2>&1 || true
  python3 -c "import requests" 2>/dev/null || timeout 120 python3 -m pip install -q requests || exit 1
  $RC copyto gdrive:Studio/scripts/after_nine_yt_worker.py /tmp/yt_worker.py --retries 5 || exit 1
  ( while true; do sleep 12; $RC copyto "$LOG" gdrive:Studio/inbox/.ytup.log >/dev/null 2>&1 || true; done ) &
  MON_PID=$!
  timeout 3300 python3 -u /tmp/yt_worker.py /tmp/rclone.conf /tmp/yt_token.json "$YT_MODE"
  EC=$?
  kill "$MON_PID" 2>/dev/null || true
  exit $EC
} > "$LOG" 2>&1
'''

    env_vars = {
        "RCLONE_CONF_B64": b64_rc,
        "YT_TOKEN_B64": b64_yt,
        "YT_MODE": MODE,
        "JOB_ID": job_id,
        "RUNPOD_API_KEY": key,
    }

    pod_id = None
    print(f"=== Deploying RunPod Uploader Pod (mode={MODE}, 35 GB disk)... ===", flush=True)
    for gpu_id in (
        "NVIDIA RTX A4000",
        "NVIDIA RTX 2000 Ada Generation",
        "NVIDIA RTX 4000 Ada Generation",
        "NVIDIA GeForce RTX 3090",
        "NVIDIA L4",
        "NVIDIA RTX A4500",
        "NVIDIA RTX A5000",
    ):
        payload = {
            "name": f"after-nine-yt-{job_id[-6:]}",
            "image": "runpod/pytorch:2.4.0-py3.11-cuda12.4.1-devel-ubuntu22.04",
            "cloud": "COMMUNITY",
            "gpu": {"id": gpu_id, "count": 1},
            "disk": 35,
            "entrypoint": ["/bin/bash", "-c"],
            "cmd": [boot_script],
            "restarts": {"policy": "NEVER", "terminateOnExit": True},
            "env": env_vars,
        }
        pcode, presp = api("POST", PODS_URL, key, payload)
        if pcode in (200, 201) and isinstance(presp, dict) and presp.get("id"):
            pod_id = presp["id"]
            print(f"POD LIVE -> ID: {pod_id} | GPU: {gpu_id} (60-min hard kill + 5-min startup watchdog armed)", flush=True)
            break
        print(f"  skip {gpu_id} -> HTTP {pcode}: {str(presp)[:120]}", flush=True)

    if not pod_id:
        raise SystemExit("Could not deploy RunPod uploader pod.")

    def on_sig(signum, frame):
        print("\nInterrupted — terminating pod immediately...", flush=True)
        terminate_pod(pod_id, key)
        sys.exit(130)
    signal.signal(signal.SIGINT, on_sig)
    signal.signal(signal.SIGTERM, on_sig)

    printed = 0
    t_start = time.time()
    try:
        while True:
            time.sleep(12)
            subprocess.run(["rclone", "copyto", "gdrive:Studio/inbox/.ytup.log", lg_loc],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if os.path.isfile(lg_loc):
                lines = open(lg_loc, encoding="utf-8", errors="ignore").read().splitlines()
                if len(lines) > printed:
                    for ln in lines[printed:]:
                        print(f"[POD] {ln}", flush=True)
                    printed = len(lines)

            # Auto-abort dud Community host if 0 log lines arrive within 5 minutes
            if printed == 0 and (time.time() - t_start) > 300:
                print("\n[WATCHDOG] Pod produced 0 log lines after 5 minutes — terminating dud host!", flush=True)
                break

            subprocess.run(["rclone", "copyto", "gdrive:Studio/inbox/.ytup_status.json", st_loc],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if os.path.isfile(st_loc):
                try:
                    st = json.load(open(st_loc))
                except Exception:
                    st = {}
                if st.get("job_id") == job_id and st.get("done"):
                    print(f"\n=== UPLOAD POD FINISHED (exit_code={st.get('exit_code')}) ===", flush=True)
                    break

            try:
                gcode, info = api("GET", f"{PODS_URL}/{pod_id}", key)
                st_val = str(info.get("status", "")).upper() if isinstance(info, dict) else ""
                if gcode == 404 or st_val in ("TERMINATED", "EXITED"):
                    print(f"\n=== Pod ended ({st_val or '404'}) ===", flush=True)
                    break
            except Exception as e:
                print(f"[TERMUX] Transient 4G poll hiccup ({e}) — pod still uploading safely...", flush=True)
    finally:
        terminate_pod(pod_id, key)

    links_out = os.path.join(REL, "After_Nine_youtube_links.json")
    subprocess.run(["rclone", "copyto", "gdrive:Studio/exports/After_Nine_Upload_Assets/yt_upload_state.json", links_out],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if os.path.isfile(links_out):
        print(f"\nSaved live YouTube URL map -> {links_out}", flush=True)

if __name__ == "__main__":
    main()
