#!/usr/bin/env python3
import argparse, json, os, re

def fmt_ass(t):
    t = max(0.0, float(t))
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = int(t % 60)
    cs = int(round((t - int(t)) * 100))
    if cs >= 100: s += 1; cs = 0
    if s >= 60: m += 1; s = 0
    if m >= 60: h += 1; m = 0
    return "%d:%02d:%02d.%02d" % (h, m, s, cs)

def esc_ass(txt):
    return txt.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}").strip()

def build_kf_line(seg, shift, line_start, disp_end):
    raw_words = [w for w in (seg.get("words") or []) if str(w.get("word", "")).strip()]
    if not raw_words:
        toks = seg["text"].strip().split()
        dur_s = max(0.35, float(seg["end"]) - float(seg["start"]))
        ws = [max(2, len(re.sub(r"[^a-zA-Z0-9]", "", tok))) for tok in toks]
        tot_w = float(sum(ws)) or 1.0
        cur = line_start - shift
        raw_words = []
        for tok, wt in zip(toks, ws):
            d = dur_s * (wt / tot_w)
            raw_words.append({"word": tok, "start": cur, "end": cur + d})
            cur += d

    max_cs = max(20, int(round((disp_end - line_start) * 100)))
    out = []
    cursor_cs = 0
    n = len(raw_words)
    for i, w in enumerate(raw_words):
        tok = esc_ass(str(w["word"]).strip())
        if not tok:
            continue
        st_cs = max(cursor_cs, int(round(((float(w["start"]) + shift) - line_start) * 100)))
        st_cs = min(st_cs, max(cursor_cs, max_cs - 8))
        en_cs = max(st_cs + 8, int(round(((float(w["end"]) + shift) - line_start) * 100)))
        en_cs = min(en_cs, max_cs)
        gap = st_cs - cursor_cs
        if gap >= 4:
            out.append("{\\k%d}" % gap)
            cursor_cs = st_cs
        dur = max(8, en_cs - cursor_cs)
        trail = " " if i < n - 1 else ""
        out.append("{\\kf%d}%s%s" % (dur, tok, trail))
        cursor_cs += dur
    return "".join(out)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-i", "--input_json", required=True)
    ap.add_argument("-o", "--output_ass", required=True)
    ap.add_argument("--title_text", default="")
    ap.add_argument("--subtitle_text", default="AFTER NINE  ·  OFFICIAL LYRICS")
    ap.add_argument("--offset_ms", type=int, default=-120)
    ap.add_argument("--break_gap", type=float, default=4.5)
    ap.add_argument("--cy", type=int, default=420)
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
        segs.append({
            "start": st, "end": en,
            "text": esc_ass(s["text"]),
            "orig": s
        })

    hdr = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Active,Montserrat,62,&H0075CCFF,&H66DCE6F0,&H50080A10,&H78000000,-1,0,0,0,100,100,1.2,0,1,2.6,2.4,5,90,90,40,1
Style: GhostPrev,Montserrat,44,&H96C8D0DA,&H96C8D0DA,&H50080A10,&H90000000,0,0,0,0,100,100,0.8,0,1,1.6,1.2,5,90,90,40,1
Style: GhostNext,Montserrat,44,&HAAB4BEC8,&HAAB4BEC8,&H50080A10,&H98000000,0,0,0,0,100,100,0.8,0,1,1.4,1.0,5,90,90,40,1
Style: GhostOut,Montserrat,44,&H96C8D0DA,&H96C8D0DA,&H50080A10,&H90000000,0,0,0,0,100,100,0.8,0,1,1.4,1.0,5,90,90,40,1
Style: IntroTitle,Montserrat,82,&H0082D4FF,&H0082D4FF,&H50080A10,&H70000000,-1,0,0,0,100,100,6.0,0,1,2.8,3.0,5,80,80,40,1
Style: IntroSub,Montserrat,28,&H55DCE6F0,&H55DCE6F0,&H50080A10,&H80000000,0,0,0,0,100,100,7.0,0,1,1.5,1.4,5,80,80,40,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = []
    cx, cy, step, ms = 960, args.cy, 82, 180
    first_st = segs[0]["start"] if segs else 5.0
    if args.title_text and first_st >= 1.4:
        t_end = min(3.20, first_st - 0.25)
        ev.append("Dialogue: 3,%s,%s,IntroTitle,,0,0,0,,{\\an5\\pos(%d,%d)\\blur1.2\\fad(260,360)}%s" % (
            fmt_ass(0.10), fmt_ass(t_end), cx, cy - 22, esc_ass(args.title_text)))
        ev.append("Dialogue: 3,%s,%s,IntroSub,,0,0,0,,{\\an5\\pos(%d,%d)\\blur0.8\\fad(260,360)}%s" % (
            fmt_ass(0.22), fmt_ass(t_end), cx, cy + 52, esc_ass(args.subtitle_text)))

    n = len(segs)
    for i, cur in enumerate(segs):
        st = cur["start"]
        prev_gap = (st - segs[i - 1]["end"]) if i > 0 else 999.0
        next_gap = (segs[i + 1]["start"] - cur["end"]) if (i + 1 < n) else 999.0
        fresh_in = (i == 0) or (prev_gap > args.break_gap)
        break_after = (i + 1 == n) or (next_gap > args.break_gap)

        disp_end = (cur["end"] + 1.0) if break_after else segs[i + 1]["start"]
        if i + 1 < n:
            disp_end = min(disp_end, segs[i + 1]["start"])
        if disp_end <= st + 0.12:
            disp_end = st + 0.40

        kf_text = build_kf_line(cur["orig"], shift, st, disp_end)
        fade_tail = ",280" if break_after else ",0"

        if fresh_in:
            ev.append("Dialogue: 2,%s,%s,Active,,0,0,0,,{\\an5\\pos(%d,%d)\\blur1.0\\fad(180%s)}%s" % (
                fmt_ass(st), fmt_ass(disp_end), cx, cy, fade_tail, kf_text))
        else:
            ev.append("Dialogue: 2,%s,%s,Active,,0,0,0,,{\\an5\\move(%d,%d,%d,%d,0,%d)\\blur1.0%s}%s" % (
                fmt_ass(st), fmt_ass(disp_end), cx, cy + step, cx, cy, ms,
                ("\\fad(0,280)" if break_after else ""), kf_text))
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
    print("Built Word-by-Word Karaoke ASS (%d lines, offset=%dms) -> %s" % (n, args.offset_ms, args.output_ass))

if __name__ == "__main__":
    main()
