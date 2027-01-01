#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

IN="" OUT="" MUSIC="" VOL="0.22"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --in)    IN="$2"; shift 2 ;;
    --out)   OUT="$2"; shift 2 ;;
    --music) MUSIC="$2"; shift 2 ;;
    --vol)   VOL="$2"; shift 2 ;;
    *) echo "Unknown arg: $1"; exit 1 ;;
  esac
done
[[ -z "$IN" || ! -f "$IN" ]] && { echo "Usage: $0 --in video.mp4 [--out release.mp4] [--music bed.wav] [--vol 0.22]"; exit 1; }
OUT="${OUT:-${IN%.mp4}_release.mp4}"

DUR=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$IN")
FADE_START=$(awk -v d="$DUR" 'BEGIN {printf "%.2f", (d > 2.4 ? d - 2.4 : 0)}')

if [[ -z "$MUSIC" ]]; then
  mkdir -p "$HOME/studio/assets/music"
  MUSIC="$HOME/studio/assets/music/cinema_dark_drone.wav"
  if [[ ! -f "$MUSIC" ]]; then
    echo "Synthesizing reusable dark cinema drone -> $MUSIC"
    ffmpeg -nostdin -loglevel error -y -f lavfi \
      -i "aevalsrc='(0.28*sin(2*PI*73.42*t)+0.22*sin(2*PI*110.00*t)+0.16*sin(2*PI*146.83*t)+0.11*sin(2*PI*164.81*t)+0.08*sin(2*PI*220.00*t))*(0.82+0.18*sin(2*PI*0.14*t))|(0.28*sin(2*PI*73.62*t)+0.22*sin(2*PI*109.80*t)+0.16*sin(2*PI*147.10*t)+0.11*sin(2*PI*164.55*t)+0.08*sin(2*PI*220.25*t))*(0.82+0.18*cos(2*PI*0.11*t))':s=48000:d=90" \
      -af "highpass=f=45,lowpass=f=360,aecho=0.8:0.88:60|110:0.35|0.22,loudnorm=I=-18:TP=-1.5:LRA=6" \
      -c:a pcm_s16le "$MUSIC"
  fi
fi
[[ -f "$MUSIC" ]] || { echo "ERROR: Music file not found: $MUSIC"; exit 1; }

echo "Mixing ducked cinema bed under $IN..."
ffmpeg -nostdin -loglevel error -stats -y -i "$IN" -stream_loop -1 -i "$MUSIC" \
  -filter_complex "[1:a]atrim=0:${DUR},volume=${VOL},afade=t=in:st=0:d=1.2,afade=t=out:st=${FADE_START}:d=2.4[bg];[bg][0:a]sidechaincompress=threshold=0.025:ratio=6:attack=25:release=320[duck];[0:a][duck]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-13:TP=-1.0:LRA=7[a]" \
  -map 0:v -map "[a]" -c:v copy -c:a aac -b:a 192k -ar 48000 -shortest -movflags +faststart "$OUT"

echo "RELEASE READY -> $OUT"
