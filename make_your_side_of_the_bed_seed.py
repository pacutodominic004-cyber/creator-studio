#!/usr/bin/env python3
import argparse, math, os, shutil, subprocess, wave
import numpy as np

SR = 48000
BPM = 88.0
BEAT = 60.0 / BPM        # 0.6818s
BAR = 4.0 * BEAT         # 2.7273s
DUR = 4.0 * BAR          # 10.9091s
N = int(round(DUR * SR))

def mhz(m):
    return 440.0 * (2.0 ** ((m - 69) / 12.0))

def put(buf, sig, t0, gain=1.0, pan=0.0):
    i0 = int(round(t0 * SR))
    if i0 >= N:
        return
    i1 = min(N, i0 + len(sig))
    seg = sig[:i1 - i0] * gain
    buf[i0:i1, 0] += seg * math.cos((pan + 1.0) * math.pi / 4.0)
    buf[i0:i1, 1] += seg * math.sin((pan + 1.0) * math.pi / 4.0)

def acoustic_pluck(hz, dur_s, rng):
    n = max(1, int(round(dur_s * SR)))
    t = np.arange(n, dtype=np.float64) / SR
    body = (np.sin(2 * math.pi * hz * t) * np.exp(-t * 2.9)
            + 0.42 * np.sin(4 * math.pi * hz * t) * np.exp(-t * 5.2)
            + 0.22 * np.sin(6 * math.pi * hz * t) * np.exp(-t * 8.5)
            + 0.10 * np.sin(8 * math.pi * hz * t) * np.exp(-t * 14.0))
    pick = rng.normal(0.0, 1.0, n) * np.exp(-t * 160.0) * 0.14
    return (body + pick) * np.minimum(1.0, t / 0.0025)

def glass_bell(hz, dur_s):
    n = max(1, int(round(dur_s * SR)))
    t = np.arange(n, dtype=np.float64) / SR
    s = (np.sin(2 * math.pi * hz * t)
         + 0.30 * np.sin(4 * math.pi * hz * t) * np.exp(-t * 6.5)
         + 0.18 * np.sin(6 * math.pi * hz * t) * np.exp(-t * 14.0))
    return s * np.minimum(1.0, t / 0.005) * np.exp(-t * 3.8)

def warm_sub(hz, dur_s):
    n = max(1, int(round(dur_s * SR)))
    t = np.arange(n, dtype=np.float64) / SR
    env = np.minimum(1.0, t / 0.010) * np.exp(-t * 1.4) * np.clip((dur_s - t) / 0.025, 0.0, 1.0)
    return np.tanh((np.sin(2 * math.pi * hz * t) + 0.18 * np.sin(4 * math.pi * hz * t)) * 1.15) * env

def kick_2008():
    n = int(0.22 * SR)
    t = np.arange(n, dtype=np.float64) / SR
    f = 45.0 + 110.0 * np.exp(-t * 38.0)
    ph = 2 * math.pi * np.cumsum(f) / SR
    return np.sin(ph) * np.exp(-t * 13.0) * np.minimum(1.0, t / 0.002)

def clap_snap(rng):
    n = int(0.14 * SR)
    t = np.arange(n, dtype=np.float64) / SR
    ns = rng.normal(0.0, 1.0, n)
    burst = sum(np.exp(-np.maximum(0.0, t - d) * 62.0) * (t >= d) for d in (0.0, 0.010, 0.020))
    snap = np.sin(2 * math.pi * 2400.0 * t) * np.exp(-t * 85.0) * 0.42
    return (0.40 * ns * burst + snap) * np.minimum(1.0, t / 0.0015)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no_drums", action="store_true", help="Generate pure acoustic/melody reference without drums")
    ap.add_argument("-o", "--out", default="/sdcard/Download/Your_Side_Of_The_Bed_Ref_88bpm_Gb.wav")
    args = ap.parse_args()

    rng = np.random.default_rng(2008)
    buf = np.zeros((N, 2), dtype=np.float64)

    # Bittersweet 2008 R&B-pop cycle: Gbadd9 | Ebm7 | Cbmaj7 | Db6
    chords = [
        [54, 58, 61, 66, 68],  # Gbadd9
        [51, 54, 58, 61, 66],  # Ebm7
        [47, 54, 58, 61, 63],  # Cbmaj7
        [49, 53, 56, 58, 61],  # Db6
    ]
    # Hand-rolled syncopated acoustic guitar strum pattern
    for b, notes in enumerate(chords):
        for hb, vel, d_b in ((0.0, 0.24, 1.45), (1.5, 0.17, 0.90), (2.5, 0.20, 1.05), (3.5, 0.14, 0.55)):
            t0 = b * BAR + hb * BEAT
            for k, m in enumerate(notes):
                put(buf, acoustic_pluck(mhz(m), d_b * BEAT, rng), t0 + k * 0.014, gain=vel, pan=-0.34 + 0.17 * k)

    # Singable upper-register nostalgic hook motif (Gb Major)
    motif = [
        (0.00, 73, 0.48), (0.50, 75, 0.42), (1.00, 78, 0.65), (2.00, 75, 0.45), (2.75, 73, 0.55), (3.50, 70, 0.45),
        (4.00, 73, 0.48), (4.50, 75, 0.42), (5.00, 78, 0.70), (6.25, 75, 0.45), (7.00, 73, 0.65),
        (8.00, 71, 0.48), (8.50, 73, 0.45), (9.00, 75, 0.68), (10.00, 73, 0.45), (10.75, 70, 0.55), (11.50, 68, 0.45),
        (12.00, 70, 0.52), (12.75, 73, 0.52), (13.50, 75, 0.55), (14.25, 73, 0.65), (15.25, 70, 0.60),
    ]
    for bt, m, d_b in motif:
        put(buf, glass_bell(mhz(m), d_b * BEAT), bt * BEAT, gain=0.19, pan=0.22 * math.sin(bt * 0.9))

    # Warm moving mono sub-bass with passing walk-ups into every bar
    bass = [
        (0.0, 42, 2.3), (2.5, 42, 0.9), (3.5, 41, 0.5),
        (4.0, 39, 2.3), (6.5, 39, 0.9), (7.5, 37, 0.5),
        (8.0, 35, 2.3), (10.5, 35, 0.9), (11.5, 37, 0.5),
        (12.0, 37, 2.2), (14.5, 39, 0.7), (15.25, 41, 0.75),
    ]
    for bt, m, d_b in bass:
        put(buf, warm_sub(mhz(m), d_b * BEAT), bt * BEAT, gain=0.35, pan=0.0)

    if not args.no_drums:
        k_sig = kick_2008()
        for b in range(4):
            for kb, g in ((0.0, 0.52), (1.75, 0.34), (2.5, 0.46)):
                put(buf, k_sig, (b * 4.0 + kb) * BEAT, gain=g, pan=0.0)
            for sb in (1.0, 3.0):
                put(buf, clap_snap(rng), (b * 4.0 + sb) * BEAT, gain=0.28, pan=0.10 if sb == 1.0 else -0.10)

    buf = np.tanh(buf * 1.18)
    buf = buf / (np.max(np.abs(buf)) + 1e-9) * 0.80
    scratch = os.path.expanduser("~/studio/tmp/your_side_seed_raw.wav")
    with wave.open(scratch, "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes((buf * 32767.0).astype(np.int16).tobytes())

    if shutil.which("sox"):
        subprocess.run([
            "sox", scratch, "-b", "24", args.out,
            "highpass", "28", "treble", "+1.4", "11000", "0.7s",
            "reverb", "18", "45", "65", "85", "6", "-8",
            "gain", "-n", "-2.8"
        ], check=True)
        os.remove(scratch)
    else:
        shutil.move(scratch, args.out)
    print(f"Reference seed written: {args.out}")

if __name__ == "__main__":
    main()
