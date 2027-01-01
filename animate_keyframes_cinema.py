#!/usr/bin/env python3
"""Animate spotless 9:16 keyframes into sub-pixel 30fps CRF 14 cinema clips (zero jitter)."""
import argparse, subprocess, sys
from pathlib import Path
from PIL import Image

SHOT_MOVES = {
    1: (1.02, 1.13,  0.00,  0.00,  0.12, -0.06),  # S01: Slow dolly push-in
    2: (1.10, 1.15, -0.65,  0.65,  0.00,  0.00),  # S02: Lateral slider pan right
    3: (1.14, 1.02,  0.00,  0.00, -0.14,  0.10),  # S03: Graceful crane pull-back
    4: (1.10, 1.15,  0.65, -0.65, -0.10,  0.10),  # S04: Lateral slider pan left
    5: (1.11, 1.16, -0.25,  0.25,  0.65, -0.65),  # S05: Upward crane tilt + drift
    6: (1.12, 1.01,  0.20,  0.00,  0.00,  0.00),  # S06: Meditative wide pull-out
}

def ease_cinema(t: float) -> float:
    smooth = t * t * (3.0 - 2.0 * t)
    return 0.45 * t + 0.55 * smooth

def animate_one(kf_path: Path, out_mp4: Path, shot_num: int, dur: float, fps: int) -> None:
    im = Image.open(kf_path).convert("RGB")
    in_w, in_h = im.size
    out_w, out_h = 756, 1344
    base_s = min(in_w / out_w, in_h / out_h)
    z0, z1, px0, px1, py0, py1 = SHOT_MOVES.get(shot_num, SHOT_MOVES[1])
    total_frames = int(round(dur * fps))
    tmp_mp4 = out_mp4.with_suffix(".tmp.mp4")

    cmd = [
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{out_w}x{out_h}", "-r", str(fps), "-i", "-",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "14",
        "-profile:v", "high", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        str(tmp_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    for idx in range(total_frames):
        u = ease_cinema(idx / max(1, total_frames - 1))
        z = z0 + (z1 - z0) * u
        px = px0 + (px1 - px0) * u
        py = py0 + (py1 - py0) * u
        scale = base_s / z
        crop_w, crop_h = out_w * scale, out_h * scale
        cx = in_w * 0.5 + px * (in_w - crop_w) * 0.5
        cy = in_h * 0.5 + py * (in_h - crop_h) * 0.5
        frame = im.transform(
            (out_w, out_h), Image.Transform.AFFINE,
            (scale, 0.0, cx - crop_w * 0.5, 0.0, scale, cy - crop_h * 0.5),
            resample=Image.Resampling.BICUBIC,
        )
        proc.stdin.write(frame.tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        tmp_mp4.unlink(missing_ok=True)
        raise RuntimeError(f"FFmpeg encode failed for {kf_path.name}")
    tmp_mp4.replace(out_mp4)

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kf-dir", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--tracks", default="01,02,03,04,05,06,07,08,09,10,11,12")
    ap.add_argument("--dur", type=float, default=5.4)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    kf_dir, out_dir = Path(args.kf_dir), Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    tracks = [t.strip().zfill(2) for t in args.tracks.split(",") if t.strip()]
    jobs = [(kf_dir / f"T{t}_S0{s}.png", out_dir / f"T{t}_S0{s}.mp4", s)
            for t in tracks for s in range(1, 7) if (kf_dir / f"T{t}_S0{s}.png").is_file()]
    if not jobs:
        sys.exit(f"[ERROR] No matching keyframes found in {kf_dir}")
    for i, (kf, dst, s) in enumerate(jobs, 1):
        if dst.is_file() and dst.stat().st_size > 0 and not args.force:
            print(f"[{i}/{len(jobs)}] SKIP: {dst.name}")
            continue
        print(f"[{i}/{len(jobs)}] Animating {kf.name} -> {dst.name} ({args.dur}s @ {args.fps}fps) ...")
        animate_one(kf, dst, s, args.dur, args.fps)
    print(f"[DONE] Animated {len(jobs)} spotless keyframe clips -> {out_dir}")

if __name__ == "__main__":
    main()
