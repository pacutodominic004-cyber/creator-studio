#!/usr/bin/env python3
import glob, os, shutil, subprocess

TRACKS = [
    ("r3R1PbyXiSA", "Stay Right Here", 0),
    ("iwbQGN6aPbk", "If You Were Me", 0),
    ("2p5Mn5SbyLs", "Let Me In", 0),
    ("F7580BRPdV0", "Overthinking How To Stop", 0),
    ("xMGmuLBHBSk", "Walking On Glass", 0),
    ("hgJBYywPte0", "Come Back Around", 0),
    ("0pUOkcEhR9k", "Bad At Being Friends", 0),
    ("GNa6t8JYwvw", "Text Me When You Make It", 0),
    ("ckxWwQ7i8Jw", "Only Moved Rooms", 183),
    ("IJf77RnQMBY", "Let It Be Easy", 0),
    ("YuHwIJRxxWo", "Don't Need A Crowd", 0),
    ("-QPEI0b4lMU", "Five Minutes Out", 0),
]

HOME = os.path.expanduser("~")
TMP = f"{HOME}/studio/tmp/mix_work"
INBOX = f"{HOME}/studio/inbox"
RES = f"{HOME}/studio/research"
os.makedirs(TMP, exist_ok=True)
os.makedirs(INBOX, exist_ok=True)
os.makedirs(RES, exist_ok=True)
ENV = {**os.environ, "TMPDIR": TMP}

wavs, durs = [], []
for i, (vid, title, cap) in enumerate(TRACKS):
    url = f"https://youtu.be/{vid}"
    print(f"[{i+1}/12] Pulling audio: {title}")
    subprocess.run(["yt-dlp", "-f", "bestaudio", "-o", f"{TMP}/r{i:02d}.%(ext)s", url], check=True, env=ENV)
    raw = glob.glob(f"{TMP}/r{i:02d}.*")[0]
    wav = f"{TMP}/t{i:02d}.wav"
    cmd = ["ffmpeg", "-y", "-i", raw]
    if cap > 0:
        cmd += ["-t", str(cap), "-af", f"afade=t=out:st={cap-2}:d=2,aresample=48000"]
    else:
        cmd += ["-af", "aresample=48000"]
    cmd += ["-ac", "2", "-c:a", "pcm_s16le", wav, "-loglevel", "error"]
    subprocess.run(cmd, check=True, env=ENV)
    d = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", wav], env=ENV))
    wavs.append(wav)
    durs.append(d)

xf = 2.0
inputs, chains, prev = [], [], "[0:a]"
for i, w in enumerate(wavs):
    inputs += ["-i", w]
    if i > 0:
        out = f"[a{i}]"
        chains.append(f"{prev}[{i}:a]acrossfade=d={xf}:c1=tri:c2=tri{out}")
        prev = out

out_m4a = f"{INBOX}/authen_dom_32min_mix.m4a"
subprocess.run(["ffmpeg", "-y", *inputs, "-filter_complex", ";".join(chains), "-map", prev, "-c:a", "aac", "-b:a", "320k", out_m4a, "-loglevel", "warning"], check=True, env=ENV)

t, lines = 0.0, ["Tracklist & Chapters:\n"]
for i, ((vid, title, _), d) in enumerate(zip(TRACKS, durs)):
    m, s = divmod(int(round(t)), 60)
    lines.append(f"{m:02d}:{s:02d} {title} — https://youtu.be/{vid}\n")
    t += d - xf

chap_file = f"{RES}/mix_chapters.txt"
with open(chap_file, "w") as f:
    f.writelines(lines)

shutil.rmtree(TMP, ignore_errors=True)
print(f"\nDone! Mix saved to: {out_m4a}")
print(f"Chapters saved to:  {chap_file}\n")
print("".join(lines))
