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
import os as _os_tok; _os_tok.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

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


def ensure_video_deps(need_ltx: bool, work_dir: Path) -> None:
    """Install Wan 2.2 / LTX-2.5 deps fast without ever replacing container PyTorch/CUDA."""
    import importlib.metadata
    import re

    constraints_path = work_dir / "torch_constraints.txt"
    c_lines: list[str] = []
    for locked_pkg in ("torch", "torchvision", "torchaudio", "numpy"):
        try:
            ver = importlib.metadata.version(locked_pkg)
            m = re.match(r"^(\d+)\.(\d+)", ver)
            if m:
                maj, minor = int(m.group(1)), int(m.group(2))
                if locked_pkg == "numpy" and maj == 1:
                    c_lines.append("numpy>=1.24.0,<2.0.0")
                else:
                    c_lines.append(f"{locked_pkg}>={maj}.{minor}.0,<{maj}.{minor + 1}.0")
        except importlib.metadata.PackageNotFoundError:
            pass
    constraints_path.write_text("\n".join(c_lines) + "\n", encoding="utf-8")
    log(f"Locked container runtime constraints: {', '.join(c_lines) or '(none)'}")

    pkgs = [
        "diffusers==0.36.0",
        "transformers==4.51.3",
        "accelerate>=1.2.0,<1.16.0",
        "huggingface_hub>=0.34.0,<1.0.0",
        "hf_transfer",
        "safetensors",
        "sentencepiece",
        "ftfy",
        "imageio",
        "imageio-ffmpeg",
        "av",
        "einops",
    ]
    if need_ltx:
        pkgs[0] = "git+https://github.com/huggingface/diffusers.git"

    log(f"Installing video inference wheels (need_ltx={need_ltx}, PyTorch locked)...")
    run_cmd([
        sys.executable, "-m", "pip", "install", "-q", "--no-cache-dir",
        "-c", str(constraints_path),
        *pkgs,
    ])

    os.environ["HF_HOME"] = str(work_dir / "hf_cache")
    os.environ["HF_HUB_ENABLE_HF_TRANSFER"] = "1"

    # Fast pre-flight verification before downloading multi-GB model weights
    import importlib, importlib.util
    if importlib.util.find_spec("torchvision") is not None:
        if subprocess.run([sys.executable, "-c", "import torch, torchvision; _ = torch.ops.torchvision.nms"], capture_output=True).returncode != 0:
            log("Broken torchvision ABI detected; removing torchvision for clean Wan 2.2 load...")
            subprocess.run([sys.executable, "-m", "pip", "uninstall", "-y", "torchvision"], check=False)
            importlib.invalidate_caches()
    import torch
    import diffusers
    if not torch.cuda.is_available():
        raise RuntimeError(f"CUDA unavailable after pip install (torch={torch.__version__})")
    from diffusers import AutoencoderKLWan, WanImageToVideoPipeline  # noqa: F401
    log(
        f"Pre-flight OK | torch={torch.__version__} | diffusers={diffusers.__version__} | "
        f"GPU={torch.cuda.get_device_name(0)} ({get_vram_gb():.1f}GB)"
    )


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



def _frames_to_uint8(frames):
    """Convert Diffusers float32/PIL frames to compact uint8 RGB arrays (cuts RAM 4x)."""
    import numpy as np
    from PIL import Image

    arr_list = []
    for f in frames:
        if isinstance(f, Image.Image):
            a = np.asarray(f.convert("RGB"), dtype=np.uint8)
        else:
            a = np.asarray(f)
            if a.dtype != np.uint8:
                a = np.clip(a * 255.0 if float(a.max()) <= 1.05 else a, 0, 255).astype(np.uint8)
        if a.ndim == 3 and a.shape[2] == 4:
            a = a[:, :, :3]
        arr_list.append(np.ascontiguousarray(a))
    return arr_list


def _sanity_check_frame0(sid: str, kf_img, frame0_u8) -> None:
    """Gate 1 (Post-GPU): Abort immediately if Wan 2.2 / VAE inverts or wraps colors."""
    import numpy as np

    g = frame0_u8.astype(np.float32)
    gr, gg, gb = float(g[:, :, 0].mean()), float(g[:, :, 1].mean()), float(g[:, :, 2].mean())
    g_mean = (gr + gg + gb) / 3.0
    g_yel = float(((g[:, :, 0] > 215) & (g[:, :, 1] > 195) & (g[:, :, 2] < 65)).mean() * 100.0)

    if kf_img is None:
        log(f"[SANITY GPU] {sid} | T2V GenF0=({gr:.1f},{gg:.1f},{gb:.1f}) | YelWrap={g_yel:.2f}%")
        return

    k = np.asarray(kf_img.convert("RGB"), dtype=np.float32)
    kr, kg, kb = float(k[:, :, 0].mean()), float(k[:, :, 1].mean()), float(k[:, :, 2].mean())
    k_mean = (kr + kg + kb) / 3.0
    k_yel = float(((k[:, :, 0] > 215) & (k[:, :, 1] > 195) & (k[:, :, 2] < 65)).mean() * 100.0)
    log(
        f"[SANITY GPU] {sid} | KF=({kr:.1f},{kg:.1f},{kb:.1f}) | "
        f"GenF0=({gr:.1f},{gg:.1f},{gb:.1f}) | YelWrap={g_yel:.2f}%"
    )
    if (k_mean < 110.0 and g_mean > 145.0 and abs((k_mean + g_mean) - 255.0) < 35.0):
        raise RuntimeError(f"[SANITY ABORT] {sid} color inversion detected! KF={k_mean:.1f}, GenF0={g_mean:.1f}")
    if abs(g_mean - k_mean) > 75.0:
        raise RuntimeError(f"[SANITY ABORT] {sid} extreme brightness drift! KF={k_mean:.1f}, GenF0={g_mean:.1f}")
    if g_yel > 6.0 and k_yel < 1.5:
        raise RuntimeError(f"[SANITY ABORT] {sid} yellow wraparound artifact detected ({g_yel:.1f}%)!")


def _get_ffmpeg_exe() -> str:
    """Locate a working ffmpeg binary (system PATH first, then imageio_ffmpeg's bundled binary)."""
    import shutil as _sh
    exe = _sh.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).is_file():
            return exe
    except Exception:
        pass
    raise FileNotFoundError("No ffmpeg binary found on PATH or via imageio_ffmpeg")


def _verify_encoded_mp4(sid: str, out_mp4: Path, frame0_u8) -> None:
    """Gate 2 (Post-FFmpeg): Verify encoded MP4 Frame 0 matches raw RGB before Drive upload."""
    import numpy as np
    import subprocess as _sp

    h, w = frame0_u8.shape[:2]
    res = _sp.run(
        [
            _get_ffmpeg_exe(), "-nostdin", "-hide_banner", "-loglevel", "error",
            "-i", str(out_mp4), "-vframes", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
        ],
        capture_output=True,
        check=True,
    )
    dec = np.frombuffer(res.stdout, dtype=np.uint8)
    if dec.size != h * w * 3:
        raise RuntimeError(f"[SANITY ABORT] {sid} encoded MP4 frame size mismatch ({dec.size} != {h*w*3})")
    dec_m = float(dec.astype(np.float32).mean())
    raw_m = float(frame0_u8.astype(np.float32).mean())
    log(f"[SANITY MP4] {sid} | RawMean={raw_m:.1f} | MP4Mean={dec_m:.1f}")
    if abs(dec_m - raw_m) > 20.0:
        raise RuntimeError(f"[SANITY ABORT] {sid} FFmpeg altered color/luma ({raw_m:.1f} -> {dec_m:.1f})!")


def _save_hq_mp4(arr_list, out_mp4: Path, native_fps: int, output_fps: int = 0) -> None:
    """Pipe raw RGB frames to FFmpeg at native fps, CRF 14 (High profile), NO minterpolate."""
    import subprocess as _sp

    h, w = arr_list[0].shape[:2]
    cmd = [
        _get_ffmpeg_exe(), "-hide_banner", "-loglevel", "warning", "-y", "-threads", "4",
        "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{w}x{h}", "-r", str(native_fps), "-i", "-",
        "-c:v", "libx264", "-preset", "fast", "-crf", "14",
        "-profile:v", "high", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        str(out_mp4),
    ]
    proc = _sp.Popen(cmd, stdin=_sp.PIPE)
    assert proc.stdin is not None
    for a in arr_list:
        proc.stdin.write(a.tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError(f"FFmpeg HQ encode failed for {out_mp4}")


def render_wan22_shots(
    shots: list[dict[str, Any]],
    job: dict[str, Any],
    drive_root: str,
    work_dir: Path,
    reporter: Any,
    done_remote: set[str],
) -> list[str]:
    import re as _re
    import torch
    import torch.nn.functional as _F

    _tm = _re.match(r"^(\d+)\.(\d+)", torch.__version__)
    if _tm and (int(_tm.group(1)), int(_tm.group(2))) < (2, 5):
        _orig_sdpa = _F.scaled_dot_product_attention

        def _compat_sdpa(query, key, value, *args, **kwargs):
            if kwargs.pop("enable_gqa", False) and key.shape[-3] != query.shape[-3]:
                rep = query.shape[-3] // key.shape[-3]
                key = key.repeat_interleave(rep, dim=-3)
                value = value.repeat_interleave(rep, dim=-3)
            return _orig_sdpa(query, key, value, *args, **kwargs)

        _F.scaled_dot_product_attention = _compat_sdpa

    from diffusers import AutoencoderKLWan, WanImageToVideoPipeline, WanPipeline
    from diffusers.utils import export_to_video

    res_cfg = job.get("resolution", {})
    width = align_dim(int(res_cfg.get("width", 704)), 32)
    height = align_dim(int(res_cfg.get("height", 1280)), 32)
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
    import importlib.util
    from concurrent.futures import ThreadPoolExecutor

    output_fps = int(job.get("output_fps", 30))
    if importlib.util.find_spec("hf_transfer") is not None:
        os.environ.setdefault("HF_HUB_ENABLE_HF_TRANSFER", "1")
    # Keep exact float32 VAE math (no cudnn TF32/benchmark overrides)
    bg_pool = ThreadPoolExecutor(max_workers=2)
    bg_futures = []
    uploaded: list[str] = []
    vram_gb = get_vram_gb()

    def _configure_pipe(pipe):
        if vram_gb < 40 and hasattr(pipe, "vae"):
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

            gen = torch.Generator(device="cpu").manual_seed(seed)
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
            frames_u8 = _frames_to_uint8(out.frames[0])
            del out
            clear_vram()

            _sanity_check_frame0(sid, kf_img, frames_u8[0])

            while len(bg_futures) >= 2:
                uploaded.append(bg_futures.pop(0).result())

            out_mp4 = out_dir / f"{sid}.mp4"
            remote_dst = f"{drive_root}/04_clips_raw/{sid}.mp4"

            def _encode_and_upload(_arr_list, _out_mp4, _remote_dst, _sid):
                f0 = _arr_list[0].copy()
                try:
                    _save_hq_mp4(_arr_list, _out_mp4, native_fps=fps)
                except Exception as exc:
                    log(f"[{_sid}] HQ encoder fallback ({exc}); using export_to_video")
                    from PIL import Image as _PILImg; export_to_video([_PILImg.fromarray(a) for a in _arr_list], str(_out_mp4), fps=fps)
                finally:
                    del _arr_list
                _verify_encoded_mp4(_sid, _out_mp4, f0)
                del f0
                rclone_copyto(str(_out_mp4), _remote_dst)
                sz_mb = _out_mp4.stat().st_size / 1048576.0 if _out_mp4.exists() else 0.0
                _out_mp4.unlink(missing_ok=True)
                log(f"[UPLOADED] {_remote_dst} ({sz_mb:.2f} MB @ {fps}fps CRF14 verified)")
                return f"04_clips_raw/{_sid}.mp4"

            if idx == 1:
                # Verify Shot 1 end-to-end synchronously before committing GPU time to Shots 2..N
                uploaded.append(_encode_and_upload(frames_u8, out_mp4, remote_dst, sid))
            else:
                log(f"[{sid}] GPU done -> queued verified CRF 14 encode & Drive upload")
                bg_futures.append(bg_pool.submit(_encode_and_upload, frames_u8, out_mp4, remote_dst, sid))

        del pipe, vae
        clear_vram()

    for fut in bg_futures:
        uploaded.append(fut.result())
    bg_pool.shutdown(wait=True)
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
    width = align_dim(int(res_cfg.get("width", 704)), 32)
    height = align_dim(int(res_cfg.get("height", 1280)), 32)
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

            gen = torch.Generator(device="cpu").manual_seed(seed)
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



WAN22_S2V_DEFAULT_MODEL = os.environ.get("WAN22_S2V_MODEL_ID", "Wan-AI/Wan2.2-S2V-14B")


def write_torch_constraints(work_dir: Path) -> Path:
    import importlib.metadata
    import re

    c_path = work_dir / "torch_constraints.txt"
    lines: list[str] = []
    for pkg in ("torch", "torchvision", "torchaudio", "numpy"):
        try:
            ver = importlib.metadata.version(pkg)
            m = re.match(r"^(\d+)\.(\d+)", ver)
            if m:
                maj, mn = int(m.group(1)), int(m.group(2))
                lines.append(
                    "numpy>=1.24.0,<2.0.0" if (pkg == "numpy" and maj == 1)
                    else f"{pkg}>={maj}.{mn}.0,<{maj}.{mn + 1}.0"
                )
        except importlib.metadata.PackageNotFoundError:
            pass
    c_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return c_path


def render_wan22_s2v_shots(
    shots: list[dict[str, Any]],
    job: dict[str, Any],
    drive_root: str,
    work_dir: Path,
    reporter: Any,
    done_remote: set[str],
) -> list[str]:
    """Render audio-driven talking-character shots via official Wan2.2-S2V-14B."""
    pending = [s for s in shots if f"{s['shot_id']}.mp4" not in done_remote]
    if not pending:
        log("All wan22_s2v shots already uploaded to Drive; skipping.")
        return []

    vram_gb = get_vram_gb()
    if vram_gb < 22:
        raise RuntimeError(f"wan22_s2v requires >=24GB VRAM (recommended A40/L40S 48GB or A100 80GB); detected {vram_gb:.1f}GB")

    repo_dir = work_dir / "Wan2.2"
    ckpt_dir = work_dir / "Wan2.2-S2V-14B"
    kf_dir = work_dir / "03_keyframes"
    aud_dir = work_dir / "02_audio_sox"
    out_dir = work_dir / "04_clips_raw"
    for d in (kf_dir, aud_dir, out_dir):
        d.mkdir(parents=True, exist_ok=True)

    c_path = write_torch_constraints(work_dir)
    os.environ["HF_HOME"] = str(work_dir / "hf_cache")
    os.environ["HF_HUB_ENABLE_HF_TRANSFER"] = "1"
    os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")

    reporter.update("installing", "Setting up official Wan2.2-S2V-14B runtime (PyTorch locked)")
    if not repo_dir.exists():
        run_cmd(["git", "clone", "--depth", "1", "https://github.com/Wan-Video/Wan2.2.git", str(repo_dir)])

    import shutil
    if shutil.which("ffmpeg") is None:
        run_cmd(["bash", "-lc", "DEBIAN_FRONTEND=noninteractive apt-get -qq update && DEBIAN_FRONTEND=noninteractive apt-get -qq install -y ffmpeg"])

    # Guard unused WanAnimate import (requires flash_attn wheel) and add PyTorch SDPA fallback to flash_attention
    init_py = repo_dir / "wan" / "__init__.py"
    if init_py.is_file():
        init_txt = init_py.read_text(encoding="utf-8")
        if "from .animate import WanAnimate" in init_txt and "except Exception:" not in init_txt:
            init_txt = init_txt.replace(
                "from .animate import WanAnimate",
                "try:\n    from .animate import WanAnimate\nexcept Exception:\n    WanAnimate = None",
            )
            init_py.write_text(init_txt, encoding="utf-8")

    attn_py = repo_dir / "wan" / "modules" / "attention.py"
    if attn_py.is_file():
        attn_txt = attn_py.read_text(encoding="utf-8")
        marker = "    half_dtypes = (torch.float16, torch.bfloat16)"
        if marker in attn_txt and "_sdpa_varlen_fallback" not in attn_txt:
            fallback_block = (
                "    if not (FLASH_ATTN_2_AVAILABLE or FLASH_ATTN_3_AVAILABLE):\n"
                "        # _sdpa_varlen_fallback: exact per-sample PyTorch 2.4 Flash/MemEfficient SDPA\n"
                "        out_dtype = q.dtype\n"
                "        if q_scale is not None:\n"
                "            q = q * q_scale\n"
                "        b, lq = q.size(0), q.size(1)\n"
                "        outs = []\n"
                "        for i in range(b):\n"
                "            ql = int(q_lens[i].item()) if q_lens is not None else lq\n"
                "            kl = int(k_lens[i].item()) if k_lens is not None else k.size(1)\n"
                "            qi = q[i:i+1, :ql].transpose(1, 2).to(dtype)\n"
                "            ki = k[i:i+1, :kl].transpose(1, 2).to(dtype)\n"
                "            vi = v[i:i+1, :kl].transpose(1, 2).to(dtype)\n"
                "            oi = torch.nn.functional.scaled_dot_product_attention(\n"
                "                qi, ki, vi, is_causal=causal, dropout_p=dropout_p, scale=softmax_scale\n"
                "            ).transpose(1, 2).contiguous()\n"
                "            if ql < lq:\n"
                "                oi = torch.nn.functional.pad(oi, (0, 0, 0, 0, 0, lq - ql))\n"
                "            outs.append(oi)\n"
                "        return torch.cat(outs, dim=0).to(out_dtype)\n\n"
                + marker
            )
            attn_py.write_text(attn_txt.replace(marker, fallback_block, 1), encoding="utf-8")

    s2v_pkgs = [
        "diffusers==0.36.0",
        "transformers==4.51.3",
        "accelerate>=1.2.0,<1.16.0",
        "huggingface_hub>=0.34.0,<1.0.0",
        "dashscope",
        "hf_transfer",
        "safetensors",
        "sentencepiece",
        "ftfy",
        "easydict",
        "einops",
        "tqdm",
        "scipy",
        "librosa",
        "soundfile",
        "imageio",
        "imageio-ffmpeg",
        "opencv-python-headless",
        "omegaconf",
        "peft",
        "decord",
    ]
    run_cmd([
        sys.executable, "-m", "pip", "install", "-q", "--no-cache-dir",
        "-c", str(c_path),
        *s2v_pkgs,
    ])

    import torch
    if not torch.cuda.is_available():
        raise RuntimeError(f"CUDA unavailable after S2V setup (torch={torch.__version__})")
    # Fast import pre-flight before downloading ~30GB S2V weights
    run_cmd([
        sys.executable, "-c",
        f"import sys; sys.path.insert(0, {str(repo_dir)!r}); import wan; from wan.utils.prompt_extend import DashScopePromptExpander; print('[s2v_preflight] imports OK')",
    ])

    model_id = job.get("wan22_s2v_model_id", WAN22_S2V_DEFAULT_MODEL)
    reporter.update("downloading", f"Downloading {model_id} weights via hf_transfer...")
    from huggingface_hub import snapshot_download
    snapshot_download(repo_id=model_id, local_dir=str(ckpt_dir))

    res_cfg = job.get("resolution", {})
    vertical = int(res_cfg.get("height", 1280)) >= int(res_cfg.get("width", 704))
    # Official Wan2.2 S2V sizes: 704*1024 / 1024*704 needs >45GB VRAM (A100/H100 80GB); 480*832 fits A40/L40S 48GB cleanly
    default_size = (
        ("704*1024" if vertical else "1024*704")
        if vram_gb >= 60
        else ("480*832" if vertical else "832*480")
    )
    size_str = str(job.get("s2v_size") or default_size)
    uploaded: list[str] = []

    for idx, shot in enumerate(pending, 1):
        sid = shot["shot_id"]
        kf_rel = shot.get("keyframe") or f"03_keyframes/{sid}.png"
        aud_rel = shot.get("audio_polished") or f"02_audio_sox/{sid}_polished.wav"
        local_kf = kf_dir / f"{sid}.png"
        local_aud = aud_dir / f"{sid}_polished.wav"
        out_mp4 = out_dir / f"{sid}.mp4"

        rclone_copyto(f"{drive_root}/{kf_rel}", str(local_kf))
        rclone_copyto(f"{drive_root}/{aud_rel}", str(local_aud))

        prompt = (shot.get("motion_prompt") or shot.get("img_prompt") or "Natural candid speech and subtle head movement").strip()
        if shot.get("img_prompt") and shot.get("motion_prompt"):
            prompt = f"{shot['motion_prompt']}. {shot['img_prompt']}"
        seed = int(shot.get("seed", 1000 + idx))
        shot_size = str(shot.get("s2v_size") or size_str)
        shot_steps = int(shot.get("s2v_steps") or job.get("s2v_steps") or 28)

        reporter.update(
            "rendering",
            f"[wan22_s2v] Shot {sid} ({idx}/{len(pending)}) size={shot_size} steps={shot_steps} VRAM={vram_gb:.0f}GB",
        )
        log(f"Rendering talking shot {sid} via Wan2.2-S2V-14B | size={shot_size} | steps={shot_steps} | seed={seed}")

        cmd = [
            sys.executable,
            str(repo_dir / "generate.py"),
            "--task", "s2v-14B",
            "--size", shot_size,
            "--sample_steps", str(shot_steps),
            "--ckpt_dir", str(ckpt_dir),
            "--offload_model", "True",
            "--convert_model_dtype",
            "--t5_cpu",
            "--prompt", prompt,
            "--image", str(local_kf),
            "--audio", str(local_aud),
            "--base_seed", str(seed),
            "--save_file", str(out_mp4),
        ]
        run_cmd(cmd)
        if not out_mp4.is_file() or out_mp4.stat().st_size == 0:
            raise RuntimeError(f"Wan2.2-S2V-14B did not produce output video: {out_mp4}")

        remote_dst = f"{drive_root}/04_clips_raw/{sid}.mp4"
        rclone_copyto(str(out_mp4), remote_dst)
        uploaded.append(f"04_clips_raw/{sid}.mp4")
        log(f"[UPLOADED] {remote_dst}")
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
    s2v_shots = [s for s in shots if s.get("render_tier") == "wan22_s2v"]
    wan_shots = [s for s in shots if s.get("render_tier") == "wan22_i2v"]
    ltx_shots = [s for s in shots if s.get("render_tier") == "ltx25_av"]

    if not s2v_shots and not wan_shots and not ltx_shots:
        reporter.update("completed", f"No approved wan22_s2v/wan22_i2v/ltx25_av shots in {slug}", outputs=[])
        log("Nothing to render on RunPod.")
        return

    done_remote = rclone_list_names(f"{drive_root}/04_clips_raw")
    log(f"Existing remote clips in {drive_root}/04_clips_raw: {len(done_remote)}")

    outputs: list[str] = []
    if s2v_shots:
        outputs.extend(render_wan22_s2v_shots(s2v_shots, job, drive_root, work_dir, reporter, done_remote))
    if wan_shots or ltx_shots:
        reporter.update(
            "installing",
            f"Preparing video engine for '{slug}' ({len(wan_shots)} wan22_i2v, {len(ltx_shots)} ltx25_av)",
        )
        ensure_video_deps(need_ltx=bool(ltx_shots), work_dir=work_dir)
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
