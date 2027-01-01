#!/usr/bin/env bash
set -euo pipefail

KF_DIR="$HOME/studio/tmp/after_nine_album_batch/03_keyframes"
CIN_DIR="$HOME/studio/tmp/after_nine_album_batch/04_clips_cinema"
HYB_DIR="$HOME/studio/tmp/after_nine_album_batch/04_clips_hybrid"
mkdir -p "$KF_DIR" "$HYB_DIR"

echo "=== [1/4] Rendering 16 Smart-Mix Wan 2.2 clips on NVIDIA A40 (~\$1.35, Gate 1+2 active) ==="
bash "$HOME/studio/scripts/runpod_runner.sh" movie "$HOME/studio/tmp/hybrid16_movie.json" \
  --cloud SECURE --max-mins 175 \
  --gpu "NVIDIA A40,NVIDIA L40S,NVIDIA RTX 6000 Ada Generation"

echo "=== [2/4] Building Hybrid clip pool (16 Wan 2.2 clips + 50 crisp 35mm photo clips) ==="
rclone copy "gdrive:Studio/movies/after_nine_hybrid16_clean/04_clips_raw" "$HYB_DIR" --include "*.mp4" -P

if [ -d "$CIN_DIR" ]; then
  for f in "$CIN_DIR"/T*_S0*.mp4; do
    [ -s "$f" ] || continue
    base="$(basename "$f")"
    case "$base" in T10_*) continue ;; esac
    [ -s "$HYB_DIR/$base" ] || cp -f "$f" "$HYB_DIR/$base"
  done
fi

rclone copy "gdrive:Studio/movies/after_nine_album_batch/03_keyframes" "$KF_DIR" --include "T*_S0*.png" -P
python3 "$HOME/studio/scripts/animate_keyframes_cinema.py" \
  --kf-dir "$KF_DIR" --out-dir "$HYB_DIR" \
  --tracks 01,02,03,04,05,06,07,08,09,11,12 --dur 5.4 --fps 30

echo "=== [3/4] Re-assembling 11 Hybrid Shorts (Tracks 01-09, 11, 12; Track 10 untouched) ==="
python3 - <<'PYEOF'
import re
from pathlib import Path
src = (Path.home() / "studio/scripts/assemble_all12_shorts.sh").read_text(encoding="utf-8")
src = src.replace("04_clips_raw", "04_clips_hybrid")
src = re.sub(r'^rclone copy .*$\n?', '', src, flags=re.M)
src = re.sub(r'TDIR="\$BY_TRACK/T10".*?\nfi\n?', '', src, flags=re.S)
src = re.sub(r'--slow 1\.0[0-9]*', '--slow 1.00', src)
src = re.sub(r'--xfade 1\.[0-9]+', '--xfade 0.85', src)
out = Path.home() / "studio/tmp/run_hybrid11_assemble.sh"
out.write_text(src, encoding="utf-8")
PYEOF
bash "$HOME/studio/tmp/run_hybrid11_assemble.sh"

echo "=== [4/4] Syncing all 12 Hybrid Shorts to Google Drive & verifying release queue ==="
rclone copy /sdcard/Download/After_Nine_Shorts/ gdrive:Studio/exports/After_Nine_Shorts_30fps/ --include "*_30fps_9x16.mp4" -P
rm -rf "$HOME/studio/tmp/ai_short_"*
python3 "$HOME/studio/scripts/release_manager.py" --status
echo "================================================================"
echo "[ALL 11 HYBRID SHORTS UPGRADED & SYNCED — TRACK 10 UNTOUCHED]"
echo "================================================================"
ls -lh /sdcard/Download/After_Nine_Shorts/*_30fps_9x16.mp4
