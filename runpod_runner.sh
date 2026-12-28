#!/usr/bin/env bash
set -euo pipefail

export TMPDIR="$HOME/studio/tmp"

STUDIO_DIR="$HOME/studio"
INBOX_DIR="$STUDIO_DIR/inbox"
SCRIPTS_DIR="$STUDIO_DIR/scripts"
TMP_DIR="$STUDIO_DIR/tmp"
EXPORT_DIR="$HOME/storage/downloads/Studio_Exports"
SECRETS_FILE="$HOME/.studio_secrets"

API_BASE="https://api.runpod.io/v2"
STATUS_REMOTE="gdrive:Studio/inbox/.runpod_status.json"
DEFAULT_IMAGE="${RUNPOD_IMAGE:-runpod/pytorch:2.4.0-py3.11-cuda12.4.1-devel-ubuntu22.04}"
DEFAULT_GPUS="NVIDIA GeForce RTX 3090,NVIDIA RTX A5000,NVIDIA L4,NVIDIA GeForce RTX 4090"
DEFAULT_CLOUD="COMMUNITY"
DEFAULT_MAX_MINS=20
DEFAULT_DISK_GB="${RUNPOD_DISK_GB:-40}"

GPU_CHAIN="$DEFAULT_GPUS"
CLOUD_TIER="$DEFAULT_CLOUD"
MAX_MINS="$DEFAULT_MAX_MINS"
AUTO_RENDER=0
DRY_RUN=0

SUBCMD=""
POS_ARGS=()

ACTIVE_POD_ID=""
POD_DELETED=0
SSE_PID=""
CLEANUP_RAN=0

usage() {
  cat << 'EOF'
Usage: runpod_runner.sh [OPTIONS] <subcommand> [args...]

Termux-first RunPod REST API v2 controller for Hybrid Mobile Creator Studio.
Uses ephemeral container disk only (zero idle paid network volume) with triple-layer
auto-termination (in-container EXIT trap + API v2 terminateOnExit + local traps/watchdog).

Subcommands:
  subs <Prefix>       Demucs vocals + Whisper large-v3-turbo + style_ass.py -> SRT & ASS
  images <JobJson>    RealVisXL_V5.0_Lightning batch generation from JSON (local or gdrive:)
  full25d <Prefix>    End-to-end scripts/colab_autopilot.py 2.5D pipeline on Drive assets
  movie <JobJson>     Wan 2.2 TI2V-5B / LTX-2.5 AV batch clips from movie_job.json (local or gdrive:)
  status              List all active pods (ID, Name, GPU, Cloud, Status, Cost/hr)
  kill-all            Immediately terminate every active pod via DELETE /v2/pods/{id}

Options:
  --gpu <list>        Comma-separated GPU ID fallback chain
                      (default: "NVIDIA GeForce RTX 3090,NVIDIA RTX A5000,NVIDIA L4,NVIDIA GeForce RTX 4090")
  --cloud <tier>      Cloud tier: COMMUNITY or SECURE (default: COMMUNITY)
  --max-mins <N>      Hard watchdog timeout in minutes before force-deleting pod (default: 20)
  --render            After 'subs' completes & downloads, auto-run scripts/local_render.sh <Prefix>
  --dry-run           Build, validate, and print exact POST /v2/pods JSON (secrets redacted)
                      without uploading to Drive or creating a pod
  -h, --help          Show this help message and exit

Examples:
  scripts/runpod_runner.sh status
  scripts/runpod_runner.sh --dry-run subs No_Rush
  scripts/runpod_runner.sh subs No_Rush --render --max-mins 15
  scripts/runpod_runner.sh images ~/studio/tmp/img_job.json --gpu "NVIDIA GeForce RTX 3090,NVIDIA GeForce RTX 4090"
  scripts/runpod_runner.sh full25d No_Rush --cloud SECURE --gpu "NVIDIA L4,NVIDIA A40"
  scripts/runpod_runner.sh kill-all
EOF
}

# Parse flags in any position (before or after subcommand)
while [ $# -gt 0 ]; do
  case "$1" in
    -h|--help)
      usage
      exit 0
      ;;
    --gpu)
      [ $# -ge 2 ] || { echo "ERROR: --gpu requires a value." >&2; exit 1; }
      GPU_CHAIN="$2"
      shift 2
      ;;
    --gpu=*)
      GPU_CHAIN="${1#--gpu=}"
      shift
      ;;
    --cloud)
      [ $# -ge 2 ] || { echo "ERROR: --cloud requires COMMUNITY or SECURE." >&2; exit 1; }
      CLOUD_TIER="$2"
      shift 2
      ;;
    --cloud=*)
      CLOUD_TIER="${1#--cloud=}"
      shift
      ;;
    --max-mins)
      [ $# -ge 2 ] || { echo "ERROR: --max-mins requires a positive integer." >&2; exit 1; }
      MAX_MINS="$2"
      shift 2
      ;;
    --max-mins=*)
      MAX_MINS="${1#--max-mins=}"
      shift
      ;;
    --render)
      AUTO_RENDER=1
      shift
      ;;
    --dry-run|-n)
      DRY_RUN=1
      shift
      ;;
    --)
      shift
      while [ $# -gt 0 ]; do
        if [ -z "$SUBCMD" ]; then SUBCMD="$1"; else POS_ARGS+=("$1"); fi
        shift
      done
      break
      ;;
    -*)
      echo "ERROR: Unknown option: $1" >&2
      usage >&2
      exit 1
      ;;
    *)
      if [ -z "$SUBCMD" ]; then
        SUBCMD="$1"
      else
        POS_ARGS+=("$1")
      fi
      shift
      ;;
  esac
done

if [ -z "$SUBCMD" ]; then
  echo "ERROR: Missing subcommand." >&2
  usage >&2
  exit 1
fi

CLOUD_TIER=$(printf '%s' "$CLOUD_TIER" | tr '[:lower:]' '[:upper:]')
case "$CLOUD_TIER" in
  COMMUNITY|SECURE) ;;
  *)
    echo "ERROR: --cloud must be COMMUNITY or SECURE (got: $CLOUD_TIER)" >&2
    exit 1
    ;;
esac

if ! [[ "$MAX_MINS" =~ ^[1-9][0-9]*$ ]]; then
  echo "ERROR: --max-mins must be a positive integer (got: $MAX_MINS)" >&2
  exit 1
fi

for cmd in curl python3 rclone; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "ERROR: Required command not found: $cmd" >&2
    exit 1
  fi
done

mkdir -p "$TMP_DIR" "$EXPORT_DIR"

load_api_key() {
  if [ -z "${RUNPOD_API_KEY:-}" ] && [ -f "$SECRETS_FILE" ]; then
    set -a
    # shellcheck disable=SC1090
    source "$SECRETS_FILE" >/dev/null 2>&1
    set +a
  fi
  if [ -z "${RUNPOD_API_KEY:-}" ]; then
    echo "ERROR: RUNPOD_API_KEY not set in environment or $SECRETS_FILE." >&2
    exit 1
  fi
}

discover_rclone_conf() {
  local conf_path
  conf_path=$(rclone config file 2>/dev/null | awk 'NF {line=$0} END {print line}')
  if [ -z "$conf_path" ] || [ ! -f "$conf_path" ]; then
    echo "ERROR: Could not locate rclone.conf via 'rclone config file'." >&2
    exit 1
  fi
  printf '%s' "$conf_path"
}

api_get() {
  local endpoint="$1"
  curl -sS -w "\n%{http_code}" \
    -H "Authorization: Bearer ${RUNPOD_API_KEY}" \
    -H "Accept: application/json" \
    "${API_BASE}${endpoint}"
}

delete_pod_api() {
  local pid="$1"
  [ -n "$pid" ] || return 0
  curl -sS -m 20 -o /dev/null -w "%{http_code}" -X DELETE \
    -H "Authorization: Bearer ${RUNPOD_API_KEY}" \
    "${API_BASE}/pods/${pid}" 2>/dev/null || echo "000"
}

verify_pod_deleted() {
  local pid="$1"
  [ -n "$pid" ] || return 0
  local code resp body status i
  code=$(delete_pod_api "$pid")
  echo "[runpod] DELETE /v2/pods/${pid} -> HTTP ${code}"
  for i in 1 2 3 4 5; do
    resp=$(api_get "/pods/${pid}" 2>/dev/null || printf '{}\n000')
    code=$(printf '%s' "$resp" | tail -n 1)
    body=$(printf '%s' "$resp" | sed '$d')
    if [ "$code" = "404" ]; then
      echo "[runpod] Verified pod ${pid} is deleted (HTTP 404)."
      POD_DELETED=1
      return 0
    fi
    status=$(printf '%s' "$body" | python3 -c 'import json,sys
try: print(json.load(sys.stdin).get("status",""))
except Exception: print("")')
    if [ "$status" = "TERMINATED" ]; then
      echo "[runpod] Verified pod ${pid} status=TERMINATED."
      POD_DELETED=1
      return 0
    fi
    if [ "$i" -eq 3 ]; then
      delete_pod_api "$pid" >/dev/null || true
    fi
    sleep 3
  done
  echo "[runpod] WARN: Pod ${pid} still returned HTTP ${code} (status=${status:-unknown}); run 'runpod_runner.sh kill-all' to confirm." >&2
  return 0
}

stop_sse_stream() {
  if [ -n "${SSE_PID:-}" ]; then
    kill "$SSE_PID" 2>/dev/null || true
    wait "$SSE_PID" 2>/dev/null || true
    SSE_PID=""
  fi
}

cleanup_on_exit() {
  local rc=$?
  if [ "$CLEANUP_RAN" -eq 1 ]; then
    return "$rc"
  fi
  CLEANUP_RAN=1
  trap - INT TERM EXIT
  stop_sse_stream
  if [ -n "${ACTIVE_POD_ID:-}" ] && [ "${POD_DELETED:-0}" -eq 0 ]; then
    echo ""
    echo "[runpod] Safety trap triggered (rc=${rc}): terminating pod ${ACTIVE_POD_ID}..."
    verify_pod_deleted "$ACTIVE_POD_ID" || true
  fi
  exit "$rc"
}

fetch_all_pods_json() {
  python3 - "$API_BASE" << 'PY_LIST'
import json, os, subprocess, sys

api_base = sys.argv[1]
api_key = os.environ["RUNPOD_API_KEY"]
all_pods = []
cursor = None

while True:
    url = f"{api_base}/pods"
    if cursor:
        url += f"?cursor={cursor}"
    p = subprocess.run(
        [
            "curl", "-sS", "-w", "\n%{http_code}",
            "-H", f"Authorization: Bearer {api_key}",
            "-H", "Accept: application/json",
            url,
        ],
        capture_output=True,
        text=True,
    )
    if p.returncode != 0:
        sys.stderr.write(f"ERROR: curl failed querying {url}: {p.stderr}\n")
        sys.exit(1)
    lines = p.stdout.rsplit("\n", 1)
    body, code = (lines[0], lines[1].strip()) if len(lines) == 2 else ("", "000")
    if code != "200":
        sys.stderr.write(f"ERROR: GET {url} returned HTTP {code}: {body[:400]}\n")
        sys.exit(1)
    data = json.loads(body or "{}")
    pods = data.get("pods") or []
    all_pods.extend(pods)
    pag = data.get("pagination") or {}
    if pag.get("hasNextPage") and pag.get("nextCursor"):
        cursor = pag["nextCursor"]
    else:
        break

print(json.dumps({"pods": all_pods}))
PY_LIST
}

cmd_status() {
  load_api_key
  local json_out
  json_out=$(fetch_all_pods_json)
  printf '%s' "$json_out" | python3 -c '
import json, sys
data = json.load(sys.stdin)
pods = [p for p in data.get("pods", []) if p.get("status") != "TERMINATED"]
if not pods:
    print("No active RunPod pods (0 running, $0.00/hr).")
    sys.exit(0)
fmt = "{:<18} {:<26} {:<28} {:<10} {:<13} {:<10}"
print(fmt.format("POD ID", "NAME", "GPU / COMPUTE", "CLOUD", "STATUS", "COST/HR"))
print("-" * 108)
total_cost = 0.0
for p in pods:
    pid = str(p.get("id") or "")
    name = str(p.get("name") or "")[:25]
    gpu = p.get("gpu")
    cpu = p.get("cpu")
    if isinstance(gpu, dict) and gpu.get("id"):
        cnt = int(gpu.get("count") or 1)
        gid = str(gpu["id"])
        comp = f"{cnt}x {gid}" if cnt > 1 else gid
    elif isinstance(cpu, dict) and cpu.get("id"):
        cid = str(cpu["id"])
        vcpu = cpu.get("vcpuCount", "?")
        comp = f"CPU {cid} ({vcpu}vCPU)"
    else:
        comp = "unknown"
    cloud = str(p.get("cloud") or "")
    status = str(p.get("status") or "")
    cost = float(p.get("cost") or 0.0)
    if status in ("PROVISIONING", "STARTING", "RUNNING"):
        total_cost += cost
    print(fmt.format(pid, name, comp[:27], cloud, status, f"${cost:.3f}/hr"))
print("-" * 108)
print(f"Active pods: {len(pods)} | Est. active compute burn: ${total_cost:.3f}/hr")
'
}

cmd_kill_all() {
  load_api_key
  local json_out pod_ids pid code count=0
  json_out=$(fetch_all_pods_json)
  mapfile -t pod_ids < <(printf '%s' "$json_out" | python3 -c '
import json, sys
for p in json.load(sys.stdin).get("pods", []):
    pid = p.get("id")
    if pid and p.get("status") != "TERMINATED":
        pname = p.get("name", "")
        pstat = p.get("status", "")
        print(f"{pid}\t{pname}\t{pstat}")
')
  if [ "${#pod_ids[@]}" -eq 0 ]; then
    echo "No active RunPod pods to terminate."
    return 0
  fi
  for entry in "${pod_ids[@]}"; do
    IFS=$'\t' read -r pid pname pstatus <<< "$entry"
    code=$(delete_pod_api "$pid")
    echo "[kill-all] DELETE /v2/pods/${pid} (${pname}, was ${pstatus}) -> HTTP ${code}"
    count=$((count + 1))
  done
  echo "Terminated ${count} pod(s)."
}

build_container_startup_script() {
  cat << 'CONTAINER_SH'
set -euo pipefail
cleanup() {
  local rc=$?
  echo "[container] EXIT trap triggered (rc=${rc}); self-terminating pod ${RUNPOD_POD_ID:-unknown}..."
  if [ -n "${RUNPOD_POD_ID:-}" ] && [ -n "${RUNPOD_API_KEY:-}" ]; then
    curl -sS -m 15 -X DELETE \
      -H "Authorization: Bearer ${RUNPOD_API_KEY}" \
      "https://api.runpod.io/v2/pods/${RUNPOD_POD_ID}" >/dev/null 2>&1 || true
  fi
  exit "${rc}"
}
trap cleanup EXIT

export STUDIO_WORK_ROOT="${STUDIO_WORK_ROOT:-/workspace/runpod_work}"
mkdir -p "${STUDIO_WORK_ROOT}/scripts" /root/.config/rclone
chmod 700 /root/.config/rclone

if ! command -v curl >/dev/null 2>&1; then
  DEBIAN_FRONTEND=noninteractive apt-get -qq update && DEBIAN_FRONTEND=noninteractive apt-get -qq install -y curl ca-certificates
fi

if ! command -v rclone >/dev/null 2>&1; then
  echo "[container] Installing rclone..."
  if command -v apt-get >/dev/null 2>&1; then
    DEBIAN_FRONTEND=noninteractive apt-get -qq update || true
    DEBIAN_FRONTEND=noninteractive apt-get -qq install -y rclone || true
  fi
fi
if ! command -v rclone >/dev/null 2>&1; then
  python3 - "${STUDIO_WORK_ROOT}" << 'PY_RCLONE'
import glob, os, shutil, sys, urllib.request, zipfile
wr = sys.argv[1]
zp = os.path.join(wr, "rclone.zip")
ed = os.path.join(wr, "rclone_ext")
urllib.request.urlretrieve("https://downloads.rclone.org/rclone-current-linux-amd64.zip", zp)
with zipfile.ZipFile(zp) as z:
    z.extractall(ed)
bins = glob.glob(os.path.join(ed, "rclone-*", "rclone"))
assert bins, "rclone binary missing in archive"
shutil.copy2(bins[0], "/usr/local/bin/rclone")
os.chmod("/usr/local/bin/rclone", 0o755)
shutil.rmtree(ed, ignore_errors=True)
os.remove(zp)
PY_RCLONE
fi

python3 - << 'PY_CONF'
import base64, os
b64 = os.environ.get("RCLONE_CONF_B64", "").strip()
assert b64, "RCLONE_CONF_B64 missing in container environment"
raw = base64.b64decode(b64)
p = "/root/.config/rclone/rclone.conf"
fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "wb") as f:
    f.write(raw)
PY_CONF
export RCLONE_CONFIG="/root/.config/rclone/rclone.conf"

echo "[container] Pulling runpod_worker.py from gdrive:Studio/scripts/..."
rclone copyto "gdrive:Studio/scripts/runpod_worker.py" "${STUDIO_WORK_ROOT}/scripts/runpod_worker.py"

WORKER_ARGS=(--mode "${RUNPOD_MODE}" --job-id "${RUNPOD_JOB_ID}" --work-root "${STUDIO_WORK_ROOT}")
[ -n "${RUNPOD_PREFIX:-}" ] && WORKER_ARGS+=(--prefix "${RUNPOD_PREFIX}")
[ -n "${RUNPOD_JOB_JSON:-}" ] && WORKER_ARGS+=(--job-json "${RUNPOD_JOB_JSON}")

python3 -u "${STUDIO_WORK_ROOT}/scripts/runpod_worker.py" "${WORKER_ARGS[@]}"
CONTAINER_SH
}

build_pod_payload_json() {
  local pod_name="$1"
  local gpu_id="$2"
  local mode="$3"
  local job_id="$4"
  local prefix="$5"
  local job_json="$6"
  local redact="$7"
  local rclone_conf_path="$8"
  local startup_cmd
  startup_cmd=$(build_container_startup_script)

  python3 - "$pod_name" "$DEFAULT_IMAGE" "$CLOUD_TIER" "$gpu_id" "$DEFAULT_DISK_GB" \
    "$mode" "$job_id" "$prefix" "$job_json" "$redact" "$rclone_conf_path" "$startup_cmd" << 'PY_PAYLOAD'
import base64, json, os, sys

(
    pod_name, image, cloud, gpu_id, disk_gb,
    mode, job_id, prefix, job_json, redact, rclone_conf_path, startup_cmd
) = sys.argv[1:13]

if redact == "1":
    api_key_val = "<REDACTED_RUNPOD_API_KEY>"
    rclone_b64_val = "<REDACTED_RCLONE_CONF_B64>"
else:
    api_key_val = os.environ["RUNPOD_API_KEY"]
    with open(rclone_conf_path, "rb") as f:
        rclone_b64_val = base64.b64encode(f.read()).decode("ascii")

payload = {
    "name": pod_name,
    "image": image,
    "cloud": cloud,
    "gpu": {
        "id": gpu_id,
        "count": 1,
    },
    "disk": int(disk_gb),
    "startJupyter": False,
    "startSsh": False,
    "restarts": {
        "policy": "NEVER",
        "terminateOnExit": True,
    },
    "entrypoint": ["/bin/bash", "-c"],
    "cmd": [startup_cmd],
    "env": {
        "RUNPOD_API_KEY": api_key_val,
        "RCLONE_CONF_B64": rclone_b64_val,
        "RUNPOD_JOB_ID": job_id,
        "RUNPOD_MODE": mode,
        "RUNPOD_PREFIX": prefix,
        "RUNPOD_JOB_JSON": job_json,
        "STUDIO_WORK_ROOT": "/workspace/runpod_work",
        "PYTHONUNBUFFERED": "1",
        "HF_HUB_DISABLE_TELEMETRY": "1",
    },
}

# Validate against RunPod REST API v2 rules before emitting
assert payload["name"], "name is required"
assert payload["image"], "image is required"
assert payload["cloud"] in ("COMMUNITY", "SECURE"), f"invalid cloud: {payload['cloud']}"
assert payload["gpu"]["id"] and payload["gpu"]["count"] >= 1, "gpu.id and gpu.count>=1 required"
assert payload["disk"] >= 1, "ephemeral disk must be >= 1 GB"
assert "mounts" not in payload, "mounts must be omitted (zero idle paid network volume)"
assert payload["restarts"]["policy"] == "NEVER" and "max" not in payload["restarts"], "restarts.max forbidden with NEVER"
assert payload["restarts"]["terminateOnExit"] is True, "terminateOnExit must be true"
assert "trap cleanup EXIT" in startup_cmd and "DELETE" in startup_cmd and "api.runpod.io/v2/pods/" in startup_cmd

print(json.dumps(payload, indent=2 if redact == "1" else None))
PY_PAYLOAD
}

start_sse_log_stream() {
  local pod_id="$1"
  python3 -u - "$API_BASE" "$pod_id" << 'PY_SSE' &
import json, os, signal, subprocess, sys, time

api_base, pod_id = sys.argv[1], sys.argv[2]
api_key = os.environ["RUNPOD_API_KEY"]
child = None
stopping = False

def handle_sig(signum, frame):
    global stopping
    stopping = True
    if child is not None and child.poll() is None:
        try:
            child.terminate()
        except Exception:
            pass
    sys.exit(0)

signal.signal(signal.SIGTERM, handle_sig)
signal.signal(signal.SIGINT, handle_sig)

last_event_id = ""
retries = 0

while not stopping and retries < 6:
    url = f"{api_base}/pods/{pod_id}/logs?tail=200"
    cmd = [
        "curl", "-sS", "-N", "--no-buffer",
        "--connect-timeout", "15",
        "-H", f"Authorization: Bearer {api_key}",
        "-H", "Accept: text/event-stream",
    ]
    if last_event_id:
        cmd += ["-H", f"Last-Event-ID: {last_event_id}"]
    cmd.append(url)

    child = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        bufsize=1,
    )
    got_line = False
    assert child.stdout is not None
    try:
        for raw in child.stdout:
            if stopping:
                break
            line = raw.rstrip("\r\n")
            if not line or line.startswith(":"):
                continue
            if line.startswith("id:"):
                last_event_id = line[3:].strip()
                continue
            if line.startswith("data:"):
                got_line = True
                retries = 0
                payload_str = line[5:].strip()
                try:
                    ev = json.loads(payload_str)
                    ts = str(ev.get("ts") or "")
                    if "T" in ts:
                        ts = ts.split("T", 1)[1].rstrip("Z")[:8]
                    src = str(ev.get("source") or "pod")
                    msg = str(ev.get("line") or "")
                    if msg:
                        print(f"[log {ts or '--:--:--'} {src}] {msg}", flush=True)
                except Exception:
                    if payload_str:
                        print(f"[log] {payload_str}", flush=True)
    finally:
        if child is not None and child.poll() is None:
            try:
                child.terminate()
            except Exception:
                pass
            try:
                child.wait(timeout=2)
            except Exception:
                child.kill()
        child = None

    if stopping:
        break
    retries += 1
    time.sleep(3 if got_line else 5)
PY_SSE
  SSE_PID=$!
}

download_artifacts() {
  local mode="$1"
  local prefix="$2"
  local status_json="$3"

  echo ""
  echo "=== Downloading finished artifacts (non-destructive rclone copy) ==="
  local remote_dir outputs_list rel_item base_name downloaded=()
  remote_dir=$(printf '%s' "$status_json" | python3 -c 'import json,sys
try: print(json.load(sys.stdin).get("remote_dir") or "gdrive:Studio/exports")
except Exception: print("gdrive:Studio/exports")')

  mapfile -t outputs_list < <(printf '%s' "$status_json" | python3 -c 'import json,sys
try:
    for item in json.load(sys.stdin).get("outputs") or []:
        if item:
            print(item)
except Exception:
    pass')

  if [ "${#outputs_list[@]}" -eq 0 ] && [ "$mode" = "subs" ] && [ -n "$prefix" ]; then
    outputs_list=("${prefix}.srt" "${prefix}_styled.ass")
  fi

  for rel_item in "${outputs_list[@]}"; do
    [ -n "$rel_item" ] || continue
    base_name=$(basename "$rel_item")
    rclone copy "${remote_dir%/}/${rel_item}" "$TMP_DIR/" -P || {
      sleep 2
      rclone copy "${remote_dir%/}/${rel_item}" "$TMP_DIR/" -P
    }
    if [ -f "$TMP_DIR/$base_name" ]; then
      if [ "$mode" = "movie" ] && [ -n "$prefix" ]; then
        local movie_clips_dir="$TMP_DIR/movie_work/${prefix}/04_clips_raw"
        mkdir -p "$movie_clips_dir"
        mv -f "$TMP_DIR/$base_name" "$movie_clips_dir/$base_name"
        downloaded+=("$movie_clips_dir/$base_name")
      else
        cp -f "$TMP_DIR/$base_name" "$EXPORT_DIR/$base_name"
        downloaded+=("$TMP_DIR/$base_name" "$EXPORT_DIR/$base_name")
      fi
    fi
  done

  if [ "${#downloaded[@]}" -gt 0 ]; then
    echo "Saved artifacts to ~/studio/tmp/ and ~/storage/downloads/Studio_Exports/:"
    ls -lh "${downloaded[@]}"
  else
    echo "WARN: No output artifacts listed in .runpod_status.json." >&2
  fi
}

cmd_run_job() {
  local mode="$1"
  local arg1="${2:-}"
  local prefix=""
  local job_json_arg=""
  local job_json_remote=""

  case "$mode" in
    subs|full25d)
      prefix="$arg1"
      if [ -z "$prefix" ] && [ -f "$INBOX_DIR/job.json" ]; then
        prefix=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("output_prefix") or "Video")' "$INBOX_DIR/job.json")
      fi
      if [ -z "$prefix" ]; then
        echo "ERROR: $mode requires <Prefix> (or output_prefix in ~/studio/inbox/job.json)." >&2
        exit 1
      fi
      ;;
    images)
      job_json_arg="$arg1"
      if [ -z "$job_json_arg" ]; then
        echo "ERROR: images requires <JobJson> (local file path or gdrive:... path)." >&2
        exit 1
      fi
      if [ -f "$job_json_arg" ]; then
        job_json_remote="gdrive:Studio/inbox/$(basename "$job_json_arg")"
      else
        job_json_remote="$job_json_arg"
      fi
      ;;
    movie)
      job_json_arg="${arg1:-$TMP_DIR/movie_job.json}"
      if [ -z "$job_json_arg" ]; then
        echo "ERROR: movie requires <JobJson> (local file path or gdrive:... path)." >&2
        exit 1
      fi
      if [ -f "$job_json_arg" ]; then
        local movie_meta movie_drive_root has_ltx has_s2v
        movie_meta=$(python3 -c 'import json,sys
d = json.load(open(sys.argv[1]))
slug = d.get("slug") or "movie"
root = (d.get("drive_root") or f"gdrive:Studio/movies/{slug}").rstrip("/")
shots = [s for s in d.get("shots", []) if s.get("approved", True)]
has_ltx = "1" if any(s.get("render_tier") == "ltx25_av" for s in shots) else "0"
has_s2v = "1" if any(s.get("render_tier") == "wan22_s2v" for s in shots) else "0"
print(f"{slug}|{root}|{has_ltx}|{has_s2v}")' "$job_json_arg")
        IFS='|' read -r prefix movie_drive_root has_ltx has_s2v <<< "$movie_meta"
        job_json_remote="${movie_drive_root}/movie_job.json"
        if [ -z "${RUNPOD_DISK_GB:-}" ]; then
          if [ "$has_s2v" = "1" ]; then
            DEFAULT_DISK_GB=140
          elif [ "$has_ltx" = "1" ]; then
            DEFAULT_DISK_GB=120
          else
            DEFAULT_DISK_GB=80
          fi
        fi
      else
        job_json_remote="$job_json_arg"
        [ -z "${RUNPOD_DISK_GB:-}" ] && DEFAULT_DISK_GB=100
      fi
      ;;
  esac

  local rclone_conf_path
  rclone_conf_path=$(discover_rclone_conf)

  local ts job_id slug_clean pod_name
  ts=$(date -u +%Y%m%d_%H%M%S)
  job_id="rp_${mode}_${ts}"
  slug_clean=$(printf '%s' "${prefix:-$(basename "${job_json_arg:-img}" .json)}" | tr '[:upper:]' '[:lower:]' | tr -cs 'a-z0-9-' '-' | sed 's/^-//;s/-$//' | cut -c1-24)
  pod_name="studio-${mode}-${slug_clean:-job}-${ts}"

  # Split --gpu CSV into array
  local gpu_list=() item trimmed
  IFS=',' read -r -a raw_gpus <<< "$GPU_CHAIN"
  for item in "${raw_gpus[@]}"; do
    trimmed=$(printf '%s' "$item" | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')
    [ -n "$trimmed" ] && gpu_list+=("$trimmed")
  done
  if [ "${#gpu_list[@]}" -eq 0 ]; then
    echo "ERROR: --gpu list is empty." >&2
    exit 1
  fi

  if [ "$DRY_RUN" -eq 1 ]; then
    local key_status="missing"
    if [ -n "${RUNPOD_API_KEY:-}" ]; then
      key_status="loaded from environment (redacted)"
    elif [ -f "$SECRETS_FILE" ]; then
      key_status="available via ~/.studio_secrets (redacted)"
    fi
    echo "=================================================================="
    echo "  RUNPOD API v2 DRY-RUN (NO POD CREATED, NO DRIVE WRITES)"
    echo "=================================================================="
    echo "  Endpoint     : POST ${API_BASE}/pods"
    echo "  Mode         : ${mode}"
    [ -n "$prefix" ] && echo "  Prefix       : ${prefix}"
    [ -n "$job_json_remote" ] && echo "  Job JSON     : ${job_json_remote}"
    echo "  Job ID       : ${job_id}"
    echo "  Image        : ${DEFAULT_IMAGE}"
    echo "  Cloud Tier   : ${CLOUD_TIER}"
    echo "  GPU Chain    : ${GPU_CHAIN}"
    echo "  Ephemeral    : ${DEFAULT_DISK_GB} GB container disk (0 GB persistent/network volume)"
    echo "  Watchdog     : ${MAX_MINS} min hard timeout + INT/TERM/EXIT traps + in-container EXIT trap"
    echo "  Auto-Render  : ${AUTO_RENDER}"
    echo "  API Key      : ${key_status}"
    echo "  rclone.conf  : found at ${rclone_conf_path} (redacted)"
    if [ -f "$TMP_DIR/runpod_gpus_sample.json" ]; then
      python3 - "$TMP_DIR/runpod_gpus_sample.json" "$CLOUD_TIER" "${gpu_list[@]}" << 'PY_GPU_CHK'
import json, sys
cat_path, cloud = sys.argv[1], sys.argv[2].lower()
gpus = {g["id"]: g for g in json.load(open(cat_path)).get("gpus", [])}
print("  Catalog Check:")
for gid in sys.argv[3:]:
    g = gpus.get(gid)
    if not g:
        print(f"    - {gid}: NOT IN CACHED CATALOG")
    else:
        avail = g.get(cloud, False)
        price = (g.get("price") or {}).get(cloud, 0)
        mem = g.get("memory", "?")
        print(f"    - {gid}: {mem}GB VRAM | {cloud}={avail} | ${price}/hr")
PY_GPU_CHK
    fi
    echo "=================================================================="
    echo "Validated POST ${API_BASE}/pods payload (primary GPU: ${gpu_list[0]}):"
    build_pod_payload_json "$pod_name" "${gpu_list[0]}" "$mode" "$job_id" "$prefix" "$job_json_remote" "1" "$rclone_conf_path"
    return 0
  fi

  load_api_key
  trap cleanup_on_exit INT TERM EXIT

  echo "=== [1/4] Syncing studio scripts & job inputs to Google Drive (non-destructive) ==="
  rclone copy "$SCRIPTS_DIR/" "gdrive:Studio/scripts/" \
    --filter "- __pycache__/**" --filter "+ *.py" --filter "- *" -P

  if [ "$mode" = "subs" ] || [ "$mode" = "full25d" ]; then
    if [ -d "$INBOX_DIR" ]; then
      rclone copy "$INBOX_DIR/" "gdrive:Studio/inbox/" --exclude ".*_status.json" -P
    fi
  elif [ "$mode" = "images" ] && [ -f "$job_json_arg" ]; then
    rclone copyto "$job_json_arg" "$job_json_remote" -P
  elif [ "$mode" = "movie" ] && [ -f "$job_json_arg" ]; then
    rclone copyto "$job_json_arg" "$job_json_remote" -P
    local kf_local="$TMP_DIR/movie_work/${prefix}/03_keyframes"
    if [ -d "$kf_local" ]; then
      rclone copy "$kf_local/" "${job_json_remote%/movie_job.json}/03_keyframes/" -P
    fi
    local sox_local="$TMP_DIR/movie_work/${prefix}/02_audio_sox"
    if [ -d "$sox_local" ]; then
      rclone copy "$sox_local/" "${job_json_remote%/movie_job.json}/02_audio_sox/" -P
    fi
  fi

  local status_local="$TMP_DIR/.runpod_status.json"
  python3 - "$status_local" "$job_id" "$mode" "$prefix" << 'PY_STAMP'
import datetime, json, sys
out_p, jid, mode, pref = sys.argv[1:5]
payload = {
    "job_id": jid,
    "pod_id": "",
    "mode": mode,
    "output_prefix": pref,
    "stage": "queued",
    "state": "queued",
    "detail": "Provisioning RunPod v2 GPU pod",
    "engine": "runpod_v2",
    "updated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
}
with open(out_p, "w", encoding="utf-8") as f:
    json.dump(payload, f, indent=2)
    f.write("\n")
PY_STAMP
  rclone copyto "$status_local" "$STATUS_REMOTE" -P

  echo "=== [2/4] Creating RunPod v2 Pod (cloud=${CLOUD_TIER}, disk=${DEFAULT_DISK_GB}GB ephemeral) ==="
  local chosen_gpu="" create_resp create_code create_body
  for gid in "${gpu_list[@]}"; do
    echo "-> Trying GPU: ${gid} (${CLOUD_TIER})..."
    create_resp=$(
      build_pod_payload_json "$pod_name" "$gid" "$mode" "$job_id" "$prefix" "$job_json_remote" "0" "$rclone_conf_path" \
        | curl -sS -w "\n%{http_code}" -X POST \
            -H "Authorization: Bearer ${RUNPOD_API_KEY}" \
            -H "Content-Type: application/json" \
            -H "Accept: application/json" \
            --data-binary @- \
            "${API_BASE}/pods"
    )
    create_code=$(printf '%s' "$create_resp" | tail -n 1)
    create_body=$(printf '%s' "$create_resp" | sed '$d')
    if [ "$create_code" = "201" ] || [ "$create_code" = "200" ]; then
      ACTIVE_POD_ID=$(printf '%s' "$create_body" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("id",""))')
      if [ -n "$ACTIVE_POD_ID" ]; then
        chosen_gpu="$gid"
        local hourly_cost
        hourly_cost=$(printf '%s' "$create_body" | python3 -c 'import json,sys; c=json.load(sys.stdin).get("cost",0); print(f"${float(c):.3f}/hr")')
        echo "-> Created pod ${ACTIVE_POD_ID} on ${chosen_gpu} (${CLOUD_TIER}, ${hourly_cost})"
        break
      fi
    fi
    echo "-> Unavailable on ${gid} (HTTP ${create_code}): $(printf '%s' "$create_body" | tr '\n' ' ' | cut -c1-240)"
  done

  if [ -z "$ACTIVE_POD_ID" ]; then
    echo "ERROR: Could not provision pod on any GPU in chain: ${GPU_CHAIN}" >&2
    exit 1
  fi

  echo "=== [3/4] Streaming logs & supervising job ${job_id} (watchdog=${MAX_MINS}m) ==="
  local start_epoch max_secs now_epoch elapsed sse_started=0
  start_epoch=$(date +%s)
  max_secs=$((MAX_MINS * 60))

  local last_pod_status="" last_stage_sig="" job_result="" final_status_json="{}"
  local pod_resp pod_code pod_body pod_status status_json st_stage st_jid st_detail

  while true; do
    now_epoch=$(date +%s)
    elapsed=$((now_epoch - start_epoch))
    if [ "$elapsed" -ge "$max_secs" ]; then
      echo ""
      echo "ERROR: Hard watchdog timeout reached (${MAX_MINS} min). Force-terminating pod ${ACTIVE_POD_ID}!" >&2
      stop_sse_stream
      verify_pod_deleted "$ACTIVE_POD_ID"
      exit 124
    fi

    pod_resp=$(api_get "/pods/${ACTIVE_POD_ID}" 2>/dev/null || printf '{}\n000')
    pod_code=$(printf '%s' "$pod_resp" | tail -n 1)
    pod_body=$(printf '%s' "$pod_resp" | sed '$d')

    if [ "$pod_code" = "404" ]; then
      pod_status="TERMINATED"
      POD_DELETED=1
    elif [ "$pod_code" = "200" ]; then
      pod_status=$(printf '%s' "$pod_body" | python3 -c 'import json,sys
try: print(json.load(sys.stdin).get("status","UNKNOWN"))
except Exception: print("UNKNOWN")')
    else
      pod_status="POLL_ERR_${pod_code}"
    fi

    if [ "$pod_status" != "$last_pod_status" ]; then
      echo "[$(date +%H:%M:%S)] pod=${ACTIVE_POD_ID} status=${pod_status} (elapsed=${elapsed}s)"
      last_pod_status="$pod_status"
    fi

    if [ "$pod_status" = "ERROR" ]; then
      echo "ERROR: Pod ${ACTIVE_POD_ID} entered ERROR state!" >&2
      stop_sse_stream
      verify_pod_deleted "$ACTIVE_POD_ID"
      exit 1
    fi

    if [ "$sse_started" -eq 0 ] && { [ "$pod_status" = "STARTING" ] || [ "$pod_status" = "RUNNING" ]; }; then
      start_sse_log_stream "$ACTIVE_POD_ID"
      sse_started=1
    fi

    status_json=$(rclone cat "$STATUS_REMOTE" 2>/dev/null || echo "{}")
    IFS=$'\t' read -r st_stage st_jid st_detail < <(printf '%s' "$status_json" | python3 -c 'import json,sys
try:
    d = json.load(sys.stdin)
    c = lambda v: str(v or "").replace("\t", " ").replace("\n", " ")
    print(c(d.get("stage") or d.get("state") or "unknown") + "\t" + c(d.get("job_id") or "none") + "\t" + c(d.get("detail")))
except Exception:
    print("unknown\tnone\t")')

    if [ "$st_jid" = "$job_id" ]; then
      final_status_json="$status_json"
      if [ "${st_stage}|${st_detail}" != "$last_stage_sig" ]; then
        echo "[$(date +%H:%M:%S)] stage=${st_stage}${st_detail:+ | ${st_detail}}"
        last_stage_sig="${st_stage}|${st_detail}"
      fi
      if [ "$st_stage" = "completed" ]; then
        job_result="completed"
        break
      elif [ "$st_stage" = "failed" ]; then
        job_result="failed"
        break
      fi
    fi

    if [ "$pod_status" = "EXITED" ] || [ "$pod_status" = "TERMINATED" ]; then
      # Give Drive a brief settle window to observe final .runpod_status.json
      local settle_try
      for settle_try in 1 2 3; do
        sleep 3
        status_json=$(rclone cat "$STATUS_REMOTE" 2>/dev/null || echo "{}")
        IFS=$'\t' read -r st_stage st_jid st_detail < <(printf '%s' "$status_json" | python3 -c 'import json,sys
try:
    d = json.load(sys.stdin)
    c = lambda v: str(v or "").replace("\t", " ").replace("\n", " ")
    print(c(d.get("stage") or d.get("state") or "unknown") + "\t" + c(d.get("job_id") or "none") + "\t" + c(d.get("detail")))
except Exception:
    print("unknown\tnone\t")')
        if [ "$st_jid" = "$job_id" ]; then
          final_status_json="$status_json"
          if [ "$st_stage" = "completed" ]; then
            job_result="completed"
            break
          elif [ "$st_stage" = "failed" ]; then
            job_result="failed"
            break
          fi
        fi
      done
      [ -z "$job_result" ] && job_result="pod_exited"
      break
    fi

    sleep 8
  done

  echo "=== [4/4] Stopping log stream & verifying pod deletion ==="
  stop_sse_stream
  verify_pod_deleted "$ACTIVE_POD_ID"

  if [ "$job_result" != "completed" ]; then
    echo ""
    echo "=== RUNPOD JOB FAILED (${job_result}) ===" >&2
    printf '%s' "$final_status_json" | python3 -c 'import json,sys
try:
    d = json.loads(sys.stdin.read() or "{}")
    if d.get("error"): print("Error:", d["error"])
    if d.get("traceback"): print("\nTraceback:\n" + d["traceback"])
except Exception:
    pass' >&2
    exit 1
  fi

  download_artifacts "$mode" "$prefix" "$final_status_json"

  if [ "$mode" = "subs" ] && [ "$AUTO_RENDER" -eq 1 ]; then
    echo ""
    echo "=== --render enabled: invoking scripts/local_render.sh ${prefix} ==="
    "$SCRIPTS_DIR/local_render.sh" "$prefix"
  fi
}

case "$SUBCMD" in
  status)
    cmd_status
    ;;
  kill-all)
    cmd_kill_all
    ;;
  subs|images|full25d|movie)
    cmd_run_job "$SUBCMD" "${POS_ARGS[0]:-}"
    ;;
  *)
    echo "ERROR: Unknown subcommand: $SUBCMD" >&2
    usage >&2
    exit 1
    ;;
esac
