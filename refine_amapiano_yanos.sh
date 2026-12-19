#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

IN="${1:?Usage: bash refine_amapiano_yanos.sh /path/to/raw.wav [OutPrefix]}"
PREFIX="${2:-$(basename "${IN%.*}")}"
OUT="/sdcard/Download/Masters/${PREFIX}_YanosMaster_24bit_48000Hz.wav"
SCRATCH="$HOME/studio/tmp/yanos_master_$$"
mkdir -p "$SCRATCH" /sdcard/Download/Masters
trap 'rm -rf "$SCRATCH"' EXIT

echo "-> [1/4] SoX Amapiano log-drum + silky Private School Rhodes sculpt..."
sox -G "$IN" -r 48000 -b 24 "$SCRATCH/dry.wav" \
  gain -6 \
  highpass 28 \
  equalizer 54 1.2q +2.1 \
  equalizer 165 1.5q +1.3 \
  equalizer 290 1.4q -1.8 \
  equalizer 2400 1.3q +0.9 \
  equalizer 5200 2.0q -1.5 \
  treble +1.2 12000 0.7s \
  compand 0.018,0.18 6:-70,-70,-15,-15,-6,-8.2,0,-5.0 0 -90 0.04 \
  gain -n -3.0

sox -G "$SCRATCH/dry.wav" "$SCRATCH/air.wav" gain -3 highpass 380 reverb 22 50 74 88 10 -8 gain -18.0
sox -G -m "$SCRATCH/dry.wav" "$SCRATCH/air.wav" -b 24 "$SCRATCH/pre.wav" gain -n -2.0

echo "-> [2/4] Pass 1 loudnorm analysis (-9.5 LUFS / -1.0 dBTP / LRA 7.0)..."
STATS=$(ffmpeg -nostdin -hide_banner -i "$SCRATCH/pre.wav" \
  -af "loudnorm=I=-9.5:TP=-1.0:LRA=7.0:print_format=json" -f null - 2>&1 \
  | python3 -c 'import json,re,sys; d=json.loads(re.findall(r"\{[^{}]*\}",sys.stdin.read())[-1]); print(d["input_i"],d["input_tp"],d["input_lra"],d["input_thresh"],d["target_offset"])')
read -r MI MTP MLRA MTHR OFF <<< "$STATS"

echo "-> [3/4] Pass 2 linear mastering render -> $OUT"
ffmpeg -nostdin -hide_banner -loglevel error -y -i "$SCRATCH/pre.wav" \
  -af "loudnorm=I=-9.5:TP=-1.0:LRA=7.0:measured_I=${MI}:measured_TP=${MTP}:measured_LRA=${MLRA}:measured_thresh=${MTHR}:offset=${OFF}:linear=true" \
  -ar 48000 -c:a pcm_s24le "$OUT"

echo "-> [4/4] Final loudness verification:"
ffmpeg -nostdin -hide_banner -i "$OUT" -af "loudnorm=I=-9.5:TP=-1.0:LRA=7.0:print_format=json" -f null - 2>&1 \
  | python3 -c 'import json,re,sys; d=json.loads(re.findall(r"\{[^{}]*\}",sys.stdin.read())[-1]); print("Integrated=%s LUFS | TruePeak=%s dBTP | LRA=%s LU" % (d["input_i"], d["input_tp"], d["input_lra"]))'
ls -lh "$OUT"
