#!/usr/bin/env python3
import json, math, os, shutil, subprocess, sys
import numpy as np
import soundfile as sf
from PIL import Image

def ensure_blender():
    if shutil.which("blender"):
        return shutil.which("blender")
    print("-> Installing headless Blender for 3D dancer...", flush=True)
    subprocess.run("apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq blender", shell=True, check=True)
    b = shutil.which("blender")
    assert b, "Blender installation failed!"
    return b

def env_curve(wav_path, n_frames, fps):
    if not wav_path or not os.path.exists(wav_path):
        return [0.5 + 0.5 * math.sin(2 * math.pi * i / max(1, n_frames)) for i in range(n_frames)]
    data, sr = sf.read(wav_path, dtype="float32")
    if data.ndim > 1:
        data = data.mean(axis=1)
    hop = max(1, int(sr / fps))
    start = min(len(data) // 4, int(sr * 20))
    seg = data[start:start + n_frames * hop]
    if len(seg) < n_frames * hop:
        seg = np.pad(seg, (0, n_frames * hop - len(seg)))
    rms = np.sqrt(np.mean(seg.reshape(n_frames, hop) ** 2, axis=1) + 1e-9)
    mx = float(np.percentile(rms, 95)) or 1.0
    norm = np.clip(rms / mx, 0.0, 1.0)
    fade = max(4, n_frames // 8)
    for i in range(fade):
        w = i / float(fade)
        norm[-fade + i] = norm[-fade + i] * (1.0 - w) + norm[i] * w
    return [round(float(v), 4) for v in norm]

def main():
    job = json.load(open(sys.argv[1], encoding="utf-8"))
    cfg = job.get("cfg", {})
    fps, n_frames = 24, int(cfg.get("dancer_loop_frames", 144))
    blender = ensure_blender()

    work_dir = "/content/dancer_frames"
    shutil.rmtree(work_dir, ignore_errors=True)
    os.makedirs(work_dir, exist_ok=True)

    env_json = "/content/dancer_env.json"
    json.dump({
        "rig_dir": job.get("rig_dir", ""),
        "n_frames": n_frames, "fps": fps,
        "waveform_style": cfg.get("waveform_style", "candlelight_gold"),
        "drums": env_curve(job.get("drums") or job.get("wav"), n_frames, fps),
        "bass": env_curve(job.get("bass") or job.get("wav"), n_frames, fps),
    }, open(env_json, "w", encoding="utf-8"))

    render_py = os.path.join(job["scripts_dir"], "blender_render_dancer.py")
    print(f"-> Rendering {n_frames} transparent RGBA 3D dancer frames (Cycles CPU)...", flush=True)
    subprocess.run([blender, "-b", "--python-exit-code", "1", "--python", render_py, "--", env_json, work_dir], check=True)

    f1 = f"{work_dir}/frame_0001.png"
    assert os.path.exists(f1), "Blender produced no frame_0001.png!"
    arr = np.array(Image.open(f1).convert("RGBA"))
    trans_ratio = float((arr[:, :, 3] < 10).mean())
    bright_vis = int(((arr[:, :, 3] > 200) & (arr[:, :, :3].max(axis=2) > 50)).sum())
    print(f"-> Frame 1 verified: transparent_bg={trans_ratio*100:.1f}%, bright_3d_px={bright_vis}", flush=True)
    assert trans_ratio >= 0.35 and bright_vis >= 2000, f"Invalid dancer frame: transparent_bg={trans_ratio:.2f}, bright_3d_px={bright_vis}"

    preview_out = f"/content/work/exports/{cfg.get('output_prefix', 'Track')}_dancer_preview.png"
    if os.path.isdir("/content/work/exports"):
        shutil.copy2(f1, preview_out)

    out_mov = job["out_mov"]
    subprocess.run([
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-framerate", str(fps), "-i", f"{work_dir}/frame_%04d.png",
        "-c:v", "png", "-pix_fmt", "rgba", out_mov
    ], check=True)
    print(f"-> Verified transparent 3D dancer MOV ready: {out_mov} ({os.path.getsize(out_mov)/1e6:.1f} MB)", flush=True)

if __name__ == "__main__":
    main()
