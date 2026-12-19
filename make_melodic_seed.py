#!/usr/bin/env python3
import argparse, math, os, shutil, subprocess, wave
import numpy as np

SR = 48000
KEYS = {"C":0,"C#":1,"Db":1,"D":2,"D#":3,"Eb":3,"E":4,"F":5,"F#":6,"Gb":6,"G":7,"G#":8,"Ab":8,"A":9,"A#":10,"Bb":10,"B":11}

def parse_key(k):
    root = k.strip().replace("min", "").replace("m", "")
    s = KEYS.get(root[:2], KEYS.get(root[:1], 0))
    return s - 12 if s > 6 else s

def m2f(m):
    return 440.0 * (2.0 ** ((m - 69.0) / 12.0))

def rhodes_note(freq, dur, vel, bright=1.0):
    n = max(64, int(round(dur * SR)))
    t = np.arange(n, dtype=np.float64) / SR
    att = np.minimum(1.0, t / 0.006)
    env = att * np.exp(-t / max(0.24, dur * 0.65))
    rn = min(n, int(0.045 * SR))
    env[-rn:] *= np.linspace(1.0, 0.0, rn)
    h1 = np.sin(2.0 * np.pi * freq * t)
    h2 = 0.22 * np.exp(-t / 0.45) * np.sin(4.0 * np.pi * freq * t)
    h3 = 0.06 * bright * np.exp(-t / 0.18) * np.sin(6.0 * np.pi * freq * t)
    tine = 0.055 * bright * np.exp(-t / 0.032) * np.sin(14.0 * np.pi * freq * t)
    return vel * env * (h1 + h2 + h3 + tine)

def bass_note(freq, dur, vel):
    n = max(64, int(round(dur * SR)))
    t = np.arange(n, dtype=np.float64) / SR
    att = np.minimum(1.0, t / 0.012)
    env = att * np.exp(-t / max(0.35, dur * 0.85))
    rn = min(n, int(0.035 * SR))
    env[-rn:] *= np.linspace(1.0, 0.0, rn)
    sig = (0.82 * np.sin(2.0 * np.pi * freq * t)
           + 0.28 * np.exp(-t / 0.35) * np.sin(4.0 * np.pi * freq * t)
           + 0.06 * np.exp(-t / 0.15) * np.sin(6.0 * np.pi * freq * t))
    return vel * env * sig

def snap_hit(vel, rng):
    n = int(0.075 * SR)
    t = np.arange(n, dtype=np.float64) / SR
    e = 0.55 * np.exp(-t / 0.008) + 0.85 * np.where(t >= 0.009, np.exp(-(t - 0.009) / 0.014), 0.0)
    sig = rng.standard_normal(n) * (0.65 * np.sin(2.0 * np.pi * 2100.0 * t) + 0.35 * np.sin(2.0 * np.pi * 1300.0 * t)) * e
    return vel * sig / (np.max(np.abs(sig)) + 1e-8)

def add_stereo(buf, start_sec, mono, pan=0.0):
    i0 = int(round(start_sec * SR))
    if i0 < 0 or i0 >= buf.shape[0]: return
    m = min(len(mono), buf.shape[0] - i0)
    ang = (pan + 1.0) * math.pi * 0.25
    buf[i0:i0+m, 0] += mono[:m] * math.cos(ang)
    buf[i0:i0+m, 1] += mono[:m] * math.sin(ang)

CHORDS_RNB = [
    (0.0,  [48, 51, 58, 62, 67], 2.25, 0.31), (1.5,  [58, 62, 67], 1.20, 0.16),
    (4.0,  [44, 48, 55, 58, 63], 2.25, 0.31), (5.5,  [55, 58, 63], 1.20, 0.16),
    (8.0,  [41, 48, 51, 56, 67], 2.25, 0.30), (9.5,  [51, 56, 60, 67], 1.20, 0.15),
    (12.0, [43, 51, 56, 60, 65], 2.00, 0.31), (14.0, [43, 50, 53, 59, 63], 1.95, 0.30),
]

BASS_RNB = [
    (0.0, 36, 1.45, 0.44), (1.5, 36, 0.45, 0.28), (2.5, 43, 0.50, 0.30), (3.5, 34, 0.45, 0.30),
    (4.0, 32, 1.45, 0.44), (5.5, 32, 0.45, 0.28), (6.5, 39, 0.50, 0.30), (7.5, 31, 0.45, 0.28),
    (8.0, 29, 1.45, 0.45), (9.5, 29, 0.45, 0.28), (10.5, 36, 0.50, 0.30), (11.5, 30, 0.45, 0.28),
    (12.0, 31, 1.75, 0.44), (14.0, 31, 0.85, 0.38), (15.0, 38, 0.45, 0.32), (15.5, 35, 0.45, 0.34),
]

MELODIES = {
    "confessions": [
        (0.50, 67, 0.55, 0.37), (1.00, 70, 0.50, 0.41), (1.50, 72, 1.20, 0.48), (2.75, 70, 0.35, 0.35), (3.00, 67, 0.85, 0.38),
        (4.50, 75, 0.55, 0.44), (5.00, 72, 0.50, 0.41), (5.50, 70, 1.15, 0.47), (6.75, 67, 0.45, 0.35), (7.25, 68, 0.70, 0.38),
        (8.50, 68, 0.50, 0.38), (9.00, 72, 0.50, 0.42), (9.50, 75, 0.95, 0.48), (10.50, 77, 0.50, 0.44), (11.00, 75, 0.48, 0.40), (11.50, 72, 0.50, 0.38),
        (12.00, 74, 1.00, 0.46), (13.00, 72, 0.50, 0.40), (13.50, 71, 1.05, 0.44), (14.75, 67, 0.38, 0.34), (15.25, 70, 0.65, 0.40),
    ],
    "midnight": [
        (0.00, 75, 0.75, 0.44), (0.75, 74, 0.45, 0.38), (1.25, 72, 1.00, 0.44), (2.50, 70, 0.50, 0.36), (3.00, 67, 0.85, 0.38),
        (4.00, 72, 0.75, 0.44), (4.75, 70, 0.45, 0.38), (5.25, 68, 1.00, 0.44), (6.50, 67, 0.50, 0.36), (7.00, 63, 0.85, 0.38),
        (8.50, 72, 0.50, 0.42), (9.00, 75, 0.50, 0.46), (9.50, 74, 0.50, 0.40), (10.00, 72, 1.00, 0.44), (11.25, 68, 0.65, 0.38),
        (12.00, 72, 0.80, 0.42), (13.00, 71, 0.85, 0.44), (14.00, 74, 0.85, 0.44), (15.00, 71, 0.45, 0.36), (15.50, 74, 0.45, 0.40),
    ],
}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--key", default="Cm")
    ap.add_argument("--bpm", type=float, default=94.0)
    ap.add_argument("--style", choices=list(MELODIES.keys()), default="confessions")
    ap.add_argument("--bars", type=int, default=4)
    ap.add_argument("--no_snaps", action="store_true")
    ap.add_argument("--no_vinyl", action="store_true")
    ap.add_argument("--name", default="Melodic_Seed")
    ap.add_argument("--outdir", default="/sdcard/Download")
    a = ap.parse_args()

    tr, bsec = parse_key(a.key), 60.0 / a.bpm
    total = int(round(a.bars * 4.0 * bsec * SR))
    keys, mel, low = np.zeros((total, 2)), np.zeros((total, 2)), np.zeros((total, 2))
    rng = np.random.default_rng(42)

    for cyc in range(max(1, (a.bars + 3) // 4)):
        off = cyc * 16.0
        for bt, notes, dur, vel in CHORDS_RNB:
            for idx, m in enumerate(notes):
                add_stereo(keys, (off + bt) * bsec + idx * 0.020, rhodes_note(m2f(m + tr), dur * bsec, vel / math.sqrt(len(notes)), 0.85), (idx - 2) * 0.14)
        for idx, (bt, m, dur, vel) in enumerate(MELODIES[a.style]):
            add_stereo(mel, (off + bt) * bsec, rhodes_note(m2f(m + tr), dur * bsec, vel, 1.45), -0.14 if idx % 2 == 0 else 0.14)
        for bt, m, dur, vel in BASS_RNB:
            add_stereo(low, (off + bt) * bsec, bass_note(m2f(m + tr), dur * bsec, vel), 0.0)
        if not a.no_snaps:
            for sb in (1, 3, 5, 7, 9, 11, 13, 15):
                add_stereo(low, (off + sb) * bsec, snap_hit(0.18, rng), 0.08 if sb % 4 == 1 else -0.08)

    t = np.arange(total, dtype=np.float64) / SR
    lfo = 0.5 * (1.0 + np.sin(2.0 * np.pi * (a.bpm / 40.0) * t))
    keys[:, 0] *= 0.78 + 0.22 * lfo
    keys[:, 1] *= 1.00 - 0.22 * lfo

    air = keys + mel
    wet = np.zeros_like(air)
    for d_ms, g in ((29, 0.16), (67, 0.12), (113, 0.08)):
        d = int(d_ms * SR / 1000)
        if d < total:
            wet[d:, 0] += air[:-d, 1] * g
            wet[d:, 1] += air[:-d, 0] * g
    mix = keys + mel * 1.12 + wet + low
    if not a.no_vinyl:
        v = rng.standard_normal((total, 2))
        mix += np.cumsum(v, axis=0) * 0.0 + (v * 0.0012)
    mix = np.tanh(mix * 1.15)
    mix = mix / (np.max(np.abs(mix)) + 1e-8) * 0.84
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
        subprocess.run(["sox", raw_p, "-b", "24", "-r", str(SR), out_p, "highpass", "28", "equalizer", "300", "1.2q", "-1.2", "reverb", "24", "55", "65", "85", "12", "0", "norm", "-1.2"], check=True)
        os.remove(raw_p)
    else:
        shutil.move(raw_p, out_p)
    print(f"OK! Melodic seed ready: {out_p} ({total / SR:.2f}s @ {a.bpm:.0f} BPM, {a.key}, {a.style})")

if __name__ == "__main__":
    main()
