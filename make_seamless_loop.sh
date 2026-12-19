#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

IN="${1:?Usage: bash make_seamless_loop.sh /path/to/veo.mp4 Prefix}"
PREFIX="${2:?Missing track Prefix}"
OUT="$HOME/studio/assets/${PREFIX}_Loop.mp4"

DUR="$(ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 "$IN")"
read -r BODY_END EFF_D XF <<< "$(python3 -c "
d = float('$DUR')
eff = int((d - 0.12) * 24) / 24.0
x = max(12, min(36, int(eff * 24 / 3.5))) / 24.0
xf = round(x - (2 / 24.0), 4)
print(f'{eff - x:.4f} {eff:.4f} {xf:.4f}')
")"

echo "-> Seamless loop ($PREFIX): src=${DUR}s | wrap=${BODY_END}s | dissolve=${XF}s"
ffmpeg -nostdin -hide_banner -loglevel warning -y -i "$IN" -an \
  -filter_complex "\
[0:v]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,fps=24,setsar=1,settb=AVTB,format=yuv420p,split=2[a][b];\
[a]trim=start=${BODY_END}:end=${EFF_D},setpts=PTS-STARTPTS[tail];\
[b]trim=start=0:end=${BODY_END},setpts=PTS-STARTPTS[body];\
[tail][body]xfade=transition=fade:duration=${XF}:offset=0,noise=alls=3:allf=t+u,format=yuv420p[v]" \
  -map "[v]" -c:v libx264 -preset veryfast -crf 18 -profile:v high -level 4.1 -movflags +faststart \
  "$OUT"
ls -lh "$OUT"
