#!/usr/bin/env python3
import argparse, json, os, shutil, subprocess, sys, time, traceback
import numpy as np
import soundfile as sf
import torch

def rc_run(args, check=True):
    return subprocess.run(["rclone"] + args, capture_output=True, text=True, check=check)

def sync_helpers(remote):
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.insert(0, here)
    for mod in ("fb_planner.py", "fb_audio_video.py", "fb_visuals.py"):
        rc_run(["copyto", f"{remote}Studio/scripts/{mod}", os.path.join(here, mod)])

def sync_avatar(remote, local_p):
    for src in (f"{remote}Studio/assets/avatar_ring.png", f"{remote}FB_Studio/brand/avatar_ring.png"):
        if rc_run(["copyto", src, local_p], check=False).returncode == 0 and os.path.exists(local_p):
            return local_p
    return local_p if os.path.exists(local_p) else None

def process_job(pipe, job_name, remote, work_root, mods):
    auto_plan_topic, synthesize_slide_audio, render_frame_locked_reel, generate_visual, compose_branded_card = mods
    pend_r = f"{remote}Studio/fb_studio/jobs/pending/{job_name}"
    done_r = f"{remote}Studio/fb_studio/jobs/done/{job_name}"
    local_j = os.path.join(work_root, "pending", job_name)
    os.makedirs(os.path.dirname(local_j), exist_ok=True)
    rc_run(["copyto", pend_r, local_j])
    job = json.load(open(local_j, encoding="utf-8"))

    jid = job["id"]
    fmt = job.get("format", "auto_reel")
    brand = job.get("brand_name", "Dominic Pacuto")
    handle = job.get("handle", "@pacutodominic")
    avatar_p = sync_avatar(remote, os.path.join(work_root, "avatar_ring.png"))
    out_dir = os.path.join(work_root, "ready", jid)
    shutil.rmtree(out_dir, ignore_errors=True)
    os.makedirs(out_dir, exist_ok=True)

    if fmt in ("auto_reel", "auto_carousel", "auto_post") or job.get("auto_plan"):
        api_key = job.get("gemini_api_key", "") or os.environ.get("GEMINI_API_KEY", "")
        if not api_key:
            pipe.to("cpu")
            torch.cuda.empty_cache()
        plan = auto_plan_topic(job.get("topic", "").strip(), api_key=api_key)
        pipe.to("cuda")
        vibe, voice, speed, slides, caption = plan["vibe"], plan["voice"], plan["speed"], plan["slides"], plan["caption"]
        json.dump(plan, open(os.path.join(out_dir, "plan.json"), "w", encoding="utf-8"), indent=2)
    else:
        vibe, voice, speed = job.get("vibe", "dark_luxury"), job.get("voice", "am_michael"), float(job.get("speed", 1.0))
        slides = job.get("scenes") or job.get("slides") or [{"visual_prompt": job.get("visual_prompt", "cinematic scene"), "headline": job.get("headline", ""), "subline": job.get("subline", ""), "narration": job.get("narration", "")}]
        caption = job.get("caption", "")

    print(f"\n=== RENDERING {jid}: {len(slides)} slides | fmt={fmt} | vibe={vibe} | voice={voice} ===", flush=True)
    total = len(slides)

    if fmt in ("auto_carousel", "carousel"):
        for i, sl in enumerate(slides, 1):
            bg = generate_visual(pipe, sl["visual_prompt"], vibe, is_reel=False)
            card = compose_branded_card(bg, avatar_p, sl["headline"], sl.get("subline", ""), brand, handle, f"{i:02d} / {total:02d}", False)
            card.save(os.path.join(out_dir, f"{jid}_slide_{i:02d}.jpg"), "JPEG", quality=95, subsampling=0, optimize=True)
    elif fmt in ("auto_post", "post"):
        sl = slides[0]
        bg = generate_visual(pipe, sl["visual_prompt"], vibe, is_reel=False)
        card = compose_branded_card(bg, avatar_p, sl["headline"], sl.get("subline", ""), brand, handle, "", False)
        card.save(os.path.join(out_dir, f"{jid}.jpg"), "JPEG", quality=95, subsampling=0, optimize=True)
    else:
        specs, tracks, imgs, sr = [], [], [], 24000
        for i, sl in enumerate(slides, 1):
            narr = (sl.get("narration") or sl.get("headline") or "").strip()
            aud, sr, frames = synthesize_slide_audio(narr, voice=voice, speed=speed)
            tracks.append(aud)
            print(f"  [SLIDE {i:02d}/{total:02d}] {frames/30.0:.2f}s | {sl['headline']}", flush=True)
            bg = generate_visual(pipe, sl["visual_prompt"], vibe, is_reel=True)
            card = compose_branded_card(bg, avatar_p, sl["headline"], sl.get("subline", ""), brand, handle, f"{i:02d} / {total:02d}", True)
            sp = os.path.join(out_dir, f"{jid}_s_{i:02d}.jpg")
            card.save(sp, "JPEG", quality=95, subsampling=0, optimize=True)
            specs.append((sp, frames))
            imgs.append(sp)

        full_aud = np.concatenate(tracks)
        wav_p = os.path.join(out_dir, f"{jid}.wav")
        sf.write(wav_p, full_aud, sr)
        mp4_p = os.path.join(out_dir, f"{jid}_kokoro_reel.mp4")
        print(f"  [VIDEO] Stitching {total} synced slides ({len(full_aud)/sr:.1f}s, NVENC)...", flush=True)
        render_frame_locked_reel(specs, mp4_p, wav_p)
        shutil.copy2(imgs[0], os.path.join(out_dir, f"{jid}_cover.jpg"))
        for p in imgs + [wav_p]:
            os.remove(p)

    if caption:
        open(os.path.join(out_dir, "caption.txt"), "w", encoding="utf-8").write(caption.strip() + "\n")

    rc_run(["copy", out_dir, f"{remote}Studio/fb_studio/outputs/ready/{jid}"])
    rc_run(["moveto", pend_r, done_r])
    shutil.rmtree(out_dir, ignore_errors=True)
    os.remove(local_j)
    print(f"=== COMPLETE: {jid} ({total} slides) -> Ready for Termux! ===", flush=True)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--remote", default="gdrive:")
    ap.add_argument("--watch", action="store_true")
    ap.add_argument("--interval", type=int, default=4)
    args = ap.parse_args()

    sync_helpers(args.remote)
    from fb_planner import auto_plan_topic
    from fb_audio_video import get_kokoro, synthesize_slide_audio, render_frame_locked_reel
    from fb_visuals import load_gpu_pipeline, generate_visual, compose_branded_card

    work = "/content/fb_work"
    os.makedirs(work, exist_ok=True)
    pipe = load_gpu_pipeline()
    get_kokoro()
    sync_avatar(args.remote, os.path.join(work, "avatar_ring.png"))
    mods = (auto_plan_topic, synthesize_slide_audio, render_frame_locked_reel, generate_visual, compose_branded_card)

    pend = f"{args.remote}Studio/fb_studio/jobs/pending"
    print(f"[WATCH] Autopilot Live (auto 5-9+ slides): {pend}", flush=True)
    while True:
        res = rc_run(["lsf", pend, "--include", "*.json"], check=False)
        for jn in sorted(f.strip() for f in res.stdout.splitlines() if f.strip().endswith(".json")):
            try:
                process_job(pipe, jn, args.remote, work, mods)
            except Exception as e:
                traceback.print_exc()
                print(f"[ERROR] {jn}: {e}", flush=True)
                rc_run(["moveto", f"{pend}/{jn}", f"{args.remote}Studio/fb_studio/jobs/failed/{jn}"], check=False)
        if not args.watch:
            break
        time.sleep(args.interval)

if __name__ == "__main__":
    main()
