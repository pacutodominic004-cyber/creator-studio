#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

IN="${1:?Usage: bash refine_vintage_neosoul.sh /path/to/raw.wav [OutPrefix]}"
PREFIX="${2:-$(basename "${IN%.*}")}"
OUT="/sdcard/Download/Masters/${PREFIX}_NeoSoulMaster_24bit_48000Hz.wav"
SCRATCH="$HOME/studio/tmp/master_$$"
mkdir -p "$SCRATCH" /sdcard/Download/Masters
trap 'rm -rf "$SCRATCH"' EXIT

echo "-> [1/3] SoX warm analog neo-soul sculpt (clean headroom, zero clipping)..."
sox -G "$IN" -r 48000 -b 24 "$SCRATCH/dry.wav" \
  gain -6 \
  highpass 26 \
  equalizer 68 1.1q +1.5 \
  equalizer 250 1.4q -1.5 \
  equalizer 2600 1.2q +1.1 \
  equalizer 6400 2.2q -1.3 \
  treble +1.3 11000 0.7s \
  compand 0.025,0.24 6:-70,-70,-18,-18,-6,-9,0,-6 0 -90 0.06 \
  gain -n -3.0

sox -G "$SCRATCH/dry.wav" "$SCRATCH/air.wav" gain -3 highpass 300 reverb 26 52 78 90 12 -8 gain -19
sox -G -m "$SCRATCH/dry.wav" "$SCRATCH/air.wav" -b 24 "$SCRATCH/pre.wav" gain -n -2.0

echo "-> [2/3] Pass 1 loudnorm analysis (-11.0 LUFS / -1.0 dBTP / LRA 8.0)..."
STATS=$(ffmpeg -nostdin -hide_banner -i "$SCRATCH/pre.wav" \
  -af "loudnorm=I=-11.0:TP=-1.0:LRA=8.0:print_format=json" -f null - 2>&1 \
  | python3 -c 'import json,re,sys; m=re.findall(r"\{[^{}]*\}",sys.stdin.read()); d=json.loads(m[-1]); print(d["input_i"],d["input_tp"],d["input_lra"],d["input_thresh"],d["target_offset"])')
read -r MI MTP MLRA MTHR OFF <<< "$STATS"

echo "-> [3/3] Pass 2 linear mastering render -> $OUT"
ffmpeg -nostdin -hide_banner -loglevel error -y -i "$SCRATCH/pre.wav" \
  -af "loudnorm=I=-11.0:TP=-1.0:LRA=8.0:measured_I=${MI}:measured_TP=${MTP}:measured_LRA=${MLRA}:measured_thresh=${MTHR}:offset=${OFF}:linear=true" \
  -ar 48000 -c:a pcm_s24le "$OUT"

ls -lh "$OUT"
