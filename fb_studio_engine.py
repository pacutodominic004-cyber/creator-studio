#!/usr/bin/env python3
"""
Autonomous FB Studio GPU Engine (Colab T4 — Python 3.13 + Zero-Popup Rclone)
- Takes ONE topic sentence from Termux (zero manual slide/vibe/voice selection)
- Auto-plans 5 to 9+ complete slides (vibe, Kokoro voice, visual prompts, headlines, narration, caption)
  using Gemini API (if key supplied) or local Qwen2.5-1.5B-Instruct on Colab T4 (100% free)
- Generates photorealistic scenes in 5 steps via RealVisXL_V5.0_Lightning (FP16)
- Voices EVERY slide individually via Kokoro-ONNX and locks each slide's video frames to exact audio length
- Stamps circular ringed avatar + verified author pill + crisp Montserrat typography
"""
import argparse, gc, json, math, os, re, shutil, subprocess, time
import numpy as np
import requests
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

VALID_VOICES = ["am_michael", "am_adam", "bm_george", "af_heart", "af_bella", "bf_emma"]

NEG_PROMPT = (
    "text, words, letters, watermark, signature, logo, typography, blurry, lowres, ugly, "
    "deformed, cartoonish, oversaturated, cluttered busy background, collage, split screen"
)

KOKORO_MODEL_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx"
KOKORO_VOICES_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin"
KOKORO_INSTANCE = None
PLANNER_CACHE = {"tok": None, "model": None}

def rclone_run(args, check=True):
    return subprocess.run(["rclone"] + args, capture_output=True, text=True, check=check)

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

# ==============================================================================
# AUTO-ARCHITECT: Automatically decides slide count (5-9+), vibe, voice & script
# ==============================================================================
PLANNER_SYSTEM = """You are an elite viral Facebook Reels scriptwriter and visual director for Dominic Pacuto (@pacutodominic), a sharp modern entrepreneur.
Given ONLY a topic, autonomously plan a complete, deeply insightful multi-slide video that fully explains the topic from start to finish.

STRICT RULES:
1. Choose the ideal number of slides automatically between 5 and 9 slides (NEVER fewer than 5 slides; use 6 to 9 slides whenever the topic has multiple steps, truths, or lessons so the whole topic is explained completely).
2. Structure: Slide 1 = Strong pattern-interrupt Hook; Middle slides = Complete, concrete explanation of every key idea/step/truth (one clear idea per slide); Final slide = Memorable takeaway + engaging question CTA.
3. Choose the best "vibe" from ONLY: dark_luxury, entrepreneur, money_discipline, tech_ai, minimal_mono, morning_focus, story_noir, calm_wealth.
4. Choose the best "voice" from ONLY: am_michael, am_adam, bm_george, af_heart.
5. For EACH slide provide:
   - "visual_prompt": A vivid, concrete photographic scene matching that exact slide's message (NO text, NO letters, NO words inside the image).
   - "headline": Punchy bold on-screen title (4 to 10 words, NEVER empty).
   - "subline": Crisp supporting line on screen (8 to 16 words).
   - "narration": Natural, conversational spoken narration for Kokoro TTS (18 to 32 words, complete sentences, zero hashtags, zero emojis).
6. Provide a "caption" for the Facebook post with a short hook, value summary, engagement question, and 3-4 hashtags.

Return ONLY valid JSON matching this exact schema (no markdown fences, no commentary):
{
  "vibe": "entrepreneur",
  "voice": "am_michael",
  "speed": 1.03,
  "caption": "...",
  "slides": [
    {
      "visual_prompt": "...",
      "headline": "...",
      "subline": "...",
      "narration": "..."
    }
  ]
}"""

def extract_json_object(raw_text):
    raw_text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text.strip(), flags=re.I)
    m = re.search(r"\{.*\}", raw_text, flags=re.S)
    if not m:
        raise ValueError("No JSON object found in planner output.")
    return json.loads(m.group(0))

def plan_with_gemini(topic, api_key):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
    payload = {
        "systemInstruction": {"parts": [{"text": PLANNER_SYSTEM}]},
        "contents": [{"role": "user", "parts": [{"text": f"Topic: {topic}\n\nBuild the complete multi-slide Reel JSON now (at least 5 to 9 slides so the entire topic is thoroughly explained)."}]}],
        "generationConfig": {"temperature": 0.7, "responseMimeType": "application/json"},
    }
    r = requests.post(url, json=payload, timeout=45)
    r.raise_for_status()
    txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
    return extract_json_object(txt)

def plan_with_local_qwen(topic):
    from transformers import AutoModelForCausalLM, AutoTokenizer
    model_id = "Qwen/Qwen2.5-1.5B-Instruct"

    if PLANNER_CACHE["model"] is None:
        print(f"[PLANNER] Loading local {model_id} (100% free, zero API key)...", flush=True)
        tok = AutoTokenizer.from_pretrained(model_id)
        try:
            mdl = AutoModelForCausalLM.from_pretrained(model_id, dtype=torch.float16)
        except TypeError:
            mdl = AutoModelForCausalLM.from_pretrained(model_id, torch_dtype=torch.float16)
        PLANNER_CACHE["tok"] = tok
        PLANNER_CACHE["model"] = mdl

    tok = PLANNER_CACHE["tok"]
    mdl = PLANNER_CACHE["model"]
    mdl.to("cuda")

    messages = [
        {"role": "system", "content": PLANNER_SYSTEM},
        {"role": "user", "content": f"Topic: {topic}\n\nGenerate 6 to 8 complete slides in strict JSON explaining this entire topic clearly."},
    ]
    prompt = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    inputs = tok([prompt], return_tensors="pt").to("cuda")

    t0 = time.time()
    with torch.no_grad():
        out_ids = mdl.generate(
            **inputs,
            max_new_tokens=1600,
            temperature=0.65,
            top_p=0.9,
            do_sample=True,
            pad_token_id=tok.eos_token_id,
        )
    gen_ids = out_ids[0][inputs.input_ids.shape[1]:]
    raw = tok.decode(gen_ids, skip_special_tokens=True)

    # Immediately offload planner back to CPU so RealVisXL gets full T4 VRAM
    mdl.to("cpu")
    torch.cuda.empty_cache()
    gc.collect()
    print(f"[PLANNER] Script & slides generated locally in {time.time() - t0:.1f}s.", flush=True)
    return extract_json_object(raw)

def sanitize_plan(plan, topic):
    vibe = plan.get("vibe", "entrepreneur")
    if vibe not in VIBES:
        vibe = "entrepreneur"

    voice = plan.get("voice", "am_michael")
    if voice not in VALID_VOICES:
        voice = "am_michael"

    try:
        speed = max(0.85, min(1.20, float(plan.get("speed", 1.02))))
    except Exception:
        speed = 1.02

    raw_slides = plan.get("slides") or []
    clean_slides = []
    for i, s in enumerate(raw_slides, 1):
        if not isinstance(s, dict):
            continue
        hl = str(s.get("headline", "")).strip()
        sub = str(s.get("subline", "")).strip()
        narr = str(s.get("narration", "")).strip()
        vp = str(s.get("visual_prompt", "")).strip()
        if not hl and narr:
            hl = " ".join(narr.split()[:8])
        if not narr and hl:
            narr = f"{hl}. {sub}".strip()
        if not hl:
            continue
        if not vp:
            vp = f"cinematic visual metaphor for {topic}, scene {i}"
        clean_slides.append({
            "visual_prompt": vp,
            "headline": hl,
            "subline": sub,
            "narration": narr,
        })

    # Safety floor: always ensure at least 5 complete slides
    if len(clean_slides) < 5:
        fallback_extra = [
            ("The Hidden Mistake", "Why most people stall before they see results.",
             f"Most people approach {topic} backwards. They chase quick results instead of fixing the daily system underneath.",
             f"dramatic silhouette standing at crossroads in moody urban night light, {topic}"),
            ("The Core Principle", "Focus on the lever that actually moves the needle.",
             f"Once you strip away the noise around {topic}, one principle separates consistent winners from everyone else: structured daily execution.",
             f"close up spotlight on precision dark mechanical watch and notebook on dark slate"),
            ("How to Apply It Today", "Start with one repeatable move you can keep every week.",
             f"Do not overcomplicate {topic}. Pick one measurable action, execute it for thirty straight days, and track the real numbers.",
             f"clean minimalist workspace at dawn with golden rim light breaking through window"),
            ("The Compounding Payoff", "Quiet discipline turns small moves into unfair leverage.",
             f"In the beginning it feels slow, but consistency compounds faster than talent ever will. Follow for more practical breakdowns.",
             f"wide architectural horizon overlooking city skyline at sunrise, calm powerful perspective"),
        ]
        while len(clean_slides) < 5:
            hl, sub, narr, vp = fallback_extra[len(clean_slides) % len(fallback_extra)]
            clean_slides.append({"visual_prompt": vp, "headline": hl, "subline": sub, "narration": narr})

    # Cap at 10 slides max so Colab renders fast and stays within crisp Facebook Reels pacing
    clean_slides = clean_slides[:10]

    caption = str(plan.get("caption", "")).strip()
    if not caption:
        caption = (
            f"{clean_slides[0]['headline']}\n\n"
            f"Watch all {len(clean_slides)} parts for the full breakdown on {topic}.\n\n"
            "Which slide hit hardest for you? Drop your take below.\n\n"
            "#Entrepreneur #GrowthMindset #Execution"
        )

    return {"vibe": vibe, "voice": voice, "speed": speed, "caption": caption, "slides": clean_slides}

def auto_plan_topic(topic, api_key=""):
    print(f"[ARCHITECT] Auto-planning full topic: '{topic}'", flush=True)
    plan = None
    if api_key:
        try:
            print("[ARCHITECT] Using Gemini 2.5 Flash planner...", flush=True)
            plan = plan_with_gemini(topic, api_key)
        except Exception as e:
            print(f"[WARN] Gemini planner failed ({e}), switching to local Qwen T4 planner...", flush=True)

    if plan is None:
        try:
            plan = plan_with_local_qwen(topic)
        except Exception as e:
            print(f"[WARN] Local Qwen planner error ({e}), using structured fallback.", flush=True)
            plan = {"slides": [{"headline": topic[:65], "subline": "The complete breakdown most people miss.",
                                "narration": f"Let us break down {topic} step by step so you can actually use it.",
                                "visual_prompt": f"cinematic dark establishing scene symbolizing {topic}"}]}

    result = sanitize_plan(plan, topic)
    print(f"[ARCHITECT] Decided: {len(result['slides'])} slides | vibe={result['vibe']} | voice={result['voice']}", flush=True)
    return result

# ==============================================================================
# GPU IMAGE + KOKORO AUDIO + FRAME-LOCKED NVENC VIDEO PIPELINE
# ==============================================================================
def load_gpu_pipeline():
    model_id = "SG161222/RealVisXL_V5.0_Lightning"
    print(f"[GPU] Loading {model_id} in FP16 for Colab T4...", flush=True)
    try:
        pipe = StableDiffusionXLPipeline.from_pretrained(model_id, dtype=torch.float16, use_safetensors=True)
    except TypeError:
        pipe = StableDiffusionXLPipeline.from_pretrained(model_id, torch_dtype=torch.float16, use_safetensors=True)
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

def find_system_espeak():
    lib_cands = [
        "/usr/lib/x86_64-linux-gnu/libespeak-ng.so.1",
        "/usr/lib/aarch64-linux-gnu/libespeak-ng.so.1",
        "/usr/lib/libespeak-ng.so.1",
    ]
    data_cands = [
        "/usr/lib/x86_64-linux-gnu/espeak-ng-data",
        "/usr/share/espeak-ng-data",
        "/usr/lib/aarch64-linux-gnu/espeak-ng-data",
    ]
    lib_p = next((p for p in lib_cands if os.path.exists(p)), None)
    data_p = next((p for p in data_cands if os.path.exists(os.path.join(p, "phontab"))), None)
    return lib_p, data_p

def get_kokoro():
    global KOKORO_INSTANCE
    if KOKORO_INSTANCE is not None:
        return KOKORO_INSTANCE

    from kokoro_onnx import Kokoro, EspeakConfig
    mdir = "/content/kokoro_models"
    os.makedirs(mdir, exist_ok=True)
    model_p = os.path.join(mdir, "kokoro-v1.0.onnx")
    voices_p = os.path.join(mdir, "voices-v1.0.bin")

    if not os.path.exists(model_p) or os.path.getsize(model_p) < 50_000_000:
        print("[KOKORO] Downloading kokoro-v1.0.onnx (~310MB)...", flush=True)
        subprocess.run(["curl", "-fSL", "-o", model_p, KOKORO_MODEL_URL], check=True)
    if not os.path.exists(voices_p) or os.path.getsize(voices_p) < 1_000_000:
        print("[KOKORO] Downloading voices-v1.0.bin (~27MB)...", flush=True)
        subprocess.run(["curl", "-fSL", "-o", voices_p, KOKORO_VOICES_URL], check=True)

    lib_p, data_p = find_system_espeak()
    if lib_p and data_p:
        print(f"[KOKORO] Binding system espeak-ng: {lib_p}", flush=True)
        KOKORO_INSTANCE = Kokoro(model_p, voices_p, espeak_config=EspeakConfig(lib_path=lib_p, data_path=data_p))
    else:
        KOKORO_INSTANCE = Kokoro(model_p, voices_p)

    KOKORO_INSTANCE.create("Ready.", voice="am_michael", speed=1.0, lang="en-us")
    print("[KOKORO] Kokoro-ONNX (82M v1.0) verified & ready!", flush=True)
    return KOKORO_INSTANCE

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
    return chunks or [text.strip()]

def synthesize_slide_audio(text, voice="am_michael", speed=1.0, pause_sec=0.35, min_sec=3.0):
    """Returns (audio_np_float32, sample_rate, exact_frame_count_at_30fps)."""
    kokoro = get_kokoro()
    lang = "en-gb" if voice.startswith("b") else "en-us"
    sr = 24000
    parts = []
    for chunk in split_sentences(text):
        samples, sr = kokoro.create(chunk, voice=voice, speed=float(speed), lang=lang)
        parts.append(np.asarray(samples, dtype=np.float32))
        parts.append(np.zeros(int(sr * 0.14), dtype=np.float32))

    parts.append(np.zeros(int(sr * pause_sec), dtype=np.float32))
    audio = np.concatenate(parts)

    # Lock audio length to an exact integer number of 30fps video frames (minimum min_sec)
    raw_sec = max(min_sec, len(audio) / float(sr))
    frames = int(math.ceil(raw_sec * 30.0))
    target_samples = int(round((frames / 30.0) * sr))
    if len(audio) < target_samples:
        audio = np.concatenate([audio, np.zeros(target_samples - len(audio), dtype=np.float32)])
    else:
        audio = audio[:target_samples]
    return audio, sr, frames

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
    print(f"  [IMG] Rendered {gw}x{gh} in {time.time() - t0:.1f}s -> {tw}x{th}", flush=True)
    return img.resize((tw, th), Image.Resampling.LANCZOS)

def sync_avatar(remote, local_avatar):
    for src in [f"{remote}Studio/assets/avatar_ring.png", f"{remote}FB_Studio/brand/avatar_ring.png"]:
        res = rclone_run(["copyto", src, local_avatar], check=False)
        if res.returncode == 0 and os.path.exists(local_avatar):
            return local_avatar
    return local_avatar if os.path.exists(local_avatar) else None

def compose_branded_card(bg_img, avatar_path, headline, subline="", brand_name="Dominic Pacuto",
                         handle="@pacutodominic", step_tag="", is_reel=False):
    W, H = bg_img.size
    base = bg_img.convert("RGBA")

    grad = np.zeros((H, W), dtype=np.uint8)
    top_h = int(H * 0.22)
    bot_h = int(H * (0.50 if is_reel else 0.50))
    grad[:top_h, :] = np.linspace(185, 0, top_h, dtype=np.uint8)[:, None]
    grad[H - bot_h:, :] = np.linspace(0, 242, bot_h, dtype=np.uint8)[:, None]

    scrim = Image.new("RGBA", (W, H), (8, 10, 14, 255))
    scrim.putalpha(Image.fromarray(grad))
    composed = Image.alpha_composite(base, scrim)
    draw = ImageDraw.Draw(composed)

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
        fill=(10, 12, 16, 165),
        outline=(255, 255, 255, 50),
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
        f_head = load_font(56 if not is_reel else 58, bold=True)
        f_sub = load_font(34, bold=False)
        max_w = W - (pad_x * 2) - (90 if is_reel else 0)

        h_lines = wrap_text(draw, headline.strip(), f_head, max_w)
        s_lines = wrap_text(draw, subline.strip(), f_sub, max_w) if subline.strip() else []

        h_step = 72
        s_step = 46
        block_h = len(h_lines) * h_step + (20 + len(s_lines) * s_step if s_lines else 0)
        bottom_margin = 420 if is_reel else 112
        y = H - bottom_margin - block_h

        draw.rectangle([pad_x, y - 26, pad_x + 88, y - 20], fill=(240, 246, 252, 255))
        for line in h_lines:
            draw.text((pad_x + 2, y + 2), line, fill=(0, 0, 0, 200), font=f_head)
            draw.text((pad_x, y), line, fill=(248, 250, 252, 255), font=f_head)
            y += h_step

        if s_lines:
            y += 16
            for line in s_lines:
                draw.text((pad_x + 1, y + 1), line, fill=(0, 0, 0, 180), font=f_sub)
                draw.text((pad_x, y), line, fill=(215, 222, 230, 255), font=f_sub)
                y += s_step

    return composed.convert("RGB")

def detect_video_encoder():
    res = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True)
    if "h264_nvenc" in res.stdout:
        return ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "22"]
    return ["-c:v", "libx264", "-preset", "fast", "-crf", "21"]

def render_frame_locked_reel(scene_specs, out_mp4, full_wav_path):
    """
    scene_specs: list of (img_path, frame_count_at_30fps)
    Every single slide stays on screen for its EXACT Kokoro spoken duration.
    """
    work = f"/tmp/fb_reel_{int(time.time() * 1000)}"
    os.makedirs(work, exist_ok=True)
    enc = detect_video_encoder()
    concat_file = os.path.join(work, "clips.txt")

    with open(concat_file, "w") as cf:
        for i, (img_p, frames) in enumerate(scene_specs, 1):
            clip = os.path.join(work, f"clip_{i:02d}.mp4")
            zoom_step = min(0.0007, 0.10 / max(frames, 1))
            if i % 2 == 1:
                zp = f"scale=1296:2304,zoompan=z='min(zoom+{zoom_step:.6f},1.10)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30,format=yuv420p"
            else:
                zp = f"scale=1296:2304,zoompan=z='if(lte(on,1),1.10,max(1.0,zoom-{zoom_step:.6f}))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30,format=yuv420p"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", img_p, "-vf", zp, *enc, clip], check=True)
            cf.write(f"file '{clip}'\n")

    subprocess.run([
        "ffmpeg", "-y", "-v", "error",
        "-f", "concat", "-safe", "0", "-i", concat_file,
        "-i", full_wav_path,
        "-c:v", "copy",
        "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
        "-c:a", "aac", "-b:a", "128k", "-ar", "44100",
        "-movflags", "+faststart", out_mp4
    ], check=True)
    shutil.rmtree(work, ignore_errors=True)

def process_job(pipe, job_name, remote, work_root):
    pending_remote = f"{remote}Studio/fb_studio/jobs/pending/{job_name}"
    done_remote = f"{remote}Studio/fb_studio/jobs/done/{job_name}"
    local_job = os.path.join(work_root, "pending", job_name)
    os.makedirs(os.path.dirname(local_job), exist_ok=True)
    rclone_run(["copyto", pending_remote, local_job])

    with open(local_job, encoding="utf-8") as f:
        job = json.load(f)

    jid = job["id"]
    fmt = job.get("format", "auto_reel")
    brand = job.get("brand_name", "Dominic Pacuto")
    handle = job.get("handle", "@pacutodominic")
    avatar_path = sync_avatar(remote, os.path.join(work_root, "avatar_ring.png"))

    out_dir = os.path.join(work_root, "ready", jid)
    shutil.rmtree(out_dir, ignore_errors=True)
    os.makedirs(out_dir, exist_ok=True)

    # AUTONOMOUS MODE: Single topic -> AI decides slide count (5-9+), vibe, voice, prompts, script & caption
    if fmt in ("auto_reel", "auto_carousel", "auto_post") or job.get("auto_plan"):
        topic = job.get("topic", "").strip()
        api_key = job.get("gemini_api_key", "") or os.environ.get("GEMINI_API_KEY", "")
        plan = auto_plan_topic(topic, api_key=api_key)
        vibe = plan["vibe"]
        voice = plan["voice"]
        speed = plan["speed"]
        slides = plan["slides"]
        caption = plan["caption"]
        # Save the full AI plan for inspection
        with open(os.path.join(out_dir, "plan.json"), "w", encoding="utf-8") as pf:
            json.dump(plan, pf, indent=2)
    else:
        vibe = job.get("vibe", "dark_luxury")
        voice = job.get("voice", "am_michael")
        speed = float(job.get("speed", 1.0))
        slides = job.get("scenes") or job.get("slides") or [{
            "visual_prompt": job.get("visual_prompt", "cinematic dark editorial scene"),
            "headline": job.get("headline", ""),
            "subline": job.get("subline", ""),
            "narration": job.get("narration", job.get("headline", "")),
        }]
        caption = job.get("caption", "")

    print(f"\n=== RENDERING JOB: {jid} ({fmt} | {len(slides)} slides | vibe={vibe} | voice={voice}) ===", flush=True)

    if fmt in ("auto_carousel", "carousel"):
        total = len(slides)
        for i, sl in enumerate(slides, 1):
            bg = generate_visual(pipe, sl["visual_prompt"], vibe, is_reel=False)
            card = compose_branded_card(
                bg, avatar_path, sl["headline"], sl.get("subline", ""),
                brand_name=brand, handle=handle, step_tag=f"{i:02d} / {total:02d}", is_reel=False
            )
            card.save(os.path.join(out_dir, f"{jid}_slide_{i:02d}.jpg"), "JPEG", quality=95, subsampling=0, optimize=True)

    elif fmt in ("auto_post", "post"):
        sl = slides[0]
        bg = generate_visual(pipe, sl["visual_prompt"], vibe, is_reel=False)
        card = compose_branded_card(
            bg, avatar_path, sl["headline"], sl.get("subline", ""),
            brand_name=brand, handle=handle, is_reel=False
        )
        card.save(os.path.join(out_dir, f"{jid}.jpg"), "JPEG", quality=95, subsampling=0, optimize=True)

    else:
        # Full Multi-Slide Kokoro-82M Narrated Reel with EXACT per-slide audio-video lock
        total_s = len(slides)
        scene_specs = []
        audio_tracks = []
        sr = 24000
        temp_imgs = []

        for i, sl in enumerate(slides, 1):
            narr = (sl.get("narration") or sl.get("headline") or "").strip()
            audio_np, sr, frames = synthesize_slide_audio(narr, voice=voice, speed=speed, pause_sec=0.35, min_sec=3.0)
            audio_tracks.append(audio_np)
            print(f"  [SLIDE {i:02d}/{total_s:02d}] Kokoro: {frames/30.0:.2f}s | '{sl['headline']}'", flush=True)

            bg = generate_visual(pipe, sl["visual_prompt"], vibe, is_reel=True)
            card = compose_branded_card(
                bg, avatar_path, sl["headline"], sl.get("subline", ""),
                brand_name=brand, handle=handle, step_tag=f"{i:02d} / {total_s:02d}", is_reel=True
            )
            sc_img = os.path.join(out_dir, f"{jid}_scene_{i:02d}.jpg")
            card.save(sc_img, "JPEG", quality=95, subsampling=0, optimize=True)
            scene_specs.append((sc_img, frames))
            temp_imgs.append(sc_img)

        full_audio = np.concatenate(audio_tracks)
        full_wav = os.path.join(out_dir, f"{jid}_kokoro_full.wav")
        sf.write(full_wav, full_audio, sr)
        total_sec = len(full_audio) / float(sr)

        out_mp4 = os.path.join(out_dir, f"{jid}_kokoro_reel.mp4")
        print(f"  [VIDEO] Stitching {total_s} frame-locked slides ({total_sec:.1f}s total, NVENC)...", flush=True)
        render_frame_locked_reel(scene_specs, out_mp4, full_wav)

        # Keep clean Reel + cover + caption for gallery
        shutil.copy2(temp_imgs[0], os.path.join(out_dir, f"{jid}_cover.jpg"))
        for p in temp_imgs:
            os.remove(p)
        os.remove(full_wav)
        print(f"  [SAVED] {out_mp4} ({total_sec:.1f}s, {total_s} slides)", flush=True)

    if caption:
        with open(os.path.join(out_dir, "caption.txt"), "w", encoding="utf-8") as cf:
            cf.write(caption.strip() + "\n")

    rclone_run(["copy", out_dir, f"{remote}Studio/fb_studio/outputs/ready/{jid}"])
    rclone_run(["moveto", pending_remote, done_remote])
    shutil.rmtree(out_dir, ignore_errors=True)
    os.remove(local_job)
    print(f"=== COMPLETE: {jid} -> Ready for Termux! ===", flush=True)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--remote", default="gdrive:")
    ap.add_argument("--watch", action="store_true")
    ap.add_argument("--interval", type=int, default=4)
    args = ap.parse_args()

    work_root = "/content/fb_work"
    os.makedirs(work_root, exist_ok=True)

    pipe = load_gpu_pipeline()
    get_kokoro()
    sync_avatar(args.remote, os.path.join(work_root, "avatar_ring.png"))

    pending_dir = f"{args.remote}Studio/fb_studio/jobs/pending"
    print(f"[WATCH] Autonomous Mode Active (5-10 slides auto-planned): {pending_dir}", flush=True)

    while True:
        res = rclone_run(["lsf", pending_dir, "--include", "*.json"], check=False)
        jobs = sorted(f.strip() for f in res.stdout.splitlines() if f.strip().endswith(".json"))
        for job_name in jobs:
            try:
                process_job(pipe, job_name, args.remote, work_root)
            except Exception as e:
                import traceback
                traceback.print_exc()
                print(f"[ERROR] {job_name}: {e}", flush=True)
                rclone_run([
                    "moveto",
                    f"{pending_dir}/{job_name}",
                    f"{args.remote}Studio/fb_studio/jobs/failed/{job_name}",
                ], check=False)

        if not args.watch:
            break
        time.sleep(args.interval)

if __name__ == "__main__":
    main()
