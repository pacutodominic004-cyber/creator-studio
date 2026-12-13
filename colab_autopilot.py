#!/usr/bin/env python3
import glob, json, os, shutil, subprocess, sys

def get_work_root():
    env_r = os.environ.get("STUDIO_WORK_ROOT", "").strip()
    if env_r:
        os.makedirs(env_r, exist_ok=True)
        return env_r
    if os.path.isdir("/kaggle/working"):
        return "/kaggle/working"
    if os.path.isdir("/content"):
        return "/content"
    r = os.environ.get("TMPDIR") or os.path.expanduser("~/tmp")
    os.makedirs(r, exist_ok=True)
    return r

WORK_ROOT = get_work_root()
os.environ.setdefault("STUDIO_WORK_ROOT", WORK_ROOT)
MODE = os.environ.get("STUDIO_MODE", "drive")
BASE = f"{WORK_ROOT}/work" if MODE == "rclone" else "/content/drive/MyDrive/Studio"
INBOX, ASSETS, EXPORTS, SCRIPTS = (f"{BASE}/{d}" for d in ("inbox", "assets", "exports", "scripts"))
for d in (INBOX, ASSETS, EXPORTS, SCRIPTS):
    os.makedirs(d, exist_ok=True)

if MODE == "rclone":
    print("-> Pulling inbox from Google Drive via rclone...", flush=True)
    subprocess.run(["rclone", "copy", "gdrive:Studio/inbox/", INBOX], check=True)

job_path = os.path.join(INBOX, "job.json")
assert os.path.exists(job_path), f"Missing {job_path}"
cfg = json.load(open(job_path, encoding="utf-8"))
print(f"=== AUTOPILOT v3 JOB: {cfg.get('output_prefix', 'Video')} ({MODE}) ===", flush=True)

if MODE == "rclone":
    subprocess.run(["rclone", "copy", "gdrive:Studio/scripts/style_ass.py", SCRIPTS], check=False)
    bg_fn = cfg.get("bg_video_filename", "")
    if bg_fn:
        print(f"-> Pulling background loop: {bg_fn}...", flush=True)
        subprocess.run(["rclone", "copy", f"gdrive:Studio/assets/{bg_fn}", ASSETS], check=False)
    if cfg.get("enable_25d_cinematic", False) or cfg.get("enable_stem_physics", False):
        for sf_name in ("cinematic_25d_engine.py", "scene_gen_sdxl.py"):
            subprocess.run(["rclone", "copy", f"gdrive:Studio/scripts/{sf_name}", SCRIPTS], check=False)
        sc_sub = cfg.get("bg_scenes_folder", "")
        if sc_sub:
            print(f"-> Pulling 2.5D cinematic stills ({sc_sub})...", flush=True)
            os.makedirs(os.path.join(ASSETS, sc_sub), exist_ok=True)
            subprocess.run(["rclone", "copy", f"gdrive:Studio/assets/{sc_sub}/", os.path.join(ASSETS, sc_sub)], check=False)
    if cfg.get("enable_3d_dancer", False):
        rig_sub = cfg.get("dancer_folder", "3d_dancer")
        print(f"-> Pulling 3D dancer rig ({rig_sub}) & Blender scripts...", flush=True)
        os.makedirs(os.path.join(ASSETS, rig_sub), exist_ok=True)
        subprocess.run(["rclone", "copy", f"gdrive:Studio/assets/{rig_sub}/", os.path.join(ASSETS, rig_sub)], check=True)
        for sf_name in ("dancer_3d.py", "blender_render_dancer.py"):
            subprocess.run(["rclone", "copy", f"gdrive:Studio/scripts/{sf_name}", SCRIPTS], check=True)

need = [pkg for mod, pkg in (("stable_whisper", "stable-ts"), ("pysubs2", "pysubs2"), ("soundfile", "soundfile"), ("demucs", "demucs"))
        if __import__("importlib").util.find_spec(mod) is None]
if need:
    print(f"-> Installing {', '.join(need)}...", flush=True)
    subprocess.run([sys.executable, "-m", "pip", "install", "-q"] + need, check=True)

fc_out = subprocess.run(["fc-list", ":", "family"], capture_output=True, text=True).stdout if shutil.which("fc-list") else ""
if "Montserrat" not in fc_out:
    print("-> Installing fonts & ffmpeg tools...", flush=True)
    if shutil.which("apt-get"):
        subprocess.run(["apt-get", "-qq", "update"], check=False)
        subprocess.run(["apt-get", "-qq", "install", "-y", "ffmpeg", "fontconfig", "fonts-dejavu-core", "fonts-montserrat"], check=False)
    fc_out = subprocess.run(["fc-list", ":", "family"], capture_output=True, text=True).stdout if shutil.which("fc-list") else ""
    if "Montserrat" not in fc_out:
        font_dir = "/usr/local/share/fonts/montserrat" if os.geteuid() == 0 else os.path.expanduser("~/.local/share/fonts/montserrat")
        os.makedirs(font_dir, exist_ok=True)
        for ttf in ("Montserrat-Regular.ttf", "Montserrat-Bold.ttf"):
            dst = os.path.join(font_dir, ttf)
            if not os.path.exists(dst):
                subprocess.run([
                    "curl", "-fsSL",
                    f"https://github.com/google/fonts/raw/main/ofl/montserrat/static/{ttf}",
                    "-o", dst
                ], check=False)
    if shutil.which("fc-cache"):
        subprocess.run(["fc-cache", "-f"], check=False)

import torch, soundfile as sf, pysubs2, stable_whisper

dev = "cuda" if torch.cuda.is_available() else "cpu"
print(f"-> Compute device: {dev.upper()}", flush=True)

def isolate_stems(src_wav, prefix, device):
    from demucs.pretrained import get_model
    from demucs.apply import apply_model
    tmp44 = os.path.join(WORK_ROOT, "tmp_44k.wav")
    subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                    "-i", src_wav, "-ar", "44100", "-ac", "2", tmp44], check=True)
    data, _ = sf.read(tmp44, dtype="float32", always_2d=True)
    wav = torch.from_numpy(data.T)
    m = get_model("htdemucs").to(device).eval()
    ref = wav.mean(0)
    mu, sd = ref.mean(), ref.std() + 1e-8
    with torch.no_grad():
        stems = apply_model(m, ((wav - mu) / sd)[None].to(device), shifts=1, split=True, overlap=0.25, progress=False)[0]
    stems = stems * sd + mu
    out = {}
    for name in ("vocals", "drums", "bass"):
        p = os.path.join(WORK_ROOT, f"{prefix}_{name}.wav")
        sf.write(p, stems[m.sources.index(name)].cpu().numpy().T, 44100)
        out[name] = p
    del m, stems, wav
    if device == "cuda": torch.cuda.empty_cache()
    return out

audio_fn = cfg.get("audio_filename", "AUTO")
if audio_fn.upper() == "AUTO":
    wavs = sorted(glob.glob(f"{INBOX}/*.wav"), key=os.path.getmtime, reverse=True)
    assert wavs, f"No .wav files found in {INBOX}"
    wav_path = wavs[0]
else:
    wav_path = os.path.join(INBOX, audio_fn)
assert os.path.exists(wav_path), f"Missing audio file: {wav_path}"
prefix = cfg.get("output_prefix") or "Video"
styler_py = os.path.join(SCRIPTS, "style_ass.py")
assert os.path.exists(styler_py), f"Missing style_ass.py in {SCRIPTS}"
lyr_path = os.path.join(INBOX, cfg.get("lyrics_filename", "lyrics.txt"))
stems_map, align_src = {}, wav_path

if cfg.get("use_demucs_align", True) or cfg.get("enable_3d_dancer", False) or cfg.get("enable_25d_cinematic", False) or cfg.get("enable_stem_physics", False):
    try:
        print("-> Isolating vocals, drums & bass on GPU (Demucs htdemucs)...", flush=True)
        stems_map = isolate_stems(wav_path, prefix, dev)
        if cfg.get("use_demucs_align", True): align_src = stems_map["vocals"]
        print("-> Stems ready (vocals for sync, drums+bass for 3D choreography).", flush=True)
    except Exception as e:
        print(f"-> Demucs fallback to full mix ({e})", flush=True)

w_model = cfg.get("whisper_model", "large-v3-turbo")
print(f"-> Aligning vocals ({w_model}, token_step=200)...", flush=True)
model = stable_whisper.load_model(w_model, device=dev)
align_mode = cfg.get("align_mode", "auto")
use_lyrics = os.path.exists(lyr_path) and open(lyr_path, encoding="utf-8").read().strip() and align_mode != "transcribe"
res = None
if use_lyrics:
    raw_txt = open(lyr_path, encoding="utf-8").read().strip()
    try:
        res = model.align(align_src, raw_txt, language="en", original_split=True, regroup=True, token_step=200, suppress_silence=True, vad=True)
    except TypeError:
        res = model.align(align_src, raw_txt, language="en", original_split=True)
    segs = [s for s in res.segments if s.text.strip()]
    bad = sum(1 for s in segs if (s.end - s.start) < 0.45 or (s.end - s.start) > 12.0)
    if align_mode == "auto" and (not segs or bad / max(1, len(segs)) > 0.15):
        print(f"-> Alignment drift detected ({bad}/{len(segs)} bad cues). Auto-switching to Demucs vocal transcribe!", flush=True)
        res = None
if res is None:
    res = model.transcribe(align_src, language="en", vad=True)
try:
    res.split_by_length(max_chars=int(cfg.get("max_chars", 34)))
except Exception:
    pass
del model
if dev == "cuda": torch.cuda.empty_cache()

raw_srt, out_ass, out_srt = os.path.join(WORK_ROOT, f"{prefix}_raw.srt"), os.path.join(EXPORTS, f"{prefix}_styled.ass"), os.path.join(EXPORTS, f"{prefix}.srt")
res.to_srt_vtt(raw_srt, segment_level=True, word_level=False)
raw_words_json = os.path.join(WORK_ROOT, f"{prefix}_words.json")
try:
    res.save_as_json(raw_words_json)
except Exception:
    raw_words_json = ""
off_ms = int(cfg.get("sync_offset_ms", 0))
if off_ms != 0:
    ss = pysubs2.load(raw_srt, encoding="utf-8")
    ss.shift(ms=off_ms)
    for ev in ss: ev.start = max(0, ev.start); ev.end = max(ev.start + 200, ev.end)
    ss.save(raw_srt, format_="srt")

s_out = subprocess.run([
    sys.executable, os.path.join(SCRIPTS, "style_ass.py"), "-i", raw_srt, "-o", out_ass,
    "--preset", cfg.get("layout_preset", "sky_window"), "--cx", str(cfg.get("sky_cx", 960)), "--cy", str(cfg.get("sky_cy", 235)),
    "--font", cfg.get("font", "Montserrat"), "--font_size", str(cfg.get("font_size", 68)), "--max_chars", str(cfg.get("max_chars", 32)),
    "--title_text", cfg.get("intro_title", ""), "--subtitle_text", cfg.get("intro_subtitle", "LYRICS"),
    "--title_start", str(cfg.get("intro_start", 0.1)), "--title_end", str(cfg.get("intro_end", 2.3)), "--export_srt", out_srt,
    "--words_json", raw_words_json, "--karaoke_mode", cfg.get("karaoke_mode", "kinetic"),
    "--waveform_style", cfg.get("waveform_style", "candlelight_gold"), "--offset_ms", str(off_ms),
], capture_output=True, text=True, check=True)
print(s_out.stdout.strip(), flush=True)

bg_path = os.path.join(ASSETS, cfg.get("bg_video_filename", "")) if cfg.get("bg_video_filename") else ""
out_mp4 = os.path.join(EXPORTS, cfg.get("output_name", f"{prefix}_1080p_Lyrics.mp4"))
sc_dir = os.path.join(ASSETS, cfg.get("bg_scenes_folder", "")) if cfg.get("bg_scenes_folder") else ""
has_stills = bool(sc_dir and any(glob.glob(os.path.join(sc_dir, ext)) for ext in ("*.jpg", "*.jpeg", "*.png", "*.webp")))
if not (cfg.get("enable_25d_cinematic", False) and (has_stills or (sc_dir and cfg.get("scene_prompts")))):
    assert bg_path and os.path.exists(bg_path), f"Missing loop: {bg_path}"
active_ass = os.path.join(WORK_ROOT, "active_subs.ass")
shutil.copy2(out_ass, active_ass)
ass_esc = active_ass.replace("\\", "/").replace(":", "\\:")
dur = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", wav_path], text=True).strip())

dancer_mov = None
if cfg.get("enable_3d_dancer", False):
    dancer_mov, d_cfg = os.path.join(WORK_ROOT, f"{prefix}_dancer.mov"), os.path.join(WORK_ROOT, "dancer_job.json")
    with open(d_cfg, "w", encoding="utf-8") as f:
        json.dump({"rig_dir": os.path.join(ASSETS, cfg.get("dancer_folder", "3d_dancer")), "scripts_dir": SCRIPTS,
                   "drums": stems_map.get("drums", ""), "bass": stems_map.get("bass", ""),
                   "wav": wav_path, "dur": dur, "out_mov": dancer_mov, "cfg": cfg}, f)
    _p = subprocess.Popen([sys.executable, "-u", os.path.join(SCRIPTS, "dancer_3d.py"), d_cfg], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for _ln in _p.stdout: print(_ln, end="", flush=True)
    if _p.wait() != 0: raise subprocess.CalledProcessError(_p.returncode, _p.args)

fin, fout_d = float(cfg.get("fade_in_sec", 0.8)), float(cfg.get("fade_out_sec", 2.4))
fout = max(0.0, dur - fout_d)
pal = {"candlelight_gold": (0.96, 0.75, 0.42, "0xF2BA68"), "champagne_ivory": (0.95, 0.92, 0.86, "0xF2EBDC"), "teal_moonlight": (0.45, 0.86, 0.84, "0x73DBD6")}
rr, gg, bb, bar_hex = pal.get(cfg.get("waveform_style", "candlelight_gold"), pal["candlelight_gold"])

fg_mask_mp4 = None
use_cinematic = cfg.get("enable_25d_cinematic", False) or cfg.get("enable_stem_physics", False)
if use_cinematic:
    bg_25d_mp4 = os.path.join(WORK_ROOT, f"{prefix}_bg25d.mp4")
    fg_cand = os.path.join(WORK_ROOT, f"{prefix}_fg_mask.mp4") if (cfg.get("enable_25d_cinematic", False) and cfg.get("enable_depth_mask_lyrics", True)) else ""
    c_cfg = os.path.join(WORK_ROOT, "cinematic_job.json")
    with open(c_cfg, "w", encoding="utf-8") as f:
        json.dump({
            "scenes_dir": sc_dir, "bg_video": bg_path,
            "drums": stems_map.get("drums", ""), "bass": stems_map.get("bass", ""), "vocals": stems_map.get("vocals", ""),
            "wav": wav_path, "dur": dur, "out_bg": bg_25d_mp4, "out_fg_mask": fg_cand, "cfg": cfg
        }, f)
    _cp = subprocess.Popen([sys.executable, "-u", os.path.join(SCRIPTS, "cinematic_25d_engine.py"), c_cfg], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for _ln in _cp.stdout: print(_ln, end="", flush=True)
    if _cp.wait() != 0: raise subprocess.CalledProcessError(_cp.returncode, _cp.args)
    bg_path = bg_25d_mp4
    if fg_cand and os.path.exists(fg_cand) and os.path.getsize(fg_cand) > 1000:
        fg_mask_mp4 = fg_cand

inputs = (["-i", bg_path, "-i", wav_path] if use_cinematic else ["-stream_loop", "-1", "-i", bg_path, "-i", wav_path])
next_idx = 2
fc = ["[0:v]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,setsar=1" + (",vignette=PI/5" if cfg.get("enable_vignette", False) else "") + "[v0]"]
cur = "v0"
lyrics_burned = False
if fg_mask_mp4:
    inputs += ["-i", fg_mask_mp4]
    fg_i = next_idx; next_idx += 1
    fc.append("[v0]split=2[bg_a][bg_b]")
    fc.append(f"[bg_a]ass={ass_esc},format=rgba[v_lyr]")
    fc.append(f"[bg_b]format=rgba[bg_rgba];[{fg_i}:v]scale=1920:1080:flags=bilinear,setsar=1,format=gray[fg_gr];[bg_rgba][fg_gr]alphamerge[v_fg]")
    fc.append("[v_lyr][v_fg]overlay=0:0:format=rgb:shortest=1[v_dm]")
    cur = "v_dm"; lyrics_burned = True

if dancer_mov and os.path.exists(dancer_mov):
    ox = {"left": "85", "center": "(W-w)/2"}.get(cfg.get("dancer_pos", "right"), "W-w-85")
    inputs += ["-stream_loop", "-1", "-i", dancer_mov]
    fc.append(f"[{next_idx}:v]scale=-1:{int(cfg.get('dancer_height', 620))}:flags=lanczos,format=rgba[dnc]")
    fc.append(f"[{cur}][dnc]overlay={ox}:H-h-72:format=auto:shortest=1[vd]")
    cur, next_idx = "vd", next_idx + 1

if cfg.get("enable_gold_waveform", True):
    fc.append(f"[1:a]aformat=channel_layouts=mono,showwaves=s=1600x76:mode=cline:scale=sqrt:draw=full:rate=24:colors=white,format=rgba,colorchannelmixer=rr={rr}:gg={gg}:bb={bb}:aa=0.88[wv]")
    fc.append(f"[{cur}][wv]overlay=(W-w)/2:H-90:format=auto:shortest=1[v1]")
    cur = "v1"

if cfg.get("enable_progress_bar", True):
    inputs += ["-f", "lavfi", "-i", f"color=c={bar_hex}:s=1920x4:r=24,format=rgba,colorchannelmixer=aa=0.78"]
    fc.append(f"[{cur}][{next_idx}:v]overlay=x='-1920+1920*t/{dur:.3f}':y=H-4:shortest=1[v2]")
    cur = "v2"

sub_f = "" if lyrics_burned else f"ass={ass_esc},"
fc.append(f"[{cur}]fade=t=in:st=0:d={fin},{sub_f}fade=t=out:st={fout:.2f}:d={fout_d},format=yuv420p[v]")
base = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y"] + inputs + ["-filter_complex", ";".join(fc), "-map", "[v]", "-map", "1:a", "-c:a", "aac", "-b:a", "320k", "-ar", "48000", "-shortest", "-movflags", "+faststart"]

print(f"-> Rendering {dur:.1f}s 1080p MP4 on GPU...", flush=True)
nv = subprocess.run(base + ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "19", "-b:v", "0", "-g", "48", out_mp4], capture_output=True, text=True)
if nv.returncode != 0:
    err_tail = (nv.stderr or "").strip()[-300:]
    print(f"-> NVENC unavailable ({err_tail or 'failed'}), encoding with libx264...", flush=True)
    subprocess.run(base + ["-c:v", "libx264", "-profile:v", "high", "-level", "4.1", "-g", "48", "-crf", "18", "-preset", "veryfast", out_mp4], check=True)

sz = os.path.getsize(out_mp4) / 1e6
assert sz > 1.0, "Output MP4 looks too small!"
if MODE == "rclone":
    print("-> Uploading finished MP4, SRT & ASS to Google Drive...", flush=True)
    for fp in (out_mp4, out_srt, out_ass):
        subprocess.run(["rclone", "copy", fp, "gdrive:Studio/exports/"], check=True)
print(f"=== AUTOPILOT v3 COMPLETE! {sz:.1f} MB -> {os.path.basename(out_mp4)} ===", flush=True)
