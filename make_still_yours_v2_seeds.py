#!/usr/bin/env python3
import argparse, os, subprocess, wave, numpy as np

SR = 44100

def m2hz(m):
    return 440.0 * (2.0 ** ((m - 69.0) / 12.0))

def grand_piano(midi, dur, vel=0.45, bright=1.05):
    n = int(dur * SR)
    if n <= 0:
        return np.zeros(0, dtype=np.float32)
    t = np.arange(n, dtype=np.float32) / SR
    f = m2hz(midi)
    w = (
        1.00 * np.sin(2 * np.pi * f * t) * np.exp(-1.35 * t)
        + 0.46 * bright * np.sin(2 * np.pi * 2 * f * t) * np.exp(-2.5 * t)
        + 0.20 * bright * np.sin(2 * np.pi * 3 * f * t) * np.exp(-4.2 * t)
        + 0.08 * bright * np.sin(2 * np.pi * 4 * f * t) * np.exp(-6.5 * t)
    )
    env = np.clip(np.minimum(1.0, t / 0.010) * np.minimum(1.0, (dur - t) / 0.07), 0.0, 1.0)
    return (w * env * vel).astype(np.float32)

def warm_pad(midi, dur, vel=0.12):
    n = int(dur * SR)
    if n <= 0:
        return np.zeros(0, dtype=np.float32)
    t = np.arange(n, dtype=np.float32) / SR
    f1 = m2hz(midi) * 0.9985
    f2 = m2hz(midi) * 1.0015
    w = 0.55 * np.sin(2 * np.pi * f1 * t) + 0.55 * np.sin(2 * np.pi * f2 * t) + 0.16 * np.sin(4 * np.pi * f1 * t)
    env = np.clip(np.minimum(1.0, t / 0.45) * np.minimum(1.0, (dur - t) / 0.45), 0.0, 1.0)
    return (w * env * vel).astype(np.float32)

def warm_sub(midi, dur, vel=0.30):
    n = int(dur * SR)
    if n <= 0:
        return np.zeros(0, dtype=np.float32)
    t = np.arange(n, dtype=np.float32) / SR
    f = m2hz(midi)
    w = 0.85 * np.sin(2 * np.pi * f * t) + 0.15 * np.sin(4 * np.pi * f * t)
    env = np.clip(np.minimum(1.0, t / 0.03) * np.minimum(1.0, (dur - t) / 0.08), 0.0, 1.0) * np.exp(-0.5 * t)
    return (w * env * vel).astype(np.float32)

def soft_snap(vel=0.13):
    n = int(0.085 * SR)
    t = np.arange(n, dtype=np.float32) / SR
    rng = np.random.default_rng(77)
    w = 0.62 * rng.standard_normal(n).astype(np.float32) * np.exp(-40 * t) + 0.38 * np.sin(2 * np.pi * 1900 * t) * np.exp(-62 * t)
    return (w * vel).astype(np.float32)

def add_sig(buf, sig, start_sec, pan=0.0):
    i0 = int(round(start_sec * SR))
    if i0 >= len(buf) or len(sig) == 0:
        return
    i1 = min(len(buf), i0 + len(sig))
    c = sig[:i1 - i0]
    buf[i0:i1, 0] += c * np.sqrt(0.5 * (1.0 - pan))
    buf[i0:i1, 1] += c * np.sqrt(0.5 * (1.0 + pan))

def render_seed(slug, bpm, root, ptype, midx, no_drums, out_dir, tmp_dir):
    beat = 60.0 / bpm
    bar = 4.0 * beat
    total = 4.0 * bar
    buf = np.zeros((int(round(total * SR)), 2), dtype=np.float32)

    if ptype == "walk":
        # I - V/7 - vi7 - IVadd9 (pop-anthem romantic lift)
        chords = [(0, [0, 4, 7, 12]), (11, [7, 11, 14, 19]), (9, [9, 12, 16, 19]), (5, [5, 9, 12, 14])]
        pass_b = [0, 10, 7, 4]
    else:
        # I - iii7 - vi7 - IVadd9 (Tyler Shaw signature sweep)
        chords = [(0, [0, 4, 7, 11]), (4, [4, 7, 11, 14]), (9, [9, 12, 16, 19]), (5, [5, 9, 12, 14])]
        pass_b = [2, 7, 7, 2]

    # Catchy, memorable pop-ballad hooks with built-in 3rd/6th harmony pairs (beat, lead_iv, harm_iv, len)
    hooks = [
        [(0.0, 16, 12, 0.75), (0.75, 19, 16, 0.75), (1.5, 16, 12, 0.9), (2.5, 14, 11, 0.75), (3.25, 16, 12, 0.75)],
        [(0.0, 19, 16, 0.9), (1.0, 16, 12, 0.7), (1.75, 14, 11, 0.75), (2.5, 16, 12, 0.9), (3.5, 12, 7, 0.5)],
        [(0.5, 12, 7, 0.7), (1.25, 14, 11, 0.7), (2.0, 16, 12, 1.0), (3.0, 19, 16, 0.65), (3.65, 16, 12, 0.45)],
    ]
    mel = hooks[midx % len(hooks)]

    for b in range(4):
        b0 = b * bar
        b_iv, notes = chords[b]
        # 1) Rolled grand piano chords + rhythmic syncopation on beats 1.5 & 2.5
        for k, iv in enumerate(notes):
            pan = -0.26 + 0.17 * k
            add_sig(buf, grand_piano(root + iv, bar * 0.95, vel=0.22), b0 + k * 0.028, pan=pan)
            if k in (1, 2):
                add_sig(buf, grand_piano(root + iv, beat * 1.1, vel=0.14), b0 + 1.5 * beat + k * 0.015, pan=-pan)
                add_sig(buf, grand_piano(root + iv, beat * 1.3, vel=0.16), b0 + 2.5 * beat + k * 0.018, pan=pan)
        # 2) Lush stereo harmonic pad cushion (3rd + 5th wide L/R)
        add_sig(buf, warm_pad(root + notes[1] + 12, bar * 0.98, vel=0.075), b0, pan=-0.55)
        add_sig(buf, warm_pad(root + notes[2] + 12, bar * 0.98, vel=0.075), b0, pan=0.55)
        # 3) Catchy melodic hook + built-in 3rd harmony shadow
        for bt, liv, hiv, ln in mel:
            adj_l = liv + (1 if (b == 3 and liv == 16) else 0)
            adj_h = hiv + (1 if (b == 3 and hiv == 11) else 0)
            add_sig(buf, grand_piano(root + adj_l, ln * beat, vel=0.22, bright=1.12), b0 + bt * beat, pan=0.10)
            add_sig(buf, grand_piano(root + adj_h, ln * beat, vel=0.14, bright=0.92), b0 + bt * beat + 0.014, pan=-0.22)
        # 4) Mono sub-bass + passing walk note
        add_sig(buf, warm_sub(root - 12 + b_iv, 3.4 * beat, vel=0.28), b0, pan=0.0)
        add_sig(buf, warm_sub(root - 12 + pass_b[b], 0.55 * beat, vel=0.20), b0 + 3.5 * beat, pan=0.0)
        # 5) Optional warm finger snaps on 2 & 4
        if not no_drums:
            add_sig(buf, soft_snap(0.12), b0 + 1.0 * beat, pan=-0.14)
            add_sig(buf, soft_snap(0.13), b0 + 3.0 * beat, pan=0.14)

    buf = (buf / (float(np.max(np.abs(buf))) + 1e-9)) * 0.78
    pcm = np.int16(np.clip(buf, -1.0, 1.0) * 32767)
    raw = os.path.join(tmp_dir, f"{slug}_v2raw.wav")
    tag = "NoDrums" if no_drums else "Groove"
    out = os.path.join(out_dir, f"{slug}_V2Seed_{tag}_{bpm}bpm.wav")
    with wave.open(raw, "wb") as wf:
        wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())

    # Lush shimmering studio hall reverb baked into the seed
    subprocess.run([
        "sox", "-G", raw, "-b", "24", "-r", "48000", out,
        "highpass", "32", "lowpass", "15500",
        "reverb", "52", "42", "84", "95", "22", "-1",
        "norm", "-2.2"
    ], check=True)
    os.remove(raw)
    return out, total

TRACKS = [
    ("01_Pick_Up_The_Phone",          78, 52, "walk",    0),
    ("02_Look_My_Way_Tonight",        76, 55, "walk",    1),
    ("03_I_Remember_Everything",      80, 50, "classic", 2),
    ("04_Give_Me_One_Good_Chance",    75, 48, "walk",    0),
    ("05_Text_Me_When_Youre_Home",    78, 57, "walk",    1),
    ("06_Stay_Five_More_Minutes",     74, 53, "walk",    2),
    ("07_Put_Your_Phone_Down",        78, 51, "classic", 0),
    ("08_Walk_You_To_Your_Gate",      76, 58, "walk",    1),
    ("09_You_Smiled_At_Me_First",     79, 52, "classic", 2),
    ("10_Save_Me_A_Seat",             75, 55, "walk",    0),
    ("11_Let_Me_Show_You",            76, 50, "classic", 1),
    ("12_Sing_It_Back_To_Me",         80, 57, "walk",    2),
    ("13_Come_Over_No_Plans",         76, 48, "classic", 0),
    ("14_Tell_Your_Friends_About_Me", 78, 53, "walk",    1),
    ("15_Still_Gets_Me_Nervous",      77, 51, "classic", 2),
    ("16_Meet_Me_Halfway",            75, 58, "walk",    0),
    ("17_My_Favorite_Notification",   79, 55, "classic", 1),
    ("18_Still_Choosing_You",         74, 52, "classic", 2),
]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--track", default="all")
    ap.add_argument("--no_drums", action="store_true")
    ap.add_argument("--out_dir", default="/sdcard/Download/Still_Yours_V2_Seeds")
    args = ap.parse_args()
    tmp = os.path.expanduser("~/studio/tmp")
    os.makedirs(args.out_dir, exist_ok=True); os.makedirs(tmp, exist_ok=True)
    sel = TRACKS if args.track == "all" else [t for t in TRACKS if t[0].startswith(args.track.zfill(2))]
    for slug, bpm, root, pt, mi in sel:
        p, dur = render_seed(slug, bpm, root, pt, mi, args.no_drums, args.out_dir, tmp)
        print("OK | %-30s | %.2fs | %.0f KB | %s" % (slug, dur, os.path.getsize(p)/1024.0, os.path.basename(p)))

if __name__ == "__main__":
    main()
