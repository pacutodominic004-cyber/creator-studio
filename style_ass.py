#!/usr/bin/env python3
import argparse, os, re, textwrap, pysubs2

def hex_ass(h, a="00"):
    h = h.strip().lstrip("#")
    return f"&H{a}{h[4:6]}{h[2:4]}{h[0:2]}".upper()

def ts(ms):
    cs = int(round(max(0, ms) / 10.0))
    hh, r = divmod(cs, 360000); mm, r = divmod(r, 6000); ss, cc = divmod(r, 100)
    return f"{hh}:{mm:02d}:{ss:02d}.{cc:02d}"

def clean_wrap(txt, lim):
    t = re.sub(r"\{[^}]*\}", "", txt).replace("\\N", " ").replace("\n", " ")
    t = re.sub(r"\s+", " ", t).strip()
    if not t or len(t) <= lim:
        return t
    n = (len(t) + lim - 1) // lim
    w = max(14, min(lim, (len(t) + n - 1) // n + 1))
    return r"\N".join(textwrap.wrap(t, width=w))

ap = argparse.ArgumentParser()
ap.add_argument("pos", nargs="*")
ap.add_argument("-i", "--input", dest="inp")
ap.add_argument("-o", "--output", dest="out")
ap.add_argument("--preset", default="sky_window")
ap.add_argument("--cx", type=int, default=960)
ap.add_argument("--cy", type=int, default=235)
ap.add_argument("--font", default="Montserrat")
ap.add_argument("--font_size", type=int, default=68)
ap.add_argument("--max_chars", type=int, default=32)
ap.add_argument("--primary_hex", "--primary", default="#F8F6F0")
ap.add_argument("--accent_hex", "--highlight", default="#FAC05E")
ap.add_argument("--title_text", default="")
ap.add_argument("--subtitle_text", default="LYRICS")
ap.add_argument("--title_start", type=float, default=0.1)
ap.add_argument("--title_end", type=float, default=2.3)
ap.add_argument("--export_srt", default="")
args = ap.parse_args()

inp = args.inp or (args.pos[0] if len(args.pos) > 0 else "")
out = args.out or (args.pos[1] if len(args.pos) > 1 else "")
subs = pysubs2.load(inp, encoding="utf-8")
cues = []
for ev in subs:
    t = clean_wrap(ev.text, args.max_chars)
    if t and ev.end > ev.start:
        cues.append((ev.start, ev.end, t))

cx = args.cx
cy = args.cy if args.preset == "sky_window" else (950 if args.preset == "lower_third" else 540)
al = 2 if args.preset == "lower_third" else 5
fs, fn = args.font_size, args.font
p_col = hex_ass(args.primary_hex, "00")
a_col = hex_ass(args.accent_hex, "00")

lines = [
    "[Script Info]\nScriptType: v4.00+\nPlayResX: 1920\nPlayResY: 1080\nWrapStyle: 0\nScaledBorderAndShadow: yes\n\n"
    "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
    f"Style: Glow,{fn},{fs},&H88100A06,&H88100A06,&HFF000000,&HFF000000,1,0,0,0,100,100,1.4,0,1,0,0,{al},120,120,40,1\n"
    f"Style: Lyric,{fn},{fs},{p_col},{p_col},&H36060910,&H90000000,1,0,0,0,100,100,1.4,0,1,2.4,3.4,{al},120,120,40,1\n"
    f"Style: Title,{fn},94,{p_col},{p_col},&H36060910,&H90000000,1,0,0,0,100,100,4.2,0,1,2.4,3.4,5,120,120,40,1\n"
    f"Style: Sub,{fn},46,{a_col},{a_col},&H36060910,&H90000000,1,0,0,0,100,100,11.0,0,1,1.8,2.6,5,120,120,40,1\n\n"
    "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
]

if args.title_text.strip():
    t1 = int(args.title_start * 1000)
    t2 = int(args.title_end * 1000)
    if cues:
        t2 = min(t2, max(t1 + 400, cues[0][0] - 200))
    fi, fo = min(400, (t2 - t1) // 3), min(450, (t2 - t1) // 3)
    tt = args.title_text.replace("\\n", "\\N")
    lines.append(f"Dialogue: 0,{ts(t1)},{ts(t2)},Title,,0,0,0,,{{\\an5\\move({cx},{cy-14},{cx},{cy-24})\\fad({fi},{fo})}}{tt}\n")
    if args.subtitle_text.strip():
        lines.append(f"Dialogue: 0,{ts(t1+100)},{ts(t2)},Sub,,0,0,0,,{{\\an5\\move({cx},{cy+108},{cx},{cy+98})\\fad({fi},{fo})}}{args.subtitle_text}\n")

for s1, s2, txt in cues:
    d = max(350, s2 - s1)
    fi, fo = min(260, d // 4), min(320, int(d * 0.28))
    mv = f"\\an5\\move({cx},{cy+12},{cx},{cy})" if args.preset != "lower_third" else ""
    lines.append(f"Dialogue: 0,{ts(s1)},{ts(s2)},Glow,,0,0,0,,{{{mv}\\fad({fi},{fo})\\blur9}}{txt}\n")
    lines.append(f"Dialogue: 1,{ts(s1)},{ts(s2)},Lyric,,0,0,0,,{{{mv}\\fad({fi},{fo})\\blur2.2\\t(0,{fi},\\blur0.2)\\t({max(fi,d-fo)},{d},\\blur2.2)}}{txt}\n")

open(out, "w", encoding="utf-8").write("".join(lines))
if args.export_srt:
    subs.save(args.export_srt, format_="srt")
print(f"Styled {len(cues)} cues ({args.preset} @ {cx},{cy}) -> {out}")
