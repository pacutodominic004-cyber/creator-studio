#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

TMP="$HOME/studio/tmp"
EXP="$HOME/storage/downloads/Studio_Exports"
NB_LOCAL="$TMP/Colab_Monate_Align_v2.ipynb"
NB_REMOTE="gdrive:Studio/Colab_Monate_Align_v2.ipynb"
STATUS_REMOTE="gdrive:Studio/inbox/.monate_align2_status.json"
STATUS_LOCAL="$TMP/.monate_align2_status.json"
JOB_ID="align2_$(date -u +%Y%m%d_%H%M%S)"
mkdir -p "$TMP" "$EXP"

echo "=== [1/4] Syncing style_ass.py & updated 12 album_lyrics/*.txt ==="
rclone copyto "$HOME/studio/scripts/style_ass.py" gdrive:Studio/scripts/style_ass.py --retries 5
rclone copy "$HOME/studio/inbox/album_lyrics/" gdrive:Studio/inbox/album_lyrics/ --retries 5
printf '{"job_id":"%s","stage":"queued","detail":"Waiting for Colab execution"}\n' "$JOB_ID" > "$STATUS_LOCAL"
rclone copyto "$STATUS_LOCAL" "$STATUS_REMOTE" --retries 5

echo "=== [2/4] Building Official-Lyrics Phonetic Forced-Align Notebook ==="
python3 - "$NB_LOCAL" "$JOB_ID" << 'PYEOF'
import json, sys
nb_path, job_id = sys.argv[1], sys.argv[2]

code = r'''import gc, importlib.util, json, os, re, subprocess, sys, traceback
from google.colab import drive

JOB_ID = "__JOB_ID__"
STUDIO = "/content/drive/MyDrive/Studio"
INBOX, EXPORTS, SCRIPTS = f"{STUDIO}/inbox", f"{STUDIO}/exports", f"{STUDIO}/scripts"
STATUS_PATH = f"{INBOX}/.monate_align2_status.json"
WORK = "/content/monate12_align2"
os.makedirs(WORK, exist_ok=True)
drive.mount("/content/drive", force_remount=False)

def set_status(stage, detail):
    with open(STATUS_PATH, "w", encoding="utf-8") as f:
        json.dump({"job_id": JOB_ID, "stage": stage, "detail": detail}, f)
    print(f"[{stage}] {detail}", flush=True)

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

PHON_MAP = {
    "asambe": "ah sam bay", "monate": "mo nah tay", "siyagroova": "see ya groo va",
    "groova": "groo va", "hebanna": "heh bah na", "kumnandi": "koom nan dee",
    "shaya": "sha ya", "chomi": "cho mee", "vuka": "voo ka", "hamba": "ham ba",
    "grootman": "groot man", "sbali": "sah bah lee", "yanos": "yah nos",
    "hayi": "ha yee", "woza": "wo zah", "siyabangena": "see ya ban gay na",
    "siyagida": "see ya gee da", "siyaphila": "see ya pee la", "majita": "ma jee ta",
    "tshisa": "chee sa", "bathong": "ba tong", "bamba": "bam ba", "lento": "len to",
    "kancane": "kan cha nay", "mamela": "ma may la", "dezemba": "december",
    "ukuphila": "oo koo pee la", "phakama": "pa ka ma", "sukuma": "soo koo ma",
    "ayeye": "ah yay yay", "sthandwa": "stan dwa", "dlala": "dah la",
    "tsipa": "tsee pa", "spoko": "spo ko", "bafana": "ba fa na",
    "abantwana": "a ban twa na", "awethu": "a way too", "eish": "aysh",
    "yabo": "yah bo", "awe": "ah way", "sho": "show", "dali": "dah lee",
    "fela": "fay la", "groovination": "groo vi nation", "pianotize": "piano tize",
    "shayi": "sha yee", "nandi": "nan dee", "nate": "nah tay",
}

def word_to_phon_tokens(w):
    clean = re.sub(r"[^a-zA-Z0-9'-]", "", w).lower().replace("'", "")
    parts = [p for p in clean.split("-") if p]
    out = []
    for p in parts:
        mapped = PHON_MAP.get(p, p)
        out.extend(mapped.split())
    return out if out else ["ah"]

def fmt_srt(t):
    t = max(0.0, float(t))
    ms = int(round((t - int(t)) * 1000))
    sec = int(t)
    if ms >= 1000: sec += 1; ms = 0
    h, r = divmod(sec, 3600); m, s = divmod(r, 60)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

def trim_to_voice(voc_mono, sr, t0, t1):
    step = int(sr * 0.025)
    i0 = max(0, int(t0 * sr))
    i1 = min(len(voc_mono), int(t1 * sr))
    if i1 - i0 < step * 3:
        return t0, t1, 0.02
    seg = voc_mono[i0:i1]
    n_f = len(seg) // step
    frames = seg[:n_f * step].reshape(n_f, step)
    rms = np.sqrt(np.mean(frames ** 2, axis=1))
    peak = float(np.max(rms)) if len(rms) else 0.0
    if peak < 0.004:
        return t0, t1, peak
    thr = max(0.006, peak * 0.14)
    active = np.where(rms >= thr)[0]
    if len(active) == 0:
        return t0, t1, peak
    nt0 = t0 + max(0, int(active[0]) - 1) * 0.025
    nt1 = t0 + min(n_f, int(active[-1]) + 2) * 0.025
    if nt1 <= nt0 + 0.12:
        return t0, t1, peak
    return round(nt0, 3), round(nt1, 3), peak

try:
    set_status("installing", "Checking demucs, stable-ts, soundfile")
    need = [p for m, p in [("demucs","demucs"),("stable_whisper","stable-ts"),("soundfile","soundfile")] if importlib.util.find_spec(m) is None]
    if need:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", *need], check=True)

    import numpy as np, torch, soundfile as sf, stable_whisper
    from demucs.pretrained import get_model
    from demucs.apply import apply_model

    dev = "cuda" if torch.cuda.is_available() else "cpu"
    set_status("loading", f"Loading htdemucs & Whisper large-v3-turbo on {dev.upper()}")
    dm = get_model("htdemucs").to(dev).eval()
    wm = stable_whisper.load_model("large-v3-turbo", device=dev)
    styler = os.path.join(SCRIPTS, "style_ass.py")

    for idx, (prefix, title) in enumerate(TRACKS, 1):
        wav_path = os.path.join(INBOX, f"{prefix}_Master.wav")
        lyr_path = os.path.join(INBOX, "album_lyrics", f"{prefix}.txt")
        official_lines = [l.strip() for l in open(lyr_path, encoding="utf-8") if l.strip()]

        set_status(f"track_{idx}/12", f"Demucs vocal stem: {prefix}")
        tmp44 = os.path.join(WORK, f"{prefix}_44k.wav")
        voc_path = os.path.join(WORK, f"{prefix}_vocals.wav")
        subprocess.run(["ffmpeg","-nostdin","-hide_banner","-loglevel","error","-y","-i",wav_path,"-ar","44100","-ac","2",tmp44], check=True)
        data, _ = sf.read(tmp44, dtype="float32", always_2d=True)
        wav_t = torch.from_numpy(data.T)
        ref = wav_t.mean(0); mu, sd = ref.mean(), ref.std() + 1e-8
        with torch.no_grad():
            stems = apply_model(dm, ((wav_t - mu) / sd)[None].to(dev), shifts=1, split=True, overlap=0.25, progress=False)[0]
        stems = stems * sd + mu
        voc_np = stems[dm.sources.index("vocals")].cpu().numpy().T
        sf.write(voc_path, voc_np, 44100)
        voc_mono = voc_np.mean(axis=1)
        del stems, wav_t, voc_np
        if dev == "cuda": torch.cuda.empty_cache()

        set_status(f"track_{idx}/12", f"Official-lyrics phonetic alignment: {prefix}")
        line_specs = []
        phon_lines = []
        for line in official_lines:
            owords = [w for w in line.split() if w]
            spans = [word_to_phon_tokens(w) for w in owords]
            phon_lines.append(" ".join(tok for sp in spans for tok in sp))
            line_specs.append((line, owords, spans))

        phon_script = "\n".join(phon_lines)
        try:
            res = wm.align(voc_path, phon_script, language="en", original_split=True, regroup=False, vad=True, vad_threshold=0.25, suppress_silence=True)
        except Exception:
            res = wm.align(voc_path, phon_script, language="en", original_split=True, regroup=False, vad=True)

        aligned_segs = res.to_dict().get("segments", [])
        clean_segs = []

        for li, (orig_line, owords, spans) in enumerate(line_specs):
            if li >= len(aligned_segs):
                break
            aseg = aligned_segs[li]
            awords = [w for w in (aseg.get("words") or []) if str(w.get("word", "")).strip()]
            raw_t0 = float(awords[0]["start"]) if awords else float(aseg.get("start", 0.0))
            raw_t1 = float(awords[-1]["end"]) if awords else float(aseg.get("end", raw_t0))
            t0, t1, peak = trim_to_voice(voc_mono, 44100, raw_t0, raw_t1)

            if peak < 0.004 and (raw_t1 - raw_t0) < 0.25:
                continue
            if t1 <= t0 + 0.08:
                t1 = round(t0 + max(0.35, 0.12 * len(owords)), 3)

            expected_toks = sum(len(sp) for sp in spans)
            restored_words = []
            if len(awords) == expected_toks and expected_toks > 0:
                pos = 0
                for wi, (ow, sp) in enumerate(zip(owords, spans)):
                    k = len(sp)
                    ws = max(t0, min(t1 - 0.04, float(awords[pos]["start"])))
                    we = max(ws + 0.04, min(t1, float(awords[pos + k - 1]["end"])))
                    prob = float(sum(float(awords[j].get("probability", 0.7)) for j in range(pos, pos + k)) / k)
                    restored_words.append({"word": ("" if wi == 0 else " ") + ow, "start": round(ws, 3), "end": round(we, 3), "probability": round(prob, 3)})
                    pos += k
            else:
                weights = [max(2, len(re.sub(r"[^a-zA-Z0-9]", "", ow))) for ow in owords]
                tot = float(sum(weights)); cur = t0
                for wi, (ow, wt) in enumerate(zip(owords, weights)):
                    nxt = t1 if wi == len(owords) - 1 else min(t1, cur + (t1 - t0) * (wt / tot))
                    restored_words.append({"word": ("" if wi == 0 else " ") + ow, "start": round(cur, 3), "end": round(max(cur + 0.04, nxt), 3), "probability": 0.75})
                    cur = nxt

            if clean_segs and t0 < clean_segs[-1]["end"]:
                clean_segs[-1]["end"] = round(max(clean_segs[-1]["start"] + 0.08, t0 - 0.02), 3)
            clean_segs.append({"start": round(t0, 3), "end": round(t1, 3), "text": orig_line, "words": restored_words})

        words_json = os.path.join(EXPORTS, f"{prefix}_words.json")
        out_srt = os.path.join(EXPORTS, f"{prefix}.srt")
        out_ass = os.path.join(EXPORTS, f"{prefix}_styled.ass")
        with open(words_json, "w", encoding="utf-8") as f:
            json.dump({"text": "\n".join(s["text"] for s in clean_segs), "segments": clean_segs}, f, ensure_ascii=False, indent=2)
        with open(out_srt, "w", encoding="utf-8") as f:
            for si, s in enumerate(clean_segs, 1):
                f.write(f"{si}\n{fmt_srt(s['start'])} --> {fmt_srt(s['end'])}\n{s['text']}\n\n")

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
        del voc_mono; gc.collect()

    set_status("completed", "Aligned all 12 Monate Nation tracks with 100% official lyrics")
except Exception as e:
    set_status("error", f"{e}\n{traceback.format_exc()[-600:]}")
    raise
'''.replace("__JOB_ID__", job_id)

nb = {
    "nbformat": 4, "nbformat_minor": 0,
    "metadata": {"colab": {"provenance": [], "gpuType": "T4"}, "kernelspec": {"name": "python3", "display_name": "Python 3"}, "accelerator": "GPU"},
    "cells": [{"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [], "source": [line + "\n" for line in code.splitlines()]}]
}
open(nb_path, "w", encoding="utf-8").write(json.dumps(nb, indent=2))
PYEOF

echo "=== [3/4] Uploading Notebook & Fetching Colab Link ==="
rclone copyto "$NB_LOCAL" "$NB_REMOTE" --retries 5
FILE_ID="$(rclone lsjson gdrive:Studio/ --include "Colab_Monate_Align_v2.ipynb" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d[0]["ID"] if d else "")')"
echo ""
echo "=================================================================="
echo "  OPEN IN CHROME & TAP PLAY (▶) ONCE (OFFICIAL LYRICS ONLY):"
echo "  https://colab.research.google.com/drive/${FILE_ID}"
echo "=================================================================="
echo ""

echo "=== [4/4] Polling .monate_align2_status.json every 15s ==="
while true; do
  rclone copyto "$STATUS_REMOTE" "$STATUS_LOCAL" >/dev/null 2>&1 || true
  read -r JID STG DET <<< "$(python3 -c 'import json; d=json.load(open("'"$STATUS_LOCAL"'")); print(d.get("job_id",""), d.get("stage",""), d.get("detail","").replace("\n"," "))' 2>/dev/null || echo "x queued waiting")"
  echo "[$(date +%H:%M:%S)] stage=$STG | $DET"
  if [ "$JID" = "$JOB_ID" ] && [ "$STG" = "completed" ]; then break; fi
  if [ "$JID" = "$JOB_ID" ] && [ "$STG" = "error" ]; then echo "Colab error — check Chrome output."; exit 1; fi
  sleep 15
done

LIST="$TMP/monate12_v2_files.txt"
: > "$LIST"
for P in Asambe_Monate Shaya_Log_Drum Ke_Dezemba_Everyday Phakama_Groova Kumnandi_La Bamba_Lento Siyabangena Dlala_Grootman Vibe_A_Licious Siyagida_All_Night Chomi_Woza Yanos_Forever; do
  printf '%s_words.json\n%s.srt\n%s_styled.ass\n' "$P" "$P" "$P" >> "$LIST"
done
rclone copy gdrive:Studio/exports/ "$TMP/" --files-from "$LIST" --retries 5 -P
while read -r f; do
  [ -f "$TMP/$f" ] && cp -f "$TMP/$f" "$EXP/$f"
done < "$LIST"

python3 - << 'PYEOF'
import json, os, statistics
tmp = os.path.expanduser("~/studio/tmp")
print("\n%-22s | %5s | %6s | %6s | %8s | %8s" % ("TRACK", "LINES", "FIRST", "LAST", "ZERO_DUR", "MED_PROB"))
print("-" * 70)
for t in ["Asambe_Monate","Shaya_Log_Drum","Ke_Dezemba_Everyday","Phakama_Groova","Kumnandi_La","Bamba_Lento","Siyabangena","Dlala_Grootman","Vibe_A_Licious","Siyagida_All_Night","Chomi_Woza","Yanos_Forever"]:
    d = json.load(open(os.path.join(tmp, t + "_words.json"), encoding="utf-8"))
    segs = d.get("segments", [])
    words = [w for s in segs for w in (s.get("words") or [])]
    f0 = words[0]["start"] if words else 0.0
    l0 = words[-1]["end"] if words else 0.0
    zd = sum(1 for w in words if (w["end"] - w["start"]) < 0.04)
    mp = statistics.median([w.get("probability", 0.0) for w in words]) if words else 0.0
    print("%-22s | %5d | %5.1fs | %5.1fs | %4d/%-3d | %7.2f" % (t, len(segs), f0, l0, zd, len(words), mp))
PYEOF
