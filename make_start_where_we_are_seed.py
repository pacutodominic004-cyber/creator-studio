#!/usr/bin/env python3
import argparse, math, os, shutil, subprocess, wave
import numpy as np

SR = 48000
BPM = 67.0
BEAT = 60.0 / BPM        # 0.8955s
BAR = 4.0 * BEAT         # 3.5821s
DUR = 4.0 * BAR          # 14.3284s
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

def wurlitzer(hz, dur_s):
    n = max(1, int(round(dur_s * SR)))
    t = np.arange(n, dtype=np.float64) / SR
    trem = 1.0 - 0.08 * (0.5 - 0.5 * np.cos(2 * math.pi * 4.4 * t))
    env = np.minimum(1.0, t / 0.008) * np.exp(-t * 1.45) * np.clip((dur_s - t) / 0.03, 0.0, 1.0)
    s = (np.sin(2 * math.pi * hz * t)
         + 0.34 * np.sin(4 * math.pi * hz * t) * np.exp(-t * 3.0)
         + 0.14 * np.sin(6 * math.pi * hz * t) * np.exp(-t * 5.5))
    return np.tanh(s * 1.15) * env * trem

def sunny_lead(hz, dur_s):
    n = max(1, int(round(dur_s * SR)))
    t = np.arange(n, dtype=np.float64) / SR
    vib = 1.0 + 0.003 * np.sin(2 * math.pi * 5.2 * t)
    ph = 2 * math.pi * np.cumsum(np.full(n, hz) * vib) / SR
    env = np.minimum(1.0, t / 0.015) * np.exp(-t * 2.1) * np.clip((dur_s - t) / 0.04, 0.0, 1.0)
    return (np.sin(ph) + 0.25 * np.sin(2 * ph) + 0.09 * np.sin(3 * ph)) * env

def motown_bass(hz, dur_s):
    n = max(1, int(round(dur_s * SR)))
    t = np.arange(n, dtype=np.float64) / SR
    env = np.minimum(1.0, t / 0.012) * np.exp(-t * 2.2) * np.clip((dur_s - t) / 0.025, 0.0, 1.0)
    return np.tanh((np.sin(2 * math.pi * hz * t) + 0.32 * np.sin(4 * math.pi * hz * t)) * 1.2) * env

def soul_kick():
    n = int(0.22 * SR)
    t = np.arange(n, dtype=np.float64) / SR
    ph = 2 * math.pi * np.cumsum(52.0 + 88.0 * np.exp(-t * 36.0)) / SR
    return np.sin(ph) * np.exp(-t * 14.0) * np.minimum(1.0, t / 0.003)

def soul_snare(rng):
    n = int(0.16 * SR)
    t = np.arange(n, dtype=np.float64) / SR
    body = np.sin(2 * math.pi * 195.0 * t) * np.exp(-t * 24.0) * 0.45
    wire = rng.normal(0.0, 1.0, n) * np.exp(-t * 32.0) * 0.55
    return (body + wire) * np.minimum(1.0, t / 0.002)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no_drums", action="store_true", help="Omit live soul kick and snare")
    ap.add_argument("-o", "--out", default="/sdcard/Download/Start_Where_We_Are_Ref_67bpm_Eb.wav")
    args = ap.parse_args()

    rng = np.random.default_rng(2025)
    buf = np.zeros((N, 2), dtype=np.float64)

    # Sunlit Motown/British neo-soul cycle (Eb Major starting on IV): Abmaj7 | Eb/G | Fm7 | Bb9sus4
    chords = [
        [56, 60, 63, 67, 72],  # Abmaj7
        [55, 58, 63, 67, 70],  # Eb/G
        [53, 56, 60, 63, 67],  # Fm7
        [58, 63, 65, 68, 72],  # Bb9sus4
    ]
    for b, notes in enumerate(chords):
        for hb, vel, d_b in ((0.0, 0.22, 1.7), (1.75, 0.16, 0.9), (2.75, 0.18, 1.1)):
            t0 = b * BAR + hb * BEAT
            for k, m in enumerate(notes):
                put(buf, wurlitzer(mhz(m), d_b * BEAT), t0 + k * 0.015, gain=vel, pan=-0.30 + 0.15 * k)

    # Joyful, singable upper-register "La-la-la" melody contour (Eb Major)
    motif = [
        (0.00, 75, 0.45), (0.50, 77, 0.42), (1.00, 79, 0.70), (1.75, 77, 0.45), (2.25, 75, 0.60), (3.00, 72, 0.65),
        (4.00, 75, 0.45), (4.50, 77, 0.42), (5.00, 79, 0.75), (6.00, 75, 0.55), (6.75, 74, 0.70),
        (8.00, 72, 0.45), (8.50, 74, 0.45), (9.00, 75, 0.70), (9.75, 77, 0.45), (10.25, 75, 0.55), (11.00, 72, 0.65),
        (12.00, 74, 0.55), (12.75, 75, 0.50), (13.50, 77, 0.65), (14.25, 75, 0.70), (15.00, 74, 0.70),
    ]
    for bt, m, d_b in motif:
        put(buf, sunny_lead(mhz(m), d_b * BEAT), bt * BEAT, gain=0.18, pan=0.18 * math.sin(bt * 0.8))

    # Warm Motown bassline with melodic passing walk-ups
    bass = [
        (0.0, 44, 1.4), (1.5, 44, 0.8), (2.5, 44, 0.9), (3.5, 43, 0.5),
        (4.0, 43, 1.4), (5.5, 43, 0.8), (6.5, 43, 0.9), (7.5, 41, 0.5),
        (8.0, 41, 1.4), (9.5, 41, 0.8), (10.5, 41, 0.9), (11.5, 43, 0.5),
        (12.0, 46, 1.4), (13.5, 46, 0.8), (14.5, 46, 0.8), (15.35, 43, 0.6),
    ]
    for bt, m, d_b in bass:
        put(buf, motown_bass(mhz(m), d_b * BEAT), bt * BEAT, gain=0.36, pan=0.0)

    if not args.no_drums:
        k_sig = soul_kick()
        for b in range(4):
            for kb, g in ((0.0, 0.48), (1.5, 0.30), (2.0, 0.44), (3.5, 0.28)):
                put(buf, k_sig, (b * 4.0 + kb) * BEAT, gain=g, pan=0.0)
            for sb in (1.0, 3.0):
                put(buf, soul_snare(rng), (b * 4.0 + sb) * BEAT, gain=0.28, pan=0.04)

    buf = np.tanh(buf * 1.15)
    buf = buf / (np.max(np.abs(buf)) + 1e-9) * 0.80
    scratch = os.path.expanduser("~/studio/tmp/start_where_we_are_seed_raw.wav")
    with wave.open(scratch, "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes((buf * 32767.0).astype(np.int16).tobytes())

    if shutil.which("sox"):
        subprocess.run([
            "sox", scratch, "-b", "24", args.out,
            "highpass", "28", "equalizer", "320", "1.4q", "-1.2",
            "treble", "+1.2", "10500", "0.7s", "reverb", "20", "50", "70", "85", "8", "-8",
            "gain", "-n", "-2.8"
        ], check=True)
        os.remove(scratch)
    else:
        shutil.move(scratch, args.out)
    print(f"Reference seed written: {args.out}")

if __name__ == "__main__":
    main()
