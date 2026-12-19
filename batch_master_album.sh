#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
shopt -s nullglob

RAW_DIR="${1:-/sdcard/Download/Album_Raw}"
OUT_DIR="${2:-/sdcard/Download/Album_Masters}"
mkdir -p "$RAW_DIR" "$OUT_DIR"

FILES=("$RAW_DIR"/0[1-6]_*.wav)
if [ "${#FILES[@]}" -eq 0 ]; then
  echo "No tracks found yet in $RAW_DIR"
  echo "Expected names: 01_We_Might_Just_Make_It.wav ... 06_Home_Isnt_A_Place.wav"
  exit 1
fi

for f in "${FILES[@]}"; do
  base="$(basename "${f%.*}")"
  echo "=== Mastering: $base ==="
  bash "$HOME/studio/scripts/refine_vintage_neosoul.sh" "$f" "$base"
  cp -f "/sdcard/Download/Masters/${base}_NeoSoulMaster_24bit_48000Hz.wav" "$OUT_DIR/${base}.wav"
done

echo "=== ALL ALBUM MASTERS READY ==="
ls -lh "$OUT_DIR"
