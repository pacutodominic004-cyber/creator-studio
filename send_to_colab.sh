#!/usr/bin/env bash
set -euo pipefail

STUDIO_DIR="$HOME/studio"
INBOX_DIR="$STUDIO_DIR/inbox"
SCRIPTS_DIR="$STUDIO_DIR/scripts"
TMP_DIR="$STUDIO_DIR/tmp"
EXPORT_DIR="$HOME/storage/downloads/Studio_Exports"
NB_LOCAL="$TMP_DIR/Colab_1Tap_Runner.ipynb"
NB_REMOTE="gdrive:Studio/Colab_1Tap_Runner.ipynb"

mkdir -p "$TMP_DIR" "$EXPORT_DIR"

if [ ! -f "$INBOX_DIR/job.json" ]; then
  echo "ERROR: $INBOX_DIR/job.json not found."
  exit 1
fi

# Read active job_id and prefix (keeps Kaggle & Colab synced on the exact same job)
read -r TARGET_JOB_ID PREFIX < <(python3 - "$INBOX_DIR/job.json" << 'PY_READ'
import json, sys
with open(sys.argv[1], encoding="utf-8") as f:
    j = json.load(f)
print(str(j.get("job_id", "manual")), str(j.get("output_prefix", "No_Rush")))
PY_READ
)

echo "=== [1/4] Syncing Wave 1 scripts & inbox ($PREFIX / $TARGET_JOB_ID) to Drive ==="
rclone copy "$SCRIPTS_DIR/" gdrive:Studio/scripts/ --filter "- __pycache__/**" --filter "+ *.py" --filter "- *" -P
rclone copy "$INBOX_DIR/" gdrive:Studio/inbox/ -P

echo "=== [2/4] Building 1-Tap T4 GPU Colab Notebook ==="
python3 - "$NB_LOCAL" << 'PY_NB'
import json, sys

cell_code = [
    "import datetime, json, os, subprocess, sys\n",
    "from google.colab import drive\n",
    "\n",
    "if not os.path.exists('/content/drive/MyDrive'):\n",
    "    drive.mount('/content/drive')\n",
    "\n",
    "STUDIO = '/content/drive/MyDrive/Studio'\n",
    "JOB_PATH = f'{STUDIO}/inbox/job.json'\n",
    "STATUS_PATH = f'{STUDIO}/inbox/.job_status.json'\n",
    "SCRIPT_PATH = f'{STUDIO}/scripts/colab_autopilot.py'\n",
    "\n",
    "with open(JOB_PATH, encoding='utf-8') as f:\n",
    "    job = json.load(f)\n",
    "job_id = str(job.get('job_id', 'manual'))\n",
    "prefix = job.get('output_prefix', 'No_Rush')\n",
    "\n",
    "def write_status(state, error=None):\n",
    "    payload = {\n",
    "        'job_id': job_id,\n",
    "        'output_prefix': prefix,\n",
    "        'state': state,\n",
    "        'engine': 'colab',\n",
    "        'updated_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),\n",
    "    }\n",
    "    if error:\n",
    "        payload['error'] = str(error)[:500]\n",
    "    with open(STATUS_PATH, 'w', encoding='utf-8') as f:\n",
    "        json.dump(payload, f, indent=2)\n",
    "\n",
    "print(f'=== COLAB 1-TAP RUNNER | {prefix} (Job {job_id}) ===', flush=True)\n",
    "subprocess.run(['nvidia-smi', '--query-gpu=name,memory.total', '--format=csv,noheader'], check=False)\n",
    "write_status('running')\n",
    "\n",
    "try:\n",
    "    subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', 'demucs', 'stable-ts', 'faster-whisper'], check=True)\n",
    "    env = os.environ.copy()\n",
    "    env['STUDIO_MODE'] = 'drive'\n",
    "    env['PYTHONUNBUFFERED'] = '1'\n",
    "    subprocess.run([sys.executable, SCRIPT_PATH], env=env, check=True)\n",
    "    write_status('completed')\n",
    "    print(f'\\n=== COMPLETE: {prefix} exported to Drive. Switch back to Termux! ===', flush=True)\n",
    "except Exception as e:\n",
    "    write_status('failed', e)\n",
    "    print(f'\\n=== FAILED: {e} ===', flush=True)\n",
    "    raise\n",
]

nb = {
    "nbformat": 4,
    "nbformat_minor": 0,
    "metadata": {
        "colab": {"provenance": [], "gpuType": "T4"},
        "kernelspec": {"name": "python3", "display_name": "Python 3"},
        "language_info": {"name": "python"},
        "accelerator": "GPU",
    },
    "cells": [
        {
            "cell_type": "code",
            "execution_count": None,
            "metadata": {},
            "outputs": [],
            "source": cell_code,
        }
    ],
}

with open(sys.argv[1], "w", encoding="utf-8") as f:
    json.dump(nb, f, indent=2)
PY_NB

echo "=== [3/4] Uploading Notebook & Fetching Direct Colab Link ==="
rclone copyto "$NB_LOCAL" "$NB_REMOTE" -P

FILE_ID=$(rclone lsjson "$NB_REMOTE" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d[0]["ID"] if d else "")')
if [ -z "$FILE_ID" ]; then
  echo "ERROR: Could not fetch Google Drive File ID for $NB_REMOTE"
  exit 1
fi

COLAB_URL="https://colab.research.google.com/drive/${FILE_ID}"

echo ""
echo "=================================================================="
echo "  OPEN THIS LINK IN CHROME & TAP PLAY (▶) ON THE SINGLE CELL:"
echo "  $COLAB_URL"
echo "=================================================================="
echo "  (T4 GPU is already pre-selected. Approve Drive access once, then"
echo "   switch back to Termux — auto-download will run when finished.)"
echo ""
echo "=== [4/4] Watching Drive for Colab completion (Ctrl+C to stop) ==="

while true; do
  STATUS_JSON=$(rclone cat gdrive:Studio/inbox/.job_status.json 2>/dev/null || echo "{}")
  read -r ST ENG JID < <(printf '%s' "$STATUS_JSON" | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
    print(d.get("state", "unknown"), d.get("engine", "none"), d.get("job_id", "none"))
except Exception:
    print("unknown none none")
')
  echo "[$(date +%H:%M:%S)] state=$ST | engine=$ENG | job=$JID"

  if [ "$ST" = "completed" ] && [ "$JID" = "$TARGET_JOB_ID" ]; then
    echo ""
    echo "=== RENDER COMPLETE ($ENG)! Pulling ${PREFIX}* to Downloads/Studio_Exports ==="
    rclone copy gdrive:Studio/exports/ "$EXPORT_DIR/" --include "${PREFIX}*" -P
    ls -lh "$EXPORT_DIR/${PREFIX}"*
    echo "=== ALL DONE! File is ready in My Files -> Downloads -> Studio_Exports ==="
    break
  elif [ "$ST" = "failed" ] && [ "$JID" = "$TARGET_JOB_ID" ]; then
    echo ""
    echo "=== RENDER FAILED ($ENG) ==="
    printf '%s\n' "$STATUS_JSON"
    break
  fi
  sleep 20
done
