#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

ALBUM_TITLE="${1:-Good Enough To Stay}"
PREFIX="${2:-Good_Enough_To_Stay}"
MASTER_DIR="${3:-/sdcard/Download/Album_Masters}"
BG_LOOP="${4:?Usage: bash build_nonstop_album.sh \"Album Title\" Prefix /sdcard/Download/Album_Masters ~/studio/assets/Album_Loop.mp4}"
XFADE="${5:-3.5}"

SCRATCH="$HOME/studio/tmp/album_$$"
EXP="$HOME/storage/downloads/Studio_Exports"
PACKS="$HOME/studio/release_packs"
FONTS="$HOME/studio/assets/fonts"
mkdir -p "$SCRATCH" "$EXP" "$PACKS" "$FONTS"
trap 'rm -rf "$SCRATCH"' EXIT

mapfile -t TRACKS < <(ls -1 "$MASTER_DIR"/*.wav 2>/dev/null | sort)
CNT="${#TRACKS[@]}"
[ "$CNT" -ge 2 ] || { echo "Need at least 2 mastered WAVs in $MASTER_DIR"; exit 1; }
[ -f "$BG_LOOP" ] || { echo "Missing background loop: $BG_LOOP"; exit 1; }

echo "-> Building seamless non-stop mix ($CNT tracks, ${XFADE}s equal-power crossfades)..."
python3 - "$SCRATCH" "$PACKS/${PREFIX}_chapters.txt" "$SCRATCH/hud.ass" "$ALBUM_TITLE" "$XFADE" "${TRACKS[@]}" << 'PYEOF'
import os, re, subprocess, sys

scratch, chap_txt, hud_ass, album_title, xfade = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], float(sys.argv[5])
tracks = sys.argv[6:]

def dur(p):
    return float(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", p],
        text=True
    ).strip())

def fmt_yt(s):
    s = int(round(max(0.0, s)))
    m, sec = divmod(s, 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m:02d}:{sec:02d}"

def fmt_ass(s):
    s = max(0.0, float(s))
    h = int(s // 3600); m = int((s % 3600) // 60); sec = int(s % 60); cs = int(round((s - int(s)) * 100))
    if cs >= 100: sec += 1; cs = 0
    return f"{h}:{m:02d}:{sec:02d}.{cs:02d}"

durs = [dur(p) for p in tracks]
starts, t = [], 0.0
for i, d in enumerate(durs):
    starts.append(t)
    t += d - (xfade if i < len(durs) - 1 else 0.0)
total_dur = t

# Build FFmpeg acrossfade filter graph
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

# Write YouTube chapters + dark minimalist Now Playing ASS HUD
ch_lines, ev = [], []
for i, p in enumerate(tracks):
    raw = os.path.splitext(os.path.basename(p))[0]
    title = re.sub(r"^\d+[_ -]+", "", raw).replace("_", " ").strip()
    ch_lines.append(f"{fmt_yt(starts[i])} {title}")
    s0 = starts[i]
    s1 = starts[i + 1] if i + 1 < len(tracks) else total_dur
    ev.append(f"Dialogue: 1,{fmt_ass(s0)},{fmt_ass(s1)},AlbumTag,,0,0,0,,{{\\an7\\pos(80,68)\\fad(600,600)}}{album_title.upper()}  •  NON-STOP MIX")
    ev.append(f"Dialogue: 2,{fmt_ass(s0)},{fmt_ass(s1)},TrackNow,,0,0,0,,{{\\an7\\pos(80,104)\\fad(600,600)}}{i+1:02d} / {len(tracks):02d}  —  {title}")

open(chap_txt, "w", encoding="utf-8").write("\n".join(ch_lines) + "\n")
ass_hdr = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: AlbumTag,Montserrat,26,&H55F2BA68,&H55F2BA68,&H60000000,&H80000000,0,0,0,0,100,100,4.0,0,1,1.2,1.0,7,80,80,40,1
Style: TrackNow,Montserrat,40,&H00F6F2EB,&H00F6F2EB,&H50080A10,&H80000000,-1,0,0,0,100,100,1.2,0,1,2.0,1.8,7,80,80,40,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
open(hud_ass, "w", encoding="utf-8").write(ass_hdr + "\n".join(ev) + "\n")
print(f"TOTAL_DUR={total_dur:.3f}")
PYEOF

OUT_WAV="/sdcard/Download/Masters/${PREFIX}_NonStop_24bit_48000Hz.wav"
OUT_MP4="$EXP/${PREFIX}_NonStop_1080p.mp4"
cp -f "$SCRATCH/nonstop.wav" "$OUT_WAV"

DUR="$(ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 "$OUT_WAV")"
FOUT="$(python3 -c "print(f'{max(0.0, float($DUR)-3.0):.2f}')")"

echo "-> Rendering local 1080p 24fps Non-Stop Album MP4 (${DUR}s)..."
ffmpeg -nostdin -hide_banner -loglevel warning -stats -y \
  -stream_loop -1 -i "$BG_LOOP" \
  -i "$OUT_WAV" \
  -f lavfi -i "color=c=0xF2BA68:s=1920x4:r=24,format=rgba,colorchannelmixer=aa=0.78" \
  -filter_complex "\
[0:v]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,fps=24,setsar=1,eq=contrast=1.05:brightness=-0.03:saturation=1.08,vignette=PI/5[v0];\
[1:a]aformat=channel_layouts=mono,showwaves=s=1600x68:mode=cline:scale=sqrt:draw=full:rate=24:colors=white,format=rgba,colorchannelmixer=rr=0.96:gg=0.75:bb=0.42:aa=0.85[wv];\
[v0][wv]overlay=(W-w)/2:H-88:format=auto:shortest=1[v1];\
[v1][2:v]overlay=x='-1920+1920*t/${DUR}':y=H-4:shortest=1[v2];\
[v2]fade=t=in:st=0:d=1.0,ass=${SCRATCH}/hud.ass:fontsdir=${FONTS},fade=t=out:st=${FOUT}:d=3.0,format=yuv420p[v]" \
  -map "[v]" -map "1:a" \
  -c:v libx264 -preset veryfast -crf 19 -profile:v high -level 4.1 -g 48 \
  -c:a aac -b:a 320k -ar 48000 -shortest -movflags +faststart \
  "$OUT_MP4"

echo "=== NON-STOP ALBUM READY ==="
ls -lh "$OUT_WAV" "$OUT_MP4"
echo "=== YOUTUBE CHAPTERS ($PACKS/${PREFIX}_chapters.txt) ==="
cat "$PACKS/${PREFIX}_chapters.txt"
