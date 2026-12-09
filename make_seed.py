#!/usr/bin/env python3
import argparse, math, os, re, wave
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
        raise ValueError(f"Bad key: {k} (use e.g. Fm, Gm, Em, Ebm, Bb, C)")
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
    bass = 34 + ((pc - 10) % 12)
    notes = []
    for iv in ivs:
        n = 60 + ((pc + iv) % 12)
        if iv >= 12 and n < 64:
            n += 12
        elif iv < 12 and n > 69:
            n -= 12
        if n not in notes:
            notes.append(n)
    return bass, sorted(notes)

def m2hz(m):
    return 440.0 * (2.0 ** ((m - 69.0) / 12.0))

def lp(x, k):
    return np.convolve(x, np.ones(k, dtype=np.float32) / k, mode="same")

def add_st(buf, l, r, pos):
    pos = int(pos)
    if pos >= len(buf) or pos < 0:
        return
    n = min(len(l), len(buf) - pos)
    if n > 0:
        buf[pos:pos + n, 0] += l[:n]
        buf[pos:pos + n, 1] += r[:n]

def synth_chord(notes, dur, voicing, vel=1.0):
    n = max(64, int(dur * SR))
    out = np.zeros((n, 2), dtype=np.float32)
    t = np.arange(n, dtype=np.float32) / SR
    strum = 0.022 if voicing == "pluck" else (0.014 if voicing == "rhodes" else 0.008)
    for idx, mn in enumerate(notes):
        off = int(idx * strum * SR)
        if off >= n - 32:
            continue
        tn = t[:n - off]
        f = m2hz(mn)
        pan = -0.32 + 0.64 * (idx / max(1, len(notes) - 1))
        lg, rg = math.cos((pan + 1) * math.pi / 4), math.sin((pan + 1) * math.pi / 4)
        if voicing == "pluck":
            env = (1.0 - np.exp(-tn / 0.004)) * np.exp(-tn / max(0.35, dur * 0.75))
            w = (0.62 * np.sin(2 * np.pi * f * tn)
                 + 0.24 * np.sin(2 * np.pi * 2 * f * tn) * np.exp(-tn / 0.55)
                 + 0.10 * np.sin(2 * np.pi * 3 * f * tn) * np.exp(-tn / 0.25)
                 + 0.04 * np.sin(2 * np.pi * 4 * f * tn) * np.exp(-tn / 0.12))
            s_l = s_r = w * env
        elif voicing == "pad":
            env = (1.0 - np.exp(-tn / 0.20)) * np.minimum(1.0, (tn[-1] - tn) / 0.22)
            s_l = (0.76 * np.sin(2 * np.pi * f * 0.9985 * tn) + 0.24 * np.sin(2 * np.pi * 2 * f * 0.9985 * tn)) * env
            s_r = (0.76 * np.sin(2 * np.pi * f * 1.0015 * tn) + 0.24 * np.sin(2 * np.pi * 2 * f * 1.0015 * tn)) * env
        else:
            env = (1.0 - np.exp(-tn / 0.006)) * np.exp(-tn / max(0.85, dur * 1.15))
            fade = np.minimum(1.0, (tn[-1] - tn) / 0.035)
            body = lambda fr: (0.72 * np.sin(2 * np.pi * fr * tn)
                               + 0.18 * np.sin(2 * np.pi * 2 * fr * tn) * np.exp(-tn / 0.45)
                               + 0.06 * np.sin(2 * np.pi * 3 * fr * tn) * np.exp(-tn / 0.18)
                               + 0.04 * np.sin(2 * np.pi * 7 * fr * tn) * np.exp(-tn / 0.045))
            s_l = body(f * 0.999) * env * fade
            s_r = body(f * 1.001) * env * fade
        sc = (0.28 * vel) / max(1.0, math.sqrt(len(notes)))
        out[off:, 0] += s_l * sc * lg
        out[off:, 1] += s_r * sc * rg
    return out[:, 0], out[:, 1]

def synth_bass(mn, dur, vel=1.0):
    n = max(64, int(dur * SR))
    t = np.arange(n, dtype=np.float32) / SR
    f = m2hz(mn)
    env = (1.0 - np.exp(-t / 0.008)) * np.exp(-t / max(0.55, dur * 1.25)) * np.minimum(1.0, (t[-1] - t) / 0.025)
    w = np.tanh((0.86 * np.sin(2 * np.pi * f * t) + 0.14 * np.sin(2 * np.pi * 2 * f * t) * np.exp(-t / 0.35)) * 1.15)
    s = (w * env * 0.36 * vel).astype(np.float32)
    return s, s

def make_drums(rng):
    tk = np.arange(int(0.36 * SR), dtype=np.float32) / SR
    fk = 45.0 + 98.0 * np.exp(-tk / 0.030)
    ph = 2.0 * np.pi * np.cumsum(fk) / SR
    kick = np.tanh((np.sin(ph) * np.exp(-tk / 0.13) + 0.18 * np.sin(2 * np.pi * 190 * tk) * np.exp(-tk / 0.006)) * 1.25) * 0.58

    ts = np.arange(int(0.22 * SR), dtype=np.float32) / SR
    ns = rng.standard_normal(len(ts)).astype(np.float32)
    bp = lp(ns, 5) - lp(ns, 26)
    sn_body = np.sin(2 * np.pi * (175.0 - 45.0 * np.minimum(1.0, ts / 0.04)) * ts) * np.exp(-ts / 0.055)
    snare = (0.34 * sn_body + 0.42 * bp * np.exp(-ts / 0.075)) * 0.52

    clap = np.zeros_like(ts)
    for ms in (0.0, 0.011, 0.022):
        o = int(ms * SR)
        seg = bp[:len(ts) - o] * np.exp(-ts[:len(ts) - o] / 0.055)
        clap[o:] += seg * 0.30
    clap = (clap + 0.20 * sn_body) * 0.52

    th = np.arange(int(0.055 * SR), dtype=np.float32) / SR
    nh = rng.standard_normal(len(th)).astype(np.float32)
    hat = lp(nh - lp(nh, 6), 2) * np.exp(-th / 0.018) * 0.24
    return kick, snare, clap, hat

GROOVES = {
    "stomp":       {"k": [0, 3, 6, 10], "s": [8],     "clap": False, "h": [0, 2, 4, 6, 8, 10, 12, 14],     "ch": [(0, 8), (8, 8)],         "bs": [(0, 6), (6, 4), (10, 6)], "sw": 0.04, "v": "rhodes"},
    "bounce":      {"k": [0, 6, 10],    "s": [4, 12], "clap": True,  "h": [0, 2, 4, 6, 8, 10, 12, 14, 15], "ch": [(0, 6), (6, 10)],        "bs": [(0, 5), (6, 4), (10, 5)], "sw": 0.14, "v": "rhodes"},
    "quiet_storm": {"k": [0, 7, 10],    "s": [4, 12], "clap": False, "h": [0, 2, 4, 6, 8, 10, 12, 14],     "ch": [(0, 16)],                "bs": [(0, 10), (10, 6)],        "sw": 0.18, "v": "rhodes"},
    "acoustic":    {"k": [0, 6, 8],     "s": [4, 12], "clap": False, "h": [0, 2, 4, 6, 8, 10, 12, 14],     "ch": [(0, 6), (6, 4), (10, 6)],"bs": [(0, 8), (8, 8)],          "sw": 0.10, "v": "pluck"},
    "chords_only": {"k": [],            "s": [],      "clap": False, "h": [],                              "ch": [(0, 16)],                "bs": [(0, 16)],                 "sw": 0.00, "v": "rhodes"},
}

def add_room(buf):
    wet = np.zeros_like(buf)
    for ms, gl, gr in ((19, 0.13, 0.05), (31, 0.05, 0.12), (47, 0.07, 0.07)):
        d = int(ms * SR / 1000.0)
        wet[d:, 0] += buf[:-d, 0] * gl + buf[:-d, 1] * (gr * 0.5)
        wet[d:, 1] += buf[:-d, 1] * gr + buf[:-d, 0] * (gl * 0.5)
    wet[:, 0] = lp(wet[:, 0], 5)
    wet[:, 1] = lp(wet[:, 1], 5)
    return buf + wet

def main():
    ap = argparse.ArgumentParser(description="Copyright-free Chord + Rhythm Seed Generator for Flow Music")
    ap.add_argument("--key", default="Fm", help="Key (e.g. Fm, Gm, Em, Ebm, Bb, C)")
    ap.add_argument("--bpm", type=float, default=100.0, help="Tempo in BPM")
    ap.add_argument("--groove", choices=list(GROOVES), default="bounce")
    ap.add_argument("--prog", choices=list(PROGS), default="rnb", help="Preset chord progression")
    ap.add_argument("--chords", default="", help="Custom space-separated chords (overrides --key/--prog)")
    ap.add_argument("--voicing", choices=["auto", "rhodes", "pluck", "pad"], default="auto")
    ap.add_argument("--bars", type=int, default=8, help="Number of bars (default 8)")
    ap.add_argument("--swing", type=float, default=-1.0, help="Override 16th swing 0.0-0.30")
    ap.add_argument("--no_bass", action="store_true", help="Omit sub-bass")
    ap.add_argument("--name", default="", help="Output filename prefix")
    ap.add_argument("--outdir", default=os.path.expanduser("~/storage/downloads/Flow_Seeds"))
    a = ap.parse_args()

    chords = a.chords.split() if a.chords.strip() else build_prog(a.key, a.prog)
    g = GROOVES[a.groove]
    voicing = g["v"] if a.voicing == "auto" else a.voicing
    sw = g["sw"] if a.swing < 0 else a.swing
    step_s = (60.0 / a.bpm) / 4.0
    total_s = a.bars * 16 * step_s + 0.65
    buf = np.zeros((int(total_s * SR), 2), dtype=np.float32)

    rng = np.random.default_rng(int(a.bpm * 10) + len("".join(chords)))
    kick, snare, clap, hat = make_drums(rng)
    sn_hit = clap if g["clap"] else snare

    for bar in range(a.bars):
        bass_m, ch_m = parse_chord(chords[bar % len(chords)])
        b0 = bar * 16 * step_s
        for st, ln in g["ch"]:
            pos = (b0 + (st + (sw if st % 2 else 0.0)) * step_s) * SR
            cl, cr = synth_chord(ch_m, ln * step_s * 1.05, voicing, vel=0.95 if st == 0 else 0.78)
            add_st(buf, cl, cr, pos)
        if not a.no_bass:
            for st, ln in g["bs"]:
                pos = (b0 + (st + (sw if st % 2 else 0.0)) * step_s) * SR
                bl, br = synth_bass(bass_m, ln * step_s * 0.96, vel=1.0 if st == 0 else 0.84)
                add_st(buf, bl, br, pos)
        for st in g["k"]:
            pos = (b0 + (st + (sw if st % 2 else 0.0)) * step_s) * SR
            add_st(buf, kick, kick, pos)
        for st in g["s"]:
            pos = (b0 + st * step_s) * SR
            add_st(buf, sn_hit * 0.96, sn_hit * 1.04, pos)
        for st in g["h"]:
            pos = (b0 + (st + (sw if st % 2 else 0.0)) * step_s) * SR
            v = 0.95 if st % 4 == 0 else (0.72 if st % 2 == 0 else 0.45)
            add_st(buf, hat * v * 0.9, hat * v * 1.1, pos)

    buf = add_room(buf)
    fade_out = int(0.45 * SR)
    buf[-fade_out:] *= np.linspace(1.0, 0.0, fade_out, dtype=np.float32)[:, None]
    buf = np.tanh(buf * 1.05)
    pk = float(np.max(np.abs(buf))) or 1.0
    pcm = np.clip((buf / pk) * 0.841 * 32767.0, -32768, 32767).astype(np.int16)

    os.makedirs(a.outdir, exist_ok=True)
    slug = a.name.strip() or f"seed_{a.key}_{int(a.bpm)}bpm_{a.groove}"
    out_p = os.path.join(a.outdir, f"{slug}.wav")
    with wave.open(out_p, "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())
    print(f"OK! {total_s:.1f}s | {a.bpm:.0f} BPM | {a.groove}/{voicing} | {' -> '.join(chords)}")
    print(f"Saved -> {out_p}")

if __name__ == "__main__":
    main()
