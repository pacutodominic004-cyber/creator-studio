#!/usr/bin/env python3
"""RunPod cloud worker for AFTER NINE 9:16 cinema Shorts (full multi-core lanczos + synced ASS)."""
import argparse, array, datetime, json, math, os, re, shutil, subprocess, sys, traceback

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

LAUNCH_META = {
    "10": ("Mon Dec 21, 5:30 PM EAT", "Authen Dom - AFTER NINE (Full Album)"),
    "01": ("Wed Dec 23, 5:30 PM EAT", "Authen Dom - Dance With Me Real Slow"),
    "02": ("Fri Dec 25, 5:30 PM EAT", "Authen Dom - Don't Go Inside Yet"),
    "07": ("Sun Dec 27, 5:30 PM EAT", "Authen Dom - AFTER NINE (Full Album)"),
    "05": ("Thu Dec 31, 5:30 PM EAT", "Authen Dom - Still Thinking Bout Last Night"),
    "12": ("Sun Jan 10, 5:30 PM EAT", "Authen Dom - AFTER NINE (Full Album)"),
}

REMOTE_OUT = "gdrive:Studio/exports/After_Nine_Shorts"
STATUS_REMOTE = "gdrive:Studio/inbox/.runpod_shorts_status.json"


def now_utc():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def write_status(status_local, job_id, stage, detail, outputs=None, error="", tb=""):
    payload = {
        "job_id": job_id,
        "pod_id": os.environ.get("RUNPOD_POD_ID", ""),
        "mode": "shorts",
        "stage": stage,
        "state": stage,
        "detail": detail,
        "remote_dir": REMOTE_OUT,
        "outputs": outputs or [],
        "error": error,
        "traceback": tb,
        "updated_at": now_utc(),
    }
    with open(status_local, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
        f.write("\n")
    try:
        subprocess.run(["rclone", "copyto", status_local, STATUS_REMOTE, "--retries", "3"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    except Exception:
        pass


def parse_ass_time(ts):
    h, m, s = ts.strip().split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def fmt_ass_time(sec):
    sec = max(0.0, sec)
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def ensure_shared_assets(cache_dir):
    os.makedirs(cache_dir, exist_ok=True)
    seal = os.path.join(cache_dir, "authen_dom_seal.png")
    subprocess.run(["rclone", "copyto", "gdrive:Studio/assets/authen_dom_seal.png", seal, "--retries", "4"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)

    font_b = os.path.join(cache_dir, "Montserrat-Bold.ttf")
    font_r = os.path.join(cache_dir, "Montserrat-Regular.ttf")
    got_mont = True
    for rem, loc, fb in [
        ("gdrive:Studio/assets/fonts/Montserrat-Bold.ttf", font_b, "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        ("gdrive:Studio/assets/fonts/Montserrat-Regular.ttf", font_r, "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ]:
        r = subprocess.run(["rclone", "copyto", rem, loc, "--retries", "4"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        if r.returncode != 0 or not os.path.isfile(loc):
            got_mont = False
            if os.path.isfile(fb):
                shutil.copy2(fb, loc)

    if got_mont and os.path.isfile(font_b):
        os.makedirs("/usr/local/share/fonts/authendom", exist_ok=True)
        for fn in (font_b, font_r):
            if os.path.isfile(fn):
                shutil.copy2(fn, os.path.join("/usr/local/share/fonts/authendom", os.path.basename(fn)))
        subprocess.run(["fc-cache", "-f"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        font_name = "Montserrat"
    else:
        font_name = "DejaVu Sans"

    print(f"[worker] Shared assets ready | seal={os.path.isfile(seal)} | font={font_name}", flush=True)
    return (seal if os.path.isfile(seal) else None), font_b, font_r, font_name


def index_drive_ass():
    idx = []
    for folder in ("gdrive:Studio/inbox", "gdrive:Studio/subs", "gdrive:Studio/exports"):
        p = subprocess.run(
            ["rclone", "lsf", "--files-only", "-R", folder, "--include", "*.ass"],
            capture_output=True, text=True
        )
        for ln in p.stdout.splitlines():
            rel = ln.strip()
            if rel.endswith(".ass"):
                idx.append((folder, rel))
    print(f"[worker] Indexed {len(idx)} .ass subtitle file(s) across Drive.", flush=True)
    return idx


def fetch_ass_for_slug(ass_index, slug, dest_path):
    sl = slug.lower()
    matches = [(folder, rel) for folder, rel in ass_index if sl in os.path.basename(rel).lower()]
    if not matches:
        return None
    matches.sort(key=lambda x: (0 if "styled" in x[1].lower() else 1, len(x[1])))
    folder, rel = matches[0]
    subprocess.run(["rclone", "copyto", f"{folder}/{rel}", dest_path, "--retries", "4"], check=True)
    return dest_path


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
    subprocess.run([
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        *inputs,
        "-filter_complex", vid_filter,
        "-map", "[vout]", "-map", "1:a",
        "-t", f"{dur_s:.2f}",
        "-af", f"afade=t=in:st=0:d=0.6,afade=t=out:st={max(0.5, dur_s - 1.2):.2f}:d=1.2",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18",
        "-maxrate", "4500k", "-bufsize", "9000k",
        "-r", "24", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "256k", "-ar", "48000",
        "-movflags", "+faststart", "-shortest", out_mp4
    ], check=True)


def render_track(num, dur_s, work_root, out_dir, cache_dir, shared, ass_index):
    slug, title = TRACKS[num]
    seal, font_b, font_r, font_name = shared
    work = os.path.join(work_root, f"short_{num}")
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work, exist_ok=True)

    wav = os.path.join(work, "master.wav")
    vid = os.path.join(work, "scene_a.mp4")

    print(f"\n================ SHORT #{num}: {title} ================", flush=True)
    subprocess.run(["rclone", "copyto", f"gdrive:Studio/inbox/{slug}_Master.wav", wav, "--retries", "5"], check=True)
    subprocess.run(["rclone", "copyto", f"gdrive:Studio/exports/After_Nine_Anim/{slug}_A_Anim.mp4", vid, "--retries", "5"], check=True)

    src_ass = fetch_ass_for_slug(ass_index, slug, os.path.join(work, "src.ass"))
    start_s = detect_best_hook(wav, dur_s, src_ass)
    v_ass = os.path.join(work, "vertical.ass")
    n_lines = build_vertical_ass(src_ass, v_ass, start_s, dur_s, font_name) if src_ass else 0
    print(f"  Hook: {start_s:.2f}s-{start_s + dur_s:.2f}s | Synced ASS lines: {n_lines}", flush=True)

    mp4_name = f"{num}_{slug}_SHORT_9x16.mp4"
    txt_name = f"{num}_{slug}_SHORT_copy.txt"
    out_mp4 = os.path.join(out_dir, mp4_name)
    out_txt = os.path.join(out_dir, txt_name)
    safe_title = title.upper().replace("\\", "\\\\").replace(":", "\\:").replace("'", "\u2019")

    def build_fc(use_ass):
        title_y = 1165 if use_ass else 1345
        fc = [
            "[0:v]scale=1080:1920:flags=lanczos:force_original_aspect_ratio=increase,"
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
            draws.append(f"ass=filename={v_ass}:fontsdir={cache_dir}")
        draws.append("format=yuv420p")
        fc.append(f"[{cur}]{','.join(draws)}[vout]")
        return ";".join(fc)

    inputs = ["-stream_loop", "-1", "-i", vid, "-ss", str(start_s), "-t", str(dur_s), "-i", wav]
    if seal:
        inputs += ["-i", seal]

    used_ass = bool(n_lines)
    try:
        run_encode(inputs, build_fc(used_ass), dur_s, out_mp4)
    except subprocess.CalledProcessError:
        if used_ass:
            print("  [WARN] ASS burn-in failed — retrying without ASS overlay.", flush=True)
            used_ass = False
            run_encode(inputs, build_fc(False), dur_s, out_mp4)
        else:
            raise

    sz_mb = os.path.getsize(out_mp4) / 1048576.0
    when, rel_vid = LAUNCH_META.get(num, ("5:30 PM EAT (Peak Audience Wave)", f"Authen Dom - AFTER NINE (Full Album) OR Authen Dom - {title}"))
    card = (
        f"FILE          : {mp4_name} ({sz_mb:.1f} MB | Hook: {start_s:.1f}s-{start_s + dur_s:.1f}s | ASS: {n_lines if used_ass else 0})\n"
        f"DROP WINDOW   : {when}\n"
        f"TITLE         : {title} — Authen Dom | Late Night Soul R&B #Shorts #AfterNine\n"
        f"DESCRIPTION   : {title} (Track {num}) from AFTER NINE by Authen Dom (@authendom).\n"
        f"                Tap the Related Video link below to play the full 4K cinema experience.\n"
        f"                #AuthenDom #AfterNine #LateNightRnB #SoulRnB #RnBShorts #Shorts\n"
        f"RELATED VIDEO : {rel_vid}\n"
    )
    open(out_txt, "w", encoding="utf-8").write(card)

    print(f"  READY -> {mp4_name} ({sz_mb:.1f} MB) | Uploading to {REMOTE_OUT}/...", flush=True)
    subprocess.run(["rclone", "copyto", out_mp4, f"{REMOTE_OUT}/{mp4_name}", "--retries", "5"], check=True)
    subprocess.run(["rclone", "copyto", out_txt, f"{REMOTE_OUT}/{txt_name}", "--retries", "5"], check=True)
    shutil.rmtree(work, ignore_errors=True)
    return [mp4_name, txt_name]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--job-id", required=True)
    ap.add_argument("--tracks", required=True, help="Comma-separated track numbers, e.g. 01,02,07,05,12")
    ap.add_argument("--dur", type=float, default=30.0)
    ap.add_argument("--work-root", default="/workspace/runpod_work")
    args = ap.parse_args()

    work_root = args.work_root
    out_dir = os.path.join(work_root, "out")
    cache_dir = os.path.join(work_root, "shared")
    status_local = os.path.join(work_root, ".runpod_shorts_status.json")
    os.makedirs(out_dir, exist_ok=True)

    nums = [t.strip().zfill(2) for t in args.tracks.split(",") if t.strip()]
    invalid = [n for n in nums if n not in TRACKS]
    if not nums or invalid:
        raise SystemExit(f"Invalid track list: {args.tracks}")

    outputs = []
    try:
        write_status(status_local, args.job_id, "running", f"Preparing assets for {len(nums)} Shorts ({','.join(nums)})")
        shared = ensure_shared_assets(cache_dir)
        ass_index = index_drive_ass()

        for i, num in enumerate(nums, 1):
            _, title = TRACKS[num]
            write_status(status_local, args.job_id, "rendering", f"[{i}/{len(nums)}] Track {num}: {title}", outputs)
            produced = render_track(num, args.dur, work_root, out_dir, cache_dir, shared, ass_index)
            outputs.extend(produced)

        write_status(status_local, args.job_id, "completed", f"Rendered & uploaded {len(nums)} Shorts cleanly", outputs)
        print(f"\n[worker] ALL {len(nums)} SHORTS RENDERED & UPLOADED TO {REMOTE_OUT}/", flush=True)
    except Exception as e:
        tb = traceback.format_exc()
        print(tb, file=sys.stderr, flush=True)
        write_status(status_local, args.job_id, "failed", f"Failed: {e}", outputs, str(e), tb)
        sys.exit(1)


if __name__ == "__main__":
    main()
