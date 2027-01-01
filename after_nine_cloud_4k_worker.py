#!/usr/bin/env python3
import json, math, os, shutil, subprocess, sys, time
from PIL import Image, ImageDraw, ImageFont

RCLONE_CONF = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("~/.config/rclone/rclone.conf")
assert os.path.exists(RCLONE_CONF), f"Missing rclone.conf at {RCLONE_CONF}"

REMOTE_STUDIO = "gdrive:Studio"
REMOTE_OUT    = f"{REMOTE_STUDIO}/exports/After_Nine_2160p"
W, H, K       = 3840, 2160, 2.0

# Auto-select the largest scratch disk (/workspace on RunPod, /tmp on Kaggle)
roots = [d for d in ("/workspace", "/tmp", "/content") if os.path.isdir(d)]
best_root = max(roots, key=lambda d: shutil.disk_usage(d).free)
WORK = os.path.join(best_root, "an_4k_cloud")
os.makedirs(WORK, exist_ok=True)

TRACKS = [
    ("01", "Dance_With_Me_Real_Slow",        "DANCE WITH ME REAL SLOW"),
    ("02", "Dont_Go_Inside_Yet",             "DON'T GO INSIDE YET"),
    ("03", "Come_Sit_Right_Here",            "COME SIT RIGHT HERE"),
    ("04", "Call_Me_When_Youre_Free",        "CALL ME WHEN YOU'RE FREE"),
    ("05", "Still_Thinking_Bout_Last_Night", "STILL THINKING BOUT LAST NIGHT"),
    ("06", "Slow_Down_For_Me",               "SLOW DOWN FOR ME"),
    ("07", "Say_My_Name_Again",              "SAY MY NAME AGAIN"),
    ("08", "Leave_Your_Coat_Right_Here",     "LEAVE YOUR COAT RIGHT HERE"),
    ("09", "You_Make_It_Easy",               "YOU MAKE IT EASY"),
    ("10", "Meet_Me_After_Nine",             "MEET ME AFTER NINE"),
    ("11", "Nobody_Knows_Me_Like_You",       "NOBODY KNOWS ME LIKE YOU"),
    ("12", "Stay_Right_Where_You_Are",       "STAY RIGHT WHERE YOU ARE"),
]

def rc(*args, capture=False):
    cmd = ["rclone", "--config", RCLONE_CONF, *args]
    if capture:
        return subprocess.check_output(cmd, text=True)
    subprocess.run(cmd, check=True)

def run_ff(cmd):
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if r.returncode != 0:
        print("FFMPEG ERROR:\n" + "\n".join(r.stderr.splitlines()[-25:]), flush=True)
        raise RuntimeError(f"FFmpeg failed with code {r.returncode}")

def get_dur(p):
    try:
        return float(subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", p], text=True
        ).strip())
    except Exception:
        return 0.0

def list_remote_out():
    try:
        fs = json.loads(rc("lsjson", f"{REMOTE_OUT}/", capture=True))
        return {f["Name"]: f["Size"] for f in fs}
    except Exception:
        return {}

def pick_encoder():
    cands = [
        ("p6",   ["-c:v", "h264_nvenc", "-preset", "p6", "-rc", "vbr", "-cq", "18", "-b:v", "0", "-profile:v", "high", "-pix_fmt", "yuv420p"],
                 ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "15", "-b:v", "0", "-pix_fmt", "yuv420p"]),
        ("p5",   ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "18", "-b:v", "0", "-profile:v", "high", "-pix_fmt", "yuv420p"],
                 ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "15", "-b:v", "0", "-pix_fmt", "yuv420p"]),
        ("slow", ["-c:v", "h264_nvenc", "-preset", "slow", "-rc", "vbr", "-cq", "18", "-b:v", "0", "-profile:v", "high", "-pix_fmt", "yuv420p"],
                 ["-c:v", "h264_nvenc", "-preset", "fast", "-rc", "vbr", "-cq", "15", "-b:v", "0", "-pix_fmt", "yuv420p"]),
        ("fast", ["-c:v", "h264_nvenc", "-preset", "fast", "-cq", "18", "-pix_fmt", "yuv420p"],
                 ["-c:v", "h264_nvenc", "-preset", "fast", "-cq", "15", "-pix_fmt", "yuv420p"]),
    ]
    for label, main_a, tmp_a in cands:
        r = subprocess.run([
            "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "color=black:s=256x256:d=0.1:r=24",
            *main_a, "-f", "null", "-"
        ], capture_output=True)
        if r.returncode == 0:
            print(f"ENCODER: GPU h264_nvenc (preset={label}, cq=18) | CPU cores: {os.cpu_count()}", flush=True)
            return "nvenc", main_a, tmp_a
    print(f"ENCODER: Multi-core CPU libx264 (veryfast, CRF 17, Level 5.1) | CPU cores: {os.cpu_count()}", flush=True)
    return (
        "cpu",
        ["-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-profile:v", "high", "-level:v", "5.1", "-pix_fmt", "yuv420p"],
        ["-c:v", "libx264", "-preset", "superfast", "-crf", "15", "-pix_fmt", "yuv420p"],
    )

def main():
    free_gb = shutil.disk_usage(WORK).free / 1073741824.0
    print(f"=== AFTER NINE 4K CLOUD WORKER | Work: {WORK} ({free_gb:.1f} GB free) ===", flush=True)
    enc_mode, enc_args, tmp_enc = pick_encoder()

    # 1) Pull fonts & AD Golden Vinyl Crescent Seal
    fonts_dir = os.path.join(WORK, "fonts")
    os.makedirs(fonts_dir, exist_ok=True)
    seal_p = os.path.join(WORK, "authen_dom_seal.png")
    rc("copyto", f"{REMOTE_STUDIO}/assets/authen_dom_seal.png", seal_p, "--retries", "5")
    for fn in ("Montserrat-Bold.ttf", "Montserrat-Regular.ttf"):
        rc("copyto", f"{REMOTE_STUDIO}/assets/fonts/{fn}", os.path.join(fonts_dir, fn), "--retries", "5")

    f_brand = ImageFont.truetype(os.path.join(fonts_dir, "Montserrat-Regular.ttf"), int(round(18 * K)))
    f_title = ImageFont.truetype(os.path.join(fonts_dir, "Montserrat-Bold.ttf"), int(round(26 * K)))

    # 2) Build native 4K feathered cinema overlay
    base_ov = os.path.join(WORK, "base_overlay_4k.png")
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    for y in range(int(round(130 * K))):
        a = int(95 * ((1.0 - y / (130.0 * K)) ** 2.0))
        if a > 0: d.line((0, y, W, y), fill=(4, 5, 9, a))
    y1, y2 = int(round(210 * K)), int(round(630 * K))
    for y in range(y1, y2 + 1):
        a = int(84 * (math.sin(math.pi * (y - y1) / float(y2 - y1)) ** 1.6))
        if a > 0: d.line((0, y, W, y), fill=(4, 5, 9, a))
    yb = int(round(850 * K))
    for y in range(yb, H):
        a = int(148 * (((y - yb) / float(H - yb)) ** 1.8))
        if a > 0: d.line((0, y, W, y), fill=(4, 5, 9, a))
    bar_h, bar_y = 8, H - 8
    d.rectangle((0, bar_y, W, H), fill=(255, 255, 255, 34))

    sp = int(round(54 * K))
    seal = Image.open(seal_p).convert("RGBA").resize((sp, sp), Image.Resampling.LANCZOS)
    r_c, g_c, b_c, a_c = seal.split()
    seal = Image.merge("RGBA", (r_c, g_c, b_c, a_c.point(lambda v: int(v * 0.88))))
    ov.alpha_composite(seal, (int(round(54 * K)), int(round(42 * K))))
    bx, by, bs = int(round(122 * K)), int(round(58 * K)), 3
    d.text((bx + bs, by + bs), "AUTHEN DOM   ·   AFTER NINE", font=f_brand, fill=(0, 0, 0, 190))
    d.text((bx, by), "AUTHEN DOM   ·   AFTER NINE", font=f_brand, fill=(242, 198, 118, 212))
    ov.save(base_ov)

    def make_track_ov(num, title, out_png):
        im = Image.open(base_ov).convert("RGBA")
        dr = ImageDraw.Draw(im)
        tx, ty, ts = int(round(64 * K)), int(round(992 * K)), 4
        lbl = f"{num}  ·  {title}"
        dr.text((tx + ts, ty + ts), lbl, font=f_title, fill=(0, 0, 0, 215))
        dr.text((tx, ty), lbl, font=f_title, fill=(246, 242, 235, 236))
        im.save(out_png)

    # 3) Render missing 4K singles (automatically skips 01-07 already on Drive)
    existing = list_remote_out()
    OW, OH, MX, MY, DX, DY = 3960, 2228, 60, 34, 44, 24
    FX = (
        "unsharp=5:5:0.45:3:3:0.0,"
        "eq=contrast=1.06:brightness='-0.025+0.011*sin(0.8976*t)+0.005*sin(1.7952*t)':saturation=1.07:eval=frame,"
        "vignette=0.70,noise=alls=4:allf=t,format=yuv420p"
    )

    t_all = time.time()
    for num, slug, title in TRACKS:
        fname = f"{slug}_CINEMA_2160p_FINAL.mp4"
        if existing.get(fname, 0) > 400 * 1048576:
            print(f"[{num}/12] SKIP (on Drive: {existing[fname]/1048576:.1f} MB) -> {slug}", flush=True)
            continue

        t0 = time.time()
        print(f"\n================ [{num}/12] RENDERING 4K ({enc_mode.upper()}): {slug} ================", flush=True)
        tdir = os.path.join(WORK, f"t_{num}")
        shutil.rmtree(tdir, ignore_errors=True)
        os.makedirs(tdir, exist_ok=True)

        wav = os.path.join(tdir, "master.wav")
        ass = os.path.join(tdir, "karaoke.ass")
        aa  = os.path.join(tdir, "a.mp4")
        ab  = os.path.join(tdir, "b.mp4")
        ovt = os.path.join(tdir, "ov.png")
        rc("copyto", f"{REMOTE_STUDIO}/inbox/{slug}_Master.wav", wav, "--retries", "5")
        rc("copyto", f"{REMOTE_STUDIO}/exports/{slug}_styled.ass", ass, "--retries", "5")
        rc("copyto", f"{REMOTE_STUDIO}/exports/After_Nine_Anim/{slug}_A_Anim.mp4", aa, "--retries", "5")
        rc("copyto", f"{REMOTE_STUDIO}/exports/After_Nine_Anim/{slug}_B_Anim.mp4", ab, "--retries", "5")
        make_track_ov(num, title, ovt)
        wd = get_dur(wav)
        assert wd > 30.0, f"Invalid WAV duration: {wd}"

        af, bf, abf, loop = [os.path.join(tdir, n) for n in ("af.mp4", "bf.mp4", "ab.mp4", "loop.mp4")]
        print("  -> [1/3] Building 28s 4K Dual-Scene Real-Camera Loop...", flush=True)
        run_ff(["ffmpeg","-nostdin","-hide_banner","-loglevel","error","-y","-stream_loop","-1","-i",aa,"-t","16","-vf",f"scale={OW}:{OH}:flags=lanczos:force_original_aspect_ratio=increase,crop={OW}:{OH},crop={W}:{H}:x='{MX}+{DX}*sin(t*0.42)':y='{MY}+{DY}*cos(t*0.33)',{FX}",*tmp_enc,"-r","24",af])
        run_ff(["ffmpeg","-nostdin","-hide_banner","-loglevel","error","-y","-stream_loop","-1","-i",ab,"-t","16","-vf",f"scale={OW}:{OH}:flags=lanczos:force_original_aspect_ratio=increase,crop={OW}:{OH},crop={W}:{H}:x='{MX}-{DX}*sin(t*0.38)':y='{MY}+{DY}*sin(t*0.29)',{FX}",*tmp_enc,"-r","24",bf])
        run_ff(["ffmpeg","-nostdin","-hide_banner","-loglevel","error","-y","-ss","2","-t","14","-i",af,"-i",bf,"-filter_complex","[0:v][1:v]xfade=transition=fade:duration=2.0:offset=12.0,format=yuv420p[ab]","-map","[ab]",*tmp_enc,"-r","24",abf])
        run_ff(["ffmpeg","-nostdin","-hide_banner","-loglevel","error","-y","-i",abf,"-t","2","-i",af,"-filter_complex","[0:v][1:v]xfade=transition=fade:duration=2.0:offset=26.0,format=yuv420p[v]","-map","[v]","-t","28",*tmp_enc,"-r","24",loop])

        print(f"  -> [2/3] Encoding final 4K master ({enc_mode.upper()}, 320k AAC)...", flush=True)
        out_mp4 = os.path.join(tdir, fname)
        fc = (
            f"[0:v][2:v]overlay=0:0[bgs];"
            f"[bgs][3:v]overlay=x='-{W}+{W}*(t/{wd:.3f})':y={bar_y}:shortest=1,"
            f"ass=filename={ass}:fontsdir={fonts_dir},format=yuv420p[vfinal]"
        )
        run_ff([
            "ffmpeg","-nostdin","-hide_banner","-loglevel","error","-y",
            "-stream_loop","-1","-i",loop,"-i",wav,"-i",ovt,
            "-f","lavfi","-i",f"color=c=0xF2C676@0.90:s={W}x{bar_h}:r=24",
            "-filter_complex",fc,"-map","[vfinal]","-map","1:a",
            *enc_args,"-r","24","-video_track_timescale","24000",
            "-c:a","aac","-b:a","320k","-ar","48000","-ac","2",
            "-movflags","+faststart","-shortest",out_mp4
        ])
        md = get_dur(out_mp4)
        assert abs(md - wd) <= 3.5, f"Duration mismatch: mp4={md}s vs wav={wd}s"

        sz = os.path.getsize(out_mp4) / 1048576.0
        print(f"  -> [3/3] Uploading {fname} ({sz:.1f} MB) to Google Drive...", flush=True)
        rc("copyto", out_mp4, f"{REMOTE_OUT}/{fname}", "--retries", "5")
        shutil.rmtree(tdir, ignore_errors=True)
        print(f"  DONE [{num}/12] -> {fname} ({sz:.1f} MB in {time.time()-t0:.1f}s)", flush=True)

    # 4) Video #13 lossless MPEG-TS stitch (runs automatically if >=36 GB scratch disk available)
    existing = list_remote_out()
    if existing.get("After_Nine_NonStop_Cinema_2160p.mp4", 0) > 8 * 1073741824:
        print("\nVideo #13 already uploaded on Drive — ALL DONE!", flush=True)
        return

    free_now = shutil.disk_usage(WORK).free / 1073741824.0
    if free_now < 36.0:
        print(f"\nALL 12/12 4K SINGLES UPLOADED! Scratch disk has {free_now:.1f} GB (<36 GB needed for ~16 GB Video #13 stitch).", flush=True)
        print("Finish Video #13 in 3 minutes by running Cell 4 on Colab CPU (or RunPod with 60 GB disk).", flush=True)
        return

    print(f"\n=== STITCHING VIDEO #13 (4K NON-STOP MIX | {free_now:.1f} GB free) ===", flush=True)
    ts_dir = os.path.join(WORK, "ts_stage")
    shutil.rmtree(ts_dir, ignore_errors=True)
    os.makedirs(ts_dir, exist_ok=True)
    concat_lines, chap_lines, cur_sec = [], [], 0.0

    for num, slug, title in TRACKS:
        fname = f"{slug}_CINEMA_2160p_FINAL.mp4"
        loc_mp4 = os.path.join(ts_dir, fname)
        ts_p = os.path.join(ts_dir, f"{num}_{slug}.ts")
        print(f"  -> Pulling & staging [{num}/12] lossless TS stream: {slug}", flush=True)
        rc("copyto", f"{REMOTE_OUT}/{fname}", loc_mp4, "--retries", "5")
        d = get_dur(loc_mp4)
        assert d > 60.0, f"Invalid duration on {fname}: {d}s"
        run_ff(["ffmpeg","-nostdin","-hide_banner","-loglevel","error","-y","-i",loc_mp4,"-c","copy","-bsf:v","h264_mp4toannexb","-f","mpegts",ts_p])
        os.remove(loc_mp4)
        concat_lines.append(f"file '{ts_p}'")
        mm, ss = divmod(int(round(cur_sec)), 60)
        nice = title.title().replace("'T", "'t").replace("'Re", "'re")
        chap_lines.append(f"{mm:02d}:{ss:02d} {nice}")
        cur_sec += d

    clist = os.path.join(WORK, "concat.txt")
    open(clist, "w", encoding="utf-8").write("\n".join(concat_lines) + "\n")
    mix_loc = os.path.join(WORK, "After_Nine_NonStop_Cinema_2160p.mp4")
    print("-> Merging 12 lossless TS streams into After_Nine_NonStop_Cinema_2160p.mp4...", flush=True)
    run_ff(["ffmpeg","-nostdin","-hide_banner","-loglevel","error","-y","-f","concat","-safe","0","-i",clist,"-c","copy","-bsf:a","aac_adtstoasc","-movflags","+faststart",mix_loc])
    shutil.rmtree(ts_dir, ignore_errors=True)

    chap_loc = os.path.join(WORK, "After_Nine_chapters_2160p.txt")
    open(chap_loc, "w", encoding="utf-8").write("\n".join(chap_lines) + "\n")

    msz = os.path.getsize(mix_loc) / 1073741824.0
    print(f"-> Uploading Video #13 ({msz:.2f} GB) + Chapters directly to Google Drive...", flush=True)
    rc("copyto", mix_loc, f"{REMOTE_OUT}/After_Nine_NonStop_Cinema_2160p.mp4", "--retries", "5")
    rc("copyto", chap_loc, f"{REMOTE_OUT}/After_Nine_chapters_2160p.txt", "--retries", "5")
    os.remove(mix_loc)

    print(f"\n=== ALL 13 4K MASTER VIDEOS COMPLETE in {(time.time()-t_all)/60:.1f} min! ===", flush=True)
    print("=== EXACT YOUTUBE CHAPTERS (DANCE WITH ME REAL SLOW AT 00:00) ===")
    print("\n".join(chap_lines), flush=True)

if __name__ == "__main__":
    main()
