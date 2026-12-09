import argparse, re, pysubs2

def hex_to_ass(hex_str, alpha=0):
    h = hex_str.lstrip("#")
    if len(h) != 6: h = "FFFFFF"
    return pysubs2.Color(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), alpha)

def wrap_balanced(text, max_chars=42):
    clean = re.sub(r"\{\\[^}]*\}", "", text).strip()
    if len(clean) <= max_chars or "\\N" in text:
        return text
    words = text.split()
    mid, best_idx, best_diff, running = len(text) // 2, 1, 999, 0
    for i, w in enumerate(words[:-1], 1):
        running += len(re.sub(r"\{\\[^}]*\}", "", w)) + 1
        if abs(running - mid) < best_diff:
            best_diff, best_idx = abs(running - mid), i
    return " ".join(words[:best_idx]) + r"\N" + " ".join(words[best_idx:])

def style_ass_file(in_path, out_path, preset="center_cinematic", font_name="Montserrat",
                   font_size=58, primary_hex="#FFFFFF", highlight_hex="#FACC15",
                   fade_in_ms=180, fade_out_ms=220, max_chars=42):
    subs = pysubs2.load(in_path, encoding="utf-8")
    subs.info["PlayResX"], subs.info["PlayResY"], subs.info["ScaledBorderAndShadow"] = "1920", "1080", "yes"
    st = subs.styles.get("Default", pysubs2.SSAStyle()).copy()
    st.fontname, st.fontsize, st.bold = font_name, font_size, True
    st.primarycolor = hex_to_ass(primary_hex, 0)
    st.secondarycolor = hex_to_ass(highlight_hex, 0)
    st.outlinecolor = pysubs2.Color(10, 10, 14, 25)
    st.backcolor = pysubs2.Color(0, 0, 0, 115)
    st.borderstyle, st.outline, st.shadow, st.spacing = 1, 2.6, 1.8, 0.6
    st.alignment = 2 if preset == "lower_third" else 5
    st.marginv = 95 if preset == "lower_third" else 60
    st.marginl = st.marginr = 120 if preset == "lower_third" else 140
    subs.styles["Default"] = st
    fade = f"{{\\fad({fade_in_ms},{fade_out_ms})}}"
    for ev in subs.events:
        if ev.type == "Dialogue":
            ev.style = "Default"
            txt = wrap_balanced(ev.text.strip(), max_chars=max_chars)
            ev.text = txt if txt.startswith("{\\fad") else fade + txt
    subs.save(out_path, encoding="utf-8")
    print(f"Styled ASS saved -> {out_path}")

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--input", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--preset", default="center_cinematic")
    p.add_argument("--font", default="Montserrat")
    p.add_argument("--size", type=int, default=58)
    p.add_argument("--primary", default="#FFFFFF")
    p.add_argument("--highlight", default="#FACC15")
    args = p.parse_args()
    style_ass_file(args.input, args.output, args.preset, args.font, args.size, args.primary, args.highlight)
