#!/usr/bin/env python3
import argparse, os, subprocess, wave
import numpy as np

SR = 48000
BPM = 113.0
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

def rhodes_chord_note(midi, dur_s, vel=0.14):
    n = int(SR * dur_s); t = np.arange(n) / SR; f = m2f(midi)
    env = (1.0 - np.exp(-t / 0.018)) * np.exp(-t / 1.35)
    trem = 1.0 + 0.07 * np.sin(2 * np.pi * 3.8 * t)
    s = (0.76 * np.sin(2 * np.pi * f * t)
         + 0.18 * np.sin(2 * np.pi * 2 * f * t) * np.exp(-t * 3.5)
         + 0.06 * np.sin(2 * np.pi * 3 * f * t) * np.exp(-t * 7.0))
    return (s * env * trem * vel).astype(np.float32)

def fm_log_drum(midi, dur_s=0.38, vel=0.72):
    n = int(SR * dur_s); t = np.arange(n) / SR; f = m2f(midi)
    pitch = f * (1.0 + 1.55 * np.exp(-t / 0.024))
    ph_c = 2 * np.pi * np.cumsum(pitch) / SR
    ph_m = 2 * np.pi * np.cumsum(pitch * 2.0) / SR
    mod_idx = 2.6 * np.exp(-t / 0.022)
    knock = np.sin(ph_c + mod_idx * np.sin(ph_m))
    sub = 0.65 * np.sin(ph_c)
    env = (1.0 - np.exp(-t / 0.003)) * np.exp(-t / 0.21)
    return (np.tanh((0.68 * knock + sub) * 1.25) * env * vel).astype(np.float32)

def melody_lead(midi, dur_s, vel=0.28):
    n = max(1, int(SR * dur_s)); t = np.arange(n) / SR; f = m2f(midi)
    vib = 1.0 + 0.005 * np.sin(2 * np.pi * 5.0 * t)
    ph = 2 * np.pi * np.cumsum(f * vib) / SR
    env = (1.0 - np.exp(-t / 0.02)) * np.exp(-t / max(0.32, dur_s * 0.85))
    fout = np.clip((dur_s - t) / 0.035, 0.0, 1.0)
    s = 0.72 * np.sin(ph) + 0.22 * np.sin(2 * ph) + 0.06 * np.sin(3 * ph)
    return (s * env * fout * vel).astype(np.float32)

def amapiano_kick():
    n = int(SR * 0.20); t = np.arange(n) / SR
    f = 47.0 + 82.0 * np.exp(-t / 0.020)
    return (np.tanh(1.2 * np.sin(2 * np.pi * np.cumsum(f) / SR)) * np.exp(-t / 0.085) * 0.56).astype(np.float32)

def piano_shaker(accent=1.0, seed=11):
    n = int(SR * 0.068); t = np.arange(n) / SR
    nz = np.random.default_rng(seed).normal(0, 1, n)
    hp = np.diff(nz, prepend=0.0)
    env = (1.0 - np.exp(-t / 0.008)) * np.exp(-t / 0.022)
    return (hp * env * 0.075 * accent).astype(np.float32)

def rim_tap():
    n = int(SR * 0.055); t = np.arange(n) / SR
    s = 0.65 * np.sin(2 * np.pi * 520 * t) + 0.35 * np.sin(2 * np.pi * 1240 * t)
    return (s * np.exp(-t / 0.014) * 0.24).astype(np.float32)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no_drums", action="store_true")
    args = ap.parse_args()

    buf = np.zeros((int(round(TOTAL_S * SR)), 2), dtype=np.float32)
    bars = [
        (0, [54, 57, 61, 64, 68], 42, [(0.0, 42, 0.38), (0.75, 42, 0.28), (1.5, 45, 0.32), (2.25, 42, 0.34), (3.0, 49, 0.26), (3.5, 42, 0.32)], [(0.25, 73, 0.50), (0.75, 76, 0.50), (1.5, 78, 0.65), (2.25, 76, 0.45), (2.75, 73, 0.90)]),
        (1, [50, 54, 57, 61, 64], 38, [(0.0, 38, 0.38), (0.75, 38, 0.28), (1.5, 42, 0.30), (2.25, 38, 0.34), (3.25, 45, 0.28), (3.75, 42, 0.24)], [(0.25, 73, 0.45), (0.75, 74, 0.50), (1.5, 76, 0.65), (2.25, 73, 0.45), (2.75, 69, 0.90)]),
        (2, [47, 50, 54, 57, 61], 35, [(0.0, 35, 0.38), (0.75, 35, 0.28), (1.5, 38, 0.32), (2.25, 35, 0.34), (3.0, 42, 0.28), (3.5, 38, 0.28)], [(0.25, 71, 0.45), (0.75, 73, 0.50), (1.5, 76, 0.65), (2.25, 74, 0.45), (2.75, 73, 0.90)]),
        (3, [49, 52, 56, 59, 63], 37, [(0.0, 37, 0.36), (0.75, 37, 0.26), (1.5, 40, 0.28), (2.25, 44, 0.24), (2.75, 40, 0.24), (3.25, 37, 0.26), (3.65, 42, 0.28)], [(0.25, 71, 0.45), (0.75, 73, 0.45), (1.25, 76, 0.55), (2.0, 78, 0.65), (2.75, 76, 0.50), (3.35, 73, 0.60)]),
    ]
    shaker_acc = [0.60, 0.40, 1.00, 0.48, 0.62, 0.42, 1.00, 0.50, 0.60, 0.40, 1.00, 0.48, 0.65, 0.45, 1.00, 0.55]

    for b_idx, notes, root, logs, hook in bars:
        t0 = b_idx * BAR
        for idx, m in enumerate(notes):
            add_sig(buf, t0 + idx * 0.022, rhodes_chord_note(m, BAR * 0.96, 0.12), 0.78, 0.86)
            add_sig(buf, t0 + 2.5 * BEAT + idx * 0.018, rhodes_chord_note(m, BAR * 0.48, 0.085), 0.86, 0.72)
        for bt, m, d_bt in hook:
            add_sig(buf, t0 + bt * BEAT, melody_lead(m, d_bt * BEAT, 0.26), 0.76, 0.76)
        if not args.no_drums:
            for kb in [0.0, 1.0, 2.0, 3.0]:
                add_sig(buf, t0 + kb * BEAT, amapiano_kick(), 0.70, 0.70)
            for rb in [1.5, 3.5]:
                add_sig(buf, t0 + rb * BEAT, rim_tap(), 0.52, 0.78)
            for s16, acc in enumerate(shaker_acc):
                add_sig(buf, t0 + s16 * 0.25 * BEAT, piano_shaker(acc, 10 + s16), 0.64, 0.86)
            for l_bt, l_m, l_d in logs:
                add_sig(buf, t0 + l_bt * BEAT, fm_log_drum(l_m, l_d, 0.72), 0.72, 0.72)

    buf = np.clip(buf / (np.max(np.abs(buf)) + 1e-8) * 0.84, -1.0, 1.0)
    tag = "ChillRhodes" if args.no_drums else "LogDrumHook"
    raw = os.path.expanduser(f"~/studio/tmp/kumnandi_{tag}_raw.wav")
    out = f"/sdcard/Download/01_Kumnandi_La_Seed_{tag}_113bpm_Fsm.wav"
    with wave.open(raw, "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes((buf * 32767.0).astype("<i2").tobytes())
    subprocess.run(["sox", "-G", raw, "-b", "24", "-r", "48000", out,
                    "reverb", "24", "48", "72", "86", "8", "-6", "gain", "-n", "-1.5"], check=True)
    os.remove(raw)
    print(f"Created: {out}")

if __name__ == "__main__":
    main()
