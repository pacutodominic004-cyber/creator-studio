#!/usr/bin/env python3
"""
Single Short (auto-detects loudest chorus hook):
  python3 ~/studio/scripts/make_after_nine_short.py 10

Single Short (manual start second & optional duration):
  python3 ~/studio/scripts/make_after_nine_short.py 10 48 30

Full 6-Short AFTER NINE launch wave (Tracks 10, 01, 02, 07, 05, 12):
  python3 ~/studio/scripts/make_after_nine_short.py --wave
"""
import array, math, os, re, shutil, subprocess, sys

TRACKS = {
    "01": ("Dance_With_Me_Real_Slow",        "Dance With Me Real Slow"),
    "02": ("Dont_Go_Inside_Yet",             "Don't Go Inside Yet"),
    "03": ("Come_Sit_Right_Here",            "Come Sit Right Here"),
    "04": ("Call_Me_When_Youre_Free",        "Call Me When You're Free"),
    "05": ("Still_Thinking_Bout_Last_Night", "Still Thinking Bout Last Night"),
    "06": ("Slow_Down_For_Me",               "Slow Down For Me"),
    "07": ("Say_My_Name_Again",              "Say My Name Again"),
    "08": ("Leave_Your_Coat_Right_Here",     "Leave Your Coat Right Here"),
    "09": ("You_Make_It_Easy",               "You Make It Easy"),
    "10": ("Meet_Me_After_Nine",             "Meet Me After Nine"),
    "11": ("Nobody_Knows_Me_Like_You",       "Nobody Knows Me Like You"),
    "12": ("Stay_Right_Where_You_Are",       "Stay Right Where You Are"),
}

LAUNCH_WAVE = [
    ("10", "Mon Dec 21, 5:30 PM EAT", "Authen Dom - AFTER NINE (Full Album)",      "Title-track centerpiece hook driving launch-day traffic into Video #13"),
    ("01", "Wed Dec 23, 5:30 PM EAT", "Authen Dom - Dance With Me Real Slow",      "Candlelit opening chorus 30 min after Track 01 drops"),
    ("02", "Fri Dec 25, 5:30 PM EAT", "Authen Dom - Don't Go Inside Yet",          "Christmas evening slow-jam hook"),
    ("07", "Sun Dec 27, 5:30 PM EAT", "Authen Dom - AFTER NINE (Full Album)",      "Act II peak intimacy teaser funneling back into the 38-min mix"),
    ("05", "Thu Dec 31, 5:30 PM EAT", "Authen Dom - Still Thinking Bout Last Night", "New Year's Eve midnight nostalgia hook"),
    ("12", "Sun Jan 10, 5:30 PM EAT", "Authen Dom - AFTER NINE (Full Album)",      "Closing-chapter teaser building up to the Jan 14 finale"),
]

OUT_DIR = "/sdcard/Download/After_Nine_Shorts"
CACHE   = os.path.expanduser("~/studio/tmp/shorts_shared")
os.makedirs(OUT_DIR, exist_ok=True)
os.makedirs(CACHE, exist_ok=True)

def parse_ass_time(ts):
    h, m, s = ts.strip().split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)

def fmt_ass_time(sec):
    sec = max(0.0, sec)
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60
    return f"{h}:{m:02d}:{s:05.2f}"

def ensure_shared_assets():
    seal = os.path.join(CACHE, "authen_dom_seal.png")
    if not os.path.isfile(seal):
        subprocess.run(["rclone", "copyto", "gdrive:Studio/assets/authen_dom_seal.png", seal, "--retries", "4"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    font_b = os.path.join(CACHE, "Montserrat-Bold.ttf")
    font_r = os.path.join(CACHE, "Montserrat-Regular.ttf")
    got_mont = True
    for rem, loc, fb in [
        ("gdrive:Studio/assets/fonts/Montserrat-Bold.ttf", font_b, "/system/fonts/Roboto-Bold.ttf"),
        ("gdrive:Studio/assets/fonts/Montserrat-Regular.ttf", font_r, "/system/fonts/Roboto-Regular.ttf"),
    ]:
        if not os.path.isfile(loc):
            r = subprocess.run(["rclone", "copyto", rem, loc, "--retries", "3"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if r.returncode != 0 or not os.path.isfile(loc):
                got_mont = False
                if os.path.isfile(fb):
                    shutil.copy2(fb, loc)
    font_name = "Montserrat" if (got_mont and os.path.isfile(font_b)) else "Roboto"
    return (seal if os.path.isfile(seal) else None), font_b, font_r, font_name

def find_ass_file(slug, dest_path):
    for base in (os.path.expanduser("~/studio/inbox"), os.path.expanduser("~/studio/subs"), os.path.expanduser("~/studio/exports")):
        if os.path.isdir(base):
            for root, _, files in os.walk(base):
                for fn in files:
                    if fn.endswith(".ass") and slug.lower() in fn.lower():
                        shutil.copy2(os.path.join(root, fn), dest_path)
                        return dest_path

    for folder in ("gdrive:Studio/inbox", "gdrive:Studio/subs", "gdrive:Studio/exports"):
        p = subprocess.run(
            ["rclone", "lsf", "--files-only", "-R", folder, "--include", f"*{slug}*.ass"],
            capture_output=True, text=True
        )
        matches = [ln.strip() for ln in p.stdout.splitlines() if ln.strip().endswith(".ass")]
        if matches:
            matches.sort(key=lambda x: (0 if "styled" in x.lower() else 1, len(x)))
            subprocess.run(["rclone", "copyto", f"{folder}/{matches[0]}", dest_path, "--retries", "4"], check=True)
            return dest_path
    return None

def detect_best_hook(wav_path, dur_s, ass_path=None):
    raw = subprocess.check_output([
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
        "-i", wav_path, "-f", "s16le", "-ac", "1", "-ar", "8000", "-"
    ])
    samples = array.array("h")
    samples.frombytes(raw[:len(raw) - (len(raw) % 2)])
    n_sec = len(samples) // 8000
    win = int(round(dur_s))
    if n_sec <= win + 10:
        return 0.0

    rms = [math.sqrt(sum(x * x for x in samples[i * 8000:(i + 1) * 8000]) / 8000.0) for i in range(n_sec)]
    lo = min(28, max(0, n_sec - win - 1))
    hi = max(lo + 1, n_sec - win - 15)
    best_s, best_score = lo, -1.0
    for s in range(lo, hi):
        score = sum(rms[s:s + win])
        if score > best_score:
            best_score = score
            best_s = s
    start_s = float(best_s)

    if ass_path and os.path.isfile(ass_path):
        starts = []
        for ln in open(ass_path, encoding="utf-8", errors="ignore"):
            if ln.startswith("Dialogue:"):
                parts = ln.split(",", 9)
                if len(parts) >= 10:
                    try:
                        starts.append(parse_ass_time(parts[1]))
                    except Exception:
                        pass
        nearby = [t for t in starts if start_s - 3.0 <= t <= start_s + 2.5]
        if nearby:
            start_s = max(0.0, min(nearby, key=lambda t: abs(t - start_s)) - 0.15)
    return round(start_s, 2)

def build_vertical_ass(src_ass, dst_ass, start_s, dur_s, font_name):
    events = []
    for ln in open(src_ass, encoding="utf-8", errors="ignore"):
        if not ln.startswith("Dialogue:"):
            continue
        parts = ln.rstrip("\r\n").split(",", 9)
        if len(parts) < 10:
            continue
        try:
            t0 = parse_ass_time(parts[1])
            t1 = parse_ass_time(parts[2])
        except Exception:
            continue
        if t1 <= start_s or t0 >= start_s + dur_s:
            continue
        nt0 = max(0.0, t0 - start_s)
        nt1 = min(dur_s, t1 - start_s)
        if nt1 - nt0 < 0.15:
            continue
        txt = re.sub(r"\\(?:pos|move|org|clip|iclip)\([^)]*\)", "", parts[9])
        txt = re.sub(r"\\(?:an|a)\d+", "", txt)
        txt = re.sub(r"\\fs\d+(?:\.\d+)?", "", txt).replace("{}", "")
        events.append(f"Dialogue: 0,{fmt_ass_time(nt0)},{fmt_ass_time(nt1)},Default,,0,0,0,,{txt}")

    if not events:
        return 0

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font_name},60,&H0076C6F2,&H00EBF2F6,&H0008080A,&H96000000,-1,0,0,0,100,100,0.5,0,1,3.2,2.0,2,88,88,520,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    open(dst_ass, "w", encoding="utf-8").write(header + "\n".join(events) + "\n")
    return len(events)

def run_encode(inputs, vid_filter, dur_s, out_mp4):
    tmp_out = os.path.expanduser("~/studio/tmp/_enc_tmp.mp4")
    if os.path.exists(tmp_out):
        os.remove(tmp_out)
    subprocess.run([
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-threads", "2", "-filter_threads", "1", "-filter_complex_threads", "1",
        *inputs,
        "-filter_complex", vid_filter,
        "-map", "[vout]", "-map", "1:a",
        "-t", f"{dur_s:.2f}",
        "-af", f"afade=t=in:st=0:d=0.6,afade=t=out:st={max(0.5, dur_s - 1.2):.2f}:d=1.2",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
        "-x264-params", "threads=2:rc-lookahead=10:ref=1:bframes=2",
        "-r", "24", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "256k", "-ar", "48000",
        "-max_muxing_queue_size", "1024",
        "-movflags", "+faststart", "-shortest", tmp_out
    ], check=True)
    shutil.copyfile(tmp_out, out_mp4)
    os.remove(tmp_out)

def render_short(num, start_override=None, dur_s=30.0, schedule_note="", related_video=None):
    num = num.zfill(2)
    slug, title = TRACKS[num]
    work = os.path.expanduser(f"~/studio/tmp/short_{num}")
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work, exist_ok=True)

    seal, font_b, font_r, font_name = ensure_shared_assets()
    wav = os.path.join(work, "master.wav")
    vid = os.path.join(work, "scene_a.mp4")

    print(f"\n================ SHORT #{num}: {title} ================", flush=True)
    subprocess.run(["rclone", "copyto", f"gdrive:Studio/inbox/{slug}_Master.wav", wav, "--retries", "5"], check=True)
    local_anim = os.path.expanduser(f"~/studio/assets/after_nine_anim/{slug}_A_Anim.mp4")
    if os.path.isfile(local_anim):
        shutil.copyfile(local_anim, vid)
    else:
        subprocess.run(["rclone", "copyto", f"gdrive:Studio/exports/After_Nine_Anim/{slug}_A_Anim.mp4", vid, "--retries", "5"], check=True)

    src_ass = find_ass_file(slug, os.path.join(work, "src.ass"))
    start_s = float(start_override) if start_override is not None else detect_best_hook(wav, dur_s, src_ass)
    v_ass = os.path.join(work, "vertical.ass")
    n_lines = build_vertical_ass(src_ass, v_ass, start_s, dur_s, font_name) if src_ass else 0

    out_mp4 = os.path.join(OUT_DIR, f"{num}_{slug}_SHORT_9x16.mp4")
    safe_title = title.upper().replace("\\", "\\\\").replace(":", "\\:").replace("'", "\u2019")

    def build_fc(use_ass):
        title_y = 1165 if use_ass else 1345
        fc = [
            "[0:v]scale=1080:1920:flags=bicubic:force_original_aspect_ratio=increase,"
            "crop=1080:1920,eq=contrast=1.06:brightness=-0.05:saturation=1.08,vignette=0.68,"
            "drawbox=x=0:y=1080:w=1080:h=840:color=black@0.42:t=fill[bg]"
        ]
        cur = "bg"
        if seal:
            fc.append("[2:v]scale=96:96[s]")
            fc.append(f"[{cur}][s]overlay=60:120[vseal]")
            cur = "vseal"
        header_x = 176 if seal else 64
        draws = [
            f"drawtext=fontfile={font_r}:text='AUTHEN DOM  ·  AFTER NINE':fontcolor=0xF2C676@0.92:fontsize=27:x={header_x}:y=152:shadowcolor=black@0.85:shadowx=2:shadowy=2",
            f"drawtext=fontfile={font_b}:text='{safe_title}':fontcolor=0xF6F2EB:fontsize=44:x=(w-text_w)/2:y={title_y}:shadowcolor=black@0.9:shadowx=3:shadowy=3",
            f"drawtext=fontfile={font_r}:text='FULL 4K ALBUM LINK BELOW':fontcolor=0xF2C676:fontsize=28:x=64:y=1535:shadowcolor=black@0.95:shadowx=2:shadowy=2",
        ]
        if use_ass:
            draws.append(f"ass=filename={v_ass}:fontsdir={CACHE}")
        draws.append("format=yuv420p")
        fc.append(f"[{cur}]{','.join(draws)}[vout]")
        return ";".join(fc)

    inputs = ["-stream_loop", "-1", "-i", vid, "-ss", str(start_s), "-t", str(dur_s), "-i", wav]
    if seal:
        inputs += ["-i", seal]

    try:
        run_encode(inputs, build_fc(bool(n_lines)), dur_s, out_mp4)
    except subprocess.CalledProcessError:
        if n_lines:
            run_encode(inputs, build_fc(False), dur_s, out_mp4)
        else:
            raise

    shutil.rmtree(work, ignore_errors=True)
    sz_mb = os.path.getsize(out_mp4) / 1048576.0
    rel_vid = related_video or f"Authen Dom - AFTER NINE (Full Album) OR Authen Dom - {title}"
    card = (
        f"FILE          : {os.path.basename(out_mp4)} ({sz_mb:.1f} MB | Hook: {start_s:.1f}s-{start_s + dur_s:.1f}s)\n"
        f"DROP WINDOW   : {schedule_note or '5:30 PM EAT (Peak Audience Wave)'}\n"
        f"TITLE         : {title} — Authen Dom | Late Night Soul R&B #Shorts #AfterNine\n"
        f"DESCRIPTION   : {title} (Track {num}) from AFTER NINE by Authen Dom (@authendom).\n"
        f"                Tap the Related Video link below to play the full 4K cinema experience.\n"
        f"                #AuthenDom #AfterNine #LateNightRnB #SoulRnB #RnBShorts #Shorts\n"
        f"RELATED VIDEO : {rel_vid}\n"
    )
    open(os.path.join(OUT_DIR, f"{num}_{slug}_SHORT_copy.txt"), "w", encoding="utf-8").write(card)
    print(f"  READY -> {out_mp4} ({sz_mb:.1f} MB)", flush=True)
    return card

def main():
    if "--wave" in sys.argv:
        guide = ["================================================================================",
                 "  AUTHEN DOM — AFTER NINE | 6-SHORT LAUNCH WAVE (UPLOAD VIA YOUTUBE ANDROID APP)",
                 "================================================================================\n"]
        for num, when, rel, angle in LAUNCH_WAVE:
            guide.append(f"--- {when} | {angle} ---")
            guide.append(render_short(num, None, 30.0, when, rel))
        guide_path = os.path.join(OUT_DIR, "After_Nine_Shorts_Upload_Guide.txt")
        open(guide_path, "w", encoding="utf-8").write("\n".join(guide))
        print(f"\n=== ALL 6 SHORTS + UPLOAD GUIDE READY IN: {OUT_DIR} ===")
        return

    if len(sys.argv) < 2 or sys.argv[1].zfill(2) not in TRACKS:
        raise SystemExit("Usage:\n  make_after_nine_short.py <01..12> [start_sec] [duration_sec=30]\n  make_after_nine_short.py --wave")
    num = sys.argv[1].zfill(2)
    start_ov = float(sys.argv[2]) if len(sys.argv) >= 3 else None
    dur_s = float(sys.argv[3]) if len(sys.argv) >= 4 else 30.0
    print(render_short(num, start_ov, dur_s))

if __name__ == "__main__":
    main()
