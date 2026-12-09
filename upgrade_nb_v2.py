import glob, json, os, shutil

B2_CODE = r'''#@title Module B2: Forced Lyric Alignment (Stable-TS) + Sky-Window ASS Styler
import glob, os, subprocess, stable_whisper

audio_filename = "AUTO" #@param {type:"string"}
lyrics_filename = "lyrics.txt" #@param {type:"string"}
whisper_model = "large-v3-turbo" #@param ["large-v3-turbo", "medium", "small"]
layout_preset = "sky_window" #@param ["sky_window", "center_cinematic", "lower_third"]
sky_cx = 960 #@param {type:"integer"}
sky_cy = 235 #@param {type:"integer"}
font_size = 68 #@param {type:"integer"}
max_chars = 32 #@param {type:"integer"}
intro_title = "IF YOU\\NWERE ME" #@param {type:"string"}
intro_subtitle = "LYRICS" #@param {type:"string"}
intro_start = 0.1 #@param {type:"number"}
intro_end = 2.3 #@param {type:"number"}
output_prefix = "If_You_Were_Me" #@param {type:"string"}

INBOX = "/content/drive/MyDrive/Studio/inbox"
EXPORTS = "/content/drive/MyDrive/Studio/exports"
os.makedirs(EXPORTS, exist_ok=True)

if audio_filename.upper() == "AUTO":
    wavs = sorted(glob.glob(f"{INBOX}/*.wav"), key=os.path.getmtime, reverse=True)
    assert wavs, f"No .wav found in {INBOX}"
    wav_path = wavs[0]
else:
    wav_path = os.path.join(INBOX, audio_filename)

lyr_path = os.path.join(INBOX, lyrics_filename)
print(f"Aligning: {os.path.basename(wav_path)} with {whisper_model}...")
model = stable_whisper.load_model(whisper_model, device="cuda")

if lyrics_filename and os.path.exists(lyr_path) and open(lyr_path, encoding="utf-8").read().strip():
    raw_txt = open(lyr_path, encoding="utf-8").read().strip()
    try:
        res = model.align(wav_path, raw_txt, language="en", original_split=True)
    except TypeError:
        res = model.align(wav_path, raw_txt, language="en")
else:
    res = model.transcribe(wav_path, language="en")

raw_srt = f"/content/{output_prefix}_raw.srt"
out_ass = os.path.join(EXPORTS, f"{output_prefix}_styled.ass")
out_srt = os.path.join(EXPORTS, f"{output_prefix}.srt")
res.to_srt_vtt(raw_srt, word_level=False)

styler = "/content/drive/MyDrive/Studio/scripts/style_ass.py"
if not os.path.exists(styler):
    styler = "/content/scripts/style_ass.py"

cmd = [
    "python3", styler, "-i", raw_srt, "-o", out_ass,
    "--preset", layout_preset, "--cx", str(sky_cx), "--cy", str(sky_cy),
    "--font_size", str(font_size), "--max_chars", str(max_chars),
    "--title_text", intro_title, "--subtitle_text", intro_subtitle,
    "--title_start", str(intro_start), "--title_end", str(intro_end),
    "--export_srt", out_srt,
]
subprocess.run(cmd, check=True)
print("\n--- First 10 & Last 5 Aligned Lines (Quick Verify) ---")
segs = res.segments
for s in segs[:10] + (segs[-5:] if len(segs) > 10 else []):
    print(f"  {s.start:6.2f}s -> {s.end:6.2f}s | {s.text.strip()}")
'''

C2_CODE = r'''#@title Module C2: 1080p T4 GPU Render (Gold Mono Waveform + Progress Bar + Burned ASS)
import glob, os, shutil, subprocess

audio_filename = "AUTO" #@param {type:"string"}
bg_video_filename = "If_You_Were_Me_Loop_6s.mp4" #@param {type:"string"}
ass_filename = "If_You_Were_Me_styled.ass" #@param {type:"string"}
output_name = "If_You_Were_Me_1080p_Lyrics.mp4" #@param {type:"string"}
enable_gold_waveform = True #@param {type:"boolean"}
enable_progress_bar = True #@param {type:"boolean"}
waveform_style = "candlelight_gold" #@param ["candlelight_gold", "champagne_ivory", "teal_moonlight"]
enable_vignette = False #@param {type:"boolean"}
fade_in_sec = 0.8 #@param {type:"number"}
fade_out_sec = 2.4 #@param {type:"number"}

INBOX = "/content/drive/MyDrive/Studio/inbox"
ASSETS = "/content/drive/MyDrive/Studio/assets"
EXPORTS = "/content/drive/MyDrive/Studio/exports"

if audio_filename.upper() == "AUTO":
    wavs = sorted(glob.glob(f"{INBOX}/*.wav"), key=os.path.getmtime, reverse=True)
    assert wavs, f"No .wav in {INBOX}"
    wav_path = wavs[0]
else:
    wav_path = os.path.join(INBOX, audio_filename)

bg_path = os.path.join(ASSETS, bg_video_filename)
ass_src = os.path.join(EXPORTS, ass_filename)
out_mp4 = os.path.join(EXPORTS, output_name)
assert os.path.exists(bg_path), f"Missing loop: {bg_path}"
assert os.path.exists(ass_src), f"Missing ASS: {ass_src}"

shutil.copy2(ass_src, "/content/active_subs.ass")
dur = float(subprocess.check_output(
    ["ffprobe", "-v", "error", "-show_entries", "format=duration",
     "-of", "default=noprint_wrappers=1:nokey=1", wav_path], text=True).strip())
fout = max(0.0, dur - fade_out_sec)

pal = {
    "candlelight_gold": (0.96, 0.75, 0.42, "0xF2BA68"),
    "champagne_ivory":  (0.95, 0.92, 0.86, "0xF2EBDC"),
    "teal_moonlight":   (0.45, 0.86, 0.84, "0x73DBD6"),
}
rr, gg, bb, bar_hex = pal[waveform_style]

inputs = ["-stream_loop", "-1", "-i", bg_path, "-i", wav_path]
fc = ["[0:v]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,setsar=1"
      + (",vignette=PI/5" if enable_vignette else "") + "[v0]"]

if enable_gold_waveform:
    fc.append(f"[1:a]aformat=channel_layouts=mono,showwaves=s=1600x76:mode=cline:scale=sqrt:draw=full:rate=24:colors=white,format=rgba,colorchannelmixer=rr={rr}:gg={gg}:bb={bb}:aa=0.88[wv]")
    fc.append("[v0][wv]overlay=(W-w)/2:H-90:format=auto:shortest=1[v1]")
else:
    fc.append("[v0]null[v1]")

if enable_progress_bar:
    inputs += ["-f", "lavfi", "-i", f"color=c={bar_hex}:s=1920x4:r=24,format=rgba,colorchannelmixer=aa=0.78"]
    fc.append(f"[v1][2:v]overlay=x='-1920+1920*t/{dur:.3f}':y=H-4:shortest=1[v2]")
else:
    fc.append("[v1]null[v2]")

fc.append(f"[v2]fade=t=in:st=0:d={fade_in_sec},ass=/content/active_subs.ass,fade=t=out:st={fout:.2f}:d={fade_out_sec},format=yuv420p[v]")
fstr = ";".join(fc)

base = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "warning", "-y"] + inputs + [
    "-filter_complex", fstr, "-map", "[v]", "-map", "1:a",
    "-c:a", "aac", "-b:a", "320k", "-ar", "48000", "-shortest", "-movflags", "+faststart"
]
nv = base + ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "19", "-b:v", "0", "-g", "48", out_mp4]
sw = base + ["-c:v", "libx264", "-profile:v", "high", "-level", "4.1", "-g", "48", "-crf", "18", "-preset", "veryfast", out_mp4]

print(f"Rendering {dur:.1f}s 1080p video -> {out_mp4}")
r = subprocess.run(nv)
if r.returncode != 0:
    print("NVENC unavailable, falling back to libx264...")
    subprocess.run(sw, check=True)
print(f"DONE! Size: {os.path.getsize(out_mp4)/1e6:.1f} MB -> {out_mp4}")
'''

nb_local = os.path.expanduser("~/studio/scripts/Master_Creator_Studio.ipynb")
bak = os.path.expanduser("~/studio/tmp/Master_Creator_Studio.bak.ipynb")
shutil.copy2(nb_local, bak)
nb = json.load(open(nb_local, encoding="utf-8"))

def to_src(s):
    ls = s.splitlines()
    return [l + "\n" for l in ls[:-1]] + [ls[-1]]

b2_done = c2_done = False
for i, c in enumerate(nb.get("cells", [])):
    if c.get("cell_type") != "code":
        continue
    src = "".join(c.get("source", []))
    low = src.lower()
    if not b2_done and ("style_ass.py" in low or "stable_whisper" in low or "module b2" in low) and "pip install" not in low:
        c["source"] = to_src(B2_CODE); c["outputs"] = []; c["execution_count"] = None
        b2_done = True; print(f"Patched Module B2 at cell #{i}")
    elif not c2_done and ("h264_nvenc" in low or "active_subs.ass" in low or "module c2" in low) and "apt-get" not in low and "pip install" not in low:
        c["source"] = to_src(C2_CODE); c["outputs"] = []; c["execution_count"] = None
        c2_done = True; print(f"Patched Module C2 at cell #{i}")

assert b2_done and c2_done, f"Check cells! b2={b2_done}, c2={c2_done}"
json.dump(nb, open(nb_local, "w", encoding="utf-8"), indent=1)
print("Notebook upgraded cleanly! Backup saved at:", bak)
