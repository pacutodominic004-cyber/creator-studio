#!/usr/bin/env python3
import gc, importlib.util, json, os, shutil, subprocess, sys
import torch

def load_sdxl(mid, cache_dir):
    for variant_kw in ({"variant": "fp16"}, {}):
        try:
            return StableDiffusionXLPipeline.from_pretrained(
                mid, dtype=torch.float16, use_safetensors=True, cache_dir=cache_dir, **variant_kw
            )
        except TypeError:
            try:
                return StableDiffusionXLPipeline.from_pretrained(
                    mid, torch_dtype=torch.float16, use_safetensors=True, cache_dir=cache_dir, **variant_kw
                )
            except ValueError:
                if not variant_kw:
                    raise
        except ValueError:
            if not variant_kw:
                raise

def main():
    if len(sys.argv) < 3 or not os.path.exists(sys.argv[2]):
        print("-> SDXL scene generation skipped (missing scenes_dir or prompts_json).", flush=True)
        return
    scenes_dir, prompts_json = sys.argv[1], sys.argv[2]
    drive_sub = sys.argv[3] if len(sys.argv) > 3 else ""
    with open(prompts_json, encoding="utf-8") as f:
        prompts = json.load(f)
    os.makedirs(scenes_dir, exist_ok=True)

    cache_root = (
        "/kaggle/working"
        if os.path.isdir("/kaggle/working")
        else (os.environ.get("TMPDIR") or os.path.expanduser("~/tmp"))
    )
    hf_tmp = os.path.join(cache_root, "hf_sdxl_cache")
    os.makedirs(hf_tmp, exist_ok=True)
    os.environ["HF_HOME"] = hf_tmp

    try:
        need = [p for m, p in (("diffusers", "diffusers"), ("accelerate", "accelerate"), ("safetensors", "safetensors"))
                if importlib.util.find_spec(m) is None]
        if need:
            print(f"-> Installing {', '.join(need)}...", flush=True)
            subprocess.run([sys.executable, "-m", "pip", "install", "-q", *need], check=True)

        global StableDiffusionXLPipeline
        from diffusers import StableDiffusionXLPipeline, EulerDiscreteScheduler

        mid = "SG161222/RealVisXL_V5.0_Lightning"
        print(f"-> Generating {len(prompts)} dark cinematic 16:9 stills via {mid}...", flush=True)
        pipe = load_sdxl(mid, hf_tmp)
        pipe.scheduler = EulerDiscreteScheduler.from_config(pipe.scheduler.config, timestep_spacing="trailing")
        cpu_offload = False
        try:
            pipe.enable_model_cpu_offload()
            cpu_offload = True
        except Exception:
            pipe.to("cuda")
        try:
            pipe.vae.enable_slicing()
        except Exception:
            pass

        gen_dev = "cpu" if cpu_offload else ("cuda" if torch.cuda.is_available() else "cpu")
        neg = "text, watermark, logo, signature, blurry, cartoon, 3d render, plastic skin, bright daytime, overexposed, cluttered sky, split screen"
        for i, prm in enumerate(prompts, 1):
            out_p = os.path.join(scenes_dir, f"{i:02d}_scene.jpg")
            gen = torch.Generator(device=gen_dev).manual_seed(1040 + i * 77)
            img = pipe(
                prompt=prm, negative_prompt=neg,
                width=1280, height=720, num_inference_steps=6, guidance_scale=2.0, generator=gen
            ).images[0]
            img.save(out_p, quality=94)
            print(f"   Saved still {i}/{len(prompts)}: {os.path.basename(out_p)}", flush=True)

        del pipe
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

        if drive_sub and os.environ.get("STUDIO_MODE", "rclone") == "rclone" and shutil.which("rclone"):
            subprocess.run(["rclone", "copy", scenes_dir, f"gdrive:Studio/assets/{drive_sub}/", "--transfers", "2"], check=False)
            print(f"-> Cached stills to gdrive:Studio/assets/{drive_sub}/", flush=True)
    except Exception as e:
        print(f"-> SDXL scene generation skipped ({e}); engine will use fallback stills.", flush=True)
    finally:
        shutil.rmtree(hf_tmp, ignore_errors=True)

if __name__ == "__main__":
    main()
