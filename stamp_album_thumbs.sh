#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

IMG="${1:?Usage: bash stamp_album_thumbs.sh /path/to/art.jpg \"Main Title\" \"Sub Label\" OutPrefix}"
TITLE="${2:?Missing Main Title}"
SUB="${3:-GOOD ENOUGH TO STAY}"
PREFIX="${4:?Missing OutPrefix}"

FONTS="$HOME/studio/assets/fonts"
OUT="$HOME/storage/downloads/Studio_Exports/${PREFIX}_Thumbnail_YT.jpg"
SCRATCH="$HOME/studio/tmp/thumb_$$"
mkdir -p "$HOME/storage/downloads/Studio_Exports" "$SCRATCH"
trap 'rm -rf "$SCRATCH"' EXIT

BOLD="$FONTS/Montserrat-Bold.ttf"
REG="$FONTS/Montserrat-Regular.ttf"
[ -f "$BOLD" ] || { echo "Missing $BOLD"; exit 1; }
[ -f "$REG" ] || REG="$BOLD"

printf '%s' "$TITLE" > "$SCRATCH/title.txt"
printf '%s' "$SUB" > "$SCRATCH/sub.txt"

ffmpeg -nostdin -hide_banner -loglevel error -y -i "$IMG" \
  -vf "\
scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720,\
eq=contrast=1.08:brightness=-0.04:saturation=1.10,vignette=PI/4.5,\
drawbox=x=0:y=460:w=1280:h=260:color=black@0.48:t=fill,\
drawbox=x=64:y=518:w=62:h=4:color=0xF2BA68@0.95:t=fill,\
drawtext=fontfile='${REG}':textfile='${SCRATCH}/sub.txt':fontcolor=0xF2BA68:fontsize=24:x=64:y=536:shadowcolor=black@0.8:shadowx=2:shadowy=2,\
drawtext=fontfile='${BOLD}':textfile='${SCRATCH}/title.txt':fontcolor=0xF6F2EB:fontsize=56:x=64:y=574:shadowcolor=black@0.85:shadowx=3:shadowy=3" \
  -q:v 2 "$OUT"
ls -lh "$OUT"
