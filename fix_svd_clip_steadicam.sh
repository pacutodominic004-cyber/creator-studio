#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

[ "$#" -ge 1 ] || { echo "Usage: $0 <Scene_Slug_1> [Scene_Slug_2 ...]"; exit 1; }

STILLS="/sdcard/Download/After_Nine_Stills"
ANIM="$HOME/studio/assets/after_nine_anim"
ASSETS="$HOME/studio/assets"

for SCENE in "$@"; do
  SRC="$STILLS/${SCENE}.png"
  DST="$ANIM/${SCENE}_Anim.mp4"
  TRACK="${SCENE%_A}"
  TRACK="${TRACK%_B}"
  [ -f "$SRC" ] || { echo "MISSING STILL: $SRC"; continue; }

  echo "-> Replacing glitched SVD clip with clean Steadicam shot: $SCENE"
  rm -f "$ASSETS/${TRACK}_RealCamLoop.mp4"

  nice -n 10 ffmpeg -nostdin -hide_banner -loglevel warning -y -threads 2 \
    -loop 1 -i "$SRC" \
    -vf "scale=2112:1188:force_original_aspect_ratio=increase:flags=lanczos,crop=2112:1188,\
zoompan=z='1.0+0.045*sin(PI*on/192)':x='iw/2-(iw/zoom/2)+20*sin(2*PI*on/192)':y='ih/2-(ih/zoom/2)+10*cos(2*PI*on/192)':d=192:s=1980x1114:fps=24,\
format=yuv420p" \
    -t 8 -c:v libx264 -preset fast -crf 16 -threads 2 -x264-params "rc-lookahead=12:ref=1" "$DST"
  ls -lh "$DST"
done
