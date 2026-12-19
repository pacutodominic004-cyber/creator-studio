#!/usr/bin/env python3
import argparse, math, os, shutil, subprocess, wave
import numpy as np

SR = 48000
KEYS = {"C":0,"C#":1,"Db":1,"D":2,"D#":3,"Eb":3,"E":4,"F":5,"F#":6,"Gb":6,"G":7,"G#":8,"Ab":8,"A":9,"A#":10,"Bb":10,"B":11}

def key_shift(k):
    root = k.strip().replace("min", "").replace("m", "")
    s = KEYS.get(root[:2], KEYS.get(root[:1], 4)) - 4
    return s - 12 if s > 6 else (s + 12 if s < -6 else s)

def m2f(m):
    return 440.0 * (2.0 ** ((m - 69.0) / 12.0))

def elec_guitar(freq, dur, vel, bright=1.0):
    n = max(64, int(round(dur * SR)))
    t = np.arange(n, dtype=np.float64) / SR
    env = np.minimum(1.0, t / 0.009) * np.exp(-t / max(0.35, dur * 0.78))
    rn = min(n, int(0.06 * SR))
    env[-rn:] *= np.linspace(1.0, 0.0, rn)
    sig = (np.sin(2*np.pi*freq*t)
           + 0.36 * np.exp(-t/0.55) * np.sin(4*np.pi*freq*t)
           + 0.14 * bright * np.exp(-t/0.24) * np.sin(6*np.pi*freq*t)
           + 0.06 * bright * np.exp(-t/0.09) * np.sin(8*np.pi*freq*t))
    return vel * np.tanh(sig * 1.25) * env

def sub_bass(freq, dur, vel):
    n = max(64, int(round(dur * SR)))
    t = np.arange(n, dtype=np.float64) / SR
    env = np.minimum(1.0, t / 0.018) * np.exp(-t / max(0.6, dur * 0.95))
    rn = min(n, int(0.05 * SR))
    env[-rn:] *= np.linspace(1.0, 0.0, rn)
    sig = 0.88 * np.sin(2*np.pi*freq*t) + 0.22 * np.exp(-t/0.4) * np.sin(4*np.pi*freq*t)
    return vel * env * sig

def ghost_pad(freq, dur, vel):
    n = max(64, int(round(dur * SR)))
    t = np.arange(n, dtype=np.float64) / SR
    env = np.sin(np.pi * np.clip(t / max(0.1, dur), 0.0, 1.0)) ** 1.4
    vib = 1.0 + 0.0025 * np.sin(2*np.pi*4.8*t)
    sig = 0.7 * np.sin(2*np.pi*freq*vib*t) + 0.3 * np.sin(4*np.pi*freq*t)
    return vel * env * sig

def deep_kick(vel):
    n = int(0.32 * SR)
    t = np.arange(n, dtype=np.float64) / SR
    ph = 2 * np.pi * (46.0 * t + 78.0 * 0.032 * (1.0 - np.exp(-t / 0.032)))
    return vel * np.tanh(np.sin(ph) * 1.4) * np.exp(-t / 0.095)

def rim_snare(vel, rng):
    n = int(0.18 * SR)
    t = np.arange(n, dtype=np.float64) / SR
    body = 0.55 * np.sin(2*np.pi*215.0*t) * np.exp(-t/0.022)
    snap = rng.standard_normal(n) * (0.6*np.sin(2*np.pi*1850*t) + 0.4) * np.exp(-t/0.045)
    sig = body + 0.75 * snap
    return vel * sig / (np.max(np.abs(sig)) + 1e-8)

def add_st(buf, sec, mono, pan=0.0):
    i0 = int(round(sec * SR))
    if i0 < 0 or i0 >= buf.shape[0]: return
    m = min(len(mono), buf.shape[0] - i0)
    ang = (pan + 1.0) * math.pi * 0.25
    buf[i0:i0+m, 0] += mono[:m] * math.cos(ang)
    buf[i0:i0+m, 1] += mono[:m] * math.sin(ang)

# Em7 -> Cmaj7 -> G -> Bm7 (16 beats = 4 bars @ 74 BPM)
CHORDS = [
    (0.0,  [40, 47, 52, 55, 62], 3.85, 0.34), (2.5,  [52, 55, 59, 62], 1.40, 0.16),
    (4.0,  [48, 52, 55, 59, 64], 3.85, 0.34), (6.5,  [52, 55, 59, 64], 1.40, 0.16),
    (8.0,  [43, 50, 55, 59, 62], 3.85, 0.34), (10.5, [50, 55, 59, 62], 1.40, 0.16),
    (12.0, [47, 50, 54, 57, 62], 3.85, 0.34), (14.5, [50, 54, 57, 62], 1.40, 0.16),
]

BASS = [
    (0.0, 28, 2.40, 0.48), (2.75, 35, 1.10, 0.30),
    (4.0, 36, 2.40, 0.48), (6.75, 35, 1.10, 0.30),
    (8.0, 31, 2.40, 0.48), (10.75, 33, 1.10, 0.30),
    (12.0, 35, 2.40, 0.48), (14.75, 33, 0.60, 0.28), (15.5, 31, 0.50, 0.30),
]

# Haunting vocal-driving E Minor guitar/bell top-line motif
MELODY = [
    (0.50, 71, 0.90, 0.40), (1.50, 67, 0.55, 0.36), (2.00, 64, 1.40, 0.42), (3.50, 66, 0.50, 0.32),
    (4.50, 67, 0.85, 0.42), (5.50, 66, 0.55, 0.36), (6.00, 64, 1.35, 0.44), (7.50, 62, 0.50, 0.32),
    (8.50, 71, 0.85, 0.44), (9.50, 69, 0.55, 0.38), (10.00, 67, 1.35, 0.44), (11.50, 66, 0.50, 0.34),
    (12.50, 66, 0.85, 0.40), (13.50, 67, 0.55, 0.38), (14.00, 69, 0.95, 0.42), (15.00, 71, 0.90, 0.45),
]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--key", default="Em")
    ap.add_argument("--bpm", type=float, default=74.0)
    ap.add_argument("--bars", type=int, default=4)
    ap.add_argument("--no_drums", action="store_true")
    ap.add_argument("--name", default="Mirage_Seed_74bpm_Em")
    ap.add_argument("--outdir", default="/sdcard/Download")
    a = ap.parse_args()

    tr, bsec = key_shift(a.key), 60.0 / a.bpm
    total = int(round(a.bars * 4.0 * bsec * SR))
    gtr, mel, pad, low = (np.zeros((total, 2)) for _ in range(4))
    rng = np.random.default_rng(7)

    for cyc in range(max(1, (a.bars + 3) // 4)):
        off = cyc * 16.0
        for bt, notes, dur, vel in CHORDS:
            for idx, m in enumerate(notes):
                add_st(gtr, (off + bt) * bsec + idx * 0.026, elec_guitar(m2f(m + tr), dur * bsec, vel / math.sqrt(len(notes)), 0.95), (idx - 2) * 0.16)
        for idx, (bt, m, dur, vel) in enumerate(MELODY):
            add_st(mel, (off + bt) * bsec, elec_guitar(m2f(m + tr), dur * bsec, vel, 1.45), -0.18 if idx % 2 == 0 else 0.18)
        for bt, m, dur, vel in BASS:
            add_st(low, (off + bt) * bsec, sub_bass(m2f(m + tr), dur * bsec, vel), 0.0)
        for bt, m in ((0.0, 71), (4.0, 72), (8.0, 71), (12.0, 74)):
            add_st(pad, (off + bt) * bsec, ghost_pad(m2f(m + tr), 3.9 * bsec, 0.075), 0.25 if int(bt) % 8 == 0 else -0.25)
        if not a.no_drums:
            for bar in range(4):
                b0 = off + bar * 4.0
                for kb, kv in ((0.0, 0.56), (1.75, 0.34), (2.75, 0.28)):
                    add_st(low, (b0 + kb) * bsec, deep_kick(kv), 0.0)
                add_st(gtr, (b0 + 2.0) * bsec, rim_snare(0.32, rng), 0.05)

    amb = gtr + mel * 1.15 + pad
    wet = np.zeros_like(amb)
    for d_ms, g in ((43, 0.22), (97, 0.16), (167, 0.11)):
        d = int(d_ms * SR / 1000)
        if d < total:
            wet[d:, 0] += amb[:-d, 1] * g
            wet[d:, 1] += amb[:-d, 0] * g
    mix = np.tanh((amb + wet + low) * 1.12)
    mix = mix / (np.max(np.abs(mix)) + 1e-8) * 0.85
    fi, fo = min(total, int(0.012 * SR)), min(total, int(0.035 * SR))
    mix[:fi] *= np.linspace(0.0, 1.0, fi)[:, None]
    mix[-fo:] *= np.linspace(1.0, 0.0, fo)[:, None]

    os.makedirs(a.outdir, exist_ok=True)
    raw_p = os.path.join(os.path.expanduser("~/studio/tmp"), f"{a.name}_raw.wav")
    os.makedirs(os.path.dirname(raw_p), exist_ok=True)
    out_p = os.path.join(a.outdir, f"{a.name}.wav")
    pcm = (np.clip(mix, -1.0, 1.0) * 32767.0).astype(np.int16)
    with wave.open(raw_p, "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR); wf.writeframes(pcm.tobytes())
    if shutil.which("sox"):
        subprocess.run(["sox", raw_p, "-b", "24", "-r", str(SR), out_p, "highpass", "28", "equalizer", "280", "1.2q", "-1.4", "reverb", "34", "55", "72", "88", "18", "0", "norm", "-1.2"], check=True)
        os.remove(raw_p)
    else:
        shutil.move(raw_p, out_p)
    print(f"OK! Seed ready: {out_p} ({total / SR:.2f}s @ {a.bpm:.0f} BPM, {a.key})")

if __name__ == "__main__":
    main()
