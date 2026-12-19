import glob, os, subprocess, sys

AUDIO = "/content/drive/MyDrive/Studio/inbox/authen_dom_32min_mix.m4a"
ASSETS = "/content/drive/MyDrive/Studio/assets"
OUT = "/content/drive/MyDrive/Studio/exports/Authen_Dom_32Min_Late_Night_RnB_Mix.mp4"
PICK = sys.argv[1] if len(sys.argv) > 1 else ""

files = sorted(glob.glob(f"{ASSETS}/*"))
print("Assets found:", [os.path.basename(f) for f in files])

if PICK:
    bg = os.path.join(ASSETS, PICK)
else:
    vids = [f for f in files if f.lower().endswith((".mp4",".mov",".webm"))]
    imgs = [f for f in files if f.lower().endswith((".png",".jpg",".jpeg"))]
    bg = vids[0] if vids else (imgs[0] if imgs else None)

assert bg and os.path.exists(bg), "No background loop or image in Studio/assets!"
assert os.path.exists(AUDIO), "Missing mix audio! Run build_mix.py and spush first."
print("Using:", os.path.basename(bg))

is_img = bg.lower().endswith((".png",".jpg",".jpeg"))
src = ["-loop","1","-framerate","24","-i",bg] if is_img else ["-stream_loop","-1","-i",bg]
vf = "scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,vignette=PI/5,format=yuv420p"

def encode(gpu=True):
    vc = ["-c:v","h264_nvenc","-preset","p4","-cq","22"] if gpu else ["-c:v","libx264","-preset","veryfast","-crf","22"]
    return subprocess.run(["ffmpeg","-y",*src,"-i",AUDIO,"-vf",vf,*vc,"-c:a","copy","-shortest","-movflags","+faststart",OUT])

if encode(True).returncode != 0:
    print("Falling back to libx264...")
    encode(False).check_returncode()
print("Rendered ->", OUT)
