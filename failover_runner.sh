#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

MODE="${1:-auto}"
INBOX="$HOME/studio/inbox"
STATUS_LOCAL="$INBOX/.job_status.json"
JOB_LOCAL="$INBOX/job.json"
DL_DIR="$HOME/storage/downloads/Studio_Exports"
META="$HOME/studio/kaggle_worker/kernel-metadata.json"
mkdir -p "$INBOX" "$DL_DIR"

if [ "$MODE" = "pull" ]; then
  rclone copyto gdrive:Studio/inbox/.job_status.json "$STATUS_LOCAL" 2>/dev/null || true
  if [ -f "$STATUS_LOCAL" ]; then
    STATE=$(python3 -c "import json; print(json.load(open('$STATUS_LOCAL')).get('state','unknown'))")
    ENG=$(python3 -c "import json; print(json.load(open('$STATUS_LOCAL')).get('engine','unknown'))")
    PFX=$(python3 -c "import json; print(json.load(open('$STATUS_LOCAL')).get('output_prefix',''))")
    if [ "$STATE" != "completed" ]; then
      echo "BLOCKED: Latest job is '$STATE' (engine: $ENG). Refusing to pull stale exports!"
      exit 1
    fi
    echo "Verified completed by $ENG for prefix '$PFX'. Downloading..."
    python3 "$HOME/studio/scripts/pull_resumable.py" "$PFX"
    ls -lh "$DL_DIR/${PFX}"*
  else
    rclone copy gdrive:Studio/exports/ "$DL_DIR/" --transfers 1 --multi-thread-streams 0 --retries 10 -P
  fi
  exit 0
fi

JOB_ID="$(date +%Y%m%d_%H%M%S)"
[ -f "$JOB_LOCAL" ] || echo '{"output_prefix":"Track","use_demucs_align":true,"whisper_model":"large-v3-turbo"}' > "$JOB_LOCAL"
PFX=$(python3 -c "import json; p='$JOB_LOCAL'; d=json.load(open(p)); d['job_id']='$JOB_ID'; json.dump(d,open(p,'w'),indent=2); print(d.get('output_prefix','Track'))")
python3 -c "import json; json.dump({'job_id':'$JOB_ID','output_prefix':'$PFX','state':'queued','engine':'none'},open('$STATUS_LOCAL','w'),indent=2)"

echo "=== Pushing job $JOB_ID ($PFX) to gdrive:Studio/inbox/ ==="
rclone copy "$INBOX/" gdrive:Studio/inbox/ --transfers 1 --retries 10 -P

if [ "$MODE" = "auto" ]; then
  echo "=== Waiting up to 120s for Colab to claim job $JOB_ID ==="
  CLAIMED=0
  for i in $(seq 1 12); do
    sleep 10
    rclone copyto gdrive:Studio/inbox/.job_status.json "$STATUS_LOCAL" 2>/dev/null || true
    STATE=$(python3 -c "import json; d=json.load(open('$STATUS_LOCAL')); print(d.get('state','') if str(d.get('job_id'))=='$JOB_ID' else '')" 2>/dev/null || true)
    if [ "$STATE" = "running" ] || [ "$STATE" = "completed" ]; then
      CLAIMED=1
      echo "Colab claimed job $JOB_ID ($STATE)! Monitoring..."
      break
    elif [ "$STATE" = "failed" ]; then
      echo "Colab reported failure on job $JOB_ID. Failing over to Kaggle..."
      break
    fi
    echo "  [$((i*10))s/120s] Still queued..."
  done

  if [ "$CLAIMED" -eq 1 ]; then
    while true; do
      sleep 15
      rclone copyto gdrive:Studio/inbox/.job_status.json "$STATUS_LOCAL" 2>/dev/null || true
      STATE=$(python3 -c "import json; d=json.load(open('$STATUS_LOCAL')); print(d.get('state',''))" 2>/dev/null || true)
      echo "  [Colab] State: $STATE"
      [ "$STATE" = "completed" ] && exec bash "$0" pull
      [ "$STATE" = "failed" ] && { echo "Colab failed mid-run! Failing over to Kaggle..."; break; }
    done
  fi
fi

SLUG=$(python3 -c "import json; print(json.load(open('$META'))['id'])")
echo "=== Launching Headless Kaggle GPU Worker ($SLUG) for job $JOB_ID ==="
kaggle kernels push -p "$HOME/studio/kaggle_worker"
while true; do
  sleep 20
  rclone copyto gdrive:Studio/inbox/.job_status.json "$STATUS_LOCAL" 2>/dev/null || true
  STATE=$(python3 -c "import json; d=json.load(open('$STATUS_LOCAL')); print(d.get('state','') if str(d.get('job_id'))=='$JOB_ID' else 'queued')" 2>/dev/null || echo "queued")
  KSTAT=$(kaggle kernels status "$SLUG" 2>/dev/null || echo "checking")
  echo "  [Kaggle] Job: $STATE | Kernel: $KSTAT"
  [ "$STATE" = "completed" ] && exec bash "$0" pull
  if [ "$STATE" = "failed" ] || echo "$KSTAT" | grep -qi "error"; then
    echo "ERROR: Kaggle worker failed. Pull logs with: kaggle kernels output $SLUG -p ~/studio/tmp"
    exit 1
  fi
done
