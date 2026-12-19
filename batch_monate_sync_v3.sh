#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

TMP="$HOME/studio/tmp"
EXP="$HOME/storage/downloads/Studio_Exports"
NB_LOCAL="$TMP/Colab_Monate_Sync_v3.ipynb"
NB_REMOTE="gdrive:Studio/Colab_Monate_Sync_v3.ipynb"
STATUS_REMOTE="gdrive:Studio/inbox/.monate_sync3_status.json"
STATUS_LOCAL="$TMP/.monate_sync3_status.json"
JOB_ID="sync3_$(date -u +%Y%m%d_%H%M%S)"
mkdir -p "$TMP" "$EXP"

echo "=== [1/4] Syncing build_clean_ass.py & lyrics to Drive ==="
rclone copyto "$HOME/studio/scripts/build_clean_ass.py" gdrive:Studio/scripts/build_clean_ass.py --retries 5
rclone copy "$HOME/studio/inbox/album_lyrics/" gdrive:Studio/inbox/album_lyrics/ --retries 5
printf '{"job_id":"%s","stage":"queued","detail":"Waiting for Colab execution"}\n' "$JOB_ID" > "$STATUS_LOCAL"
rclone copyto "$STATUS_LOCAL" "$STATUS_REMOTE" --retries 5

echo "=== [2/4] Building Sequence-Locked Audio-Truth Sync Notebook ==="
python3 - "$NB_LOCAL" "$JOB_ID" << 'PYEOF'
import json, sys
nb_path, job_id = sys.argv[1], sys.argv[2]

code = r'''import difflib, gc, importlib.util, json, os, re, subprocess, sys, traceback
from google.colab import drive

JOB_ID = "__JOB_ID__"
STUDIO = "/content/drive/MyDrive/Studio"
INBOX, EXPORTS, SCRIPTS = f"{STUDIO}/inbox", f"{STUDIO}/exports", f"{STUDIO}/scripts"
STATUS_PATH = f"{INBOX}/.monate_sync3_status.json"
WORK = "/content/monate12_sync3"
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
    "asambe": "a sam be", "monate": "mo na te", "siyagroova": "si ya gru va",
    "groova": "gru va", "hebanna": "he ba na", "kumnandi": "kum nan di",
    "shaya": "sha ya", "chomi": "cho mi", "vuka": "vu ka", "hamba": "ham ba",
    "grootman": "grut man", "sbali": "sa ba li", "yanos": "ya nos",
    "hayi": "ha yi", "woza": "wo za", "siyabangena": "si ya ban ge na",
    "siyagida": "si ya gi da", "siyaphila": "si ya pi la", "majita": "ma ji ta",
    "tshisa": "chi sa", "bathong": "ba tong", "bamba": "bam ba", "lento": "len to",
    "kancane": "kan cha ne", "mamela": "ma me la", "dezemba": "december",
    "ukuphila": "u ku pi la", "phakama": "pa ka ma", "sukuma": "su ku ma",
    "ayeye": "a ye ye", "sthandwa": "stan dwa", "dlala": "da la",
    "tsipa": "tsi pa", "spoko": "spo ko", "bafana": "ba fa na",
    "abantwana": "a ban twa na", "awethu": "a we tu", "eish": "esh",
    "yabo": "ya bo", "awe": "a we", "sho": "show", "dali": "da li",
    "fela": "fe la", "shayi": "sha yi", "nandi": "nan di", "nate": "na te",
}

def phon_str(s):
    toks = re.findall(r"[a-z0-9]+", s.lower().replace("'", ""))
    out = [PHON_MAP.get(t, t) for t in toks]
    p = " ".join(out)
    p = p.replace("ph", "p").replace("sh", "S").replace("ch", "C").replace("th", "t")
    p = p.replace("ck", "k").replace("qu", "k").replace("c", "k").replace("z", "s").replace("y", "i")
    return re.sub(r"(.)\1+", r"\1", p).strip()

def cons_str(s):
    p = phon_str(s)
    return re.sub(r"[aeiou\s]+", "", p)

def line_sim(a, b):
    pa, pb = phon_str(a), phon_str(b)
    if not pa or not pb:
        return 0.0
    s1 = difflib.SequenceMatcher(None, pa, pb).ratio()
    ca, cb = cons_str(a), cons_str(b)
    s2 = difflib.SequenceMatcher(None, ca, cb).ratio() if (ca and cb) else s1
    ta, tb = set(pa.split()), set(pb.split())
    ov = (len(ta & tb) / max(1, min(len(ta), len(tb)))) * 0.12
    return min(1.0, 0.56 * s1 + 0.44 * s2 + ov)

def best_any(txt, lines):
    return max((line_sim(txt, l) for l in lines), default=0.0)

def fmt_srt(t):
    t = max(0.0, float(t))
    ms = int(round((t - int(t)) * 1000))
    sec = int(t)
    if ms >= 1000: sec += 1; ms = 0
    h, r = divmod(sec, 3600); m, s = divmod(r, 60)
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)

def snap_vocal_bounds(voc_mono, sr, t0, t1):
    step = int(sr * 0.02)
    win0 = max(0.0, t0 - 0.10)
    win1 = min(len(voc_mono) / float(sr), t1 + 0.10)
    i0, i1 = int(win0 * sr), int(win1 * sr)
    if i1 - i0 < step * 3:
        return t0, t1, 0.015
    seg = voc_mono[i0:i1]
    nf = len(seg) // step
    rms = np.sqrt(np.mean(seg[:nf * step].reshape(nf, step) ** 2, axis=1))
    peak = float(np.max(rms)) if len(rms) else 0.0
    if peak < 0.008:
        return t0, t1, peak
    thr_start = max(0.009, peak * 0.16)
    thr_end = max(0.007, peak * 0.10)
    act_s = np.where(rms >= thr_start)[0]
    act_e = np.where(rms >= thr_end)[0]
    if len(act_s) == 0:
        return t0, t1, peak
    nt0 = win0 + int(act_s[0]) * 0.02
    nt1 = win0 + min(nf, int(act_e[-1]) + 1) * 0.02
    if nt1 <= nt0 + 0.18:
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
    builder = os.path.join(SCRIPTS, "build_clean_ass.py")

    for idx, (prefix, title) in enumerate(TRACKS, 1):
        wav_path = os.path.join(INBOX, f"{prefix}_Master.wav")
        lyr_path = os.path.join(INBOX, "album_lyrics", f"{prefix}.txt")
        official = [l.strip() for l in open(lyr_path, encoding="utf-8") if l.strip()]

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

        set_status(f"track_{idx}/12", f"Audio-truth vocal phrase detection + official-lyric lock: {prefix}")
        prompt_str = ", ".join(official[:12])[:360]
        res = wm.transcribe(
            voc_path,
            language="en",
            word_timestamps=True,
            vad=True,
            vad_threshold=0.28,
            condition_on_previous_text=False,
            no_speech_threshold=0.55,
            suppress_silence=True,
            initial_prompt=prompt_str,
        )
        try:
            res.split_by_gap(0.45)
        except Exception:
            pass

        raw_phrases = []
        for seg in res.to_dict().get("segments", []):
            ws = [w for w in (seg.get("words") or []) if str(w.get("word", "")).strip()]
            if not ws:
                continue
            t0, t1 = float(ws[0]["start"]), float(ws[-1]["end"])
            nt0, nt1, pk = snap_vocal_bounds(voc_mono, 44100, t0, t1)
            if pk < 0.009 or (nt1 - nt0) < 0.20:
                continue
            txt = " ".join(str(w["word"]).strip() for w in ws).strip()
            raw_phrases.append({"start": nt0, "end": nt1, "text": txt, "peak": round(pk, 4), "words": ws})

        # Save raw vocal detections so future local tweaks take 2s with zero Colab
        with open(os.path.join(EXPORTS, f"{prefix}_raw_whisper.json"), "w", encoding="utf-8") as f:
            json.dump({"phrases": [{"start": p["start"], "end": p["end"], "text": p["text"], "peak": p["peak"]} for p in raw_phrases]}, f, ensure_ascii=False, indent=2)

        # 1) Split glued 2-line Whisper segments on word boundaries
        split_phrases = []
        for p in raw_phrases:
            ws = p["words"]
            if len(ws) >= 6 and (p["end"] - p["start"]) >= 3.2:
                b_single = best_any(p["text"], official)
                best_k, best_gain = None, 0.0
                for k in range(2, len(ws) - 1):
                    lt = " ".join(str(w["word"]).strip() for w in ws[:k])
                    rt = " ".join(str(w["word"]).strip() for w in ws[k:])
                    bl, br = best_any(lt, official), best_any(rt, official)
                    avg = 0.5 * (bl + br)
                    if min(bl, br) >= 0.42 and (avg - b_single) > max(0.08, best_gain):
                        best_gain = avg - b_single
                        best_k = k
                if best_k is not None:
                    lws, rws = ws[:best_k], ws[best_k:]
                    lt0, lt1, lpk = snap_vocal_bounds(voc_mono, 44100, float(lws[0]["start"]), float(lws[-1]["end"]))
                    rt0, rt1, rpk = snap_vocal_bounds(voc_mono, 44100, float(rws[0]["start"]), float(rws[-1]["end"]))
                    split_phrases.append({"start": lt0, "end": lt1, "text": " ".join(str(w["word"]).strip() for w in lws), "peak": lpk})
                    split_phrases.append({"start": rt0, "end": rt1, "text": " ".join(str(w["word"]).strip() for w in rws), "peak": rpk})
                    continue
            split_phrases.append({"start": p["start"], "end": p["end"], "text": p["text"], "peak": p["peak"]})

        # 2) Merge accidentally chopped half-lines
        merged_phrases = []
        i = 0
        while i < len(split_phrases):
            cur = split_phrases[i]
            if i + 1 < len(split_phrases):
                nxt = split_phrases[i + 1]
                if (nxt["start"] - cur["end"]) <= 0.65 and (nxt["end"] - cur["start"]) <= 6.2:
                    comb = cur["text"] + " " + nxt["text"]
                    bc = best_any(comb, official)
                    b1, b2 = best_any(cur["text"], official), best_any(nxt["text"], official)
                    if bc >= 0.48 and bc >= max(b1, b2) + 0.05:
                        merged_phrases.append({"start": cur["start"], "end": nxt["end"], "text": comb, "peak": max(cur["peak"], nxt["peak"])})
                        i += 2
                        continue
            merged_phrases.append(cur)
            i += 1

        # 3) Strictly Constrained Sequence-Aware Official-Lyric Lock (ZERO invented words)
        locked = []
        last_idx = -1
        for p in merged_phrases:
            best_j, best_tot, best_base = -1, -1.0, 0.0
            for j, oline in enumerate(official):
                base = line_sim(p["text"], oline)
                if last_idx == -1:
                    seq_b = 0.07 if j <= 5 else 0.0
                elif j == last_idx + 1:
                    seq_b = 0.22
                elif j == last_idx + 2:
                    seq_b = 0.11
                elif last_idx + 3 <= j <= last_idx + 6:
                    seq_b = 0.05
                elif j == last_idx:
                    seq_b = -0.10
                else:
                    seq_b = 0.0
                tot = base + seq_b
                if tot > best_tot:
                    best_tot, best_base, best_j = tot, base, j

            accept = (best_base >= 0.46) or (last_idx >= 0 and best_j == last_idx + 1 and best_base >= 0.30 and (p["end"] - p["start"]) >= 0.65)
            if not accept or best_j < 0:
                continue

            oline = official[best_j]
            if locked and locked[-1]["text"] == oline and (p["start"] - locked[-1]["end"]) < 1.1:
                locked[-1]["end"] = max(locked[-1]["end"], p["end"])
            else:
                if locked and p["start"] < locked[-1]["end"]:
                    locked[-1]["end"] = round(max(locked[-1]["start"] + 0.20, p["start"]), 3)
                locked.append({"start": round(p["start"], 3), "end": round(p["end"], 3), "text": oline, "score": round(best_base, 3)})
            last_idx = best_j

        print(f"-> {prefix}: {len(raw_phrases)} vocal phrases -> {len(locked)} locked official lines", flush=True)
        words_json = os.path.join(EXPORTS, f"{prefix}_words.json")
        out_srt = os.path.join(EXPORTS, f"{prefix}.srt")
        out_ass = os.path.join(EXPORTS, f"{prefix}_styled.ass")

        with open(words_json, "w", encoding="utf-8") as f:
            json.dump({"text": "\n".join(s["text"] for s in locked), "segments": locked}, f, ensure_ascii=False, indent=2)
        with open(out_srt, "w", encoding="utf-8") as f:
            for si, s in enumerate(locked, 1):
                f.write("%d\n%s --> %s\n%s\n\n" % (si, fmt_srt(s["start"]), fmt_srt(s["end"]), s["text"]))

        subprocess.run([
            sys.executable, builder,
            "-i", words_json, "-o", out_ass,
            "--title_text", title, "--subtitle_text", "LYRICS",
            "--offset_ms", "-150", "--break_gap", "4.5"
        ], check=True)
        os.remove(tmp44); os.remove(voc_path)
        del voc_mono; gc.collect()

    set_status("completed", "Sequence-locked Clean Line-Glow sync ready for all 12 tracks")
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
FILE_ID="$(rclone lsjson gdrive:Studio/ --include "Colab_Monate_Sync_v3.ipynb" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d[0]["ID"] if d else "")')"
echo ""
echo "=================================================================="
echo "  OPEN IN CHROME & TAP PLAY (▶) ONCE (SEQUENCE-LOCKED LINE-GLOW):"
echo "  https://colab.research.google.com/drive/${FILE_ID}"
echo "=================================================================="
echo ""

echo "=== [4/4] Polling .monate_sync3_status.json every 15s ==="
while true; do
  rclone copyto "$STATUS_REMOTE" "$STATUS_LOCAL" >/dev/null 2>&1 || true
  read -r JID STG DET <<< "$(python3 -c 'import json; d=json.load(open("'"$STATUS_LOCAL"'")); print(d.get("job_id",""), d.get("stage",""), d.get("detail","").replace("\n"," "))' 2>/dev/null || echo "x queued waiting")"
  echo "[$(date +%H:%M:%S)] stage=$STG | $DET"
  if [ "$JID" = "$JOB_ID" ] && [ "$STG" = "completed" ]; then break; fi
  if [ "$JID" = "$JOB_ID" ] && [ "$STG" = "error" ]; then echo "Colab error — check Chrome output."; exit 1; fi
  sleep 15
done

LIST="$TMP/monate12_v3_files.txt"
: > "$LIST"
for P in Asambe_Monate Shaya_Log_Drum Ke_Dezemba_Everyday Phakama_Groova Kumnandi_La Bamba_Lento Siyabangena Dlala_Grootman Vibe_A_Licious Siyagida_All_Night Chomi_Woza Yanos_Forever; do
  printf '%s_words.json\n%s_raw_whisper.json\n%s.srt\n%s_styled.ass\n' "$P" "$P" "$P" "$P" >> "$LIST"
done
rclone copy gdrive:Studio/exports/ "$TMP/" --files-from "$LIST" --retries 5 -P
while read -r f; do
  [ -f "$TMP/$f" ] && cp -f "$TMP/$f" "$EXP/$f"
done < "$LIST"

python3 - << 'PYEOF'
import json, os, statistics
tmp = os.path.expanduser("~/studio/tmp")
print("\n%-20s | %5s | %6s | %6s | %6s" % ("TRACK", "LINES", "FIRST", "LAST", "MATCH"))
print("-" * 56)
for t in ["Asambe_Monate","Shaya_Log_Drum","Ke_Dezemba_Everyday","Phakama_Groova","Kumnandi_La","Bamba_Lento","Siyabangena","Dlala_Grootman","Vibe_A_Licious","Siyagida_All_Night","Chomi_Woza","Yanos_Forever"]:
    d = json.load(open(os.path.join(tmp, t + "_words.json"), encoding="utf-8"))
    segs = d.get("segments", [])
    f0 = segs[0]["start"] if segs else 0.0
    l0 = segs[-1]["end"] if segs else 0.0
    ms = statistics.median([s.get("score", 0.0) for s in segs]) if segs else 0.0
    print("%-20s | %5d | %5.1fs | %5.1fs | %6.2f" % (t, len(segs), f0, l0, ms))
PYEOF
