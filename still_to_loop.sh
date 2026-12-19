#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
IMG="${1:?Usage: bash still_to_loop.sh /path/to/image.jpg Prefix}"
PREFIX="${2:?Missing track Prefix (e.g. We_Might_Just_Make_It)}"
OUT="$HOME/studio/assets/${PREFIX}_Loop.mp4"
mkdir -p "$HOME/studio/assets"

# Smooth 12s seamless in-and-out slow breathe (zoom 1.00 -> 1.06 -> 1.00) + subtle 35mm grain
ffmpeg -nostdin -hide_banner -loglevel warning -y -loop 1 -i "$IMG" -t 12 \
  -vf "scale=2400:1350:force_original_aspect_ratio=increase,crop=2400:1350,zoompan=z='1.0+0.06*(1-cos(2*PI*on/288))/2':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=288:s=1920x1080:fps=24,noise=alls=4:allf=t+u,eq=contrast=1.04:brightness=-0.02:saturation=1.06,format=yuv420p" \
  -c:v libx264 -preset veryfast -crf 18 -movflags +faststart "$OUT"
ls -lh "$OUT"
