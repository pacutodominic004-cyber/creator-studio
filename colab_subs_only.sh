#!/usr/bin/env bash
set -euo pipefail

export TMPDIR="$HOME/studio/tmp"
STUDIO_DIR="$HOME/studio"
INBOX_DIR="$STUDIO_DIR/inbox"
SCRIPTS_DIR="$STUDIO_DIR/scripts"
TMP_DIR="$STUDIO_DIR/tmp"
EXPORT_DIR="$HOME/storage/downloads/Studio_Exports"
NB_LOCAL="$TMP_DIR/Colab_Subs_Only.ipynb"
NB_REMOTE="gdrive:Studio/Colab_Subs_Only.ipynb"
STATUS_LOCAL="$TMP_DIR/.subs_status.json"
STATUS_REMOTE="gdrive:Studio/inbox/.subs_status.json"

usage() {
  cat << 'EOF'
Usage: colab_subs_only.sh [PREFIX]

Fast Colab T4 subtitle-only runner (Demucs vocals + Whisper large-v3-turbo + style_ass.py).
Skips SDXL, Depth-Anything-V2, 3D dancer, and all video rendering.

Arguments:
  PREFIX        Optional track prefix (defaults to output_prefix in ~/studio/inbox/job.json)

Options:
  -h, --help    Show this help message and exit
EOF
}

PREFIX_ARG=""
while [ $# -gt 0 ]; do
  case "$1" in
    -h|--help)
      usage
      exit 0
      ;;
    -*)
      echo "ERROR: Unknown option: $1" >&2
      usage >&2
      exit 1
      ;;
    *)
      if [ -z "$PREFIX_ARG" ]; then
        PREFIX_ARG="$1"
      else
        echo "ERROR: Unexpected extra argument: $1" >&2
        usage >&2
        exit 1
      fi
      ;;
  esac
  shift
done

for cmd in rclone python3; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "ERROR: Required command not found: $cmd" >&2
    exit 1
  fi
done

mkdir -p "$TMP_DIR" "$EXPORT_DIR"

if [ ! -f "$INBOX_DIR/job.json" ]; then
  echo "ERROR: $INBOX_DIR/job.json not found." >&2
  exit 1
fi

DEFAULT_PREFIX=$(python3 - "$INBOX_DIR/job.json" << 'PY_READ'
import json, sys
with open(sys.argv[1], encoding="utf-8") as f:
    j = json.load(f)
print(str(j.get("output_prefix") or "Video"))
PY_READ
)

PREFIX="${PREFIX_ARG:-$DEFAULT_PREFIX}"
SUBS_JOB_ID="subs_$(date -u +%Y%m%d_%H%M%S)"

echo "=== [1/4] Syncing scripts/*.py & inbox/ to Drive & stamping subs job ($PREFIX / $SUBS_JOB_ID) ==="
rclone copy "$SCRIPTS_DIR/" gdrive:Studio/scripts/ --filter "- __pycache__/**" --filter "+ *.py" --filter "- *" -P
rclone copy "$INBOX_DIR/" gdrive:Studio/inbox/ --exclude ".subs_status.json" -P

python3 - "$STATUS_LOCAL" "$SUBS_JOB_ID" "$PREFIX" << 'PY_STAMP'
import datetime, json, sys
out_path, job_id, prefix = sys.argv[1], sys.argv[2], sys.argv[3]
payload = {
    "job_id": job_id,
    "output_prefix": prefix,
    "stage": "queued",
    "state": "queued",
    "detail": "Waiting for Colab notebook execution",
    "engine": "colab_subs_only",
    "updated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
}
with open(out_path, "w", encoding="utf-8") as f:
    json.dump(payload, f, indent=2)
PY_STAMP

rclone copyto "$STATUS_LOCAL" "$STATUS_REMOTE" -P

echo "=== [2/4] Building T4 GPU Subs-Only Colab Notebook ($NB_LOCAL) ==="
python3 - "$NB_LOCAL" "$SUBS_JOB_ID" "$PREFIX" << 'PY_NB'
import json, sys

nb_path, target_job_id, target_prefix = sys.argv[1], sys.argv[2], sys.argv[3]

code = f'''import datetime, glob, importlib.util, json, os, shutil, subprocess, sys, traceback
from google.colab import drive

TARGET_JOB_ID = {json.dumps(target_job_id)}
TARGET_PREFIX = {json.dumps(target_prefix)}

STUDIO = "/content/drive/MyDrive/Studio"
INBOX = f"{{STUDIO}}/inbox"
EXPORTS = f"{{STUDIO}}/exports"
SCRIPTS = f"{{STUDIO}}/scripts"
WORK_ROOT = "/content/subs_work"
STATUS_PATH = f"{{INBOX}}/.subs_status.json"
JOB_PATH = f"{{INBOX}}/job.json"

os.makedirs(WORK_ROOT, exist_ok=True)
current_stage = "mounting"
prefix = TARGET_PREFIX

def write_status(stage, detail="", error=None, tb=None, outputs=None):
    global current_stage
    current_stage = stage
    payload = {{
        "job_id": TARGET_JOB_ID,
        "output_prefix": prefix,
        "stage": stage,
        "state": stage,
        "detail": str(detail),
        "engine": "colab_subs_only",
        "updated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }}
    if error:
        payload["error"] = str(error)[:800]
    if tb:
        payload["traceback"] = str(tb)[-4000:]
    if outputs:
        payload["outputs"] = outputs
    if os.path.isdir(INBOX):
        with open(STATUS_PATH, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
    print(f"[stage: {{stage}}] {{detail}}", flush=True)

print(f"=== COLAB SUBS-ONLY RUNNER | {{TARGET_PREFIX}} (Job {{TARGET_JOB_ID}}) ===", flush=True)
print("[stage: mounting] Mounting Google Drive...", flush=True)

try:
    if not os.path.exists("/content/drive/MyDrive"):
        drive.mount("/content/drive")

    os.makedirs(EXPORTS, exist_ok=True)
    write_status("mounting", "Google Drive mounted; verifying GPU & job config")
    subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"], check=False)

    assert os.path.exists(JOB_PATH), f"Missing {{JOB_PATH}}"
    with open(JOB_PATH, encoding="utf-8") as f:
        cfg = json.load(f)

    cfg_prefix = str(cfg.get("output_prefix") or "Video")
    prefix = TARGET_PREFIX or cfg_prefix
    styler_py = os.path.join(SCRIPTS, "style_ass.py")
    assert os.path.exists(styler_py), f"Missing style_ass.py in {{SCRIPTS}}"

    def resolve_audio():
        audio_fn = str(cfg.get("audio_filename", "AUTO"))
        if prefix == cfg_prefix and audio_fn.upper() != "AUTO":
            cand = os.path.join(INBOX, audio_fn)
            if os.path.exists(cand):
                return cand
        for exact in (f"{{prefix}}_Master.wav", f"{{prefix}}.wav", f"{{prefix}}.mp3"):
            cand = os.path.join(INBOX, exact)
            if os.path.exists(cand):
                return cand
        for pat in (f"{{prefix}}*.wav", f"{{prefix}}*.mp3"):
            matches = sorted(glob.glob(os.path.join(INBOX, pat)), key=os.path.getmtime, reverse=True)
            if matches:
                return matches[0]
        if audio_fn.upper() != "AUTO":
            cand = os.path.join(INBOX, audio_fn)
            if os.path.exists(cand):
                return cand
        for pat in ("*.wav", "*.mp3"):
            matches = sorted(glob.glob(os.path.join(INBOX, pat)), key=os.path.getmtime, reverse=True)
            if matches:
                return matches[0]
        raise FileNotFoundError(f"No matching audio file found in {{INBOX}} for prefix {{prefix}}")

    def resolve_lyrics():
        if prefix == cfg_prefix:
            return os.path.join(INBOX, cfg.get("lyrics_filename", "lyrics.txt"))
        for cand_name in (f"{{prefix}}_lyrics.txt", f"{{prefix}}.txt", cfg.get("lyrics_filename", "lyrics.txt")):
            cand = os.path.join(INBOX, cand_name)
            if os.path.exists(cand):
                return cand
        return os.path.join(INBOX, cfg.get("lyrics_filename", "lyrics.txt"))

    wav_path = resolve_audio()
    lyr_path = resolve_lyrics()
    print(f"-> Audio: {{wav_path}}", flush=True)
    print(f"-> Lyrics: {{lyr_path}} (exists={{os.path.exists(lyr_path)}})", flush=True)

    # 1. Install minimal subs-only dependencies (skip SDXL, Depth-Anything-V2, video libs)
    write_status("installing", "Checking/installing demucs, stable-ts, pysubs2, soundfile")
    need = [
        pkg for mod, pkg in (
            ("stable_whisper", "stable-ts"),
            ("pysubs2", "pysubs2"),
            ("soundfile", "soundfile"),
            ("demucs", "demucs"),
        )
        if importlib.util.find_spec(mod) is None
    ]
    if need:
        print(f"-> Installing {{', '.join(need)}}...", flush=True)
        subprocess.run([sys.executable, "-m", "pip", "install", "-q"] + need, check=True)
    if not shutil.which("ffmpeg") and shutil.which("apt-get"):
        subprocess.run(["apt-get", "-qq", "update"], check=False)
        subprocess.run(["apt-get", "-qq", "install", "-y", "ffmpeg"], check=False)

    import torch, soundfile as sf, pysubs2, stable_whisper

    dev = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"-> Compute device: {{dev.upper()}}", flush=True)

    # 2. Demucs vocal stem separation ONLY
    align_src = wav_path
    if cfg.get("use_demucs_align", True):
        write_status("demucs", f"Isolating vocals with Demucs htdemucs on {{dev.upper()}}")
        try:
            from demucs.pretrained import get_model
            from demucs.apply import apply_model
            tmp44 = os.path.join(WORK_ROOT, "tmp_44k.wav")
            subprocess.run([
                "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                "-i", wav_path, "-ar", "44100", "-ac", "2", tmp44,
            ], check=True)
            data, _ = sf.read(tmp44, dtype="float32", always_2d=True)
            wav = torch.from_numpy(data.T)
            m = get_model("htdemucs").to(dev).eval()
            ref = wav.mean(0)
            mu, sd = ref.mean(), ref.std() + 1e-8
            with torch.no_grad():
                stems = apply_model(
                    m, ((wav - mu) / sd)[None].to(dev),
                    shifts=1, split=True, overlap=0.25, progress=False,
                )[0]
            stems = stems * sd + mu
            voc_path = os.path.join(WORK_ROOT, f"{{prefix}}_vocals.wav")
            sf.write(voc_path, stems[m.sources.index("vocals")].cpu().numpy().T, 44100)
            del m, stems, wav
            if dev == "cuda":
                torch.cuda.empty_cache()
            align_src = voc_path
            print(f"-> Vocal stem ready: {{voc_path}}", flush=True)
        except Exception as demucs_err:
            print(f"-> Demucs fallback to full mix ({{demucs_err}})", flush=True)
            align_src = wav_path
    else:
        write_status("demucs", "Skipped Demucs (use_demucs_align=false); using full mix")

    # 3. Whisper large-v3-turbo word-level alignment
    w_model = cfg.get("whisper_model", "large-v3-turbo")
    write_status("whisper", f"Running Whisper {{w_model}} word-level alignment on {{dev.upper()}}")
    model = stable_whisper.load_model(w_model, device=dev)
    align_mode = cfg.get("align_mode", "auto")
    use_lyrics = (
        os.path.exists(lyr_path)
        and bool(open(lyr_path, encoding="utf-8").read().strip())
        and align_mode != "transcribe"
    )
    res = None
    if use_lyrics:
        raw_txt = open(lyr_path, encoding="utf-8").read().strip()
        try:
            res = model.align(
                align_src, raw_txt,
                language="en", original_split=True, regroup=True,
                token_step=200, suppress_silence=True, vad=True,
            )
        except TypeError:
            res = model.align(align_src, raw_txt, language="en", original_split=True)
        segs = [s for s in res.segments if s.text.strip()]
        bad = sum(1 for s in segs if (s.end - s.start) < 0.45 or (s.end - s.start) > 12.0)
        if align_mode == "auto" and (not segs or bad / max(1, len(segs)) > 0.15):
            print(f"-> Alignment drift detected ({{bad}}/{{len(segs)}} bad cues). Switching to vocal transcribe!", flush=True)
            res = None
    if res is None:
        res = model.transcribe(align_src, language="en", vad=True)
    try:
        res.split_by_length(max_chars=int(cfg.get("max_chars", 34)))
    except Exception:
        pass
    del model
    if dev == "cuda":
        torch.cuda.empty_cache()

    raw_srt = os.path.join(WORK_ROOT, f"{{prefix}}_raw.srt")
    raw_words_json = os.path.join(WORK_ROOT, f"{{prefix}}_words.json")
    out_ass = os.path.join(EXPORTS, f"{{prefix}}_styled.ass")
    out_srt = os.path.join(EXPORTS, f"{{prefix}}.srt")

    res.to_srt_vtt(raw_srt, segment_level=True, word_level=False)
    try:
        res.save_as_json(raw_words_json)
    except Exception:
        raw_words_json = ""

    off_ms = int(cfg.get("sync_offset_ms", 0))
    if off_ms != 0:
        ss = pysubs2.load(raw_srt, encoding="utf-8")
        ss.shift(ms=off_ms)
        for ev in ss:
            ev.start = max(0, ev.start)
            ev.end = max(ev.start + 200, ev.end)
        ss.save(raw_srt, format_="srt")

    # 4. Run style_ass.py to export <Prefix>.srt and <Prefix>_styled.ass
    write_status("styling", f"Styling {{prefix}}.srt & {{prefix}}_styled.ass via style_ass.py")
    intro_title = cfg.get("intro_title", "") if prefix == cfg_prefix else prefix.replace("_", " ").upper()
    s_cmd = [
        sys.executable, styler_py,
        "-i", raw_srt,
        "-o", out_ass,
        "--preset", str(cfg.get("layout_preset", "sky_window")),
        "--cx", str(cfg.get("sky_cx", 960)),
        "--cy", str(cfg.get("sky_cy", 235)),
        "--font", str(cfg.get("font", "Montserrat")),
        "--font_size", str(cfg.get("font_size", 68)),
        "--max_chars", str(cfg.get("max_chars", 32)),
        "--title_text", str(intro_title),
        "--subtitle_text", str(cfg.get("intro_subtitle", "LYRICS")),
        "--title_start", str(cfg.get("intro_start", 0.1)),
        "--title_end", str(cfg.get("intro_end", 2.3)),
        "--export_srt", out_srt,
        "--words_json", raw_words_json,
        "--karaoke_mode", str(cfg.get("karaoke_mode", "kinetic")),
        "--waveform_style", str(cfg.get("waveform_style", "candlelight_gold")),
        "--offset_ms", str(off_ms),
    ]
    s_out = subprocess.run(s_cmd, capture_output=True, text=True, check=True)
    if s_out.stdout.strip():
        print(s_out.stdout.strip(), flush=True)

    assert os.path.exists(out_srt) and os.path.getsize(out_srt) > 0, f"Missing or empty {{out_srt}}"
    assert os.path.exists(out_ass) and os.path.getsize(out_ass) > 0, f"Missing or empty {{out_ass}}"

    write_status(
        "completed",
        f"Exported {{os.path.basename(out_srt)}} & {{os.path.basename(out_ass)}} to Drive",
        outputs={{
            "srt": os.path.basename(out_srt),
            "ass": os.path.basename(out_ass),
            "srt_bytes": os.path.getsize(out_srt),
            "ass_bytes": os.path.getsize(out_ass),
        }},
    )
    print(f"\\n=== SUBS-ONLY COMPLETE: {{prefix}}.srt & {{prefix}}_styled.ass exported to Drive! Switch back to Termux! ===", flush=True)

except Exception as e:
    tb_str = traceback.format_exc()
    write_status("failed", f"Failed in stage '{{current_stage}}': {{e}}", error=e, tb=tb_str)
    print(f"\\n=== SUBS-ONLY FAILED ({{current_stage}}): {{e}} ===\\n{{tb_str}}", flush=True)
    raise
'''

nb = {
    "nbformat": 4,
    "nbformat_minor": 0,
    "metadata": {
        "colab": {"provenance": [], "gpuType": "T4"},
        "kernelspec": {"name": "python3", "display_name": "Python 3"},
        "language_info": {"name": "python"},
        "accelerator": "GPU",
    },
    "cells": [
        {
            "cell_type": "code",
            "execution_count": None,
            "metadata": {},
            "outputs": [],
            "source": [line + "\n" for line in code.splitlines()],
        }
    ],
}

with open(nb_path, "w", encoding="utf-8") as f:
    json.dump(nb, f, indent=2)
PY_NB

echo "=== [3/4] Uploading Notebook & Fetching Direct Colab Link ==="
rclone copyto "$NB_LOCAL" "$NB_REMOTE" -P

FILE_ID=$(rclone lsjson "$NB_REMOTE" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d[0]["ID"] if d else "")')
if [ -z "$FILE_ID" ]; then
  echo "ERROR: Could not fetch Google Drive File ID for $NB_REMOTE" >&2
  exit 1
fi

COLAB_URL="https://colab.research.google.com/drive/${FILE_ID}"

echo ""
echo "=================================================================="
echo "  OPEN THIS LINK IN CHROME & TAP PLAY (▶) ON THE SINGLE CELL:"
echo "  $COLAB_URL"
echo "=================================================================="
echo "  Track Prefix : $PREFIX"
echo "  Subs Job ID  : $SUBS_JOB_ID"
echo "  Pipeline     : Demucs vocals -> Whisper large-v3-turbo -> style_ass.py"
echo "  (T4 GPU pre-selected. Approve Drive access once, then switch"
echo "   back to Termux — SRT & styled ASS auto-download on completion.)"
echo ""
echo "=== [4/4] Polling .subs_status.json every 10s (Ctrl+C to stop) ==="

while true; do
  STATUS_JSON=$(rclone cat "$STATUS_REMOTE" 2>/dev/null || echo "{}")
  IFS=$'\t' read -r STAGE JID DETAIL < <(printf '%s' "$STATUS_JSON" | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
    stage = str(d.get("stage") or d.get("state") or "unknown").replace("\t", " ").replace("\n", " ")
    jid = str(d.get("job_id") or "none").replace("\t", " ").replace("\n", " ")
    detail = str(d.get("detail") or "").replace("\t", " ").replace("\n", " ")
    print(f"{stage}\t{jid}\t{detail}")
except Exception:
    print("unknown\tnone\t")
')

  if [ -n "$DETAIL" ]; then
    echo "[$(date +%H:%M:%S)] stage=$STAGE | job=$JID | $DETAIL"
  else
    echo "[$(date +%H:%M:%S)] stage=$STAGE | job=$JID"
  fi

  if [ "$STAGE" = "completed" ] && [ "$JID" = "$SUBS_JOB_ID" ]; then
    echo ""
    echo "=== SUBS COMPLETE! Downloading ${PREFIX}.srt & ${PREFIX}_styled.ass ==="
    rclone copyto "gdrive:Studio/exports/${PREFIX}.srt" "$TMP_DIR/${PREFIX}.srt" -P
    rclone copyto "gdrive:Studio/exports/${PREFIX}_styled.ass" "$TMP_DIR/${PREFIX}_styled.ass" -P
    cp -f "$TMP_DIR/${PREFIX}.srt" "$EXPORT_DIR/${PREFIX}.srt"
    cp -f "$TMP_DIR/${PREFIX}_styled.ass" "$EXPORT_DIR/${PREFIX}_styled.ass"
    echo ""
    echo "Saved to ~/studio/tmp/ and ~/storage/downloads/Studio_Exports/:"
    ls -lh "$TMP_DIR/${PREFIX}.srt" "$TMP_DIR/${PREFIX}_styled.ass" \
           "$EXPORT_DIR/${PREFIX}.srt" "$EXPORT_DIR/${PREFIX}_styled.ass"
    echo ""
    echo "Next step (fast local 1080p render):"
    echo "  $SCRIPTS_DIR/local_render.sh \"$PREFIX\""
    break
  elif [ "$STAGE" = "failed" ] && [ "$JID" = "$SUBS_JOB_ID" ]; then
    echo ""
    echo "=== SUBS FAILED (job=$JID) ==="
    printf '%s' "$STATUS_JSON" | python3 -c '
import json, sys
raw = sys.stdin.read()
try:
    d = json.loads(raw)
    if d.get("error"):
        print("Error:", d["error"])
    if d.get("traceback"):
        print("\nTraceback:\n" + d["traceback"])
except Exception:
    print(raw)
'
    exit 1
  fi

  sleep 10
done
