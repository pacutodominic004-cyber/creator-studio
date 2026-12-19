#!/usr/bin/env python3
import argparse, os, subprocess, wave
import numpy as np

SR = 48000
BPM = 100.0
BEAT = 60.0 / BPM
BAR = 4.0 * BEAT
TOTAL_S = 4.0 * BAR

def m2f(m):
    return 440.0 * (2.0 ** ((m - 69) / 12.0))

def add_sig(buf, start_s, sig, gl, gr):
    i0 = int(round(start_s * SR))
    if i0 >= len(buf):
        return
    n = min(len(sig), len(buf) - i0)
    if n > 0:
        buf[i0:i0 + n, 0] += sig[:n] * gl
        buf[i0:i0 + n, 1] += sig[:n] * gr

def chorus_voice_lead(midi, dur_s, prev_midi=None, vel=0.38):
    n = max(1, int(SR * dur_s))
    t = np.arange(n) / SR
    f1 = m2f(midi)
    f0 = m2f(prev_midi) if prev_midi is not None else f1
    glide = f1 + (f0 - f1) * np.exp(-t / 0.045)
    vib = 1.0 + 0.0055 * np.sin(2 * np.pi * 5.2 * t) * (1.0 - np.exp(-t / 0.14))
    ph = 2 * np.pi * np.cumsum(glide * vib) / SR
    env = (1.0 - np.exp(-t / 0.032)) * np.exp(-t / max(0.35, dur_s * 0.85))
    fade_out = np.clip((dur_s - t) / 0.045, 0.0, 1.0)
    s = 0.72 * np.sin(ph) + 0.22 * np.sin(2 * ph) + 0.06 * np.sin(3 * ph)
    return (s * env * fade_out * vel).astype(np.float32)

def clean_guitar(midi, dur_s, vel=0.22):
    n = int(SR * dur_s); t = np.arange(n) / SR; f = m2f(midi)
    env = (1.0 - np.exp(-t / 0.004)) * np.exp(-t / 0.56)
    s = (0.64 * np.sin(2 * np.pi * f * t)
         + 0.26 * np.sin(2 * np.pi * 2 * f * t) * np.exp(-t * 2.6)
         + 0.10 * np.sin(2 * np.pi * 3 * f * t) * np.exp(-t * 5.2))
    return (s * env * vel).astype(np.float32)

def rhodes_pad(midi, dur_s, vel=0.14):
    n = int(SR * dur_s); t = np.arange(n) / SR; f = m2f(midi)
    env = (1.0 - np.exp(-t / 0.03)) * np.exp(-t / 1.55)
    s = np.sin(2 * np.pi * f * t) + 0.14 * np.sin(2 * np.pi * 2 * f * t) * np.exp(-t * 3.0)
    return (s * env * vel).astype(np.float32)

def afro_bass(midi, dur_s, vel=0.58):
    n = int(SR * dur_s); t = np.arange(n) / SR; f = m2f(midi)
    glide = f * (1.0 + 0.14 * np.exp(-t / 0.018))
    ph = 2 * np.pi * np.cumsum(glide) / SR
    env = (1.0 - np.exp(-t / 0.008)) * np.exp(-t / 0.68)
    s = 0.78 * np.sin(ph) + 0.26 * np.sin(2 * ph) * np.exp(-t * 2.5)
    return (np.tanh(s * 1.15) * env * vel).astype(np.float32)

def afro_kick():
    n = int(SR * 0.22); t = np.arange(n) / SR
    f = 48.0 + 92.0 * np.exp(-t / 0.024)
    return (np.tanh(1.25 * np.sin(2 * np.pi * np.cumsum(f) / SR)) * np.exp(-t / 0.095) * 0.68).astype(np.float32)

def afro_rim():
    n = int(SR * 0.07); t = np.arange(n) / SR
    nz = np.random.default_rng(7).normal(0, 1, n)
    s = 0.65 * np.sin(2 * np.pi * 430 * t) + 0.35 * np.sin(2 * np.pi * 1120 * t) + 0.22 * nz * np.exp(-t / 0.008)
    return (s * np.exp(-t / 0.017) * 0.34).astype(np.float32)

def shaker(accent=1.0):
    n = int(SR * 0.055); t = np.arange(n) / SR
    hp = np.diff(np.random.default_rng(19).normal(0, 1, n), prepend=0.0)
    return (hp * np.exp(-t / 0.015) * 0.075 * accent).astype(np.float32)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no_drums", action="store_true")
    args = ap.parse_args()

    buf = np.zeros((int(round(TOTAL_S * SR)), 2), dtype=np.float32)
    chords = [
        (0, [56, 59, 63, 66], 44, [(0.25, 75, 0.50), (0.75, 73, 0.50), (1.25, 71, 0.55), (1.80, 70, 0.40), (2.25, 71, 0.55), (2.80, 68, 1.15)]),
        (1, [54, 58, 61, 68], 42, [(0.35, 73, 0.45), (0.80, 71, 0.45), (1.25, 70, 0.55), (1.85, 66, 0.65), (2.55, 70, 0.50), (3.05, 68, 0.90)]),
        (2, [52, 56, 59, 63], 40, [(0.25, 71, 0.50), (0.75, 75, 0.55), (1.30, 73, 0.50), (1.80, 71, 0.60), (2.45, 68, 0.55), (3.00, 71, 0.95)]),
        (3, [51, 54, 58, 61], 39, [(0.35, 73, 0.45), (0.80, 71, 0.45), (1.25, 70, 0.55), (1.85, 68, 0.60), (2.50, 66, 0.55), (3.05, 68, 0.90)]),
    ]
    arp_beats = [0.0, 0.5, 1.0, 1.75, 2.5, 3.25]
    prev_m = None

    for b_idx, notes, bass_m, hook_notes in chords:
        t0 = b_idx * BAR
        for idx, m in enumerate(notes):
            add_sig(buf, t0 + idx * 0.02, rhodes_pad(m, BAR * 0.95), 0.72, 0.86)
        for j, bt in enumerate(arp_beats):
            m = notes[j % len(notes)] + (12 if j >= 4 else 0)
            pl, pr = (0.84, 0.44) if j % 2 == 0 else (0.44, 0.84)
            add_sig(buf, t0 + bt * BEAT, clean_guitar(m, 0.88), pl, pr)
        for bt, m, d_bt in hook_notes:
            add_sig(buf, t0 + bt * BEAT, chorus_voice_lead(m, d_bt * BEAT, prev_m, 0.40), 0.78, 0.78)
            add_sig(buf, t0 + bt * BEAT, chorus_voice_lead(m - 12, d_bt * BEAT, prev_m - 12 if prev_m else None, 0.14), 0.92, 0.42)
            prev_m = m
        add_sig(buf, t0 + 0.0, afro_bass(bass_m, 1.15), 0.72, 0.72)
        add_sig(buf, t0 + 1.5 * BEAT, afro_bass(bass_m + 12, 0.55, 0.28), 0.72, 0.72)
        add_sig(buf, t0 + 2.5 * BEAT, afro_bass(bass_m, 0.85, 0.52), 0.72, 0.72)
        if b_idx == 3:
            add_sig(buf, t0 + 3.5 * BEAT, afro_bass(42, 0.45, 0.44), 0.72, 0.72)
        if not args.no_drums:
            for kb in [0.0, 1.0, 2.0, 3.0]:
                add_sig(buf, t0 + kb * BEAT, afro_kick(), 0.70, 0.70)
            for rb in [0.75, 1.5, 2.75, 3.5]:
                add_sig(buf, t0 + rb * BEAT, afro_rim(), 0.62, 0.72)
            for si in range(8):
                add_sig(buf, t0 + si * 0.5 * BEAT, shaker(1.0 if si % 2 == 0 else 0.55), 0.45, 0.85)

    buf = np.clip(buf / (np.max(np.abs(buf)) + 1e-8) * 0.82, -1.0, 1.0)
    tag = "ChorusNoDrums" if args.no_drums else "ChorusHook"
    raw = os.path.expanduser(f"~/studio/tmp/orbit_{tag}_raw.wav")
    out = f"/sdcard/Download/01_Stay_In_My_Orbit_Seed_{tag}_100bpm_Gsm.wav"
    with wave.open(raw, "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes((buf * 32767.0).astype("<i2").tobytes())
    subprocess.run(["sox", "-G", raw, "-b", "24", "-r", "48000", out,
                    "reverb", "24", "48", "74", "86", "8", "-6", "gain", "-n", "-1.5"], check=True)
    os.remove(raw)
    print(f"Created: {out}")

if __name__ == "__main__":
    main()
