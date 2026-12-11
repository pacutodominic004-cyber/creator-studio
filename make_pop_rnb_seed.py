#!/usr/bin/env python3
import argparse, math, os, shutil, subprocess, wave
import numpy as np

SR = 48000
KEYS = {"C":0,"C#":1,"Db":1,"D":2,"D#":3,"Eb":3,"E":4,"F":5,"F#":6,"Gb":6,"G":7,"G#":8,"Ab":8,"A":9,"A#":10,"Bb":10,"B":11}

def key_shift(k):
    root = k.strip().replace("maj", "").replace("min", "").replace("m", "")
    s = KEYS.get(root[:2], KEYS.get(root[:1], 11)) - 11
    return s - 12 if s > 6 else (s + 12 if s < -6 else s)

def m2f(m):
    return 440.0 * (2.0 ** ((m - 69.0) / 12.0))

def bell_keys(freq, dur, vel, sparkle=1.0):
    n = max(64, int(round(dur * SR)))
    t = np.arange(n, dtype=np.float64) / SR
    env = np.minimum(1.0, t / 0.004) * np.exp(-t / max(0.18, dur * 0.62))
    rn = min(n, int(0.035 * SR))
    env[-rn:] *= np.linspace(1.0, 0.0, rn)
    sig = (np.sin(2*np.pi*freq*t)
           + 0.30 * np.exp(-t/0.35) * np.sin(4*np.pi*freq*t)
           + 0.14 * sparkle * np.exp(-t/0.14) * np.sin(6*np.pi*freq*t)
           + 0.09 * sparkle * np.exp(-t/0.045) * np.sin(10*np.pi*freq*t))
    return vel * env * sig

def sub_bass(freq, dur, vel):
    n = max(64, int(round(dur * SR)))
    t = np.arange(n, dtype=np.float64) / SR
    env = np.minimum(1.0, t / 0.010) * np.exp(-t / max(0.40, dur * 0.85))
    rn = min(n, int(0.030 * SR))
    env[-rn:] *= np.linspace(1.0, 0.0, rn)
    return vel * env * (0.86 * np.sin(2*np.pi*freq*t) + 0.24 * np.exp(-t/0.30) * np.sin(4*np.pi*freq*t))

def punch_kick(vel):
    n = int(0.24 * SR)
    t = np.arange(n, dtype=np.float64) / SR
    ph = 2*np.pi * (50.0*t + 95.0*0.024*(1.0 - np.exp(-t/0.024)))
    return vel * np.tanh(np.sin(ph) * 1.45) * np.exp(-t/0.075)

def crisp_snare(vel, rng):
    n = int(0.16 * SR)
    t = np.arange(n, dtype=np.float64) / SR
    body = 0.50 * np.sin(2*np.pi*205*t) * np.exp(-t/0.020)
    crack = rng.standard_normal(n) * (0.55*np.sin(2*np.pi*2600*t) + 0.45) * np.exp(-t/0.038)
    sig = body + 0.85 * crack
    return vel * sig / (np.max(np.abs(sig)) + 1e-8)

def tight_hat(vel, rng):
    n = int(0.045 * SR)
    t = np.arange(n, dtype=np.float64) / SR
    sig = rng.standard_normal(n) * np.sin(2*np.pi*6200*t) * np.exp(-t/0.011)
    return vel * sig / (np.max(np.abs(sig)) + 1e-8)

def add_st(buf, sec, mono, pan=0.0):
    i0 = int(round(sec * SR))
    if i0 < 0 or i0 >= buf.shape[0]: return
    m = min(len(mono), buf.shape[0] - i0)
    ang = (pan + 1.0) * math.pi * 0.25
    buf[i0:i0+m, 0] += mono[:m] * math.cos(ang)
    buf[i0:i0+m, 1] += mono[:m] * math.sin(ang)

# Badd9 -> F# -> G#m7 -> Eadd9 (16 beats = 4 bars @ 75 BPM)
CHORDS = [
    (0.0,  [47, 54, 59, 61, 63], 2.40, 0.30), (2.5,  [54, 59, 63], 1.25, 0.16),
    (4.0,  [42, 49, 54, 58, 61], 2.40, 0.30), (6.5,  [49, 54, 58], 1.25, 0.16),
    (8.0,  [44, 51, 54, 56, 59], 2.40, 0.30), (10.5, [51, 56, 59], 1.25, 0.16),
    (12.0, [40, 47, 52, 56, 59], 2.40, 0.30), (14.5, [47, 52, 56], 1.25, 0.16),
]

BASS = [
    (0.0, 35, 1.45, 0.46), (1.75, 35, 0.55, 0.32), (2.75, 33, 0.70, 0.30),
    (4.0, 30, 1.45, 0.46), (5.75, 30, 0.55, 0.32), (6.75, 31, 0.70, 0.30),
    (8.0, 32, 1.45, 0.46), (9.75, 32, 0.55, 0.32), (10.75, 30, 0.70, 0.30),
    (12.0, 28, 1.45, 0.46), (13.75, 28, 0.55, 0.32), (14.75, 30, 0.50, 0.32), (15.5, 33, 0.45, 0.34),
]

# Iconic crystalline high-register Pop-R&B arpeggio motif driving vocal melody
ARP = [
    (0.0,75,0.45,0.38),(0.5,78,0.45,0.42),(1.0,83,0.75,0.48),(1.75,78,0.40,0.36),(2.25,75,0.50,0.40),(3.0,73,0.45,0.38),(3.5,71,0.45,0.36),
    (4.0,73,0.45,0.38),(4.5,78,0.45,0.42),(5.0,82,0.75,0.48),(5.75,78,0.40,0.36),(6.25,73,0.50,0.40),(7.0,71,0.45,0.38),(7.5,70,0.45,0.36),
    (8.0,71,0.45,0.38),(8.5,75,0.45,0.42),(9.0,80,0.75,0.48),(9.75,78,0.40,0.38),(10.25,75,0.50,0.40),(11.0,73,0.45,0.38),(11.5,71,0.45,0.36),
    (12.0,71,0.45,0.38),(12.5,76,0.45,0.42),(13.0,80,0.75,0.48),(13.75,78,0.40,0.38),(14.25,76,0.50,0.40),(15.0,75,0.45,0.40),(15.5,73,0.45,0.42),
]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--key", default="B")
    ap.add_argument("--bpm", type=float, default=75.0)
    ap.add_argument("--bars", type=int, default=4)
    ap.add_argument("--no_drums", action="store_true")
    ap.add_argument("--name", default="Gravity_Seed_75bpm_B")
    ap.add_argument("--outdir", default="/sdcard/Download")
    a = ap.parse_args()

    tr, bsec = key_shift(a.key), 60.0 / a.bpm
    total = int(round(a.bars * 4.0 * bsec * SR))
    keys, mel, low = (np.zeros((total, 2)) for _ in range(3))
    rng = np.random.default_rng(2008)

    for cyc in range(max(1, (a.bars + 3) // 4)):
        off = cyc * 16.0
        for bt, notes, dur, vel in CHORDS:
            for idx, m in enumerate(notes):
                add_st(keys, (off + bt) * bsec + idx * 0.016, bell_keys(m2f(m + tr), dur * bsec, vel / math.sqrt(len(notes)), 0.75), (idx - 2) * 0.16)
        for idx, (bt, m, dur, vel) in enumerate(ARP):
            add_st(mel, (off + bt) * bsec, bell_keys(m2f(m + tr), dur * bsec, vel, 1.65), -0.22 if idx % 2 == 0 else 0.22)
        for bt, m, dur, vel in BASS:
            add_st(low, (off + bt) * bsec, sub_bass(m2f(m + tr), dur * bsec, vel), 0.0)
        if not a.no_drums:
            for bar in range(4):
                b0 = off + bar * 4.0
                for kb, kv in ((0.0, 0.58), (0.75, 0.30), (1.75, 0.44), (2.75, 0.36)):
                    add_st(low, (b0 + kb) * bsec, punch_kick(kv), 0.0)
                for sb in (1.0, 3.0):
                    add_st(keys, (b0 + sb) * bsec, crisp_snare(0.38, rng), 0.0)
                for h in range(16):
                    add_st(keys, (b0 + h * 0.25) * bsec, tight_hat(0.11 if h % 2 == 0 else 0.055, rng), 0.18 if h % 4 == 0 else -0.14)

    amb = keys + mel * 1.15
    wet = np.zeros_like(amb)
    for d_ms, g in ((31, 0.18), (73, 0.13), (127, 0.09)):
        d = int(d_ms * SR / 1000)
        if d < total:
            wet[d:, 0] += amb[:-d, 1] * g
            wet[d:, 1] += amb[:-d, 0] * g
    mix = np.tanh((amb + wet + low) * 1.12)
    mix = mix / (np.max(np.abs(mix)) + 1e-8) * 0.85
    fi, fo = min(total, int(0.010 * SR)), min(total, int(0.030 * SR))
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
        subprocess.run(["sox", raw_p, "-b", "24", "-r", str(SR), out_p, "highpass", "28", "equalizer", "280", "1.2q", "-1.3", "treble", "+1.2", "10500", "0.7q", "reverb", "24", "50", "62", "85", "12", "0", "norm", "-1.2"], check=True)
        os.remove(raw_p)
    else:
        shutil.move(raw_p, out_p)
    print(f"OK! Seed ready: {out_p} ({total / SR:.2f}s @ {a.bpm:.0f} BPM, Key of {a.key})")

if __name__ == "__main__":
    main()
