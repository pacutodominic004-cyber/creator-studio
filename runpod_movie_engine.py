#!/usr/bin/env python3
"""RunPod GPU Movie Engine (Wan 2.2 TI2V-5B + LTX-2.5 AV) for runpod_worker.py.

Called by scripts/runpod_worker.py when --mode movie is active.
- Reads movie_job.json from gdrive:Studio/movies/<slug>/ (or --job-json path)
- Skips clips already uploaded to 04_clips_raw/ (resume-safe across timeouts)
- Renders wan22_i2v via Wan-AI/Wan2.2-TI2V-5B-Diffusers (ungated, Apache 2.0)
- Renders ltx25_av via Lightricks/LTX-2.5-Diffusers (gated; uses HF_TOKEN)
- Uploads each finished <shot_id>.mp4 immediately via additive rclone copyto
"""

from __future__ import annotations

import gc
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

WAN22_DEFAULT_MODEL = os.environ.get("WAN22_MODEL_ID", "Wan-AI/Wan2.2-TI2V-5B-Diffusers")
LTX25_DEFAULT_MODEL = os.environ.get("LTX25_MODEL_ID", "Lightricks/LTX-2.5-Diffusers")

DEFAULT_NEG_PROMPT = (
    "blurry, distorted face, deformed eyes, extra fingers, text, watermark, logo, "
    "jitter, flicker, low quality, plastic skin, cartoon, overexposed"
)


def log(msg: str) -> None:
    print(f"[movie_engine] {msg}", flush=True)


def run_cmd(cmd: list[str], check: bool = True, capture: bool = False) -> subprocess.CompletedProcess[str]:
    res = subprocess.run(
        cmd,
        check=False,
        text=True,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None,
    )
    if check and res.returncode != 0:
        err = res.stderr.strip() if capture and res.stderr else f"exit code {res.returncode}"
        raise RuntimeError(f"Command failed: {' '.join(cmd)}\n{err}")
    return res


def clear_vram() -> None:
    gc.collect()
    try:
        import torch
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            torch.cuda.ipc_collect()
    except Exception:
        pass


def get_vram_gb() -> float:
    try:
        import torch
        if torch.cuda.is_available():
            return torch.cuda.get_device_properties(0).total_memory / (1024 ** 3)
    except Exception:
        pass
    return 0.0


def ensure_video_deps(need_ltx: bool) -> None:
    """Install/upgrade diffusers from main (required for Wan 2.2 & LTX-2.5) plus video codecs."""
    pkgs = [
        "git+https://github.com/huggingface/diffusers.git",
        "transformers>=4.49.0",
        "accelerate>=1.2.0",
        "safetensors",
        "sentencepiece",
        "ftfy",
        "imageio[ffmpeg]",
        "av",
        "einops",
    ]
    if need_ltx:
        pkgs.append("huggingface_hub>=0.27.0")
    log(f"Installing/updating video inference dependencies (need_ltx={need_ltx})...")
    run_cmd([sys.executable, "-m", "pip", "install", "-q", "--upgrade", *pkgs])


def rclone_list_names(remote_dir: str) -> set[str]:
    res = run_cmd(["rclone", "lsf", "--files-only", remote_dir], check=False, capture=True)
    if res.returncode != 0:
        return set()
    return {line.strip() for line in res.stdout.splitlines() if line.strip()}


def rclone_copyto(src: str, dst: str) -> None:
    run_cmd(["rclone", "copyto", src, dst, "--retries", "5", "--low-level-retries", "8"])


def align_dim(val: int, mult: int) -> int:
    return max(mult, (int(val) // mult) * mult)


def align_frames(n: int, mod: int) -> int:
    n = max(1, int(n))
    return ((n - 1 + (mod - 1)) // mod) * mod + 1


def load_keyframe(shot: dict[str, Any], drive_root: str, keyframe_dir: Path, width: int, height: int):
    """Fetch optional locked keyframe PNG from Drive and resize cleanly to target dims."""
    from PIL import Image, ImageOps

    sid = shot["shot_id"]
    kf_rel = shot.get("keyframe") or f"03_keyframes/{sid}.png"
    local_kf = keyframe_dir / f"{sid}.png"
    if not local_kf.exists():
        res = run_cmd(
            ["rclone", "copyto", f"{drive_root}/{kf_rel}", str(local_kf)],
            check=False,
            capture=True,
        )
        if res.returncode != 0 or not local_kf.exists():
            return None

    img = Image.open(local_kf).convert("RGB")
    return ImageOps.fit(img, (width, height), method=Image.Resampling.LANCZOS)


def render_wan22_shots(
    shots: list[dict[str, Any]],
    job: dict[str, Any],
    drive_root: str,
    work_dir: Path,
    reporter: Any,
    done_remote: set[str],
) -> list[str]:
    import torch
    from diffusers import AutoencoderKLWan, WanImageToVideoPipeline, WanPipeline
    from diffusers.utils import export_to_video

    res_cfg = job.get("resolution", {})
    width = align_dim(int(res_cfg.get("width", 544)), 16)
    height = align_dim(int(res_cfg.get("height", 960)), 16)
    fps = int(job.get("fps", 24))
    model_id = job.get("wan22_model_id", WAN22_DEFAULT_MODEL)
    cache_dir = str(work_dir / "hf_cache")
    kf_dir = work_dir / "03_keyframes"
    out_dir = work_dir / "04_clips_raw"
    kf_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Split shots into I2V (keyframe present) vs T2V fallback so we load each pipeline cleanly
    pending: list[tuple[dict[str, Any], Any]] = []
    for s in shots:
        fname = f"{s['shot_id']}.mp4"
        if fname in done_remote:
            log(f"[SKIP] {s['shot_id']} already uploaded to {drive_root}/04_clips_raw/{fname}")
            continue
        kf = load_keyframe(s, drive_root, kf_dir, width, height)
        pending.append((s, kf))

    if not pending:
        return []

    i2v_items = [(s, kf) for s, kf in pending if kf is not None]
    t2v_items = [(s, kf) for s, kf in pending if kf is None]
    uploaded: list[str] = []
    vram_gb = get_vram_gb()

    def _configure_pipe(pipe):
        if hasattr(pipe, "vae"):
            if hasattr(pipe.vae, "enable_tiling"):
                pipe.vae.enable_tiling()
            if hasattr(pipe.vae, "enable_slicing"):
                pipe.vae.enable_slicing()
        if vram_gb < 45:
            pipe.enable_model_cpu_offload()
        else:
            pipe.to("cuda")
        return pipe

    for mode_label, items, pipe_cls in (
        ("wan22_i2v", i2v_items, WanImageToVideoPipeline),
        ("wan22_t2v", t2v_items, WanPipeline),
    ):
        if not items:
            continue
        reporter.update("rendering", f"Loading {model_id} ({mode_label}) for {len(items)} shot(s)")
        log(f"Loading {pipe_cls.__name__} from {model_id} (VRAM={vram_gb:.1f}GB)")
        vae = AutoencoderKLWan.from_pretrained(
            model_id, subfolder="vae", torch_dtype=torch.float32, cache_dir=cache_dir
        )
        pipe = pipe_cls.from_pretrained(
            model_id, vae=vae, torch_dtype=torch.bfloat16, cache_dir=cache_dir
        )
        pipe = _configure_pipe(pipe)

        for idx, (shot, kf_img) in enumerate(items, 1):
            sid = shot["shot_id"]
            n_frames = align_frames(int(shot.get("target_frames", fps * 4 + 1)), 4)
            seed = int(shot.get("seed", 42 + idx))
            steps = int(shot.get("steps", 30))
            guidance = float(shot.get("guidance_scale", 5.0))
            prompt = shot.get("motion_prompt") or shot.get("img_prompt") or "cinematic natural motion"
            if shot.get("img_prompt") and shot.get("motion_prompt"):
                prompt = f"{shot['motion_prompt']}. {shot['img_prompt']}"
            neg = shot.get("negative_prompt") or DEFAULT_NEG_PROMPT

            reporter.update("rendering", f"[{mode_label}] Shot {sid} ({idx}/{len(items)}) {width}x{height} x {n_frames}f")
            log(f"Rendering {sid} ({mode_label}) | {width}x{height} | {n_frames}f @ {fps}fps | seed={seed}")

            gen = torch.Generator(device="cuda").manual_seed(seed)
            kwargs: dict[str, Any] = {
                "prompt": prompt,
                "negative_prompt": neg,
                "height": height,
                "width": width,
                "num_frames": n_frames,
                "num_inference_steps": steps,
                "guidance_scale": guidance,
                "generator": gen,
            }
            if kf_img is not None:
                kwargs["image"] = kf_img

            out = pipe(**kwargs)
            frames = out.frames[0]
            out_mp4 = out_dir / f"{sid}.mp4"
            export_to_video(frames, str(out_mp4), fps=fps)

            remote_dst = f"{drive_root}/04_clips_raw/{sid}.mp4"
            rclone_copyto(str(out_mp4), remote_dst)
            uploaded.append(f"04_clips_raw/{sid}.mp4")
            log(f"[UPLOADED] {remote_dst}")
            clear_vram()

        del pipe, vae
        clear_vram()

    return uploaded


def render_ltx25_shots(
    shots: list[dict[str, Any]],
    job: dict[str, Any],
    drive_root: str,
    work_dir: Path,
    reporter: Any,
    done_remote: set[str],
) -> list[str]:
    import torch
    from diffusers import LTX2ImageToVideoPipeline, LTX2Pipeline
    from diffusers.pipelines.ltx2.utils import DEFAULT_NEGATIVE_PROMPT, DISTILLED_SIGMA_VALUES
    from diffusers.utils import encode_video

    hf_token = os.environ.get("HF_TOKEN") or os.environ.get("HUGGING_FACE_HUB_TOKEN")
    if not hf_token:
        raise RuntimeError(
            "HF_TOKEN is required for gated Lightricks/LTX-2.5-Diffusers. "
            "Accept the license on Hugging Face and export HF_TOKEN (or switch shots to wan22_i2v)."
        )

    res_cfg = job.get("resolution", {})
    width = align_dim(int(res_cfg.get("width", 544)), 32)
    height = align_dim(int(res_cfg.get("height", 960)), 32)
    fps = int(job.get("fps", 24))
    model_id = job.get("ltx25_model_id", LTX25_DEFAULT_MODEL)
    cache_dir = str(work_dir / "hf_cache")
    kf_dir = work_dir / "03_keyframes"
    out_dir = work_dir / "04_clips_raw"
    kf_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    pending: list[tuple[dict[str, Any], Any]] = []
    for s in shots:
        fname = f"{s['shot_id']}.mp4"
        if fname in done_remote:
            log(f"[SKIP] {s['shot_id']} already uploaded to {drive_root}/04_clips_raw/{fname}")
            continue
        kf = load_keyframe(s, drive_root, kf_dir, width, height)
        pending.append((s, kf))

    if not pending:
        return []

    i2v_items = [(s, kf) for s, kf in pending if kf is not None]
    t2v_items = [(s, kf) for s, kf in pending if kf is None]
    uploaded: list[str] = []
    vram_gb = get_vram_gb()

    for mode_label, items, pipe_cls in (
        ("ltx25_i2v", i2v_items, LTX2ImageToVideoPipeline),
        ("ltx25_t2v", t2v_items, LTX2Pipeline),
    ):
        if not items:
            continue
        reporter.update("rendering", f"Loading {model_id} ({mode_label}) for {len(items)} shot(s)")
        log(f"Loading {pipe_cls.__name__} from {model_id} (VRAM={vram_gb:.1f}GB)")
        pipe = pipe_cls.from_pretrained(
            model_id,
            torch_dtype=torch.bfloat16,
            cache_dir=cache_dir,
            token=hf_token,
        )
        if vram_gb < 45:
            pipe.enable_sequential_cpu_offload()
        else:
            pipe.enable_model_cpu_offload()

        audio_sr = int(getattr(getattr(pipe, "vocoder", None), "config", None).output_sampling_rate)

        for idx, (shot, kf_img) in enumerate(items, 1):
            sid = shot["shot_id"]
            n_frames = align_frames(int(shot.get("target_frames", 97)), 8)
            seed = int(shot.get("seed", 100 + idx))
            prompt = shot.get("motion_prompt") or shot.get("img_prompt") or "cinematic natural motion"
            if shot.get("img_prompt") and shot.get("motion_prompt"):
                prompt = f"{shot['motion_prompt']}. {shot['img_prompt']}"
            neg = shot.get("negative_prompt") or DEFAULT_NEGATIVE_PROMPT

            reporter.update("rendering", f"[{mode_label}] Shot {sid} ({idx}/{len(items)}) {width}x{height} x {n_frames}f")
            log(f"Rendering {sid} ({mode_label}) | {width}x{height} | {n_frames}f @ {fps}fps | sr={audio_sr} | seed={seed}")

            gen = torch.Generator(device="cuda").manual_seed(seed)
            kwargs: dict[str, Any] = {
                "prompt": prompt,
                "negative_prompt": neg,
                "width": width,
                "height": height,
                "num_frames": n_frames,
                "frame_rate": float(fps),
                "sigmas": DISTILLED_SIGMA_VALUES,
                "guidance_scale": 1.0,
                "audio_guidance_scale": 1.0,
                "stg_scale": 0.0,
                "audio_stg_scale": 0.0,
                "modality_scale": 1.0,
                "audio_modality_scale": 1.0,
                "generator": gen,
                "output_type": "np",
                "return_dict": False,
            }
            if kf_img is not None:
                kwargs["image"] = kf_img

            video, audio = pipe(**kwargs)
            vid_u8 = (video[0] * 255).round().astype("uint8")
            aud_t = audio[0].float().cpu()
            out_mp4 = out_dir / f"{sid}.mp4"
            encode_video(
                vid_u8,
                fps=float(fps),
                audio=aud_t,
                audio_sample_rate=audio_sr,
                output_path=str(out_mp4),
            )

            remote_dst = f"{drive_root}/04_clips_raw/{sid}.mp4"
            rclone_copyto(str(out_mp4), remote_dst)
            uploaded.append(f"04_clips_raw/{sid}.mp4")
            log(f"[UPLOADED] {remote_dst}")
            clear_vram()

        del pipe
        clear_vram()

    return uploaded


def run_movie_engine(job_json_remote: str, reporter: Any, work_root: str) -> None:
    work_dir = Path(work_root) / "movie_job"
    work_dir.mkdir(parents=True, exist_ok=True)
    local_job = work_dir / "movie_job.json"

    reporter.update("downloading", f"Pulling movie manifest: {job_json_remote}")
    rclone_copyto(job_json_remote, str(local_job))
    job = json.loads(local_job.read_text(encoding="utf-8"))

    slug = job["slug"]
    drive_root = job.get("drive_root", f"gdrive:Studio/movies/{slug}").rstrip("/")
    shots = [s for s in job.get("shots", []) if s.get("approved", True)]
    wan_shots = [s for s in shots if s.get("render_tier") == "wan22_i2v"]
    ltx_shots = [s for s in shots if s.get("render_tier") == "ltx25_av"]

    if not wan_shots and not ltx_shots:
        reporter.update("completed", f"No approved wan22_i2v or ltx25_av shots found in {slug}", outputs=[])
        log("Nothing to render on RunPod (no approved wan22_i2v/ltx25_av shots).")
        return

    reporter.update(
        "installing",
        f"Preparing movie engine for '{slug}' ({len(wan_shots)} wan22_i2v, {len(ltx_shots)} ltx25_av)",
    )
    ensure_video_deps(need_ltx=bool(ltx_shots))

    done_remote = rclone_list_names(f"{drive_root}/04_clips_raw")
    log(f"Existing remote clips in {drive_root}/04_clips_raw: {len(done_remote)}")

    outputs: list[str] = []
    if wan_shots:
        outputs.extend(render_wan22_shots(wan_shots, job, drive_root, work_dir, reporter, done_remote))
    if ltx_shots:
        outputs.extend(render_ltx25_shots(ltx_shots, job, drive_root, work_dir, reporter, done_remote))

    reporter.update(
        "completed",
        f"Movie render complete for '{slug}': uploaded {len(outputs)} clip(s) to {drive_root}/04_clips_raw/",
        outputs=outputs,
        extra={"slug": slug, "drive_root": drive_root, "remote_dir": drive_root, "uploaded_count": len(outputs)},
    )
    log(f"=== MOVIE ENGINE COMPLETE | slug={slug} | uploaded={len(outputs)} ===")
