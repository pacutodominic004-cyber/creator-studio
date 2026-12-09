#!/usr/bin/env python3
import argparse, math, os, re, shutil, subprocess, wave
import numpy as np

SR = 48000
PC = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
QUAL = {
    "": [0, 4, 7], "maj": [0, 4, 7], "m": [0, 3, 7],
    "maj7": [0, 4, 7, 11], "m7": [0, 3, 7, 10], "7": [0, 4, 7, 10],
    "m9": [0, 3, 7, 10, 14], "maj9": [0, 4, 7, 11, 14], "9": [0, 4, 7, 10, 14],
    "13": [0, 4, 10, 14, 21], "6": [0, 4, 7, 9], "m6": [0, 3, 7, 9],
    "sus2": [0, 2, 7], "sus4": [0, 5, 7], "7sus4": [0, 5, 7, 10],
    "add9": [0, 4, 7, 14], "dim": [0, 3, 6], "m7b5": [0, 3, 6, 10],
    "7alt": [0, 4, 10, 15],
}
NAMES = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]
PROGS = {
    "anthem":      [(0, "m"), (8, ""), (3, ""), (10, "")],
    "rnb":         [(0, "m9"), (5, "m9"), (10, "13"), (3, "maj7")],
    "quiet_storm": [(0, "m9"), (8, "maj7"), (5, "m9"), (7, "7sus4")],
    "duet":        [(0, "m9"), (8, "maj7"), (3, "maj7"), (10, "6")],
    "acoustic":    [(0, "m7"), (8, "maj7"), (3, "maj7"), (10, "")],
    "pop_major":   [(0, "maj7"), (7, ""), (9, "m7"), (5, "maj7")],
}

def parse_key(k):
    m = re.match(r"^([A-Ga-g])([#b]?)(m?)$", k.strip())
    if not m:
        raise ValueError(f"Bad key: {k}")
    pc = (PC[m.group(1).upper()] + (1 if m.group(2) == "#" else -1 if m.group(2) == "b" else 0)) % 12
    return pc, bool(m.group(3))

def build_prog(key, prog_name):
    pc, is_min = parse_key(key)
    base = pc if (prog_name == "pop_major" or is_min) else (pc - 3) % 12
    if prog_name == "pop_major" and is_min:
        base = (pc + 3) % 12
    return [f"{NAMES[(base + iv) % 12]}{q}" for iv, q in PROGS[prog_name]]

def parse_chord(sym):
    m = re.match(r"^([A-Ga-g])([#b]?)(.*)$", sym.strip())
    if not m:
        raise ValueError(f"Unknown chord: {sym}")
    pc = (PC[m.group(1).upper()] + (1 if m.group(2) == "#" else -1 if m.group(2) == "b" else 0)) % 12
    q = m.group(3).lower().replace("min", "m")
    ivs = QUAL.get(q, QUAL["m" if q.startswith("m") and not q.startswith("maj") else ""])
    bass = 35 + ((pc - 11) % 12)
    notes = [60 + ((pc + iv) % 12) + (12 if iv >= 12 else 0) for iv in ivs]
    return bass, sorted(set(notes))

def voice_lead(prev, notes):
    if not prev:
        return [n - 12 if n > 74 else n for n in notes]
    mid = sum(prev) / len(prev)
    out = []
    for n in notes:
        best = min((n - 12, n, n + 12), key=lambda x: abs(x - mid))
        out.append(best if 52 <= best <= 77 else n)
    return sorted(set(out))

def m2hz(m):
    return 440.0 * (2.0 ** ((m - 69.0) / 12.0))

def lp(x, k):
    return np.convolve(x, np.ones(k, dtype=np.float32) / k, mode="same")

def add_st(buf, l, r, pos):
    pos = int(pos)
    if pos < 0 or pos >= len(buf):
        return
    n = min(len(l), len(buf) - pos)
    if n > 0:
        buf[pos:pos + n, 0] += l[:n]
        buf[pos:pos + n, 1] += r[:n]

def synth_chord(notes, dur, voicing, rng, vel=1.0):
    n = max(128, int(dur * SR))
    out = np.zeros((n, 2), dtype=np.float32)
    t = np.arange(n, dtype=np.float32) / SR
    base_st = {"pluck": 0.028, "felt": 0.020, "rhodes": 0.018, "pad": 0.010}[voicing]
    off_acc = 0.0
    for idx, mn in enumerate(notes):
        if idx > 0:
            off_acc += base_st * rng.uniform(0.75, 1.30)
        off = int(off_acc * SR)
        if off >= n - 64:
            continue
        tn = t[:n - off]
        f = m2hz(mn)
        v_note = vel * rng.uniform(0.86, 1.06)
        pan = -0.34 + 0.68 * (idx / max(1, len(notes) - 1))
        lg, rg = math.cos((pan + 1) * math.pi / 4), math.sin((pan + 1) * math.pi / 4)
        fade = np.minimum(1.0, (tn[-1] - tn) / 0.045)
        if voicing == "felt":
            env = (1.0 - np.exp(-tn / 0.010)) * np.exp(-tn / max(0.95, dur * 1.1))
            hm = lp(rng.standard_normal(min(len(tn), 1600)).astype(np.float32), 18) * np.exp(-tn[:min(len(tn), 1600)] / 0.008) * 0.16
            w = (0.72 * np.sin(2 * np.pi * f * tn) + 0.14 * np.sin(2 * np.pi * f * 1.0012 * tn)
                 + 0.12 * np.sin(2 * np.pi * 2 * f * tn) * np.exp(-tn / 0.42))
            w[:len(hm)] += hm
            s_l = s_r = w * env * fade
        elif voicing == "pluck":
            env = (1.0 - np.exp(-tn / 0.006)) * np.exp(-tn / max(0.45, dur * 0.8))
            w = (0.68 * np.sin(2 * np.pi * f * tn) + 0.22 * np.sin(2 * np.pi * 2 * f * tn) * np.exp(-tn / 0.35)
                 + 0.08 * np.sin(2 * np.pi * 3 * f * tn) * np.exp(-tn / 0.14))
            s_l = s_r = w * env * fade
        elif voicing == "pad":
            env = (1.0 - np.exp(-tn / 0.28)) * np.minimum(1.0, (tn[-1] - tn) / 0.28)
            s_l = (0.78 * np.sin(2 * np.pi * f * 0.9982 * tn) + 0.22 * np.sin(2 * np.pi * 2 * f * 0.9982 * tn)) * env
            s_r = (0.78 * np.sin(2 * np.pi * f * 1.0018 * tn) + 0.22 * np.sin(2 * np.pi * 2 * f * 1.0018 * tn)) * env
        else:
            env = (1.0 - np.exp(-tn / 0.009)) * np.exp(-tn / max(1.05, dur * 1.25))
            bell = 0.07 * np.sin(2 * np.pi * 5.0 * f * tn) * np.exp(-tn / 0.045)
            body = (0.74 * np.sin(2 * np.pi * f * tn) + 0.16 * np.sin(2 * np.pi * 2 * f * tn) * np.exp(-tn / 0.45)
                    + 0.05 * np.sin(2 * np.pi * 3 * f * tn) * np.exp(-tn / 0.18) + bell)
            trem = 0.16 * np.sin(2 * np.pi * 3.8 * tn)
            s_l = body * (1.0 + trem) * env * fade
            s_r = body * (1.0 - trem) * env * fade
        sc = (0.28 * v_note) / max(1.0, math.sqrt(len(notes)))
        out[off:, 0] += s_l * sc * lg
        out[off:, 1] += s_r * sc * rg
    return out[:, 0], out[:, 1]

def synth_bass(m1, dur, m2=None, vel=1.0):
    n = max(64, int(dur * SR))
    t = np.arange(n, dtype=np.float32) / SR
    f = np.full(n, m2hz(m1), dtype=np.float32)
    if m2 is not None and m2 != m1:
        gl = int(n * 0.72)
        f[gl:] = np.linspace(m2hz(m1), m2hz(m2), n - gl, dtype=np.float32)
    ph = 2.0 * np.pi * np.cumsum(f) / SR
    env = (1.0 - np.exp(-t / 0.012)) * np.exp(-t / max(0.65, dur * 1.35)) * np.minimum(1.0, (t[-1] - t) / 0.03)
    w = np.tanh((0.84 * np.sin(ph) + 0.16 * np.sin(2.0 * ph) * np.exp(-t / 0.35)) * 1.2)
    s = (w * env * 0.34 * vel).astype(np.float32)
    return s, s

def make_drums(rng):
    tk = np.arange(int(0.38 * SR), dtype=np.float32) / SR
    fk = 43.0 + 82.0 * np.exp(-tk / 0.032)
    kick = np.tanh(np.sin(2 * np.pi * np.cumsum(fk) / SR) * np.exp(-tk / 0.14) * 1.25) * 0.52

    tr = np.arange(int(0.14 * SR), dtype=np.float32) / SR
    nr = rng.standard_normal(len(tr)).astype(np.float32)
    wood = lp(nr, 8) - lp(nr, 32)
    rim = (0.48 * np.sin(2 * np.pi * 540 * tr) * np.exp(-tr / 0.009)
           + 0.30 * np.sin(2 * np.pi * 1120 * tr) * np.exp(-tr / 0.005)
           + 0.25 * wood * np.exp(-tr / 0.028)) * 0.42

    snap = np.zeros_like(tr)
    for ms, g in ((0.0, 0.45), (0.009, 0.65), (0.018, 0.35)):
        o = int(ms * SR)
        seg = wood[:len(tr) - o] * np.exp(-tr[:len(tr) - o] / 0.022)
        snap[o:] += seg * g
    snap = (snap + 0.24 * np.sin(2 * np.pi * 920 * tr) * np.exp(-tr / 0.012)) * 0.48

    th = np.arange(int(0.065 * SR), dtype=np.float32) / SR
    nh = rng.standard_normal(len(th)).astype(np.float32)
    shk = lp(nh - lp(nh, 9), 4) * (1.0 - np.exp(-th / 0.008)) * np.exp(-th / 0.026) * 0.18
    return kick, rim, snap, shk

def add_vinyl(buf, rng, amt=0.0032):
    n = len(buf)
    hiss = lp(rng.standard_normal(n).astype(np.float32), 14) * amt
    buf[:, 0] += hiss
    buf[:, 1] += np.roll(hiss, 23)
    for _ in range(max(2, int(n / SR * 0.7))):
        p = int(rng.integers(500, max(501, n - 500)))
        buf[p:p + 3, rng.integers(0, 2)] += rng.uniform(0.006, 0.015)

GROOVES = {
    "studio_keys": {"k": [],         "s": [],      "sn": "snap", "h": [],                         "ch": [(0, 16)],                 "bs": [(0, 16)],              "sw": 0.06, "v": "rhodes"},
    "bounce":      {"k": [0, 6, 10], "s": [4, 12], "sn": "snap", "h": [0, 2, 4, 6, 8, 10, 12, 14],"ch": [(0, 6), (6, 10)],         "bs": [(0, 6), (6, 4), (10, 6)],"sw": 0.16, "v": "rhodes"},
    "quiet_storm": {"k": [0, 7, 10], "s": [4, 12], "sn": "rim",  "h": [2, 6, 10, 14],             "ch": [(0, 16)],                 "bs": [(0, 10), (10, 6)],     "sw": 0.20, "v": "felt"},
    "stomp":       {"k": [0, 3, 6],  "s": [8],     "sn": "rim",  "h": [0, 4, 8, 12],              "ch": [(0, 8), (8, 8)],          "bs": [(0, 8), (8, 8)],       "sw": 0.04, "v": "felt"},
    "acoustic":    {"k": [0, 6, 8],  "s": [4, 12], "sn": "rim",  "h": [0, 2, 4, 6, 8, 10, 12, 14],"ch": [(0, 6), (6, 4), (10, 6)], "bs": [(0, 8), (8, 8)],       "sw": 0.12, "v": "pluck"},
}

def main():
    ap = argparse.ArgumentParser(description="Premium Analog Chord + Rhythm Seed Generator v2")
    ap.add_argument("--key", default="Dm")
    ap.add_argument("--bpm", type=float, default=101.0)
    ap.add_argument("--groove", choices=list(GROOVES), default="studio_keys")
    ap.add_argument("--prog", choices=list(PROGS), default="rnb")
    ap.add_argument("--chords", default="")
    ap.add_argument("--voicing", choices=["auto", "rhodes", "felt", "pluck", "pad"], default="auto")
    ap.add_argument("--bars", type=int, default=4)
    ap.add_argument("--no_bass", action="store_true")
    ap.add_argument("--no_vinyl", action="store_true")
    ap.add_argument("--raw", action="store_true", help="Skip SoX studio rack")
    ap.add_argument("--name", default="")
    ap.add_argument("--outdir", default=os.path.expanduser("~/storage/downloads/Flow_Seeds"))
    a = ap.parse_args()

    chords = a.chords.split() if a.chords.strip() else build_prog(a.key, a.prog)
    g = GROOVES[a.groove]
    voicing = g["v"] if a.voicing == "auto" else a.voicing
    step_s = (60.0 / a.bpm) / 4.0
    total_s = a.bars * 16 * step_s + 0.9
    buf = np.zeros((int(total_s * SR), 2), dtype=np.float32)

    rng = np.random.default_rng(int(a.bpm * 10) + len("".join(chords)) + 7)
    kick, rim, snap, shk = make_drums(rng)
    sn_hit = snap if g["sn"] == "snap" else rim

    parsed = [parse_chord(c) for c in chords]
    voiced, prev = [], None
    for b, ns in parsed:
        vl = voice_lead(prev, ns)
        voiced.append((b, vl)); prev = vl

    for bar in range(a.bars):
        bm, ch_m = voiced[bar % len(voiced)]
        nbm, _ = voiced[(bar + 1) % len(voiced)]
        b0 = bar * 16 * step_s
        is_ans = (bar % 2 == 1)
        is_turn = (bar % 4 == 3)
        jit = lambda: rng.uniform(-0.004, 0.004)

        ch_pat = list(g["ch"]) + ([(14, 2)] if is_turn and a.groove != "studio_keys" else [])
        for st, ln in ch_pat:
            pos = (b0 + (st + (g["sw"] if st % 2 else 0.0)) * step_s + jit()) * SR
            cl, cr = synth_chord(ch_m, ln * step_s * 1.12, voicing, rng, vel=0.94 if st == 0 else 0.72)
            add_st(buf, cl, cr, pos)

        if not a.no_bass:
            for idx, (st, ln) in enumerate(g["bs"]):
                pos = (b0 + (st + (g["sw"] if st % 2 else 0.0)) * step_s + jit()) * SR
                glide_to = nbm if (idx == len(g["bs"]) - 1 and is_ans) else None
                bl, br = synth_bass(bm, ln * step_s * 0.98, m2=glide_to, vel=0.96 if st == 0 else 0.80)
                add_st(buf, bl, br, pos)

        k_pat = list(g["k"]) + ([14] if is_turn and g["k"] else [])
        for st in k_pat:
            pos = (b0 + (st + (g["sw"] if st % 2 else 0.0)) * step_s + jit()) * SR
            v = 0.78 if st == 14 else rng.uniform(0.90, 1.02)
            add_st(buf, kick * v, kick * v, pos)

        s_pat = list(g["s"]) + ([15] if is_turn and g["s"] else [])
        for st in s_pat:
            pos = (b0 + (st + (g["sw"] if st % 2 else 0.0)) * step_s + jit()) * SR
            v = 0.55 if st == 15 else rng.uniform(0.92, 1.03)
            add_st(buf, sn_hit * v * 0.96, sn_hit * v * 1.04, pos)

        for st in g["h"]:
            pos = (b0 + (st + (g["sw"] if st % 2 else 0.0)) * step_s + jit()) * SR
            v = (0.95 if st % 4 == 0 else 0.58) * rng.uniform(0.85, 1.10)
            add_st(buf, shk * v * 0.88, shk * v * 1.12, pos)

    if not a.no_vinyl:
        add_vinyl(buf, rng)

    buf = np.tanh(buf * 1.08)
    pk = float(np.max(np.abs(buf))) or 1.0
    pcm = np.clip((buf / pk) * 0.80 * 32767.0, -32768, 32767).astype(np.int16)

    os.makedirs(a.outdir, exist_ok=True)
    tmp_dir = os.path.expanduser("~/studio/tmp")
    os.makedirs(tmp_dir, exist_ok=True)
    raw_p = os.path.join(tmp_dir, "seed_raw.wav")
    slug = a.name.strip() or f"seed_{a.key}_{int(a.bpm)}bpm_{a.groove}_{voicing}"
    out_p = os.path.join(a.outdir, f"{slug}.wav")

    with wave.open(raw_p, "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())

    if shutil.which("sox") and not a.raw:
        try:
            subprocess.run([
                "sox", raw_p, "-b", "16", "-r", str(SR), out_p,
                "highpass", "28", "lowpass", "7400",
                "equalizer", "240", "1.2q", "-1.8",
                "equalizer", "3400", "1.5q", "-2.2",
                "chorus", "0.8", "0.9", "45", "0.22", "0.30", "1.5", "-s",
                "reverb", "36", "58", "75", "75", "14", "0",
                "fade", "t", "0.02", "0", "0.55",
                "gain", "-n", "-1.5"
            ], check=True)
            tag = "SoX Analog Rack"
        except subprocess.CalledProcessError:
            shutil.copy2(raw_p, out_p); tag = "Raw fallback"
    else:
        shutil.copy2(raw_p, out_p); tag = "Raw"

    print(f"OK [{tag}] {total_s:.1f}s | {a.bpm:.0f} BPM | {a.groove}/{voicing} | {' -> '.join(chords)}")
    print(f"Saved -> {out_p}")

if __name__ == "__main__":
    main()
