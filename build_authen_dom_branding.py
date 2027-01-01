#!/usr/bin/env python3
"""
Builds pixel-accurate YouTube DP (Profile Picture) + Channel Banner (Cover Pic)
using your exact AFTER NINE AD Golden Vinyl Crescent seal & candlelit studio room.

Optional custom banner subtitle:
  python3 ~/studio/scripts/build_authen_dom_branding.py "LATE NIGHT SOUL · R&B · AMAPIANO" "NEW 4K ALBUM · AFTER NINE"
"""
import math, os, shutil, subprocess, sys
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

WORK    = os.path.expanduser("~/studio/tmp/branding_work")
OUT_DIR = "/sdcard/Download/Authen_Dom_Branding"
os.makedirs(WORK, exist_ok=True)
os.makedirs(OUT_DIR, exist_ok=True)

SUBTITLE_LINE = sys.argv[1] if len(sys.argv) >= 2 else "LATE NIGHT SOUL  ·  R&B  ·  AMAPIANO"
RELEASE_LINE  = sys.argv[2] if len(sys.argv) >= 3 else "NEW 4K ALBUM  ·  AFTER NINE"

LANCZOS = getattr(Image, "Resampling", Image).LANCZOS

def pull_first_available(local_candidates, remote_candidates, dest):
    for p in local_candidates:
        fp = os.path.expanduser(p)
        if os.path.isfile(fp) and os.path.getsize(fp) > 0:
            shutil.copy2(fp, dest)
            return dest
    for rem in remote_candidates:
        r = subprocess.run(["rclone", "copyto", rem, dest, "--retries", "3"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if r.returncode == 0 and os.path.isfile(dest) and os.path.getsize(dest) > 0:
            return dest
    return None

def find_seal(dest):
    found = pull_first_available(
        ["~/studio/assets/authen_dom_seal.png", "~/studio/tmp/shorts_shared/authen_dom_seal.png"],
        ["gdrive:Studio/assets/authen_dom_seal.png"],
        dest,
    )
    if found:
        return found
    # Broad Drive search fallback
    p = subprocess.run(
        ["rclone", "lsf", "--files-only", "-R", "gdrive:Studio", "--include", "*seal*.png"],
        capture_output=True, text=True
    )
    matches = [ln.strip() for ln in p.stdout.splitlines() if ln.strip().endswith(".png")]
    if matches:
        subprocess.run(["rclone", "copyto", f"gdrive:Studio/{matches[0]}", dest, "--retries", "4"], check=True)
        return dest
    raise SystemExit("Could not locate authen_dom_seal.png locally or in gdrive:Studio/.")

def extract_room_frame(dest_jpg):
    loop_mp4 = os.path.join(WORK, "room_loop.mp4")
    pulled = pull_first_available(
        [],
        [
            "gdrive:Studio/exports/After_Nine_Anim/Dance_With_Me_Real_Slow_A_Anim.mp4",
            "gdrive:Studio/exports/After_Nine_Anim/Meet_Me_After_Nine_A_Anim.mp4",
        ],
        loop_mp4,
    )
    if pulled:
        r = subprocess.run([
            "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
            "-ss", "2.0", "-i", loop_mp4, "-frames:v", "1", "-q:v", "2", dest_jpg
        ])
        if r.returncode == 0 and os.path.isfile(dest_jpg):
            return dest_jpg
    # Fallback to local thumbnail if anim loop unavailable
    return pull_first_available(
        [
            "/sdcard/Download/After_Nine_Thumbnails/After_Nine_NonStop_Thumbnail_YT.jpg",
            "~/storage/downloads/Studio_Exports/After_Nine_NonStop_Thumbnail_YT.jpg",
        ],
        ["gdrive:Studio/exports/After_Nine_Upload_Assets/After_Nine_NonStop_Thumbnail_YT.jpg"],
        dest_jpg,
    )

def make_radial_bg(w, h, inner_rgb, outer_rgb, glow_rgb=None, glow_strength=0.0):
    sw, sh = max(160, w // 6), max(120, h // 6)
    img = Image.new("RGB", (sw, sh))
    px = img.load()
    cx, cy = sw / 2.0, sh / 2.0
    max_d = math.hypot(cx, cy)
    for y in range(sh):
        dy = (y - cy) / (sh / 2.0)
        for x in range(sw):
            dx = (x - cx) / (sw / 2.0)
            d = min(1.0, math.hypot(dx, dy))
            t = d ** 1.35
            r = int(inner_rgb[0] * (1 - t) + outer_rgb[0] * t)
            g = int(inner_rgb[1] * (1 - t) + outer_rgb[1] * t)
            b = int(inner_rgb[2] * (1 - t) + outer_rgb[2] * t)
            if glow_rgb and glow_strength > 0:
                gl = max(0.0, 1.0 - (d / 0.72)) ** 2.2 * glow_strength
                r = min(255, int(r + glow_rgb[0] * gl))
                g = min(255, int(g + glow_rgb[1] * gl))
                b = min(255, int(b + glow_rgb[2] * gl))
            px[x, y] = (r, g, b)
    return img.resize((w, h), LANCZOS).convert("RGBA")

def make_vignette_overlay(w, h, edge_alpha=210, center_alpha=55):
    sw, sh = max(160, w // 8), max(120, h // 8)
    ov = Image.new("RGBA", (sw, sh))
    px = ov.load()
    for y in range(sh):
        dy = (y - sh / 2.0) / (sh / 2.0)
        for x in range(sw):
            dx = (x - sw / 2.0) / (sw / 2.0)
            d = min(1.0, math.hypot(dx, dy))
            a = int(center_alpha + (edge_alpha - center_alpha) * (d ** 1.6))
            px[x, y] = (8, 8, 11, min(255, a))
    return ov.resize((w, h), LANCZOS)

def cover_crop(img, tw, th):
    sw, sh = img.size
    scale = max(tw / sw, th / sh)
    nw, nh = int(round(sw * scale)), int(round(sh * scale))
    resized = img.resize((nw, nh), LANCZOS)
    left = (nw - tw) // 2
    top  = (nh - th) // 2
    return resized.crop((left, top, left + tw, top + th))

def place_seal_with_shadow(canvas, seal_trimmed, size_px, center_xy, shadow_offset=10, shadow_blur=18):
    w0, h0 = seal_trimmed.size
    scale = min(size_px / w0, size_px / h0)
    nw, nh = int(round(w0 * scale)), int(round(h0 * scale))
    seal_rs = seal_trimmed.resize((nw, nh), LANCZOS)

    x = int(center_xy[0] - nw / 2)
    y = int(center_xy[1] - nh / 2)

    # Soft dark drop shadow from seal alpha channel
    alpha = seal_rs.split()[3]
    sh_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    sh_mask = Image.new("RGBA", (nw, nh), (0, 0, 0, 175))
    sh_mask.putalpha(alpha.point(lambda a: int(a * 0.72)))
    sh_layer.paste(sh_mask, (x, y + shadow_offset))
    sh_layer = sh_layer.filter(ImageFilter.GaussianBlur(radius=shadow_blur))

    out = Image.alpha_composite(canvas, sh_layer)
    fg = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    fg.paste(seal_rs, (x, y), seal_rs)
    return Image.alpha_composite(out, fg)

def measure_tracked(draw, text, font, tracking):
    total_w = 0
    max_h = 0
    for i, ch in enumerate(text):
        bb = draw.textbbox((0, 0), ch, font=font)
        cw = bb[2] - bb[0]
        ch_h = bb[3] - bb[1]
        total_w += cw + (tracking if i < len(text) - 1 else 0)
        max_h = max(max_h, ch_h)
    return total_w, max_h

def draw_tracked(draw, xy, text, font, fill, tracking, shadow=True):
    x, y = xy
    for ch in text:
        if shadow:
            draw.text((x + 3, y + 4), ch, font=font, fill=(0, 0, 0, 185))
        draw.text((x, y), ch, font=font, fill=fill)
        bb = draw.textbbox((0, 0), ch, font=font)
        x += (bb[2] - bb[0]) + tracking

def main():
    print("=== [1/4] Pulling Your Exact AD Golden Vinyl Crescent Seal & Fonts ===")
    seal_path = find_seal(os.path.join(WORK, "authen_dom_seal.png"))
    font_b = pull_first_available(
        ["~/studio/tmp/shorts_shared/Montserrat-Bold.ttf", "/system/fonts/Roboto-Bold.ttf"],
        ["gdrive:Studio/assets/fonts/Montserrat-Bold.ttf"],
        os.path.join(WORK, "Montserrat-Bold.ttf"),
    ) or "/system/fonts/Roboto-Bold.ttf"
    font_r = pull_first_available(
        ["~/studio/tmp/shorts_shared/Montserrat-Regular.ttf", "/system/fonts/Roboto-Regular.ttf"],
        ["gdrive:Studio/assets/fonts/Montserrat-Regular.ttf"],
        os.path.join(WORK, "Montserrat-Regular.ttf"),
    ) or "/system/fonts/Roboto-Regular.ttf"

    # Export #1: Exact raw transparent logo
    raw_out = os.path.join(OUT_DIR, "01_Authen_Dom_Logo_Transparent.png")
    shutil.copy2(seal_path, raw_out)

    seal_img = Image.open(seal_path).convert("RGBA")
    bbox = seal_img.getbbox()
    seal_trimmed = seal_img.crop(bbox) if bbox else seal_img

    print("=== [2/4] Pulling Clean Candlelit AFTER NINE Room Frame ===")
    room_jpg = extract_room_frame(os.path.join(WORK, "room_frame.jpg"))

    print("=== [3/4] Rendering YouTube Profile Pictures (1080x1080 Safe Circle) ===")
    # Export #2: Minimalist Obsidian & Gold Studio DP (Best crispness at small mobile sizes)
    dp1 = make_radial_bg(1080, 1080, inner_rgb=(36, 26, 15), outer_rgb=(8, 8, 11), glow_rgb=(242, 198, 118), glow_strength=0.16)
    ring_ov = Image.new("RGBA", (1080, 1080), (0, 0, 0, 0))
    rd = ImageDraw.Draw(ring_ov)
    rd.ellipse([76, 76, 1004, 1004], outline=(242, 198, 118, 52), width=3)
    dp1 = Image.alpha_composite(dp1, ring_ov)
    dp1 = place_seal_with_shadow(dp1, seal_trimmed, size_px=670, center_xy=(540, 540), shadow_offset=12, shadow_blur=24)
    dp1_out = os.path.join(OUT_DIR, "02_Authen_Dom_DP_Obsidian_Gold.jpg")
    dp1.convert("RGB").save(dp1_out, "JPEG", quality=95, subsampling=0)

    # Export #3: Atmospheric Candlelit Room DP
    if room_jpg and os.path.isfile(room_jpg):
        rm = Image.open(room_jpg).convert("RGB")
        dp2 = cover_crop(rm, 1080, 1080).filter(ImageFilter.GaussianBlur(radius=6))
        dp2 = ImageEnhance.Brightness(dp2).enhance(0.46)
        dp2 = ImageEnhance.Contrast(dp2).enhance(1.12).convert("RGBA")
        dp2 = Image.alpha_composite(dp2, make_vignette_overlay(1080, 1080, edge_alpha=215, center_alpha=55))
        dp2 = place_seal_with_shadow(dp2, seal_trimmed, size_px=670, center_xy=(540, 540), shadow_offset=12, shadow_blur=24)
        dp2_out = os.path.join(OUT_DIR, "03_Authen_Dom_DP_Candlelit_Room.jpg")
        dp2.convert("RGB").save(dp2_out, "JPEG", quality=95, subsampling=0)
    else:
        dp2_out = None

    print("=== [4/4] Rendering YouTube Channel Cover / Banner (2560x1440 | 1546x423 Safe Zone) ===")
    if room_jpg and os.path.isfile(room_jpg):
        rm = Image.open(room_jpg).convert("RGB")
        bn = cover_crop(rm, 2560, 1440).filter(ImageFilter.GaussianBlur(radius=3))
        bn = ImageEnhance.Brightness(bn).enhance(0.40)
        bn = ImageEnhance.Contrast(bn).enhance(1.12).convert("RGBA")
        bn = Image.alpha_composite(bn, make_vignette_overlay(2560, 1440, edge_alpha=225, center_alpha=60))
    else:
        bn = make_radial_bg(2560, 1440, inner_rgb=(42, 30, 16), outer_rgb=(8, 8, 11), glow_rgb=(242, 198, 118), glow_strength=0.14)

    # Subtle dark obsidian horizontal cinema band behind the desktop/mobile banner strip (y=508..931)
    band = Image.new("RGBA", (2560, 1440), (0, 0, 0, 0))
    bd = ImageDraw.Draw(band)
    for y in range(440, 1000):
        dist = abs(y - 720) / 280.0
        alpha = int(max(0.0, 1.0 - dist ** 1.6) * 125)
        bd.line([(0, y), (2560, y)], fill=(8, 8, 11, alpha))
    bn = Image.alpha_composite(bn, band)

    # Auto-fit typography + AD Seal inside the exact 1546x423 mobile safe zone (x=507..2053, y=508..931)
    txt_layer = Image.new("RGBA", (2560, 1440), (0, 0, 0, 0))
    td = ImageDraw.Draw(txt_layer)

    seal_size = 228
    gap_l, div_w, gap_r = 44, 2, 46
    f_kick = ImageFont.truetype(font_r, 22)
    f_main = ImageFont.truetype(font_b, 96)
    f_sub  = ImageFont.truetype(font_r, 27)
    f_rel  = ImageFont.truetype(font_r, 22)

    kick_txt = "OFFICIAL ARTIST CHANNEL"
    main_txt = "AUTHEN DOM"

    w_kick, _ = measure_tracked(td, kick_txt, f_kick, 6)
    w_main, _ = measure_tracked(td, main_txt, f_main, 10)
    w_sub,  _ = measure_tracked(td, SUBTITLE_LINE, f_sub, 4)
    w_rel,  _ = measure_tracked(td, RELEASE_LINE, f_rel, 5)
    max_tw = max(w_kick, w_main, w_sub, w_rel)

    # Scale down slightly if a custom subtitle is extra long so it never crosses the 1546px mobile safe zone
    total_w = seal_size + gap_l + div_w + gap_r + max_tw
    if total_w > 1380:
        f_sub = ImageFont.truetype(font_r, 23)
        w_sub, _ = measure_tracked(td, SUBTITLE_LINE, f_sub, 3)
        max_tw = max(w_kick, w_main, w_sub, w_rel)
        total_w = seal_size + gap_l + div_w + gap_r + max_tw

    start_x = (2560 - total_w) // 2
    seal_cx = start_x + seal_size // 2
    div_x   = start_x + seal_size + gap_l
    text_x  = div_x + div_w + gap_r

    # Subtle gold vertical divider between AD Seal and Typography
    td.rectangle([div_x, 720 - 102, div_x + div_w, 720 + 102], fill=(242, 198, 118, 150))

    # Balanced vertical stack centered on y=720
    draw_tracked(td, (text_x, 608), kick_txt,      f_kick, (242, 198, 118, 215), tracking=6)
    draw_tracked(td, (text_x, 642), main_txt,      f_main, (246, 242, 235, 255), tracking=10)
    draw_tracked(td, (text_x, 756), SUBTITLE_LINE, f_sub,  (242, 198, 118, 245), tracking=4)
    draw_tracked(td, (text_x, 800), RELEASE_LINE,  f_rel,  (212, 204, 192, 215), tracking=5)

    bn = place_seal_with_shadow(bn, seal_trimmed, size_px=seal_size, center_xy=(seal_cx, 720), shadow_offset=8, shadow_blur=18)
    bn = Image.alpha_composite(bn, txt_layer)

    bn_out = os.path.join(OUT_DIR, "04_Authen_Dom_YouTube_Banner_2560x1440.jpg")
    bn.convert("RGB").save(bn_out, "JPEG", quality=94, subsampling=0)

    shutil.rmtree(WORK, ignore_errors=True)
    print("\n=== YOUTUBE BRANDING PACK READY IN: " + OUT_DIR + " ===")
    for fn in sorted(os.listdir(OUT_DIR)):
        fp = os.path.join(OUT_DIR, fn)
        if os.path.isfile(fp):
            with Image.open(fp) as im:
                print(f"  {fn:45s} | {im.size[0]:4d}x{im.size[1]:<4d} | {os.path.getsize(fp)/1024:6.1f} KB")

if __name__ == "__main__":
    main()
