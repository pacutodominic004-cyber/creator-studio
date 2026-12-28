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
XFADE_SEC="0"
XFADE_TRANSITION="fade"
MAX_XFADE_INPUTS=6
PULL_REMOTE=0
UPLOAD_REMOTE=0
DRY_RUN=0
PLACEHOLDER=0
ALLOW_ANIMATIC=0
NATIVE_RES=0
NO_GRAIN=0
JOB_JSON=""

usage() {
  cat << 'HELP'
Usage: movie_assemble.sh <movie_job.json> [OPTIONS]

Assembles multi-tier AI movie shots (still_push, depth_25d, wan22_i2v, ltx25_av)
into one frame-locked, cinema-graded MP4 muxed with movie_sox.py FINAL_MASTER.wav.

Options:
  --xfade <sec>       Centered cross-dissolve duration between consecutive shots
                      (default: 0 = hard cuts; recommended: 0.35)
  --transition <name> FFmpeg xfade transition style (default: fade; e.g. dissolve, fadeblack)
  --lut <file.cube>   Apply a 3D LUT via FFmpeg lut3d (default: built-in subtle cinema grade)
  --ass <file.ass>    Burn in synced ASS subtitles (uses ~/studio/assets/fonts)
  --pull              Pull missing clips/keyframes/audio from drive_root via rclone copyto
  --upload            Upload final MP4 to <drive_root>/06_exports/ (additive rclone copyto)
  --dry-run           Preview rclone upload without writing to Drive
  --animatic          Allow still-photo push-ins for missing AI video clips (draft preview only)
  --placeholder       Generate dark #0C0E12 timing slates for missing shots ($0 timing test)
  --native-res        Keep movie_job.json render resolution instead of mastering to 1080p
  --no-grain          Skip subtle 35mm film grain overlay
  -h, --help          Show this help message
HELP
}

while [ $# -gt 0 ]; do
  case "$1" in
    --xfade) XFADE_SEC="${2:?Missing seconds for --xfade}"; shift 2 ;;
    --transition) XFADE_TRANSITION="${2:?Missing style for --transition}"; shift 2 ;;
    --lut) LUT_PATH="${2:?Missing path for --lut}"; shift 2 ;;
    --ass) ASS_PATH="${2:?Missing path for --ass}"; shift 2 ;;
    --pull) PULL_REMOTE=1; shift ;;
    --upload) UPLOAD_REMOTE=1; shift ;;
    --dry-run|-n) DRY_RUN=1; shift ;;
    --animatic) ALLOW_ANIMATIC=1; shift ;;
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
command -v ffprobe >/dev/null 2>&1 || { echo "ERROR: ffprobe not installed" >&2; exit 1; }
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

# Build unified visual grade filter chain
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

# Extract approved shots & compute exact centered-xfade compensated segment durations
SHOTS_TSV="$SEG_DIR/shots.tsv"
EFF_XFADE=$(python3 - "$JOB_JSON" "$SHOTS_TSV" "$XFADE_SEC" << 'PY_SHOTS'
import json, math, sys

d = json.load(open(sys.argv[1], encoding="utf-8"))
out_tsv = sys.argv[2]
req_x = max(0.0, float(sys.argv[3]))

shots = [s for s in d.get("shots", []) if s.get("approved", True)]
n = len(shots)
if n == 0:
    open(out_tsv, "w", encoding="utf-8").close()
    print("0")
    raise SystemExit(0)

durs = [max(0.2, float(s.get("audio_sec", 4.0))) for s in shots]
if req_x > 0.0 and n >= 2:
    max_safe = math.floor(min(durs) * 0.45 * 1000.0) / 1000.0
    if req_x > max_safe:
        print(
            f"[WARN] Requested --xfade {req_x:.3f}s exceeds safe limit for shortest shot "
            f"({min(durs):.3f}s); clamping to {max_safe:.3f}s.",
            file=sys.stderr,
        )
        eff_x = max_safe
    else:
        eff_x = req_x
else:
    eff_x = 0.0

with open(out_tsv, "w", encoding="utf-8") as f:
    for idx, (s, audio_dur) in enumerate(zip(shots, durs)):
        if eff_x <= 0.0:
            seg_dur = audio_dur
        elif idx == 0 or idx == n - 1:
            seg_dur = audio_dur + (eff_x / 2.0)
        else:
            seg_dur = audio_dur + eff_x
        sid = s["shot_id"]
        tier = s.get("render_tier", "still_push")
        clip_rel = s.get("clip_raw") or f"04_clips_raw/{sid}.mp4"
        kf_rel = s.get("keyframe") or f"03_keyframes/{sid}.png"
        f.write(f"{sid}\t{tier}\t{audio_dur:.3f}\t{seg_dur:.3f}\t{clip_rel}\t{kf_rel}\n")

print(f"{eff_x:.3f}" if eff_x > 0.0 else "0")
PY_SHOTS
)

CONCAT_LIST="$SEG_DIR/concat.txt"
: > "$CONCAT_LIST"
SEG_FILES=()

if [ "$EFF_XFADE" = "0" ]; then
  echo "=== ASSEMBLING MOVIE: ${SLUG} (${OUT_W}x${OUT_H} @ ${FPS}fps | hard cuts) ==="
else
  echo "=== ASSEMBLING MOVIE: ${SLUG} (${OUT_W}x${OUT_H} @ ${FPS}fps | xfade=${EFF_XFADE}s ${XFADE_TRANSITION}) ==="
fi

SHOT_IDX=0

while IFS=$'\t' read -r SID TIER AUDIO_DUR SEG_DUR CLIP_REL KF_REL; do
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

  FRAMES=$(python3 -c "print(max(1, int(round(float('$SEG_DUR') * int('$FPS')))))")
  DUR_NOTE="${AUDIO_DUR}s"
  [ "$EFF_XFADE" != "0" ] && DUR_NOTE="${AUDIO_DUR}s (render ${SEG_DUR}s w/ dissolve overlap)"

  if [ -f "$CLIP_LOCAL" ]; then
    echo "[CLIP ] $SID ($TIER) -> ${DUR_NOTE} from $(basename "$CLIP_LOCAL")"
    ffmpeg -nostdin -hide_banner -loglevel error -y \
      -i "$CLIP_LOCAL" \
      -vf "scale=${OUT_W}:${OUT_H}:force_original_aspect_ratio=increase:flags=lanczos,crop=${OUT_W}:${OUT_H},fps=${FPS},tpad=stop_mode=clone:stop_duration=4.0,setsar=1" \
      -t "$SEG_DUR" -an \
      -c:v libx264 -preset veryfast -crf 17 -pix_fmt yuv420p -video_track_timescale 24000 \
      "$SEG_OUT"

  elif [ -f "$KF_LOCAL" ] && { [ "$TIER" = "still_push" ] || [ "$ALLOW_ANIMATIC" -eq 1 ]; }; then
    echo "[STILL] $SID ($TIER) -> ${DUR_NOTE} smooth 24fps push-in from $(basename "$KF_LOCAL")"
    Z_W=$((OUT_W * 2))
    Z_H=$((OUT_H * 2))
    ffmpeg -nostdin -hide_banner -loglevel error -y \
      -loop 1 -i "$KF_LOCAL" \
      -vf "scale=${Z_W}:${Z_H}:force_original_aspect_ratio=increase:flags=lanczos,crop=${Z_W}:${Z_H},zoompan=z='min(zoom+0.0005,1.07)':d=${FRAMES}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=${OUT_W}x${OUT_H}:fps=${FPS},setsar=1" \
      -t "$SEG_DUR" -an \
      -c:v libx264 -preset veryfast -crf 17 -pix_fmt yuv420p -video_track_timescale 24000 \
      "$SEG_OUT"

  elif [ "$PLACEHOLDER" -eq 1 ]; then
    echo "[SLATE] $SID ($TIER) -> ${DUR_NOTE} dark placeholder slate"
    ffmpeg -nostdin -hide_banner -loglevel error -y \
      -f lavfi -i "color=c=#0C0E12:s=${OUT_W}x${OUT_H}:r=${FPS}:d=${SEG_DUR}" \
      -vf "drawbox=x=40:y=40:w=iw-80:h=ih-80:color=#E6C27A@0.35:t=2,setsar=1" \
      -t "$SEG_DUR" -an \
      -c:v libx264 -preset veryfast -crf 18 -pix_fmt yuv420p -video_track_timescale 24000 \
      "$SEG_OUT"
  else
    echo "ERROR: Missing real AI video clip ($CLIP_LOCAL) for shot $SID ($TIER)." >&2
    echo "Refusing to substitute a photo slideshow. Render via rmovie first, or pass --animatic for a draft preview." >&2
    echo "Pass --pull to fetch from Drive, or --placeholder for a \$0 timing test." >&2
    exit 1
  fi

  SEG_FILES+=("$SEG_OUT")
  printf "file '%s'\n" "$SEG_OUT" >> "$CONCAT_LIST"
done < "$SHOTS_TSV"

[ "$SHOT_IDX" -gt 0 ] || { echo "ERROR: No approved shots found in $JOB_JSON" >&2; exit 1; }

FINAL_VF="$GRADE_FILTERS"
if [ -n "$ASS_PATH" ]; then
  ASS_ESC=$(ff_esc "$ASS_PATH")
  FONTS_ESC=$(ff_esc "$FONTS_DIR")
  FINAL_VF="${FINAL_VF},subtitles=filename='${ASS_ESC}':fontsdir='${FONTS_ESC}'"
fi

build_xfade_fc() {
  local fc_out="$1"
  local trans="$2"
  local xdur="$3"
  local post_vf="$4"
  shift 4
  python3 - "$fc_out" "$trans" "$xdur" "$post_vf" "$@" << 'PY_FC'
import subprocess, sys

fc_out, trans, xdur_s, post_vf = sys.argv[1:5]
files = sys.argv[5:]
xdur = float(xdur_s)

def probe_dur(p: str) -> float:
    out = subprocess.check_output(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            p,
        ],
        text=True,
    ).strip()
    return float(out)

durs = [probe_dur(p) for p in files]
lines = []
for i in range(len(files)):
    lines.append(f"[{i}:v]settb=1/24000,setpts=PTS-STARTPTS[v{i}];")

prev = "v0"
running = durs[0]
for i in range(1, len(files)):
    offset = max(0.0, running - xdur)
    is_last = (i == len(files) - 1)
    lbl = "xlast" if (is_last and post_vf) else ("vout" if is_last else f"x{i}")
    lines.append(
        f"[{prev}][v{i}]xfade=transition={trans}:duration={xdur:.3f}:offset={offset:.4f}[{lbl}];"
    )
    prev = lbl
    running = offset + durs[i]

if post_vf:
    lines.append(f"[xlast]{post_vf},tpad=stop_mode=clone:stop_duration=1.0[vout]")
else:
    lines[-1] = lines[-1].rstrip(";")

with open(fc_out, "w", encoding="utf-8") as f:
    f.write("\n".join(lines) + "\n")
PY_FC
}

FINAL_MP4="$OUT_DIR/${SLUG}_final.mp4"

if [ "$EFF_XFADE" = "0" ] || [ "${#SEG_FILES[@]}" -lt 2 ]; then
  echo "[FINAL] Concatenating ${SHOT_IDX} shot(s) + cinema grade + muxing $(basename "$AUDIO_LOCAL")..."
  ffmpeg -nostdin -hide_banner -loglevel error -y \
    -f concat -safe 0 -i "$CONCAT_LIST" \
    -i "$AUDIO_LOCAL" \
    -map 0:v:0 -map 1:a:0 \
    -vf "${FINAL_VF},tpad=stop_mode=clone:stop_duration=1.0" \
    -c:v libx264 -profile:v high -level 4.1 -preset veryfast -crf 19 -pix_fmt yuv420p \
    -c:a aac -b:a 192k -ar 48000 -ac 2 \
    -movflags +faststart -shortest \
    "$FINAL_MP4"
else
  # RAM-safe hierarchical chunking: never decode more than MAX_XFADE_INPUTS streams at once
  CUR_FILES=("${SEG_FILES[@]}")
  ROUND=1
  while [ "${#CUR_FILES[@]}" -gt "$MAX_XFADE_INPUTS" ]; do
    NEXT_FILES=()
    CHUNK_IDX=0
    IDX=0
    TOTAL_CUR="${#CUR_FILES[@]}"
    while [ "$IDX" -lt "$TOTAL_CUR" ]; do
      CHUNK=("${CUR_FILES[@]:$IDX:$MAX_XFADE_INPUTS}")
      if [ "${#CHUNK[@]}" -eq 1 ]; then
        NEXT_FILES+=("${CHUNK[0]}")
      else
        CHUNK_OUT="$SEG_DIR/$(printf 'chunk_r%d_%02d.mp4' "$ROUND" "$CHUNK_IDX")"
        FC_CHUNK="$SEG_DIR/$(printf 'chunk_r%d_%02d.fc' "$ROUND" "$CHUNK_IDX")"
        echo "[XFADE] Round ${ROUND} chunk ${CHUNK_IDX} (${#CHUNK[@]} clips, ${EFF_XFADE}s ${XFADE_TRANSITION})..."
        build_xfade_fc "$FC_CHUNK" "$XFADE_TRANSITION" "$EFF_XFADE" "" "${CHUNK[@]}"
        FF_IN=()
        for f in "${CHUNK[@]}"; do FF_IN+=(-i "$f"); done
        ffmpeg -nostdin -hide_banner -loglevel error -y \
          "${FF_IN[@]}" \
          -/filter_complex "$FC_CHUNK" \
          -map "[vout]" -an \
          -c:v libx264 -preset veryfast -crf 15 -pix_fmt yuv420p -video_track_timescale 24000 \
          "$CHUNK_OUT"
        NEXT_FILES+=("$CHUNK_OUT")
      fi
      IDX=$((IDX + MAX_XFADE_INPUTS))
      CHUNK_IDX=$((CHUNK_IDX + 1))
    done
    CUR_FILES=("${NEXT_FILES[@]}")
    ROUND=$((ROUND + 1))
  done

  FC_FINAL="$SEG_DIR/xfade_final.fc"
  echo "[FINAL] Applying final ${EFF_XFADE}s ${XFADE_TRANSITION} (${#CUR_FILES[@]} stream(s)) + cinema grade + muxing $(basename "$AUDIO_LOCAL")..."
  build_xfade_fc "$FC_FINAL" "$XFADE_TRANSITION" "$EFF_XFADE" "$FINAL_VF" "${CUR_FILES[@]}"
  FF_IN=()
  for f in "${CUR_FILES[@]}"; do FF_IN+=(-i "$f"); done
  AUDIO_IN_IDX="${#CUR_FILES[@]}"

  ffmpeg -nostdin -hide_banner -loglevel error -y \
    "${FF_IN[@]}" -i "$AUDIO_LOCAL" \
    -/filter_complex "$FC_FINAL" \
    -map "[vout]" -map "${AUDIO_IN_IDX}:a:0" \
    -c:v libx264 -profile:v high -level 4.1 -preset veryfast -crf 19 -pix_fmt yuv420p \
    -c:a aac -b:a 192k -ar 48000 -ac 2 \
    -movflags +faststart -shortest \
    "$FINAL_MP4"
fi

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
AUDIO_DUR_OUT=$(ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 "$AUDIO_LOCAL")
SIZE_OUT=$(ls -lh "$FINAL_MP4" | awk '{print $5}')

echo ""
echo "=== MOVIE ASSEMBLY COMPLETE ==="
echo "Output   : $FINAL_MP4 ($SIZE_OUT | video=${DUR_OUT}s | master_audio=${AUDIO_DUR_OUT}s)"
[ -f "$EXPORT_DIR/${SLUG}_final.mp4" ] && echo "Downloads: $EXPORT_DIR/${SLUG}_final.mp4"
echo "Preview  : xstudio preview $FINAL_MP4"
