#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

IN_WAV="${1:-}"
OUT_DIR="${2:-/sdcard/Download/After_Nine_Masters}"
[ -f "$IN_WAV" ] || { echo "Usage: $0 <input.wav> [out_dir]"; exit 1; }

BASE="$(basename "$IN_WAV")"
STEM="${BASE%.*}"
SCRATCH="$HOME/studio/tmp/soul_master_$$"
mkdir -p "$OUT_DIR" "$SCRATCH"
trap 'rm -rf "$SCRATCH"' EXIT

SCULPT="$SCRATCH/sculpt.wav"
AMBIENCE="$SCRATCH/ambience.wav"
MIXED="$SCRATCH/mixed.wav"
OUT_WAV="$OUT_DIR/${STEM}_SoulMaster_24bit_48000Hz.wav"

echo "-> [1/4] SoX warm analog Soul R&B sculpt + parallel velvet plate ambience..."
sox "$IN_WAV" -b 24 -r 48000 "$SCULPT" \
  gain -6 \
  highpass 30 \
  equalizer 55 1.1q +1.4 \
  equalizer 145 1.0q +0.9 \
  equalizer 290 1.5q -1.7 \
  equalizer 2600 1.2q +1.4 \
  equalizer 6400 2.5q -1.5 \
  treble +1.2 11000 0.7s \
  compand 0.035,0.30 6:-70,-70,-20,-20,-12,-14,0,-6 0 -90 0.1 \
  gain -n -3

sox "$SCULPT" "$AMBIENCE" \
  gain -6 \
  highpass 270 lowpass 10000 \
  chorus 0.7 0.9 36 0.28 0.22 1.1 -s \
  reverb 54 45 86 98 26 0 \
  gain -n -3

sox -m -v 0.85 "$SCULPT" -v 0.19 "$AMBIENCE" "$MIXED" gain -n -2

echo "-> [2/4] Pass 1 loudnorm analysis (-10.5 LUFS / -1.0 dBTP / LRA 7.5)..."
STATS="$(ffmpeg -nostdin -hide_banner -i "$MIXED" \
  -af "loudnorm=I=-10.5:TP=-1.0:LRA=7.5:print_format=json" -f null - 2>&1)"

read -r MI MTP MLRA MTH TOFF <<< "$(python3 - "$STATS" << 'PYEOF'
import json, re, sys
d = json.loads(re.findall(r"\{[^{}]*\}", sys.argv[1])[-1])
print(d["input_i"], d["input_tp"], d["input_lra"], d["input_thresh"], d["target_offset"])
PYEOF
)"

echo "-> [3/4] Pass 2 linear mastering render -> $OUT_WAV"
ffmpeg -nostdin -hide_banner -loglevel error -y -i "$MIXED" \
  -af "loudnorm=I=-10.5:TP=-1.0:LRA=7.5:measured_I=${MI}:measured_TP=${MTP}:measured_LRA=${MLRA}:measured_thresh=${MTH}:offset=${TOFF}:linear=true" \
  -ar 48000 -c:a pcm_s24le "$OUT_WAV"

echo "-> [4/4] Final loudness verification:"
ffmpeg -nostdin -hide_banner -i "$OUT_WAV" \
  -af "loudnorm=I=-10.5:TP=-1.0:LRA=7.5:print_format=json" -f null - 2>&1 | \
  python3 -c 'import json,re,sys; d=json.loads(re.findall(r"\{[^{}]*\}",sys.stdin.read())[-1]); print("Integrated=%s LUFS | TruePeak=%s dBTP | LRA=%s LU" % (d["input_i"], d["input_tp"], d["input_lra"]))'
ls -lh "$OUT_WAV"
