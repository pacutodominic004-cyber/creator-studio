#!/usr/bin/env python3
import gc, json, re, time, requests, torch

VALID_VIBES = [
    "dark_luxury", "entrepreneur", "money_discipline", "tech_ai",
    "minimal_mono", "morning_focus", "story_noir", "calm_wealth",
]
VALID_VOICES = ["am_michael", "am_adam", "bm_george", "af_heart", "af_bella", "bf_emma"]
CACHE = {"tok": None, "mdl": None}

SYS_PROMPT = """You are a viral Facebook Reels scriptwriter and visual director for Dominic Pacuto (@pacutodominic), a sharp modern entrepreneur.
Given ONLY a topic, autonomously plan a complete multi-slide video that thoroughly explains the entire topic from hook to finish.
RULES:
1. Choose between 5 and 9 slides automatically (NEVER fewer than 5; use 6 to 9 slides to cover every step/truth fully).
2. Slide 1 = pattern-interrupt Hook; Middle slides = concrete, clear breakdown (1 idea per slide); Last slide = memorable takeaway + question CTA.
3. Pick best "vibe" from: dark_luxury, entrepreneur, money_discipline, tech_ai, minimal_mono, morning_focus, story_noir, calm_wealth.
4. Pick best "voice" from: am_michael, am_adam, bm_george, af_heart.
5. Each slide MUST include:
   - "visual_prompt": vivid photographic scene matching that slide (NO text, NO letters, NO words).
   - "headline": punchy bold on-screen title (4-10 words, never empty).
   - "subline": crisp supporting line (8-15 words).
   - "narration": natural spoken voiceover for Kokoro TTS (18-32 words, full sentences, no hashtags/emojis).
6. Include a "caption" for Facebook (hook + summary + question + 3 hashtags).
Return ONLY valid JSON:
{"vibe":"entrepreneur","voice":"am_michael","speed":1.02,"caption":"...","slides":[{"visual_prompt":"...","headline":"...","subline":"...","narration":"..."}]}"""

def parse_json(raw):
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.I)
    m = re.search(r"\{.*\}", raw, flags=re.S)
    if not m:
        raise ValueError("No JSON found")
    cleaned = re.sub(r",\s*([}\]])", r"\1", m.group(0))
    return json.loads(cleaned)

def plan_gemini(topic, key):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={key}"
    body = {
        "systemInstruction": {"parts": [{"text": SYS_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": f"Topic: {topic}\nBuild 6 to 9 complete slides in JSON."}]}],
        "generationConfig": {"temperature": 0.7, "responseMimeType": "application/json"},
    }
    r = requests.post(url, json=body, timeout=45)
    r.raise_for_status()
    return parse_json(r.json()["candidates"][0]["content"]["parts"][0]["text"])

def plan_qwen(topic):
    from transformers import AutoModelForCausalLM, AutoTokenizer
    mid = "Qwen/Qwen2.5-1.5B-Instruct"
    if CACHE["mdl"] is None:
        print(f"[PLANNER] Loading local {mid} (free, no API key)...", flush=True)
        CACHE["tok"] = AutoTokenizer.from_pretrained(mid)
        try:
            CACHE["mdl"] = AutoModelForCausalLM.from_pretrained(mid, dtype=torch.float16)
        except TypeError:
            CACHE["mdl"] = AutoModelForCausalLM.from_pretrained(mid, torch_dtype=torch.float16)

    tok, mdl = CACHE["tok"], CACHE["mdl"]
    mdl.to("cuda")
    msgs = [
        {"role": "system", "content": SYS_PROMPT},
        {"role": "user", "content": f"Topic: {topic}\nReturn 6 to 8 complete slides in strict JSON."},
    ]
    prompt = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
    inp = tok([prompt], return_tensors="pt").to("cuda")
    t0 = time.time()
    with torch.no_grad():
        out = mdl.generate(**inp, max_new_tokens=1600, temperature=0.65, top_p=0.9,
                           do_sample=True, pad_token_id=tok.eos_token_id)
    raw = tok.decode(out[0][inp.input_ids.shape[1]:], skip_special_tokens=True)
    mdl.to("cpu")
    torch.cuda.empty_cache()
    gc.collect()
    print(f"[PLANNER] Planned locally in {time.time() - t0:.1f}s.", flush=True)
    return parse_json(raw)

def sanitize(plan, topic):
    vibe = plan.get("vibe", "entrepreneur")
    vibe = vibe if vibe in VALID_VIBES else "entrepreneur"
    voice = plan.get("voice", "am_michael")
    voice = voice if voice in VALID_VOICES else "am_michael"
    try:
        speed = max(0.85, min(1.20, float(plan.get("speed", 1.02))))
    except Exception:
        speed = 1.02

    slides = []
    for i, s in enumerate(plan.get("slides") or [], 1):
        if not isinstance(s, dict):
            continue
        hl = str(s.get("headline", "")).strip()
        sub = str(s.get("subline", "")).strip()
        narr = str(s.get("narration", "")).strip()
        vp = str(s.get("visual_prompt", "")).strip() or f"cinematic scene for {topic}, shot {i}"
        if not hl and narr:
            hl = " ".join(narr.split()[:8])
        if not narr and hl:
            narr = f"{hl}. {sub}".strip()
        if hl:
            slides.append({"visual_prompt": vp, "headline": hl, "subline": sub, "narration": narr})

    extras = [
        ("The Hidden Trap", "Why most people stall before gaining traction.",
         f"Most people approach {topic} backwards. They chase shortcuts instead of fixing the daily system underneath.",
         "dramatic silhouette standing at moody dark city crossroads at dusk"),
        ("The Real Lever", "Strip away noise and focus on what compounds.",
         f"Once you remove the distractions around {topic}, one principle separates winners from everyone else: consistent structured execution.",
         "close up spotlight on precision matte black watch and notebook on dark stone"),
        ("How to Apply Today", "Start with one repeatable move every week.",
         f"Do not overcomplicate {topic}. Pick one measurable action, execute it for thirty straight days, and review your real numbers.",
         "minimalist workspace at dawn with warm golden rim light through window"),
        ("The Long-Term Payoff", "Quiet discipline builds unfair leverage over time.",
         "At first it feels invisible, then consistency compounds faster than raw talent ever will. Follow for more breakdowns.",
         "wide architectural skyline overlooking city at sunrise, calm powerful light"),
    ]
    while len(slides) < 5:
        hl, sub, narr, vp = extras[len(slides) % len(extras)]
        slides.append({"visual_prompt": vp, "headline": hl, "subline": sub, "narration": narr})
    slides = slides[:10]

    cap = str(plan.get("caption", "")).strip() or (
        f"{slides[0]['headline']}\n\nWatch all {len(slides)} slides for the full breakdown on {topic}.\n\n"
        "Which point hit hardest for you? Drop it below.\n\n#Entrepreneur #GrowthMindset #Execution"
    )
    return {"vibe": vibe, "voice": voice, "speed": speed, "caption": cap, "slides": slides}

def auto_plan_topic(topic, api_key=""):
    print(f"[ARCHITECT] Auto-planning full topic: '{topic}'", flush=True)
    plan = None
    if api_key:
        try:
            plan = plan_gemini(topic, api_key)
        except Exception as e:
            print(f"[WARN] Gemini planner skipped ({e}), using local Qwen...", flush=True)
    if plan is None:
        try:
            plan = plan_qwen(topic)
        except Exception as e:
            print(f"[WARN] Local Qwen fallback ({e})", flush=True)
            plan = {"slides": [{"headline": topic[:65], "subline": "The full breakdown most people miss.",
                                "narration": f"Let us break down {topic} step by step so you can apply it today.",
                                "visual_prompt": f"cinematic dark establishing shot symbolizing {topic}"}]}
    res = sanitize(plan, topic)
    print(f"[ARCHITECT] Decided: {len(res['slides'])} slides | vibe={res['vibe']} | voice={res['voice']}", flush=True)
    return res
