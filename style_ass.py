#!/usr/bin/env python3
import argparse, json, math, os, re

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

def split_words_balanced(words, max_chars):
    if not words:
        return []
    full_len = sum(len(w[0]) for w in words) + len(words) - 1
    if full_len <= max_chars:
        return [words]
    parts = max(2, math.ceil(full_len / max_chars))
    target = full_len / parts
    chunks, cur, cur_len = [], [], 0
    for idx, w in enumerate(words):
        add = len(w[0]) + (1 if cur else 0)
        rem_chunks = parts - len(chunks) - 1
        rem_words = len(words) - idx
        if cur and rem_chunks > 0 and (cur_len + add > max_chars or (cur_len >= target * 0.82 and rem_words >= rem_chunks)):
            chunks.append(cur)
            cur, cur_len = [w], len(w[0])
        elif cur and cur_len + add > max_chars:
            chunks.append(cur)
            cur, cur_len = [w], len(w[0])
        else:
            cur.append(w)
            cur_len += add
    if cur:
        chunks.append(cur)
    return chunks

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
            we = max(ws + 0.05, float(w.get("end", ws + 0.12)) + offset_s)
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
        for ch in split_words_balanced(words, max_chars):
            lines.append({"start": ch[0][1], "end": max(ch[0][1] + 0.25, ch[-1][2]), "words": ch})
    return lines

def load_lines_from_srt(srt_path, max_chars, offset_s):
    raw = open(srt_path, encoding="utf-8", errors="ignore").read().strip()
    lines = []
    for blk in re.split(r"\n\s*\n", raw):
        parts = blk.splitlines()
        if len(parts) < 3 or "-->" not in parts[1]:
            continue
        a, z = parts[1].split("-->")
        s0 = max(0.0, parse_srt_time(a) + offset_s)
        s1 = max(s0 + 0.25, parse_srt_time(z) + offset_s)
        txt = esc(" ".join(parts[2:]))
        if not txt:
            continue
        toks = txt.split()
        step = max(0.06, (s1 - s0) / max(1, len(toks)))
        words = [(tk, s0 + i * step, s0 + (i + 1) * step) for i, tk in enumerate(toks)]
        for ch in split_words_balanced(words, max_chars):
            lines.append({"start": ch[0][1], "end": max(ch[0][1] + 0.25, ch[-1][2]), "words": ch})
    return lines

def build_kf_text(line, max_dur_s):
    s0 = line["start"]
    s1 = min(s0 + max_dur_s, max(s0 + 0.05, line["end"]))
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
    ap.add_argument("--cy", type=int, default=335)
    ap.add_argument("--font", default="Montserrat")
    ap.add_argument("--font_size", type=int, default=62)
    ap.add_argument("--max_chars", type=int, default=34)
    ap.add_argument("--title_text", default="")
    ap.add_argument("--subtitle_text", default="LYRICS")
    ap.add_argument("--title_start", type=float, default=0.05)
    ap.add_argument("--title_end", type=float, default=2.4)
    ap.add_argument("--export_srt", default="")
    ap.add_argument("--words_json", default="")
    ap.add_argument("--karaoke_mode", default="kinetic")
    ap.add_argument("--waveform_style", default="candlelight_gold")
    ap.add_argument("--offset_ms", type=int, default=0)
    args, _ = ap.parse_known_args()

    pal = PALETTES.get(args.waveform_style, PALETTES["candlelight_gold"])
    off_s = args.offset_ms / 1000.0
    if args.words_json and os.path.exists(args.words_json):
        lines = load_lines_from_words_json(args.words_json, args.max_chars, off_s)
        src_tag = "word-level JSON"
    else:
        lines = load_lines_from_srt(args.input, args.max_chars, off_s)
        src_tag = "SRT fallback"

    lines.sort(key=lambda x: (x["start"], x["end"]))
    for i in range(len(lines) - 1):
        if lines[i + 1]["start"] <= lines[i]["start"] + 0.12:
            lines[i + 1]["start"] = lines[i]["start"] + 0.25
            lines[i + 1]["end"] = max(lines[i + 1]["end"], lines[i + 1]["start"] + 0.25)

    fs = args.font_size
    ghost_fs = max(28, int(round(fs * 0.74)))
    gap_y = int(round(fs * 1.26))
    cx, cy = args.cx, args.cy
    y_prev, y_next = cy - gap_y, cy + gap_y
    y_out, y_in = y_prev - int(gap_y * 0.55), y_next + int(gap_y * 0.55)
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
Style: GhostOut,{args.font},{ghost_fs},{pal['prev']},{pal['prev']},{pal['outline']},&H98000000,0,0,0,0,100,100,0.8,0,1,1.4,1.0,5,80,80,40,1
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

    n = len(lines)
    # Exact shared centisecond boundaries so all 3 lines stay continuously stuck on screen (zero flicker)
    t_starts = [ln["start"] for ln in lines]
    t_ends = [t_starts[i + 1] for i in range(n - 1)] + ([max(lines[-1]["end"] + 1.5, lines[-1]["start"] + 2.0)] if n else [])
    s_strs = [ass_t(t) for t in t_starts]
    e_strs = [s_strs[i + 1] for i in range(n - 1)] + ([ass_t(t_ends[-1])] if n else [])

    rolling = (args.karaoke_mode == "kinetic")
    for i, ln in enumerate(lines):
        ts, te = s_strs[i], e_strs[i]
        win_dur = max(0.15, t_ends[i] - t_starts[i])
        mv = max(60, min(220, int(round(win_dur * 450))))
        is_first, is_last = (i == 0), (i == n - 1)
        plain = " ".join(w[0] for w in ln["words"])

        if rolling:
            kf = build_kf_text(ln, win_dur)
            if is_first:
                afad = "\\fad(220,400)" if is_last else "\\fad(220,0)"
                ev.append(f"Dialogue: 2,{ts},{te},Active,,0,0,0,,{{\\an5\\pos({cx},{cy})\\blur1.2{afad}}}{kf}")
            else:
                afad = "\\fad(0,400)" if is_last else ""
                ev.append(f"Dialogue: 2,{ts},{te},Active,,0,0,0,,{{\\an5\\move({cx},{y_next},{cx},{cy},0,{mv})\\blur1.2{afad}}}{kf}")

            if i >= 1:
                prev_txt = " ".join(w[0] for w in lines[i - 1]["words"])
                pfad = "\\fad(0,400)" if is_last else ""
                ev.append(f"Dialogue: 1,{ts},{te},GhostPrev,,0,0,0,,{{\\an5\\move({cx},{cy},{cx},{y_prev},0,{mv})\\blur1.4{pfad}}}{prev_txt}")

            if i >= 2:
                out_txt = " ".join(w[0] for w in lines[i - 2]["words"])
                out_end = ass_t(t_starts[i] + mv / 1000.0)
                ev.append(f"Dialogue: 0,{ts},{out_end},GhostOut,,0,0,0,,{{\\an5\\move({cx},{y_prev},{cx},{y_out},0,{mv})\\blur1.6\\fad(0,{mv})}}{out_txt}")

            if i + 1 < n:
                next_txt = " ".join(w[0] for w in lines[i + 1]["words"])
                if is_first:
                    ev.append(f"Dialogue: 1,{ts},{te},GhostNext,,0,0,0,,{{\\an5\\pos({cx},{y_next})\\blur1.6\\fad(220,0)}}{next_txt}")
                else:
                    ev.append(f"Dialogue: 1,{ts},{te},GhostNext,,0,0,0,,{{\\an5\\move({cx},{y_in},{cx},{y_next},0,{mv})\\blur1.6\\fad(180,0)}}{next_txt}")
        else:
            ev.append(f"Dialogue: 2,{ts},{te},Active,,0,0,0,,{{\\an5\\pos({cx},{cy})\\blur1.2}}{plain}")

    with open(args.output, "w", encoding="utf-8") as f:
        f.write(header + "\n".join(ev) + "\n")

    if args.export_srt:
        srt_blocks = []
        for idx, ln in enumerate(lines, 1):
            plain = " ".join(w[0] for w in ln["words"])
            srt_blocks.append(f"{idx}\n{srt_t(ln['start'])} --> {srt_t(ln['end'])}\n{plain}\n")
        with open(args.export_srt, "w", encoding="utf-8") as f:
            f.write("\n".join(srt_blocks))

    print(f"-> style_ass v3 continuous-scroll ({args.karaoke_mode}, {src_tag}): {len(lines)} lines -> {args.output}")

if __name__ == "__main__":
    main()
