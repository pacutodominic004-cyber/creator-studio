#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

TMP="$HOME/studio/tmp"
EXP="$HOME/storage/downloads/Studio_Exports"
STILLS_LOCAL="/sdcard/Download/After_Nine_Stills"
NB_LOCAL="$TMP/Colab_After_Nine_Studio.ipynb"
NB_REMOTE="gdrive:Studio/Colab_After_Nine_Studio.ipynb"
STATUS_REMOTE="gdrive:Studio/inbox/.after_nine_studio_status.json"
STATUS_LOCAL="$TMP/.after_nine_studio_status.json"
JOB_ID="afternine_studio_$(date -u +%Y%m%d_%H%M%S)"
mkdir -p "$TMP" "$EXP" "$STILLS_LOCAL"

echo "=== [1/4] Syncing build_karaoke_ass.py, 12 lyrics & 25-scene manifest ==="
rclone copyto "$HOME/studio/scripts/build_karaoke_ass.py" gdrive:Studio/scripts/build_karaoke_ass.py --retries 5
rclone copyto "$TMP/after_nine_scenes.json" gdrive:Studio/inbox/after_nine_scenes.json --retries 5
rclone copy "$HOME/studio/inbox/album_lyrics/" gdrive:Studio/inbox/album_lyrics/ --retries 5
printf '{"job_id":"%s","stage":"queued","detail":"Waiting for Colab execution"}\n' "$JOB_ID" > "$STATUS_LOCAL"
rclone copyto "$STATUS_LOCAL" "$STATUS_REMOTE" --retries 5

echo "=== [2/4] Building All-in-One Colab T4 Notebook (Word-Level Karaoke + 25 Cinema Stills) ==="
python3 - "$NB_LOCAL" "$JOB_ID" << 'PYEOF'
import json, sys
nb_path, job_id = sys.argv[1], sys.argv[2]

code = r'''import difflib, gc, importlib.util, json, os, re, shutil, subprocess, sys, traceback
from google.colab import drive

JOB_ID = "__JOB_ID__"
STUDIO = "/content/drive/MyDrive/Studio"
INBOX, EXPORTS, SCRIPTS = f"{STUDIO}/inbox", f"{STUDIO}/exports", f"{STUDIO}/scripts"
STILLS_OUT = f"{EXPORTS}/After_Nine_Stills"
STATUS_PATH = f"{INBOX}/.after_nine_studio_status.json"
WORK = "/content/after_nine_work"
os.makedirs(WORK, exist_ok=True)
if not os.path.ismount("/content/drive") and os.path.isdir("/content/drive"):
    shutil.rmtree("/content/drive", ignore_errors=True)
drive.mount("/content/drive", force_remount=False)
os.makedirs(STILLS_OUT, exist_ok=True)

def set_status(stage, detail):
    with open(STATUS_PATH, "w", encoding="utf-8") as f:
        json.dump({"job_id": JOB_ID, "stage": stage, "detail": detail}, f)
    print(f"[{stage}] {detail}", flush=True)

TRACKS = [
    ("Dance_With_Me_Real_Slow", "DANCE WITH ME REAL SLOW"),
    ("Dont_Go_Inside_Yet", "DON'T GO INSIDE YET"),
    ("Come_Sit_Right_Here", "COME SIT RIGHT HERE"),
    ("Call_Me_When_Youre_Free", "CALL ME WHEN YOU'RE FREE"),
    ("Still_Thinking_Bout_Last_Night", "STILL THINKING BOUT LAST NIGHT"),
    ("Slow_Down_For_Me", "SLOW DOWN FOR ME"),
    ("Say_My_Name_Again", "SAY MY NAME AGAIN"),
    ("Leave_Your_Coat_Right_Here", "LEAVE YOUR COAT RIGHT HERE"),
    ("You_Make_It_Easy", "YOU MAKE IT EASY"),
    ("Meet_Me_After_Nine", "MEET ME AFTER NINE"),
    ("Nobody_Knows_Me_Like_You", "NOBODY KNOWS ME LIKE YOU"),
    ("Stay_Right_Where_You_Are", "STAY RIGHT WHERE YOU ARE"),
]

def norm_tok(s):
    return re.sub(r"[^a-z0-9]+", "", s.lower().replace("'", ""))

def norm_str(s):
    return " ".join(re.findall(r"[a-z0-9]+", s.lower().replace("'", "")))

def line_sim(a, b):
    na, nb = norm_str(a), norm_str(b)
    if not na or not nb: return 0.0
    r = difflib.SequenceMatcher(None, na, nb).ratio()
    ta, tb = set(na.split()), set(nb.split())
    ov = (len(ta & tb) / max(1, min(len(ta), len(tb)))) * 0.16
    return min(1.0, 0.84 * r + ov)

def best_any(txt, lines):
    return max((line_sim(txt, l) for l in lines), default=0.0)

def fmt_srt(t):
    t = max(0.0, float(t)); ms = int(round((t - int(t)) * 1000)); sec = int(t)
    if ms >= 1000: sec += 1; ms = 0
    h, r = divmod(sec, 3600); m, s = divmod(r, 60)
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)

def snap_vocal_bounds(voc_mono, sr, t0, t1):
    step = int(sr * 0.02)
    win0, win1 = max(0.0, t0 - 0.10), min(len(voc_mono) / float(sr), t1 + 0.10)
    i0, i1 = int(win0 * sr), int(win1 * sr)
    if i1 - i0 < step * 3: return t0, t1, 0.015
    seg = voc_mono[i0:i1]; nf = len(seg) // step
    rms = np.sqrt(np.mean(seg[:nf * step].reshape(nf, step) ** 2, axis=1))
    peak = float(np.max(rms)) if len(rms) else 0.0
    if peak < 0.008: return t0, t1, peak
    act_s = np.where(rms >= max(0.009, peak * 0.16))[0]
    act_e = np.where(rms >= max(0.007, peak * 0.10))[0]
    if len(act_s) == 0: return t0, t1, peak
    nt0 = win0 + int(act_s[0]) * 0.02
    nt1 = win0 + min(nf, int(act_e[-1]) + 1) * 0.02
    if nt1 <= nt0 + 0.18: return t0, t1, peak
    return round(nt0, 3), round(nt1, 3), peak

def map_word_timestamps(oline, w_words, t0, t1):
    otoks = [w for w in oline.strip().split() if w]
    n = len(otoks)
    if n == 0:
        return []
    anchors = [None] * n
    if w_words:
        wn = [norm_tok(str(w.get("word", ""))) for w in w_words]
        on = [norm_tok(w) for w in otoks]
        sm = difflib.SequenceMatcher(None, wn, on)
        for a, b, size in sm.get_matching_blocks():
            for k in range(size):
                ws = max(t0, min(t1 - 0.06, float(w_words[a + k]["start"])))
                we = max(ws + 0.06, min(t1, float(w_words[a + k]["end"])))
                anchors[b + k] = (ws, we)

    # Interpolate unmatched gaps smoothly by character weight between anchors
    res = [None] * n
    i = 0
    while i < n:
        if anchors[i] is not None:
            res[i] = anchors[i]
            i += 1
        else:
            j = i
            while j < n and anchors[j] is None:
                j += 1
            left_t = t0 if i == 0 else res[i - 1][1]
            right_t = t1 if j == n else anchors[j][0]
            if right_t <= left_t + 0.06 * (j - i):
                right_t = min(t1, left_t + max(0.08 * (j - i), 0.12))
            weights = [max(2, len(norm_tok(otoks[k]))) for k in range(i, j)]
            tot_w = float(sum(weights)) or 1.0
            cur = left_t
            for idx_k, wt in zip(range(i, j), weights):
                d = (right_t - left_t) * (wt / tot_w)
                res[idx_k] = (cur, max(cur + 0.06, cur + d))
                cur += d
            i = j

    # Strictly enforce monotonic, smooth karaoke bounds inside [t0, t1]
    out = []
    prev_end = t0
    for idx, (tok, (ws, we)) in enumerate(zip(otoks, res)):
        ws = max(prev_end, min(ws, t1 - 0.05))
        we = max(ws + 0.06, min(we, t1))
        if idx == n - 1:
            we = max(ws + 0.08, t1)
        out.append({"word": tok, "start": round(ws, 3), "end": round(we, 3)})
        prev_end = we
    return out

try:
    set_status("installing", "Checking demucs, stable-ts, soundfile, diffusers, accelerate")
    pkgs = [
        ("demucs", "demucs"), ("stable_whisper", "stable-ts"),
        ("soundfile", "soundfile"), ("diffusers", "diffusers"),
        ("accelerate", "accelerate"), ("transformers", "transformers"),
        ("safetensors", "safetensors"),
    ]
    need = [p for m, p in pkgs if importlib.util.find_spec(m) is None]
    if need:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", *need], check=True)

    import numpy as np, torch, soundfile as sf, stable_whisper
    from demucs.pretrained import get_model
    from demucs.apply import apply_model

    dev = "cuda" if torch.cuda.is_available() else "cpu"
    set_status("phase_1_load", f"Loading htdemucs & Whisper large-v3-turbo on {dev.upper()}")
    dm = get_model("htdemucs").to(dev).eval()
    wm = stable_whisper.load_model("large-v3-turbo", device=dev)
    builder = os.path.join(SCRIPTS, "build_karaoke_ass.py")

    for idx, (prefix, title) in enumerate(TRACKS, 1):
        wav_path = os.path.join(INBOX, f"{prefix}_Master.wav")
        lyr_path = os.path.join(INBOX, "album_lyrics", f"{prefix}.txt")
        official = [l.strip() for l in open(lyr_path, encoding="utf-8") if l.strip()]

        set_status(f"sync_{idx}/12", f"Demucs vocal stem: {prefix}")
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

        set_status(f"sync_{idx}/12", f"Word-level karaoke alignment: {prefix}")
        res = wm.transcribe(
            voc_path, language="en", word_timestamps=True, vad=True, vad_threshold=0.28,
            condition_on_previous_text=False, no_speech_threshold=0.55,
            suppress_silence=True, initial_prompt=", ".join(official[:12])[:360]
        )
        try: res.split_by_gap(0.45)
        except Exception: pass

        raw_phrases = []
        for seg in res.to_dict().get("segments", []):
            ws = [w for w in (seg.get("words") or []) if str(w.get("word", "")).strip()]
            if not ws: continue
            nt0, nt1, pk = snap_vocal_bounds(voc_mono, 44100, float(ws[0]["start"]), float(ws[-1]["end"]))
            if pk < 0.009 or (nt1 - nt0) < 0.20: continue
            raw_phrases.append({"start": nt0, "end": nt1, "text": " ".join(str(w["word"]).strip() for w in ws).strip(), "peak": round(pk, 4), "words": ws})

        with open(os.path.join(EXPORTS, f"{prefix}_raw_whisper.json"), "w", encoding="utf-8") as f:
            json.dump({"phrases": [{"start": p["start"], "end": p["end"], "text": p["text"], "peak": p["peak"]} for p in raw_phrases]}, f, ensure_ascii=False, indent=2)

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
                    if min(bl, br) >= 0.45 and (avg - b_single) > max(0.08, best_gain):
                        best_gain, best_k = avg - b_single, k
                if best_k is not None:
                    lws, rws = ws[:best_k], ws[best_k:]
                    lt0, lt1, lpk = snap_vocal_bounds(voc_mono, 44100, float(lws[0]["start"]), float(lws[-1]["end"]))
                    rt0, rt1, rpk = snap_vocal_bounds(voc_mono, 44100, float(rws[0]["start"]), float(rws[-1]["end"]))
                    split_phrases.append({"start": lt0, "end": lt1, "text": " ".join(str(w["word"]).strip() for w in lws), "peak": lpk, "words": lws})
                    split_phrases.append({"start": rt0, "end": rt1, "text": " ".join(str(w["word"]).strip() for w in rws), "peak": rpk, "words": rws})
                    continue
            split_phrases.append({"start": p["start"], "end": p["end"], "text": p["text"], "peak": p["peak"], "words": ws})

        merged_phrases, i = [], 0
        while i < len(split_phrases):
            cur = split_phrases[i]
            if i + 1 < len(split_phrases):
                nxt = split_phrases[i + 1]
                if (nxt["start"] - cur["end"]) <= 0.65 and (nxt["end"] - cur["start"]) <= 6.4:
                    comb = cur["text"] + " " + nxt["text"]
                    bc = best_any(comb, official)
                    if bc >= 0.50 and bc >= max(best_any(cur["text"], official), best_any(nxt["text"], official)) + 0.05:
                        merged_phrases.append({"start": cur["start"], "end": nxt["end"], "text": comb, "peak": max(cur["peak"], nxt["peak"]), "words": cur["words"] + nxt["words"]})
                        i += 2; continue
            merged_phrases.append(cur); i += 1

        locked, last_idx = [], -1
        for p in merged_phrases:
            best_j, best_tot, best_base = -1, -1.0, 0.0
            for j, oline in enumerate(official):
                base = line_sim(p["text"], oline)
                if last_idx == -1: seq_b = 0.07 if j <= 5 else 0.0
                elif j == last_idx + 1: seq_b = 0.22
                elif j == last_idx + 2: seq_b = 0.11
                elif last_idx + 3 <= j <= last_idx + 6: seq_b = 0.05
                elif j == last_idx: seq_b = -0.10
                else: seq_b = 0.0
                if base + seq_b > best_tot:
                    best_tot, best_base, best_j = base + seq_b, base, j
            if best_j < 0 or not ((best_base >= 0.46) or (last_idx >= 0 and best_j == last_idx + 1 and best_base >= 0.30 and (p["end"] - p["start"]) >= 0.65)):
                continue
            oline = official[best_j]
            if locked and locked[-1]["text"] == oline and (p["start"] - locked[-1]["end"]) < 1.1:
                prev = locked[-1]
                prev["end"] = max(prev["end"], round(p["end"], 3))
                prev["_raw_words"].extend(p["words"])
                prev["words"] = map_word_timestamps(oline, prev["_raw_words"], prev["start"], prev["end"])
            else:
                if locked and p["start"] < locked[-1]["end"]:
                    locked[-1]["end"] = round(max(locked[-1]["start"] + 0.20, p["start"]), 3)
                    locked[-1]["words"] = map_word_timestamps(locked[-1]["text"], locked[-1]["_raw_words"], locked[-1]["start"], locked[-1]["end"])
                st0, en0 = round(p["start"], 3), round(p["end"], 3)
                w_mapped = map_word_timestamps(oline, p["words"], st0, en0)
                locked.append({"start": st0, "end": en0, "text": oline, "score": round(best_base, 3), "words": w_mapped, "_raw_words": list(p["words"])})
            last_idx = best_j

        clean_locked = [{"start": s["start"], "end": s["end"], "text": s["text"], "score": s["score"], "words": s["words"]} for s in locked]
        words_json = os.path.join(EXPORTS, f"{prefix}_words.json")
        out_srt = os.path.join(EXPORTS, f"{prefix}.srt")
        out_ass = os.path.join(EXPORTS, f"{prefix}_styled.ass")
        json.dump({"text": "\n".join(s["text"] for s in clean_locked), "segments": clean_locked}, open(words_json, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        with open(out_srt, "w", encoding="utf-8") as f:
            for si, s in enumerate(clean_locked, 1):
                f.write("%d\n%s --> %s\n%s\n\n" % (si, fmt_srt(s["start"]), fmt_srt(s["end"]), s["text"]))

        subprocess.run([
            sys.executable, builder, "-i", words_json, "-o", out_ass,
            "--title_text", title, "--subtitle_text", "AFTER NINE  ·  OFFICIAL LYRICS",
            "--offset_ms", "-120", "--break_gap", "4.5", "--cy", "420"
        ], check=True)
        os.remove(tmp44); os.remove(voc_path); del voc_mono; gc.collect()

    # Free audio VRAM completely before loading SDXL Lightning
    del dm, wm; gc.collect()
    if dev == "cuda": torch.cuda.empty_cache()

    set_status("phase_2_load", "Loading RealVisXL_V5.0_Lightning for 25 bespoke 16:9 cinema scenes")
    from diffusers import StableDiffusionXLPipeline, DPMSolverMultistepScheduler
    pipe = StableDiffusionXLPipeline.from_pretrained(
        "SG161222/RealVisXL_V5.0_Lightning",
        torch_dtype=torch.float16,
        variant="fp16",
        use_safetensors=True,
    ).to(dev)
    pipe.scheduler = DPMSolverMultistepScheduler.from_config(pipe.scheduler.config, use_karras_sigmas=True)
    if hasattr(pipe, "vae") and hasattr(pipe.vae, "enable_slicing"):
        pipe.vae.enable_slicing()
    elif hasattr(pipe, "enable_vae_slicing"):
        pipe.enable_vae_slicing()
    if hasattr(pipe, "enable_attention_slicing"):
        pipe.enable_attention_slicing()

    manifest = json.load(open(os.path.join(INBOX, "after_nine_scenes.json"), encoding="utf-8"))
    suf, neg = manifest["style_suffix"], manifest["negative"]
    scenes = manifest["scenes"]
    for si, (slug, prompt) in enumerate(scenes, 1):
        out_png = os.path.join(STILLS_OUT, f"{slug}.png")
        if os.path.exists(out_png) and os.path.getsize(out_png) > 100000:
            set_status(f"scene_{si}/25", f"Skip existing: {slug}")
            continue
        set_status(f"scene_{si}/25", f"Rendering 16:9 cinema still: {slug}")
        gen = torch.Generator(device=dev).manual_seed(9000 + si * 37)
        img = pipe(
            prompt=f"{prompt}, {suf}",
            negative_prompt=neg,
            width=1344, height=768,
            num_inference_steps=6,
            guidance_scale=2.0,
            generator=gen
        ).images[0]
        img.save(out_png)

    del pipe; gc.collect()
    if dev == "cuda": torch.cuda.empty_cache()
    set_status("completed", "All 12 word-level karaoke tracks + 25 bespoke 16:9 cinema stills ready!")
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
FILE_ID="$(rclone lsjson gdrive:Studio/ --include "Colab_After_Nine_Studio.ipynb" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d[0]["ID"] if d else "")')"
echo ""
echo "=================================================================="
echo "  OPEN IN CHROME & TAP PLAY (▶) ONCE (KARAOKE + 25 CINEMA STILLS):"
echo "  https://colab.research.google.com/drive/${FILE_ID}"
echo "=================================================================="
echo ""

echo "=== [4/4] Polling .after_nine_studio_status.json every 15s ==="
while true; do
  rclone copyto "$STATUS_REMOTE" "$STATUS_LOCAL" >/dev/null 2>&1 || true
  read -r JID STG DET <<< "$(python3 -c 'import json; d=json.load(open("'"$STATUS_LOCAL"'")); print(d.get("job_id",""), d.get("stage",""), d.get("detail","").replace("\n"," "))' 2>/dev/null || echo "x queued waiting")"
  echo "[$(date +%H:%M:%S)] stage=$STG | $DET"
  if [ "$JID" = "$JOB_ID" ] && [ "$STG" = "completed" ]; then break; fi
  if [ "$JID" = "$JOB_ID" ] && [ "$STG" = "error" ]; then echo "Colab error — check Chrome output."; exit 1; fi
  sleep 15
done

echo "=== Pulling 48 subtitle files + 25 cinema stills to phone ==="
LIST="$TMP/after_nine_sync_files.txt"
: > "$LIST"
for P in Dance_With_Me_Real_Slow Dont_Go_Inside_Yet Come_Sit_Right_Here Call_Me_When_Youre_Free Still_Thinking_Bout_Last_Night Slow_Down_For_Me Say_My_Name_Again Leave_Your_Coat_Right_Here You_Make_It_Easy Meet_Me_After_Nine Nobody_Knows_Me_Like_You Stay_Right_Where_You_Are; do
  printf '%s_words.json\n%s_raw_whisper.json\n%s.srt\n%s_styled.ass\n' "$P" "$P" "$P" "$P" >> "$LIST"
done
rclone copy gdrive:Studio/exports/ "$TMP/" --files-from "$LIST" --retries 5 -P
while read -r f; do
  [ -f "$TMP/$f" ] && cp -f "$TMP/$f" "$EXP/$f"
done < "$LIST"
rclone copy gdrive:Studio/exports/After_Nine_Stills/ "$STILLS_LOCAL/" --retries 5 -P

python3 - << 'PYEOF'
import json, os, statistics
tmp = os.path.expanduser("~/studio/tmp")
print("\n%-30s | %5s | %5s | %6s | %6s | %6s" % ("TRACK", "LINES", "WORDS", "FIRST", "LAST", "MATCH"))
print("-" * 74)
for t in ["Dance_With_Me_Real_Slow","Dont_Go_Inside_Yet","Come_Sit_Right_Here","Call_Me_When_Youre_Free","Still_Thinking_Bout_Last_Night","Slow_Down_For_Me","Say_My_Name_Again","Leave_Your_Coat_Right_Here","You_Make_It_Easy","Meet_Me_After_Nine","Nobody_Knows_Me_Like_You","Stay_Right_Where_You_Are"]:
    d = json.load(open(os.path.join(tmp, t + "_words.json"), encoding="utf-8"))
    segs = d.get("segments", [])
    wc = sum(len(s.get("words") or []) for s in segs)
    f0 = segs[0]["start"] if segs else 0.0
    l0 = segs[-1]["end"] if segs else 0.0
    ms = statistics.median([s.get("score", 0.0) for s in segs]) if segs else 0.0
    print("%-30s | %5d | %5d | %5.1fs | %5.1fs | %6.2f" % (t, len(segs), wc, f0, l0, ms))
PYEOF
echo "Cinema Stills downloaded: $(ls -1 "$STILLS_LOCAL"/*.png 2>/dev/null | wc -l) / 25"
