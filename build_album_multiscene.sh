#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

ALBUM_TITLE="${1:-Monate Nation}"
PREFIX="${2:-Monate_Nation}"
MASTER_DIR="${3:-/sdcard/Download/Monate_Masters}"
ASSETS_DIR="${4:-$HOME/studio/assets}"
XFADE="${5:-3.5}"

SCRATCH="$HOME/studio/tmp/album_multi_$$"
EXP="$HOME/storage/downloads/Studio_Exports"
PACKS="$HOME/studio/release_packs"
FONTS="$HOME/studio/assets/fonts"
mkdir -p "$SCRATCH" "$EXP" "$PACKS" "$FONTS"
trap 'rm -rf "$SCRATCH"' EXIT

mapfile -t TRACKS < <(ls -1 "$MASTER_DIR"/[0-9][0-9]_*.wav 2>/dev/null | sort)
[ "${#TRACKS[@]}" -ge 2 ] || { echo "Need mastered WAVs in $MASTER_DIR"; exit 1; }

python3 - "$SCRATCH" "$PACKS/${PREFIX}_chapters.txt" "$ALBUM_TITLE" "$ASSETS_DIR" "$XFADE" "$HOME/studio/tmp" "$EXP" "${TRACKS[@]}" << 'PYEOF'
import glob, json, os, re, subprocess, sys

scratch, chap_txt, album_title, assets_dir, xfade, tmp_dir, exp_dir = (
    sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], float(sys.argv[5]), sys.argv[6], sys.argv[7]
)
tracks = sys.argv[8:]

def dur(p):
    return float(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", p],
        text=True).strip())

def fmt_yt(s):
    s = int(round(max(0.0, s))); m, sec = divmod(s, 60); h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m:02d}:{sec:02d}"

def parse_ass(t):
    h, m, s = t.strip().split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)

def fmt_ass(s):
    s = max(0.0, float(s)); h = int(s // 3600); m = int((s % 3600) // 60); sec = int(s % 60); cs = int(round((s - int(s)) * 100))
    if cs >= 100: sec += 1; cs = 0
    if sec >= 60: m += 1; sec = 0
    return f"{h}:{m:02d}:{sec:02d}.{cs:02d}"

durs = [dur(p) for p in tracks]
starts, t = [], 0.0
for i, d in enumerate(durs):
    starts.append(t)
    t += d - (xfade if i < len(durs) - 1 else 0.0)
total_dur = t

fc, cur = [], "[0:a]"
for i in range(1, len(tracks)):
    nxt = f"[a{i}]" if i < len(tracks) - 1 else "[amix]"
    fc.append(f"{cur}[{i}:a]acrossfade=d={xfade}:c1=qsin:c2=qsin{nxt}")
    cur = nxt
fc.append(f"[amix]afade=t=in:st=0:d=0.4,afade=t=out:st={max(0.0, total_dur-3.0):.2f}:d=3.0[aout]")
cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y"]
for p in tracks: cmd += ["-i", p]
cmd += ["-filter_complex", ";".join(fc), "-map", "[aout]", "-ar", "48000", "-c:a", "pcm_s24le", f"{scratch}/nonstop.wav"]
subprocess.run(cmd, check=True)

ch_lines, ev, segs = [], [], []
lyric_count = 0
for i, p in enumerate(tracks):
    raw = os.path.splitext(os.path.basename(p))[0]
    slug = re.sub(r"^\d+[_ -]+", "", raw)
    title = slug.replace("_", " ").replace("Isnt", "Isn't").replace("Vibe A Licious", "Vibe-A-Licious").strip()
    s0 = starts[i]; s1 = starts[i + 1] if i + 1 < len(tracks) else total_dur
    cands = sorted(glob.glob(os.path.join(assets_dir, f"{slug}_Loop*.mp4")))
    if not cands:
        sys.exit(f"Missing loop video for {slug}: expected {assets_dir}/{slug}_Loop.mp4")
    segs.append({"loop": cands[0], "start": round(s0, 3), "dur": round(s1 - s0, 3)})
    ch_lines.append(f"{fmt_yt(s0)} {title}")
    ev.append(f"Dialogue: 4,{fmt_ass(s0)},{fmt_ass(s1)},AlbumTag,,0,0,0,,{{\\an7\\pos(80,68)\\fad(700,700)}}{album_title.upper()}  •  FULL ALBUM NON-STOP")
    ev.append(f"Dialogue: 4,{fmt_ass(s0)},{fmt_ass(s1)},TrackNow,,0,0,0,,{{\\an7\\pos(80,104)\\fad(700,700)}}{i+1:02d} / {len(tracks):02d}  —  {title}")

    ass_src = os.path.join(tmp_dir, f"{slug}_styled.ass")
    if not os.path.isfile(ass_src):
        ass_src = os.path.join(exp_dir, f"{slug}_styled.ass")
    if os.path.isfile(ass_src):
        cap_end = (s1 - 0.50) if (i + 1 < len(tracks)) else (total_dur - 1.0)
        for line in open(ass_src, encoding="utf-8"):
            if not line.startswith("Dialogue:"):
                continue
            parts = line[len("Dialogue:"):].strip().split(",", 9)
            if len(parts) < 10:
                continue
            style = parts[3].strip()
            if style not in ("Active", "GhostPrev", "GhostNext", "GhostOut"):
                continue
            ns = parse_ass(parts[1]) + s0
            ne = min(parse_ass(parts[2]) + s0, cap_end)
            if ne <= ns + 0.04:
                continue
            parts[1], parts[2] = fmt_ass(ns), fmt_ass(ne)
            ev.append("Dialogue: " + ",".join(parts))
            lyric_count += 1

open(chap_txt, "w", encoding="utf-8").write("\n".join(ch_lines) + "\n")
open(f"{scratch}/segs.json", "w", encoding="utf-8").write(json.dumps({"total": round(total_dur, 3), "segs": segs}))
ass_hdr = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: AlbumTag,Montserrat,26,&H55F2BA68,&H55F2BA68,&H60000000,&H80000000,0,0,0,0,100,100,4.0,0,1,1.2,1.0,7,80,80,40,1
Style: TrackNow,Montserrat,40,&H00F6F2EB,&H00F6F2EB,&H50080A10,&H80000000,-1,0,0,0,100,100,1.2,0,1,2.0,1.8,7,80,80,40,1
Style: Active,Montserrat,62,&H0075CCFF,&H66DCE6F0,&H50080A10,&H78000000,-1,0,0,0,100,100,1.2,0,1,2.6,2.4,5,80,80,40,1
Style: GhostPrev,Montserrat,46,&H94C8D0DA,&H94C8D0DA,&H50080A10,&H90000000,0,0,0,0,100,100,0.8,0,1,1.6,1.2,5,80,80,40,1
Style: GhostNext,Montserrat,46,&HAAB4BEC8,&HAAB4BEC8,&H50080A10,&H98000000,0,0,0,0,100,100,0.8,0,1,1.4,1.0,5,80,80,40,1
Style: GhostOut,Montserrat,46,&H94C8D0DA,&H94C8D0DA,&H50080A10,&H98000000,0,0,0,0,100,100,0.8,0,1,1.4,1.0,5,80,80,40,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
open(f"{scratch}/hud.ass", "w", encoding="utf-8").write(ass_hdr + "\n".join(ev) + "\n")
print(f"Audio stitched ({total_dur:.2f}s), matched {len(segs)} loops & merged {lyric_count} lyric events.")
PYEOF

OUT_WAV="/sdcard/Download/Masters/${PREFIX}_NonStop_24bit_48000Hz.wav"
OUT_MP4="$EXP/${PREFIX}_NonStop_MultiScene_1080p.mp4"
cp -f "$SCRATCH/nonstop.wav" "$OUT_WAV"

python3 - "$SCRATCH" "$OUT_WAV" "$OUT_MP4" "$FONTS" << 'PYEOF'
import json, subprocess, sys

scratch, out_wav, out_mp4, fonts = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
meta = json.load(open(f"{scratch}/segs.json", encoding="utf-8"))
total, segs = meta["total"], meta["segs"]

def dur(p):
    return float(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", p],
        text=True).strip())

# Build single-decoder concat playlist (keeps RAM ~220MB even for 12+ tracks)
plist = []
for i, s in enumerate(segs):
    loop_p, d = s["loop"], s["dur"]
    L = dur(loop_p)
    n_full = int(d // L)
    rem = d - n_full * L
    if rem < 0.35 and n_full >= 1:
        n_full -= 1
        rem += L
    for _ in range(n_full):
        plist.append(f"file '{loop_p}'")
    if rem > 0.05:
        tail_p = f"{scratch}/tail_{i:02d}.mp4"
        subprocess.run([
            "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
            "-stream_loop", "-1", "-i", loop_p, "-t", f"{rem:.3f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
            "-profile:v", "high", "-level", "4.0", "-pix_fmt", "yuv420p",
            "-r", "24", "-video_track_timescale", "12288", "-an", tail_p
        ], check=True)
        plist.append(f"file '{tail_p}'")

plist_path = f"{scratch}/playlist.txt"
open(plist_path, "w", encoding="utf-8").write("\n".join(plist) + "\n")

fades = ["fade=t=in:st=0:d=1.2:enable='between(t\\,0\\,1.25)'"]
for i in range(1, len(segs)):
    b = segs[i]["start"]
    fades.append(f"fade=t=out:st={max(0.0, b-1.2):.3f}:d=1.2:enable='between(t\\,{max(0.0, b-1.2):.3f}\\,{b:.3f})'")
    fades.append(f"fade=t=in:st={b:.3f}:d=1.2:enable='between(t\\,{b:.3f}\\,{b+1.25:.3f})'")
fades.append(f"fade=t=out:st={max(0.0, total-1.5):.3f}:d=1.5")

fc = [
    f"[0:v]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,fps=24,setsar=1,eq=contrast=1.05:brightness=-0.03:saturation=1.08,vignette=PI/5,{','.join(fades)}[v0]",
    "[1:a]aformat=channel_layouts=mono,showwaves=s=1600x68:mode=cline:scale=sqrt:draw=full:rate=24:colors=white,format=rgba,colorchannelmixer=rr=0.96:gg=0.75:bb=0.42:aa=0.85[wv]",
    "[v0][wv]overlay=(W-w)/2:H-88:format=auto:shortest=1[v1]",
    f"[v1][2:v]overlay=x='-1920+1920*t/{total:.3f}':y=H-4:shortest=1[v2]",
    f"[v2]ass={scratch}/hud.ass:fontsdir={fonts},format=yuv420p[v]",
]

cmd = [
    "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "warning", "-stats", "-y",
    "-f", "concat", "-safe", "0", "-i", plist_path,
    "-i", out_wav,
    "-f", "lavfi", "-i", "color=c=0xF2BA68:s=1920x4:r=24,format=rgba,colorchannelmixer=aa=0.78",
    "-filter_complex", ";".join(fc), "-map", "[v]", "-map", "1:a",
    "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-profile:v", "high", "-level", "4.1", "-g", "48",
    "-c:a", "aac", "-b:a", "320k", "-ar", "48000", "-shortest", "-movflags", "+faststart", out_mp4
]
subprocess.run(cmd, check=True)
PYEOF

echo "=== MULTI-SCENE NON-STOP ALBUM (WITH LYRICS) READY ==="
ls -lh "$OUT_WAV" "$OUT_MP4"
cat "$PACKS/${PREFIX}_chapters.txt"
