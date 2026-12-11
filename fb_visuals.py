#!/usr/bin/env python3
import os, time
import numpy as np
import torch
from PIL import Image, ImageDraw, ImageFont
from diffusers import StableDiffusionXLPipeline, DPMSolverMultistepScheduler

VIBES = {
    "dark_luxury": "cinematic dark luxury editorial photography, moody obsidian shadows, subtle warm rim light, shallow depth of field, 85mm lens, clean negative space, no text",
    "entrepreneur": "modern high-contrast editorial photography, sleek dark workspace or city skyline at blue hour, dramatic directional lighting, crisp focus, uncluttered background, no text",
    "money_discipline": "moody minimalist still life photography, matte black and brushed metallic accents, soft spotlight, dark slate background, magazine quality, clean empty space, no text",
    "tech_ai": "sleek futuristic minimalist dark-mode studio scene, subtle emerald and silver volumetric light beams, glass and carbon textures, ultra clean composition, no text",
    "minimal_mono": "fine art black and white photography, dramatic chiaroscuro lighting, rich silver contrast, crisp natural textures, timeless Leica look, negative space, no text",
    "morning_focus": "cinematic golden dawn light breaking through mist, calm powerful atmosphere, warm highlights and deep shadows, 35mm documentary feel, uncluttered framing, no text",
    "story_noir": "neo-noir cinematic still frame, rain-slicked reflections at night, atmospheric street bokeh, deep shadows with subtle glowing accents, movie cinematography, no text",
    "calm_wealth": "serene architectural minimalism, warm stone and dark walnut textures, soft natural window light, quiet luxury photography, crisp depth of field, open space, no text",
}
NEG = "text, words, letters, watermark, signature, logo, typography, blurry, lowres, ugly, deformed, cartoonish, oversaturated, cluttered background, collage, split screen"

def load_font(size, bold=False):
    cands = (
        ["/usr/share/fonts/truetype/montserrat/Montserrat-Bold.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
        if bold else
        ["/usr/share/fonts/truetype/montserrat/Montserrat-Medium.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
    )
    for p in cands:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()

def wrap(draw, text, font, max_w):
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

def load_gpu_pipeline():
    mid = "SG161222/RealVisXL_V5.0_Lightning"
    print(f"[GPU] Loading {mid} in FP16 for Colab T4...", flush=True)
    try:
        pipe = StableDiffusionXLPipeline.from_pretrained(mid, dtype=torch.float16, use_safetensors=True)
    except TypeError:
        pipe = StableDiffusionXLPipeline.from_pretrained(mid, torch_dtype=torch.float16, use_safetensors=True)
    pipe.scheduler = DPMSolverMultistepScheduler.from_config(
        pipe.scheduler.config, algorithm_type="sde-dpmsolver++", use_karras_sigmas=True
    )
    pipe.to("cuda")
    if hasattr(pipe, "vae") and hasattr(pipe.vae, "enable_slicing"):
        pipe.vae.enable_slicing()
    if hasattr(pipe, "enable_attention_slicing"):
        pipe.enable_attention_slicing()
    print("[GPU] RealVisXL Lightning hot in VRAM (~4s/slide).", flush=True)
    return pipe

def generate_visual(pipe, topic, vibe, is_reel=False):
    prompt = f"{topic}, {VIBES.get(vibe, VIBES['dark_luxury'])}"
    gw, gh = (768, 1344) if is_reel else (896, 1152)
    tw, th = (1080, 1920) if is_reel else (1080, 1350)
    t0 = time.time()
    img = pipe(prompt=prompt, negative_prompt=NEG, width=gw, height=gh, num_inference_steps=5, guidance_scale=1.8).images[0]
    print(f"  [IMG] Rendered {gw}x{gh} in {time.time() - t0:.1f}s -> {tw}x{th}", flush=True)
    return img.resize((tw, th), Image.Resampling.LANCZOS)

def compose_branded_card(bg_img, avatar_path, headline, subline="", brand="Dominic Pacuto", handle="@pacutodominic", step_tag="", is_reel=False):
    W, H = bg_img.size
    grad = np.zeros((H, W), dtype=np.uint8)
    top_h, bot_h = int(H * 0.22), int(H * 0.50)
    grad[:top_h, :] = np.linspace(185, 0, top_h, dtype=np.uint8)[:, None]
    grad[H - bot_h:, :] = np.linspace(0, 242, bot_h, dtype=np.uint8)[:, None]
    scrim = Image.new("RGBA", (W, H), (8, 10, 14, 255))
    scrim.putalpha(Image.fromarray(grad))
    comp = Image.alpha_composite(bg_img.convert("RGBA"), scrim)
    draw = ImageDraw.Draw(comp)

    av_sz, pad_x, av_y = (124 if is_reel else 114), 64, (150 if is_reel else 68)
    f_name, f_hnd = load_font(33, True), load_font(24, False)
    nw = draw.textbbox((0, 0), brand, font=f_name)[2]
    pw, ph = av_sz + nw + 92, av_sz + 14
    draw.rounded_rectangle([pad_x - 8, av_y - 7, pad_x + pw, av_y + ph - 7], radius=ph // 2,
                           fill=(10, 12, 16, 165), outline=(255, 255, 255, 50), width=2)
    if avatar_path and os.path.exists(avatar_path):
        av = Image.open(avatar_path).convert("RGBA").resize((av_sz, av_sz), Image.Resampling.LANCZOS)
        comp.paste(av, (pad_x, av_y), av)
    else:
        draw.ellipse((pad_x, av_y, pad_x + av_sz, av_y + av_sz), outline=(240, 246, 252, 255), width=4)

    tx, ty = pad_x + av_sz + 18, av_y + 20
    draw.text((tx, ty), brand, fill=(246, 248, 250, 255), font=f_name)
    bx, by, bs = tx + nw + 12, ty + 5, 27
    draw.ellipse((bx, by, bx + bs, by + bs), fill=(24, 119, 242, 255))
    draw.line([(bx + 7, by + 14), (bx + 12, by + 19), (bx + 20, by + 9)], fill=(255, 255, 255, 255), width=3)
    draw.text((tx, ty + 43), handle, fill=(185, 195, 206, 255), font=f_hnd)

    if step_tag:
        f_st = load_font(28, True)
        sw = draw.textbbox((0, 0), step_tag, font=f_st)[2]
        draw.rounded_rectangle([W - pad_x - sw - 36, av_y + 26, W - pad_x, av_y + 84],
                               radius=28, fill=(10, 12, 16, 175), outline=(255, 255, 255, 50), width=1)
        draw.text((W - pad_x - sw - 18, av_y + 39), step_tag, fill=(240, 246, 252, 255), font=f_st)

    if headline.strip():
        f_hd, f_sb = load_font(58 if is_reel else 56, True), load_font(34, False)
        mw = W - (pad_x * 2) - (90 if is_reel else 0)
        hl_lines = wrap(draw, headline.strip(), f_hd, mw)
        sb_lines = wrap(draw, subline.strip(), f_sb, mw) if subline.strip() else []
        block_h = len(hl_lines) * 72 + (20 + len(sb_lines) * 46 if sb_lines else 0)
        y = H - (420 if is_reel else 112) - block_h
        draw.rectangle([pad_x, y - 26, pad_x + 88, y - 20], fill=(240, 246, 252, 255))
        for ln in hl_lines:
            draw.text((pad_x + 2, y + 2), ln, fill=(0, 0, 0, 200), font=f_hd)
            draw.text((pad_x, y), ln, fill=(248, 250, 252, 255), font=f_hd)
            y += 72
        if sb_lines:
            y += 16
            for ln in sb_lines:
                draw.text((pad_x + 1, y + 1), ln, fill=(0, 0, 0, 180), font=f_sb)
                draw.text((pad_x, y), ln, fill=(215, 222, 230, 255), font=f_sb)
                y += 46
    return comp.convert("RGB")
