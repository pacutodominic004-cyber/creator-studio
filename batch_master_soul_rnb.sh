#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

RAW_DIR="${1:-/sdcard/Download/After_Nine_Raw}"
OUT_DIR="${2:-/sdcard/Download/After_Nine_Masters}"
INBOX="$HOME/studio/inbox"
mkdir -p "$OUT_DIR" "$INBOX"

shopt -s nullglob
FILES=("$RAW_DIR"/[0-9][0-9]_*.wav)
if [ "${#FILES[@]}" -eq 0 ]; then
  echo "ERROR: No 01_*.wav..12_*.wav files found in $RAW_DIR"
  echo "Run the 12-file copy block into $RAW_DIR first."
  exit 1
fi

termux-wake-lock
trap 'termux-wake-unlock 2>/dev/null || true' EXIT

is_valid_wav() {
  local wav="$1"
  [ -f "$wav" ] || return 1
  local dur
  dur="$(ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 "$wav" 2>/dev/null || echo 0)"
  awk -v d="${dur:-0}" 'BEGIN { exit !(d+0 >= 60.0) }'
}

IDX=0
TOTAL="${#FILES[@]}"
for f in "${FILES[@]}"; do
  IDX=$((IDX + 1))
  BASE="$(basename "$f" .wav)"
  SLUG="${BASE#[0-9][0-9]_}"
  DST_WAV="$OUT_DIR/${BASE}_SoulMaster_24bit_48000Hz.wav"
  INB_WAV="$INBOX/${SLUG}_Master.wav"

  if is_valid_wav "$DST_WAV"; then
    echo "=== [$IDX/$TOTAL] SKIP (already mastered): $BASE ==="
  else
    echo "================ [$IDX/$TOTAL] MASTERING: $BASE ================"
    bash "$HOME/studio/scripts/refine_soul_rnb.sh" "$f" "$OUT_DIR"
  fi

  cp -f "$DST_WAV" "$INB_WAV"
  rclone copyto "$INB_WAV" "gdrive:Studio/inbox/${SLUG}_Master.wav" --retries 5 -P
done

echo ""
echo "=== MASTERING COMPLETE ($TOTAL TRACKS IN NON-STOP MIX ORDER) ==="
ls -1 "$OUT_DIR"/*.wav
