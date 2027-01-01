#!/usr/bin/env python3
import argparse, os, subprocess, numpy as np

SR = 44100

def m2hz(m):
    return 440.0 * (2.0 ** ((m - 69.0) / 12.0))

def piano_note(midi, dur, vel=0.5, bright=1.0):
    n = int(dur * SR)
    if n <= 0:
        return np.zeros(0, dtype=np.float32)
    t = np.arange(n, dtype=np.float32) / SR
    f = m2hz(midi)
    # Warm felt/grand piano harmonic decay
    w = (
        1.00 * np.sin(2 * np.pi * f * t) * np.exp(-1.55 * t)
        + 0.42 * bright * np.sin(2 * np.pi * 2 * f * t) * np.exp(-2.8 * t)
        + 0.16 * bright * np.sin(2 * np.pi * 3 * f * t) * np.exp(-4.6 * t)
        + 0.06 * bright * np.sin(2 * np.pi * 4 * f * t) * np.exp(-7.0 * t)
    )
    atk = np.minimum(1.0, t / 0.012)
    rel = np.minimum(1.0, (dur - t) / 0.06)
    env = np.clip(atk * rel, 0.0, 1.0)
    return (w * env * vel).astype(np.float32)

def sub_note(midi, dur, vel=0.30):
    n = int(dur * SR)
    if n <= 0:
        return np.zeros(0, dtype=np.float32)
    t = np.arange(n, dtype=np.float32) / SR
    f = m2hz(midi)
    w = 0.85 * np.sin(2 * np.pi * f * t) + 0.15 * np.sin(2 * np.pi * 2 * f * t)
    env = np.clip(np.minimum(1.0, t / 0.04) * np.minimum(1.0, (dur - t) / 0.08), 0.0, 1.0) * np.exp(-0.55 * t)
    return (w * env * vel).astype(np.float32)

def soft_snap(vel=0.14):
    n = int(0.09 * SR)
    t = np.arange(n, dtype=np.float32) / SR
    rng = np.random.default_rng(42)
    noise = rng.standard_normal(n).astype(np.float32)
    click = np.sin(2 * np.pi * 1850 * t) * np.exp(-65 * t)
    body = noise * np.exp(-38 * t)
    return ((0.65 * body + 0.35 * click) * vel).astype(np.float32)

def add_sig(buf, sig, start_sec, pan=0.0):
    i0 = int(round(start_sec * SR))
    if i0 >= len(buf) or len(sig) == 0:
        return
    i1 = min(len(buf), i0 + len(sig))
    chunk = sig[:i1 - i0]
    lg = np.sqrt(0.5 * (1.0 - pan))
    rg = np.sqrt(0.5 * (1.0 + pan))
    buf[i0:i1, 0] += chunk * lg
    buf[i0:i1, 1] += chunk * rg

def render_seed(slug, bpm, root, prog_type, motif_idx, no_drums, out_dir, tmp_dir):
    beat = 60.0 / bpm
    bar = 4.0 * beat
    total_sec = 4.0 * bar
    buf = np.zeros((int(round(total_sec * SR)), 2), dtype=np.float32)

    # Chord intervals relative to major root (I, iii/V6, vi, IV)
    if prog_type == "classic":
        chords = [
            (0, [0, 4, 7, 11]),   # Imaj7 / I
            (4, [4, 7, 11, 14]),  # iii7
            (9, [9, 12, 16, 19]), # vi7
            (5, [5, 9, 12, 14]),  # IVadd9
        ]
        bass_pass = [2, 7, 7, 2]
    else:
        chords = [
            (0, [0, 4, 7, 12]),   # I
            (11, [7, 11, 14, 19]),# V/7
            (9, [9, 12, 16, 19]), # vi7
            (5, [5, 9, 12, 14]),  # IVadd9
        ]
        bass_pass = [0, 10, 7, 4]

    # 3 distinct singable upper-register ballad top-line motifs
    motifs = [
        [(0.0, 16, 0.7), (0.5, 19, 0.7), (1.0, 16, 1.0), (2.5, 14, 0.8), (3.25, 12, 0.8)],
        [(0.0, 19, 0.9), (1.0, 16, 0.7), (1.75, 14, 0.8), (2.5, 12, 1.0), (3.5, 14, 0.6)],
        [(0.5, 12, 0.7), (1.25, 14, 0.8), (2.0, 16, 1.1), (3.0, 19, 0.7), (3.5, 16, 0.6)],
    ]
    mel = motifs[motif_idx % len(motifs)]

    for b in range(4):
        b0 = b * bar
        b_iv, notes = chords[b]
        # 1) Hand-rolled piano chord + syncopated gentle re-articulation on beat 2.5
        for k, iv in enumerate(notes):
            pan = -0.22 + 0.15 * k
            add_sig(buf, piano_note(root + iv, bar * 0.96, vel=0.22, bright=0.85), b0 + k * 0.032, pan=pan)
            if k in (1, 2):
                add_sig(buf, piano_note(root + iv, beat * 1.4, vel=0.14, bright=0.75), b0 + 2.5 * beat + k * 0.02, pan=-pan)
        # 2) Upper-register singable melody motif
        for m_bt, m_iv, m_len in mel:
            # Keep melody consonant on IV chord
            adj = m_iv + (1 if (b == 3 and m_iv == 16) else 0)
            add_sig(buf, piano_note(root + adj, m_len * beat, vel=0.20, bright=1.05), b0 + m_bt * beat, pan=0.08)
        # 3) Mono warm sub-bass + passing walk note on beat 3.5
        add_sig(buf, sub_note(root - 12 + b_iv, 3.4 * beat, vel=0.28), b0, pan=0.0)
        add_sig(buf, sub_note(root - 12 + bass_pass[b], 0.55 * beat, vel=0.20), b0 + 3.5 * beat, pan=0.0)
        # 4) Optional soft finger-snap pocket on beats 2 & 4
        if not no_drums:
            add_sig(buf, soft_snap(0.11), b0 + 1.0 * beat, pan=-0.12)
            add_sig(buf, soft_snap(0.12), b0 + 3.0 * beat, pan=0.12)

    peak = float(np.max(np.abs(buf))) + 1e-9
    buf = (buf / peak) * 0.78
    pcm = np.int16(np.clip(buf, -1.0, 1.0) * 32767)

    raw_wav = os.path.join(tmp_dir, f"{slug}_raw.wav")
    tag = "NoDrums" if no_drums else "Groove"
    out_wav = os.path.join(out_dir, f"{slug}_Seed_{tag}_{bpm}bpm.wav")

    import wave
    with wave.open(raw_wav, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())

    # Warm intimate studio room air via SoX
    subprocess.run([
        "sox", "-G", raw_wav, "-b", "24", "-r", "48000", out_wav,
        "highpass", "32", "lowpass", "14500",
        "reverb", "24", "48", "72", "75", "18", "-1",
        "norm", "-2.5"
    ], check=True)
    os.remove(raw_wav)
    return out_wav, total_sec

ALBUM_TRACKS = [
    ("01_Ten_Out_Of_Ten",            76, 52, "classic", 0), # E Maj
    ("02_No_One_Elses_Name",         74, 55, "classic", 1), # G Maj
    ("03_Ordinary_Forever",          78, 50, "classic", 2), # D Maj
    ("04_Every_Version_Of_You",      72, 48, "classic", 0), # C Maj
    ("05_Read_The_Fine_Print",       80, 57, "classic", 1), # A Maj
    ("06_If_We_Start_Over",          75, 53, "classic", 2), # F Maj
    ("07_Keep_The_Porch_Light",      74, 51, "classic", 0), # Eb Maj
    ("08_Two_Cups_On_The_Counter",   77, 58, "classic", 1), # Bb Maj
    ("09_Spell_My_Heart_Out",        76, 52, "walk",    2), # E Maj
    ("10_Your_Side_Of_The_Bed",      72, 55, "walk",    0), # G Maj
    ("11_Middle_Of_The_Storm",       75, 50, "walk",    1), # D Maj
    ("12_Still_Gives_Me_Butterflies",79, 57, "walk",    2), # A Maj
    ("13_Slow_Dance_In_The_Kitchen", 73, 48, "walk",    0), # C Maj
    ("14_Fifty_Years_From_Tonight",  74, 53, "walk",    1), # F Maj
    ("15_My_Favorite_Place",         76, 51, "walk",    2), # Eb Maj
    ("16_Never_Needed_Perfect",      78, 58, "walk",    0), # Bb Maj
    ("17_Promise_In_Plain_Sight",    75, 55, "classic", 1), # G Maj
    ("18_Always_Ends_With_You",      72, 52, "classic", 2), # E Maj
]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--track", default="all", help="Track number 01-18 or 'all'")
    ap.add_argument("--no_drums", action="store_true", help="Generate pure piano+bass seed without soft snaps")
    ap.add_argument("--out_dir", default="/sdcard/Download/Still_Yours_Seeds")
    args = ap.parse_args()

    tmp_dir = os.path.expanduser("~/studio/tmp")
    os.makedirs(args.out_dir, exist_ok=True)
    os.makedirs(tmp_dir, exist_ok=True)

    sel = ALBUM_TRACKS if args.track == "all" else [t for t in ALBUM_TRACKS if t[0].startswith(args.track.zfill(2))]
    for slug, bpm, root, ptype, midx in sel:
        p, dur = render_seed(slug, bpm, root, ptype, midx, args.no_drums, args.out_dir, tmp_dir)
        sz = os.path.getsize(p) / 1024.0
        print("OK | %-30s | %.2fs | %.0f KB | %s" % (slug, dur, sz, os.path.basename(p)))

if __name__ == "__main__":
    main()
