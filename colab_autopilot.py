#!/usr/bin/env python3
import glob, json, os, shutil, subprocess, sys

MODE = os.environ.get("STUDIO_MODE", "drive")
BASE = "/content/work" if MODE == "rclone" else "/content/drive/MyDrive/Studio"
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
    bg_fn = cfg["bg_video_filename"]
    print(f"-> Pulling background loop: {bg_fn}...", flush=True)
    subprocess.run(["rclone", "copy", f"gdrive:Studio/assets/{bg_fn}", ASSETS], check=True)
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

fc = subprocess.run(["fc-list", ":", "family"], capture_output=True, text=True).stdout
if "Montserrat" not in fc:
    print("-> Installing fonts & ffmpeg tools...", flush=True)
    subprocess.run(["apt-get", "-qq", "update"], check=False)
    subprocess.run(["apt-get", "-qq", "install", "-y", "ffmpeg", "fonts-dejavu-core", "fonts-montserrat"], check=False)
    if "Montserrat" not in subprocess.run(["fc-list", ":", "family"], capture_output=True, text=True).stdout:
        os.makedirs("/usr/local/share/fonts/montserrat", exist_ok=True)
        subprocess.run(["curl", "-fsSL", "https://github.com/google/fonts/raw/main/ofl/montserrat/static/Montserrat-Bold.ttf",
                        "-o", "/usr/local/share/fonts/montserrat/Montserrat-Bold.ttf"], check=False)
    subprocess.run(["fc-cache", "-f"], check=False)

import torch, soundfile as sf, pysubs2, stable_whisper

dev = "cuda" if torch.cuda.is_available() else "cpu"
print(f"-> Compute device: {dev.upper()}", flush=True)

def isolate_stems(src_wav, prefix, device):
    from demucs.pretrained import get_model
    from demucs.apply import apply_model
    tmp44 = "/content/tmp_44k.wav"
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
        p = f"/content/{prefix}_{name}.wav"
        sf.write(p, stems[m.sources.index(name)].cpu().numpy().T, 44100)
        out[name] = p
    del m, stems, wav
    if device == "cuda": torch.cuda.empty_cache()
    return out

audio_fn = cfg.get("audio_filename", "AUTO")
wav_path = sorted(glob.glob(f"{INBOX}/*.wav"), key=os.path.getmtime, reverse=True)[0] if audio_fn.upper() == "AUTO" else os.path.join(INBOX, audio_fn)
prefix = cfg["output_prefix"]
lyr_path = os.path.join(INBOX, cfg.get("lyrics_filename", "lyrics.txt"))
stems_map, align_src = {}, wav_path

if cfg.get("use_demucs_align", True) or cfg.get("enable_3d_dancer", False):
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
if os.path.exists(lyr_path) and open(lyr_path, encoding="utf-8").read().strip():
    raw_txt = open(lyr_path, encoding="utf-8").read().strip()
    try:
        res = model.align(align_src, raw_txt, language="en", original_split=True, regroup=False, token_step=200, suppress_silence=True, vad=False)
    except TypeError:
        res = model.align(align_src, raw_txt, language="en", original_split=True)
else:
    res = model.transcribe(align_src, language="en")
del model
if dev == "cuda": torch.cuda.empty_cache()

raw_srt, out_ass, out_srt = f"/content/{prefix}_raw.srt", os.path.join(EXPORTS, f"{prefix}_styled.ass"), os.path.join(EXPORTS, f"{prefix}.srt")
res.to_srt_vtt(raw_srt, segment_level=True, word_level=False)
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
], capture_output=True, text=True, check=True)
print(s_out.stdout.strip(), flush=True)

bg_path = os.path.join(ASSETS, cfg["bg_video_filename"])
out_mp4 = os.path.join(EXPORTS, cfg.get("output_name", f"{prefix}_1080p_Lyrics.mp4"))
assert os.path.exists(bg_path), f"Missing loop: {bg_path}"
shutil.copy2(out_ass, "/content/active_subs.ass")
dur = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", wav_path], text=True).strip())

dancer_mov = None
if cfg.get("enable_3d_dancer", False):
    dancer_mov, d_cfg = f"/content/{prefix}_dancer.mov", "/content/dancer_job.json"
    json.dump({"rig_dir": os.path.join(ASSETS, cfg.get("dancer_folder", "3d_dancer")), "scripts_dir": SCRIPTS,
               "drums": stems_map.get("drums", ""), "bass": stems_map.get("bass", ""),
               "wav": wav_path, "dur": dur, "out_mov": dancer_mov, "cfg": cfg}, open(d_cfg, "w"))
    _p = subprocess.Popen([sys.executable, "-u", os.path.join(SCRIPTS, "dancer_3d.py"), d_cfg], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for _ln in _p.stdout: print(_ln, end="", flush=True)
    if _p.wait() != 0: raise subprocess.CalledProcessError(_p.returncode, _p.args)

fin, fout_d = float(cfg.get("fade_in_sec", 0.8)), float(cfg.get("fade_out_sec", 2.4))
fout = max(0.0, dur - fout_d)
pal = {"candlelight_gold": (0.96, 0.75, 0.42, "0xF2BA68"), "champagne_ivory": (0.95, 0.92, 0.86, "0xF2EBDC"), "teal_moonlight": (0.45, 0.86, 0.84, "0x73DBD6")}
rr, gg, bb, bar_hex = pal.get(cfg.get("waveform_style", "candlelight_gold"), pal["candlelight_gold"])

inputs, next_idx = ["-stream_loop", "-1", "-i", bg_path, "-i", wav_path], 2
fc = ["[0:v]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,setsar=1" + (",vignette=PI/5" if cfg.get("enable_vignette", False) else "") + "[v0]"]
cur = "v0"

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

fc.append(f"[{cur}]fade=t=in:st=0:d={fin},ass=/content/active_subs.ass,fade=t=out:st={fout:.2f}:d={fout_d},format=yuv420p[v]")
base = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y"] + inputs + ["-filter_complex", ";".join(fc), "-map", "[v]", "-map", "1:a", "-c:a", "aac", "-b:a", "320k", "-ar", "48000", "-shortest", "-movflags", "+faststart"]

print(f"-> Rendering {dur:.1f}s 1080p MP4 on GPU...", flush=True)
nv = subprocess.run(base + ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "19", "-b:v", "0", "-g", "48", out_mp4], capture_output=True, text=True)
if nv.returncode != 0:
    print("-> NVENC unavailable, encoding with libx264...", flush=True)
    subprocess.run(base + ["-c:v", "libx264", "-profile:v", "high", "-level", "4.1", "-g", "48", "-crf", "18", "-preset", "veryfast", out_mp4], check=True)

sz = os.path.getsize(out_mp4) / 1e6
assert sz > 1.0, "Output MP4 looks too small!"
if MODE == "rclone":
    print("-> Uploading finished MP4, SRT & ASS to Google Drive...", flush=True)
    for fp in (out_mp4, out_srt, out_ass):
        subprocess.run(["rclone", "copy", fp, "gdrive:Studio/exports/"], check=True)
print(f"=== AUTOPILOT v3 COMPLETE! {sz:.1f} MB -> {os.path.basename(out_mp4)} ===", flush=True)
