#!/usr/bin/env python3
import glob, json, math, os, shutil, subprocess, sys
import numpy as np
import soundfile as sf

BLENDER_DIR = "/content/blender"
BLENDER_BIN = os.path.join(BLENDER_DIR, "blender")

def ensure_blender():
    if os.path.exists(BLENDER_BIN):
        return BLENDER_BIN
    print("-> Installing Blender 4.2 LTS headless + libs...", flush=True)
    subprocess.run("apt-get -qq update && apt-get -qq install -y libxi6 libxxf86vm1 libxfixes3 libxrender1 libgl1 libegl1 libx11-6 libxext6 libice6 libxkbcommon0 libsm6", shell=True, check=False)
    subprocess.run("apt-get -qq install -y libglu1-mesa || true", shell=True, check=False)
    for ver in ("4.2.10", "4.2.8", "4.2.4", "4.2.0"):
        url = f"https://download.blender.org/release/Blender4.2/blender-{ver}-linux-x64.tar.xz"
        tgz = "/content/blender.tar.xz"
        r = subprocess.run(["curl", "-fsSL", url, "-o", tgz])
        if r.returncode == 0 and os.path.exists(tgz) and os.path.getsize(tgz) > 50_000_000:
            os.makedirs(BLENDER_DIR, exist_ok=True)
            subprocess.run(["tar", "-xf", tgz, "-C", BLENDER_DIR, "--strip-components=1"], check=True)
            os.remove(tgz)
            print(f"-> Blender {ver} ready!", flush=True)
            return BLENDER_BIN
    raise RuntimeError("Could not download Blender 4.2 LTS")

def load_mono(path):
    data, sr = sf.read(path, dtype="float32", always_2d=True)
    return data.mean(axis=1), sr

def analyze_groove(drums_wav, bass_wav, fallback_wav, dur, fixed_bpm=0.0):
    src = drums_wav if (drums_wav and os.path.exists(drums_wav)) else fallback_wav
    y, sr = load_mono(src)
    if fixed_bpm and fixed_bpm > 40:
        bpm = float(fixed_bpm)
    else:
        try:
            import librosa
            tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
            bpm = float(np.atleast_1d(tempo)[0])
            while bpm > 135.0: bpm /= 2.0
            while bpm < 65.0: bpm *= 2.0
        except Exception:
            bpm = 95.0
    if bass_wav and os.path.exists(bass_wav):
        yb, _ = load_mono(bass_wav)
        n = min(len(y), len(yb))
        y_mix = y[:n] * 0.65 + yb[:n] * 0.35
    else:
        y_mix = y
    bar_sec = 240.0 / bpm
    n_bars = max(1, int(math.ceil(dur / bar_sec)))
    energies = [float(np.sqrt(np.mean(s * s))) if len(s) else 0.0
                for b in range(n_bars)
                for s in [y_mix[int(b * bar_sec * sr):int(min(len(y_mix), (b + 1) * bar_sec * sr))]]]
    arr = np.array(energies)
    return bpm, bar_sec, energies, float(np.percentile(arr, 28)), float(np.percentile(arr, 70))

def find_clips(rig_dir):
    fbxs = sorted(glob.glob(os.path.join(rig_dir, "*.fbx")))
    assert fbxs, f"No .fbx files found in {rig_dir}"
    def pick(keys):
        return next((f for f in fbxs if any(k in os.path.basename(f).lower() for k in keys)), None)
    chorus = pick(("chorus", "dance", "hype", "hiphop", "rumba")) or fbxs[-1]
    verse  = pick(("verse", "groove", "bounce", "sway", "wave")) or fbxs[0]
    idle   = pick(("idle", "chill", "slow", "bridge", "stand")) or verse
    return {"idle": idle, "verse": verse, "chorus": chorus}

def build_dancer_overlay(rig_dir, scripts_dir, drums_wav, bass_wav, fallback_wav, dur, out_mov, cfg):
    blender = ensure_blender()
    bpm, bar_sec, energies, lo, hi = analyze_groove(drums_wav, bass_wav, fallback_wav, dur, float(cfg.get("dancer_bpm", 0)))
    print(f"-> 3D Dancer groove lock: {bpm:.1f} BPM ({bar_sec:.3f}s/bar, {len(energies)} bars)", flush=True)
    clips = find_clips(rig_dir)
    palette = cfg.get("waveform_style", "candlelight_gold")
    w, h, samples = int(cfg.get("dancer_render_w", 640)), int(cfg.get("dancer_render_h", 640)), int(cfg.get("dancer_samples", 20))
    renderer = os.path.join(scripts_dir, "blender_render_dancer.py")
    work = "/content/dancer_cache"
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work, exist_ok=True)
    rendered = {}
    for fbx in clips.values():
        if fbx in rendered:
            continue
        slug = os.path.splitext(os.path.basename(fbx))[0]
        fdir, mov = os.path.join(work, f"png_{slug}"), os.path.join(work, f"{slug}.mov")
        print(f"-> Blender rendering {os.path.basename(fbx)} @ {bpm:.1f} BPM ({w}x{h})...", flush=True)
        res = subprocess.run([blender, "-b", "--python-exit-code", "1", "--python", renderer, "--",
                              fbx, fdir, f"{bpm:.3f}", palette, str(w), str(h), str(samples)],
                             capture_output=True, text=True)
        for ln in (res.stdout or "").splitlines():
            if ln.startswith("-> ") or "Error" in ln or "Traceback" in ln:
                print(ln, flush=True)
        if res.returncode != 0:
            print((res.stderr or res.stdout)[-1200:], flush=True)
            raise RuntimeError(f"Blender exited {res.returncode} on {os.path.basename(fbx)}")
        meta = json.load(open(os.path.join(fdir, "meta.json")))
        subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                        "-framerate", "24", "-i", os.path.join(fdir, "f_%04d.png"),
                        "-c:v", "qtrle", "-pix_fmt", "argb", mov], check=True)
        shutil.rmtree(fdir, ignore_errors=True)
        rendered[fbx] = (mov, int(meta["bars"]))
    concat_txt = os.path.join(work, "dancer_concat.txt")
    lines, cur = [], 0
    while cur < len(energies):
        e = energies[cur]
        tier = "idle" if e <= lo else ("chorus" if e >= hi else "verse")
        mov, bars = rendered[clips[tier]]
        lines.append(f"file '{mov}'\n")
        cur += max(1, bars)
    open(concat_txt, "w").writelines(lines)
    subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "concat", "-safe", "0", "-i", concat_txt, "-t", f"{dur:.3f}", "-c", "copy", out_mov], check=True)
    print(f"-> Beat-synced 3D dancer track ready: {out_mov} ({len(lines)} bar blocks)", flush=True)
    return out_mov

if __name__ == "__main__":
    p = json.load(open(sys.argv[1]))
    build_dancer_overlay(p["rig_dir"], p["scripts_dir"], p["drums"], p["bass"], p["wav"], p["dur"], p["out_mov"], p["cfg"])
