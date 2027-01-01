#!/usr/bin/env python3
"""Bridge movie_job.json -> rimg keyframe job JSON + SoX-synced Montserrat-Bold ASS subtitles.

Obeys ~/studio/GEMINI.md:
- All outputs stay inside ~/studio/tmp/movie_work/<slug>/
- Standard library only (zero pip installs)
- Matches runpod_worker.py expand_image_tasks() and movie_assemble.sh --ass verbatim
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

STUDIO_ROOT = Path(os.environ.get("STUDIO_HOME", Path.home() / "studio")).resolve()
WORK_ROOT = STUDIO_ROOT / "tmp" / "movie_work"

DEFAULT_MODEL = "Tongyi-MAI/Z-Image-Turbo"
DEFAULT_NEG_PROMPT = (
    "text, words, letters, watermark, logo, signature, neon glow, sci-fi energy rings, "
    "laser beams, magic glow, fantasy sky, cartoon, anime, 3d render, plastic skin, "
    "wax skin, deformed eyes, asymmetrical pupils, cross-eyed, extra fingers, blurry, low quality"
)


def fmt_ass_time(sec: float) -> str:
    sec = max(0.0, float(sec))
    cs_total = int(round(sec * 100))
    cs = cs_total % 100
    s_total = cs_total // 100
    s = s_total % 60
    m_total = s_total // 60
    m = m_total % 60
    h = m_total // 60
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def esc_ass(text: str) -> str:
    return text.replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}").strip()


def wrap_two_lines(words: list[str], max_chars: int) -> str:
    """Wrap words cleanly into at most 2 balanced lines for cinema readability."""
    joined = " ".join(words)
    if len(joined) <= max_chars or len(words) <= 2:
        return joined
    best_split = len(words) // 2
    best_diff = 10**9
    for i in range(1, len(words)):
        l1 = " ".join(words[:i])
        l2 = " ".join(words[i:])
        diff = abs(len(l1) - len(l2))
        if diff < best_diff:
            best_diff = diff
            best_split = i
    return " ".join(words[:best_split]) + r"\N" + " ".join(words[best_split:])


def split_dialogue_beats(text: str, start_sec: float, end_sec: float, max_words_per_card: int = 8) -> list[tuple[float, float, str]]:
    """Split a shot's dialogue proportionally across timed caption cards so text never crowds."""
    words = text.strip().split()
    if not words:
        return []
    # Leave small breathing margins matching movie_sox.py's 50ms head / 150ms tail pad
    t0 = start_sec + 0.04
    t1 = max(t0 + 0.4, end_sec - 0.12)
    span = t1 - t0

    if len(words) <= max_words_per_card:
        return [(t0, t1, wrap_two_lines(words, max_chars=24))]

    # Split into balanced chunks (2 or 3 cards for longer lines)
    n_chunks = (len(words) + max_words_per_card - 1) // max_words_per_card
    chunks: list[list[str]] = []
    base = len(words) // n_chunks
    rem = len(words) % n_chunks
    pos = 0
    for idx in range(n_chunks):
        size = base + (1 if idx < rem else 0)
        chunks.append(words[pos : pos + size])
        pos += size

    weights = [max(1, sum(len(w) for w in ch)) for ch in chunks]
    total_w = sum(weights)
    cards: list[tuple[float, float, str]] = []
    cur = t0
    for idx, (ch, w) in enumerate(zip(chunks, weights)):
        nxt = t1 if idx == len(chunks) - 1 else cur + span * (w / total_w)
        cards.append((cur, nxt, wrap_two_lines(ch, max_chars=24)))
        cur = nxt
    return cards


def build_img_job(job: dict[str, Any], args: argparse.Namespace) -> dict[str, Any]:
    slug = job["slug"]
    drive_root = (job.get("drive_root") or f"gdrive:Studio/movies/{slug}").rstrip("/")
    res = job.get("resolution", {})
    rw = int(res.get("width", 544))
    rh = int(res.get("height", 960))

    # Render SDXL keyframes at sharp native ~1MP resolution (clean for still_push 1080p & Wan 2.2 I2V)
    if args.width and args.height:
        sdxl_w, sdxl_h = args.width, args.height
    elif rh >= rw:
        sdxl_w, sdxl_h = 768, 1344
    else:
        sdxl_w, sdxl_h = 1344, 768

    tasks: list[dict[str, Any]] = []
    kf_dir = WORK_ROOT / slug / "03_keyframes"
    for idx, shot in enumerate(job.get("shots", []), 1):
        if not shot.get("approved", True):
            continue
        prompt = (shot.get("img_prompt") or "").strip()
        if not prompt:
            continue
        sid = shot["shot_id"]
        fname = Path(shot.get("keyframe") or f"03_keyframes/{sid}.png").name
        if args.skip_existing and (kf_dir / fname).is_file():
            continue
        tasks.append(
            {
                "prompt": prompt,
                "negative_prompt": shot.get("negative_prompt") or DEFAULT_NEG_PROMPT,
                "width": sdxl_w,
                "height": sdxl_h,
                "steps": args.steps,
                "guidance_scale": args.cfg,
                "seed": shot.get("seed", 410800 + idx),
                "filename": fname,
            }
        )

    if not tasks:
        raise ValueError("No approved shots with img_prompt found (or all skipped via --skip-existing).")

    return {
        "slug": f"{slug}_keyframes",
        "model": args.model,
        "output_dir": f"{drive_root}/03_keyframes",
        "aspect": "9:16" if sdxl_h >= sdxl_w else "16:9",
        "width": sdxl_w,
        "height": sdxl_h,
        "steps": args.steps,
        "guidance_scale": args.cfg,
        "negative_prompt": DEFAULT_NEG_PROMPT,
        "format": "png",
        "jobs": tasks,
    }


def build_ass_subtitles(job: dict[str, Any], handle: str = "") -> str:
    res = job.get("resolution", {})
    rw = int(res.get("width", 544))
    rh = int(res.get("height", 960))
    vertical = rh >= rw
    play_x, play_y = (1080, 1920) if vertical else (1920, 1080)
    font_size = 58 if vertical else 52
    margin_v = 320 if vertical else 95
    margin_lr = 70 if vertical else 110

    header = [
        "[Script Info]",
        f"Title: {job.get('title') or job['slug']}",
        "ScriptType: v4.00+",
        f"PlayResX: {play_x}",
        f"PlayResY: {play_y}",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Cinema,Montserrat,{font_size},&H00F4F4F4,&H00E6C27A,&H000C0E12,&H88000000,"
        f"1,0,0,0,100,100,0.6,0,1,3.5,2.0,2,{margin_lr},{margin_lr},{margin_v},1",
        "Style: BrandTag,Montserrat,30,&H00000000,&H00000000,&H00F2F2F2,&H00000000,"
        "1,0,0,0,100,100,0.4,0,1,2.0,0.0,9,40,44,44,1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    events: list[str] = []
    total_dur = float(job.get("total_duration_sec") or 0.0)

    if handle.strip() and total_dur > 0:
        events.append(
            f"Dialogue: 2,{fmt_ass_time(0.0)},{fmt_ass_time(total_dur)},BrandTag,,0,0,0,,{esc_ass(handle)}"
        )

    for shot in job.get("shots", []):
        if not shot.get("approved", True):
            continue
        text = (shot.get("dialogue_text") or "").strip()
        if not text:
            continue
        start_s = float(shot.get("start_sec", 0.0))
        end_s = float(shot.get("end_sec", start_s + float(shot.get("audio_sec", 3.5))))
        for c_start, c_end, card_txt in split_dialogue_beats(esc_ass(text), start_s, end_s):
            events.append(
                f"Dialogue: 1,{fmt_ass_time(c_start)},{fmt_ass_time(c_end)},Cinema,,0,0,0,,"
                f"{{\\fad(120,120)}}{card_txt}"
            )

    return "\n".join(header + events) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="Build rimg keyframe manifest and cinema ASS captions from movie_job.json")
    ap.add_argument("job_json", help="Path to movie_job.json (e.g. ~/studio/tmp/pilot_01.json)")
    ap.add_argument("--model", default=DEFAULT_MODEL, help=f"SDXL model ID (default: {DEFAULT_MODEL})")
    ap.add_argument("--steps", type=int, default=9, help="Inference steps (default: 9 for Z-Image-Turbo)")
    ap.add_argument("--cfg", type=float, default=0.0, help="Guidance scale (default: 0.0 for Z-Image-Turbo)")
    ap.add_argument("--width", type=int, default=0, help="Override keyframe width")
    ap.add_argument("--height", type=int, default=0, help="Override keyframe height")
    ap.add_argument("--skip-existing", action="store_true", help="Omit shots whose PNG already exists in 03_keyframes/")
    ap.add_argument("--handle", default="", help="Optional persistent top-right tag (e.g. @dominic_pacuto)")
    args = ap.parse_args()

    job_path = Path(args.job_json).expanduser().resolve()
    if not job_path.is_file():
        print(f"ERROR: Not found: {job_path}", file=sys.stderr)
        return 1

    job = json.loads(job_path.read_text(encoding="utf-8"))
    slug = job["slug"]
    work_dir = WORK_ROOT / slug
    (work_dir / "06_exports").mkdir(parents=True, exist_ok=True)

    img_job = build_img_job(job, args)
    img_job_path = work_dir / f"{slug}_img_job.json"
    img_job_path.write_text(json.dumps(img_job, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    ass_text = build_ass_subtitles(job, handle=args.handle)
    ass_path = work_dir / "06_exports" / f"{slug}.ass"
    ass_path.write_text(ass_text, encoding="utf-8")

    print("=== MOVIE ASSET BRIDGE READY ===")
    print(f"Keyframe Job : {img_job_path} ({len(img_job['jobs'])} shots @ {img_job['width']}x{img_job['height']})")
    print(f"Drive Target : {img_job['output_dir']}")
    print(f"ASS Captions : {ass_path}")
    print("\nNext Commands:")
    print(f"  1. Dry-run keyframes : rimg --dry-run {img_job_path}")
    print(f"  2. Render keyframes  : rimg {img_job_path} --max-mins 15")
    print(f"  3. Build $0 animatic : massemble {job_path} --pull --ass {ass_path}")
    print(f"  4. Render Wan 2.2    : rmovie {job_path} --gpu \"NVIDIA GeForce RTX 4090\" --max-mins 25")
    print(f"  5. Final Cinema Cut  : massemble {job_path} --pull --ass {ass_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
