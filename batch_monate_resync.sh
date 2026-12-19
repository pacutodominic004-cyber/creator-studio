#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

TMP="$HOME/studio/tmp"
EXP="$HOME/storage/downloads/Studio_Exports"
NB_LOCAL="$TMP/Colab_Monate_Resync_12.ipynb"
NB_REMOTE="gdrive:Studio/Colab_Monate_Resync_12.ipynb"
STATUS_REMOTE="gdrive:Studio/inbox/.monate_resync_status.json"
STATUS_LOCAL="$TMP/.monate_resync_status.json"
JOB_ID="resync12_$(date -u +%Y%m%d_%H%M%S)"
mkdir -p "$TMP" "$EXP"

echo "=== [1/4] Syncing style_ass.py & lyrics to Drive ==="
rclone copyto "$HOME/studio/scripts/style_ass.py" gdrive:Studio/scripts/style_ass.py --retries 5
rclone copy "$HOME/studio/inbox/album_lyrics/" gdrive:Studio/inbox/album_lyrics/ --retries 5
printf '{"job_id":"%s","stage":"queued","detail":"Waiting for Colab execution"}\n' "$JOB_ID" > "$STATUS_LOCAL"
rclone copyto "$STATUS_LOCAL" "$STATUS_REMOTE" --retries 5

echo "=== [2/4] Building Audio-Truth Hybrid Sync Notebook ==="
python3 - "$NB_LOCAL" "$JOB_ID" << 'PYEOF'
import json, sys
nb_path, job_id = sys.argv[1], sys.argv[2]

code = r'''import difflib, gc, importlib.util, json, os, re, subprocess, sys, traceback
from google.colab import drive

JOB_ID = "__JOB_ID__"
STUDIO = "/content/drive/MyDrive/Studio"
INBOX, EXPORTS, SCRIPTS = f"{STUDIO}/inbox", f"{STUDIO}/exports", f"{STUDIO}/scripts"
STATUS_PATH = f"{INBOX}/.monate_resync_status.json"
WORK = "/content/monate12_resync"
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

SLANG_VOCAB = (
    "Asambe, Monate, Hebanna, Kumnandi, Yabo, Phakama, Vuka, Sukuma, "
    "Siyabangena, Grootman, Chomi, Sbali, Woza, Yanos, Siyagida, Siyaphila, "
    "Shaya, Bamba Lento, Ke Dezemba, Tshisa, Bathong, Awe, Sho, Dlala, Ayeye, Hayi bo"
)

SLANG_FIXES = [
    (r"\b(assemble|asamba|asambi|asambe)\b", "Asambe"),
    (r"\b(monati|monata|monate)\b", "monate"),
    (r"\b(hebana|habana|hebanna)\b", "Hebanna"),
    (r"\b(kumnandy|kumnandi|komnandi)\b", "kumnandi"),
    (r"\b(pakama|phakama)\b", "Phakama"),
    (r"\b(siyabangina|siabangana|siyabangena)\b", "Siyabangena"),
    (r"\b(groot\s*man|grootman)\b", "Grootman"),
    (r"\b(chomy|chomi)\b", "Chomi"),
    (r"\b(wosa|woza)\b", "woza"),
    (r"\b(yanus|yano's|yanos)\b", "Yanos"),
    (r"\b(siyagita|siyagida)\b", "Siyagida"),
    (r"\b(siyapila|siyaphila)\b", "siyaphila"),
    (r"\b(shya|shaya)\b", "Shaya"),
    (r"\b(dezemba|december)\b", "Dezemba"),
    (r"\b(bathong|batong)\b", "Bathong"),
    (r"\b(tshisa|chisa)\b", "Tshisa"),
    (r"\b(yabo|yahbo)\b", "Yabo"),
    (r"\b(dlala|dala)\b", "Dlala"),
]

HALLUCINATIONS = {
    "thank you", "thank you.", "thanks for watching", "thanks for watching.",
    "subscribe", "you", "bye", "bye.", "mbc", "music", "applause", "silence"
}

def norm_txt(s):
    s = s.lower().replace("-", " ").replace("'", "")
    return re.sub(r"[^a-z0-9\s]", "", s).strip()

def phon_key(s):
    s = norm_txt(s)
    s = s.replace("ph", "p").replace("z", "s").replace("y", "i")
    return re.sub(r"(.)\1+", r"\1", s)

def fmt_srt(t):
    t = max(0.0, float(t))
    ms = int(round((t - int(t)) * 1000))
    sec = int(t)
    if ms >= 1000:
        sec += 1; ms = 0
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

def fix_slang_words(text):
    out = text.strip()
    for pat, rep in SLANG_FIXES:
        out = re.sub(pat, rep, out, flags=re.IGNORECASE)
    return out

def remap_words(new_text, orig_words):
    toks = [t for t in new_text.strip().split() if t]
    if not toks:
        return []
    t0 = float(orig_words[0]["start"])
    t1 = max(t0 + 0.15, float(orig_words[-1]["end"]))
    if len(toks) == len(orig_words):
        out = []
        for idx, (tok, ow) in enumerate(zip(toks, orig_words)):
            ws = float(ow["start"])
            we = max(ws + 0.05, float(ow["end"]))
            out.append({"word": ("" if idx == 0 else " ") + tok, "start": round(ws, 3), "end": round(we, 3), "probability": float(ow.get("probability", 0.9))})
        return out
    weights = [max(2, len(re.sub(r"[^a-zA-Z0-9]", "", tok))) for tok in toks]
    tot = float(sum(weights))
    cur = t0
    out = []
    for idx, (tok, w) in enumerate(zip(toks, weights)):
        dur = (t1 - t0) * (w / tot)
        nxt = t1 if idx == len(toks) - 1 else min(t1, cur + dur)
        out.append({"word": ("" if idx == 0 else " ") + tok, "start": round(cur, 3), "end": round(max(cur + 0.04, nxt), 3), "probability": 0.9})
        cur = nxt
    return out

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
        ref_lines = [l.strip() for l in open(lyr_path, encoding="utf-8") if l.strip()] if os.path.exists(lyr_path) else []
        ref_pairs = [(l, phon_key(l)) for l in ref_lines]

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

        set_status(f"track_{idx}/12", f"Audio-truth VAD transcribe + slang snap: {prefix}")
        extra_words = []
        for l in ref_lines:
            for tok in re.findall(r"[A-Za-z][A-Za-z'-]{3,}", l):
                if tok not in extra_words:
                    extra_words.append(tok)
        prompt_str = (SLANG_VOCAB + ", " + ", ".join(extra_words[:28]))[:320]

        res = wm.transcribe(
            voc_path,
            language="en",
            word_timestamps=True,
            vad=True,
            vad_threshold=0.32,
            condition_on_previous_text=False,
            no_speech_threshold=0.55,
            suppress_silence=True,
            initial_prompt=prompt_str,
        )
        try:
            res.split_by_gap(0.60)
            res.split_by_length(max_chars=36)
        except Exception:
            pass

        raw_dict = res.to_dict()
        clean_segs = []
        snapped_cnt = 0
        for seg in raw_dict.get("segments", []):
            words = [w for w in (seg.get("words") or []) if str(w.get("word", "")).strip()]
            if not words:
                continue
            t0 = float(words[0]["start"])
            t1 = float(words[-1]["end"])
            if t1 <= t0 + 0.08:
                continue

            i0 = max(0, int(t0 * 44100))
            i1 = min(len(voc_mono), int(t1 * 44100))
            if i1 > i0:
                rms = float(np.sqrt(np.mean(voc_mono[i0:i1] ** 2)))
                if rms < 0.008:
                    continue

            seg_txt = " ".join(str(w["word"]).strip() for w in words).strip()
            nt = norm_txt(seg_txt)
            if not nt or nt in HALLUCINATIONS or len(nt) < 2:
                continue

            pk = phon_key(seg_txt)
            best_line, best_score = None, 0.0
            for rl, rpk in ref_pairs:
                sc = difflib.SequenceMatcher(None, pk, rpk).ratio()
                if sc > best_score:
                    best_score = sc; best_line = rl

            if best_line and best_score >= 0.56:
                final_txt = best_line
                final_words = remap_words(final_txt, words)
                snapped_cnt += 1
            else:
                final_txt = fix_slang_words(seg_txt)
                final_words = remap_words(final_txt, words)

            if clean_segs and t0 < clean_segs[-1]["end"]:
                clean_segs[-1]["end"] = round(max(clean_segs[-1]["start"] + 0.08, t0 - 0.02), 3)
            clean_segs.append({
                "start": round(t0, 3),
                "end": round(t1, 3),
                "text": final_txt,
                "words": final_words,
            })

        print(f"-> {prefix}: {len(clean_segs)} real sung lines ({snapped_cnt} snapped to official slang spelling)", flush=True)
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
        del voc_mono
        gc.collect()

    set_status("completed", "Audio-truth re-synced & styled all 12 Monate Nation tracks")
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
FILE_ID="$(rclone lsjson gdrive:Studio/ --include "Colab_Monate_Resync_12.ipynb" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d[0]["ID"] if d else "")')"
echo ""
echo "=================================================================="
echo "  OPEN IN CHROME & TAP PLAY (▶) ONCE (AUDIO-TRUTH RE-SYNC ALL 12):"
echo "  https://colab.research.google.com/drive/${FILE_ID}"
echo "=================================================================="
echo ""

echo "=== [4/4] Polling .monate_resync_status.json every 15s ==="
while true; do
  rclone copyto "$STATUS_REMOTE" "$STATUS_LOCAL" >/dev/null 2>&1 || true
  read -r JID STG DET <<< "$(python3 -c 'import json; d=json.load(open("'"$STATUS_LOCAL"'")); print(d.get("job_id",""), d.get("stage",""), d.get("detail","").replace("\n"," "))' 2>/dev/null || echo "x queued waiting")"
  echo "[$(date +%H:%M:%S)] stage=$STG | $DET"
  if [ "$JID" = "$JOB_ID" ] && [ "$STG" = "completed" ]; then break; fi
  if [ "$JID" = "$JOB_ID" ] && [ "$STG" = "error" ]; then echo "Colab error — check Chrome output."; exit 1; fi
  sleep 15
done

echo "=== Downloading all 12 Audio-Truth _words.json, .srt & _styled.ass ==="
for P in Asambe_Monate Shaya_Log_Drum Ke_Dezemba_Everyday Phakama_Groova Kumnandi_La Bamba_Lento Siyabangena Dlala_Grootman Vibe_A_Licious Siyagida_All_Night Chomi_Woza Yanos_Forever; do
  for ext in _words.json .srt _styled.ass; do
    rclone copyto "gdrive:Studio/exports/${P}${ext}" "$TMP/${P}${ext}" --retries 5
    cp -f "$TMP/${P}${ext}" "$EXP/${P}${ext}"
  done
done

python3 - << 'PYEOF'
import json, os
tmp = os.path.expanduser("~/studio/tmp")
print(f"\n{'TRACK':<22} | {'LINES':>5} | {'FIRST':>6} | {'LAST':>6} | {'ZERO_DUR':>8}")
print("-" * 58)
for t in ["Asambe_Monate","Shaya_Log_Drum","Ke_Dezemba_Everyday","Phakama_Groova","Kumnandi_La","Bamba_Lento","Siyabangena","Dlala_Grootman","Vibe_A_Licious","Siyagida_All_Night","Chomi_Woza","Yanos_Forever"]:
    d = json.load(open(os.path.join(tmp, f"{t}_words.json"), encoding="utf-8"))
    segs = d.get("segments", [])
    words = [w for s in segs for w in (s.get("words") or [])]
    f0 = words[0]["start"] if words else 0.0
    l0 = words[-1]["end"] if words else 0.0
    zd = sum(1 for w in words if (w["end"] - w["start"]) < 0.04)
    print(f"{t:<22} | {len(segs):>5} | {f0:>5.1f}s | {l0:>5.1f}s | {zd:>4}/{len(words):<3}")
PYEOF
