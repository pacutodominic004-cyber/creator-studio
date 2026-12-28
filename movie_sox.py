#!/usr/bin/env python3
"""Audio-first Cinema SoX Mastering, Frame-Lock & LTX-2.5 Audio Rescue engine.

Integrates directly into ~/studio/scripts/ (obeys GEMINI.md):
- All scratch files stay in ~/studio/tmp/movie_work/<slug>/ (never /tmp)
- Additive rclone copy/copyto only (never rclone sync/delete/purge)
- Zero Termux:API or termux-media-scan calls
- Locks legal model frame counts before Kaggle/Colab/RunPod dispatch:
    * ltx25_av   : num_frames % 8 == 1 (dims divisible by 32, sweet spot <= 121 @ 24fps)
    * wan22_i2v  : num_frames % 4 == 1 (coherence sweet spot <= 5.2s)
    * depth_25d  : exact frame count (reuses cinematic_25d_engine.py)
    * still_push : exact frame count (reuses fb/scripts/living_still.sh)
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

STUDIO_ROOT = Path(os.environ.get("STUDIO_HOME", Path.home() / "studio")).resolve()
TMP_ROOT = STUDIO_ROOT / "tmp"
WORK_ROOT = TMP_ROOT / "movie_work"

# Cinema SoX profiles tuned for SoX_ng 14.9+ (48kHz / 16-bit / stereo)
SOX_PROFILES: dict[str, list[str]] = {
    "dialogue_cinema": [
        "highpass", "80",
        "equalizer", "300", "1.4q", "-2.5",
        "equalizer", "3200", "1.2q", "+2.5",
        "treble", "+2.0", "10000",
        "compand", "0.02,0.20", "6:-70,-75,-30,-30,-18,-15,-6,-9,0,-3", "-1", "-90", "0.02",
        "reverb", "14", "60", "35", "100", "12", "-4",
        "gain", "-n", "-1.5",
        "dither", "-s",
    ],
    "dialogue_dry": [
        "highpass", "85",
        "equalizer", "280", "1.5q", "-2.0",
        "equalizer", "3400", "1.2q", "+2.2",
        "compand", "0.02,0.18", "6:-70,-75,-28,-28,-16,-14,-6,-8,0,-3", "-1", "-90", "0.02",
        "gain", "-n", "-1.5",
        "dither", "-s",
    ],
    "ltx_rescue": [
        "highpass", "45",
        "lowpass", "15500",
        "equalizer", "4500", "1.8q", "-1.8",
        "compand", "0.03,0.25", "6:-65,-70,-24,-24,-10,-13,0,-4", "0", "-90", "0.03",
        "fade", "t", "0.08", "0", "0.12",
        "gain", "-n", "-3.0",
        "dither", "-s",
    ],
    "music_bed": [
        "highpass", "35",
        "equalizer", "2400", "1.0q", "-3.5",
        "compand", "0.05,0.30", "6:-60,-60,-20,-20,-8,-11,0,-4", "0", "-90", "0.05",
        "gain", "-n", "-14.0",
        "dither", "-s",
    ],
    "final_glue": [
        "bass", "+1.0", "95",
        "compand", "0.01,0.15", "6:-60,-60,-14,-14,-4,-6,0,-1.5", "0", "-90", "0.01",
        "gain", "-n", "-1.0",
        "dither", "-s",
    ],
}


def make_env() -> dict[str, str]:
    TMP_ROOT.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["TMPDIR"] = str(TMP_ROOT)
    return env


def run_cmd(cmd: list[str], capture: bool = False) -> subprocess.CompletedProcess[str]:
    res = subprocess.run(
        cmd,
        check=False,
        text=True,
        env=make_env(),
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None,
    )
    if res.returncode != 0:
        detail = res.stderr.strip() if capture and res.stderr else f"exit code {res.returncode}"
        raise RuntimeError(f"Command failed: {' '.join(cmd)}\n{detail}")
    return res


def require_tools(*tools: str) -> None:
    missing = [t for t in tools if shutil.which(t) is None]
    if missing:
        raise RuntimeError(f"Missing required CLI tools: {', '.join(missing)}")


def atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    with tmp_path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp_path, path)


def probe_wav_duration(wav_path: Path) -> float:
    if shutil.which("soxi"):
        res = run_cmd(["soxi", "-D", str(wav_path)], capture=True)
        return round(float(res.stdout.strip()), 3)
    res = run_cmd(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(wav_path),
        ],
        capture=True,
    )
    return round(float(res.stdout.strip()), 3)


def rclone_copy(src: str, dst: str, dry_run: bool = False) -> None:
    """Strictly additive rclone copy (obeys GEMINI.md: never rclone sync/delete)."""
    cmd = [
        "rclone", "copy", src, dst,
        "--transfers", "2",
        "--checkers", "4",
        "--retries", "5",
        "--low-level-retries", "8",
        "--stats-one-line",
    ]
    if dry_run:
        cmd.append("--dry-run")
    print(f"[rclone] {src} -> {dst}")
    run_cmd(cmd)


def rclone_copyto(src: str, dst: str, dry_run: bool = False) -> None:
    cmd = ["rclone", "copyto", src, dst, "--retries", "5"]
    if dry_run:
        cmd.append("--dry-run")
    print(f"[rclone] {src} -> {dst}")
    run_cmd(cmd)


def compute_target_frames(duration_sec: float, fps: int, tier: str) -> tuple[int, str]:
    raw_frames = max(1, math.ceil(duration_sec * fps))
    warn = ""

    if tier == "ltx25_av":
        valid = ((raw_frames - 1 + 7) // 8) * 8 + 1
        if valid > 121:
            warn = f"{duration_sec:.2f}s requires {valid} frames (@{fps}fps); exceeds 121-frame LTX-2.5 sweet spot — split into 2 cuts."
        return valid, warn

    if tier == "wan22_i2v":
        valid = ((raw_frames - 1 + 3) // 4) * 4 + 1
        if duration_sec > 5.2:
            warn = f"{duration_sec:.2f}s ({valid} frames) exceeds 5.2s Wan 2.2 coherence window — split into 2 visual cuts."
        return valid, warn

    return raw_frames, warn


def validate_resolution(job: dict[str, Any]) -> list[str]:
    warnings: list[str] = []
    res = job.get("resolution", {})
    w = int(res.get("width", 544))
    h = int(res.get("height", 960))
    uses_ltx = any(s.get("render_tier") == "ltx25_av" for s in job.get("shots", []))
    if uses_ltx and (w % 32 != 0 or h % 32 != 0):
        warnings.append(f"Resolution {w}x{h} is not divisible by 32 (required for ltx25_av; e.g. 544x960 or 768x448).")
    return warnings


def polish_audio_file(
    src_path: Path,
    out_wav: Path,
    profile: str,
    sr: int,
    bits: int,
    channels: int,
    trim_silence: bool,
    scratch_dir: Path,
) -> None:
    if profile not in SOX_PROFILES:
        raise ValueError(f"Unknown SoX profile '{profile}'. Valid: {', '.join(SOX_PROFILES)}")

    out_wav.parent.mkdir(parents=True, exist_ok=True)
    scratch_dir.mkdir(parents=True, exist_ok=True)
    stage_wav = scratch_dir / f"{out_wav.stem}_stage.wav"

    # Decode any format (mp3/m4a/wav/mp4) into clean PCM WAV via FFmpeg first
    run_cmd([
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(src_path),
        "-vn", "-acodec", "pcm_s16le", "-ar", str(sr), "-ac", str(channels),
        str(stage_wav),
    ])

    # Prepend static -3dB headroom instead of global -G (avoids SoX_ng "can't reclaim headroom" on gain -n)
    fx = ["gain", "-3", *SOX_PROFILES[profile]]
    if trim_silence and profile in ("dialogue_cinema", "dialogue_dry"):
        # Insert gentle silence trim + 150ms breathing tail before final gain -n normalization
        norm_idx = len(fx) - 1 - fx[::-1].index("gain")
        trim_ops = [
            "silence", "1", "0.04", "0.3%",
            "reverse", "silence", "1", "0.04", "0.3%", "reverse",
            "pad", "0.05", "0.15",
        ]
        fx_trimmed = fx[:norm_idx] + trim_ops + fx[norm_idx:]
        run_cmd(["sox", str(stage_wav), "-r", str(sr), "-b", str(bits), "-c", str(channels), str(out_wav), *fx_trimmed])
        # Fallback without silence-trim if clip was unusually quiet and got over-trimmed
        if not out_wav.exists() or probe_wav_duration(out_wav) < 0.25:
            run_cmd(["sox", str(stage_wav), "-r", str(sr), "-b", str(bits), "-c", str(channels), str(out_wav), *fx])
    else:
        run_cmd(["sox", str(stage_wav), "-r", str(sr), "-b", str(bits), "-c", str(channels), str(out_wav), *fx])

    if stage_wav.exists():
        stage_wav.unlink()


def generate_silence(out_wav: Path, duration_sec: float, sr: int, bits: int, channels: int) -> None:
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    run_cmd([
        "sox", "-n",
        "-r", str(sr), "-b", str(bits), "-c", str(channels),
        str(out_wav),
        "trim", "0.0", f"{duration_sec:.3f}",
    ])


def ensure_local(work_dir: Path, drive_root: str, rel_path: str, pull_remote: bool) -> Path:
    local_p = work_dir / rel_path
    if local_p.exists():
        return local_p
    if pull_remote:
        local_p.parent.mkdir(parents=True, exist_ok=True)
        rclone_copyto(f"{drive_root}/{rel_path}", str(local_p))
        if local_p.exists():
            return local_p
    raise FileNotFoundError(f"Missing file: {local_p} (remote: {drive_root}/{rel_path})")


def mode_pre(job: dict[str, Any], job_path: Path, work_dir: Path, args: argparse.Namespace) -> None:
    fps = int(job.get("fps", 24))
    slug = job["slug"]
    drive_root = job.get("drive_root", f"gdrive:Studio/movies/{slug}").rstrip("/")
    job["drive_root"] = drive_root

    audio_cfg = job.setdefault("audio_master", {})
    sr = int(audio_cfg.get("sample_rate", 48000))
    bits = int(audio_cfg.get("bit_depth", 16))
    channels = int(audio_cfg.get("channels", 2))

    scratch_dir = work_dir / "_scratch"
    timeline_wavs: list[Path] = []
    warnings = validate_resolution(job)
    cursor = 0.0

    for shot in job.get("shots", []):
        sid = shot["shot_id"]
        tier = shot.get("render_tier", "still_push")
        src_type = shot.get("audio_source", "none")
        profile = shot.get("sox_profile", "dialogue_cinema")

        if src_type in ("tts_voiceover", "recorded_dialogue"):
            raw_rel = shot.get("audio_raw") or f"01_audio_raw/{sid}.wav"
            pol_rel = shot.get("audio_polished") or f"02_audio_sox/{sid}_polished.wav"
            shot["audio_raw"] = raw_rel
            shot["audio_polished"] = pol_rel
            pol_local = work_dir / pol_rel

            if pol_local.exists() and shot.get("status") == "audio_polished" and not args.force:
                print(f"[SKIP] {sid} already polished -> {pol_rel}")
            else:
                raw_local = ensure_local(work_dir, drive_root, raw_rel, args.pull_raw)
                print(f"[SOX ] {sid} ({profile}) -> {pol_rel}")
                polish_audio_file(
                    raw_local, pol_local, profile, sr, bits, channels,
                    trim_silence=not args.no_trim, scratch_dir=scratch_dir,
                )
                shot["status"] = "audio_polished"

            dur = probe_wav_duration(pol_local)
            shot["audio_sec"] = dur
            timeline_wavs.append(pol_local)

        elif src_type in ("none", "ltx_native"):
            dur = round(float(shot.get("audio_sec", 4.0)), 3)
            shot["audio_sec"] = dur
            sil_rel = f"02_audio_sox/{sid}_silence.wav"
            sil_local = work_dir / sil_rel
            if not sil_local.exists() or args.force or abs(probe_wav_duration(sil_local) - dur) > 0.02:
                print(f"[SIL ] {sid} ({src_type}) -> {dur:.2f}s spacer")
                generate_silence(sil_local, dur, sr, bits, channels)
            shot["audio_polished"] = sil_rel
            if shot.get("status", "pending") == "pending":
                shot["status"] = "timing_locked"
            timeline_wavs.append(sil_local)

        else:
            raise ValueError(f"Unsupported audio_source '{src_type}' on {sid}")

        frames, warn = compute_target_frames(dur, fps, tier)
        shot["target_frames"] = frames
        shot["start_sec"] = round(cursor, 3)
        cursor += dur
        shot["end_sec"] = round(cursor, 3)
        if warn:
            warnings.append(f"  - {sid} ({tier}): {warn}")

        atomic_write_json(job_path, job)

    if timeline_wavs:
        full_dlg = work_dir / "02_audio_sox" / "full_dialogue.wav"
        print(f"[MIX ] Concatenating {len(timeline_wavs)} stems -> {full_dlg.name}")
        run_cmd(["sox", *[str(p) for p in timeline_wavs], str(full_dlg)])
        job["total_duration_sec"] = probe_wav_duration(full_dlg)
        audio_cfg["full_dialogue"] = "02_audio_sox/full_dialogue.wav"
        atomic_write_json(job_path, job)

    music_rel = audio_cfg.get("music_bed")
    if music_rel:
        music_local = work_dir / music_rel
        if not music_local.exists() and args.pull_raw:
            try:
                music_local = ensure_local(work_dir, drive_root, music_rel, True)
            except FileNotFoundError:
                print(f"[WARN] Optional music_bed not found: {music_rel}")
                music_local = None
        if music_local and music_local.exists():
            bed_rel = "02_audio_sox/full_music_bed.wav"
            bed_local = work_dir / bed_rel
            if not bed_local.exists() or args.force:
                print(f"[SOX ] Polishing music bed -> {bed_rel}")
                polish_audio_file(
                    music_local, bed_local, "music_bed", sr, bits, channels,
                    trim_silence=False, scratch_dir=scratch_dir,
                )
            audio_cfg["music_bed_polished"] = bed_rel

    atomic_write_json(job_path, job)

    if not args.no_upload:
        rclone_copy(str(work_dir / "02_audio_sox"), f"{drive_root}/02_audio_sox", dry_run=args.dry_run)
        rclone_copyto(str(job_path), f"{drive_root}/movie_job.json", dry_run=args.dry_run)

    print("\n=== PRE-RENDER SOX SYNC COMPLETE ===")
    print(f"Slug           : {slug}")
    print(f"Shots          : {len(job.get('shots', []))}")
    print(f"Total Duration : {job.get('total_duration_sec', 0.0):.2f}s")
    if warnings:
        print("\nGuardrail Warnings (review before dispatching RunPod):")
        for w in warnings:
            print(w)


def mode_post(job: dict[str, Any], job_path: Path, work_dir: Path, args: argparse.Namespace) -> None:
    slug = job["slug"]
    drive_root = job.get("drive_root", f"gdrive:Studio/movies/{slug}").rstrip("/")
    audio_cfg = job.get("audio_master", {})
    sr = int(audio_cfg.get("sample_rate", 48000))
    bits = int(audio_cfg.get("bit_depth", 16))
    channels = int(audio_cfg.get("channels", 2))
    scratch_dir = work_dir / "_scratch"

    rescued = 0
    for shot in job.get("shots", []):
        if shot.get("render_tier") != "ltx25_av":
            continue
        sid = shot["shot_id"]
        clip_rel = shot.get("clip_raw") or f"04_clips_raw/{sid}.mp4"
        clean_rel = shot.get("clip_audio_clean") or f"05_clips_audio_clean/{sid}_ltx_clean.wav"
        clean_local = work_dir / clean_rel

        if clean_local.exists() and not args.force:
            print(f"[SKIP] {sid} LTX audio already cleaned -> {clean_rel}")
            continue

        clip_local = ensure_local(work_dir, drive_root, clip_rel, pull_remote=True)
        print(f"[SOX ] Rescuing LTX-2.5 audio: {sid} -> {clean_rel}")
        polish_audio_file(
            clip_local, clean_local, "ltx_rescue", sr, bits, channels,
            trim_silence=False, scratch_dir=scratch_dir,
        )
        shot["clip_raw"] = clip_rel
        shot["clip_audio_clean"] = clean_rel
        atomic_write_json(job_path, job)
        rescued += 1

    if rescued > 0 and not args.no_upload:
        rclone_copy(str(work_dir / "05_clips_audio_clean"), f"{drive_root}/05_clips_audio_clean", dry_run=args.dry_run)
        rclone_copyto(str(job_path), f"{drive_root}/movie_job.json", dry_run=args.dry_run)

    print(f"\n=== POST-RENDER LTX RESCUE COMPLETE ({rescued} clips) ===")


def mode_master(job: dict[str, Any], job_path: Path, work_dir: Path, args: argparse.Namespace) -> None:
    """Sidechain-duck music bed under dialogue, blend any LTX ambient stems, and apply SoX final glue."""
    slug = job["slug"]
    drive_root = job.get("drive_root", f"gdrive:Studio/movies/{slug}").rstrip("/")
    audio_cfg = job.setdefault("audio_master", {})
    sr = int(audio_cfg.get("sample_rate", 48000))
    bits = int(audio_cfg.get("bit_depth", 16))
    channels = int(audio_cfg.get("channels", 2))
    scratch_dir = work_dir / "_scratch"
    scratch_dir.mkdir(parents=True, exist_ok=True)

    dlg_local = ensure_local(work_dir, drive_root, audio_cfg.get("full_dialogue", "02_audio_sox/full_dialogue.wav"), args.pull_raw)
    bed_rel = audio_cfg.get("music_bed_polished")
    bed_local = (work_dir / bed_rel) if bed_rel and (work_dir / bed_rel).exists() else None

    pre_master = scratch_dir / "pre_master.wav"
    final_rel = "02_audio_sox/FINAL_MASTER.wav"
    final_local = work_dir / final_rel

    if bed_local:
        print("[MIX ] Sidechain-ducking music bed under full_dialogue.wav")
        run_cmd([
            "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
            "-stream_loop", "-1", "-i", str(bed_local),
            "-i", str(dlg_local),
            "-filter_complex",
            "[0:a][1:a]sidechaincompress=threshold=0.03:ratio=5:attack=20:release=250[ducked];"
            "[ducked][1:a]amix=inputs=2:duration=shortest:normalize=0",
            "-ar", str(sr), "-ac", str(channels), "-acodec", "pcm_s16le",
            str(pre_master),
        ])
    else:
        shutil.copy2(dlg_local, pre_master)

    print(f"[SOX ] Applying cinema final glue -> {final_rel}")
    polish_audio_file(
        pre_master, final_local, "final_glue", sr, bits, channels,
        trim_silence=False, scratch_dir=scratch_dir,
    )
    if pre_master.exists():
        pre_master.unlink()

    audio_cfg["final_master"] = final_rel
    audio_cfg["final_master_sec"] = probe_wav_duration(final_local)
    atomic_write_json(job_path, job)

    if not args.no_upload:
        rclone_copyto(str(final_local), f"{drive_root}/{final_rel}", dry_run=args.dry_run)
        rclone_copyto(str(job_path), f"{drive_root}/movie_job.json", dry_run=args.dry_run)

    print(f"\n=== CINEMA MASTER READY: {final_local} ({audio_cfg['final_master_sec']:.2f}s) ===")



def _synth_edge_tts(text: str, voice: str, rate: str, pitch: str, out_mp3: Path) -> None:
    import asyncio
    import time
    import edge_tts

    async def _run() -> None:
        comm = edge_tts.Communicate(text=text, voice=voice, rate=rate, pitch=pitch)
        await comm.save(str(out_mp3))

    last_err: Exception | None = None
    for attempt in range(1, 4):
        try:
            asyncio.run(_run())
            if out_mp3.exists() and out_mp3.stat().st_size > 128:
                return
            raise RuntimeError("edge-tts returned an empty audio file")
        except Exception as exc:
            last_err = exc
            if attempt < 3:
                print(f"[RETRY] edge-tts attempt {attempt} failed ({exc}); retrying in 2s...")
                time.sleep(2)
    raise RuntimeError(f"edge-tts failed after 3 attempts: {last_err}")


def mode_tts(job: dict[str, Any], job_path: Path, work_dir: Path, args: argparse.Namespace) -> None:
    """Generate per-shot raw East African/African neural voiceovers via edge-tts."""
    slug = job["slug"]
    drive_root = job.get("drive_root", f"gdrive:Studio/movies/{slug}").rstrip("/")
    audio_cfg = job.get("audio_master", {})
    sr = int(audio_cfg.get("sample_rate", 48000))
    default_voice = job.get("voice") or "en-KE-ChilembaNeural"
    default_rate = job.get("tts_rate") or "-4%"
    default_pitch = job.get("tts_pitch") or "+0Hz"

    scratch_dir = work_dir / "_scratch"
    scratch_dir.mkdir(parents=True, exist_ok=True)
    generated = 0

    for shot in job.get("shots", []):
        if shot.get("audio_source") != "tts_voiceover":
            continue
        text = (shot.get("dialogue_text") or "").strip()
        if not text:
            continue

        sid = shot["shot_id"]
        raw_rel = shot.get("audio_raw") or f"01_audio_raw/{sid}.wav"
        shot["audio_raw"] = raw_rel
        raw_local = work_dir / raw_rel
        raw_local.parent.mkdir(parents=True, exist_ok=True)

        if raw_local.exists() and not args.force:
            print(f"[SKIP] {sid} raw TTS already exists -> {raw_rel}")
            continue

        voice = shot.get("voice") or default_voice
        rate = shot.get("tts_rate") or default_rate
        pitch = shot.get("tts_pitch") or default_pitch
        tmp_mp3 = scratch_dir / f"{sid}_tts.mp3"

        print(f"[TTS ] {sid} ({voice}, rate={rate}) -> {raw_rel}")
        _synth_edge_tts(text, voice, rate, pitch, tmp_mp3)

        run_cmd([
            "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
            "-i", str(tmp_mp3),
            "-vn", "-acodec", "pcm_s16le", "-ar", str(sr), "-ac", "1",
            str(raw_local),
        ])
        if tmp_mp3.exists():
            tmp_mp3.unlink()

        shot["voice_used"] = voice
        if shot.get("status", "pending") == "pending":
            shot["status"] = "tts_ready"
        atomic_write_json(job_path, job)
        generated += 1

    if generated > 0 and not args.no_upload:
        rclone_copy(str(work_dir / "01_audio_raw"), f"{drive_root}/01_audio_raw", dry_run=args.dry_run)
        rclone_copyto(str(job_path), f"{drive_root}/movie_job.json", dry_run=args.dry_run)

    print(f"\n=== TTS GENERATION COMPLETE ({generated} shot(s) synthesized) ===")


def main() -> int:
    parser = argparse.ArgumentParser(description="Cinema SoX Audio Sync, LTX Rescue & Master Engine")
    parser.add_argument("job_json", help="Path to movie_job.json (e.g. ~/studio/tmp/movie_job.json)")
    parser.add_argument("--mode", choices=["tts", "pre", "post", "master", "prep"], default="pre")
    parser.add_argument("--force", action="store_true", help="Re-process shots even if outputs exist")
    parser.add_argument("--pull-raw", action="store_true", help="Pull missing audio files from gdrive:Studio/movies/<slug>/")
    parser.add_argument("--no-trim", action="store_true", help="Disable leading/trailing silence trim on dialogue")
    parser.add_argument("--no-upload", action="store_true", help="Keep outputs local (skip rclone copy to Drive)")
    parser.add_argument("--dry-run", action="store_true", help="Preview rclone uploads without writing to Drive")
    args = parser.parse_args()

    require_tools("sox", "ffmpeg", "ffprobe")
    if not args.no_upload or args.pull_raw:
        require_tools("rclone")

    job_path = Path(args.job_json).expanduser().resolve()
    if not job_path.is_file():
        print(f"ERROR: Job file not found: {job_path}", file=sys.stderr)
        return 1

    job = json.loads(job_path.read_text(encoding="utf-8"))
    if "slug" not in job or "shots" not in job:
        print("ERROR: movie_job.json must contain 'slug' and 'shots'.", file=sys.stderr)
        return 1

    work_dir = WORK_ROOT / job["slug"]
    work_dir.mkdir(parents=True, exist_ok=True)

    if args.mode == "tts":
        mode_tts(job, job_path, work_dir, args)
    elif args.mode == "pre":
        mode_pre(job, job_path, work_dir, args)
    elif args.mode == "post":
        mode_post(job, job_path, work_dir, args)
    elif args.mode == "prep":
        mode_tts(job, job_path, work_dir, args)
        mode_pre(job, job_path, work_dir, args)
        mode_master(job, job_path, work_dir, args)
    else:
        mode_master(job, job_path, work_dir, args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
