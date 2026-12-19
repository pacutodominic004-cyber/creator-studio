#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

RAW_DIR="${1:-/sdcard/Download/Monate_Raw}"
OUT_DIR="${2:-/sdcard/Download/Monate_Masters}"
INBOX="$HOME/studio/inbox"
mkdir -p "$OUT_DIR" "$INBOX"

mapfile -t FILES < <(ls -1 "$RAW_DIR"/[0-9][0-9]_*.wav 2>/dev/null | sort)
[ "${#FILES[@]}" -ge 1 ] || { echo "No numbered WAVs found in $RAW_DIR"; exit 1; }

termux-wake-lock
trap 'termux-wake-unlock 2>/dev/null || true' EXIT

for f in "${FILES[@]}"; do
  base="$(basename "$f" .wav)"
  slug="${base#[0-9][0-9]_}"
  echo "================ MASTERING: $base ================"
  bash "$HOME/studio/scripts/refine_amapiano_yanos.sh" "$f" "$base"
  cp -f "/sdcard/Download/Masters/${base}_YanosMaster_24bit_48000Hz.wav" "$OUT_DIR/${base}.wav"
  cp -f "/sdcard/Download/Masters/${base}_YanosMaster_24bit_48000Hz.wav" "$INBOX/${slug}_Master.wav"
done

echo "=== SYNCING 12 MASTERED WAVS TO GOOGLE DRIVE (inbox/) ==="
rclone copy "$INBOX/" gdrive:Studio/inbox/ --include "*_Master.wav" --retries 10 --retries-sleep 5s -P
ls -lh "$OUT_DIR"/[0-9][0-9]_*.wav
