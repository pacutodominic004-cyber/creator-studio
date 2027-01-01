#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

TMP="$HOME/studio/tmp"
ANIM_LOCAL="$HOME/studio/assets/after_nine_anim"
NB_LOCAL="$TMP/Colab_After_Nine_Animate.ipynb"
NB_REMOTE="gdrive:Studio/Colab_After_Nine_Animate.ipynb"
STATUS_REMOTE="gdrive:Studio/inbox/.after_nine_anim_status.json"
STATUS_LOCAL="$TMP/.after_nine_anim_status.json"
JOB_ID="afternine_anim_$(date -u +%Y%m%d_%H%M%S)"
mkdir -p "$TMP" "$ANIM_LOCAL"

printf '{"job_id":"%s","stage":"queued","detail":"Waiting for Colab SVD-XT execution"}\n' "$JOB_ID" > "$STATUS_LOCAL"
rclone copyto "$STATUS_LOCAL" "$STATUS_REMOTE" --retries 5

python3 - "$NB_LOCAL" "$JOB_ID" << 'PYEOF'
import json, sys
nb_path, job_id = sys.argv[1], sys.argv[2]

code = r'''import gc, importlib.util, json, os, shutil, subprocess, sys, traceback
from google.colab import drive

JOB_ID = "__JOB_ID__"
STUDIO = "/content/drive/MyDrive/Studio"
INBOX = f"{STUDIO}/inbox"
STILLS_DIR = f"{STUDIO}/exports/After_Nine_Stills"
ANIM_DIR = f"{STUDIO}/exports/After_Nine_Anim"
STATUS_PATH = f"{INBOX}/.after_nine_anim_status.json"
WORK = "/content/svd_work"
os.makedirs(WORK, exist_ok=True)
if not os.path.ismount("/content/drive") and os.path.isdir("/content/drive"):
    shutil.rmtree("/content/drive", ignore_errors=True)
drive.mount("/content/drive", force_remount=False)
os.makedirs(ANIM_DIR, exist_ok=True)

def set_status(stage, detail):
    with open(STATUS_PATH, "w", encoding="utf-8") as f:
        json.dump({"job_id": JOB_ID, "stage": stage, "detail": detail}, f)
    print(f"[{stage}] {detail}", flush=True)

SCENES = [
    "Dance_With_Me_Real_Slow_A", "Dance_With_Me_Real_Slow_B",
    "Dont_Go_Inside_Yet_A", "Dont_Go_Inside_Yet_B",
    "Come_Sit_Right_Here_A", "Come_Sit_Right_Here_B",
    "Call_Me_When_Youre_Free_A", "Call_Me_When_Youre_Free_B",
    "Still_Thinking_Bout_Last_Night_A", "Still_Thinking_Bout_Last_Night_B",
    "Slow_Down_For_Me_A", "Slow_Down_For_Me_B",
    "Say_My_Name_Again_A", "Say_My_Name_Again_B",
    "Leave_Your_Coat_Right_Here_A", "Leave_Your_Coat_Right_Here_B",
    "You_Make_It_Easy_A", "You_Make_It_Easy_B",
    "Meet_Me_After_Nine_A", "Meet_Me_After_Nine_B",
    "Nobody_Knows_Me_Like_You_A", "Nobody_Knows_Me_Like_You_B",
    "Stay_Right_Where_You_Are_A", "Stay_Right_Where_You_Are_B",
]

try:
    set_status("installing", "Checking diffusers, accelerate, transformers, safetensors")
    pkgs = [("diffusers","diffusers"),("accelerate","accelerate"),("transformers","transformers"),("safetensors","safetensors")]
    need = [p for m, p in pkgs if importlib.util.find_spec(m) is None]
    if need:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", *need], check=True)

    import torch
    from PIL import Image
    from diffusers import StableVideoDiffusionPipeline

    set_status("loading", "Loading Stable Video Diffusion XT (fp16, T4 CPU-offload)")
    pipe = StableVideoDiffusionPipeline.from_pretrained(
        "stabilityai/stable-video-diffusion-img2vid-xt",
        torch_dtype=torch.float16,
        variant="fp16",
    )
    pipe.enable_model_cpu_offload()

    for idx, slug in enumerate(SCENES, 1):
        out_mp4 = os.path.join(ANIM_DIR, f"{slug}_Anim.mp4")
        if os.path.exists(out_mp4) and os.path.getsize(out_mp4) > 300000:
            set_status(f"anim_{idx}/24", f"Skip existing: {slug}")
            continue
        src_png = os.path.join(STILLS_DIR, f"{slug}.png")
        if not os.path.exists(src_png):
            set_status(f"anim_{idx}/24", f"Missing still (skipping): {slug}")
            continue

        set_status(f"anim_{idx}/24", f"Generating real-video physics (SVD-XT): {slug}")
        im = Image.open(src_png).convert("RGB").resize((896, 512), Image.Resampling.LANCZOS)
        gen = torch.Generator(device="cuda").manual_seed(4200 + idx * 19)
        frames = pipe(
            im,
            width=896, height=512,
            num_frames=25,
            decode_chunk_size=4,
            motion_bucket_id=68,
            noise_aug_strength=0.02,
            num_inference_steps=20,
            generator=gen,
        ).frames[0]

        fdir = os.path.join(WORK, slug)
        os.makedirs(fdir, exist_ok=True)
        for fi, fr in enumerate(frames):
            fr.save(os.path.join(fdir, f"f_{fi:03d}.png"))

        # Convert 25 SVD frames -> silky 24fps forward + smooth reverse seamless 8-second loop at 1080p
        raw_fwd = os.path.join(WORK, f"{slug}_fwd.mp4")
        subprocess.run([
            "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
            "-framerate", "6", "-i", os.path.join(fdir, "f_%03d.png"),
            "-vf", "framerate=fps=24:interp_start=0:interp_end=255:scene=100,scale=1980:1114:flags=lanczos,format=yuv420p",
            "-c:v", "libx264", "-preset", "fast", "-crf", "16", raw_fwd
        ], check=True)

        # Seamless forward -> reverse crossfade loop (~7.2s)
        subprocess.run([
            "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
            "-i", raw_fwd,
            "-filter_complex",
            "[0:v]split=2[f][r0];[r0]reverse,trim=start=0.25,setpts=PTS-STARTPTS[r];"
            "[f][r]xfade=transition=fade:duration=0.6:offset=3.4,format=yuv420p[v]",
            "-map", "[v]", "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p",
            out_mp4
        ], check=True)

        shutil.rmtree(fdir, ignore_errors=True)
        os.remove(raw_fwd)
        del frames
        gc.collect()
        torch.cuda.empty_cache()

    set_status("completed", "All 24 real-video SVD-XT cinema animations ready!")
except Exception as e:
    set_status("error", f"{e}\n{traceback.format_exc()[-600:]}")
    raise
'''.replace("__JOB_ID__", job_id)

nb = {
    "nbformat": 4, "nbformat_minor": 0,
    "metadata": {"colab": {"provenance": [], "gpuType": "T4"}, "kernelspec": {"name": "python3", "display_name": "Python 3"}, "accelerator": "GPU"},
    "cells": [{"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [], "source": [line + "\n" for line in code.splitlines()]}]
}
open(nb_path, "w", encoding="utf-8").write(json.dumps(nb, indent=2))
PYEOF

rclone copyto "$NB_LOCAL" "$NB_REMOTE" --retries 5
FILE_ID="$(rclone lsjson gdrive:Studio/ --include "Colab_After_Nine_Animate.ipynb" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d[0]["ID"] if d else "")')"
echo ""
echo "=================================================================="
echo "  OPEN IN CHROME & TAP PLAY (▶) ONCE (24 REAL-VIDEO ANIMATIONS):"
echo "  https://colab.research.google.com/drive/${FILE_ID}"
echo "=================================================================="
echo ""

while true; do
  rclone copyto "$STATUS_REMOTE" "$STATUS_LOCAL" >/dev/null 2>&1 || true
  read -r JID STG DET <<< "$(python3 -c 'import json; d=json.load(open("'"$STATUS_LOCAL"'")); print(d.get("job_id",""), d.get("stage",""), d.get("detail","").replace("\n"," "))' 2>/dev/null || echo "x queued waiting")"
  echo "[$(date +%H:%M:%S)] stage=$STG | $DET"
  if [ "$JID" = "$JOB_ID" ] && [ "$STG" = "completed" ]; then break; fi
  if [ "$JID" = "$JOB_ID" ] && [ "$STG" = "error" ]; then echo "Colab error — check Chrome output."; exit 1; fi
  sleep 15
done

rclone copy gdrive:Studio/exports/After_Nine_Anim/ "$ANIM_LOCAL/" --retries 5 -P
echo "Downloaded real-video clips: $(ls -1 "$ANIM_LOCAL"/*_Anim.mp4 2>/dev/null | wc -l) / 24"
