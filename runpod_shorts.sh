#!/usr/bin/env bash
set -euo pipefail

export TMPDIR="$HOME/studio/tmp"
STUDIO_DIR="$HOME/studio"
SCRIPTS_DIR="$STUDIO_DIR/scripts"
TMP_DIR="$STUDIO_DIR/tmp"
OUT_LOCAL="/sdcard/Download/After_Nine_Shorts"
SECRETS_FILE="$HOME/.studio_secrets"

API_BASE="https://api.runpod.io/v2"
STATUS_REMOTE="gdrive:Studio/inbox/.runpod_shorts_status.json"
REMOTE_OUT="gdrive:Studio/exports/After_Nine_Shorts"
DEFAULT_IMAGE="${RUNPOD_IMAGE:-runpod/pytorch:2.4.0-py3.11-cuda12.4.1-devel-ubuntu22.04}"
DEFAULT_GPUS="NVIDIA GeForce RTX 3090,NVIDIA RTX A4000,NVIDIA RTX A5000,NVIDIA L4,NVIDIA GeForce RTX 4090"
CLOUD_TIER="AUTO"
MAX_MINS=15
DISK_GB=40
DUR_S=30
DRY_RUN=0

GPU_CHAIN="$DEFAULT_GPUS"
POS_ARGS=()
ACTIVE_POD_ID=""
POD_DELETED=0
SSE_PID=""
CLEANUP_RAN=0

usage() {
  cat << 'USAGE'
Usage: rshorts [OPTIONS] [wave | all | all12 | <track_nums...>]

Renders AFTER NINE 9:16 cinema Shorts on RunPod (full lanczos + CRF 18 + synced ASS),
uploads them to gdrive:Studio/exports/After_Nine_Shorts/, auto-terminates the pod,
and downloads finished MP4s straight into /sdcard/Download/After_Nine_Shorts/.

Presets:
  wave      Remaining 5 launch-wave tracks: 01,02,07,05,12 (default)
  all       All 11 remaining album tracks: 01..09,11,12
  all12     All 12 album tracks: 01..12
  01 02 07  Any custom space- or comma-separated track numbers

Options:
  --gpu <list>     Comma-separated GPU fallback chain
  --cloud <tier>   COMMUNITY (default) or SECURE
  --max-mins <N>   Hard watchdog timeout in minutes (default: 15)
  --dur <sec>      Short duration in seconds (default: 30)
  --dry-run, -n    Validate and print redacted POST /v2/pods payload without booting
USAGE
}

while [ $# -gt 0 ]; do
  case "$1" in
    -h|--help) usage; exit 0 ;;
    --gpu) GPU_CHAIN="$2"; shift 2 ;;
    --gpu=*) GPU_CHAIN="${1#--gpu=}"; shift ;;
    --cloud) CLOUD_TIER="$(printf '%s' "$2" | tr '[:lower:]' '[:upper:]')"; shift 2 ;;
    --max-mins) MAX_MINS="$2"; shift 2 ;;
    --dur) DUR_S="$2"; shift 2 ;;
    --dry-run|-n) DRY_RUN=1; shift ;;
    -*) echo "ERROR: Unknown option: $1" >&2; usage >&2; exit 1 ;;
    *) POS_ARGS+=("$1"); shift ;;
  esac
done

mkdir -p "$TMP_DIR" "$OUT_LOCAL"

resolve_tracks() {
  if [ "${#POS_ARGS[@]}" -eq 0 ] || [ "${POS_ARGS[0]}" = "wave" ]; then
    echo "01,02,07,05,12"
  elif [ "${POS_ARGS[0]}" = "all" ]; then
    echo "01,02,03,04,05,06,07,08,09,11,12"
  elif [ "${POS_ARGS[0]}" = "all12" ]; then
    echo "01,02,03,04,05,06,07,08,09,10,11,12"
  else
    python3 - "${POS_ARGS[@]}" << 'PY_T'
import sys
out = []
for a in sys.argv[1:]:
    for part in a.split(","):
        p = part.strip()
        if p:
            n = p.zfill(2)
            if not n.isdigit() or not (1 <= int(n) <= 12):
                raise SystemExit(f"ERROR: Invalid track number '{p}' (expected 01..12)")
            if n not in out:
                out.append(n)
print(",".join(out))
PY_T
  fi
}

TRACK_CSV=$(resolve_tracks)

load_api_key() {
  if [ -z "${RUNPOD_API_KEY:-}" ] && [ -f "$SECRETS_FILE" ]; then
    set -a
    # shellcheck disable=SC1090
    source "$SECRETS_FILE" >/dev/null 2>&1
    set +a
  fi
  [ -n "${RUNPOD_API_KEY:-}" ] || { echo "ERROR: RUNPOD_API_KEY missing in $SECRETS_FILE" >&2; exit 1; }
}

discover_rclone_conf() {
  local conf_path
  conf_path=$(rclone config file 2>/dev/null | awk 'NF {line=$0} END {print line}')
  [ -n "$conf_path" ] && [ -f "$conf_path" ] || { echo "ERROR: rclone.conf not found" >&2; exit 1; }
  printf '%s' "$conf_path"
}

api_get() {
  curl -sS -w "\n%{http_code}" -H "Authorization: Bearer ${RUNPOD_API_KEY}" -H "Accept: application/json" "${API_BASE}$1"
}

delete_pod_api() {
  local pid="$1"
  [ -n "$pid" ] || return 0
  curl -sS -m 20 -o /dev/null -w "%{http_code}" -X DELETE \
    -H "Authorization: Bearer ${RUNPOD_API_KEY}" "${API_BASE}/pods/${pid}" 2>/dev/null || echo "000"
}

verify_pod_deleted() {
  local pid="$1"
  [ -n "$pid" ] || return 0
  local code resp body status i
  code=$(delete_pod_api "$pid")
  echo "[rshorts] DELETE /v2/pods/${pid} -> HTTP ${code}"
  for i in 1 2 3 4 5; do
    resp=$(api_get "/pods/${pid}" 2>/dev/null || printf '{}\n000')
    code=$(printf '%s' "$resp" | tail -n 1)
    body=$(printf '%s' "$resp" | sed '$d')
    if [ "$code" = "404" ]; then
      echo "[rshorts] Verified pod ${pid} is deleted (HTTP 404)."
      POD_DELETED=1
      return 0
    fi
    status=$(printf '%s' "$body" | python3 -c 'import json,sys
try: print(json.load(sys.stdin).get("status",""))
except Exception: print("")')
    if [ "$status" = "TERMINATED" ]; then
      echo "[rshorts] Verified pod ${pid} status=TERMINATED."
      POD_DELETED=1
      return 0
    fi
    [ "$i" -eq 3 ] && delete_pod_api "$pid" >/dev/null || true
    sleep 3
  done
  echo "[rshorts] WARN: Pod ${pid} returned HTTP ${code} (${status:-unknown}); run 'rkill' to confirm." >&2
}

stop_sse() {
  if [ -n "${SSE_PID:-}" ]; then
    kill "$SSE_PID" 2>/dev/null || true
    wait "$SSE_PID" 2>/dev/null || true
    SSE_PID=""
  fi
}

cleanup_on_exit() {
  local rc=$?
  [ "$CLEANUP_RAN" -eq 1 ] && return "$rc"
  CLEANUP_RAN=1
  trap - INT TERM EXIT
  stop_sse
  if [ -n "${ACTIVE_POD_ID:-}" ] && [ "${POD_DELETED:-0}" -eq 0 ]; then
    echo ""
    echo "[rshorts] Safety trap triggered (rc=${rc}): terminating pod ${ACTIVE_POD_ID}..."
    verify_pod_deleted "$ACTIVE_POD_ID" || true
  fi
  exit "$rc"
}

build_container_script() {
  cat << 'CONTAINER_SH'
set -euo pipefail
cleanup() {
  local rc=$?
  echo "[container] EXIT trap (rc=${rc}); self-terminating pod ${RUNPOD_POD_ID:-unknown}..."
  if [ -n "${RUNPOD_POD_ID:-}" ] && [ -n "${RUNPOD_API_KEY:-}" ]; then
    curl -sS -m 15 -X DELETE \
      -H "Authorization: Bearer ${RUNPOD_API_KEY}" \
      "https://api.runpod.io/v2/pods/${RUNPOD_POD_ID}" >/dev/null 2>&1 || true
  fi
  exit "${rc}"
}
trap cleanup EXIT

export WORK_ROOT="/workspace/runpod_work"
mkdir -p "${WORK_ROOT}/scripts" /root/.config/rclone
chmod 700 /root/.config/rclone

NEED_APT=()
command -v curl >/dev/null 2>&1 || NEED_APT+=(curl ca-certificates)
command -v ffmpeg >/dev/null 2>&1 || NEED_APT+=(ffmpeg)
command -v fc-cache >/dev/null 2>&1 || NEED_APT+=(fontconfig fonts-dejavu-core)

if [ "${#NEED_APT[@]}" -gt 0 ]; then
  echo "[container] Cleaning apt cache & installing: ${NEED_APT[*]}..."
  for try in 1 2; do
    rm -rf /var/cache/apt/*.bin /var/cache/apt/archives/partial/* /var/lib/apt/lists/*
    apt-get clean >/dev/null 2>&1 || true
    if DEBIAN_FRONTEND=noninteractive apt-get -qq update \
         -o Acquire::CompressionTypes::Order::=gz \
         -o Acquire::http::No-Cache=true \
         -o Acquire::http::Pipeline-Depth=0 \
       && DEBIAN_FRONTEND=noninteractive apt-get -qq install -y --no-install-recommends "${NEED_APT[@]}"; then
      break
    fi
    [ "$try" -eq 2 ] && { echo "[container] apt install failed after 2 tries" >&2; exit 1; }
    echo "[container] apt retry ($try/2)..."
    sleep 3
  done
fi

if ! command -v rclone >/dev/null 2>&1; then
  python3 - "${WORK_ROOT}" << 'PY_RC'
import glob, os, shutil, sys, urllib.request, zipfile
wr = sys.argv[1]
zp = os.path.join(wr, "rclone.zip")
ed = os.path.join(wr, "rclone_ext")
urllib.request.urlretrieve("https://downloads.rclone.org/rclone-current-linux-amd64.zip", zp)
with zipfile.ZipFile(zp) as z: z.extractall(ed)
bins = glob.glob(os.path.join(ed, "rclone-*", "rclone"))
shutil.copy2(bins[0], "/usr/local/bin/rclone")
os.chmod("/usr/local/bin/rclone", 0o755)
shutil.rmtree(ed, ignore_errors=True); os.remove(zp)
PY_RC
fi

python3 - << 'PY_CONF'
import base64, os
raw = base64.b64decode(os.environ["RCLONE_CONF_B64"].strip())
p = "/root/.config/rclone/rclone.conf"
fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "wb") as f: f.write(raw)
PY_CONF
export RCLONE_CONFIG="/root/.config/rclone/rclone.conf"

echo "[container] Pulling runpod_shorts_worker.py from gdrive:Studio/scripts/..."
rclone copyto "gdrive:Studio/scripts/runpod_shorts_worker.py" "${WORK_ROOT}/scripts/runpod_shorts_worker.py"
python3 -u "${WORK_ROOT}/scripts/runpod_shorts_worker.py" \
  --job-id "${RUNPOD_JOB_ID}" \
  --tracks "${SHORTS_TRACKS}" \
  --dur "${SHORTS_DUR}" \
  --work-root "${WORK_ROOT}"
CONTAINER_SH
}

build_payload() {
  local pod_name="$1" gpu_id="$2" job_id="$3" redact="$4" rclone_conf="$5"
  local startup_cmd
  startup_cmd=$(build_container_script)

  python3 - "$pod_name" "$DEFAULT_IMAGE" "$CLOUD_TIER" "$gpu_id" "$DISK_GB" \
    "$job_id" "$TRACK_CSV" "$DUR_S" "$redact" "$rclone_conf" "$startup_cmd" << 'PY_PAY'
import base64, json, os, sys
(pod_name, image, cloud, gpu_id, disk_gb, job_id, tracks, dur, redact, rclone_conf, startup_cmd) = sys.argv[1:12]
if redact == "1":
    api_key_val, rclone_b64 = "<REDACTED_RUNPOD_API_KEY>", "<REDACTED_RCLONE_CONF_B64>"
else:
    api_key_val = os.environ["RUNPOD_API_KEY"]
    rclone_b64 = base64.b64encode(open(rclone_conf, "rb").read()).decode("ascii")

payload = {
    "name": pod_name,
    "image": image,
    "cloud": cloud,
    "gpu": {"id": gpu_id, "count": 1},
    "disk": int(disk_gb),
    "startJupyter": False,
    "startSsh": False,
    "restarts": {"policy": "NEVER", "terminateOnExit": True},
    "entrypoint": ["/bin/bash", "-c"],
    "cmd": [startup_cmd],
    "env": {
        "RUNPOD_API_KEY": api_key_val,
        "RCLONE_CONF_B64": rclone_b64,
        "RUNPOD_JOB_ID": job_id,
        "SHORTS_TRACKS": tracks,
        "SHORTS_DUR": str(dur),
        "PYTHONUNBUFFERED": "1",
    },
}
print(json.dumps(payload, indent=2 if redact == "1" else None))
PY_PAY
}

start_sse() {
  local pod_id="$1"
  python3 -u - "$API_BASE" "$pod_id" << 'PY_SSE' &
import json, os, signal, subprocess, sys, time
api_base, pod_id = sys.argv[1], sys.argv[2]
api_key = os.environ["RUNPOD_API_KEY"]
child, stopping, last_id, retries = None, False, "", 0
def stop(s, f):
    global stopping; stopping = True
    if child and child.poll() is None: child.terminate()
    sys.exit(0)
signal.signal(signal.SIGTERM, stop); signal.signal(signal.SIGINT, stop)
while not stopping and retries < 6:
    cmd = ["curl", "-sS", "-N", "--no-buffer", "--connect-timeout", "15",
           "-H", f"Authorization: Bearer {api_key}", "-H", "Accept: text/event-stream"]
    if last_id: cmd += ["-H", f"Last-Event-ID: {last_id}"]
    cmd.append(f"{api_base}/pods/{pod_id}/logs?tail=200")
    child = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1)
    got = False
    try:
        for raw in child.stdout:
            if stopping: break
            ln = raw.rstrip("\r\n")
            if not ln or ln.startswith(":"): continue
            if ln.startswith("id:"): last_id = ln[3:].strip(); continue
            if ln.startswith("data:"):
                got = True; retries = 0; p = ln[5:].strip()
                try:
                    ev = json.loads(p)
                    ts = str(ev.get("ts") or "")
                    if "T" in ts: ts = ts.split("T", 1)[1].rstrip("Z")[:8]
                    msg = str(ev.get("line") or "")
                    if msg: print(f"[log {ts or '--:--:--'}] {msg}", flush=True)
                except Exception:
                    if p: print(f"[log] {p}", flush=True)
    finally:
        if child and child.poll() is None:
            child.terminate()
            try: child.wait(timeout=2)
            except Exception: child.kill()
        child = None
    if stopping: break
    retries += 1
    time.sleep(3 if got else 5)
PY_SSE
  SSE_PID=$!
}

RCLONE_CONF=$(discover_rclone_conf)
TS=$(date -u +%Y%m%d_%H%M%S)
JOB_ID="rp_shorts_${TS}"
POD_NAME="studio-shorts-${TS}"

IFS=',' read -r -a RAW_GPUS <<< "$GPU_CHAIN"
GPU_LIST=()
for item in "${RAW_GPUS[@]}"; do
  trimmed=$(printf '%s' "$item" | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')
  [ -n "$trimmed" ] && GPU_LIST+=("$trimmed")
done

if [ "$DRY_RUN" -eq 1 ]; then
  echo "=== RUNPOD SHORTS DRY-RUN ==="
  echo "  Tracks  : ${TRACK_CSV} (${DUR_S}s each)"
  echo "  GPUs    : ${GPU_CHAIN}"
  echo "  Cloud   : ${CLOUD_TIER} | Disk: ${DISK_GB}GB ephemeral | Watchdog: ${MAX_MINS}m"
  CLOUD_TIER=$([ "$CLOUD_TIER" = "AUTO" ] && echo "SECURE" || echo "$CLOUD_TIER"); build_payload "$POD_NAME" "${GPU_LIST[0]}" "$JOB_ID" "1" "$RCLONE_CONF"
  exit 0
fi

load_api_key
trap cleanup_on_exit INT TERM EXIT

echo "=== [1/4] Syncing runpod_shorts_worker.py to Google Drive ==="
rclone copyto "$SCRIPTS_DIR/runpod_shorts_worker.py" "gdrive:Studio/scripts/runpod_shorts_worker.py" -P

STATUS_LOCAL="$TMP_DIR/.runpod_shorts_status.json"
python3 - "$STATUS_LOCAL" "$JOB_ID" "$TRACK_CSV" << 'PY_ST'
import datetime, json, sys
out_p, jid, tracks = sys.argv[1:4]
json.dump({
    "job_id": jid, "mode": "shorts", "stage": "queued",
    "detail": f"Provisioning pod for tracks: {tracks}",
    "updated_at": datetime.datetime.now(datetime.timezone.utc).isoformat()
}, open(out_p, "w"), indent=2)
PY_ST
rclone copyto "$STATUS_LOCAL" "$STATUS_REMOTE"

echo "=== [2/4] Querying live RunPod GPU stock & booting pod (tracks=${TRACK_CSV}, disk=${DISK_GB}GB ephemeral) ==="
mapfile -t CANDIDATES < <(python3 - "$API_BASE" "$CLOUD_TIER" "$GPU_CHAIN" << 'PY_PICK'
import json, os, sys, urllib.request
api_base, want_cloud, chain = sys.argv[1], sys.argv[2], sys.argv[3]
tiers = ["community", "secure"] if want_cloud == "AUTO" else [want_cloud.lower()]
seen, picks = set(), []

try:
    req = urllib.request.Request(
        f"{api_base}/gpus",
        headers={"Authorization": f"Bearer {os.environ['RUNPOD_API_KEY']}", "Accept": "application/json"},
    )
    raw = json.loads(urllib.request.urlopen(req, timeout=15).read().decode("utf-8"))
    items = raw if isinstance(raw, list) else raw.get("gpus", [])
    live = []
    for g in items:
        gid = g.get("id")
        if not gid:
            continue
        prices = g.get("price") or {}
        for t in tiers:
            if g.get(t):
                pr = float(prices.get(t) or 9.99)
                if 0 < pr <= 0.85:
                    live.append((pr, gid, t.upper()))
    live.sort(key=lambda x: x[0])
    for pr, gid, t in live[:12]:
        if (gid, t) not in seen:
            seen.add((gid, t))
            picks.append(f"{t}	{gid}	${pr:.3f}/hr")
except Exception as e:
    sys.stderr.write(f"[rshorts] Live /v2/gpus lookup skipped ({e}); using multi-tier fallback.\n")

fallback_gpus = [x.strip() for x in chain.split(",") if x.strip()] + [
    "NVIDIA RTX 2000 Ada Generation", "NVIDIA RTX 4000 Ada Generation",
    "NVIDIA RTX A4500", "NVIDIA A40", "NVIDIA L40S",
]
for t in [x.upper() for x in tiers]:
    for gid in fallback_gpus:
        if (gid, t) not in seen:
            seen.add((gid, t))
            picks.append(f"{t}	{gid}	fallback")

for row in picks[:16]:
    print(row)
PY_PICK
)

for row in "${CANDIDATES[@]}"; do
  IFS=$'	' read -r try_cloud gid est_price <<< "$row"
  CLOUD_TIER="$try_cloud"
  echo "-> Trying GPU: ${gid} (${CLOUD_TIER}, ${est_price})..."
  RESP=$(build_payload "$POD_NAME" "$gid" "$JOB_ID" "0" "$RCLONE_CONF" \
    | curl -sS -w "\n%{http_code}" -X POST \
        -H "Authorization: Bearer ${RUNPOD_API_KEY}" \
        -H "Content-Type: application/json" -H "Accept: application/json" \
        --data-binary @- "${API_BASE}/pods")
  CODE=$(printf '%s' "$RESP" | tail -n 1)
  BODY=$(printf '%s' "$RESP" | sed '$d')
  if [ "$CODE" = "201" ] || [ "$CODE" = "200" ]; then
    ACTIVE_POD_ID=$(printf '%s' "$BODY" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("id",""))')
    if [ -n "$ACTIVE_POD_ID" ]; then
      COST=$(printf '%s' "$BODY" | python3 -c 'import json,sys; d=json.load(sys.stdin); c=d.get("cost") or 0; print("$%.3f/hr" % float(c))')
      echo "-> Created pod ${ACTIVE_POD_ID} on ${gid} (${CLOUD_TIER}, ${COST})"
      break
    fi
  fi
  echo "-> Unavailable on ${gid} (${CLOUD_TIER}, HTTP ${CODE}): $(printf '%s' "$BODY" | tr '\n' ' ' | cut -c1-180)"
done

[ -n "$ACTIVE_POD_ID" ] || { echo "ERROR: Could not provision pod on GPU chain: ${GPU_CHAIN}" >&2; exit 1; }

echo "=== [3/4] Streaming logs & supervising ${JOB_ID} (watchdog=${MAX_MINS}m) ==="
START_EPOCH=$(date +%s)
MAX_SECS=$((MAX_MINS * 60))
LAST_STAT="" LAST_SIG="" JOB_RES="" FINAL_JSON="{}" SSE_ON=0

while true; do
  ELAPSED=$(( $(date +%s) - START_EPOCH ))
  if [ "$ELAPSED" -ge "$MAX_SECS" ]; then
    echo "ERROR: Watchdog (${MAX_MINS}m) reached — terminating ${ACTIVE_POD_ID}!" >&2
    stop_sse; verify_pod_deleted "$ACTIVE_POD_ID"; exit 124
  fi

  PR=$(api_get "/pods/${ACTIVE_POD_ID}" 2>/dev/null || printf '{}\n000')
  PC=$(printf '%s' "$PR" | tail -n 1)
  PB=$(printf '%s' "$PR" | sed '$d')
  if [ "$PC" = "404" ]; then
    PSTAT="TERMINATED"; POD_DELETED=1
  elif [ "$PC" = "200" ]; then
    PSTAT=$(printf '%s' "$PB" | python3 -c 'import json,sys
try: print(json.load(sys.stdin).get("status","UNKNOWN"))
except Exception: print("UNKNOWN")')
  else
    PSTAT="POLL_ERR_${PC}"
  fi

  if [ "$PSTAT" != "$LAST_STAT" ]; then
    echo "[$(date +%H:%M:%S)] pod=${ACTIVE_POD_ID} status=${PSTAT} (elapsed=${ELAPSED}s)"
    LAST_STAT="$PSTAT"
  fi
  if [ "$PSTAT" = "ERROR" ]; then
    stop_sse; verify_pod_deleted "$ACTIVE_POD_ID"; exit 1
  fi
  if [ "$SSE_ON" -eq 0 ] && { [ "$PSTAT" = "STARTING" ] || [ "$PSTAT" = "RUNNING" ]; }; then
    start_sse "$ACTIVE_POD_ID"; SSE_ON=1
  fi

  SJSON=$(rclone cat "$STATUS_REMOTE" 2>/dev/null || echo "{}")
  IFS=$'\t' read -r ST_STAGE ST_JID ST_DET < <(printf '%s' "$SJSON" | python3 -c 'import json,sys
try:
    d = json.load(sys.stdin); c = lambda v: str(v or "").replace("\t"," ").replace("\n"," ")
    print(c(d.get("stage")) + "\t" + c(d.get("job_id")) + "\t" + c(d.get("detail")))
except Exception: print("unknown\tnone\t")')

  if [ "$ST_JID" = "$JOB_ID" ]; then
    FINAL_JSON="$SJSON"
    if [ "${ST_STAGE}|${ST_DET}" != "$LAST_SIG" ]; then
      echo "[$(date +%H:%M:%S)] stage=${ST_STAGE}${ST_DET:+ | ${ST_DET}}"
      LAST_SIG="${ST_STAGE}|${ST_DET}"
    fi
    if [ "$ST_STAGE" = "completed" ] || [ "$ST_STAGE" = "failed" ]; then
      JOB_RES="$ST_STAGE"; break
    fi
  fi

  if [ "$PSTAT" = "EXITED" ] || [ "$PSTAT" = "TERMINATED" ]; then
    for _ in 1 2 3; do
      sleep 3
      SJSON=$(rclone cat "$STATUS_REMOTE" 2>/dev/null || echo "{}")
      IFS=$'\t' read -r ST_STAGE ST_JID ST_DET < <(printf '%s' "$SJSON" | python3 -c 'import json,sys
try:
    d = json.load(sys.stdin); c = lambda v: str(v or "").replace("\t"," ").replace("\n"," ")
    print(c(d.get("stage")) + "\t" + c(d.get("job_id")) + "\t" + c(d.get("detail")))
except Exception: print("unknown\tnone\t")')
      if [ "$ST_JID" = "$JOB_ID" ] && { [ "$ST_STAGE" = "completed" ] || [ "$ST_STAGE" = "failed" ]; }; then
        FINAL_JSON="$SJSON"; JOB_RES="$ST_STAGE"; break
      fi
    done
    [ -z "$JOB_RES" ] && JOB_RES="pod_exited"
    break
  fi
  sleep 6
done

echo "=== [4/4] Stopping logs, verifying pod deletion & syncing MP4s to phone ==="
stop_sse
verify_pod_deleted "$ACTIVE_POD_ID"

if [ "$JOB_RES" != "completed" ]; then
  echo "=== RUNPOD SHORTS JOB FAILED (${JOB_RES}) ===" >&2
  printf '%s' "$FINAL_JSON" | python3 -c 'import json,sys
d = json.loads(sys.stdin.read() or "{}")
if d.get("error"): print("Error:", d["error"])
if d.get("traceback"): print(d["traceback"])' >&2
  exit 1
fi

echo "Downloading finished Shorts into ${OUT_LOCAL}/ (non-destructive)..."
rclone copy "${REMOTE_OUT}/" "${OUT_LOCAL}/" -P

echo "=== LOCAL SHORTS VERIFICATION (${OUT_LOCAL}) ==="
for f in "${OUT_LOCAL}"/*_SHORT_9x16.mp4; do
  [ -f "$f" ] || continue
  DUR="$(ffprobe -v error -show_entries format=duration -of default=nw=1:nk=1 "$f" 2>/dev/null || echo "ERR")"
  DIM="$(ffprobe -v error -select_streams v:0 -show_entries stream=width,height -of csv=s=x:p=0 "$f" 2>/dev/null || echo "ERR")"
  SZ="$(du -h "$f" | cut -f1)"
  echo "  [OK] $(basename "$f") | ${DIM} | ${DUR}s | ${SZ}"
done
