#!/usr/bin/env python3
import argparse, math, os, subprocess, wave
import numpy as np

SR = 48000
BPM = 100.0
BEAT = 60.0 / BPM
BAR = 4.0 * BEAT
TOTAL_S = 4.0 * BAR

def m2f(m):
    return 440.0 * (2.0 ** ((m - 69) / 12.0))

def add_sig(buf, start_s, sig, gain_l, gain_r):
    i0 = int(round(start_s * SR))
    if i0 >= len(buf):
        return
    n = min(len(sig), len(buf) - i0)
    if n > 0:
        buf[i0:i0 + n, 0] += sig[:n] * gain_l
        buf[i0:i0 + n, 1] += sig[:n] * gain_r

def clean_guitar(midi, dur_s, vel=1.0):
    n = int(SR * dur_s)
    t = np.arange(n) / SR
    f = m2f(midi)
    env = (1.0 - np.exp(-t / 0.004)) * np.exp(-t / 0.58)
    s = (0.62 * np.sin(2 * np.pi * f * t)
         + 0.28 * np.sin(2 * np.pi * 2 * f * t) * np.exp(-t * 2.4)
         + 0.14 * np.sin(2 * np.pi * 3 * f * t) * np.exp(-t * 5.0)
         + 0.06 * np.sin(2 * np.pi * 4 * f * t) * np.exp(-t * 8.0))
    return (s * env * vel).astype(np.float32)

def rhodes_tone(midi, dur_s, vel=0.35):
    n = int(SR * dur_s)
    t = np.arange(n) / SR
    f = m2f(midi)
    env = (1.0 - np.exp(-t / 0.025)) * np.exp(-t / 1.45)
    trem = 1.0 + 0.05 * np.sin(2 * np.pi * 3.2 * t)
    s = np.sin(2 * np.pi * f * t) + 0.16 * np.sin(2 * np.pi * 2 * f * t) * np.exp(-t * 3.0)
    return (s * env * trem * vel).astype(np.float32)

def afro_bass(midi, dur_s, vel=0.85):
    n = int(SR * dur_s)
    t = np.arange(n) / SR
    f = m2f(midi)
    glide = f * (1.0 + 0.18 * np.exp(-t / 0.018))
    phase = 2 * np.pi * np.cumsum(glide) / SR
    env = (1.0 - np.exp(-t / 0.008)) * np.exp(-t / 0.65)
    s = 0.78 * np.sin(phase) + 0.28 * np.sin(2 * phase) * np.exp(-t * 2.5)
    return (np.tanh(s * 1.15) * env * vel).astype(np.float32)

def vocal_haze(midi, dur_s, vel=0.14):
    n = int(SR * dur_s)
    t = np.arange(n) / SR
    f = m2f(midi)
    vib = 1.0 + 0.006 * np.sin(2 * np.pi * 4.8 * t)
    ph = 2 * np.pi * np.cumsum(f * vib) / SR
    env = np.sin(np.pi * np.clip(t / dur_s, 0, 1)) ** 1.4
    s = 0.7 * np.sin(ph) + 0.3 * np.sin(2 * ph)
    return (s * env * vel).astype(np.float32)

def afro_kick():
    n = int(SR * 0.22); t = np.arange(n) / SR
    f = 48.0 + 95.0 * np.exp(-t / 0.024)
    return (np.tanh(1.3 * np.sin(2 * np.pi * np.cumsum(f) / SR)) * np.exp(-t / 0.095) * 0.72).astype(np.float32)

def afro_rim():
    n = int(SR * 0.075); t = np.arange(n) / SR
    rng = np.random.default_rng(7)
    s = (0.65 * np.sin(2 * np.pi * 440 * t) + 0.35 * np.sin(2 * np.pi * 1180 * t)
         + 0.25 * rng.normal(0, 1, n) * np.exp(-t / 0.009))
    return (s * np.exp(-t / 0.018) * 0.36).astype(np.float32)

def shaker(accent=1.0):
    n = int(SR * 0.06); t = np.arange(n) / SR
    rng = np.random.default_rng(19)
    nz = rng.normal(0, 1, n)
    hp = np.diff(nz, prepend=0.0)
    return (hp * np.exp(-t / 0.016) * 0.08 * accent).astype(np.float32)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no_drums", action="store_true")
    args = ap.parse_args()

    buf = np.zeros((int(round(TOTAL_S * SR)), 2), dtype=np.float32)
    chords = [
        (0, [56, 59, 63, 66], 32, [68, 71, 75, 73, 71]),  # G#m7
        (1, [54, 58, 61, 68], 30, [73, 71, 68, 66, 68]),  # F#add9
        (2, [52, 56, 59, 63], 40, [71, 75, 78, 75, 73]),  # Emaj7
        (3, [51, 54, 58, 61], 39, [73, 71, 68, 66, 63]),  # D#m7
    ]
    arp_beats = [0.0, 0.5, 1.0, 1.75, 2.5, 3.25]
    top_beats = [0.75, 1.5, 2.0, 2.75, 3.5]

    for b_idx, notes, bass_m, motif in chords:
        t0 = b_idx * BAR
        for idx, m in enumerate(notes):
            add_sig(buf, t0 + idx * 0.022, rhodes_tone(m, BAR * 0.95, 0.14), 0.72, 0.88)
        for j, bt in enumerate(arp_beats):
            m = notes[j % len(notes)] + (12 if j >= 4 else 0)
            g = clean_guitar(m, 0.95, 0.24)
            pan_l, pan_r = (0.85, 0.45) if j % 2 == 0 else (0.45, 0.85)
            add_sig(buf, t0 + bt * BEAT, g, pan_l, pan_r)
        for bt, m in zip(top_beats, motif):
            add_sig(buf, t0 + bt * BEAT, clean_guitar(m, 0.78, 0.22), 0.62, 0.78)
        add_sig(buf, t0 + 0.0, afro_bass(bass_m, 1.15, 0.58), 0.70, 0.70)
        add_sig(buf, t0 + 1.5 * BEAT, afro_bass(bass_m + 12, 0.65, 0.34), 0.70, 0.70)
        add_sig(buf, t0 + 2.5 * BEAT, afro_bass(bass_m, 0.85, 0.52), 0.70, 0.70)
        if b_idx == 3:
            add_sig(buf, t0 + 3.5 * BEAT, afro_bass(42, 0.45, 0.42), 0.70, 0.70)
        add_sig(buf, t0 + 0.25 * BEAT, vocal_haze(motif[0] + 12, BAR * 0.85, 0.11), 0.90, 0.35)
        add_sig(buf, t0 + 1.50 * BEAT, vocal_haze(motif[2], BAR * 0.60, 0.09), 0.35, 0.90)

        if not args.no_drums:
            for kb in [0.0, 1.0, 2.0, 3.0]:
                add_sig(buf, t0 + kb * BEAT, afro_kick(), 0.70, 0.70)
            for rb in [0.75, 1.5, 2.75, 3.5]:
                add_sig(buf, t0 + rb * BEAT, afro_rim(), 0.62, 0.72)
            for s_idx in range(8):
                add_sig(buf, t0 + s_idx * 0.5 * BEAT, shaker(1.0 if s_idx % 2 == 0 else 0.55), 0.45, 0.85)

    peak = np.max(np.abs(buf)) + 1e-8
    buf = np.clip(buf / peak * 0.82, -1.0, 1.0)
    tag = "NoDrums" if args.no_drums else "Groove"
    raw = os.path.expanduser(f"~/studio/tmp/orbit_seed_{tag}_raw.wav")
    out = f"/sdcard/Download/01_Stay_In_My_Orbit_Seed_{tag}_100bpm_Gsm.wav"
    with wave.open(raw, "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes((buf * 32767.0).astype("<i2").tobytes())
    subprocess.run(["sox", "-G", raw, "-b", "24", "-r", "48000", out,
                    "reverb", "24", "48", "72", "85", "8", "-6", "gain", "-n", "-1.5"], check=True)
    os.remove(raw)
    print(f"Created: {out}")

if __name__ == "__main__":
    main()
