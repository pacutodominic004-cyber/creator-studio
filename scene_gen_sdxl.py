#!/usr/bin/env python3
import gc, importlib.util, json, os, subprocess, sys
import torch

def main():
    scenes_dir, prompts_json = sys.argv[1], sys.argv[2]
    drive_sub = sys.argv[3] if len(sys.argv) > 3 else ""
    prompts = json.load(open(prompts_json, encoding="utf-8"))
    os.makedirs(scenes_dir, exist_ok=True)

    need = [p for m, p in (("diffusers", "diffusers"), ("accelerate", "accelerate"), ("safetensors", "safetensors"))
            if importlib.util.find_spec(m) is None]
    if need:
        print(f"-> Installing {', '.join(need)} for 2.5D scene generation...", flush=True)
        subprocess.run([sys.executable, "-m", "pip", "install", "-q"] + need, check=False)

    from diffusers import StableDiffusionXLPipeline, EulerDiscreteScheduler

    mid = "SG161222/RealVisXL_V5.0_Lightning"
    print(f"-> Generating {len(prompts)} dark cinematic 16:9 stills via {mid}...", flush=True)
    pipe = StableDiffusionXLPipeline.from_pretrained(mid, torch_dtype=torch.float16, use_safetensors=True)
    pipe.scheduler = EulerDiscreteScheduler.from_config(pipe.scheduler.config, timestep_spacing="trailing")
    pipe.to("cuda")
    try:
        pipe.vae.enable_slicing()
    except Exception:
        pass

    neg = "text, watermark, logo, signature, blurry, cartoon, 3d render, plastic skin, bright daytime, overexposed, cluttered sky, split screen"
    for i, prm in enumerate(prompts, 1):
        out_p = os.path.join(scenes_dir, f"{i:02d}_scene.jpg")
        gen = torch.Generator(device="cuda").manual_seed(1040 + i * 77)
        img = pipe(
            prompt=prm, negative_prompt=neg,
            width=1344, height=768, num_inference_steps=6, guidance_scale=2.0, generator=gen
        ).images[0]
        img.save(out_p, quality=95)
        print(f"   Saved still {i}/{len(prompts)}: {os.path.basename(out_p)}", flush=True)

    del pipe
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()

    if drive_sub:
        subprocess.run(["rclone", "copy", scenes_dir, f"gdrive:Studio/assets/{drive_sub}/", "--transfers", "2"], check=False)
        print(f"-> Cached stills to gdrive:Studio/assets/{drive_sub}/", flush=True)

if __name__ == "__main__":
    main()
