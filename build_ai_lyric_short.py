#!/usr/bin/env python3
"""
Assemble a max-quality 30+ fps AI-video Short with always-on 3-line scrolling
karaoke lyrics (middle line highlighted in gold as the vocal sings) & S-curve dissolves.

Preview active lyrics:
  python3 ~/studio/scripts/build_ai_lyric_short.py 05 --preview-lyrics --dur 26.2

Assemble 1080x1920 30+ fps Short:
  python3 ~/studio/scripts/build_ai_lyric_short.py 05 \
    --clips ~/studio/tmp/movie_work/after_nine_05_short/04_clips_raw \
    --dur 26.2 --fps 30 --slow 1.54 --xfade 1.20
"""
import argparse, json, math, os, re, shutil, subprocess, sys
from pathlib import Path
from PIL import Image

SCRIPTS_DIR = Path.home() / "studio/scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from make_after_nine_short import (
    CACHE,
    OUT_DIR,
    TRACKS,
    detect_best_hook,
    ensure_shared_assets,
    find_ass_file,
    fmt_ass_time,
    parse_ass_time,
)

HOME = Path.home()


def ffprobe_duration(path: Path) -> float:
    out = subprocess.check_output(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(path),
        ],
        text=True,
    ).strip()
    return float(out or "0")


def supports_custom_xfade() -> bool:
    """Confirm this FFmpeg build supports Hermite S-curve custom xfade expressions."""
    res = subprocess.run(
        [
            "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=black:s=64x64:d=0.4:r=30",
            "-f", "lavfi", "-i", "color=c=white:s=64x64:d=0.4:r=30",
            "-filter_complex",
            "[0:v][1:v]xfade=transition=custom:duration=0.2:offset=0.1:expr='A+(B-A)*P*P*(3-2*P)'",
            "-f", "null", "-",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return res.returncode == 0


def find_master_wav(slug: str, dest: Path) -> Path:
    for base in (HOME / "studio/inbox", HOME / "studio/assets", HOME / "studio/exports", Path("/sdcard/Download")):
        if not base.is_dir():
            continue
        for ext in ("*.wav", "*.flac", "*.m4a", "*.mp3"):
            hits = sorted(base.rglob(f"*{slug}*{ext[1:]}"))
            if hits:
                hits.sort(key=lambda p: (0 if "master" in p.name.lower() else 1, len(p.name)))
                shutil.copy2(hits[0], dest)
                return dest

    for remote in ("gdrive:Studio/inbox", "gdrive:Studio/assets", "gdrive:Studio/exports"):
        res = subprocess.run(
            ["rclone", "lsf", "--files-only", "-R", remote, "--include", f"*{slug}*"],
            capture_output=True, text=True,
        )
        cands = [
            ln.strip() for ln in res.stdout.splitlines()
            if ln.strip().lower().endswith((".wav", ".flac", ".m4a", ".mp3"))
        ]
        if cands:
            cands.sort(key=lambda x: (0 if "master" in x.lower() else 1, 0 if x.lower().endswith(".wav") else 1, len(x)))
            subprocess.run(["rclone", "copyto", f"{remote}/{cands[0]}", str(dest), "--retries", "4", "-P"], check=True)
            return dest

    sys.exit(f"[ERROR] Could not find master audio for '{slug}' locally or on Google Drive.")


def make_cinema_vignette(out_png: Path, w: int = 1080, h: int = 1920) -> Path:
    """Feathered obsidian legibility veil spanning the 3-line scrolling band (Y=35%..63%)."""
    strip = Image.new("RGBA", (1, h), (0, 0, 0, 0))
    px = strip.load()
    for y in range(h):
        r = y / float(h - 1)
        mid_veil = 0.34 * math.exp(-((r - 0.48) / 0.22) ** 2)
        top_edge = 0.34 * max(0.0, 1.0 - r / 0.14)
        bot_edge = 0.40 * max(0.0, (r - 0.82) / 0.18)
        a = max(mid_veil, top_edge, bot_edge)
        px[0, y] = (11, 11, 15, max(0, min(255, int(a * 255))))
    resamp = getattr(Image, "Resampling", Image)
    strip.resize((w, h), resamp.NEAREST).save(out_png, format="PNG")
    return out_png


def strip_non_karaoke_tags(text: str) -> str:
    """Remove positioning/color/fade overrides from source ASS while preserving \\k/\\kf timings."""
    txt = re.sub(r"\\(?:pos|move|org|clip|iclip|fad|fade)\([^)]*\)", "", text)
    txt = re.sub(r"\\(?:an|a|fs|fscx|fscy)\d+(?:\.\d+)?", "", txt)
    txt = re.sub(r"\\[1234]?[ca]&H[0-9A-Fa-f]+&", "", txt)
    txt = re.sub(r"\\alpha&H[0-9A-Fa-f]+&", "", txt)
    txt = re.sub(r"\\blur\d+(?:\.\d+)?", "", txt)
    return txt.replace("{}", "")


def ensure_karaoke_tags(txt: str, clean: str, dur_s: float) -> str:
    """Guarantee \\kf syllable/word fill exists even if a future .ass only has line timings."""
    if re.search(r"\\[kK][fo]?\d+", txt):
        return txt
    words = clean.split()
    if not words:
        return clean
    total_cs = max(20, int(round(dur_s * 100)))
    weights = [len(w) + 1 for w in words]
    wsum = sum(weights)
    parts = []
    used = 0
    for idx, (w, wt) in enumerate(zip(words, weights)):
        cs = max(6, int(round(total_cs * wt / wsum))) if idx < len(words) - 1 else max(6, total_cs - used)
        used += cs
        sep = " " if idx < len(words) - 1 else ""
        parts.append(f"{{\\kf{cs}}}{w}{sep}")
    return "".join(parts)


def extract_song_active_timeline(src_ass: Path):
    """Extract the full song's active sung lyric timeline (excluding Prev/Next/Title ghosts)."""
    raw = []
    for ln in src_ass.read_text(encoding="utf-8", errors="ignore").splitlines():
        if not ln.startswith("Dialogue:"):
            continue
        parts = ln.rstrip("\r\n").split(",", 9)
        if len(parts) < 10:
            continue
        try:
            t0, t1 = parse_ass_time(parts[1]), parse_ass_time(parts[2])
        except Exception:
            continue
        if (t1 - t0) < 0.35:
            continue
        style = parts[3].strip()
        text = parts[9]
        clean = re.sub(r"\{[^}]*\}", "", text).replace("\\N", " ").replace("\\n", " ").strip()
        if not clean:
            continue
        has_k = bool(re.search(r"\\[kK][fo]?\d+", text))
        raw.append((t0, t1, style, text, clean, has_k))

    if not raw:
        return []

    if any(x[5] for x in raw):
        cand = [x for x in raw if x[5]]
    else:
        skip = ("prev", "next", "title", "header", "footer", "watermark", "exit", "ghost", "dim", "credit")
        cand = [x for x in raw if not any(w in x[2].lower() for w in skip)] or raw

    timeline = []
    for t0, t1, style, text, clean, _ in sorted(cand, key=lambda x: (x[0], -(x[1] - x[0]))):
        if timeline and abs(t0 - timeline[-1][0]) < 0.6 and clean.lower() == timeline[-1][4].lower():
            continue
        timeline.append((t0, t1, style, text, clean))
    return timeline


def slice_window_with_context(src_ass: Path, start_s: float, dur_s: float):
    """Return (prev_before_clean, window_events, next_after_clean) so all 3 lines stay filled."""
    timeline = extract_song_active_timeline(src_ass)
    if not timeline:
        return None, [], None

    indices = []
    for idx, (t0, t1, style, text, clean) in enumerate(timeline):
        if t1 <= start_s or t0 >= start_s + dur_s:
            continue
        nt0 = max(0.0, t0 - start_s)
        nt1 = min(dur_s, t1 - start_s)
        if (nt1 - nt0) < 0.25:
            continue
        indices.append(idx)

    if not indices:
        return None, [], None

    prev_before = timeline[indices[0] - 1][4] if indices[0] > 0 else None
    next_after = timeline[indices[-1] + 1][4] if indices[-1] + 1 < len(timeline) else None

    win_evs = []
    for idx in indices:
        t0, t1, style, text, clean = timeline[idx]
        rel_t0 = max(0.0, t0 - start_s)
        rel_t1 = min(dur_s, t1 - start_s)
        k_txt = ensure_karaoke_tags(strip_non_karaoke_tags(text), clean, max(0.3, t1 - t0))
        win_evs.append((rel_t0, rel_t1, style, k_txt, clean))

    return prev_before, win_evs, next_after


def build_3line_scrolling_ass(
    src_ass: Path,
    dst_ass: Path,
    start_s: float,
    dur_s: float,
    font_name: str,
    font_size: int = 64,
    scroll_ms: int = 280,
) -> int:
    """
    Build Apple-Music-style 3-line always-on scrolling karaoke ASS for 1080x1920:
      Top    (Y=700)  : Previous line (dimmed ivory, glides up from 920 -> 700)
      Middle (Y=920)  : Active line   (large bold, live gold karaoke sweep, glides 1140 -> 920)
      Bottom (Y=1140) : Next line     (dimmed ivory, glides in from 1270 -> 1140)
    """
    prev_before, evs, next_after = slice_window_with_context(src_ass, start_s, dur_s)
    if not evs:
        return 0

    side_size = max(36, int(round(font_size * 0.72)))
    y_exit, y_top, y_mid, y_bot, y_enter = 570, 700, 920, 1140, 1270
    cx = 540

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Active,{font_name},{font_size},&H0076C6F2,&H4CEBF2F6,&H4008080A,&H90000000,-1,0,0,0,100,100,0.6,0,1,3.2,2.8,5,76,76,0,1
Style: Side,{font_name},{side_size},&H88E6E0D6,&H88E6E0D6,&H7008080A,&H98000000,0,0,0,0,100,100,0.4,0,1,2.2,2.0,5,96,96,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    lines = []
    n = len(evs)
    for i, (rel_t0, rel_t1, _, k_txt, clean) in enumerate(evs):
        # Continuous slot boundaries prevent flickering during short breaths between lines
        slot_start = 0.0 if i == 0 else rel_t0
        slot_end = evs[i + 1][0] if i + 1 < n else dur_s
        if slot_end <= slot_start + 0.05:
            slot_end = max(slot_start + 0.25, rel_t1)

        prev_txt = prev_before if i == 0 else evs[i - 1][4]
        next_txt = evs[i + 1][4] if i + 1 < n else next_after
        exit_txt = None
        if i == 1:
            exit_txt = prev_before
        elif i >= 2:
            exit_txt = evs[i - 2][4]

        # Prepend exact centisecond lead-in if Line 0 starts after 0.00s so karaoke stays sample-locked
        lead_cs = max(0, int(round((rel_t0 - slot_start) * 100)))
        lead_tag = f"{{\\k{lead_cs}}}" if lead_cs > 0 else ""

        s0, s1 = fmt_ass_time(slot_start), fmt_ass_time(slot_end)
        is_last = (i == n - 1)
        out_fade = 550 if is_last else 0

        # Layer 0: Old Top line drifting upward & fading out on scroll
        if i >= 1 and exit_txt:
            ex_end = fmt_ass_time(min(slot_end, slot_start + scroll_ms / 1000.0))
            lines.append(
                f"Dialogue: 0,{s0},{ex_end},Side,,0,0,0,,"
                f"{{\\an5\\move({cx},{y_top},{cx},{y_exit},0,{scroll_ms})\\fad(0,{scroll_ms - 20})}}{exit_txt}"
            )

        # Layer 1: Top line (Previous)
        if prev_txt:
            if i == 0:
                lines.append(
                    f"Dialogue: 1,{s0},{s1},Side,,0,0,0,,"
                    f"{{\\an5\\pos({cx},{y_top})\\fad(220,{out_fade})}}{prev_txt}"
                )
            else:
                fade_tag = f"\\fad(0,{out_fade})" if out_fade else ""
                lines.append(
                    f"Dialogue: 1,{s0},{s1},Side,,0,0,0,,"
                    f"{{\\an5\\move({cx},{y_mid},{cx},{y_top},0,{scroll_ms})"
                    f"\\fscx130\\fscy130\\t(0,{scroll_ms},\\fscx100\\fscy100){fade_tag}}}{prev_txt}"
                )

        # Layer 2: Middle line (Active karaoke gold highlight)
        if i == 0:
            lines.append(
                f"Dialogue: 2,{s0},{s1},Active,,0,0,0,,"
                f"{{\\an5\\pos({cx},{y_mid})\\fad(180,{out_fade})}}{lead_tag}{k_txt}"
            )
        else:
            fade_tag = f"\\fad(0,{out_fade})" if out_fade else ""
            lines.append(
                f"Dialogue: 2,{s0},{s1},Active,,0,0,0,,"
                f"{{\\an5\\move({cx},{y_bot},{cx},{y_mid},0,{scroll_ms})"
                f"\\fscx76\\fscy76\\t(0,{scroll_ms},\\fscx100\\fscy100){fade_tag}}}{lead_tag}{k_txt}"
            )

        # Layer 0: Bottom line (Next preview)
        if next_txt:
            if i == 0:
                lines.append(
                    f"Dialogue: 0,{s0},{s1},Side,,0,0,0,,"
                    f"{{\\an5\\pos({cx},{y_bot})\\fad(220,{out_fade})}}{next_txt}"
                )
            else:
                lines.append(
                    f"Dialogue: 0,{s0},{s1},Side,,0,0,0,,"
                    f"{{\\an5\\move({cx},{y_enter},{cx},{y_bot},0,{scroll_ms})\\fad(240,{out_fade})}}{next_txt}"
                )

    dst_ass.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")
    return n


def print_lyric_window(ass_path: Path, start_s: float, dur_s: float) -> None:
    prev_before, evs, next_after = slice_window_with_context(ass_path, start_s, dur_s)
    print(f"\n=== 3-LINE SCROLLING KARAOKE WINDOW ({start_s:.2f}s -> {start_s + dur_s:.2f}s | {len(evs)} active lines) ===")
    if prev_before:
        print(f"  [ TOP CONTEXT ] {prev_before}")
    for nt0, nt1, style, _, clean in evs:
        print(f"  [{nt0:5.2f}s - {nt1:5.2f}s] ({style}) {clean}")
    if next_after:
        print(f"  [ BOT CONTEXT ] {next_after}")


def collect_clips(clips_arg: str, dest_dir: Path) -> list[Path]:
    dest_dir.mkdir(parents=True, exist_ok=True)
    if clips_arg.startswith("gdrive:"):
        print(f"[CLIPS] Pulling AI clips from {clips_arg} ...")
        subprocess.run(["rclone", "copy", clips_arg, str(dest_dir), "--include", "*.mp4", "-P"], check=True)
        src_dir = dest_dir
    else:
        src_dir = Path(clips_arg).expanduser()
        if not src_dir.is_dir():
            sys.exit(f"[ERROR] Clips folder not found: {src_dir}")

    clips = sorted(p for p in src_dir.glob("*.mp4") if p.is_file() and p.stat().st_size > 10000)
    if not clips:
        sys.exit(f"[ERROR] No .mp4 clips found in {src_dir}")
    return clips


def main() -> None:
    ap = argparse.ArgumentParser(description="Build max-quality 30+ fps AI-video + 3-line scrolling karaoke Short.")
    ap.add_argument("track", help="AFTER NINE track number (01-12)")
    ap.add_argument("--clips", help="Local folder or gdrive: folder containing Wan 2.2 .mp4 clips")
    ap.add_argument("--start", type=float, default=None, help="Manual audio start second (default: auto hook)")
    ap.add_argument("--dur", type=float, default=26.2, help="Target Short duration in seconds (default: 26.2)")
    ap.add_argument("--fps", type=int, default=30, help="Output frame rate >=30 (default: 30; supports 30 or 60)")
    ap.add_argument("--xfade", type=float, default=1.20, help="Smooth dissolve duration between clips (default: 1.20s)")
    ap.add_argument("--transition", choices=["smooth", "fade", "hblur"], default="smooth", help="Dissolve style (default: smooth S-curve)")
    ap.add_argument("--slow", type=float, default=1.0, help="Speed multiplier (1.0=natural dance pace; >1.0=slow-mo)")
    ap.add_argument("--font-size", type=int, default=64, help="Active middle-line font size on 1080x1920 (default: 64)")
    ap.add_argument("--crf", type=int, default=17, help="H.264 quality CRF (lower=higher quality, default: 17)")
    ap.add_argument("--no-seal", action="store_true", help="Omit top Authen Dom seal watermark")
    ap.add_argument("--preview-lyrics", action="store_true", help="Only print detected hook & 3-line lyric context")
    ap.add_argument("--out", help="Optional custom output MP4 path")
    args = ap.parse_args()

    num = args.track.zfill(2)
    if num not in TRACKS:
        sys.exit(f"[ERROR] Unknown track '{num}'. Valid: {', '.join(sorted(TRACKS))}")
    slug, title = TRACKS[num]

    work = HOME / f"studio/tmp/ai_short_{num}"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True, exist_ok=True)

    seal, _, _, font_name = ensure_shared_assets()
    wav = find_master_wav(slug, work / "master.wav")
    raw_ass_path = work / "raw.ass"
    found_ass = find_ass_file(slug, str(raw_ass_path))

    start_s = args.start if args.start is not None else detect_best_hook(str(wav), args.dur, found_ass)
    print(f"[TRACK {num}] {title} | audio_start={start_s:.2f}s | dur={args.dur:.1f}s | ass={'FOUND' if found_ass else 'MISSING'}")

    if found_ass:
        print_lyric_window(raw_ass_path, start_s, args.dur)
    if args.preview_lyrics:
        return
    if not args.clips:
        sys.exit("[ERROR] Pass --clips <local_or_gdrive_folder> (or --preview-lyrics to inspect lyrics first).")

    clips = collect_clips(args.clips, work / "clips")
    durs = [max(1.5, ffprobe_duration(c) - 0.08) for c in clips]

    slow = max(1.0, min(args.slow, 1.65))
    xf = max(0.3, min(args.xfade, min(durs) * slow * 0.35))
    seq_clips, seq_durs = [], []
    total = 0.0
    while total < args.dur + 0.5:
        for c, d in zip(clips, durs):
            eff = d * slow
            seq_clips.append(c)
            seq_durs.append(eff)
            total = eff if len(seq_clips) == 1 else (total + eff - xf)
            if total >= args.dur + 0.5:
                break

    use_custom = args.transition == "smooth" and supports_custom_xfade()
    trans_label = "S-curve smoothstep" if use_custom else ("fade" if args.transition == "smooth" else args.transition)
    print(f"[STITCH] {len(seq_clips)} AI clip(s) | {args.fps} fps frame-blend | slow={slow:.2f}x | xfade={xf:.2f}s ({trans_label}) | span={total:.2f}s")

    vert_ass = work / "lyrics.ass"
    n_events = 0
    if found_ass:
        n_events = build_3line_scrolling_ass(
            raw_ass_path, vert_ass, start_s, args.dur, font_name,
            font_size=args.font_size, scroll_ms=280,
        )
        if n_events > 0:
            print(f"[LYRICS] 3-Line Scrolling Karaoke active ({n_events} lines | {font_name} {args.font_size}px gold/ivory)")

    vig_png = make_cinema_vignette(work / "vignette.png")

    inputs = []
    for c in seq_clips:
        inputs += ["-i", str(c)]
    aud_idx = len(seq_clips)
    inputs += ["-ss", f"{start_s:.2f}", "-i", str(wav)]
    vig_idx = aud_idx + 1
    inputs += ["-i", str(vig_png)]
    seal_idx = None
    if seal and not args.no_seal and os.path.isfile(seal):
        seal_idx = vig_idx + 1
        inputs += ["-i", seal]

    fparts = []
    for i, eff in enumerate(seq_durs):
        fparts.append(
            f"[{i}:v]setpts={slow:.4f}*(PTS-STARTPTS),"
            f"minterpolate=fps={args.fps}:mi_mode=blend,fps={args.fps},"
            f"trim=0:{eff:.3f},setpts=PTS-STARTPTS,"
            f"scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,crop=1080:1920,"
            f"settb=1/{args.fps * 1000},setsar=1,format=yuv420p[c{i}]"
        )

    cur = "[c0]"
    acc = seq_durs[0]
    for i in range(1, len(seq_clips)):
        off = max(0.1, acc - xf)
        nxt = f"[x{i}]"
        if use_custom:
            fparts.append(
                f"{cur}[c{i}]xfade=transition=custom:duration={xf:.3f}:offset={off:.3f}:"
                f"expr='A+(B-A)*P*P*(3-2*P)'{nxt}"
            )
        else:
            t_name = "fade" if args.transition == "smooth" else args.transition
            fparts.append(f"{cur}[c{i}]xfade=transition={t_name}:duration={xf:.3f}:offset={off:.3f}{nxt}")
        cur = nxt
        acc = off + seq_durs[i]

    # Repeat static vignette & seal across full video (fixes Frame-1 freeze bug)
    fparts.append(f"{cur}[{vig_idx}:v]overlay=0:0:eof_action=repeat[vg]")
    cur = "[vg]"

    if seal_idx is not None:
        fparts.append(f"[{seal_idx}:v]scale=116:-1,format=rgba,colorchannelmixer=aa=0.72[sl]")
        fparts.append(f"{cur}[sl]overlay=(W-w)/2:88:eof_action=repeat[ws]")
        cur = "[ws]"

    if n_events > 0:
        fdir = work / "fonts"
        fdir.mkdir(exist_ok=True)
        for ttf in Path(CACHE).glob("*.ttf"):
            shutil.copy2(ttf, fdir / ttf.name)
        ass_esc = str(vert_ass).replace("\\", "/").replace(":", "\\:")
        fdir_esc = str(fdir).replace("\\", "/").replace(":", "\\:")
        fparts.append(f"{cur}ass='{ass_esc}':fontsdir='{fdir_esc}',format=yuv420p[vout]")
    else:
        fparts.append(f"{cur}format=yuv420p[vout]")

    fade_out_st = max(0.5, args.dur - 1.4)
    fparts.append(f"[{aud_idx}:a]atrim=0:{args.dur:.2f},asetpts=PTS-STARTPTS,afade=t=in:st=0:d=0.6,afade=t=out:st={fade_out_st:.2f}:d=1.4[aout]")

    out_mp4 = Path(args.out).expanduser() if args.out else (Path(OUT_DIR) / f"{num}_{slug}_AI_LYRIC_SHORT_9x16.mp4")
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = HOME / "studio/tmp/_ai_short_enc.mp4"
    if tmp_out.exists():
        tmp_out.unlink()

    print(f"[RENDER] Encoding {args.dur:.1f}s 1080x1920 @ {args.fps}fps (CRF {args.crf}, High) -> {out_mp4.name} ...")
    subprocess.run(
        [
            "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "warning", "-y",
            "-threads", "2", "-filter_threads", "1", "-filter_complex_threads", "1",
            *inputs,
            "-filter_complex", ";".join(fparts),
            "-map", "[vout]", "-map", "[aout]",
            "-t", f"{args.dur:.2f}",
            "-c:v", "libx264", "-preset", "fast", "-crf", str(args.crf), "-profile:v", "high",
            "-x264-params", "threads=2:rc-lookahead=16:ref=2:bframes=2",
            "-r", str(args.fps), "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2",
            "-map_metadata", "-1", "-map_chapters", "-1",
            "-fflags", "+bitexact", "-flags:v", "+bitexact", "-flags:a", "+bitexact",
            "-max_muxing_queue_size", "1024", "-movflags", "+faststart",
            str(tmp_out),
        ],
        check=True,
    )
    shutil.copyfile(tmp_out, out_mp4)
    tmp_out.unlink()

    if shutil.which("scrub"):
        subprocess.run(["scrub", str(out_mp4)], check=True)

    info = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-count_frames",
        "-show_entries", "format=duration,size:format_tags:stream=codec_type,width,height,r_frame_rate,nb_read_frames",
        "-of", "json", str(out_mp4),
    ], text=True))
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    mb = int(info["format"]["size"]) / 1048576.0
    print(f"[DONE] {out_mp4}")
    print(
        f"       {v['width']}x{v['height']} @ {v.get('r_frame_rate', '?')} fps | "
        f"{float(info['format']['duration']):.2f}s | {v.get('nb_read_frames', '?')} frames | "
        f"{mb:.2f} MB | TAGS: {info['format'].get('tags', {})}"
    )


if __name__ == "__main__":
    main()
