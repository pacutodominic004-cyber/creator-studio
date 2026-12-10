import math, random, sys
from PIL import Image, ImageChops, ImageDraw, ImageFilter

W, H, FRAMES = 960, 540, 121  # 5.042s @ 24fps = 8 beats at 95 BPM
random.seed(95)

# Calm Pacific Ocean bay mask (bounded above parapet wall & left of highway)
sea_mask = Image.new("L", (W, H), 0)
sd = ImageDraw.Draw(sea_mask)
sd.polygon([
    (10, 272), (465, 272), (568, 294), (602, 314),
    (560, 336), (350, 346), (255, 360), (10, 382)
], fill=255)
sea_mask = sea_mask.filter(ImageFilter.GaussianBlur(2.0))

# Winding distant coastal highway mask (keeps stone wall & cliff crisp)
hwy_mask = Image.new("L", (W, H), 0)
hd = ImageDraw.Draw(hwy_mask)
hd.polygon([
    (574, 276), (605, 286), (636, 304), (654, 324),
    (646, 340), (618, 355), (582, 358), (586, 344),
    (618, 334), (626, 322), (608, 304), (576, 286)
], fill=255)
hwy_mask = hwy_mask.filter(ImageFilter.GaussianBlur(1.5))

# Highway center splines for oncoming gold headlights & retreating ruby taillights
GOLD_LANE = [(584, 282), (606, 296), (626, 312), (635, 325), (627, 338), (602, 351)]
RUBY_LANE = [(616, 352), (639, 337), (644, 323), (631, 309), (610, 294), (588, 281)]

# Wall & pillar lanterns (Left = Call, Right = Answer)
lights_l = [
    (91, 429, 26, 95, (255, 206, 122)), (112, 478, 56, 54, (255, 192, 102)),
    (317, 396, 24, 110, (255, 208, 126)), (315, 434, 48, 48, (255, 190, 98)),
    (468, 378, 24, 96, (255, 206, 122)), (488, 418, 54, 52, (255, 192, 102)),
]
lights_r = [
    (717, 360, 22, 94, (255, 206, 122)), (726, 392, 46, 48, (255, 192, 102)),
    (820, 352, 22, 102, (255, 208, 126)), (822, 376, 40, 44, (255, 190, 98)),
    (920, 348, 22, 88, (255, 204, 118)), (922, 372, 40, 44, (255, 188, 96)),
]

# Distant coastal hillside villa twinkles
hills = [
    (542, 272, 2.2, 1), (566, 276, 2.4, 2), (590, 273, 2.0, 1),
    (668, 270, 2.2, 2), (712, 268, 2.0, 1), (824, 272, 4.5, 2),
]

# Ocean shimmer streaks & soft twilight breeze dust glints
shimmer = [
    (random.uniform(35, 540), random.uniform(278, 352), random.uniform(16, 46),
     random.uniform(0, math.tau), random.choice([1, 2]), random.randint(42, 88))
    for _ in range(44)
]
motes = [
    (random.uniform(65, 895), random.uniform(315, 485), random.uniform(8, 18),
     random.uniform(4, 10), random.uniform(0, math.tau), random.uniform(0.8, 1.5),
     random.choice([1, 2]))
    for _ in range(20)
]

def sample_curve(pts, u):
    u = max(0.0, min(0.9999, u)) * (len(pts) - 1)
    i = int(u)
    f = u - i
    x0, y0 = pts[i]
    x1, y1 = pts[i + 1]
    return x0 + (x1 - x0) * f, y0 + (y1 - y0) * f

out = sys.stdout.buffer
for f in range(FRAMES):
    t = f / FRAMES
    lg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    se = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    hw = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    mt = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    lgd, sed, hwd, mtd = (ImageDraw.Draw(im) for im in (lg, se, hw, mt))

    # Gentle 95 BPM pocket pulse (8 beats/loop) + alternating L/R lantern breathing
    beat = (0.5 + 0.5 * math.sin(math.tau * t * 8 - math.pi / 2)) ** 2.4
    lv_l = 0.56 + 0.24 * (0.5 + 0.5 * math.sin(math.tau * t * 2)) + 0.16 * beat
    lv_r = 0.56 + 0.24 * (0.5 + 0.5 * math.sin(math.tau * t * 2 + math.pi)) + 0.16 * beat

    for grp, lv in ((lights_l, lv_l), (lights_r, lv_r)):
        for x, y, r, ma, col in grp:
            for sc, af in ((1.35, 0.35), (0.82, 0.65), (0.42, 1.0)):
                rr, a = r * sc, int(ma * lv * af)
                lgd.ellipse([x - rr, y - rr, x + rr, y + rr], fill=(*col, a))

    # Soft peach-amber sunset horizon breath (left of centered sky text)
    hg = int(26 + 14 * (0.5 + 0.5 * math.sin(math.tau * t)))
    lgd.ellipse([20, 175, 340, 305], fill=(255, 198, 138, hg))

    # Distant coastal hillside villa lights breathing gently
    for hx, hy, hr, cyc in hills:
        a = int(85 * (0.45 + 0.55 * (0.5 + 0.5 * math.sin(math.tau * t * cyc + hx))))
        mtd.ellipse([hx - hr, hy - hr, hx + hr, hy + hr], fill=(255, 220, 152, a))

    # Calm Pacific Ocean twilight shimmer
    for sx, sy, ln, ph, cyc, ma in shimmer:
        lv = 0.25 + 0.75 * (0.5 + 0.5 * math.sin(math.tau * t * cyc + ph))
        dx = math.sin(math.tau * t + ph) * 6.0
        a = int(ma * lv)
        col = (255, 212, 166, a) if sx < 320 else (232, 206, 224, a)
        sed.line([(sx + dx - ln * 0.5, sy), (sx + dx + ln * 0.5, sy)], fill=col, width=1)

    # Smooth gliding coastal highway traffic bokeh trails (gold oncoming, ruby retreating)
    for k in range(7):
        u = (t + k / 7.0) % 1.0
        gx, gy = sample_curve(GOLD_LANE, u)
        gx2, gy2 = sample_curve(GOLD_LANE, max(0.0, u - 0.045))
        a = int(175 * math.sin(math.pi * u))
        r = 1.6 + 2.2 * u
        hwd.line([(gx2, gy2), (gx, gy)], fill=(255, 216, 136, int(a * 0.65)), width=2)
        hwd.ellipse([gx - r, gy - r, gx + r, gy + r], fill=(255, 236, 178, a))

        u2 = (t + (k + 0.5) / 7.0) % 1.0
        rx, ry = sample_curve(RUBY_LANE, u2)
        rx2, ry2 = sample_curve(RUBY_LANE, max(0.0, u2 - 0.04))
        a2 = int(155 * math.sin(math.pi * u2))
        r2 = 1.4 + 2.0 * (1.0 - u2)
        hwd.line([(rx2, ry2), (rx, ry)], fill=(255, 118, 92, int(a2 * 0.6)), width=2)
        hwd.ellipse([rx - r2, ry - r2, rx + r2, ry + r2], fill=(255, 148, 112, a2))

    # Subtle coastal dusk breeze glints across lower terrace (well below lyric window)
    for x0, y0, ax, ay, ph, r, cyc in motes:
        xx = x0 + math.sin(math.tau * t + ph) * ax
        yy = y0 + math.cos(math.tau * t + ph) * ay
        a = int(78 * (0.25 + 0.75 * (0.5 + 0.5 * math.sin(math.tau * t * cyc + ph))))
        mtd.ellipse([xx - r, yy - r, xx + r, yy + r], fill=(255, 224, 168, a))

    lg = lg.filter(ImageFilter.GaussianBlur(16.0))
    se = se.filter(ImageFilter.GaussianBlur(1.2))
    hw = hw.filter(ImageFilter.GaussianBlur(1.4))
    se.putalpha(ImageChops.multiply(se.getchannel("A"), sea_mask))
    hw.putalpha(ImageChops.multiply(hw.getchannel("A"), hwy_mask))
    fx = Image.alpha_composite(Image.alpha_composite(Image.alpha_composite(se, hw), lg), mt)
    try:
        out.write(fx.tobytes())
    except BrokenPipeError:
        break
