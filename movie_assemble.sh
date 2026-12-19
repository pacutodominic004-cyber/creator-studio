#!/usr/bin/env bash
set -euo pipefail

export TMPDIR="$HOME/studio/tmp"

STUDIO_DIR="${STUDIO_HOME:-$HOME/studio}"
TMP_ROOT="$STUDIO_DIR/tmp"
WORK_ROOT="$TMP_ROOT/movie_work"
FONTS_DIR="$STUDIO_DIR/assets/fonts"
EXPORT_DIR="$HOME/storage/downloads/Studio_Exports"

LUT_PATH=""
ASS_PATH=""
PULL_REMOTE=0
UPLOAD_REMOTE=0
DRY_RUN=0
PLACEHOLDER=0
NATIVE_RES=0
NO_GRAIN=0
JOB_JSON=""

usage() {
  cat << 'HELP'
Usage: movie_assemble.sh <movie_job.json> [OPTIONS]

Assembles multi-tier AI movie shots (still_push, depth_25d, wan22_i2v, ltx25_av)
into one frame-locked, cinema-graded MP4 muxed with movie_sox.py FINAL_MASTER.wav.

Options:
  --lut <file.cube>   Apply a 3D LUT via FFmpeg lut3d (default: built-in subtle cinema grade)
  --ass <file.ass>    Burn in synced ASS subtitles (uses ~/studio/assets/fonts)
  --pull              Pull missing clips/keyframes/audio from drive_root via rclone copyto
  --upload            Upload final MP4 to <drive_root>/06_exports/ (additive rclone copyto)
  --dry-run           Preview rclone upload without writing to Drive
  --placeholder       Generate dark #0C0E12 timing slates for missing shots ($0 timing test)
  --native-res        Keep movie_job.json render resolution instead of mastering to 1080p
  --no-grain          Skip subtle 35mm film grain overlay
  -h, --help          Show this help message
HELP
}

while [ $# -gt 0 ]; do
  case "$1" in
    --lut) LUT_PATH="${2:?Missing path for --lut}"; shift 2 ;;
    --ass) ASS_PATH="${2:?Missing path for --ass}"; shift 2 ;;
    --pull) PULL_REMOTE=1; shift ;;
    --upload) UPLOAD_REMOTE=1; shift ;;
    --dry-run|-n) DRY_RUN=1; shift ;;
    --placeholder) PLACEHOLDER=1; shift ;;
    --native-res) NATIVE_RES=1; shift ;;
    --no-grain) NO_GRAIN=1; shift ;;
    -h|--help) usage; exit 0 ;;
    -*) echo "ERROR: Unknown option: $1" >&2; usage >&2; exit 1 ;;
    *)
      if [ -z "$JOB_JSON" ]; then
        JOB_JSON="$1"
      else
        echo "ERROR: Unexpected argument: $1" >&2
        exit 1
      fi
      shift
      ;;
  esac
done

[ -n "$JOB_JSON" ] || { echo "ERROR: Provide path to movie_job.json" >&2; usage >&2; exit 1; }
[ -f "$JOB_JSON" ] || { echo "ERROR: File not found: $JOB_JSON" >&2; exit 1; }
[ -z "$LUT_PATH" ] || [ -f "$LUT_PATH" ] || { echo "ERROR: LUT not found: $LUT_PATH" >&2; exit 1; }
[ -z "$ASS_PATH" ] || [ -f "$ASS_PATH" ] || { echo "ERROR: ASS not found: $ASS_PATH" >&2; exit 1; }

command -v ffmpeg >/dev/null 2>&1 || { echo "ERROR: ffmpeg not installed" >&2; exit 1; }
command -v python3 >/dev/null 2>&1 || { echo "ERROR: python3 not installed" >&2; exit 1; }

ff_esc() {
  python3 -c 'import sys; s=sys.argv[1]; print(s.replace("\\","\\\\").replace(":","\\:").replace("\x27","\\\x27"))' "$1"
}

# Read project metadata from movie_job.json
META=$(python3 - "$JOB_JSON" "$NATIVE_RES" << 'PY_META'
import json, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
native = sys.argv[2] == "1"
slug = d["slug"]
drive_root = (d.get("drive_root") or f"gdrive:Studio/movies/{slug}").rstrip("/")
fps = int(d.get("fps", 24))
res = d.get("resolution", {})
rw = int(res.get("width", 544))
rh = int(res.get("height", 960))
if native:
    ow, oh = rw, rh
else:
    ow, oh = (1080, 1920) if rh >= rw else (1920, 1080)
am = d.get("audio_master", {})
audio_rel = am.get("final_master") or am.get("full_dialogue") or "02_audio_sox/FINAL_MASTER.wav"
print(f"{slug}|{drive_root}|{fps}|{ow}|{oh}|{audio_rel}")
PY_META
)
IFS='|' read -r SLUG DRIVE_ROOT FPS OUT_W OUT_H AUDIO_REL <<< "$META"

WORK_DIR="$WORK_ROOT/$SLUG"
SEG_DIR="$WORK_DIR/_assemble_segs"
OUT_DIR="$WORK_DIR/06_exports"
mkdir -p "$TMP_ROOT" "$WORK_DIR/03_keyframes" "$WORK_DIR/04_clips_raw" "$SEG_DIR" "$OUT_DIR"

# Locate master audio track
AUDIO_LOCAL="$WORK_DIR/$AUDIO_REL"
if [ ! -f "$AUDIO_LOCAL" ] && [ "$PULL_REMOTE" -eq 1 ]; then
  mkdir -p "$(dirname "$AUDIO_LOCAL")"
  rclone copyto "${DRIVE_ROOT}/${AUDIO_REL}" "$AUDIO_LOCAL" --retries 5
fi
if [ ! -f "$AUDIO_LOCAL" ]; then
  echo "ERROR: Master audio not found: $AUDIO_LOCAL" >&2
  echo "Run: python3 ~/studio/scripts/movie_sox.py $JOB_JSON --mode master" >&2
  exit 1
fi

# Build unified visual grade filter chain (applied cleanly once per segment or on final pass)
GRADE_FILTERS=""
if [ -n "$LUT_PATH" ]; then
  GRADE_FILTERS="lut3d=file='$(ff_esc "$LUT_PATH")'"
else
  # Subtle cinema film curve: crisp micro-contrast, slightly restrained saturation, clean detail
  GRADE_FILTERS="eq=contrast=1.04:saturation=0.95:brightness=-0.01,unsharp=5:5:0.45:3:3:0.0"
fi
if [ "$NO_GRAIN" -eq 0 ]; then
  GRADE_FILTERS="${GRADE_FILTERS},noise=alls=7:allf=t+u"
fi

# Extract ordered approved shots into TSV
SHOTS_TSV="$SEG_DIR/shots.tsv"
python3 - "$JOB_JSON" "$SHOTS_TSV" << 'PY_SHOTS'
import json, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
with open(sys.argv[2], "w", encoding="utf-8") as f:
    for s in d.get("shots", []):
        if not s.get("approved", True):
            continue
        sid = s["shot_id"]
        tier = s.get("render_tier", "still_push")
        dur = float(s.get("audio_sec", 4.0))
        clip_rel = s.get("clip_raw") or f"04_clips_raw/{sid}.mp4"
        kf_rel = s.get("keyframe") or f"03_keyframes/{sid}.png"
        f.write(f"{sid}\t{tier}\t{dur:.3f}\t{clip_rel}\t{kf_rel}\n")
PY_SHOTS

CONCAT_LIST="$SEG_DIR/concat.txt"
: > "$CONCAT_LIST"

echo "=== ASSEMBLING MOVIE: ${SLUG} (${OUT_W}x${OUT_H} @ ${FPS}fps) ==="
SHOT_IDX=0

while IFS=$'\t' read -r SID TIER DUR CLIP_REL KF_REL; do
  [ -n "$SID" ] || continue
  SHOT_IDX=$((SHOT_IDX + 1))

  CLIP_LOCAL="$WORK_DIR/$CLIP_REL"
  KF_LOCAL="$WORK_DIR/$KF_REL"
  SEG_OUT="$SEG_DIR/$(printf '%03d_%s.mp4' "$SHOT_IDX" "$SID")"

  if [ ! -f "$CLIP_LOCAL" ] && [ "$PULL_REMOTE" -eq 1 ]; then
    rclone copyto "${DRIVE_ROOT}/${CLIP_REL}" "$CLIP_LOCAL" --retries 3 2>/dev/null || true
  fi
  if [ ! -f "$CLIP_LOCAL" ] && [ ! -f "$KF_LOCAL" ] && [ "$PULL_REMOTE" -eq 1 ]; then
    rclone copyto "${DRIVE_ROOT}/${KF_REL}" "$KF_LOCAL" --retries 3 2>/dev/null || true
  fi

  FRAMES=$(python3 -c "import math; print(max(1, int(round(float('$DUR') * int('$FPS')))))")

  if [ -f "$CLIP_LOCAL" ]; then
    echo "[CLIP ] $SID ($TIER) -> ${DUR}s from $(basename "$CLIP_LOCAL")"
    ffmpeg -nostdin -hide_banner -loglevel error -y \
      -i "$CLIP_LOCAL" \
      -vf "scale=${OUT_W}:${OUT_H}:force_original_aspect_ratio=increase:flags=lanczos,crop=${OUT_W}:${OUT_H},fps=${FPS},tpad=stop_mode=clone:stop_duration=3.0,setsar=1" \
      -t "$DUR" -an \
      -c:v libx264 -preset veryfast -crf 17 -pix_fmt yuv420p \
      "$SEG_OUT"

  elif [ -f "$KF_LOCAL" ]; then
    echo "[STILL] $SID ($TIER) -> ${DUR}s smooth 24fps push-in from $(basename "$KF_LOCAL")"
    Z_W=$((OUT_W * 2))
    Z_H=$((OUT_H * 2))
    ffmpeg -nostdin -hide_banner -loglevel error -y \
      -loop 1 -i "$KF_LOCAL" \
      -vf "scale=${Z_W}:${Z_H}:force_original_aspect_ratio=increase:flags=lanczos,crop=${Z_W}:${Z_H},zoompan=z='min(zoom+0.0005,1.07)':d=${FRAMES}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=${OUT_W}x${OUT_H}:fps=${FPS},setsar=1" \
      -t "$DUR" -an \
      -c:v libx264 -preset veryfast -crf 17 -pix_fmt yuv420p \
      "$SEG_OUT"

  elif [ "$PLACEHOLDER" -eq 1 ]; then
    echo "[SLATE] $SID ($TIER) -> ${DUR}s dark placeholder slate"
    ffmpeg -nostdin -hide_banner -loglevel error -y \
      -f lavfi -i "color=c=#0C0E12:s=${OUT_W}x${OUT_H}:r=${FPS}:d=${DUR}" \
      -vf "drawbox=x=40:y=40:w=iw-80:h=ih-80:color=#E6C27A@0.35:t=2,setsar=1" \
      -t "$DUR" -an \
      -c:v libx264 -preset veryfast -crf 18 -pix_fmt yuv420p \
      "$SEG_OUT"
  else
    echo "ERROR: Missing clip ($CLIP_LOCAL) and keyframe ($KF_LOCAL) for shot $SID." >&2
    echo "Pass --pull to fetch from Drive, or --placeholder for a \$0 timing test." >&2
    exit 1
  fi

  printf "file '%s'\n" "$SEG_OUT" >> "$CONCAT_LIST"
done < "$SHOTS_TSV"

[ "$SHOT_IDX" -gt 0 ] || { echo "ERROR: No approved shots found in $JOB_JSON" >&2; exit 1; }

# Single-decoder concat + unified cinema grade + optional ASS burn-in + SoX master mux
FINAL_VF="$GRADE_FILTERS"
if [ -n "$ASS_PATH" ]; then
  ASS_ESC=$(ff_esc "$ASS_PATH")
  FONTS_ESC=$(ff_esc "$FONTS_DIR")
  FINAL_VF="${FINAL_VF},subtitles=filename='${ASS_ESC}':fontsdir='${FONTS_ESC}'"
fi

FINAL_MP4="$OUT_DIR/${SLUG}_final.mp4"
echo "[FINAL] Concatenating ${SHOT_IDX} shot(s) + cinema grade + muxing $(basename "$AUDIO_LOCAL")..."

ffmpeg -nostdin -hide_banner -loglevel error -y \
  -f concat -safe 0 -i "$CONCAT_LIST" \
  -i "$AUDIO_LOCAL" \
  -map 0:v:0 -map 1:a:0 \
  -vf "$FINAL_VF" \
  -c:v libx264 -profile:v high -level 4.1 -preset veryfast -crf 19 -pix_fmt yuv420p \
  -c:a aac -b:a 192k -ar 48000 -ac 2 \
  -movflags +faststart -shortest \
  "$FINAL_MP4"

# Copy deliverable to Downloads/Studio_Exports (if Android shared storage is mounted)
if [ -d "$EXPORT_DIR" ]; then
  cp -f "$FINAL_MP4" "$EXPORT_DIR/${SLUG}_final.mp4"
fi

if [ "$UPLOAD_REMOTE" -eq 1 ]; then
  RCLONE_ARGS=(copyto "$FINAL_MP4" "${DRIVE_ROOT}/06_exports/${SLUG}_final.mp4" --retries 5 -P)
  [ "$DRY_RUN" -eq 1 ] && RCLONE_ARGS+=(--dry-run)
  rclone "${RCLONE_ARGS[@]}"
fi

DUR_OUT=$(ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 "$FINAL_MP4")
SIZE_OUT=$(ls -lh "$FINAL_MP4" | awk '{print $5}')

echo ""
echo "=== MOVIE ASSEMBLY COMPLETE ==="
echo "Output   : $FINAL_MP4 ($SIZE_OUT | ${DUR_OUT}s)"
[ -f "$EXPORT_DIR/${SLUG}_final.mp4" ] && echo "Downloads: $EXPORT_DIR/${SLUG}_final.mp4"
echo "Preview  : xstudio preview $FINAL_MP4"
