#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

TMP="$HOME/studio/tmp"
EXP="$HOME/storage/downloads/Studio_Exports"
NB_LOCAL="$TMP/Colab_Monate_Align_12.ipynb"
NB_REMOTE="gdrive:Studio/Colab_Monate_Align_12.ipynb"
STATUS_REMOTE="gdrive:Studio/inbox/.monate_align_status.json"
STATUS_LOCAL="$TMP/.monate_align_status.json"
JOB_ID="monate12_$(date -u +%Y%m%d_%H%M%S)"
mkdir -p "$TMP" "$EXP"

echo "=== [1/4] Syncing style_ass.py & 12 album_lyrics/*.txt to Drive ==="
rclone copyto "$HOME/studio/scripts/style_ass.py" gdrive:Studio/scripts/style_ass.py --retries 5
rclone copy "$HOME/studio/inbox/album_lyrics/" gdrive:Studio/inbox/album_lyrics/ --retries 5
printf '{"job_id":"%s","stage":"queued","detail":"Waiting for Colab execution"}\n' "$JOB_ID" > "$STATUS_LOCAL"
rclone copyto "$STATUS_LOCAL" "$STATUS_REMOTE" --retries 5

echo "=== [2/4] Building 1-Click 12-Track Forced-Alignment Notebook ==="
python3 - "$NB_LOCAL" "$JOB_ID" << 'PYEOF'
import json, sys
nb_path, job_id = sys.argv[1], sys.argv[2]

code = f'''import gc, importlib.util, json, os, subprocess, sys, traceback
from google.colab import drive

JOB_ID = "{job_id}"
STUDIO = "/content/drive/MyDrive/Studio"
INBOX, EXPORTS, SCRIPTS = f"{{STUDIO}}/inbox", f"{{STUDIO}}/exports", f"{{STUDIO}}/scripts"
STATUS_PATH = f"{{INBOX}}/.monate_align_status.json"
WORK = "/content/monate12_work"
os.makedirs(WORK, exist_ok=True)
drive.mount("/content/drive", force_remount=False)

def set_status(stage, detail):
    with open(STATUS_PATH, "w", encoding="utf-8") as f:
        json.dump({{"job_id": JOB_ID, "stage": stage, "detail": detail}}, f)
    print(f"[{{stage}}] {{detail}}", flush=True)

TRACKS = [
    ("Asambe_Monate", "ASAMBE MONATE"),
    ("Shaya_Log_Drum", "SHAYA LOG DRUM"),
    ("Ke_Dezemba_Everyday", "KE DEZEMBA EVERYDAY"),
    ("Phakama_Groova", "PHAKAMA GROOVA"),
    ("Kumnandi_La", "KUMNANDI LA"),
    ("Bamba_Lento", "BAMBA LENTO"),
    ("Siyabangena", "SIYABANGENA"),
    ("Dlala_Grootman", "DLALA GROOTMAN"),
    ("Vibe_A_Licious", "VIBE-A-LICIOUS"),
    ("Siyagida_All_Night", "SIYAGIDA ALL NIGHT"),
    ("Chomi_Woza", "CHOMI WOZA"),
    ("Yanos_Forever", "YANOS FOREVER"),
]

try:
    set_status("installing", "Checking demucs, stable-ts, soundfile")
    need = [p for m, p in [("demucs","demucs"),("stable_whisper","stable-ts"),("soundfile","soundfile")] if importlib.util.find_spec(m) is None]
    if need:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", *need], check=True)

    import torch, soundfile as sf, stable_whisper
    from demucs.pretrained import get_model
    from demucs.apply import apply_model

    dev = "cuda" if torch.cuda.is_available() else "cpu"
    set_status("loading", f"Loading htdemucs & Whisper large-v3-turbo once on {{dev.upper()}}")
    dm = get_model("htdemucs").to(dev).eval()
    wm = stable_whisper.load_model("large-v3-turbo", device=dev)
    styler = os.path.join(SCRIPTS, "style_ass.py")

    for idx, (prefix, title) in enumerate(TRACKS, 1):
        wav_path = os.path.join(INBOX, f"{{prefix}}_Master.wav")
        lyr_path = os.path.join(INBOX, "album_lyrics", f"{{prefix}}.txt")
        set_status(f"track_{{idx}}/12", f"Demucs vocal isolation: {{prefix}}")

        tmp44 = os.path.join(WORK, f"{{prefix}}_44k.wav")
        voc_path = os.path.join(WORK, f"{{prefix}}_vocals.wav")
        subprocess.run(["ffmpeg","-nostdin","-hide_banner","-loglevel","error","-y","-i",wav_path,"-ar","44100","-ac","2",tmp44], check=True)
        data, _ = sf.read(tmp44, dtype="float32", always_2d=True)
        wav_t = torch.from_numpy(data.T)
        ref = wav_t.mean(0); mu, sd = ref.mean(), ref.std() + 1e-8
        with torch.no_grad():
            stems = apply_model(dm, ((wav_t - mu) / sd)[None].to(dev), shifts=1, split=True, overlap=0.25, progress=False)[0]
        stems = stems * sd + mu
        sf.write(voc_path, stems[dm.sources.index("vocals")].cpu().numpy().T, 44100)
        del stems, wav_t
        if dev == "cuda": torch.cuda.empty_cache()

        set_status(f"track_{{idx}}/12", f"Forced alignment + refine: {{prefix}}")
        raw_txt = open(lyr_path, encoding="utf-8").read().strip()
        try:
            res = wm.align(voc_path, raw_txt, language="en", original_split=True, regroup=False, vad=False, suppress_silence=True)
        except Exception:
            res = wm.align(voc_path, raw_txt, language="en", original_split=True, regroup=False)
        try:
            wm.refine(voc_path, res)
        except Exception as ref_err:
            print(f"-> refine skipped on {{prefix}}: {{ref_err}}", flush=True)

        words_json = os.path.join(EXPORTS, f"{{prefix}}_words.json")
        out_srt = os.path.join(EXPORTS, f"{{prefix}}.srt")
        out_ass = os.path.join(EXPORTS, f"{{prefix}}_styled.ass")
        res.save_as_json(words_json)
        res.to_srt_vtt(out_srt, segment_level=True, word_level=False)

        subprocess.run([
            sys.executable, styler,
            "-i", out_srt, "-o", out_ass,
            "--words_json", words_json, "--export_srt", out_srt,
            "--cx", "960", "--cy", "335", "--font", "Montserrat", "--font_size", "62", "--max_chars", "34",
            "--title_text", title, "--subtitle_text", "LYRICS",
            "--title_start", "0.05", "--title_end", "2.4",
            "--karaoke_mode", "kinetic", "--waveform_style", "candlelight_gold", "--offset_ms", "0"
        ], check=True)
        os.remove(tmp44); os.remove(voc_path)
        gc.collect()

    set_status("completed", "Aligned & styled all 12 Monate Nation tracks with zero-flicker ASS")
except Exception as e:
    set_status("error", f"{{e}}\\n{{traceback.format_exc()[-600:]}}")
    raise
'''

nb = {
    "nbformat": 4, "nbformat_minor": 0,
    "metadata": {"colab": {"provenance": [], "gpuType": "T4"}, "kernelspec": {"name": "python3", "display_name": "Python 3"}, "accelerator": "GPU"},
    "cells": [{"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [], "source": [line + "\n" for line in code.splitlines()]}]
}
open(nb_path, "w", encoding="utf-8").write(json.dumps(nb, indent=2))
PYEOF

echo "=== [3/4] Uploading Notebook & Fetching Colab Link ==="
rclone copyto "$NB_LOCAL" "$NB_REMOTE" --retries 5
FILE_ID="$(rclone lsjson gdrive:Studio/ --include "Colab_Monate_Align_12.ipynb" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d[0]["ID"] if d else "")')"
echo ""
echo "=================================================================="
echo "  OPEN IN CHROME & TAP PLAY (▶) ONCE (DOES ALL 12 TRACKS):"
echo "  https://colab.research.google.com/drive/${FILE_ID}"
echo "=================================================================="
echo ""

echo "=== [4/4] Polling .monate_align_status.json every 15s ==="
while true; do
  rclone copyto "$STATUS_REMOTE" "$STATUS_LOCAL" >/dev/null 2>&1 || true
  read -r JID STG DET <<< "$(python3 -c 'import json; d=json.load(open("'"$STATUS_LOCAL"'")); print(d.get("job_id",""), d.get("stage",""), d.get("detail","").replace("\n"," "))' 2>/dev/null || echo "x queued waiting")"
  echo "[$(date +%H:%M:%S)] stage=$STG | $DET"
  if [ "$JID" = "$JOB_ID" ] && [ "$STG" = "completed" ]; then break; fi
  if [ "$JID" = "$JOB_ID" ] && [ "$STG" = "error" ]; then echo "Colab error — check Chrome output."; exit 1; fi
  sleep 15
done

echo "=== Downloading all 12 _words.json, .srt & _styled.ass ==="
for P in Asambe_Monate Shaya_Log_Drum Ke_Dezemba_Everyday Phakama_Groova Kumnandi_La Bamba_Lento Siyabangena Dlala_Grootman Vibe_A_Licious Siyagida_All_Night Chomi_Woza Yanos_Forever; do
  for ext in _words.json .srt _styled.ass; do
    rclone copyto "gdrive:Studio/exports/${P}${ext}" "$TMP/${P}${ext}" --retries 5
    cp -f "$TMP/${P}${ext}" "$EXP/${P}${ext}"
  done
done
ls -lh "$TMP"/{Asambe_Monate,Shaya_Log_Drum,Ke_Dezemba_Everyday,Phakama_Groova,Kumnandi_La,Bamba_Lento,Siyabangena,Dlala_Grootman,Vibe_A_Licious,Siyagida_All_Night,Chomi_Woza,Yanos_Forever}_styled.ass
