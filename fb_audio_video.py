#!/usr/bin/env python3
import math, os, re, shutil, subprocess, time
import numpy as np

MODEL_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx"
VOICES_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin"
KOKORO = None

def find_espeak():
    libs = ["/usr/lib/x86_64-linux-gnu/libespeak-ng.so.1", "/usr/lib/aarch64-linux-gnu/libespeak-ng.so.1", "/usr/lib/libespeak-ng.so.1"]
    datas = ["/usr/lib/x86_64-linux-gnu/espeak-ng-data", "/usr/share/espeak-ng-data", "/usr/lib/aarch64-linux-gnu/espeak-ng-data"]
    return (
        next((p for p in libs if os.path.exists(p)), None),
        next((p for p in datas if os.path.exists(os.path.join(p, "phontab"))), None),
    )

def get_kokoro():
    global KOKORO
    if KOKORO is not None:
        return KOKORO
    from kokoro_onnx import Kokoro, EspeakConfig
    mdir = "/content/kokoro_models"
    os.makedirs(mdir, exist_ok=True)
    mp, vp = os.path.join(mdir, "kokoro-v1.0.onnx"), os.path.join(mdir, "voices-v1.0.bin")
    if not os.path.exists(mp) or os.path.getsize(mp) < 50_000_000:
        print("[KOKORO] Downloading kokoro-v1.0.onnx...", flush=True)
        subprocess.run(["curl", "-fSL", "-o", mp, MODEL_URL], check=True)
    if not os.path.exists(vp) or os.path.getsize(vp) < 1_000_000:
        print("[KOKORO] Downloading voices-v1.0.bin...", flush=True)
        subprocess.run(["curl", "-fSL", "-o", vp, VOICES_URL], check=True)
    lp, dp = find_espeak()
    KOKORO = Kokoro(mp, vp, espeak_config=EspeakConfig(lib_path=lp, data_path=dp)) if (lp and dp) else Kokoro(mp, vp)
    KOKORO.create("Ready.", voice="am_michael", speed=1.0, lang="en-us")
    print("[KOKORO] Kokoro-ONNX (82M v1.0) verified & ready!", flush=True)
    return KOKORO

def split_sentences(text, max_len=280):
    parts = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]
    chunks, cur = [], ""
    for p in parts:
        if len(cur) + len(p) + 1 <= max_len:
            cur = (cur + " " + p).strip()
        else:
            if cur:
                chunks.append(cur)
            cur = p
    if cur:
        chunks.append(cur)
    return chunks or [text.strip() or "Listen closely."]

def synthesize_slide_audio(text, voice="am_michael", speed=1.0, pause_sec=0.35, min_sec=3.0):
    kokoro = get_kokoro()
    lang = "en-gb" if voice.startswith("b") else "en-us"
    sr, parts = 24000, []
    for chunk in split_sentences(text):
        samples, sr = kokoro.create(chunk, voice=voice, speed=float(speed), lang=lang)
        parts.append(np.asarray(samples, dtype=np.float32))
        parts.append(np.zeros(int(sr * 0.14), dtype=np.float32))
    parts.append(np.zeros(int(sr * pause_sec), dtype=np.float32))
    audio = np.concatenate(parts)

    frames = int(math.ceil(max(min_sec, len(audio) / float(sr)) * 30.0))
    target = int(round((frames / 30.0) * sr))
    if len(audio) < target:
        audio = np.concatenate([audio, np.zeros(target - len(audio), dtype=np.float32)])
    else:
        audio = audio[:target]
    return audio, sr, frames

def render_frame_locked_reel(scene_specs, out_mp4, full_wav):
    work = f"/tmp/fb_reel_{int(time.time() * 1000)}"
    os.makedirs(work, exist_ok=True)
    encs = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True).stdout
    enc = ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "22"] if "h264_nvenc" in encs else ["-c:v", "libx264", "-preset", "fast", "-crf", "21"]
    concat_file = os.path.join(work, "clips.txt")

    with open(concat_file, "w") as cf:
        for i, (img_p, frames) in enumerate(scene_specs, 1):
            clip = os.path.join(work, f"clip_{i:02d}.mp4")
            step = min(0.0007, 0.10 / max(frames, 1))
            if i % 2 == 1:
                zp = f"scale=1296:2304,zoompan=z='min(zoom+{step:.6f},1.10)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30,format=yuv420p"
            else:
                zp = f"scale=1296:2304,zoompan=z='if(lte(on,1),1.10,max(1.0,zoom-{step:.6f}))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30,format=yuv420p"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", img_p, "-vf", zp, *enc, clip], check=True)
            cf.write(f"file '{clip}'\n")

    subprocess.run([
        "ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", concat_file,
        "-i", full_wav, "-c:v", "copy", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
        "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-movflags", "+faststart", out_mp4,
    ], check=True)
    shutil.rmtree(work, ignore_errors=True)
