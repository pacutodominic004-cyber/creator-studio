#!/usr/bin/env python3
import json, os

cell1 = r'''import os, shutil, subprocess
from google.colab import drive

if not os.path.ismount("/content/drive") and os.path.isdir("/content/drive"):
    shutil.rmtree("/content/drive", ignore_errors=True)
drive.mount("/content/drive", force_remount=False)

STUDIO  = "/content/drive/MyDrive/Studio"
INBOX   = f"{STUDIO}/inbox"
EXPORTS = f"{STUDIO}/exports"
ASSETS  = f"{STUDIO}/assets"
ANIM_D  = f"{EXPORTS}/After_Nine_Anim"
OUT_DIR = f"{EXPORTS}/After_Nine_2160p"
WORK    = "/content/an_4k"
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

print("=== [1/3] T4 GPU & NVENC HARDWARE ENCODER CHECK ===")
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
        print("OK: T4 GPU NVENC active -> preset=%s (cq=18 final / cq=15 loop)" % label)
        break

if ENC_MODE != "nvenc":
    ENC_ARGS = ["-c:v", "libx264", "-preset", "fast", "-crf", "17", "-profile:v", "high", "-pix_fmt", "yuv420p"]
    TMP_ENC  = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "15", "-pix_fmt", "yuv420p"]
    print("WARNING: NVENC not active! Switch Runtime -> Change runtime type -> T4 GPU before Cell 3.")

print("\n=== [2/3] STORAGE CHECK ===")
st_local = shutil.disk_usage("/content")
st_drive = shutil.disk_usage("/content/drive/MyDrive")
print("Colab local /content free: %.1f GB" % (st_local.free / 1073741824))
print("Google Drive free        : %.1f GB" % (st_drive.free / 1073741824))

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
    print("MISSING %d FILES:" % len(missing))
    for m in missing:
        print("  -", m)
    raise FileNotFoundError("Missing required Drive assets listed above.")
else:
    print("ALL 51 STUDIO ASSETS VERIFIED ON DRIVE — READY FOR 4K!")
'''

cell2 = r'''import math, os, shutil
from PIL import Image, ImageDraw

W, H = 3840, 2160
K = H / 1080.0

FONTS_LOCAL = f"{WORK}/fonts"
os.makedirs(FONTS_LOCAL, exist_ok=True)
for fn in ("Montserrat-Bold.ttf", "Montserrat-Regular.ttf"):
    shutil.copy2(f"{ASSETS}/fonts/{fn}", f"{FONTS_LOCAL}/{fn}")

BOLD_TTF  = f"{FONTS_LOCAL}/Montserrat-Bold.ttf"
REG_TTF   = f"{FONTS_LOCAL}/Montserrat-Regular.ttf"
BRAND_TXT = f"{WORK}/brand.txt"
with open(BRAND_TXT, "w", encoding="utf-8") as f:
    f.write("AUTHEN DOM   ·   AFTER NINE")

OVERLAY_4K = f"{WORK}/after_nine_overlay_4k.png"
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

BAR_H = 8
BAR_Y = H - BAR_H
d.rectangle((0, BAR_Y, W, H), fill=(255, 255, 255, 34))

seal_px = int(round(54 * K))
seal = Image.open(f"{ASSETS}/authen_dom_seal.png").convert("RGBA").resize((seal_px, seal_px), Image.Resampling.LANCZOS)
r, g, b, al = seal.split()
seal = Image.merge("RGBA", (r, g, b, al.point(lambda v: int(v * 0.88))))
ov.alpha_composite(seal, (int(round(54 * K)), int(round(42 * K))))
ov.save(OVERLAY_4K)

print("Native 4K feathered cinema overlay built -> %s (%dx%d)" % (OVERLAY_4K, W, H))
'''

cell3 = r'''import os, shutil, subprocess, time

OW, OH = 3960, 2228
MX, MY = (OW - W) // 2, (OH - H) // 2
DX, DY = 44, 24

FX = (
    "unsharp=5:5:0.45:3:3:0.0,"
    "eq=contrast=1.06:brightness='-0.025+0.011*sin(0.8976*t)+0.005*sin(1.7952*t)':saturation=1.07:eval=frame,"
    "vignette=0.70,noise=alls=4:allf=t,format=yuv420p"
)

if ENC_MODE != "nvenc":
    print("STOPPING: CPU encoder detected. Switch Runtime -> Change runtime type -> T4 GPU, then re-run from Cell 1.")
    raise RuntimeError("T4 GPU NVENC required for fast 4K encoding.")

t_batch_start = time.time()

for num, slug, title in TRACKS:
    dst_mp4 = f"{OUT_DIR}/{slug}_CINEMA_2160p_FINAL.mp4"
    wav_drv = f"{INBOX}/{slug}_Master.wav"
    wd = get_dur(wav_drv)

    if os.path.exists(dst_mp4) and abs(get_dur(dst_mp4) - wd) <= 3.5:
        sz = os.path.getsize(dst_mp4) / 1048576.0
        print("[%s/12] SKIP (complete: %.1f MB) -> %s" % (num, sz, slug), flush=True)
        continue

    t0 = time.time()
    print("\n================ [%s/12] RENDERING 4K (2160p): %s ================" % (num, slug), flush=True)
    tdir = f"{WORK}/{slug}"
    shutil.rmtree(tdir, ignore_errors=True)
    os.makedirs(tdir, exist_ok=True)

    wav = f"{tdir}/master.wav"
    ass = f"{tdir}/karaoke.ass"
    aa  = f"{tdir}/scene_a.mp4"
    ab  = f"{tdir}/scene_b.mp4"
    shutil.copy2(wav_drv, wav)
    shutil.copy2(f"{EXPORTS}/{slug}_styled.ass", ass)
    shutil.copy2(f"{ANIM_D}/{slug}_A_Anim.mp4", aa)
    shutil.copy2(f"{ANIM_D}/{slug}_B_Anim.mp4", ab)

    af, bf, abf, loop = f"{tdir}/af.mp4", f"{tdir}/bf.mp4", f"{tdir}/ab.mp4", f"{tdir}/loop28s.mp4"

    print("  -> [1/2] Building seamless 28s 4K Dual-Scene Real-Camera Loop...", flush=True)
    subprocess.run([
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-stream_loop", "-1", "-i", aa, "-t", "16",
        "-vf", f"scale={OW}:{OH}:flags=lanczos:force_original_aspect_ratio=increase,crop={OW}:{OH},crop={W}:{H}:x='{MX}+{DX}*sin(t*0.42)':y='{MY}+{DY}*cos(t*0.33)',{FX}",
        *TMP_ENC, "-r", "24", af
    ], check=True)

    subprocess.run([
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-stream_loop", "-1", "-i", ab, "-t", "16",
        "-vf", f"scale={OW}:{OH}:flags=lanczos:force_original_aspect_ratio=increase,crop={OW}:{OH},crop={W}:{H}:x='{MX}-{DX}*sin(t*0.38)':y='{MY}+{DY}*sin(t*0.29)',{FX}",
        *TMP_ENC, "-r", "24", bf
    ], check=True)

    subprocess.run([
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-ss", "2", "-t", "14", "-i", af, "-i", bf,
        "-filter_complex", "[0:v][1:v]xfade=transition=fade:duration=2.0:offset=12.0,format=yuv420p[ab]",
        "-map", "[ab]", *TMP_ENC, "-r", "24", abf
    ], check=True)

    subprocess.run([
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-i", abf, "-t", "2", "-i", af,
        "-filter_complex", "[0:v][1:v]xfade=transition=fade:duration=2.0:offset=26.0,format=yuv420p[v]",
        "-map", "[v]", "-t", "28", *TMP_ENC, "-r", "24", loop
    ], check=True)

    print("  -> [2/2] Encoding final 4K master (NVENC cq=18, 320k AAC)...", flush=True)
    title_txt = f"{tdir}/title.txt"
    with open(title_txt, "w", encoding="utf-8") as f:
        f.write(f"{num}  ·  {title}")

    tmp_out = f"{tdir}/final_4k.mp4"
    fc = (
        f"[0:v][2:v]overlay=0:0,"
        f"drawtext=fontfile='{REG_TTF}':textfile='{BRAND_TXT}':fontcolor=0xF2C676@0.82:fontsize=36:x=244:y=120:shadowcolor=black@0.75:shadowx=2:shadowy=2,"
        f"drawtext=fontfile='{BOLD_TTF}':textfile='{title_txt}':fontcolor=0xF6F2EB@0.92:fontsize=52:x=128:y=1992:shadowcolor=black@0.85:shadowx=3:shadowy=3[bgs];"
        f"[bgs][3:v]overlay=x='-{W}+{W}*(t/{wd:.3f})':y={BAR_Y}:shortest=1,"
        f"ass=filename={ass}:fontsdir={FONTS_LOCAL},format=yuv420p[vfinal]"
    )

    subprocess.run([
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-stream_loop", "-1", "-i", loop,
        "-i", wav,
        "-i", OVERLAY_4K,
        "-f", "lavfi", "-i", f"color=c=0xF2C676@0.90:s={W}x{BAR_H}:r=24",
        "-filter_complex", fc,
        "-map", "[vfinal]", "-map", "1:a",
        *ENC_ARGS, "-r", "24", "-video_track_timescale", "24000",
        "-c:a", "aac", "-b:a", "320k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart", "-shortest", tmp_out
    ], check=True)

    shutil.copy2(tmp_out, dst_mp4)
    shutil.rmtree(tdir, ignore_errors=True)
    dt = time.time() - t0
    sz = os.path.getsize(dst_mp4) / 1048576.0
    print("  DONE [%s/12] -> %s (%.1f MB in %.1fs)" % (num, os.path.basename(dst_mp4), sz, dt), flush=True)

print("\nALL 12 4K TRACKS COMPLETE in %.1f minutes!" % ((time.time() - t_batch_start) / 60.0))
'''

cell4 = r'''import os, shutil, subprocess, time

concat_path = f"{WORK}/after_nine_concat.txt"
mix_local   = f"{WORK}/After_Nine_NonStop_Cinema_2160p.mp4"
mix_drive   = f"{OUT_DIR}/After_Nine_NonStop_Cinema_2160p.mp4"
chap_drive  = f"{OUT_DIR}/After_Nine_chapters_2160p.txt"

concat_lines, chap_lines, cur_sec = [], [], 0.0

for num, slug, title in TRACKS:
    p = f"{OUT_DIR}/{slug}_CINEMA_2160p_FINAL.mp4"
    assert os.path.exists(p), f"Missing finished 4K track: {p}"
    d = get_dur(p)
    assert d > 60.0, f"Invalid duration on {p}: {d}s"
    concat_lines.append("file '%s'" % p)
    mm, ss = divmod(int(round(cur_sec)), 60)
    nice = title.title().replace("'T", "'t").replace("'Re", "'re")
    chap_lines.append("%02d:%02d %s" % (mm, ss, nice))
    cur_sec += d

with open(concat_path, "w", encoding="utf-8") as f:
    f.write("\n".join(concat_lines) + "\n")

print("-> Losslessly stitching Video #13 (4K Non-Stop Cinema Mix)...", flush=True)
subprocess.run([
    "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
    "-f", "concat", "-safe", "0", "-i", concat_path,
    "-c", "copy", "-movflags", "+faststart", mix_local
], check=True)

print("-> Copying Video #13 to Google Drive (please wait)...", flush=True)
shutil.copy2(mix_local, mix_drive)
with open(chap_drive, "w", encoding="utf-8") as f:
    f.write("\n".join(chap_lines) + "\n")

os.sync()
os.remove(mix_local)
print("Waiting 25s for Google Drive sync buffer to settle...", flush=True)
time.sleep(25)

print("\n=== FINAL 4K ALBUM VERIFICATION (MyDrive/Studio/exports/After_Nine_2160p) ===")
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
        "colab": {"provenance": [], "gpuType": "T4"},
        "kernelspec": {"name": "python3", "display_name": "Python 3"},
        "accelerator": "GPU"
    },
    "cells": [make_cell(cell1), make_cell(cell2), make_cell(cell3), make_cell(cell4)]
}

out_nb = os.path.expanduser("~/studio/tmp/Colab_After_Nine_4K_Studio.ipynb")
os.makedirs(os.path.dirname(out_nb), exist_ok=True)
with open(out_nb, "w", encoding="utf-8") as f:
    json.dump(nb, f, indent=2)
print("Built 4-cell 4K Colab Notebook ->", out_nb)
