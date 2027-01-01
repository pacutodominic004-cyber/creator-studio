#!/usr/bin/env python3
import math, os
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

ASSETS = os.path.expanduser("~/studio/assets")
FONTS = os.path.expanduser("~/studio/assets/fonts")
STILLS = "/sdcard/Download/After_Nine_Stills"
OUT_DIR = "/sdcard/Download/After_Nine_Thumbnails"
EXP_DIR = os.path.expanduser("~/storage/downloads/Studio_Exports")
os.makedirs(ASSETS, exist_ok=True)
os.makedirs(OUT_DIR, exist_ok=True)
os.makedirs(EXP_DIR, exist_ok=True)

BOLD_TTF = os.path.join(FONTS, "Montserrat-Bold.ttf")
REG_TTF = os.path.join(FONTS, "Montserrat-Regular.ttf")

GOLD = (242, 198, 118, 255)
GOLD_SOFT = (242, 198, 118, 130)
GOLD_GLOW = (245, 184, 88, 95)
CREAM = (248, 243, 234, 255)
OBSIDIAN = (10, 11, 15, 225)

def build_authen_dom_seal(out_path):
    # 4x supersampled 1024x1024 -> crisp 256x256 anti-aliased label seal
    S = 1024
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    dg = ImageDraw.Draw(glow)
    dg.ellipse((76, 76, S - 76, S - 76), outline=GOLD_GLOW, width=30)
    glow = glow.filter(ImageFilter.GaussianBlur(22))
    img = Image.alpha_composite(img, glow)

    d = ImageDraw.Draw(img)
    # Matte obsidian medallion
    d.ellipse((86, 86, S - 86, S - 86), fill=OBSIDIAN, outline=GOLD, width=14)
    # Subtle vinyl groove hairline ring
    d.ellipse((142, 142, S - 142, S - 142), outline=(242, 198, 118, 85), width=5)
    # Golden crescent arc (late-night moon + vinyl reflection)
    d.arc((184, 184, S - 184, S - 184), start=205, end=345, fill=GOLD, width=16)
    d.arc((184, 184, S - 184, S - 184), start=25, end=155, fill=(242, 198, 118, 110), width=7)

    # Top four-point spark star (spindle glint)
    cx, cy = S // 2, 275
    star = [
        (cx, cy - 42), (cx + 11, cy - 11), (cx + 42, cy), (cx + 11, cy + 11),
        (cx, cy + 42), (cx - 11, cy + 11), (cx - 42, cy), (cx - 11, cy - 11)
    ]
    d.polygon(star, fill=GOLD)

    # Sleek AD monogram centered
    f_mono = ImageFont.truetype(BOLD_TTF, 300)
    txt = "AD"
    bb = d.textbbox((0, 0), txt, font=f_mono)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    d.text(((S - tw) // 2 - bb[0], 410 - bb[1]), txt, font=f_mono, fill=CREAM)

    # Subtle bottom hairline + dot
    d.line((340, 765, 684, 765), fill=GOLD, width=6)
    d.ellipse((S // 2 - 12, 804, S // 2 + 12, 828), fill=GOLD)

    img.save(out_path)
    print("Saved permanent Authen Dom Seal ->", out_path)
    return img

def cover_crop(im, w=1280, h=720):
    iw, ih = im.size
    scale = max(w / float(iw), h / float(ih))
    nw, nh = int(round(iw * scale)), int(round(ih * scale))
    im = im.resize((nw, nh), Image.Resampling.LANCZOS)
    x0, y0 = (nw - w) // 2, (nh - h) // 2
    return im.crop((x0, y0, x0 + w, y0 + h))

def draw_tracked_text(draw, x, y, text, font, fill, tracking=2, shadow=True):
    cx = x
    for ch in text:
        if shadow:
            draw.text((cx + 3, y + 4), ch, font=font, fill=(0, 0, 0, 195))
        draw.text((cx, y), ch, font=font, fill=fill)
        bb = draw.textbbox((0, 0), ch, font=font)
        cx += (bb[2] - bb[0]) + tracking

def make_thumbnail(src_png, out_jpg, seal_img, kicker, line1, line2, badge_right):
    base = cover_crop(Image.open(src_png).convert("RGB"), 1280, 720)
    # High-CTR cinematic color punch (rich blacks, warm highlights, razor sharpness)
    base = ImageEnhance.Contrast(base).enhance(1.12)
    base = ImageEnhance.Color(base).enhance(1.10)
    base = ImageEnhance.Sharpness(base).enhance(1.22)
    canvas = base.convert("RGBA")

    # Smooth editorial dark scrim on left & bottom (preserves glowing scene on right!)
    scrim = Image.new("RGBA", (1280, 720), (0, 0, 0, 0))
    ds = ImageDraw.Draw(scrim)
    for x in range(860):
        a = int(195 * ((1.0 - x / 860.0) ** 1.55))
        ds.line((x, 0, x, 720), fill=(6, 7, 11, a))
    for y in range(420, 720):
        a = int(185 * (((y - 420) / 300.0) ** 1.4))
        ds.line((0, y, 1280, y), fill=(6, 7, 11, a))
    canvas = Image.alpha_composite(canvas, scrim)

    d = ImageDraw.Draw(canvas)
    # Collector's thin warm-gold inner border
    d.rectangle((24, 24, 1256, 696), outline=(242, 198, 118, 125), width=2)

    # Permanent Top-Left Authen Dom Community Seal (locked exact coordinates on every video)
    seal_sm = seal_img.resize((92, 92), Image.Resampling.LANCZOS)
    canvas.alpha_composite(seal_sm, (52, 46))
    f_brand = ImageFont.truetype(BOLD_TTF, 21)
    f_sub = ImageFont.truetype(REG_TTF, 15)
    draw_tracked_text(d, 160, 65, "AUTHEN DOM", f_brand, GOLD, tracking=4)
    draw_tracked_text(d, 160, 94, "AFTER NINE  ·  SOUL R&B", f_sub, (226, 218, 206, 205), tracking=3)

    # Top-Right clean pill badge (e.g., "FULL ALBUM MIX" or "TRACK 01 · LYRICS")
    f_pill = ImageFont.truetype(BOLD_TTF, 18)
    pbb = d.textbbox((0, 0), badge_right, font=f_pill)
    pw = (pbb[2] - pbb[0]) + 40
    px0 = 1226 - pw
    d.rounded_rectangle((px0, 56, 1226, 98), radius=21, fill=(12, 13, 18, 205), outline=GOLD_SOFT, width=2)
    d.text((px0 + 20, 66), badge_right, font=f_pill, fill=GOLD)

    # Main High-CTR Typography (Bottom-Left clean hierarchy)
    f_kick = ImageFont.truetype(BOLD_TTF, 24)
    f_h1 = ImageFont.truetype(BOLD_TTF, 78 if len(line1) <= 13 else 66)
    f_h2 = ImageFont.truetype(BOLD_TTF, 68 if len(line2) <= 15 else 56)

    y_base = 448 if line2 else 512
    draw_tracked_text(d, 58, y_base - 44, kicker, f_kick, GOLD, tracking=5)
    d.line((58, y_base - 8, 180, y_base - 8), fill=GOLD, width=4)
    draw_tracked_text(d, 58, y_base + 8, line1, f_h1, CREAM, tracking=2)
    if line2:
        draw_tracked_text(d, 58, y_base + 96, line2, f_h2, GOLD, tracking=2)

    canvas.convert("RGB").save(out_jpg, "JPEG", quality=95, subsampling=0)
    print("THUMB OK ->", os.path.basename(out_jpg))

def main():
    seal = build_authen_dom_seal(os.path.join(ASSETS, "authen_dom_seal.png"))
    specs = [
        ("After_Nine_Hero", "After_Nine_NonStop_Thumbnail_YT.jpg", "LATE NIGHT SOUL R&B", "AFTER NINE", "NON-STOP MIX", "12 TRACKS · LYRICS"),
        ("Dance_With_Me_Real_Slow_B", "01_Dance_With_Me_Real_Slow_Thumb.jpg", "TRACK 01 · AFTER NINE", "DANCE WITH ME", "REAL SLOW", "OFFICIAL LYRICS"),
        ("Dont_Go_Inside_Yet_A", "02_Dont_Go_Inside_Yet_Thumb.jpg", "TRACK 02 · AFTER NINE", "DON'T GO", "INSIDE YET", "OFFICIAL LYRICS"),
        ("Come_Sit_Right_Here_A", "03_Come_Sit_Right_Here_Thumb.jpg", "TRACK 03 · AFTER NINE", "COME SIT", "RIGHT HERE", "OFFICIAL LYRICS"),
        ("Call_Me_When_Youre_Free_A", "04_Call_Me_When_Youre_Free_Thumb.jpg", "TRACK 04 · AFTER NINE", "CALL ME WHEN", "YOU'RE FREE", "OFFICIAL LYRICS"),
        ("Still_Thinking_Bout_Last_Night_A", "05_Still_Thinking_Bout_Last_Night_Thumb.jpg", "TRACK 05 · AFTER NINE", "STILL THINKING", "BOUT LAST NIGHT", "OFFICIAL LYRICS"),
        ("Slow_Down_For_Me_B", "06_Slow_Down_For_Me_Thumb.jpg", "TRACK 06 · AFTER NINE", "SLOW DOWN", "FOR ME", "OFFICIAL LYRICS"),
        ("Say_My_Name_Again_A", "07_Say_My_Name_Again_Thumb.jpg", "TRACK 07 · AFTER NINE", "SAY MY NAME", "AGAIN", "OFFICIAL LYRICS"),
        ("Leave_Your_Coat_Right_Here_A", "08_Leave_Your_Coat_Right_Here_Thumb.jpg", "TRACK 08 · AFTER NINE", "LEAVE YOUR COAT", "RIGHT HERE", "OFFICIAL LYRICS"),
        ("You_Make_It_Easy_A", "09_You_Make_It_Easy_Thumb.jpg", "TRACK 09 · AFTER NINE", "YOU MAKE", "IT EASY", "OFFICIAL LYRICS"),
        ("Meet_Me_After_Nine_A", "10_Meet_Me_After_Nine_Thumb.jpg", "TRACK 10 · TITLE TRACK", "MEET ME", "AFTER NINE", "OFFICIAL LYRICS"),
        ("Nobody_Knows_Me_Like_You_A", "11_Nobody_Knows_Me_Like_You_Thumb.jpg", "TRACK 11 · AFTER NINE", "NOBODY KNOWS ME", "LIKE YOU", "OFFICIAL LYRICS"),
        ("Stay_Right_Where_You_Are_A", "12_Stay_Right_Where_You_Are_Thumb.jpg", "TRACK 12 · FINALE", "STAY RIGHT", "WHERE YOU ARE", "OFFICIAL LYRICS"),
    ]
    made = 0
    for still_slug, out_name, kick, l1, l2, pill in specs:
        src = os.path.join(STILLS, still_slug + ".png")
        if not os.path.exists(src):
            print("WAITING FOR STILL:", src)
            continue
        dst = os.path.join(OUT_DIR, out_name)
        make_thumbnail(src, dst, seal, kick, l1, l2, pill)
        if out_name.startswith("After_Nine_NonStop"):
            Image.open(dst).save(os.path.join(EXP_DIR, out_name), "JPEG", quality=95)
        made += 1
    print("\nDONE: %d / 13 Studio Thumbnails built in %s" % (made, OUT_DIR))

if __name__ == "__main__":
    main()
