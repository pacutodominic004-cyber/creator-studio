#!/usr/bin/env python3
import argparse, json, os, re

PALETTES = {
    "candlelight_gold": {
        "active":  "&H0075CCFF",
        "unsung":  "&H66DCE6F0",
        "outline": "&H50080A10",
        "prev":    "&H94C8D0DA",
        "next":    "&HAAB4BEC8",
        "title":   "&H0082D4FF",
    },
    "champagne_ivory": {
        "active":  "&H00FFFFFF",
        "unsung":  "&H6AD6D0C6",
        "outline": "&H5008080A",
        "prev":    "&H94D2CCC2",
        "next":    "&HAABEB8AE",
        "title":   "&H00F2EBDC",
    },
    "teal_moonlight": {
        "active":  "&H00E8E268",
        "unsung":  "&H66DCE8E8",
        "outline": "&H50060E10",
        "prev":    "&H94BCD6D6",
        "next":    "&HAAA2C0C0",
        "title":   "&H00DCD673",
    },
}

def ass_t(sec):
    sec = max(0.0, float(sec))
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    cs = int(round((sec - int(sec)) * 100))
    if cs >= 100:
        s += 1; cs = 0
    if s >= 60:
        m += 1; s = 0
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"

def srt_t(sec):
    sec = max(0.0, float(sec))
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    ms = int(round((sec - int(sec)) * 1000))
    if ms >= 1000:
        s += 1; ms = 0
    if s >= 60:
        m += 1; s = 0
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

def esc(txt):
    s = str(txt).replace("\r\n", " ").replace("\r", " ").replace("\n", " ")
    s = s.replace("\\N", "\x00NL\x00").replace("\\n", "\x00NL\x00")
    s = s.replace("\\", "").replace("{", "(").replace("}", ")")
    return s.replace("\x00NL\x00", "\\N").strip()

def parse_srt_time(t):
    h, m, s, ms = map(int, re.split(r"[:,.]", t.strip()))
    return h * 3600 + m * 60 + s + ms / 1000.0

def load_lines_from_words_json(json_path, max_chars, offset_s):
    data = json.load(open(json_path, encoding="utf-8"))
    lines = []
    for seg in data.get("segments", []):
        raw_words = seg.get("words") or []
        words = []
        for w in raw_words:
            wt = esc(str(w.get("word", "")))
            if not wt:
                continue
            ws = max(0.0, float(w.get("start", seg.get("start", 0.0))) + offset_s)
            we = max(ws + 0.06, float(w.get("end", ws + 0.12)) + offset_s)
            words.append((wt, ws, we))
        if not words:
            txt = esc(str(seg.get("text", "")))
            if not txt:
                continue
            s0 = max(0.0, float(seg.get("start", 0.0)) + offset_s)
            s1 = max(s0 + 0.35, float(seg.get("end", s0 + 1.0)) + offset_s)
            toks = txt.split()
            step = (s1 - s0) / max(1, len(toks))
            words = [(tk, s0 + i * step, s0 + (i + 1) * step) for i, tk in enumerate(toks)]

        cur, cur_len = [], 0
        for wt, ws, we in words:
            gap_break = bool(cur) and (ws - cur[-1][2] > 0.72)
            add_len = len(wt) + (1 if cur else 0)
            if cur and (gap_break or cur_len + add_len > max_chars):
                lines.append({"start": cur[0][1], "end": max(cur[0][1] + 0.35, cur[-1][2]), "words": cur})
                cur, cur_len = [], 0
            cur.append((wt, ws, we))
            cur_len += len(wt) + (1 if len(cur) > 1 else 0)
            if cur_len >= int(max_chars * 0.72) and wt[-1:] in ",.!?;":
                lines.append({"start": cur[0][1], "end": max(cur[0][1] + 0.35, cur[-1][2]), "words": cur})
                cur, cur_len = [], 0
        if cur:
            lines.append({"start": cur[0][1], "end": max(cur[0][1] + 0.35, cur[-1][2]), "words": cur})
    return lines

def load_lines_from_srt(srt_path, max_chars):
    raw = open(srt_path, encoding="utf-8", errors="ignore").read().strip()
    lines = []
    for blk in re.split(r"\n\s*\n", raw):
        parts = blk.splitlines()
        if len(parts) < 3 or "-->" not in parts[1]:
            continue
        a, z = parts[1].split("-->")
        s0, s1 = parse_srt_time(a), parse_srt_time(z)
        txt = esc(" ".join(parts[2:]))
        if not txt:
            continue
        toks = txt.split()
        step = max(0.08, (s1 - s0) / max(1, len(toks)))
        cur, cur_len = [], 0
        for i, tk in enumerate(toks):
            ws, we = s0 + i * step, s0 + (i + 1) * step
            if cur and cur_len + len(tk) + 1 > max_chars:
                lines.append({"start": cur[0][1], "end": cur[-1][2], "words": cur})
                cur, cur_len = [], 0
            cur.append((tk, ws, we))
            cur_len += len(tk) + (1 if len(cur) > 1 else 0)
        if cur:
            lines.append({"start": cur[0][1], "end": cur[-1][2], "words": cur})
    return lines

def build_kf_text(line):
    s0, s1 = line["start"], max(line["start"] + 0.05, line["end"])
    total_cs = max(5, int(round((s1 - s0) * 100)))
    words = line["words"]
    n = len(words)
    if n == 0:
        return ""
    cursor_cs = 0
    out = []
    for idx, (wt, ws, we) in enumerate(words):
        rem_words = n - idx
        min_tail = rem_words - 1
        target_s = max(cursor_cs, min(int(round((ws - s0) * 100)), max(cursor_cs, total_cs - rem_words)))
        gap_cs = target_s - cursor_cs
        if gap_cs > 0:
            out.append(f"{{\\k{gap_cs}}}")
            cursor_cs += gap_cs
        raw_e = int(round((we - s0) * 100))
        max_e = max(cursor_cs + 1, total_cs - min_tail)
        target_e = min(max(cursor_cs + 1, raw_e), max_e)
        if idx == n - 1:
            target_e = max(cursor_cs + 1, min(target_e, total_cs))
        dur_cs = max(1, target_e - cursor_cs)
        if cursor_cs + dur_cs > total_cs:
            dur_cs = max(0, total_cs - cursor_cs)
        sep = " " if idx < n - 1 else ""
        if dur_cs > 0:
            out.append(f"{{\\kf{dur_cs}}}{wt}{sep}")
            cursor_cs += dur_cs
        else:
            out.append(f"{wt}{sep}")
    return "".join(out).strip()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-i", "--input", required=True)
    ap.add_argument("-o", "--output", required=True)
    ap.add_argument("--preset", default="sky_window")
    ap.add_argument("--cx", type=int, default=960)
    ap.add_argument("--cy", type=int, default=260)
    ap.add_argument("--font", default="Montserrat")
    ap.add_argument("--font_size", type=int, default=64)
    ap.add_argument("--max_chars", type=int, default=30)
    ap.add_argument("--title_text", default="")
    ap.add_argument("--subtitle_text", default="LYRICS")
    ap.add_argument("--title_start", type=float, default=0.1)
    ap.add_argument("--title_end", type=float, default=2.3)
    ap.add_argument("--export_srt", default="")
    ap.add_argument("--words_json", default="")
    ap.add_argument("--karaoke_mode", default="kinetic")
    ap.add_argument("--waveform_style", default="candlelight_gold")
    ap.add_argument("--offset_ms", type=int, default=0)
    args, _ = ap.parse_known_args()

    pal = PALETTES.get(args.waveform_style, PALETTES["candlelight_gold"])
    if args.words_json and os.path.exists(args.words_json):
        lines = load_lines_from_words_json(args.words_json, args.max_chars, args.offset_ms / 1000.0)
        src_tag = "word-level JSON"
    else:
        lines = load_lines_from_srt(args.input, args.max_chars)
        src_tag = "SRT fallback"

    # Sort chronologically and clamp overlaps so only one active line sits at (cx, cy)
    lines.sort(key=lambda x: (x["start"], x["end"]))
    for i in range(len(lines) - 1):
        nxt_start = lines[i + 1]["start"]
        if lines[i]["start"] >= nxt_start - 0.04:
            lines[i + 1]["start"] = lines[i]["start"] + 0.25
            lines[i + 1]["end"] = max(lines[i + 1]["end"], lines[i + 1]["start"] + 0.25)
            nxt_start = lines[i + 1]["start"]
        max_end = nxt_start - 0.04
        if lines[i]["end"] > max_end:
            lines[i]["end"] = max(lines[i]["start"] + 0.05, max_end)

    fs = args.font_size
    ghost_fs = max(28, int(round(fs * 0.74)))
    gap_y = int(round(fs * 1.26))
    cx, cy = args.cx, args.cy
    title_fs = int(round(fs * 1.42))
    sub_fs = max(24, int(round(fs * 0.48)))

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Active,{args.font},{fs},{pal['active']},{pal['unsung']},{pal['outline']},&H78000000,-1,0,0,0,100,100,1.2,0,1,2.6,2.4,5,80,80,40,1
Style: GhostPrev,{args.font},{ghost_fs},{pal['prev']},{pal['prev']},{pal['outline']},&H90000000,0,0,0,0,100,100,0.8,0,1,1.6,1.2,5,80,80,40,1
Style: GhostNext,{args.font},{ghost_fs},{pal['next']},{pal['next']},{pal['outline']},&H98000000,0,0,0,0,100,100,0.8,0,1,1.4,1.0,5,80,80,40,1
Style: IntroTitle,{args.font},{title_fs},{pal['title']},{pal['title']},{pal['outline']},&H70000000,-1,0,0,0,100,100,6.0,0,1,2.8,3.0,5,80,80,40,1
Style: IntroSub,{args.font},{sub_fs},{pal['unsung']},{pal['unsung']},{pal['outline']},&H80000000,0,0,0,0,100,100,8.0,0,1,1.6,1.5,5,80,80,40,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = []
    if args.title_text.strip():
        t1 = args.title_end
        if lines:
            t1 = min(t1, lines[0]["start"] - 0.15)
        if t1 > args.title_start + 0.35:
            ev.append(f"Dialogue: 3,{ass_t(args.title_start)},{ass_t(t1)},IntroTitle,,0,0,0,,{{\\an5\\pos({cx},{cy - 22})\\blur1.4\\fad(260,360)}}{esc(args.title_text)}")
            if args.subtitle_text.strip():
                ev.append(f"Dialogue: 3,{ass_t(args.title_start + 0.12)},{ass_t(t1)},IntroSub,,0,0,0,,{{\\an5\\pos({cx},{cy + int(fs * 0.92)})\\blur0.8\\fad(260,360)}}{esc(args.subtitle_text)}")

    rolling = (args.karaoke_mode == "kinetic")
    for i, ln in enumerate(lines):
        s0, s1 = ln["start"], ln["end"]
        plain = " ".join(w[0] for w in ln["words"])
        if rolling:
            kf = build_kf_text(ln)
            ev.append(f"Dialogue: 2,{ass_t(s0)},{ass_t(s1)},Active,,0,0,0,,{{\\an5\\move({cx},{cy + 14},{cx},{cy},0,170)\\blur1.2\\fad(120,140)}}{kf}")
            if i > 0 and (s0 - lines[i - 1]["end"]) < 6.0:
                prev_txt = " ".join(w[0] for w in lines[i - 1]["words"])
                ev.append(f"Dialogue: 1,{ass_t(s0)},{ass_t(s1)},GhostPrev,,0,0,0,,{{\\an5\\move({cx},{cy - int(gap_y * 0.78)},{cx},{cy - gap_y},0,180)\\blur1.4\\fad(80,160)}}{prev_txt}")
            if i + 1 < len(lines) and (lines[i + 1]["start"] - s1) < 6.0:
                next_txt = " ".join(w[0] for w in lines[i + 1]["words"])
                ev.append(f"Dialogue: 1,{ass_t(s0)},{ass_t(s1)},GhostNext,,0,0,0,,{{\\an5\\move({cx},{cy + int(gap_y * 1.15)},{cx},{cy + gap_y},0,180)\\blur1.6\\fad(160,80)}}{next_txt}")
        else:
            ev.append(f"Dialogue: 2,{ass_t(s0)},{ass_t(s1)},Active,,0,0,0,,{{\\an5\\pos({cx},{cy})\\blur1.2\\fad(140,140)}}{plain}")

    with open(args.output, "w", encoding="utf-8") as f:
        f.write(header + "\n".join(ev) + "\n")

    if args.export_srt:
        srt_blocks = []
        for idx, ln in enumerate(lines, 1):
            plain = " ".join(w[0] for w in ln["words"])
            srt_blocks.append(f"{idx}\n{srt_t(ln['start'])} --> {srt_t(ln['end'])}\n{plain}\n")
        with open(args.export_srt, "w", encoding="utf-8") as f:
            f.write("\n".join(srt_blocks))

    print(f"-> style_ass v2 ({args.karaoke_mode}, {src_tag}): {len(lines)} lines -> {args.output}")

if __name__ == "__main__":
    main()
