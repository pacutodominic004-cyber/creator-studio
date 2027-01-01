#!/usr/bin/env python3
import json, os, sys

res_tag = sys.argv[1] if len(sys.argv) > 1 else "2160p"
if res_tag not in ("1440p", "2160p"):
    raise SystemExit("Usage: make_after_nine_hq_nb.py [1440p|2160p]")

cell1 = r'''import os, shutil, subprocess
from google.colab import drive

RES_TAG = "__RES_TAG__"
W, H = (3840, 2160) if RES_TAG == "2160p" else (2560, 1440)
K = H / 1080.0

if not os.path.ismount("/content/drive") and os.path.isdir("/content/drive"):
    shutil.rmtree("/content/drive", ignore_errors=True)
drive.mount("/content/drive", force_remount=False)

STUDIO  = "/content/drive/MyDrive/Studio"
INBOX   = f"{STUDIO}/inbox"
EXPORTS = f"{STUDIO}/exports"
ASSETS  = f"{STUDIO}/assets"
ANIM_D  = f"{EXPORTS}/After_Nine_Anim"
OUT_DIR = f"{EXPORTS}/After_Nine_{RES_TAG}"
WORK    = f"/content/an_{RES_TAG}"
os.makedirs(WORK, exist_ok=True)
os.makedirs(OUT_DIR, exist_ok=True)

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

def get_dur(p):
    try:
        return float(subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", p], text=True
        ).strip())
    except Exception:
        return 0.0

def run_ff(cmd):
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if r.returncode != 0:
        print("FFMPEG ERROR:\n" + "\n".join(r.stderr.splitlines()[-25:]))
        raise RuntimeError("FFmpeg exited with code %d" % r.returncode)

print("=== [1/3] ENCODER & RESOLUTION CHECK (%s: %dx%d) ===" % (RES_TAG, W, H))
ENC_MODE, ENC_ARGS, TMP_ENC = "cpu", None, None
nvenc_candidates = [
    ("p6",   ["-c:v", "h264_nvenc", "-preset", "p6", "-rc", "vbr", "-cq", "18", "-b:v", "0", "-profile:v", "high", "-pix_fmt", "yuv420p"],
             ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "15", "-b:v", "0", "-pix_fmt", "yuv420p"]),
    ("p5",   ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "18", "-b:v", "0", "-profile:v", "high", "-pix_fmt", "yuv420p"],
             ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "15", "-b:v", "0", "-pix_fmt", "yuv420p"]),
    ("slow", ["-c:v", "h264_nvenc", "-preset", "slow", "-rc", "vbr", "-cq", "18", "-b:v", "0", "-profile:v", "high", "-pix_fmt", "yuv420p"],
             ["-c:v", "h264_nvenc", "-preset", "fast", "-rc", "vbr", "-cq", "15", "-b:v", "0", "-pix_fmt", "yuv420p"]),
    ("fast", ["-c:v", "h264_nvenc", "-preset", "fast", "-cq", "18", "-pix_fmt", "yuv420p"],
             ["-c:v", "h264_nvenc", "-preset", "fast", "-cq", "15", "-pix_fmt", "yuv420p"]),
]
for label, main_a, tmp_a in nvenc_candidates:
    r = subprocess.run([
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "color=black:s=256x256:d=0.1:r=24",
        *main_a, "-f", "null", "-"
    ], capture_output=True)
    if r.returncode == 0:
        ENC_MODE, ENC_ARGS, TMP_ENC = "nvenc", main_a, tmp_a
        print("OK: GPU Hardware Encoder active -> h264_nvenc (preset=%s, cq=18)" % label)
        break

if ENC_MODE != "nvenc":
    ENC_ARGS = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-profile:v", "high", "-level:v", "5.1", "-pix_fmt", "yuv420p"]
    TMP_ENC  = ["-c:v", "libx264", "-preset", "superfast", "-crf", "15", "-pix_fmt", "yuv420p"]
    print("OK: CPU Encoder active -> libx264 (veryfast, CRF 17, %d cores, resumable per track)" % (os.cpu_count() or 2))

print("\n=== [2/3] STORAGE CHECK ===")
print("Colab local free : %.1f GB" % (shutil.disk_usage("/content").free / 1073741824))
print("Google Drive free: %.1f GB" % (shutil.disk_usage("/content/drive/MyDrive").free / 1073741824))

print("\n=== [3/3] PREFLIGHT ASSET CHECK (ALL 51 FILES) ===")
missing = []
for req in [
    f"{ASSETS}/authen_dom_seal.png",
    f"{ASSETS}/fonts/Montserrat-Bold.ttf",
    f"{ASSETS}/fonts/Montserrat-Regular.ttf",
]:
    if not os.path.exists(req):
        missing.append(req)
for num, slug, title in TRACKS:
    for req in [
        f"{INBOX}/{slug}_Master.wav",
        f"{EXPORTS}/{slug}_styled.ass",
        f"{ANIM_D}/{slug}_A_Anim.mp4",
        f"{ANIM_D}/{slug}_B_Anim.mp4",
    ]:
        if not os.path.exists(req):
            missing.append(req)
if missing:
    for m in missing:
        print("  MISSING:", m)
    raise FileNotFoundError("Missing %d required Drive files." % len(missing))
print("ALL 51 STUDIO ASSETS VERIFIED — READY TO RENDER %s!" % RES_TAG)
'''.replace("__RES_TAG__", res_tag)

cell2 = r'''import math, os, shutil
from PIL import Image, ImageDraw, ImageFont

FONTS_LOCAL = f"{WORK}/fonts"
os.makedirs(FONTS_LOCAL, exist_ok=True)
for fn in ("Montserrat-Bold.ttf", "Montserrat-Regular.ttf"):
    shutil.copy2(f"{ASSETS}/fonts/{fn}", f"{FONTS_LOCAL}/{fn}")

BOLD_TTF = f"{FONTS_LOCAL}/Montserrat-Bold.ttf"
REG_TTF  = f"{FONTS_LOCAL}/Montserrat-Regular.ttf"
F_BRAND  = ImageFont.truetype(REG_TTF, int(round(18 * K)))
F_TITLE  = ImageFont.truetype(BOLD_TTF, int(round(26 * K)))

BASE_OV = f"{WORK}/base_overlay_{RES_TAG}.png"
ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
d = ImageDraw.Draw(ov)

top_h = int(round(130 * K))
for y in range(top_h):
    a = int(95 * ((1.0 - y / float(top_h)) ** 2.0))
    if a > 0:
        d.line((0, y, W, y), fill=(4, 5, 9, a))

y1, y2 = int(round(210 * K)), int(round(630 * K))
for y in range(y1, y2 + 1):
    u = (y - y1) / float(y2 - y1)
    a = int(84 * (math.sin(math.pi * u) ** 1.6))
    if a > 0:
        d.line((0, y, W, y), fill=(4, 5, 9, a))

yb = int(round(850 * K))
for y in range(yb, H):
    a = int(148 * (((y - yb) / float(H - yb)) ** 1.8))
    if a > 0:
        d.line((0, y, W, y), fill=(4, 5, 9, a))

BAR_H = max(4, (int(round(4 * K)) // 2) * 2)
BAR_Y = H - BAR_H
d.rectangle((0, BAR_Y, W, H), fill=(255, 255, 255, 34))

seal_px = int(round(54 * K))
seal = Image.open(f"{ASSETS}/authen_dom_seal.png").convert("RGBA").resize((seal_px, seal_px), Image.Resampling.LANCZOS)
r, g, b, al = seal.split()
seal = Image.merge("RGBA", (r, g, b, al.point(lambda v: int(v * 0.88))))
ov.alpha_composite(seal, (int(round(54 * K)), int(round(42 * K))))

# Pre-bake static top-left brand text (eliminates per-frame drawtext overhead)
bx, by = int(round(122 * K)), int(round(58 * K))
bs = max(1, int(round(1.5 * K)))
d.text((bx + bs, by + bs), "AUTHEN DOM   ·   AFTER NINE", font=F_BRAND, fill=(0, 0, 0, 190))
d.text((bx, by), "AUTHEN DOM   ·   AFTER NINE", font=F_BRAND, fill=(242, 198, 118, 212))
ov.save(BASE_OV)

def make_track_overlay(num, title, out_png):
    im = Image.open(BASE_OV).convert("RGBA")
    dr = ImageDraw.Draw(im)
    tx, ty = int(round(64 * K)), int(round(992 * K))
    ts = max(2, int(round(2.0 * K)))
    label = f"{num}  ·  {title}"
    dr.text((tx + ts, ty + ts), label, font=F_TITLE, fill=(0, 0, 0, 215))
    dr.text((tx, ty), label, font=F_TITLE, fill=(246, 242, 235, 236))
    im.save(out_png)

print("Native %s (%dx%d) cinema overlay & Pillow HUD builder ready!" % (RES_TAG, W, H))
'''

cell3 = r'''import os, shutil, time

OW = (int(round(W * 1.03125)) // 2) * 2
OH = (int(round(H * 1.03125)) // 2) * 2
MX, MY = (OW - W) // 2, (OH - H) // 2
DX, DY = int(round(MX * 0.72)), int(round(MY * 0.70))

FX = (
    "unsharp=5:5:0.45:3:3:0.0,"
    "eq=contrast=1.06:brightness='-0.025+0.011*sin(0.8976*t)+0.005*sin(1.7952*t)':saturation=1.07:eval=frame,"
    "vignette=0.70,noise=alls=4:allf=t,format=yuv420p"
)

t_batch_start = time.time()
rendered_times = []

for idx, (num, slug, title) in enumerate(TRACKS, 1):
    dst_mp4 = f"{OUT_DIR}/{slug}_CINEMA_{RES_TAG}_FINAL.mp4"
    wav_drv = f"{INBOX}/{slug}_Master.wav"
    wd = get_dur(wav_drv)

    if os.path.exists(dst_mp4) and abs(get_dur(dst_mp4) - wd) <= 3.5:
        sz = os.path.getsize(dst_mp4) / 1048576.0
        print("[%s/12] SKIP (complete: %.1f MB) -> %s" % (num, sz, slug), flush=True)
        continue

    t0 = time.time()
    print("\n================ [%s/12] RENDERING %s (%s): %s ================" % (num, RES_TAG, ENC_MODE.upper(), slug), flush=True)
    tdir = f"{WORK}/{slug}"
    shutil.rmtree(tdir, ignore_errors=True)
    os.makedirs(tdir, exist_ok=True)

    wav = f"{tdir}/master.wav"
    ass = f"{tdir}/karaoke.ass"
    aa  = f"{tdir}/scene_a.mp4"
    ab  = f"{tdir}/scene_b.mp4"
    ov_track = f"{tdir}/overlay_track.png"
    shutil.copy2(wav_drv, wav)
    shutil.copy2(f"{EXPORTS}/{slug}_styled.ass", ass)
    shutil.copy2(f"{ANIM_D}/{slug}_A_Anim.mp4", aa)
    shutil.copy2(f"{ANIM_D}/{slug}_B_Anim.mp4", ab)
    make_track_overlay(num, title, ov_track)

    af, bf, abf, loop = f"{tdir}/af.mp4", f"{tdir}/bf.mp4", f"{tdir}/ab.mp4", f"{tdir}/loop28s.mp4"

    print("  -> [1/2] Building seamless 28s %s Dual-Scene Real-Camera Loop..." % RES_TAG, flush=True)
    run_ff([
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-stream_loop", "-1", "-i", aa, "-t", "16",
        "-vf", f"scale={OW}:{OH}:flags=lanczos:force_original_aspect_ratio=increase,crop={OW}:{OH},crop={W}:{H}:x='{MX}+{DX}*sin(t*0.42)':y='{MY}+{DY}*cos(t*0.33)',{FX}",
        *TMP_ENC, "-r", "24", af
    ])
    run_ff([
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-stream_loop", "-1", "-i", ab, "-t", "16",
        "-vf", f"scale={OW}:{OH}:flags=lanczos:force_original_aspect_ratio=increase,crop={OW}:{OH},crop={W}:{H}:x='{MX}-{DX}*sin(t*0.38)':y='{MY}+{DY}*sin(t*0.29)',{FX}",
        *TMP_ENC, "-r", "24", bf
    ])
    run_ff([
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-ss", "2", "-t", "14", "-i", af, "-i", bf,
        "-filter_complex", "[0:v][1:v]xfade=transition=fade:duration=2.0:offset=12.0,format=yuv420p[ab]",
        "-map", "[ab]", *TMP_ENC, "-r", "24", abf
    ])
    run_ff([
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-i", abf, "-t", "2", "-i", af,
        "-filter_complex", "[0:v][1:v]xfade=transition=fade:duration=2.0:offset=26.0,format=yuv420p[v]",
        "-map", "[v]", "-t", "28", *TMP_ENC, "-r", "24", loop
    ])

    print("  -> [2/2] Encoding final %s master (%s, 320k AAC)..." % (RES_TAG, ENC_MODE.upper()), flush=True)
    tmp_out = f"{tdir}/final.mp4"
    fc = (
        f"[0:v][2:v]overlay=0:0[bgs];"
        f"[bgs][3:v]overlay=x='-{W}+{W}*(t/{wd:.3f})':y={BAR_Y}:shortest=1,"
        f"ass=filename={ass}:fontsdir={FONTS_LOCAL},format=yuv420p[vfinal]"
    )
    run_ff([
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-stream_loop", "-1", "-i", loop,
        "-i", wav,
        "-i", ov_track,
        "-f", "lavfi", "-i", f"color=c=0xF2C676@0.90:s={W}x{BAR_H}:r=24",
        "-filter_complex", fc,
        "-map", "[vfinal]", "-map", "1:a",
        *ENC_ARGS, "-r", "24", "-video_track_timescale", "24000",
        "-c:a", "aac", "-b:a", "320k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart", "-shortest", tmp_out
    ])

    shutil.copy2(tmp_out, dst_mp4)
    shutil.rmtree(tdir, ignore_errors=True)
    dt = time.time() - t0
    rendered_times.append(dt)
    rem = len(TRACKS) - idx
    eta_min = (sum(rendered_times) / len(rendered_times)) * rem / 60.0
    sz = os.path.getsize(dst_mp4) / 1048576.0
    print("  DONE [%s/12] -> %s (%.1f MB in %.1fs | Est. remaining: ~%.1f min)" % (
        num, os.path.basename(dst_mp4), sz, dt, eta_min), flush=True)

print("\nALL 12 %s TRACKS COMPLETE in %.1f minutes!" % (RES_TAG, (time.time() - t_batch_start) / 60.0))
'''

cell4 = r'''import os, shutil, time

concat_path = f"{WORK}/after_nine_concat.txt"
mix_local   = f"{WORK}/After_Nine_NonStop_Cinema_{RES_TAG}.mp4"
mix_drive   = f"{OUT_DIR}/After_Nine_NonStop_Cinema_{RES_TAG}.mp4"
chap_drive  = f"{OUT_DIR}/After_Nine_chapters_{RES_TAG}.txt"

ts_dir = f"{WORK}/ts_stage"
shutil.rmtree(ts_dir, ignore_errors=True)
os.makedirs(ts_dir, exist_ok=True)
concat_lines, chap_lines, cur_sec = [], [], 0.0
for num, slug, title in TRACKS:
    p = f"{OUT_DIR}/{slug}_CINEMA_{RES_TAG}_FINAL.mp4"
    assert os.path.exists(p), f"Missing finished {RES_TAG} track: {p}"
    d = get_dur(p)
    assert d > 60.0, f"Invalid duration on {p}: {d}s"
    ts_p = f"{ts_dir}/{num}_{slug}.ts"
    print("  -> Staging [%s/12] lossless TS stream (preserves NVENC/x264 headers)..." % num, flush=True)
    run_ff([
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-i", p, "-c", "copy", "-bsf:v", "h264_mp4toannexb", "-f", "mpegts", ts_p
    ])
    concat_lines.append("file '%s'" % ts_p)
    mm, ss = divmod(int(round(cur_sec)), 60)
    nice = title.title().replace("'T", "'t").replace("'Re", "'re")
    chap_lines.append("%02d:%02d %s" % (mm, ss, nice))
    cur_sec += d

with open(concat_path, "w", encoding="utf-8") as f:
    f.write("\n".join(concat_lines) + "\n")

print("-> Losslessly stitching Video #13 (%s Non-Stop Cinema Mix)..." % RES_TAG, flush=True)
run_ff([
    "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
    "-f", "concat", "-safe", "0", "-i", concat_path,
    "-c", "copy", "-bsf:a", "aac_adtstoasc", "-movflags", "+faststart", mix_local
])
shutil.rmtree(ts_dir, ignore_errors=True)

print("-> Copying Video #13 to Google Drive (please wait)...", flush=True)
shutil.copy2(mix_local, mix_drive)
with open(chap_drive, "w", encoding="utf-8") as f:
    f.write("\n".join(chap_lines) + "\n")

os.sync()
os.remove(mix_local)
print("Waiting 25s for Google Drive sync buffer to settle...", flush=True)
time.sleep(25)

print("\n=== FINAL %s ALBUM VERIFICATION (MyDrive/Studio/exports/After_Nine_%s) ===" % (RES_TAG, RES_TAG))
tot_bytes = 0
for fn in sorted(os.listdir(OUT_DIR)):
    fp = os.path.join(OUT_DIR, fn)
    sz = os.path.getsize(fp)
    tot_bytes += sz
    print("  %7.1f MB | %s" % (sz / 1048576.0, fn))

print("\nTOTAL: %.2f GB | Non-Stop Mix Runtime: %d min %02d sec" % (
    tot_bytes / 1073741824.0, int(cur_sec) // 60, int(cur_sec) % 60
))
print("\n=== EXACT YOUTUBE CHAPTERS (DANCE WITH ME REAL SLOW AT 00:00) ===")
print("\n".join(chap_lines))
'''

def make_cell(src):
    return {
        "cell_type": "code",
        "execution_count": None,
        "metadata": {},
        "outputs": [],
        "source": [line + "\n" for line in src.splitlines()]
    }

nb = {
    "nbformat": 4,
    "nbformat_minor": 0,
    "metadata": {
        "colab": {"provenance": []},
        "kernelspec": {"name": "python3", "display_name": "Python 3"}
    },
    "cells": [make_cell(cell1), make_cell(cell2), make_cell(cell3), make_cell(cell4)]
}

out_name = f"Colab_After_Nine_{res_tag}_Universal.ipynb"
out_nb = os.path.expanduser(f"~/studio/tmp/{out_name}")
os.makedirs(os.path.dirname(out_nb), exist_ok=True)
with open(out_nb, "w", encoding="utf-8") as f:
    json.dump(nb, f, indent=2)
print("Built Universal %s Notebook -> %s" % (res_tag, out_nb))
