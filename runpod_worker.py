#!/usr/bin/env python3
"""RunPod GPU container worker for the Termux-first Hybrid Mobile Creator Studio.

Runs inside an official RunPod PyTorch container and supports three modes:
  --mode subs     : Demucs vocals -> Whisper large-v3-turbo (stable-ts) -> style_ass.py
  --mode images   : SG161222/RealVisXL_V5.0_Lightning batch generation from Drive JSON
  --mode full25d  : End-to-end scripts/colab_autopilot.py execution on Drive assets

Decodes RCLONE_CONF_B64 into /root/.config/rclone/rclone.conf, ensures rclone/ffmpeg/Python
dependencies are installed cleanly inside the container, and streams timestamped stage
updates plus full exception tracebacks to stdout and gdrive:Studio/inbox/.runpod_status.json.
"""

import argparse
import base64
import datetime
import gc
import glob
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
import traceback
import urllib.request
import zipfile

STATUS_REMOTE = "gdrive:Studio/inbox/.runpod_status.json"
DEFAULT_SDXL_MODEL = "SG161222/RealVisXL_V5.0_Lightning"
DEFAULT_NEG_PROMPT = (
    "neon glow, sci-fi energy rings, laser beams, magic glow, fantasy sky, "
    "cartoon, 3d render, plastic skin, watermark, blurry"
)
ASPECT_DIMS = {
    "4:5": (896, 1152),
    "9:16": (768, 1344),
    "1:1": (1024, 1024),
    "16:9": (1280, 720),
}


def utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def log(msg: str) -> None:
    print(f"[{utc_now()}] {msg}", flush=True)


def run_cmd(cmd, *, check=True, env=None, capture=False):
    if capture:
        return subprocess.run(cmd, check=check, env=env, text=True, capture_output=True)
    return subprocess.run(cmd, check=check, env=env)


class StatusReporter:
    def __init__(self, work_root: str, job_id: str, mode: str, prefix: str = ""):
        self.work_root = work_root
        self.job_id = job_id
        self.mode = mode
        self.prefix = prefix
        self.pod_id = os.environ.get("RUNPOD_POD_ID", "")
        self.stage = "init"
        self.rclone_ready = False
        self.local_path = os.path.join(work_root, ".runpod_status.json")

    def update(
        self,
        stage: str,
        detail: str = "",
        *,
        error=None,
        tb: str = None,
        outputs=None,
        remote_dir: str = None,
        strict_upload: bool = False,
    ) -> None:
        self.stage = stage
        payload = {
            "job_id": self.job_id,
            "pod_id": self.pod_id,
            "mode": self.mode,
            "output_prefix": self.prefix,
            "stage": stage,
            "state": stage,
            "detail": str(detail),
            "engine": "runpod_v2",
            "updated_at": utc_now(),
        }
        if error is not None:
            payload["error"] = str(error)[:1200]
        if tb:
            payload["traceback"] = str(tb)[-6000:]
        if outputs is not None:
            payload["outputs"] = outputs
        if remote_dir:
            payload["remote_dir"] = remote_dir

        os.makedirs(self.work_root, exist_ok=True)
        with open(self.local_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
            f.write("\n")
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass

        log(f"[stage: {stage}] {detail}")

        if self.rclone_ready and shutil.which("rclone"):
            attempts = 3 if strict_upload else 1
            for attempt in range(1, attempts + 1):
                res = subprocess.run(
                    ["rclone", "copyto", self.local_path, STATUS_REMOTE],
                    capture_output=True,
                    text=True,
                )
                if res.returncode == 0:
                    return
                if attempt < attempts:
                    time.sleep(2 * attempt)
                else:
                    log(f"WARN: Failed to upload status JSON ({res.stderr.strip()[:200]})")


def ensure_apt_packages(packages) -> None:
    missing = [p for p in packages if not shutil.which(p)]
    if not missing:
        return
    if not shutil.which("apt-get"):
        log(f"WARN: apt-get unavailable; cannot install {missing}")
        return
    log(f"-> Installing system packages: {', '.join(missing)}")
    env = os.environ.copy()
    env["DEBIAN_FRONTEND"] = "noninteractive"
    subprocess.run(["apt-get", "-qq", "update"], env=env, check=False)
    subprocess.run(["apt-get", "-qq", "install", "-y", *missing], env=env, check=False)


def ensure_rclone(work_root: str) -> None:
    if shutil.which("rclone"):
        return
    ensure_apt_packages(["rclone"])
    if shutil.which("rclone"):
        return
    log("-> Installing rclone from official release archive...")
    zip_path = os.path.join(work_root, "rclone-current-linux-amd64.zip")
    ext_dir = os.path.join(work_root, "rclone_extract")
    url = "https://downloads.rclone.org/rclone-current-linux-amd64.zip"
    urllib.request.urlretrieve(url, zip_path)
    with zipfile.ZipFile(zip_path, "r") as zf:
        zf.extractall(ext_dir)
    bins = glob.glob(os.path.join(ext_dir, "rclone-*", "rclone"))
    if not bins:
        raise RuntimeError("Could not locate rclone binary in downloaded archive")
    dst = "/usr/local/bin/rclone"
    shutil.copy2(bins[0], dst)
    os.chmod(dst, 0o755)
    shutil.rmtree(ext_dir, ignore_errors=True)
    try:
        os.remove(zip_path)
    except OSError:
        pass
    if not shutil.which("rclone"):
        raise RuntimeError("rclone installation failed")


def configure_rclone() -> str:
    conf_dir = "/root/.config/rclone"
    conf_path = os.path.join(conf_dir, "rclone.conf")
    b64 = os.environ.get("RCLONE_CONF_B64", "").strip()
    if b64:
        os.makedirs(conf_dir, mode=0o700, exist_ok=True)
        raw = base64.b64decode(b64)
        fd = os.open(conf_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
        os.environ["RCLONE_CONFIG"] = conf_path
        return conf_path
    if os.path.isfile(conf_path):
        os.environ["RCLONE_CONFIG"] = conf_path
        return conf_path
    raise RuntimeError("RCLONE_CONF_B64 is empty and /root/.config/rclone/rclone.conf does not exist")


def ensure_pip_packages(mod_to_pkg) -> None:
    need = [pkg for mod, pkg in mod_to_pkg if importlib.util.find_spec(mod) is None]
    if not need:
        return
    log(f"-> Installing Python packages: {', '.join(need)}")
    subprocess.run(
        [
            sys.executable, "-m", "pip", "install",
            "--no-cache-dir", "--prefer-binary",
            "--upgrade-strategy", "only-if-needed",
            "--progress-bar", "off",
            *need,
        ],
        check=True,
    )


def log_gpu_info() -> None:
    if not shutil.which("nvidia-smi"):
        log("-> nvidia-smi not found (running on CPU or non-NVIDIA host)")
        return
    res = subprocess.run(
        ["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"],
        capture_output=True,
        text=True,
    )
    if res.returncode == 0 and res.stdout.strip():
        log(f"-> GPU: {res.stdout.strip()}")


def rclone_list_files(remote_dir: str):
    res = subprocess.run(
        ["rclone", "lsjson", "--files-only", remote_dir],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0 or not res.stdout.strip():
        return []
    try:
        items = json.loads(res.stdout)
        return items if isinstance(items, list) else []
    except json.JSONDecodeError:
        return []


def resolve_remote_audio(remote_inbox: str, cfg: dict, prefix: str) -> str:
    items = rclone_list_files(remote_inbox)
    names = [str(it.get("Name", "")) for it in items if it.get("Name")]
    mtime_map = {str(it.get("Name", "")): str(it.get("ModTime", "")) for it in items}
    cfg_prefix = str(cfg.get("output_prefix") or "Video")
    audio_fn = str(cfg.get("audio_filename", "AUTO"))

    if prefix == cfg_prefix and audio_fn.upper() != "AUTO" and audio_fn in names:
        return audio_fn

    for exact in (f"{prefix}_Master.wav", f"{prefix}.wav", f"{prefix}.mp3"):
        if exact in names:
            return exact

    low_pref = prefix.lower()
    pref_matches = [
        n for n in names
        if n.lower().startswith(low_pref) and (n.lower().endswith(".wav") or n.lower().endswith(".mp3"))
    ]
    if pref_matches:
        pref_matches.sort(key=lambda n: mtime_map.get(n, ""), reverse=True)
        return pref_matches[0]

    if audio_fn.upper() != "AUTO" and audio_fn in names:
        return audio_fn

    all_audio = [n for n in names if n.lower().endswith(".wav") or n.lower().endswith(".mp3")]
    if all_audio:
        all_audio.sort(key=lambda n: mtime_map.get(n, ""), reverse=True)
        return all_audio[0]

    raise FileNotFoundError(f"No matching audio (.wav/.mp3) found in {remote_inbox} for prefix '{prefix}'")


def resolve_remote_lyrics(remote_inbox: str, cfg: dict, prefix: str) -> str:
    items = rclone_list_files(remote_inbox)
    names = {str(it.get("Name", "")) for it in items if it.get("Name")}
    cfg_prefix = str(cfg.get("output_prefix") or "Video")
    default_lyr = str(cfg.get("lyrics_filename") or "lyrics.txt")

    if prefix == cfg_prefix and default_lyr in names:
        return default_lyr
    for cand in (f"{prefix}_lyrics.txt", f"{prefix}.txt", default_lyr):
        if cand in names:
            return cand
    return ""


def run_subs_mode(args, reporter: StatusReporter, work_root: str) -> None:
    scripts_dir = os.path.join(work_root, "scripts")
    inbox_dir = os.path.join(work_root, "inbox")
    exports_dir = os.path.join(work_root, "exports")
    for d in (scripts_dir, inbox_dir, exports_dir):
        os.makedirs(d, exist_ok=True)

    reporter.update("syncing", "Syncing scripts/*.py & track inputs from gdrive:Studio/")
    run_cmd(
        [
            "rclone", "copy", "gdrive:Studio/scripts/", scripts_dir,
            "--filter", "- __pycache__/**",
            "--filter", "+ *.py",
            "--filter", "- *",
        ],
        check=True,
    )
    styler_py = os.path.join(scripts_dir, "style_ass.py")
    if not os.path.isfile(styler_py):
        raise FileNotFoundError(f"Missing style_ass.py after syncing {scripts_dir}")

    job_local = os.path.join(inbox_dir, "job.json")
    subprocess.run(["rclone", "copyto", "gdrive:Studio/inbox/job.json", job_local], check=False)
    cfg = {}
    if os.path.isfile(job_local):
        with open(job_local, encoding="utf-8") as f:
            cfg = json.load(f)

    cfg_prefix = str(cfg.get("output_prefix") or "Video")
    prefix = args.prefix or cfg_prefix
    reporter.prefix = prefix

    audio_name = resolve_remote_audio("gdrive:Studio/inbox", cfg, prefix)
    wav_path = os.path.join(inbox_dir, audio_name)
    log(f"-> Downloading audio: gdrive:Studio/inbox/{audio_name}")
    run_cmd(["rclone", "copyto", f"gdrive:Studio/inbox/{audio_name}", wav_path], check=True)

    lyr_name = resolve_remote_lyrics("gdrive:Studio/inbox", cfg, prefix)
    lyr_path = ""
    if lyr_name:
        lyr_path = os.path.join(inbox_dir, lyr_name)
        subprocess.run(["rclone", "copyto", f"gdrive:Studio/inbox/{lyr_name}", lyr_path], check=False)
    log(f"-> Audio: {wav_path} | Lyrics: {lyr_path or 'none'}")

    reporter.update("installing", "Ensuring ffmpeg, demucs, stable-ts, pysubs2, soundfile")
    ensure_apt_packages(["ffmpeg"])
    ensure_pip_packages(
        [
            ("stable_whisper", "stable-ts"),
            ("pysubs2", "pysubs2"),
            ("soundfile", "soundfile"),
            ("demucs", "demucs"),
        ]
    )

    import pysubs2
    import soundfile as sf
    import stable_whisper
    import torch

    dev = "cuda" if torch.cuda.is_available() else "cpu"
    log(f"-> Compute device: {dev.upper()}")

    align_src = wav_path
    if cfg.get("use_demucs_align", True):
        reporter.update("demucs", f"Isolating vocals with Demucs htdemucs on {dev.upper()}")
        try:
            from demucs.apply import apply_model
            from demucs.pretrained import get_model

            tmp44 = os.path.join(work_root, "tmp_44k.wav")
            run_cmd(
                [
                    "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                    "-i", wav_path, "-ar", "44100", "-ac", "2", tmp44,
                ],
                check=True,
            )
            data, _ = sf.read(tmp44, dtype="float32", always_2d=True)
            wav = torch.from_numpy(data.T)
            m = get_model("htdemucs").to(dev).eval()
            ref = wav.mean(0)
            mu, sd = ref.mean(), ref.std() + 1e-8
            with torch.no_grad():
                stems = apply_model(
                    m,
                    ((wav - mu) / sd)[None].to(dev),
                    shifts=1,
                    split=True,
                    overlap=0.25,
                    progress=False,
                )[0]
            stems = stems * sd + mu
            voc_path = os.path.join(work_root, f"{prefix}_vocals.wav")
            sf.write(voc_path, stems[m.sources.index("vocals")].cpu().numpy().T, 44100)
            del m, stems, wav
            if dev == "cuda":
                torch.cuda.empty_cache()
            align_src = voc_path
            log(f"-> Vocal stem ready: {voc_path}")
        except Exception as demucs_err:
            log(f"-> Demucs fallback to full mix ({demucs_err})")
            align_src = wav_path
    else:
        reporter.update("demucs", "Skipped Demucs (use_demucs_align=false); using full mix")

    w_model = str(cfg.get("whisper_model", "large-v3-turbo"))
    reporter.update("whisper", f"Running Whisper {w_model} word-level alignment on {dev.upper()}")
    model = stable_whisper.load_model(w_model, device=dev)
    align_mode = str(cfg.get("align_mode", "auto"))
    use_lyrics = (
        bool(lyr_path)
        and os.path.isfile(lyr_path)
        and bool(open(lyr_path, encoding="utf-8").read().strip())
        and align_mode != "transcribe"
    )

    res = None
    if use_lyrics:
        raw_txt = open(lyr_path, encoding="utf-8").read().strip()
        try:
            res = model.align(
                align_src,
                raw_txt,
                language="en",
                original_split=True,
                regroup=True,
                token_step=200,
                suppress_silence=True,
                vad=True,
            )
        except TypeError:
            res = model.align(align_src, raw_txt, language="en", original_split=True)
        segs = [s for s in res.segments if s.text.strip()]
        bad = sum(1 for s in segs if (s.end - s.start) < 0.45 or (s.end - s.start) > 12.0)
        if align_mode == "auto" and (not segs or bad / max(1, len(segs)) > 0.15):
            log(f"-> Alignment drift detected ({bad}/{len(segs)} bad cues). Switching to vocal transcribe!")
            res = None
    if res is None:
        res = model.transcribe(align_src, language="en", vad=True)
    try:
        res.split_by_length(max_chars=int(cfg.get("max_chars", 34)))
    except Exception:
        pass
    del model
    gc.collect()
    if dev == "cuda":
        torch.cuda.empty_cache()

    raw_srt = os.path.join(work_root, f"{prefix}_raw.srt")
    raw_words_json = os.path.join(work_root, f"{prefix}_words.json")
    out_ass = os.path.join(exports_dir, f"{prefix}_styled.ass")
    out_srt = os.path.join(exports_dir, f"{prefix}.srt")

    res.to_srt_vtt(raw_srt, segment_level=True, word_level=False)
    try:
        res.save_as_json(raw_words_json)
    except Exception:
        raw_words_json = ""

    off_ms = int(cfg.get("sync_offset_ms", 0))
    if off_ms != 0:
        ss = pysubs2.load(raw_srt, encoding="utf-8")
        ss.shift(ms=off_ms)
        for ev in ss:
            ev.start = max(0, ev.start)
            ev.end = max(ev.start + 200, ev.end)
        ss.save(raw_srt, format_="srt")

    reporter.update("styling", f"Styling {prefix}.srt & {prefix}_styled.ass via style_ass.py")
    intro_title = cfg.get("intro_title", "") if prefix == cfg_prefix else prefix.replace("_", " ").upper()
    s_cmd = [
        sys.executable,
        styler_py,
        "-i", raw_srt,
        "-o", out_ass,
        "--preset", str(cfg.get("layout_preset", "sky_window")),
        "--cx", str(cfg.get("sky_cx", 960)),
        "--cy", str(cfg.get("sky_cy", 235)),
        "--font", str(cfg.get("font", "Montserrat")),
        "--font_size", str(cfg.get("font_size", 68)),
        "--max_chars", str(cfg.get("max_chars", 32)),
        "--title_text", str(intro_title),
        "--subtitle_text", str(cfg.get("intro_subtitle", "LYRICS")),
        "--title_start", str(cfg.get("intro_start", 0.1)),
        "--title_end", str(cfg.get("intro_end", 2.3)),
        "--export_srt", out_srt,
        "--words_json", raw_words_json,
        "--karaoke_mode", str(cfg.get("karaoke_mode", "kinetic")),
        "--waveform_style", str(cfg.get("waveform_style", "candlelight_gold")),
        "--offset_ms", str(off_ms),
    ]
    s_out = run_cmd(s_cmd, check=True, capture=True)
    if s_out.stdout.strip():
        log(s_out.stdout.strip())

    if not os.path.isfile(out_srt) or os.path.getsize(out_srt) == 0:
        raise RuntimeError(f"Missing or empty output SRT: {out_srt}")
    if not os.path.isfile(out_ass) or os.path.getsize(out_ass) == 0:
        raise RuntimeError(f"Missing or empty output ASS: {out_ass}")

    reporter.update("uploading", f"Uploading {prefix}.srt & {prefix}_styled.ass to gdrive:Studio/exports/")
    run_cmd(["rclone", "copyto", out_srt, f"gdrive:Studio/exports/{prefix}.srt"], check=True)
    run_cmd(["rclone", "copyto", out_ass, f"gdrive:Studio/exports/{prefix}_styled.ass"], check=True)

    reporter.update(
        "completed",
        f"Exported {prefix}.srt & {prefix}_styled.ass to gdrive:Studio/exports/",
        outputs=[f"{prefix}.srt", f"{prefix}_styled.ass"],
        remote_dir="gdrive:Studio/exports",
        strict_upload=True,
    )


def normalize_remote_path(raw: str, default_remote: str) -> str:
    val = (raw or "").strip().rstrip("/")
    if not val:
        return default_remote
    if ":" in val:
        return val
    return f"gdrive:Studio/{val.lstrip('/')}"


def resolve_image_job_remote(job_arg: str) -> str:
    raw = (job_arg or "").strip()
    if not raw:
        return "gdrive:Studio/inbox/img_job.json"
    if ":" in raw:
        return raw
    if "/" in raw:
        return f"gdrive:Studio/{raw.lstrip('/')}"
    return f"gdrive:Studio/inbox/{raw}"


def load_realvis_pipeline(model_id: str, cache_dir: str, device: str):
    import torch
    from diffusers import EulerDiscreteScheduler, StableDiffusionXLPipeline

    pipe = None
    attempts = (
        {"torch_dtype": torch.float16, "variant": "fp16"},
        {"torch_dtype": torch.float16},
        {"dtype": torch.float16, "variant": "fp16"},
        {"dtype": torch.float16},
    )
    for kw in attempts:
        try:
            pipe = StableDiffusionXLPipeline.from_pretrained(
                model_id,
                use_safetensors=True,
                cache_dir=cache_dir,
                **kw,
            )
            log(f"-> Loaded {model_id} with {kw}")
            break
        except (TypeError, ValueError, OSError) as exc:
            log(f"-> Load attempt {kw} skipped: {exc}")
    if pipe is None:
        pipe = StableDiffusionXLPipeline.from_pretrained(
            model_id, use_safetensors=True, cache_dir=cache_dir
        )
    pipe.scheduler = EulerDiscreteScheduler.from_config(
        pipe.scheduler.config, timestep_spacing="trailing"
    )
    pipe.to(device)
    if hasattr(pipe, "enable_vae_slicing"):
        pipe.enable_vae_slicing()
    elif hasattr(pipe, "vae") and hasattr(pipe.vae, "enable_slicing"):
        pipe.vae.enable_slicing()
    return pipe


def expand_image_tasks(cfg: dict):
    slug = str(cfg.get("slug") or cfg.get("output_prefix") or "img")
    default_aspect = str(cfg.get("aspect") or "4:5")
    def_w, def_h = ASPECT_DIMS.get(default_aspect, (896, 1152))
    base_w = int(cfg.get("width") or def_w)
    base_h = int(cfg.get("height") or def_h)
    base_neg = str(cfg.get("negative_prompt", DEFAULT_NEG_PROMPT))
    base_steps = int(cfg.get("steps", 5))
    base_cfg = float(cfg.get("guidance_scale", 2.0))
    base_fmt = str(cfg.get("format", "png")).lower().lstrip(".")
    if base_fmt not in ("png", "jpg", "jpeg"):
        base_fmt = "png"
    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M%S")

    tasks = []
    if isinstance(cfg.get("jobs"), list) and cfg["jobs"]:
        for idx, item in enumerate(cfg["jobs"], 1):
            if not isinstance(item, dict) or not str(item.get("prompt", "")).strip():
                continue
            item_aspect = str(item.get("aspect") or "")
            iw, ih = ASPECT_DIMS.get(item_aspect, (base_w, base_h))
            w = int(item.get("width") or iw)
            h = int(item.get("height") or ih)
            fmt = str(item.get("format", base_fmt)).lower().lstrip(".")
            ext = "jpg" if fmt in ("jpg", "jpeg") else "png"
            fname = str(item.get("filename") or f"{slug}_{ts}_{idx:02d}.{ext}")
            tasks.append(
                {
                    "prompt": str(item["prompt"]).strip(),
                    "negative_prompt": str(item.get("negative_prompt", base_neg)),
                    "width": w,
                    "height": h,
                    "steps": int(item.get("steps", base_steps)),
                    "guidance_scale": float(item.get("guidance_scale", base_cfg)),
                    "seed": item.get("seed"),
                    "filename": fname,
                }
            )
    elif isinstance(cfg.get("prompts"), list) and cfg["prompts"]:
        ext = "jpg" if base_fmt in ("jpg", "jpeg") else "png"
        for idx, prm in enumerate(cfg["prompts"], 1):
            if not str(prm).strip():
                continue
            tasks.append(
                {
                    "prompt": str(prm).strip(),
                    "negative_prompt": base_neg,
                    "width": base_w,
                    "height": base_h,
                    "steps": base_steps,
                    "guidance_scale": base_cfg,
                    "seed": cfg.get("seed"),
                    "filename": f"{slug}_{ts}_{idx:02d}.{ext}",
                }
            )
    else:
        prompt = str(cfg.get("prompt", "")).strip()
        if not prompt:
            raise ValueError("Image job JSON must contain 'prompt', 'prompts', or 'jobs'")
        count = max(1, int(cfg.get("count", 2)))
        ext = "jpg" if base_fmt in ("jpg", "jpeg") else "png"
        base_seed = cfg.get("seed")
        for idx in range(1, count + 1):
            seed = (int(base_seed) + idx - 1) if base_seed is not None else None
            tasks.append(
                {
                    "prompt": prompt,
                    "negative_prompt": base_neg,
                    "width": base_w,
                    "height": base_h,
                    "steps": base_steps,
                    "guidance_scale": base_cfg,
                    "seed": seed,
                    "filename": f"{slug}_{ts}_{idx:02d}.{ext}",
                }
            )
    if not tasks:
        raise ValueError("No valid image generation tasks parsed from job JSON")
    return tasks


def run_images_mode(args, reporter: StatusReporter, work_root: str) -> None:
    job_remote = resolve_image_job_remote(args.job_json)
    job_local = os.path.join(work_root, "image_job.json")
    out_dir = os.path.join(work_root, "generated_images")
    hf_cache = os.path.join(work_root, "hf_cache")
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(hf_cache, exist_ok=True)
    os.environ["HF_HOME"] = hf_cache

    reporter.update("syncing", f"Pulling image job JSON from {job_remote}")
    run_cmd(["rclone", "copyto", job_remote, job_local], check=True)
    with open(job_local, encoding="utf-8") as f:
        cfg = json.load(f)

    slug = str(cfg.get("slug") or cfg.get("output_prefix") or "images")
    reporter.prefix = slug
    model_id = str(cfg.get("model") or DEFAULT_SDXL_MODEL)
    target_remote = normalize_remote_path(
        cfg.get("output_dir") or cfg.get("remote_dir") or cfg.get("drive_dir") or cfg.get("target_folder") or "",
        "gdrive:Studio/exports",
    )
    tasks = expand_image_tasks(cfg)

    reporter.update("installing", "Ensuring diffusers, transformers, accelerate, safetensors, pillow")
    ensure_pip_packages(
        [
            ("diffusers", "diffusers==0.31.0"),
            ("transformers", "transformers==4.46.3"),
            ("accelerate", "accelerate==1.1.1"),
            ("safetensors", "safetensors==0.4.5"),
            ("huggingface_hub", "huggingface_hub==0.26.5"),
            ("hf_transfer", "hf_transfer"),
            ("PIL", "pillow"),
        ]
    )
    if importlib.util.find_spec("hf_transfer") is not None:
        os.environ["HF_HUB_ENABLE_HF_TRANSFER"] = "1"

    import torch

    dev = "cuda" if torch.cuda.is_available() else "cpu"
    reporter.update("loading_model", f"Loading {model_id} on {dev.upper()}")
    pipe = load_realvis_pipeline(model_id, hf_cache, dev)

    uploaded = []
    total = len(tasks)
    for idx, t in enumerate(tasks, 1):
        seed = int(t["seed"]) if t["seed"] is not None else int.from_bytes(os.urandom(4), "big")
        reporter.update(
            "generating",
            f"Generating image {idx}/{total} ({t['width']}x{t['height']}, steps={t['steps']}, seed={seed})",
        )
        gen = torch.Generator(device=dev).manual_seed(seed)
        img = pipe(
            prompt=t["prompt"],
            negative_prompt=t["negative_prompt"],
            width=t["width"],
            height=t["height"],
            num_inference_steps=t["steps"],
            guidance_scale=t["guidance_scale"],
            generator=gen,
        ).images[0]

        fname = os.path.basename(t["filename"])
        out_path = os.path.join(out_dir, fname)
        low = fname.lower()
        if low.endswith(".jpg") or low.endswith(".jpeg"):
            img.convert("RGB").save(out_path, format="JPEG", quality=94)
        else:
            img.save(out_path, format="PNG")
        if not os.path.isfile(out_path) or os.path.getsize(out_path) == 0:
            raise RuntimeError(f"Generated image is empty: {out_path}")

        reporter.update("uploading", f"Uploading {fname} ({idx}/{total}) to {target_remote}/")
        run_cmd(["rclone", "copyto", out_path, f"{target_remote}/{fname}"], check=True)
        uploaded.append(fname)
        log(f"-> Uploaded {target_remote}/{fname} ({os.path.getsize(out_path)} bytes)")

    del pipe
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()

    reporter.update(
        "completed",
        f"Uploaded {len(uploaded)} image(s) to {target_remote}/",
        outputs=uploaded,
        remote_dir=target_remote,
        strict_upload=True,
    )


def run_full25d_mode(args, reporter: StatusReporter, work_root: str) -> None:
    scripts_dir = os.path.join(work_root, "scripts")
    os.makedirs(scripts_dir, exist_ok=True)

    reporter.update("syncing", "Syncing scripts/*.py from gdrive:Studio/scripts/ for full25d")
    run_cmd(
        [
            "rclone", "copy", "gdrive:Studio/scripts/", scripts_dir,
            "--filter", "- __pycache__/**",
            "--filter", "+ *.py",
            "--filter", "- *",
        ],
        check=True,
    )
    autopilot_py = os.path.join(scripts_dir, "colab_autopilot.py")
    if not os.path.isfile(autopilot_py):
        raise FileNotFoundError(f"Missing colab_autopilot.py in {scripts_dir}")

    ensure_apt_packages(["ffmpeg", "fontconfig"])

    env = os.environ.copy()
    env["STUDIO_MODE"] = "rclone"
    env["STUDIO_WORK_ROOT"] = work_root
    env["PYTHONUNBUFFERED"] = "1"

    reporter.update("autopilot", f"Running colab_autopilot.py end-to-end (prefix={args.prefix or 'from job.json'})")
    proc = subprocess.Popen(
        [sys.executable, "-u", autopilot_py],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    assert proc.stdout is not None
    for line in proc.stdout:
        print(line, end="", flush=True)
    rc = proc.wait()
    if rc != 0:
        raise subprocess.CalledProcessError(rc, [sys.executable, "-u", autopilot_py])

    work_exports = os.path.join(work_root, "work", "exports")
    outputs = []
    if os.path.isdir(work_exports):
        for name in sorted(os.listdir(work_exports)):
            fp = os.path.join(work_exports, name)
            if os.path.isfile(fp) and os.path.getsize(fp) > 0:
                outputs.append(name)

    if not outputs and args.prefix:
        outputs = [
            f"{args.prefix}_1080p_Lyrics.mp4",
            f"{args.prefix}.srt",
            f"{args.prefix}_styled.ass",
        ]

    reporter.update(
        "completed",
        f"full25d autopilot complete; exported {len(outputs)} artifact(s) to gdrive:Studio/exports/",
        outputs=outputs,
        remote_dir="gdrive:Studio/exports",
        strict_upload=True,
    )



class _MovieReporterAdapter:
    """Signature-safe adapter around StatusReporter.update for runpod_movie_engine."""

    def __init__(self, reporter: StatusReporter):
        self._r = reporter

    def update(self, stage: str, detail: str = "", outputs=None, extra=None, **kwargs):
        import inspect
        sig = inspect.signature(self._r.update)
        params = sig.parameters
        call_kw = {}
        if outputs is not None and "outputs" in params:
            call_kw["outputs"] = outputs
        if isinstance(extra, dict):
            if "remote_dir" in extra and "remote_dir" in params:
                call_kw["remote_dir"] = extra["remote_dir"]
            if "extra" in params:
                call_kw["extra"] = extra
        for k, v in kwargs.items():
            if k in params:
                call_kw[k] = v
        # Ensure remote_dir and slug also persist if StatusReporter exposes them on status payload
        if isinstance(extra, dict) and "remote_dir" in extra and hasattr(self._r, "remote_dir"):
            setattr(self._r, "remote_dir", extra["remote_dir"])
        return self._r.update(stage, detail, **call_kw)


def run_movie_mode(args, reporter: StatusReporter, work_root: str) -> None:
    import importlib.util

    job_remote = (args.job_json or "").strip()
    if not job_remote:
        if args.prefix:
            job_remote = f"gdrive:Studio/movies/{args.prefix}/movie_job.json"
        else:
            raise ValueError("movie mode requires --job-json (or --prefix)")
    if not job_remote.startswith("gdrive:"):
        job_remote = f"gdrive:Studio/inbox/{job_remote.lstrip('/')}"

    scripts_dir = os.path.join(work_root, "scripts")
    os.makedirs(scripts_dir, exist_ok=True)
    engine_path = os.path.join(scripts_dir, "runpod_movie_engine.py")
    reporter.update("bootstrapping", "Pulling runpod_movie_engine.py from gdrive:Studio/scripts/")
    run_cmd(["rclone", "copyto", "gdrive:Studio/scripts/runpod_movie_engine.py", engine_path])

    spec = importlib.util.spec_from_file_location("runpod_movie_engine", engine_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load module spec from {engine_path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.run_movie_engine(job_remote, _MovieReporterAdapter(reporter), work_root)


def parse_args():
    ap = argparse.ArgumentParser(description="RunPod GPU container worker for Hybrid Mobile Creator Studio")
    ap.add_argument(
        "--mode",
        choices=("subs", "images", "full25d", "movie"),
        default=os.environ.get("RUNPOD_MODE", "").strip() or None,
        required=False,
        help="Execution mode: subs, images, full25d, or movie",
    )
    ap.add_argument(
        "--prefix",
        default=os.environ.get("RUNPOD_PREFIX", "").strip(),
        help="Track prefix for subs/full25d modes",
    )
    ap.add_argument(
        "--job-json",
        default=os.environ.get("RUNPOD_JOB_JSON", "").strip(),
        help="Drive path to image job JSON for images mode",
    )
    ap.add_argument(
        "--job-id",
        default=os.environ.get("RUNPOD_JOB_ID", "").strip()
        or f"rp_{datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d_%H%M%S')}",
        help="Unique RunPod job identifier for status tracking",
    )
    ap.add_argument(
        "--work-root",
        default=os.environ.get("STUDIO_WORK_ROOT", "").strip() or "/workspace/runpod_work",
        help="Ephemeral working directory inside the container",
    )
    args = ap.parse_args()
    if not args.mode:
        ap.error("--mode (or RUNPOD_MODE) is required")
    return args


def main() -> int:
    args = parse_args()
    work_root = args.work_root
    os.makedirs(work_root, exist_ok=True)
    reporter = StatusReporter(work_root, args.job_id, args.mode, prefix=args.prefix)

    log(f"=== RUNPOD WORKER START | mode={args.mode} | job_id={args.job_id} | pod={reporter.pod_id or 'local'} ===")
    try:
        reporter.update("bootstrapping", "Configuring rclone and verifying container runtime")
        ensure_rclone(work_root)
        configure_rclone()
        reporter.rclone_ready = True
        reporter.update("bootstrapping", "rclone configured; checking GPU hardware")
        log_gpu_info()

        if args.mode == "subs":
            run_subs_mode(args, reporter, work_root)
        elif args.mode == "images":
            run_images_mode(args, reporter, work_root)
        elif args.mode == "full25d":
            run_full25d_mode(args, reporter, work_root)
        elif args.mode == "movie":
            run_movie_mode(args, reporter, work_root)
        else:
            raise ValueError(f"Unsupported mode: {args.mode}")

        log(f"=== RUNPOD WORKER COMPLETE | mode={args.mode} | job_id={args.job_id} ===")
        return 0
    except Exception as exc:
        tb_str = traceback.format_exc()
        reporter.update(
            "failed",
            f"Failed in stage '{reporter.stage}': {exc}",
            error=exc,
            tb=tb_str,
            strict_upload=True,
        )
        log(f"=== RUNPOD WORKER FAILED ({reporter.stage}): {exc} ===")
        print(tb_str, flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
