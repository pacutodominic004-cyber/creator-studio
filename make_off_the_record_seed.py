#!/usr/bin/env python3
import argparse, math, os, shutil, subprocess, wave
import numpy as np

SR = 48000
BPM = 80.0
BEAT = 60.0 / BPM        # 0.750s
BAR = 4.0 * BEAT         # 3.000s
DUR = 4.0 * BAR          # 12.000s
N = int(round(DUR * SR))

def midi_hz(m):
    return 440.0 * (2.0 ** ((m - 69) / 12.0))

def add_sig(buf, sig, start_s, gain=1.0, pan=0.0):
    i0 = int(round(start_s * SR))
    if i0 >= N:
        return
    i1 = min(N, i0 + len(sig))
    seg = sig[:i1 - i0] * gain
    l_g = math.cos((pan + 1.0) * math.pi / 4.0)
    r_g = math.sin((pan + 1.0) * math.pi / 4.0)
    buf[i0:i1, 0] += seg * l_g
    buf[i0:i1, 1] += seg * r_g

def rhodes_bell(hz, dur_s, bright=0.35):
    n = max(1, int(round(dur_s * SR)))
    t = np.arange(n, dtype=np.float64) / SR
    atk = np.minimum(1.0, t / 0.006)
    env = atk * np.exp(-t * 2.2)
    tine = np.sin(2 * math.pi * hz * 7.0 * t) * np.exp(-t * 24.0) * bright
    body = (np.sin(2 * math.pi * hz * t)
            + 0.28 * np.sin(2 * math.pi * hz * 2.0 * t) * np.exp(-t * 3.8)
            + 0.10 * np.sin(2 * math.pi * hz * 3.0 * t) * np.exp(-t * 6.5))
    return (body + tine) * env

def pluck_motif(hz, dur_s):
    n = max(1, int(round(dur_s * SR)))
    t = np.arange(n, dtype=np.float64) / SR
    env = np.minimum(1.0, t / 0.004) * np.exp(-t * 6.8)
    s = (np.sin(2 * math.pi * hz * t)
         + 0.42 * np.sin(2 * math.pi * hz * 2.0 * t) * np.exp(-t * 11.0)
         + 0.18 * np.sin(2 * math.pi * hz * 4.0 * t) * np.exp(-t * 20.0))
    return s * env

def mono_sub(hz, dur_s):
    n = max(1, int(round(dur_s * SR)))
    t = np.arange(n, dtype=np.float64) / SR
    env = np.minimum(1.0, t / 0.012) * np.exp(-t * 1.45)
    rel = np.minimum(1.0, (dur_s - t) / 0.025)
    return (np.sin(2 * math.pi * hz * t) + 0.16 * np.sin(4 * math.pi * hz * t)) * env * np.clip(rel, 0.0, 1.0)

def kick_hit():
    n = int(0.24 * SR)
    t = np.arange(n, dtype=np.float64) / SR
    f = 46.0 + 95.0 * np.exp(-t * 34.0)
    ph = 2 * math.pi * np.cumsum(f) / SR
    return np.sin(ph) * np.exp(-t * 13.5) * np.minimum(1.0, t / 0.003)

def snap_hit(rng):
    n = int(0.11 * SR)
    t = np.arange(n, dtype=np.float64) / SR
    noise = rng.normal(0.0, 1.0, n)
    click = np.sin(2 * math.pi * 2450.0 * t) * np.exp(-t * 85.0)
    env = (np.exp(-t * 48.0) + 0.45 * np.exp(-np.maximum(0.0, t - 0.014) * 65.0))
    return (0.65 * noise * env + 0.35 * click) * np.minimum(1.0, t / 0.002)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no_drums", action="store_true", help="Omit kick and finger snaps")
    ap.add_argument("-o", "--out", default="/sdcard/Download/Off_The_Record_Seed_80bpm_Bm.wav")
    args = ap.parse_args()

    rng = np.random.default_rng(2008)
    buf = np.zeros((N, 2), dtype=np.float64)

    # Bar chords: Em9 | A13 | F#m7 | Bm9 (hand-rolled syncopated bounces)
    chords = [
        [52, 55, 59, 62, 66],  # Em9
        [45, 55, 61, 64, 66],  # A13
        [42, 57, 61, 64, 69],  # F#m7
        [47, 50, 57, 61, 66],  # Bm9
    ]
    for b, notes in enumerate(chords):
        for hit_beat, vel, d_b in ((0.0, 0.24, 1.65), (1.75, 0.17, 1.15), (3.0, 0.15, 0.90)):
            t0 = b * BAR + hit_beat * BEAT
            for k, m in enumerate(notes):
                add_sig(buf, rhodes_bell(midi_hz(m), d_b * BEAT), t0 + k * 0.014, gain=vel, pan=-0.22 + 0.11 * k)

    # Active upper-register bouncy vocal-contour top-line motif (B minor)
    motif = [
        (0.00, 78, 0.45), (0.75, 76, 0.40), (1.50, 74, 0.50), (2.25, 76, 0.45), (3.25, 78, 0.55),
        (4.00, 76, 0.45), (4.75, 73, 0.45), (5.50, 76, 0.45), (6.50, 74, 0.50), (7.25, 73, 0.55),
        (8.00, 73, 0.45), (8.75, 74, 0.45), (9.50, 76, 0.50), (10.50, 78, 0.55), (11.50, 76, 0.45),
        (12.00, 74, 0.55), (12.75, 71, 0.50), (13.50, 74, 0.45), (14.25, 76, 0.50), (15.00, 74, 0.70),
    ]
    for bt, m, d_b in motif:
        add_sig(buf, pluck_motif(midi_hz(m), d_b * BEAT), bt * BEAT, gain=0.19, pan=0.18 * math.sin(bt))

    # Melodic mono sub-bass with smooth walk-ups into every bar change
    bass = [
        (0.0, 40, 2.5), (2.75, 40, 0.75), (3.5, 43, 0.5),
        (4.0, 45, 2.5), (6.75, 45, 0.75), (7.5, 43, 0.5),
        (8.0, 42, 2.5), (10.75, 42, 0.75), (11.5, 45, 0.5),
        (12.0, 47, 2.25), (14.5, 45, 0.75), (15.25, 42, 0.75),
    ]
    for bt, m, d_b in bass:
        add_sig(buf, mono_sub(midi_hz(m), d_b * BEAT), bt * BEAT, gain=0.34, pan=0.0)

    if not args.no_drums:
        k_sig = kick_hit()
        for b in range(4):
            for kb, g in ((0.0, 0.46), (2.5, 0.36), (3.75, 0.24)):
                add_sig(buf, k_sig, (b * 4.0 + kb) * BEAT, gain=g, pan=0.0)
            for sb in (1.0, 3.0):
                add_sig(buf, snap_hit(rng), (b * 4.0 + sb) * BEAT, gain=0.22, pan=0.12 if sb == 1.0 else -0.12)

    # Soft studio peak ceiling + safe scratch write in ~/studio/tmp
    buf = np.tanh(buf * 1.15)
    buf = buf / (np.max(np.abs(buf)) + 1e-9) * 0.78
    scratch = os.path.expanduser("~/studio/tmp/off_the_record_seed_raw.wav")
    pcm = (buf * 32767.0).astype(np.int16)
    with wave.open(scratch, "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())

    if shutil.which("sox"):
        subprocess.run([
            "sox", scratch, "-b", "24", args.out,
            "highpass", "28", "treble", "+1.4", "10500", "0.7s",
            "reverb", "18", "45", "65", "85", "8", "-10",
            "gain", "-n", "-3.0"
        ], check=True)
        os.remove(scratch)
    else:
        shutil.move(scratch, args.out)
    print(f"Seed written: {args.out}")

if __name__ == "__main__":
    main()
