#!/usr/bin/env bash
set -euo pipefail
RAW_DIR="$HOME/studio/tmp/after_nine_album_batch/04_clips_raw"
BY_TRACK="$HOME/studio/tmp/after_nine_album_batch/by_track"
OUT_DIR="/sdcard/Download/After_Nine_Shorts"
mkdir -p "$RAW_DIR" "$BY_TRACK" "$OUT_DIR"
echo "=== Pulling completed CRF 14 / 30fps clips from Drive ==="
rclone copy "gdrive:Studio/movies/after_nine_album_batch/04_clips_raw" "$RAW_DIR" --include "*.mp4" -P

TDIR="$BY_TRACK/T01"
rm -rf "$TDIR" && mkdir -p "$TDIR"
for f in "$RAW_DIR"/T01_S0*.mp4; do [ -s "$f" ] && ln -sf "$f" "$TDIR/$(basename "$f")"; done
CNT=$(ls -1 "$TDIR"/T01_S0*.mp4 2>/dev/null | wc -l | tr -d " ")
if [ "$CNT" -ge 6 ]; then
  echo "=== [TRACK 01] Assembling 01_Dance_With_Me_Real_Slow_BALLROOM_SILHOUETTES_30fps_9x16.mp4 ($CNT/6 clips) ==="
  python3 "$HOME/studio/scripts/build_ai_lyric_short.py" 01 --clips "$TDIR" --dur 26.0 --fps 30 --slow 1.04 --xfade 1.0 --font-size 64 --out "$OUT_DIR/01_Dance_With_Me_Real_Slow_BALLROOM_SILHOUETTES_30fps_9x16.mp4"
else
  echo "[SKIP TRACK 01] Only $CNT/6 clips ready — re-run Stage 2 resume to finish."
fi

TDIR="$BY_TRACK/T02"
rm -rf "$TDIR" && mkdir -p "$TDIR"
for f in "$RAW_DIR"/T02_S0*.mp4; do [ -s "$f" ] && ln -sf "$f" "$TDIR/$(basename "$f")"; done
CNT=$(ls -1 "$TDIR"/T02_S0*.mp4 2>/dev/null | wc -l | tr -d " ")
if [ "$CNT" -ge 6 ]; then
  echo "=== [TRACK 02] Assembling 02_Dont_Go_Inside_Yet_MIDNIGHT_STREETCAR_30fps_9x16.mp4 ($CNT/6 clips) ==="
  python3 "$HOME/studio/scripts/build_ai_lyric_short.py" 02 --clips "$TDIR" --dur 26.0 --fps 30 --slow 1.0 --xfade 0.75 --font-size 64 --out "$OUT_DIR/02_Dont_Go_Inside_Yet_MIDNIGHT_STREETCAR_30fps_9x16.mp4"
else
  echo "[SKIP TRACK 02] Only $CNT/6 clips ready — re-run Stage 2 resume to finish."
fi

TDIR="$BY_TRACK/T03"
rm -rf "$TDIR" && mkdir -p "$TDIR"
for f in "$RAW_DIR"/T03_S0*.mp4; do [ -s "$f" ] && ln -sf "$f" "$TDIR/$(basename "$f")"; done
CNT=$(ls -1 "$TDIR"/T03_S0*.mp4 2>/dev/null | wc -l | tr -d " ")
if [ "$CNT" -ge 6 ]; then
  echo "=== [TRACK 03] Assembling 03_Come_Sit_Right_Here_ANALOG_STUDIO_LUXURY_30fps_9x16.mp4 ($CNT/6 clips) ==="
  python3 "$HOME/studio/scripts/build_ai_lyric_short.py" 03 --clips "$TDIR" --dur 26.0 --fps 30 --slow 1.06 --xfade 1.0 --font-size 64 --out "$OUT_DIR/03_Come_Sit_Right_Here_ANALOG_STUDIO_LUXURY_30fps_9x16.mp4"
else
  echo "[SKIP TRACK 03] Only $CNT/6 clips ready — re-run Stage 2 resume to finish."
fi

TDIR="$BY_TRACK/T04"
rm -rf "$TDIR" && mkdir -p "$TDIR"
for f in "$RAW_DIR"/T04_S0*.mp4; do [ -s "$f" ] && ln -sf "$f" "$TDIR/$(basename "$f")"; done
CNT=$(ls -1 "$TDIR"/T04_S0*.mp4 2>/dev/null | wc -l | tr -d " ")
if [ "$CNT" -ge 6 ]; then
  echo "=== [TRACK 04] Assembling 04_Call_Me_When_Youre_Free_GOLDEN_HOUR_TRAIN_30fps_9x16.mp4 ($CNT/6 clips) ==="
  python3 "$HOME/studio/scripts/build_ai_lyric_short.py" 04 --clips "$TDIR" --dur 26.0 --fps 30 --slow 1.0 --xfade 0.5 --font-size 64 --out "$OUT_DIR/04_Call_Me_When_Youre_Free_GOLDEN_HOUR_TRAIN_30fps_9x16.mp4"
else
  echo "[SKIP TRACK 04] Only $CNT/6 clips ready — re-run Stage 2 resume to finish."
fi

TDIR="$BY_TRACK/T05"
rm -rf "$TDIR" && mkdir -p "$TDIR"
for f in "$RAW_DIR"/T05_S0*.mp4; do [ -s "$f" ] && ln -sf "$f" "$TDIR/$(basename "$f")"; done
CNT=$(ls -1 "$TDIR"/T05_S0*.mp4 2>/dev/null | wc -l | tr -d " ")
if [ "$CNT" -ge 6 ]; then
  echo "=== [TRACK 05] Assembling 05_Still_Thinking_Bout_Last_Night_CANDLELIGHT_TO_DAWN_SILHOUETTES_30fps_9x16.mp4 ($CNT/6 clips) ==="
  python3 "$HOME/studio/scripts/build_ai_lyric_short.py" 05 --clips "$TDIR" --start 29.51 --dur 26.2 --fps 30 --slow 1.04 --xfade 0.9 --font-size 64 --out "$OUT_DIR/05_Still_Thinking_Bout_Last_Night_CANDLELIGHT_TO_DAWN_SILHOUETTES_30fps_9x16.mp4"
else
  echo "[SKIP TRACK 05] Only $CNT/6 clips ready — re-run Stage 2 resume to finish."
fi

TDIR="$BY_TRACK/T06"
rm -rf "$TDIR" && mkdir -p "$TDIR"
for f in "$RAW_DIR"/T06_S0*.mp4; do [ -s "$f" ] && ln -sf "$f" "$TDIR/$(basename "$f")"; done
CNT=$(ls -1 "$TDIR"/T06_S0*.mp4 2>/dev/null | wc -l | tr -d " ")
if [ "$CNT" -ge 6 ]; then
  echo "=== [TRACK 06] Assembling 06_Slow_Down_For_Me_LIQUID_GOLD_MACRO_30fps_9x16.mp4 ($CNT/6 clips) ==="
  python3 "$HOME/studio/scripts/build_ai_lyric_short.py" 06 --clips "$TDIR" --dur 26.0 --fps 30 --slow 1.08 --xfade 1.15 --font-size 64 --out "$OUT_DIR/06_Slow_Down_For_Me_LIQUID_GOLD_MACRO_30fps_9x16.mp4"
else
  echo "[SKIP TRACK 06] Only $CNT/6 clips ready — re-run Stage 2 resume to finish."
fi

TDIR="$BY_TRACK/T07"
rm -rf "$TDIR" && mkdir -p "$TDIR"
for f in "$RAW_DIR"/T07_S0*.mp4; do [ -s "$f" ] && ln -sf "$f" "$TDIR/$(basename "$f")"; done
CNT=$(ls -1 "$TDIR"/T07_S0*.mp4 2>/dev/null | wc -l | tr -d " ")
if [ "$CNT" -ge 6 ]; then
  echo "=== [TRACK 07] Assembling 07_Say_My_Name_Again_FLOATING_LANTERNS_LAKE_30fps_9x16.mp4 ($CNT/6 clips) ==="
  python3 "$HOME/studio/scripts/build_ai_lyric_short.py" 07 --clips "$TDIR" --dur 26.0 --fps 30 --slow 1.04 --xfade 1.0 --font-size 64 --out "$OUT_DIR/07_Say_My_Name_Again_FLOATING_LANTERNS_LAKE_30fps_9x16.mp4"
else
  echo "[SKIP TRACK 07] Only $CNT/6 clips ready — re-run Stage 2 resume to finish."
fi

TDIR="$BY_TRACK/T08"
rm -rf "$TDIR" && mkdir -p "$TDIR"
for f in "$RAW_DIR"/T08_S0*.mp4; do [ -s "$f" ] && ln -sf "$f" "$TDIR/$(basename "$f")"; done
CNT=$(ls -1 "$TDIR"/T08_S0*.mp4 2>/dev/null | wc -l | tr -d " ")
if [ "$CNT" -ge 6 ]; then
  echo "=== [TRACK 08] Assembling 08_Leave_Your_Coat_Right_Here_ARCHITECTURAL_HEARTH_30fps_9x16.mp4 ($CNT/6 clips) ==="
  python3 "$HOME/studio/scripts/build_ai_lyric_short.py" 08 --clips "$TDIR" --dur 26.0 --fps 30 --slow 1.06 --xfade 1.0 --font-size 64 --out "$OUT_DIR/08_Leave_Your_Coat_Right_Here_ARCHITECTURAL_HEARTH_30fps_9x16.mp4"
else
  echo "[SKIP TRACK 08] Only $CNT/6 clips ready — re-run Stage 2 resume to finish."
fi

TDIR="$BY_TRACK/T09"
rm -rf "$TDIR" && mkdir -p "$TDIR"
for f in "$RAW_DIR"/T09_S0*.mp4; do [ -s "$f" ] && ln -sf "$f" "$TDIR/$(basename "$f")"; done
CNT=$(ls -1 "$TDIR"/T09_S0*.mp4 2>/dev/null | wc -l | tr -d " ")
if [ "$CNT" -ge 6 ]; then
  echo "=== [TRACK 09] Assembling 09_You_Make_It_Easy_FLYING_BIRD_AERIAL_30fps_9x16.mp4 ($CNT/6 clips) ==="
  python3 "$HOME/studio/scripts/build_ai_lyric_short.py" 09 --clips "$TDIR" --dur 26.0 --fps 30 --slow 1.0 --xfade 0.5 --font-size 64 --out "$OUT_DIR/09_You_Make_It_Easy_FLYING_BIRD_AERIAL_30fps_9x16.mp4"
else
  echo "[SKIP TRACK 09] Only $CNT/6 clips ready — re-run Stage 2 resume to finish."
fi

TDIR="$BY_TRACK/T10"
rm -rf "$TDIR" && mkdir -p "$TDIR"
for f in "$RAW_DIR"/T10_S0*.mp4; do [ -s "$f" ] && ln -sf "$f" "$TDIR/$(basename "$f")"; done
CNT=$(ls -1 "$TDIR"/T10_S0*.mp4 2>/dev/null | wc -l | tr -d " ")
if [ "$CNT" -ge 6 ]; then
  echo "=== [TRACK 10] Assembling 10_Meet_Me_After_Nine_MIDNIGHT_RACING_CAR_30fps_9x16.mp4 ($CNT/6 clips) ==="
  python3 "$HOME/studio/scripts/build_ai_lyric_short.py" 10 --clips "$TDIR" --start 124.8 --dur 26.0 --fps 30 --slow 1.0 --xfade 0.45 --font-size 64 --out "$OUT_DIR/10_Meet_Me_After_Nine_MIDNIGHT_RACING_CAR_30fps_9x16.mp4"
else
  echo "[SKIP TRACK 10] Only $CNT/6 clips ready — re-run Stage 2 resume to finish."
fi

TDIR="$BY_TRACK/T11"
rm -rf "$TDIR" && mkdir -p "$TDIR"
for f in "$RAW_DIR"/T11_S0*.mp4; do [ -s "$f" ] && ln -sf "$f" "$TDIR/$(basename "$f")"; done
CNT=$(ls -1 "$TDIR"/T11_S0*.mp4 2>/dev/null | wc -l | tr -d " ")
if [ "$CNT" -ge 6 ]; then
  echo "=== [TRACK 11] Assembling 11_Nobody_Knows_Me_Like_You_MOONLIT_OCEAN_CLIFFS_30fps_9x16.mp4 ($CNT/6 clips) ==="
  python3 "$HOME/studio/scripts/build_ai_lyric_short.py" 11 --clips "$TDIR" --dur 26.0 --fps 30 --slow 1.02 --xfade 0.85 --font-size 64 --out "$OUT_DIR/11_Nobody_Knows_Me_Like_You_MOONLIT_OCEAN_CLIFFS_30fps_9x16.mp4"
else
  echo "[SKIP TRACK 11] Only $CNT/6 clips ready — re-run Stage 2 resume to finish."
fi

TDIR="$BY_TRACK/T12"
rm -rf "$TDIR" && mkdir -p "$TDIR"
for f in "$RAW_DIR"/T12_S0*.mp4; do [ -s "$f" ] && ln -sf "$f" "$TDIR/$(basename "$f")"; done
CNT=$(ls -1 "$TDIR"/T12_S0*.mp4 2>/dev/null | wc -l | tr -d " ")
if [ "$CNT" -ge 6 ]; then
  echo "=== [TRACK 12] Assembling 12_Stay_Right_Where_You_Are_ASCENDING_GLASS_ELEVATOR_30fps_9x16.mp4 ($CNT/6 clips) ==="
  python3 "$HOME/studio/scripts/build_ai_lyric_short.py" 12 --clips "$TDIR" --dur 26.0 --fps 30 --slow 1.04 --xfade 1.05 --font-size 64 --out "$OUT_DIR/12_Stay_Right_Where_You_Are_ASCENDING_GLASS_ELEVATOR_30fps_9x16.mp4"
else
  echo "[SKIP TRACK 12] Only $CNT/6 clips ready — re-run Stage 2 resume to finish."
fi
