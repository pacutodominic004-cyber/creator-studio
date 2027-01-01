#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

SLUG="${1:-}"
TRACK_NUM="${2:-01}"
TRACK_TITLE="${3:-DANCE WITH ME REAL SLOW}"
PREVIEW_SEC="${4:-0}"
[ -n "$SLUG" ] || { echo "Usage: $0 <Slug> <01-12> <Title> [preview_sec]"; exit 1; }

STILLS="/sdcard/Download/After_Nine_Stills"
ANIM="$HOME/studio/assets/after_nine_anim"
INBOX="$HOME/studio/inbox"
TMP="$HOME/studio/tmp"
ASSETS="$HOME/studio/assets"
FONTS="$HOME/studio/assets/fonts"
EXP="$HOME/storage/downloads/Studio_Exports"
SEAL="$ASSETS/authen_dom_seal.png"
SCR="$TMP/cin_${SLUG}_$$"
mkdir -p "$TMP" "$ASSETS" "$EXP" "$SCR"
trap 'rm -rf "$SCR"' EXIT

WAV="$INBOX/${SLUG}_Master.wav"
ASS="$TMP/${SLUG}_styled.ass"
ANIM_A="$ANIM/${SLUG}_A_Anim.mp4"
ANIM_B="$ANIM/${SLUG}_B_Anim.mp4"
LOOP="$ASSETS/${SLUG}_RealCamLoop.mp4"

for req in "$WAV" "$ASS" "$ANIM_A" "$ANIM_B"; do
  [ -f "$req" ] || { echo "MISSING: $req"; exit 1; }
done
[ -f "$SEAL" ] || python3 "$HOME/studio/scripts/build_after_nine_brand_and_thumbs.py"

# Remove broken partial loop if an earlier crash left one behind
if [ -f "$LOOP" ]; then
  ldur="$(ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 "$LOOP" 2>/dev/null || echo 0)"
  awk -v d="${ldur:-0}" 'BEGIN { exit !(d+0 >= 25.0) }' || rm -f "$LOOP"
fi

# 1) Low-RAM 3-step Seamless 28s Real-Camera Loop (NO split=2 buffer, bakes grain + flicker once)
if [ ! -f "$LOOP" ]; then
  echo "-> [1/2] Building Low-RAM 28s Real-Camera Loop: $SLUG"
  FX="eq=contrast=1.06:brightness='-0.025+0.011*sin(0.8976*t)+0.005*sin(1.7952*t)':saturation=1.07:eval=frame,vignette=0.70,noise=alls=4:allf=t,format=yuv420p"
  nice -n 10 ffmpeg -nostdin -hide_banner -loglevel warning -y -threads 2 \
    -stream_loop -1 -i "$ANIM_A" -t 16 \
    -vf "scale=1980:1114:force_original_aspect_ratio=increase,crop=1980:1114,crop=1920:1080:x='30+22*sin(t*0.42)':y='17+12*cos(t*0.33)',${FX}" \
    -c:v libx264 -preset ultrafast -crf 16 -threads 2 -x264-params "rc-lookahead=10:ref=1" "$SCR/a_full.mp4"

  nice -n 10 ffmpeg -nostdin -hide_banner -loglevel warning -y -threads 2 \
    -stream_loop -1 -i "$ANIM_B" -t 16 \
    -vf "scale=1980:1114:force_original_aspect_ratio=increase,crop=1980:1114,crop=1920:1080:x='30-22*sin(t*0.38)':y='17+12*sin(t*0.29)',${FX}" \
    -c:v libx264 -preset ultrafast -crf 16 -threads 2 -x264-params "rc-lookahead=10:ref=1" "$SCR/b_full.mp4"

  nice -n 10 ffmpeg -nostdin -hide_banner -loglevel warning -y -threads 2 \
    -ss 2 -t 14 -i "$SCR/a_full.mp4" -i "$SCR/b_full.mp4" \
    -filter_complex "[0:v][1:v]xfade=transition=fade:duration=2.0:offset=12.0,format=yuv420p[ab]" \
    -map "[ab]" -c:v libx264 -preset ultrafast -crf 16 -threads 2 -x264-params "rc-lookahead=10:ref=1" "$SCR/ab.mp4"

  nice -n 10 ffmpeg -nostdin -hide_banner -loglevel warning -y -threads 2 \
    -i "$SCR/ab.mp4" -t 2 -i "$SCR/a_full.mp4" \
    -filter_complex "[0:v][1:v]xfade=transition=fade:duration=2.0:offset=26.0,format=yuv420p[vout]" \
    -map "[vout]" -t 28 -c:v libx264 -preset fast -crf 17 -threads 2 -x264-params "rc-lookahead=15:ref=2" "$LOOP"
fi

DUR="$(ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 "$WAV")"
if [ "$PREVIEW_SEC" -gt 0 ] 2>/dev/null; then
  OUT_MP4="$EXP/${SLUG}_REALCAM_PREVIEW_${PREVIEW_SEC}s.mp4"
  DUR_OPT=(-t "$PREVIEW_SEC")
  PRESET="veryfast"
  BAR_DUR="$PREVIEW_SEC"
else
  OUT_MP4="$EXP/${SLUG}_CINEMA_1080p_FINAL.mp4"
  DUR_OPT=()
  PRESET="fast"
  BAR_DUR="$DUR"
fi

printf 'AUTHEN DOM   ·   AFTER NINE' > "$SCR/brand.txt"
printf '%s  ·  %s' "$TRACK_NUM" "$TRACK_TITLE" > "$SCR/title.txt"
BOLD="$FONTS/Montserrat-Bold.ttf"
REG="$FONTS/Montserrat-Regular.ttf"

echo "-> [2/2] Rendering Low-RAM Real-Camera 1080p -> $(basename "$OUT_MP4")"
OVERLAY="$ASSETS/after_nine_cinema_overlay.png"
nice -n 10 ffmpeg -nostdin -hide_banner -loglevel warning -y -threads 2 \
  -stream_loop -1 -i "$LOOP" \
  -i "$WAV" \
  -i "$OVERLAY" \
  -f lavfi -i "color=c=0xF2C676@0.90:s=1920x4:r=24" \
  "${DUR_OPT[@]}" \
  -filter_complex "\
[0:v][2:v]overlay=0:0,\
drawtext=fontfile='${REG}':textfile='${SCR}/brand.txt':fontcolor=0xF2C676@0.80:fontsize=18:x=122:y=60:shadowcolor=black@0.75:shadowx=1:shadowy=1,\
drawtext=fontfile='${BOLD}':textfile='${SCR}/title.txt':fontcolor=0xF6F2EB@0.92:fontsize=26:x=64:y=996:shadowcolor=black@0.85:shadowx=2:shadowy=2[bgs];\
[bgs][3:v]overlay=x='-1920+1920*(t/${BAR_DUR})':y=1076:shortest=1,\
ass=filename=${ASS}:fontsdir=${FONTS},format=yuv420p[vfinal]" \
  -map "[vfinal]" -map 1:a \
  -c:v libx264 -preset "$PRESET" -crf 19 -threads 2 -x264-params "rc-lookahead=15:ref=2" -pix_fmt yuv420p \
  -c:a aac -b:a 256k -movflags +faststart -shortest \
  "$OUT_MP4"

ls -lh "$OUT_MP4"
