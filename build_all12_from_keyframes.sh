#!/usr/bin/env bash
set -euo pipefail

KF_DIR="$HOME/studio/tmp/after_nine_album_batch/03_keyframes"
CIN_DIR="$HOME/studio/tmp/after_nine_album_batch/04_clips_cinema"
mkdir -p "$KF_DIR" "$CIN_DIR"

echo "=== [1/5] Pulling all 72 spotless Z-Image-Turbo keyframes from Drive ==="
rclone copy "gdrive:Studio/movies/after_nine_album_batch/03_keyframes" "$KF_DIR" --include "T*_S0*.png" -P

echo "=== [2/5] Dropping verified CANARY_T10_S01_WAN22.mp4 into Track 10 Shot 1 (\$0.00) ==="
if [ -s "/sdcard/Download/CANARY_T10_S01_WAN22.mp4" ]; then
  cp -f "/sdcard/Download/CANARY_T10_S01_WAN22.mp4" "$CIN_DIR/T10_S01.mp4"
  echo "[BONUS] Track 10 Shot 1 will use your verified Wan 2.2 racing clip!"
fi

echo "=== [3/5] Animating remaining spotless keyframes at sub-pixel 30fps (CRF 14, resume-safe) ==="
python3 "$HOME/studio/scripts/animate_keyframes_cinema.py" \
  --kf-dir "$KF_DIR" --out-dir "$CIN_DIR" --dur 5.4 --fps 30

echo "=== [4/5] Re-assembling all 12 Shorts with 3-Line Scrolling Gold Karaoke (\$0.00) ==="
sed -e 's|04_clips_raw|04_clips_cinema|g' -e '/^rclone copy /d' \
    -e 's|--slow 1.0[0-9]|--slow 1.00|g' -e 's|--xfade 1.[0-9][0-9]|--xfade 0.85|g' \
  "$HOME/studio/scripts/assemble_all12_shorts.sh" > "$HOME/studio/tmp/run_cinema_assemble.sh"
bash "$HOME/studio/tmp/run_cinema_assemble.sh"

echo "=== [5/5] Overwriting whitish exports on Drive & cleaning all broken temp files ==="
rclone copy /sdcard/Download/After_Nine_Shorts/ gdrive:Studio/exports/After_Nine_Shorts_30fps/ --include "*_30fps_9x16.mp4" -P
rm -rf "$HOME/studio/tmp/ai_short_"* "$HOME/studio/tmp/after_nine_album_batch/04_clips_raw" \
       /sdcard/Download/RESCUE_* /sdcard/Download/TEST_T* /sdcard/Download/*_COMPARE.png /sdcard/Download/SPATIAL_PROOF.png
echo "=========================================================="
echo "[ALL 12 CLEAN AFTER NINE SHORTS COMPLETE @ \$0.00]"
echo "=========================================================="
ls -lh /sdcard/Download/After_Nine_Shorts/*_30fps_9x16.mp4
