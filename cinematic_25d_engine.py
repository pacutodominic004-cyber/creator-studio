#!/usr/bin/env python3
import glob, importlib.util, json, math, os, subprocess, sys
import numpy as np
import soundfile as sf
import torch
import torch.nn.functional as F
from PIL import Image, ImageOps

PAL_RGB = {
    "candlelight_gold": (1.00, 0.78, 0.36),
    "champagne_ivory":  (0.98, 0.94, 0.85),
    "teal_moonlight":   (0.38, 0.90, 0.88),
}

def read_mono_rms(wav_path, n_frames, fps):
    if not wav_path or not os.path.exists(wav_path):
        return np.zeros(n_frames, dtype=np.float32)
    data, sr = sf.read(wav_path, dtype="float32")
    if data.ndim > 1:
        data = data.mean(axis=1)
    hop = max(1, int(round(sr / float(fps))))
    need = n_frames * hop
    if len(data) < need:
        data = np.pad(data, (0, need - len(data)))
    else:
        data = data[:need]
    return np.sqrt(np.mean(data.reshape(n_frames, hop) ** 2, axis=1) + 1e-10).astype(np.float32)

def smooth_ar(arr, atk=0.45, rel=0.14):
    out = np.zeros_like(arr)
    cur = 0.0
    for i, v in enumerate(arr):
        cur = cur + (atk if v > cur else rel) * (float(v) - cur)
        out[i] = cur
    return out

def norm_pct(arr, lo=10, hi=96):
    a, b = float(np.percentile(arr, lo)), float(np.percentile(arr, hi))
    if b - a < 1e-6:
        return np.zeros_like(arr)
    return np.clip((arr - a) / (b - a), 0.0, 1.0).astype(np.float32)

def compute_stem_physics(drums_wav, bass_wav, vocals_wav, full_wav, n_frames, fps):
    b_raw = read_mono_rms(bass_wav or full_wav, n_frames, fps)
    d_raw = read_mono_rms(drums_wav or full_wav, n_frames, fps)
    v_raw = read_mono_rms(vocals_wav or full_wav, n_frames, fps)

    bass_env = smooth_ar(norm_pct(b_raw, 15, 97), atk=0.52, rel=0.18)
    k = max(3, int(fps * 0.5))
    d_avg = np.convolve(d_raw, np.ones(k) / k, mode="same")
    drums_punch = smooth_ar(norm_pct(np.maximum(0.0, d_raw - d_avg * 0.85), 5, 98), atk=0.70, rel=0.22)

    win = max(12, int(fps * 4.0))
    energy_raw = 0.55 * norm_pct(d_raw, 5, 95) + 0.45 * norm_pct(v_raw, 5, 95)
    chorus_env = np.convolve(energy_raw, np.ones(win) / win, mode="same")
    chorus_env = norm_pct(chorus_env, 20, 88)
    return bass_env, drums_punch, chorus_env

def load_depth_model(device):
    if importlib.util.find_spec("transformers") is None:
        print("-> Installing transformers for Depth-Anything-V2...", flush=True)
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "transformers", "accelerate"], check=False)
    try:
        from transformers import AutoImageProcessor, AutoModelForDepthEstimation
        mid = "depth-anything/Depth-Anything-V2-Small-hf"
        print(f"-> Loading {mid} on {device}...", flush=True)
        proc = AutoImageProcessor.from_pretrained(mid)
        mdl = AutoModelForDepthEstimation.from_pretrained(mid).to(device).eval()
        return proc, mdl
    except Exception as e:
        print(f"-> Depth-Anything-V2 unavailable ({e}); using cinematic depth fallback.", flush=True)
        return None, None

def estimate_depth_and_mask(pil_img, rw, rh, proc, mdl, device, cfg):
    rgb = np.array(pil_img, dtype=np.float32) / 255.0
    rgb_t = torch.from_numpy(rgb).permute(2, 0, 1).unsqueeze(0)  # [1,3,rh,rw]

    if proc is not None and mdl is not None:
        with torch.no_grad():
            inp = proc(images=pil_img, return_tensors="pt").to(device)
            pred = mdl(**inp).predicted_depth
            d = F.interpolate(pred.unsqueeze(1), size=(rh, rw), mode="bicubic", align_corners=False)[0, 0]
            d = d.float().cpu().numpy()
        p2, p98 = float(np.percentile(d, 2)), float(np.percentile(d, 98))
        d_norm = np.clip((d - p2) / max(1e-5, p98 - p2), 0.0, 1.0).astype(np.float32)
    else:
        yy = np.linspace(0.0, 1.0, rh, dtype=np.float32)[:, None]
        d_norm = np.broadcast_to(yy ** 1.3, (rh, rw)).copy()

    d_t = torch.from_numpy(d_norm).unsqueeze(0).unsqueeze(0)
    # Softened depth for tear-free 2.5D parallax warping
    d_warp = F.avg_pool2d(F.avg_pool2d(d_t, 15, stride=1, padding=7), 15, stride=1, padding=7)

    # Razor-sharp foreground silhouette matte + smart lyric-band readability guardrail
    thresh = float(cfg.get("depth_mask_threshold", 0.72))
    cy_px = int(round(float(cfg.get("sky_cy", 260)) * (rh / 1080.0)))
    y0, y1 = max(0, cy_px - int(rh * 0.14)), min(rh, cy_px + int(rh * 0.14))
    x0, x1 = int(rw * 0.15), int(rw * 0.85)

    mask = np.clip((d_norm - thresh) / 0.10, 0.0, 1.0).astype(np.float32)
    occ = float(mask[y0:y1, x0:x1].mean())
    if occ > 0.38:
        thresh_hi = min(0.88, thresh + 0.12)
        mask = np.clip((d_norm - thresh_hi) / 0.08, 0.0, 1.0).astype(np.float32)
        occ2 = float(mask[y0:y1, x0:x1].mean())
        if occ2 > 0.38:
            mask *= (0.35 / max(0.38, occ2))
    mask_t = F.avg_pool2d(torch.from_numpy(mask).unsqueeze(0).unsqueeze(0), 5, stride=1, padding=2)
    return rgb_t, d_warp, mask_t, occ

NVENC_ARGS = ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "19", "-b:v", "0"]
X264_ARGS = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18"]

def work_root():
    env_r = os.environ.get("STUDIO_WORK_ROOT", "").strip()
    if env_r:
        os.makedirs(env_r, exist_ok=True)
        return env_r
    if os.path.isdir("/kaggle/working"):
        return "/kaggle/working"
    if os.path.isdir("/content"):
        return "/content"
    r = os.environ.get("TMPDIR") or os.path.expanduser("~/tmp")
    os.makedirs(r, exist_ok=True)
    return r

def has_nvenc():
    cmd = [
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "64x64", "-r", "24", "-i", "-",
        *NVENC_ARGS, "-pix_fmt", "yuv420p", "-g", "48", "-f", "null", "-"
    ]
    try:
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        p.stdin.write(bytes(64 * 64 * 3))
        p.stdin.close()
        return p.wait() == 0
    except Exception:
        return False

def open_writer(out_path, rw, rh, fps, pix_fmt, use_nvenc, is_mask=False):
    enc = NVENC_ARGS if (use_nvenc and not is_mask) else X264_ARGS
    cmd = [
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "rawvideo", "-pix_fmt", pix_fmt, "-s", f"{rw}x{rh}", "-r", str(fps), "-i", "-",
    ]
    if is_mask:
        cmd += ["-vf", "scale=in_range=full:out_range=full,format=yuv420p", *enc, "-color_range", "pc", "-g", "48", out_path]
    else:
        cmd += [*enc, "-pix_fmt", "yuv420p", "-g", "48", out_path]
    return subprocess.Popen(cmd, stdin=subprocess.PIPE)

def make_bokeh_engine(rw, rh, n_particles, pal_rgb, device):
    bw, bh = max(160, rw // 6), max(90, rh // 6)
    rng = np.random.default_rng(42)
    px = torch.tensor(rng.uniform(0.0, 1.0, n_particles), dtype=torch.float32, device=device)
    py = torch.tensor(rng.uniform(0.0, 1.0, n_particles), dtype=torch.float32, device=device)
    vx = torch.tensor(rng.uniform(-0.0005, 0.0005, n_particles), dtype=torch.float32, device=device)
    vy = torch.tensor(rng.uniform(0.0006, 0.0022, n_particles), dtype=torch.float32, device=device)
    rad = torch.tensor(rng.uniform(0.008, 0.026, n_particles), dtype=torch.float32, device=device)
    alp = torch.tensor(rng.uniform(0.18, 0.52, n_particles), dtype=torch.float32, device=device)
    ph = torch.tensor(rng.uniform(0.0, 6.28, n_particles), dtype=torch.float32, device=device)
    gy, gx = torch.meshgrid(
        torch.linspace(0.0, 1.0, bh, device=device),
        torch.linspace(0.0, 1.0, bw, device=device), indexing="ij"
    )
    gx, gy = gx.unsqueeze(0), gy.unsqueeze(0)
    aspect = float(rw) / float(rh)
    col = torch.tensor(pal_rgb, dtype=torch.float32, device=device).view(1, 3, 1, 1)

    def step(f_idx, chorus_v, drum_v):
        nonlocal px, py
        spd = 0.55 + 1.15 * chorus_v + 1.65 * drum_v
        py = (py - vy * spd) % 1.0
        px = (px + vx + 0.00045 * torch.sin(0.045 * f_idx + ph)) % 1.0
        dx = (gx - px.view(-1, 1, 1)) * aspect
        dy = (gy - py.view(-1, 1, 1))
        r2 = (rad.view(-1, 1, 1) ** 2)
        twinkle = 0.65 + 0.35 * torch.sin(0.11 * f_idx + ph)
        w = (alp * twinkle * (0.45 + 0.75 * chorus_v + 0.65 * drum_v)).view(-1, 1, 1)
        orb = (torch.exp(-(dx * dx + dy * dy) / r2) * w).sum(dim=0, keepdim=True).unsqueeze(0)
        orb = torch.clamp(orb, 0.0, 0.92) * col
        return F.interpolate(orb, size=(rh, rw), mode="bilinear", align_corners=False)

    return step

def warp_25d(img_t, depth_t, mask_t, base_grid, cam_x, cam_y, zoom, want_mask):
    d_c = depth_t[0, 0] - 0.45
    gx = (base_grid[..., 0] / zoom) - cam_x * d_c
    gy = (base_grid[..., 1] / zoom) - cam_y * d_c
    grid = torch.stack([gx, gy], dim=-1)
    rgb = F.grid_sample(img_t, grid, mode="bilinear", padding_mode="border", align_corners=True)
    msk = F.grid_sample(mask_t, grid, mode="bilinear", padding_mode="border", align_corners=True) if want_mask else None
    return rgb, msk

def main():
    job = json.load(open(sys.argv[1], encoding="utf-8"))
    cfg = job.get("cfg", {})
    dur, fps = float(job["dur"]), 24
    n_frames = max(24, int(math.ceil(dur * fps)))
    device = "cuda" if torch.cuda.is_available() else "cpu"
    rw, rh = (1920, 1080) if device == "cuda" else (1280, 720)
    use_nv = has_nvenc()
    pal_rgb = PAL_RGB.get(cfg.get("waveform_style", "candlelight_gold"), PAL_RGB["candlelight_gold"])

    print(f"-> Cinematic 2.5D + Stem Physics ({n_frames} frames @ {rw}x{rh}, {device}, nvenc={use_nv})...", flush=True)
    bass_env, drums_punch, chorus_env = compute_stem_physics(
        job.get("drums", ""), job.get("bass", ""), job.get("vocals", ""), job["wav"], n_frames, fps
    )

    scenes_dir = job.get("scenes_dir", "")
    still_paths = []
    if scenes_dir and os.path.isdir(scenes_dir):
        for ext in ("*.jpg", "*.jpeg", "*.png", "*.webp"):
            still_paths.extend(glob.glob(os.path.join(scenes_dir, ext)))
        still_paths = sorted(still_paths)

    if not still_paths and scenes_dir and cfg.get("scene_prompts") and device == "cuda":
        gen_py = os.path.join(os.path.dirname(os.path.abspath(__file__)), "scene_gen_sdxl.py")
        if os.path.exists(gen_py):
            pj = os.path.join(work_root(), "scene_prompts.json")
            with open(pj, "w", encoding="utf-8") as f:
                json.dump(cfg["scene_prompts"], f)
            subprocess.run([sys.executable, "-u", gen_py, scenes_dir, pj, cfg.get("bg_scenes_folder", "")], check=False)
            for ext in ("*.jpg", "*.jpeg", "*.png", "*.webp"):
                still_paths.extend(glob.glob(os.path.join(scenes_dir, ext)))
            still_paths = sorted(still_paths)
    if not still_paths and scenes_dir and job.get("bg_video") and os.path.exists(job["bg_video"]):
        print("-> Falling back to 5 spaced stills from bg_video for 2.5D depth test...", flush=True)
        os.makedirs(scenes_dir, exist_ok=True)
        subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", job["bg_video"], "-vf", "fps=1,scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080", "-frames:v", "5", f"{scenes_dir}/%02d_fb.jpg"], check=False)
        still_paths = sorted(glob.glob(os.path.join(scenes_dir, "*.jpg")))

    if not still_paths:
        bg_vid = job.get("bg_video", "")
        if not bg_vid or not os.path.exists(bg_vid):
            raise FileNotFoundError(
                f"No 2.5D scene stills found in '{scenes_dir}' and fallback bg_video is missing: '{bg_vid}'"
            )

    want_mask = bool(still_paths) and bool(cfg.get("enable_depth_mask_lyrics", True)) and bool(job.get("out_fg_mask"))
    yy, xx = torch.meshgrid(
        torch.linspace(-1.0, 1.0, rh, device=device),
        torch.linspace(-1.0, 1.0, rw, device=device), indexing="ij"
    )
    base_grid = torch.stack([xx, yy], dim=-1).unsqueeze(0)
    bokeh_step = make_bokeh_engine(rw, rh, int(cfg.get("bokeh_count", 75)), pal_rgb, device)
    bg_proc = open_writer(job["out_bg"], rw, rh, fps, "rgb24", use_nv)
    fg_proc = open_writer(job["out_fg_mask"], rw, rh, fps, "gray", False, is_mask=True) if want_mask else None

    if still_paths:
        print(f"-> Found {len(still_paths)} stills for 2.5D Depth-Anything-V2 parallax.", flush=True)
        proc, mdl = load_depth_model(device)
        scenes = []
        for idx, sp in enumerate(still_paths):
            im = ImageOps.fit(Image.open(sp).convert("RGB"), (rw, rh), Image.Resampling.LANCZOS)
            rgb_t, dw_t, mk_t, occ = estimate_depth_and_mask(im, rw, rh, proc, mdl, device, cfg)
            scenes.append((rgb_t, dw_t, mk_t))
            print(f"   Scene {idx+1}/{len(still_paths)}: {os.path.basename(sp)} (lyric-band fg={occ*100:.1f}%)", flush=True)
        del proc, mdl
        if device == "cuda":
            torch.cuda.empty_cache()

        n_sc = len(scenes)
        sc_dur = dur / float(n_sc)
        xfade = min(1.5, sc_dur * 0.22)
        p_str = float(cfg.get("parallax_strength", 0.048))
        cached_idx, gpu_cache = -1, {}

        def get_gpu_scene(i):
            if i not in gpu_cache:
                if len(gpu_cache) >= 2:
                    gpu_cache.pop(next(iter(gpu_cache)))
                r, d, m = scenes[i]
                gpu_cache[i] = (r.to(device), d.to(device), m.to(device))
            return gpu_cache[i]

        with torch.no_grad():
            for f in range(n_frames):
                t = f / float(fps)
                sc_i = min(n_sc - 1, int(t / sc_dur))
                local_t = t - sc_i * sc_dur
                prog = min(1.0, local_t / max(0.1, sc_dur))
                b_v, d_v, c_v = float(bass_env[f]), float(drums_punch[f]), float(chorus_env[f])

                sway = p_str * (0.82 + 0.36 * c_v)
                cam_x = sway * math.sin(2.0 * math.pi * (t / 13.0) + sc_i * 1.3)
                cam_y = (sway * 0.55) * math.cos(2.0 * math.pi * (t / 17.0) + sc_i * 0.9)
                zoom = 1.07 + 0.032 * b_v + 0.035 * prog

                r0, d0, m0 = get_gpu_scene(sc_i)
                rgb, msk = warp_25d(r0, d0, m0, base_grid, cam_x, cam_y, zoom, want_mask)

                if sc_i < n_sc - 1 and local_t > (sc_dur - xfade):
                    w = (local_t - (sc_dur - xfade)) / max(0.05, xfade)
                    w = w * w * (3.0 - 2.0 * w)
                    r1, d1, m1 = get_gpu_scene(sc_i + 1)
                    rgb1, msk1 = warp_25d(r1, d1, m1, base_grid, -cam_x * 0.8, cam_y, 1.07 + 0.032 * b_v, want_mask)
                    rgb = rgb * (1.0 - w) + rgb1 * w
                    if want_mask:
                        msk = msk * (1.0 - w) + msk1 * w

                # Verse cool-midnight -> Chorus warm-gold color temperature + bass lift
                rt, gt, bt = (0.97 + 0.09 * c_v), (0.99 + 0.03 * c_v), (1.04 - 0.09 * c_v)
                gain = torch.tensor([rt, gt, bt], device=device).view(1, 3, 1, 1) * (1.0 + 0.045 * b_v)
                rgb = torch.clamp(rgb * gain, 0.0, 1.0)
                if cfg.get("enable_bokeh_embers", True):
                    bk = bokeh_step(f, c_v, d_v)
                    rgb = 1.0 - (1.0 - rgb) * (1.0 - bk)

                frame_u8 = (torch.clamp(rgb[0], 0.0, 1.0).permute(1, 2, 0) * 255.0).to(torch.uint8).cpu().numpy()
                bg_proc.stdin.write(frame_u8.tobytes())
                if fg_proc is not None:
                    m_u8 = (torch.clamp(msk[0, 0], 0.0, 1.0) * 255.0).to(torch.uint8).cpu().numpy()
                    fg_proc.stdin.write(m_u8.tobytes())
                if (f + 1) % 600 == 0 or f == n_frames - 1:
                    print(f"   2.5D Render: {f+1}/{n_frames} ({(f+1)*100//n_frames}%)", flush=True)
    else:
        # Stem Physics + Golden Bokeh directly over standard MP4 background loop
        bg_vid = job["bg_video"]
        print(f"-> Applying Demucs Full-Song Stem Physics + Bokeh onto {os.path.basename(bg_vid)}...", flush=True)
        rdr = subprocess.Popen([
            "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
            "-stream_loop", "-1", "-i", bg_vid,
            "-vf", f"scale={rw}:{rh}:force_original_aspect_ratio=increase,crop={rw}:{rh},fps={fps}",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-"
        ], stdout=subprocess.PIPE)
        fbytes = rw * rh * 3
        with torch.no_grad():
            for f in range(n_frames):
                raw = rdr.stdout.read(fbytes)
                if len(raw) < fbytes:
                    break
                b_v, d_v, c_v = float(bass_env[f]), float(drums_punch[f]), float(chorus_env[f])
                arr = np.frombuffer(raw, dtype=np.uint8).reshape(rh, rw, 3)
                rgb = torch.from_numpy(arr.copy()).to(device, dtype=torch.float32).permute(2, 0, 1).unsqueeze(0) / 255.0
                zoom = 1.015 + 0.032 * b_v
                rgb = F.grid_sample(rgb, base_grid / zoom, mode="bilinear", padding_mode="border", align_corners=True)
                rt, gt, bt = (0.97 + 0.09 * c_v), (0.99 + 0.03 * c_v), (1.04 - 0.09 * c_v)
                gain = torch.tensor([rt, gt, bt], device=device).view(1, 3, 1, 1) * (1.0 + 0.045 * b_v)
                rgb = torch.clamp(rgb * gain, 0.0, 1.0)
                if cfg.get("enable_bokeh_embers", True):
                    bk = bokeh_step(f, c_v, d_v)
                    rgb = 1.0 - (1.0 - rgb) * (1.0 - bk)
                frame_u8 = (torch.clamp(rgb[0], 0.0, 1.0).permute(1, 2, 0) * 255.0).to(torch.uint8).cpu().numpy()
                bg_proc.stdin.write(frame_u8.tobytes())
                if (f + 1) % 600 == 0 or f == n_frames - 1:
                    print(f"   Stem-Physics Render: {f+1}/{n_frames} ({(f+1)*100//n_frames}%)", flush=True)
        rdr.terminate()

    bg_proc.stdin.close(); assert bg_proc.wait() == 0, "bg25d FFmpeg encode failed"
    if fg_proc is not None:
        fg_proc.stdin.close(); assert fg_proc.wait() == 0, "fg_mask FFmpeg encode failed"
    print(f"-> Cinematic engine complete: {job['out_bg']} ({os.path.getsize(job['out_bg'])/1e6:.1f} MB)", flush=True)

if __name__ == "__main__":
    main()
