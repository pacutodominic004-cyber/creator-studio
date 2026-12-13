#!/usr/bin/env bash
set -euo pipefail

export TMPDIR="$HOME/studio/tmp"
STUDIO_DIR="$HOME/studio"
INBOX_DIR="$STUDIO_DIR/inbox"
ASSETS_DIR="$STUDIO_DIR/assets"
FONTS_DIR="$ASSETS_DIR/fonts"
SCRIPTS_DIR="$STUDIO_DIR/scripts"
TMP_DIR="$STUDIO_DIR/tmp"
EXPORT_DIR="$HOME/storage/downloads/Studio_Exports"

DRY_RUN=0
PREFIX=""
LOOP_ARG=""

usage() {
  cat << 'EOF'
Usage: local_render.sh [OPTIONS] <Prefix> [loop_video_path]

Fast local Termux 1080p 24fps H.264 lyric video renderer using FFmpeg + libass.

Arguments:
  Prefix            Track prefix (e.g. No_Rush)
  loop_video_path   Optional path to background loop MP4
                    (defaults to ~/studio/assets/<Prefix>_Loop*.mp4)

Options:
  -n, --dry-run     Resolve inputs, probe duration, and print exact FFmpeg command
                    without rendering or overwriting any files
  -h, --help        Show this help message and exit

Examples:
  local_render.sh No_Rush
  local_render.sh --dry-run No_Rush
  local_render.sh No_Rush ~/studio/assets/No_Rush_Loop_95bpm.mp4
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    -h|--help)
      usage
      exit 0
      ;;
    -n|--dry-run)
      DRY_RUN=1
      ;;
    --)
      shift
      while [ $# -gt 0 ]; do
        if [ -z "$PREFIX" ]; then
          PREFIX="$1"
        elif [ -z "$LOOP_ARG" ]; then
          LOOP_ARG="$1"
        else
          echo "ERROR: Unexpected extra argument: $1" >&2
          usage >&2
          exit 1
        fi
        shift
      done
      break
      ;;
    -*)
      echo "ERROR: Unknown option: $1" >&2
      usage >&2
      exit 1
      ;;
    *)
      if [ -z "$PREFIX" ]; then
        PREFIX="$1"
      elif [ -z "$LOOP_ARG" ]; then
        LOOP_ARG="$1"
      else
        echo "ERROR: Unexpected extra argument: $1" >&2
        usage >&2
        exit 1
      fi
      ;;
  esac
  shift
done

if [ -z "$PREFIX" ]; then
  echo "ERROR: Missing required <Prefix> argument." >&2
  usage >&2
  exit 1
fi

for cmd in ffmpeg ffprobe python3 curl; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "ERROR: Required command not found: $cmd" >&2
    exit 1
  fi
done

if [ "$DRY_RUN" -eq 0 ]; then
  mkdir -p "$TMP_DIR" "$FONTS_DIR" "$EXPORT_DIR"
fi

# ---------------------------------------------------------------------------
# 1. Locate audio: inbox/<Prefix>_Master.wav or matching .wav/.mp3
# ---------------------------------------------------------------------------
AUDIO_PATH=$(python3 - "$INBOX_DIR" "$PREFIX" << 'PY_AUDIO'
import glob, json, os, sys

inbox, prefix = sys.argv[1], sys.argv[2]

exact_candidates = [
    os.path.join(inbox, f"{prefix}_Master.wav"),
    os.path.join(inbox, f"{prefix}.wav"),
    os.path.join(inbox, f"{prefix}.mp3"),
]
for cand in exact_candidates:
    if os.path.isfile(cand):
        print(cand)
        sys.exit(0)

for pat in (f"{prefix}*.wav", f"{prefix}*.mp3"):
    matches = sorted(glob.glob(os.path.join(inbox, pat)), key=os.path.getmtime, reverse=True)
    if matches:
        print(matches[0])
        sys.exit(0)

# Fallback: case-insensitive prefix match in inbox/
pref_low = prefix.lower()
if os.path.isdir(inbox):
    cands = []
    for name in os.listdir(inbox):
        low = name.lower()
        if low.startswith(pref_low) and (low.endswith(".wav") or low.endswith(".mp3")):
            full = os.path.join(inbox, name)
            if os.path.isfile(full):
                cands.append(full)
    if cands:
        cands.sort(key=os.path.getmtime, reverse=True)
        print(cands[0])
        sys.exit(0)

# Fallback: job.json audio_filename if prefix matches output_prefix
job_path = os.path.join(inbox, "job.json")
if os.path.isfile(job_path):
    try:
        cfg = json.load(open(job_path, encoding="utf-8"))
        if cfg.get("output_prefix") == prefix and cfg.get("audio_filename"):
            cand = os.path.join(inbox, cfg["audio_filename"])
            if os.path.isfile(cand):
                print(cand)
                sys.exit(0)
    except Exception:
        pass
PY_AUDIO
)

if [ -z "$AUDIO_PATH" ] || [ ! -f "$AUDIO_PATH" ]; then
  echo "ERROR: Could not find audio for '$PREFIX' in $INBOX_DIR (expected ${PREFIX}_Master.wav or matching .wav/.mp3)." >&2
  exit 1
fi

# ---------------------------------------------------------------------------
# 2. Locate styled .ass (prefer tmp/ then Studio_Exports/), or build from .srt
# ---------------------------------------------------------------------------
ASS_PATH=""
SRT_PATH=""
STYLE_FROM_SRT=0

if [ -f "$TMP_DIR/${PREFIX}_styled.ass" ]; then
  ASS_PATH="$TMP_DIR/${PREFIX}_styled.ass"
elif [ -f "$EXPORT_DIR/${PREFIX}_styled.ass" ]; then
  ASS_PATH="$EXPORT_DIR/${PREFIX}_styled.ass"
else
  if [ -f "$TMP_DIR/${PREFIX}.srt" ]; then
    SRT_PATH="$TMP_DIR/${PREFIX}.srt"
  elif [ -f "$EXPORT_DIR/${PREFIX}.srt" ]; then
    SRT_PATH="$EXPORT_DIR/${PREFIX}.srt"
  elif [ -f "$STUDIO_DIR/exports/${PREFIX}.srt" ]; then
    SRT_PATH="$STUDIO_DIR/exports/${PREFIX}.srt"
  fi

  if [ -n "$SRT_PATH" ]; then
    STYLE_FROM_SRT=1
    ASS_PATH="$TMP_DIR/${PREFIX}_styled.ass"
  else
    echo "ERROR: No ${PREFIX}_styled.ass or ${PREFIX}.srt found in $TMP_DIR or $EXPORT_DIR." >&2
    echo "       Run $SCRIPTS_DIR/colab_subs_only.sh \"$PREFIX\" first." >&2
    exit 1
  fi
fi

STYLE_CMD=()
if [ "$STYLE_FROM_SRT" -eq 1 ]; then
  if [ ! -f "$SCRIPTS_DIR/style_ass.py" ]; then
    echo "ERROR: Missing $SCRIPTS_DIR/style_ass.py needed to style $SRT_PATH." >&2
    exit 1
  fi

  mapfile -t STYLE_ARGS < <(python3 - "$INBOX_DIR/job.json" "$PREFIX" << 'PY_STYLE_CFG'
import json, os, sys

job_path, prefix = sys.argv[1], sys.argv[2]
cfg = {}
if os.path.isfile(job_path):
    try:
        cfg = json.load(open(job_path, encoding="utf-8"))
    except Exception:
        cfg = {}

same_track = (cfg.get("output_prefix") == prefix)
intro_title = cfg.get("intro_title", "") if same_track else prefix.replace("_", " ").upper()

args = [
    "--preset", str(cfg.get("layout_preset", "sky_window")),
    "--cx", str(cfg.get("sky_cx", 960)),
    "--cy", str(cfg.get("sky_cy", 335)),
    "--font", str(cfg.get("font", "Montserrat")),
    "--font_size", str(cfg.get("font_size", 62)),
    "--max_chars", str(cfg.get("max_chars", 30)),
    "--title_text", str(intro_title),
    "--subtitle_text", str(cfg.get("intro_subtitle", "LYRICS")),
    "--title_start", str(cfg.get("intro_start", 0.05)),
    "--title_end", str(cfg.get("intro_end", 2.4)),
    "--karaoke_mode", str(cfg.get("karaoke_mode", "kinetic")),
    "--waveform_style", str(cfg.get("waveform_style", "candlelight_gold")),
    "--offset_ms", str(int(cfg.get("sync_offset_ms", 0))),
]
for a in args:
    print(a)
PY_STYLE_CFG
)

  STYLE_CMD=(python3 "$SCRIPTS_DIR/style_ass.py" -i "$SRT_PATH" -o "$ASS_PATH" "${STYLE_ARGS[@]}")
  if [ "$DRY_RUN" -eq 0 ]; then
    echo "-> Styling $SRT_PATH -> $ASS_PATH via style_ass.py..."
    "${STYLE_CMD[@]}"
  fi
fi

# ---------------------------------------------------------------------------
# 3. Locate loop video: explicit [loop_video_path] or assets/<Prefix>_Loop*.mp4
# ---------------------------------------------------------------------------
LOOP_VIDEO=""
if [ -n "$LOOP_ARG" ]; then
  LOOP_VIDEO="${LOOP_ARG/#\~/$HOME}"
  if [ ! -f "$LOOP_VIDEO" ]; then
    echo "ERROR: Provided loop video not found: $LOOP_VIDEO" >&2
    exit 1
  fi
else
  LOOP_VIDEO=$(python3 - "$ASSETS_DIR" "$INBOX_DIR/job.json" "$PREFIX" << 'PY_LOOP'
import glob, json, os, sys

assets, job_path, prefix = sys.argv[1], sys.argv[2], sys.argv[3]
matches = sorted(glob.glob(os.path.join(assets, f"{prefix}_Loop*.mp4")), key=os.path.getmtime, reverse=True)
if matches:
    print(matches[0])
    sys.exit(0)

if os.path.isfile(job_path):
    try:
        cfg = json.load(open(job_path, encoding="utf-8"))
        if cfg.get("output_prefix") == prefix and cfg.get("bg_video_filename"):
            cand = os.path.join(assets, cfg["bg_video_filename"])
            if os.path.isfile(cand):
                print(cand)
                sys.exit(0)
    except Exception:
        pass
PY_LOOP
)
  if [ -z "$LOOP_VIDEO" ] || [ ! -f "$LOOP_VIDEO" ]; then
    echo "ERROR: Could not find loop video matching $ASSETS_DIR/${PREFIX}_Loop*.mp4 (pass [loop_video_path] explicitly)." >&2
    exit 1
  fi
fi

# ---------------------------------------------------------------------------
# 4. Verify Montserrat-Bold.ttf & Montserrat-Regular.ttf in assets/fonts/
# ---------------------------------------------------------------------------
REQUIRED_FONTS=("Montserrat-Bold.ttf" "Montserrat-Regular.ttf")
MISSING_FONTS=()
for ttf in "${REQUIRED_FONTS[@]}"; do
  dst="$FONTS_DIR/$ttf"
  if [ ! -s "$dst" ]; then
    MISSING_FONTS+=("$ttf")
    url="https://github.com/google/fonts/raw/main/ofl/montserrat/static/${ttf}"
    if [ "$DRY_RUN" -eq 1 ]; then
      echo "[dry-run] Missing font: $dst"
      echo "[dry-run] Would run: curl -fsSL \"$url\" -o \"$dst\""
    else
      echo "-> Downloading missing font: $ttf -> $dst"
      curl -fsSL "$url" -o "$dst"
      if [ ! -s "$dst" ]; then
        echo "ERROR: Failed to download $ttf" >&2
        exit 1
      fi
    fi
  fi
done

# ---------------------------------------------------------------------------
# 5. Probe exact audio duration with ffprobe
# ---------------------------------------------------------------------------
AUDIO_DUR=$(ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 "$AUDIO_PATH" | tr -d '\r\n ')
if [ -z "$AUDIO_DUR" ] || ! python3 -c 'import sys; v=float(sys.argv[1]); assert v > 0' "$AUDIO_DUR" 2>/dev/null; then
  echo "ERROR: Could not probe valid audio duration from $AUDIO_PATH (got: '$AUDIO_DUR')" >&2
  exit 1
fi

# ---------------------------------------------------------------------------
# 6. Build FFmpeg 1080p 24fps H.264 + libass filter & command
# ---------------------------------------------------------------------------
OUT_MP4="$EXPORT_DIR/${PREFIX}_1080p_FINAL.mp4"

read -r ASS_ESC FONTS_ESC < <(python3 - "$ASS_PATH" "$FONTS_DIR" << 'PY_ESC'
import sys
def esc(p):
    for ch in ("\\", ":", "'", ",", ";", "[", "]"):
        p = p.replace(ch, "\\" + ch)
    return p
print(esc(sys.argv[1]), esc(sys.argv[2]))
PY_ESC
)

VF_CHAIN="scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,setsar=1,fps=24,eq=contrast=1.05:brightness=-0.03:saturation=1.08,vignette=PI/5,ass=filename=${ASS_ESC}:fontsdir=${FONTS_ESC},format=yuv420p"

FFMPEG_CMD=(
  ffmpeg -nostdin -hide_banner -y
  -stream_loop -1 -i "$LOOP_VIDEO"
  -i "$AUDIO_PATH"
  -t "$AUDIO_DUR"
  -map 0:v:0 -map 1:a:0
  -vf "$VF_CHAIN"
  -c:v libx264 -preset veryfast -crf 19 -pix_fmt yuv420p
  -c:a aac -b:a 320k -ar 48000
  -movflags +faststart
  "$OUT_MP4"
)

echo "=================================================================="
echo "  LOCAL TERMUX FAST RENDER | $PREFIX"
echo "=================================================================="
echo "  Audio      : $AUDIO_PATH (${AUDIO_DUR}s)"
if [ "$STYLE_FROM_SRT" -eq 1 ]; then
  echo "  Subtitles  : $ASS_PATH (styled from $SRT_PATH)"
else
  echo "  Subtitles  : $ASS_PATH"
fi
echo "  Loop Video : $LOOP_VIDEO"
if [ "${#MISSING_FONTS[@]}" -eq 0 ]; then
  echo "  Fonts      : $FONTS_DIR (Montserrat-Bold.ttf & Montserrat-Regular.ttf OK)"
else
  echo "  Fonts      : $FONTS_DIR (missing: ${MISSING_FONTS[*]})"
fi
echo "  Output MP4 : $OUT_MP4"
echo "=================================================================="

if [ "$DRY_RUN" -eq 1 ]; then
  echo "[dry-run] Dry-run enabled — no files will be written or overwritten."
  if [ -f "$OUT_MP4" ]; then
    echo "[dry-run] Existing MP4 preserved untouched: $OUT_MP4"
  fi
  if [ "$STYLE_FROM_SRT" -eq 1 ]; then
    printf '[dry-run] Style command:\n  '
    printf '%q ' "${STYLE_CMD[@]}"
    printf '\n'
  fi
  printf '[dry-run] FFmpeg command:\n  '
  printf '%q ' "${FFMPEG_CMD[@]}"
  printf '\n'
  exit 0
fi

echo "-> Rendering 1080p 24fps H.264 MP4..."
"${FFMPEG_CMD[@]}"

if [ ! -s "$OUT_MP4" ]; then
  echo "ERROR: Rendered output MP4 is missing or empty: $OUT_MP4" >&2
  exit 1
fi

echo ""
echo "=== RENDER COMPLETE: $OUT_MP4 ==="
ls -lh "$OUT_MP4"
echo ""
echo "--- ffprobe Summary ---"
ffprobe -v error \
  -show_entries format=filename,duration,size,bit_rate:stream=index,codec_type,codec_name,width,height,r_frame_rate,pix_fmt,sample_rate,channels,bit_rate \
  -of default=noprint_wrappers=1 \
  "$OUT_MP4"
