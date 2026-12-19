#!/usr/bin/env python3
import argparse, json, os

def fmt_ass(t):
    t = max(0.0, float(t))
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = int(t % 60)
    cs = int(round((t - int(t)) * 100))
    if cs >= 100:
        s += 1; cs = 0
    if s >= 60:
        m += 1; s = 0
    if m >= 60:
        h += 1; m = 0
    return "%d:%02d:%02d.%02d" % (h, m, s, cs)

def esc_ass(txt):
    return txt.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}").strip()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-i", "--input_json", required=True)
    ap.add_argument("-o", "--output_ass", required=True)
    ap.add_argument("--title_text", default="")
    ap.add_argument("--subtitle_text", default="LYRICS")
    ap.add_argument("--offset_ms", type=int, default=-150)
    ap.add_argument("--break_gap", type=float, default=4.5)
    args = ap.parse_args()

    data = json.load(open(args.input_json, encoding="utf-8"))
    raw_segs = [s for s in data.get("segments", []) if s.get("text", "").strip()]
    shift = args.offset_ms / 1000.0

    segs = []
    for s in raw_segs:
        st = max(0.05, float(s["start"]) + shift)
        en = max(st + 0.35, float(s["end"]) + shift)
        if segs and st < segs[-1]["end"]:
            segs[-1]["end"] = max(segs[-1]["start"] + 0.25, st)
        segs.append({"start": st, "end": en, "text": esc_ass(s["text"])})

    hdr = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Active,Montserrat,62,&H0075CCFF,&H0075CCFF,&H50080A10,&H78000000,-1,0,0,0,100,100,1.2,0,1,2.6,2.4,5,80,80,40,1
Style: GhostPrev,Montserrat,46,&H94C8D0DA,&H94C8D0DA,&H50080A10,&H90000000,0,0,0,0,100,100,0.8,0,1,1.6,1.2,5,80,80,40,1
Style: GhostNext,Montserrat,46,&HAAB4BEC8,&HAAB4BEC8,&H50080A10,&H98000000,0,0,0,0,100,100,0.8,0,1,1.4,1.0,5,80,80,40,1
Style: GhostOut,Montserrat,46,&H94C8D0DA,&H94C8D0DA,&H50080A10,&H98000000,0,0,0,0,100,100,0.8,0,1,1.4,1.0,5,80,80,40,1
Style: IntroTitle,Montserrat,88,&H0082D4FF,&H0082D4FF,&H50080A10,&H70000000,-1,0,0,0,100,100,6.0,0,1,2.8,3.0,5,80,80,40,1
Style: IntroSub,Montserrat,30,&H66DCE6F0,&H66DCE6F0,&H50080A10,&H80000000,0,0,0,0,100,100,8.0,0,1,1.6,1.5,5,80,80,40,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = []
    first_st = segs[0]["start"] if segs else 5.0
    if args.title_text and first_st >= 1.2:
        t_end = min(2.40, first_st - 0.15)
        ev.append("Dialogue: 3,%s,%s,IntroTitle,,0,0,0,,{\\an5\\pos(960,313)\\blur1.2\\fad(220,300)}%s" % (
            fmt_ass(0.05), fmt_ass(t_end), esc_ass(args.title_text)))
        ev.append("Dialogue: 3,%s,%s,IntroSub,,0,0,0,,{\\an5\\pos(960,392)\\blur0.8\\fad(220,300)}%s" % (
            fmt_ass(0.16), fmt_ass(t_end), esc_ass(args.subtitle_text)))

    cx, cy, step, ms = 960, 335, 78, 180
    n = len(segs)
    for i, cur in enumerate(segs):
        st = cur["start"]
        prev_gap = (st - segs[i - 1]["end"]) if i > 0 else 999.0
        next_gap = (segs[i + 1]["start"] - cur["end"]) if (i + 1 < n) else 999.0
        fresh_in = (i == 0) or (prev_gap > args.break_gap)
        break_after = (i + 1 == n) or (next_gap > args.break_gap)

        disp_end = (cur["end"] + 1.1) if break_after else segs[i + 1]["start"]
        if i + 1 < n:
            disp_end = min(disp_end, segs[i + 1]["start"])
        if disp_end <= st + 0.10:
            disp_end = st + 0.35

        fade_tail = ",280" if break_after else ",0"
        if fresh_in:
            ev.append("Dialogue: 2,%s,%s,Active,,0,0,0,,{\\an5\\pos(%d,%d)\\blur1.0\\fad(180%s)}%s" % (
                fmt_ass(st), fmt_ass(disp_end), cx, cy, fade_tail, cur["text"]))
        else:
            ev.append("Dialogue: 2,%s,%s,Active,,0,0,0,,{\\an5\\move(%d,%d,%d,%d,0,%d)\\blur1.0%s}%s" % (
                fmt_ass(st), fmt_ass(disp_end), cx, cy + step, cx, cy, ms,
                ("\\fad(0,280)" if break_after else ""), cur["text"]))
            ev.append("Dialogue: 1,%s,%s,GhostPrev,,0,0,0,,{\\an5\\move(%d,%d,%d,%d,0,%d)\\blur1.4%s}%s" % (
                fmt_ass(st), fmt_ass(disp_end), cx, cy, cx, cy - step, ms,
                ("\\fad(0,280)" if break_after else ""), segs[i - 1]["text"]))
            if i >= 2 and (segs[i - 1]["start"] - segs[i - 2]["end"]) <= args.break_gap:
                ev.append("Dialogue: 0,%s,%s,GhostOut,,0,0,0,,{\\an5\\move(%d,%d,%d,%d,0,%d)\\blur1.6\\fad(0,%d)}%s" % (
                    fmt_ass(st), fmt_ass(st + ms / 1000.0), cx, cy - step, cx, cy - step - 42, ms, ms, segs[i - 2]["text"]))

        if not break_after and (i + 1 < n):
            if fresh_in:
                ev.append("Dialogue: 1,%s,%s,GhostNext,,0,0,0,,{\\an5\\pos(%d,%d)\\blur1.6\\fad(180,0)}%s" % (
                    fmt_ass(st), fmt_ass(disp_end), cx, cy + step, segs[i + 1]["text"]))
            else:
                ev.append("Dialogue: 1,%s,%s,GhostNext,,0,0,0,,{\\an5\\move(%d,%d,%d,%d,0,%d)\\blur1.6\\fad(150,0)}%s" % (
                    fmt_ass(st), fmt_ass(disp_end), cx, cy + step + 42, cx, cy + step, ms, segs[i + 1]["text"]))

    os.makedirs(os.path.dirname(os.path.abspath(args.output_ass)), exist_ok=True)
    open(args.output_ass, "w", encoding="utf-8").write(hdr + "\n".join(ev) + "\n")
    print("Built Clean Line-Glow ASS (%d lines, offset=%dms) -> %s" % (n, args.offset_ms, args.output_ass))

if __name__ == "__main__":
    main()
