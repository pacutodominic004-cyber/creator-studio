#!/usr/bin/env python3
"""
Unified FB Studio GPU Engine (Colab T4)
Aligned with ~/studio/scripts & Master_Creator_Studio.ipynb:
- Photorealistic 5-step visuals via RealVisXL_V5.0_Lightning (FP16)
- Neural voiceovers via Kokoro-82M (am_michael, am_adam, af_heart, af_bella, bm_george, bf_emma)
- Circular ringed avatar badge + verified author pill (Dominic Pacuto | @pacutodominic)
- T4 NVENC hardware-accelerated 9:16 Reel rendering with -14 LUFS loudness normalization
"""
import argparse, json, os, shutil, subprocess, time
import numpy as np
import soundfile as sf
import torch
from PIL import Image, ImageDraw, ImageFont
from diffusers import StableDiffusionXLPipeline, DPMSolverMultistepScheduler

VIBES = {
    "dark_luxury": (
        "cinematic dark luxury editorial photography, moody obsidian shadows, subtle warm rim light, "
        "shallow depth of field, ultra sharp 85mm lens, minimalist composition, clean negative space, no text, no watermark"
    ),
    "entrepreneur": (
        "modern high-contrast editorial photography, sleek dark workspace or city skyline at blue hour, dramatic directional lighting, "
        "architectural clean lines, crisp focus, rich film contrast, uncluttered background, no text, no letters"
    ),
    "money_discipline": (
        "moody minimalist still life photography, matte black and brushed metallic accents, soft spotlight, "
        "precision aesthetic, dark slate background, editorial magazine quality, clean empty space, no text"
    ),
    "tech_ai": (
        "sleek futuristic minimalist dark-mode studio scene, subtle emerald and silver volumetric light beams, "
        "clean glass and carbon fiber textures, sharp cinematic depth, ultra clean composition, no text, no logos"
    ),
    "minimal_mono": (
        "fine art black and white photography, dramatic chiaroscuro lighting, rich silver gelatin contrast, "
        "crisp natural textures, timeless Leica monochrome look, generous negative space, no text"
    ),
    "morning_focus": (
        "cinematic golden dawn light breaking through mist, calm powerful atmosphere, warm highlights and deep shadows, "
        "editorial documentary photography, 35mm film grain, uncluttered framing, no text"
    ),
    "story_noir": (
        "neo-noir cinematic still frame, rain-slicked reflections at night, atmospheric street bokeh, "
        "deep shadows with subtle glowing accents, dramatic movie cinematography, 8k detail, no text"
    ),
    "calm_wealth": (
        "serene architectural minimalism, warm stone and dark walnut textures, soft natural window light, "
        "quiet luxury lifestyle photography, crisp depth of field, clean open space, no text"
    ),
}

NEG_PROMPT = (
    "text, words, letters, watermark, signature, logo, typography, blurry, lowres, ugly, "
    "deformed, cartoonish, oversaturated, cluttered busy background, collage, split screen"
)

KOKORO_PIPELINES = {}

def load_font(size, bold=False):
    candidates = (
        [
            "/usr/share/fonts/truetype/montserrat/Montserrat-Bold.ttf",
            "/usr/share/fonts/truetype/montserrat/Montserrat-ExtraBold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
        if bold else
        [
            "/usr/share/fonts/truetype/montserrat/Montserrat-Medium.ttf",
            "/usr/share/fonts/truetype/montserrat/Montserrat-Regular.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    for p in candidates:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()

def wrap_text(draw, text, font, max_w):
    lines = []
    for para in text.split("\n"):
        words = para.split()
        if not words:
            lines.append("")
            continue
        cur = words[0]
        for w in words[1:]:
            if draw.textbbox((0, 0), cur + " " + w, font=font)[2] <= max_w:
                cur += " " + w
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
    return lines

def draw_verified_tick(draw, x, y, size=28):
    draw.ellipse((x, y, x + size, y + size), fill=(24, 119, 242, 255))
    pts = [
        (x + size * 0.26, y + size * 0.52),
        (x + size * 0.44, y + size * 0.70),
        (x + size * 0.76, y + size * 0.32),
    ]
    draw.line(pts, fill=(255, 255, 255, 255), width=max(3, size // 8), joint="curve")

def load_gpu_pipeline():
    model_id = "SG161222/RealVisXL_V5.0_Lightning"
    print(f"[GPU] Loading {model_id} in FP16 for Colab T4...")
    pipe = StableDiffusionXLPipeline.from_pretrained(
        model_id, torch_dtype=torch.float16, use_safetensors=True
    )
    pipe.scheduler = DPMSolverMultistepScheduler.from_config(
        pipe.scheduler.config, algorithm_type="sde-dpmsolver++", use_karras_sigmas=True
    )
    pipe.to("cuda")
    pipe.enable_vae_slicing()
    pipe.enable_attention_slicing()
    print("[GPU] RealVisXL Lightning hot in VRAM (~4s/image).")
    return pipe

def generate_kokoro_audio(script_text, out_wav, voice="am_michael", speed=1.0):
    from kokoro import KPipeline
    lang = "b" if voice.startswith("b") else "a"
    if lang not in KOKORO_PIPELINES:
        print(f"[KOKORO] Loading Kokoro-82M pipeline (lang={lang})...")
        KOKORO_PIPELINES[lang] = KPipeline(lang_code=lang)

    t0 = time.time()
    pipe = KOKORO_PIPELINES[lang]
    chunks = []
    for _, _, audio in pipe(script_text.strip(), voice=voice, speed=float(speed)):
        arr = audio.detach().cpu().numpy() if hasattr(audio, "detach") else np.asarray(audio)
        chunks.append(arr.astype(np.float32))

    if not chunks:
        raise RuntimeError("Kokoro-82M produced empty audio.")

    full_audio = np.concatenate(chunks)
    # Add 0.45s natural breathing tail so Reel doesn't cut abruptly
    tail = np.zeros(int(24000 * 0.45), dtype=np.float32)
    full_audio = np.concatenate([full_audio, tail])
    sf.write(out_wav, full_audio, 24000)
    dur = len(full_audio) / 24000.0
    print(f"  [KOKORO] Voiced {dur:.2f}s ({voice} @ {speed}x) in {time.time() - t0:.1f}s")
    return dur

def generate_visual(pipe, topic, vibe, is_reel=False, seed=None):
    vibe_style = VIBES.get(vibe, VIBES["dark_luxury"])
    prompt = f"{topic}, {vibe_style}"
    gw, gh = (768, 1344) if is_reel else (896, 1152)
    tw, th = (1080, 1920) if is_reel else (1080, 1350)

    gen = torch.Generator("cuda").manual_seed(seed) if seed is not None else None
    t0 = time.time()
    img = pipe(
        prompt=prompt,
        negative_prompt=NEG_PROMPT,
        width=gw,
        height=gh,
        num_inference_steps=5,
        guidance_scale=1.8,
        generator=gen,
    ).images[0]
    print(f"  [IMG] Rendered {gw}x{gh} in {time.time() - t0:.1f}s -> {tw}x{th}")
    return img.resize((tw, th), Image.Resampling.LANCZOS)

def find_avatar(studio_root):
    candidates = [
        os.path.join(studio_root, "assets", "avatar_ring.png"),
        "/content/drive/MyDrive/FB_Studio/brand/avatar_ring.png",
    ]
    return next((p for p in candidates if os.path.exists(p)), None)

def compose_branded_card(bg_img, avatar_path, headline, subline="", brand_name="Dominic Pacuto",
                         handle="@pacutodominic", step_tag="", is_reel=False):
    W, H = bg_img.size
    base = bg_img.convert("RGBA")

    # Smooth top & bottom scrims for crisp readability without dulling the scene
    grad = np.zeros((H, W), dtype=np.uint8)
    top_h = int(H * 0.22)
    bot_h = int(H * (0.48 if is_reel else 0.50))
    grad[:top_h, :] = np.linspace(185, 0, top_h, dtype=np.uint8)[:, None]
    grad[H - bot_h:, :] = np.linspace(0, 238, bot_h, dtype=np.uint8)[:, None]

    scrim = Image.new("RGBA", (W, H), (8, 10, 14, 255))
    scrim.putalpha(Image.fromarray(grad))
    composed = Image.alpha_composite(base, scrim)
    draw = ImageDraw.Draw(composed)

    # Circular ringed avatar + verified author pill at top-left
    av_size = 114 if not is_reel else 124
    pad_x = 64
    av_y = 68 if not is_reel else 150

    f_name = load_font(33, bold=True)
    f_handle = load_font(24, bold=False)

    name_w = draw.textbbox((0, 0), brand_name, font=f_name)[2]
    pill_w = av_size + name_w + 92
    pill_h = av_size + 14
    draw.rounded_rectangle(
        [pad_x - 8, av_y - 7, pad_x + pill_w, av_y + pill_h - 7],
        radius=pill_h // 2,
        fill=(10, 12, 16, 160),
        outline=(255, 255, 255, 48),
        width=2,
    )

    if avatar_path and os.path.exists(avatar_path):
        av = Image.open(avatar_path).convert("RGBA").resize((av_size, av_size), Image.Resampling.LANCZOS)
        composed.paste(av, (pad_x, av_y), av)
    else:
        draw.ellipse((pad_x, av_y, pad_x + av_size, av_y + av_size), outline=(240, 246, 252, 255), width=4)

    tx = pad_x + av_size + 18
    ty = av_y + 20
    draw.text((tx, ty), brand_name, fill=(246, 248, 250, 255), font=f_name)
    draw_verified_tick(draw, tx + name_w + 12, ty + 5, size=27)
    draw.text((tx, ty + 43), handle, fill=(185, 195, 206, 255), font=f_handle)

    if step_tag:
        f_step = load_font(28, bold=True)
        sw = draw.textbbox((0, 0), step_tag, font=f_step)[2]
        draw.rounded_rectangle(
            [W - pad_x - sw - 36, av_y + 26, W - pad_x, av_y + 84],
            radius=28, fill=(10, 12, 16, 175), outline=(255, 255, 255, 50), width=1
        )
        draw.text((W - pad_x - sw - 18, av_y + 39), step_tag, fill=(240, 246, 252, 255), font=f_step)

    if headline.strip():
        f_head = load_font(58 if not is_reel else 60, bold=True)
        f_sub = load_font(34, bold=False)
        max_w = W - (pad_x * 2) - (90 if is_reel else 0)

        h_lines = wrap_text(draw, headline.strip(), f_head, max_w)
        s_lines = wrap_text(draw, subline.strip(), f_sub, max_w) if subline.strip() else []

        h_step = 74
        s_step = 46
        block_h = len(h_lines) * h_step + (22 + len(s_lines) * s_step if s_lines else 0)
        bottom_margin = 435 if is_reel else 112
        y = H - bottom_margin - block_h

        draw.rectangle([pad_x, y - 26, pad_x + 88, y - 20], fill=(240, 246, 252, 255))
        for line in h_lines:
            draw.text((pad_x + 2, y + 2), line, fill=(0, 0, 0, 195), font=f_head)
            draw.text((pad_x, y), line, fill=(248, 250, 252, 255), font=f_head)
            y += h_step

        if s_lines:
            y += 16
            for line in s_lines:
                draw.text((pad_x, y), line, fill=(210, 218, 226, 255), font=f_sub)
                y += s_step

    return composed.convert("RGB")

def detect_video_encoder():
    res = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True)
    if "h264_nvenc" in res.stdout:
        return ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "22"]
    return ["-c:v", "libx264", "-preset", "fast", "-crf", "21"]

def render_reel_from_scenes(scene_images, out_mp4, total_duration, audio_wav=None):
    """Animates 1..N 1080x1920 cards with smooth Ken Burns zoom + Kokoro audio (-14 LUFS) using NVENC."""
    work = f"/tmp/fb_reel_{int(time.time() * 1000)}"
    os.makedirs(work, exist_ok=True)
    enc = detect_video_encoder()

    n = len(scene_images)
    sec_per_scene = max(2.5, total_duration / n)
    frames_per = int(round(sec_per_scene * 30))
    concat_file = os.path.join(work, "clips.txt")

    with open(concat_file, "w") as cf:
        for i, img_p in enumerate(scene_images, 1):
            clip = os.path.join(work, f"clip_{i:02d}.mp4")
            # Alternate subtle zoom-in and zoom-out for dynamic pacing
            if i % 2 == 1:
                zp = f"scale=1296:2304,zoompan=z='min(zoom+0.0005,1.10)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames_per}:s=1080x1920:fps=30,format=yuv420p"
            else:
                zp = f"scale=1296:2304,zoompan=z='if(lte(on,1),1.10,max(1.0,zoom-0.0005))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames_per}:s=1080x1920:fps=30,format=yuv420p"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", img_p, "-vf", zp, *enc, clip], check=True)
            cf.write(f"file '{clip}'\n")

    if audio_wav and os.path.exists(audio_wav):
        subprocess.run([
            "ffmpeg", "-y", "-v", "error",
            "-f", "concat", "-safe", "0", "-i", concat_file,
            "-i", audio_wav,
            "-c:v", "copy",
            "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
            "-c:a", "aac", "-b:a", "128k", "-ar", "44100",
            "-shortest", "-movflags", "+faststart", out_mp4
        ], check=True)
    else:
        subprocess.run([
            "ffmpeg", "-y", "-v", "error",
            "-f", "concat", "-safe", "0", "-i", concat_file,
            "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "128k",
            "-shortest", "-movflags", "+faststart", out_mp4
        ], check=True)

    shutil.rmtree(work, ignore_errors=True)

def process_job(pipe, job_path, studio_root):
    with open(job_path, encoding="utf-8") as f:
        job = json.load(f)

    jid = job["id"]
    fmt = job.get("format", "reel_kokoro")   # reel_kokoro | reel_silent | post | carousel
    vibe = job.get("vibe", "dark_luxury")
    brand = job.get("brand_name", "Dominic Pacuto")
    handle = job.get("handle", "@pacutodominic")
    avatar_path = find_avatar(studio_root)

    fb_root = os.path.join(studio_root, "fb_studio")
    out_dir = os.path.join(fb_root, "outputs", "ready", jid)
    os.makedirs(out_dir, exist_ok=True)
    print(f"\n=== PROCESSING JOB: {jid} ({fmt} | vibe={vibe}) ===")

    if fmt == "carousel":
        slides = job.get("slides", [])
        total = len(slides)
        for i, sl in enumerate(slides, 1):
            bg = generate_visual(pipe, sl["visual_prompt"], vibe, is_reel=False)
            card = compose_branded_card(
                bg, avatar_path, sl["headline"], sl.get("subline", ""),
                brand_name=brand, handle=handle, step_tag=f"{i:02d} / {total:02d}", is_reel=False
            )
            out_img = os.path.join(out_dir, f"{jid}_slide_{i:02d}.jpg")
            card.save(out_img, "JPEG", quality=95, subsampling=0, optimize=True)
            print(f"  [SAVED] {out_img}")

    elif fmt == "reel_kokoro":
        voice = job.get("voice", "am_michael")
        speed = float(job.get("speed", 1.0))
        narration = job.get("narration", "").strip() or job.get("headline", "")
        wav_path = os.path.join(out_dir, f"{jid}_kokoro.wav")
        total_dur = generate_kokoro_audio(narration, wav_path, voice=voice, speed=speed)

        scenes = job.get("scenes") or [{
            "visual_prompt": job["visual_prompt"],
            "headline": job.get("headline", ""),
            "subline": job.get("subline", ""),
        }]
        scene_files = []
        total_s = len(scenes)
        for i, sc in enumerate(scenes, 1):
            bg = generate_visual(pipe, sc["visual_prompt"], vibe, is_reel=True)
            step = f"{i:02d} / {total_s:02d}" if total_s > 1 else ""
            card = compose_branded_card(
                bg, avatar_path, sc.get("headline", ""), sc.get("subline", ""),
                brand_name=brand, handle=handle, step_tag=step, is_reel=True
            )
            sc_img = os.path.join(out_dir, f"{jid}_scene_{i:02d}.jpg")
            card.save(sc_img, "JPEG", quality=95, subsampling=0, optimize=True)
            scene_files.append(sc_img)

        out_mp4 = os.path.join(out_dir, f"{jid}_kokoro_reel.mp4")
        print(f"  [VIDEO] Rendering {total_dur:.1f}s Kokoro Reel ({total_s} scenes, NVENC)...")
        render_reel_from_scenes(scene_files, out_mp4, total_dur, audio_wav=wav_path)
        # Keep cover image + mp4 + caption clean for gallery staging
        shutil.copy2(scene_files[0], os.path.join(out_dir, f"{jid}_cover.jpg"))
        for sf_p in scene_files:
            os.remove(sf_p)
        print(f"  [SAVED] {out_mp4}")

    elif fmt in ("reel", "reel_silent"):
        bg = generate_visual(pipe, job["visual_prompt"], vibe, is_reel=True)
        card = compose_branded_card(
            bg, avatar_path, job.get("headline", ""), job.get("subline", ""),
            brand_name=brand, handle=handle, is_reel=True
        )
        out_img = os.path.join(out_dir, f"{jid}_cover.jpg")
        card.save(out_img, "JPEG", quality=95, subsampling=0, optimize=True)
        out_mp4 = os.path.join(out_dir, f"{jid}_reel.mp4")
        render_reel_from_scenes([out_img], out_mp4, float(job.get("duration", 7)), audio_wav=None)
        print(f"  [SAVED] {out_mp4}")

    else:  # post
        bg = generate_visual(pipe, job["visual_prompt"], vibe, is_reel=False)
        card = compose_branded_card(
            bg, avatar_path, job.get("headline", ""), job.get("subline", ""),
            brand_name=brand, handle=handle, is_reel=False
        )
        out_img = os.path.join(out_dir, f"{jid}.jpg")
        card.save(out_img, "JPEG", quality=95, subsampling=0, optimize=True)
        print(f"  [SAVED] {out_img}")

    if job.get("caption"):
        with open(os.path.join(out_dir, "caption.txt"), "w", encoding="utf-8") as cf:
            cf.write(job["caption"].strip() + "\n")

    done_dir = os.path.join(fb_root, "jobs", "done")
    os.makedirs(done_dir, exist_ok=True)
    shutil.move(job_path, os.path.join(done_dir, os.path.basename(job_path)))
    print(f"=== COMPLETE: {jid} -> Run 'fbpull' in Termux! ===")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--studio-root", default="/content/drive/MyDrive/Studio")
    ap.add_argument("--watch", action="store_true")
    ap.add_argument("--interval", type=int, default=4)
    args = ap.parse_args()

    pending_dir = os.path.join(args.studio_root, "fb_studio", "jobs", "pending")
    os.makedirs(pending_dir, exist_ok=True)
    pipe = load_gpu_pipeline()

    # Pre-warm default Kokoro-82M English pipeline so first Reel starts instantly
    try:
        from kokoro import KPipeline
        KOKORO_PIPELINES["a"] = KPipeline(lang_code="a")
        print("[KOKORO] Kokoro-82M pre-warmed and ready (am_michael / am_adam / af_heart).")
    except Exception as e:
        print(f"[WARN] Kokoro pre-warm skipped: {e}")

    print(f"[WATCH] Listening for Termux jobs in: {pending_dir}")
    while True:
        jobs = sorted(
            os.path.join(pending_dir, f)
            for f in os.listdir(pending_dir)
            if f.endswith(".json")
        )
        for jp in jobs:
            try:
                process_job(pipe, jp, args.studio_root)
            except Exception as e:
                print(f"[ERROR] {jp}: {e}")
                err_dir = os.path.join(args.studio_root, "fb_studio", "jobs", "failed")
                os.makedirs(err_dir, exist_ok=True)
                shutil.move(jp, os.path.join(err_dir, os.path.basename(jp)))

        if not args.watch:
            break
        time.sleep(args.interval)

if __name__ == "__main__":
    main()
