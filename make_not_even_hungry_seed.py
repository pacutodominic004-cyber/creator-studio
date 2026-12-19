#!/usr/bin/env python3
import argparse, math, os, shutil, subprocess, wave
import numpy as np

SR = 48000
BPM = 90.0
BEAT = 60.0 / BPM        # 0.6667s
BAR = 4.0 * BEAT         # 2.6667s
DUR = 4.0 * BAR          # 10.6667s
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

def staccato_pluck(hz, dur_s, bright=0.48):
    n = max(1, int(round(dur_s * SR)))
    t = np.arange(n, dtype=np.float64) / SR
    env = np.minimum(1.0, t / 0.0022) * np.exp(-t * 9.2)
    s = (np.sin(2 * math.pi * hz * t)
         + 0.46 * np.sin(4 * math.pi * hz * t) * np.exp(-t * 14.0)
         + bright * np.sin(6 * math.pi * hz * t) * np.exp(-t * 22.0)
         + 0.16 * np.sin(8 * math.pi * hz * t) * np.exp(-t * 30.0))
    return s * env

def bouncy_808(hz, dur_s, glide_hz=None):
    n = max(1, int(round(dur_s * SR)))
    t = np.arange(n, dtype=np.float64) / SR
    f = hz + ((glide_hz - hz) * np.exp(-t * 26.0) if glide_hz else 0.0)
    ph = 2 * math.pi * np.cumsum(np.full(n, f) if np.isscalar(f) else f) / SR
    env = np.minimum(1.0, t / 0.006) * np.exp(-t * 3.0) * np.clip((dur_s - t) / 0.02, 0.0, 1.0)
    return np.tanh((np.sin(ph) + 0.24 * np.sin(2 * ph)) * 1.25) * env

def kick_punch():
    n = int(0.20 * SR)
    t = np.arange(n, dtype=np.float64) / SR
    f = 48.0 + 125.0 * np.exp(-t * 42.0)
    ph = 2 * math.pi * np.cumsum(f) / SR
    click = np.sin(2 * math.pi * 1850.0 * t) * np.exp(-t * 145.0) * 0.22
    return (np.sin(ph) * np.exp(-t * 15.0) + click) * np.minimum(1.0, t / 0.002)

def clap_snap(rng):
    n = int(0.13 * SR)
    t = np.arange(n, dtype=np.float64) / SR
    ns = rng.normal(0.0, 1.0, n)
    burst = sum(np.exp(-np.maximum(0.0, t - d) * 72.0) * (t >= d) for d in (0.0, 0.011, 0.022))
    snap = np.sin(2 * math.pi * 2650.0 * t) * np.exp(-t * 95.0) * 0.45
    return (0.38 * ns * burst + snap) * np.minimum(1.0, t / 0.0015)

def hat_tick(rng, accent=1.0):
    n = int(0.045 * SR)
    t = np.arange(n, dtype=np.float64) / SR
    hp = np.diff(rng.normal(0.0, 1.0, n), prepend=0.0)
    return hp * np.exp(-t * 95.0) * (0.55 * accent)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no_drums", action="store_true", help="Omit kick, clap-snap, and hats")
    ap.add_argument("-o", "--out", default="/sdcard/Download/Not_Even_Hungry_Seed_90bpm_Bm.wav")
    args = ap.parse_args()

    rng = np.random.default_rng(2026)
    buf = np.zeros((N, 2), dtype=np.float64)

    # Magnetic 4-bar R&B-pop turnaround: Bm9 | Gmaj7 | Em9 | F#7#5
    chords = [
        [59, 62, 66, 69, 73],  # Bm9
        [55, 59, 62, 66, 71],  # Gmaj7
        [52, 55, 59, 62, 66],  # Em9
        [54, 58, 62, 64, 70],  # F#7#5
    ]
    hits = [(0.0, 0.25, 0.45), (0.75, 0.20, 0.35), (1.5, 0.22, 0.40), (2.5, 0.19, 0.38), (3.25, 0.23, 0.42)]
    for b, notes in enumerate(chords):
        for hb, vel, d_b in hits:
            t0 = b * BAR + hb * BEAT
            for k, m in enumerate(notes):
                put(buf, staccato_pluck(mhz(m), d_b * BEAT), t0 + k * 0.008, gain=vel, pan=-0.30 + 0.15 * k)

    # Catchy upper-register hook top-line ("Said you're not e-ven hun-gry / Why's your fork in my plate")
    motif = [
        (0.00, 78, 0.26), (0.25, 78, 0.24), (0.75, 81, 0.30), (1.25, 78, 0.26), (1.75, 76, 0.34),
        (2.50, 74, 0.28), (3.00, 76, 0.28), (3.50, 78, 0.35),
        (4.00, 79, 0.30), (4.50, 78, 0.26), (5.00, 74, 0.32), (5.75, 71, 0.34),
        (6.50, 74, 0.26), (7.00, 76, 0.28), (7.50, 74, 0.34),
        (8.00, 76, 0.28), (8.50, 78, 0.26), (9.00, 79, 0.32), (9.75, 78, 0.30),
        (10.50, 76, 0.26), (11.00, 74, 0.28), (11.50, 76, 0.34),
        (12.00, 78, 0.30), (12.75, 76, 0.26), (13.25, 74, 0.28), (13.75, 73, 0.32),
        (14.50, 70, 0.35), (15.25, 73, 0.35), (15.75, 74, 0.25),
    ]
    for bt, m, d_b in motif:
        put(buf, staccato_pluck(mhz(m), d_b * BEAT, bright=0.64), bt * BEAT, gain=0.22, pan=0.22 * math.sin(bt * 1.3))

    # Bouncy mono 808 sub-bass with octave pops and bar-4 climb
    bass = [
        (0.0, 47, 0.70, None), (1.5, 47, 0.45, 54), (2.5, 47, 0.65, None), (3.5, 45, 0.45, None),
        (4.0, 43, 0.70, None), (5.5, 43, 0.45, 50), (6.5, 43, 0.65, None), (7.5, 42, 0.45, None),
        (8.0, 40, 0.70, None), (9.5, 40, 0.45, 47), (10.5, 40, 0.65, None), (11.5, 40, 0.45, None),
        (12.0, 42, 0.70, None), (13.5, 42, 0.45, 49), (14.5, 42, 0.60, None), (15.5, 46, 0.45, 42),
    ]
    for bt, m, d_b, g_m in bass:
        put(buf, bouncy_808(mhz(m), d_b * BEAT, mhz(g_m) if g_m else None), bt * BEAT, gain=0.38, pan=0.0)

    if not args.no_drums:
        k_sig = kick_punch()
        for b in range(4):
            for kb, g in ((0.0, 0.56), (1.5, 0.38), (2.5, 0.48), (3.75, 0.30)):
                put(buf, k_sig, (b * 4.0 + kb) * BEAT, gain=g, pan=0.0)
            for sb in (1.0, 3.0):
                put(buf, clap_snap(rng), (b * 4.0 + sb) * BEAT, gain=0.32, pan=0.08 if sb == 1.0 else -0.08)
            for step in range(8):
                swing = 0.03 if step % 2 == 1 else 0.0
                put(buf, hat_tick(rng, 1.0 if step % 2 == 0 else 0.55),
                    (b * 4.0 + step * 0.5 + swing) * BEAT, gain=0.14, pan=-0.16 if step % 2 == 0 else 0.16)

    buf = np.tanh(buf * 1.25)
    buf = buf / (np.max(np.abs(buf)) + 1e-9) * 0.82
    scratch = os.path.expanduser("~/studio/tmp/not_even_hungry_seed_raw.wav")
    with wave.open(scratch, "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes((buf * 32767.0).astype(np.int16).tobytes())

    if shutil.which("sox"):
        subprocess.run([
            "sox", scratch, "-b", "24", args.out,
            "highpass", "30", "equalizer", "2800", "1.4q", "+1.4",
            "treble", "+1.6", "11000", "0.7s", "reverb", "12", "35", "55", "75", "5", "-8",
            "gain", "-n", "-2.5"
        ], check=True)
        os.remove(scratch)
    else:
        shutil.move(scratch, args.out)
    print(f"Seed written: {args.out}")

if __name__ == "__main__":
    main()
