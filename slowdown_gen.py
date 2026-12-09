import math, random, sys
from PIL import Image, ImageChops, ImageDraw, ImageFilter

W, H, FRAMES = 960, 540, 114  # 4.75s @ 24fps = exact 8 beats at 101 BPM
random.seed(101)

# Panoramic glass skyline mask (keeps arches, matte ceiling & velvet seating crisp)
win_mask = Image.new("L", (W, H), 0)
wd = ImageDraw.Draw(win_mask)
wd.rectangle([244, 158, 732, 388], fill=255)
wd.polygon([(140, 345), (455, 345), (455, 420), (140, 420)], fill=0)
wd.polygon([(520, 342), (760, 342), (760, 420), (520, 420)], fill=0)
win_mask = win_mask.filter(ImageFilter.GaussianBlur(1.5))

# Reflective obsidian marble floor mask (for 101 BPM liquid-gold sheen)
floor_mask = Image.new("L", (W, H), 0)
fd = ImageDraw.Draw(floor_mask)
fd.polygon([(382, 392), (722, 392), (960, 442), (960, 540), (382, 540)], fill=255)
floor_mask = floor_mask.filter(ImageFilter.GaussianBlur(2.0))

# Symmetrical golden arches & fluted column light strips (Left = Call, Right = Answer)
arches_l = [
    (48, 74, 44, 72, (255, 206, 122)),
    (96, 130, 42, 82, (255, 198, 110)),
    (111, 248, 30, 74, (255, 202, 116)),
    (198, 168, 34, 68, (255, 210, 132)),
    (223, 272, 24, 62, (255, 196, 108)),
]
arches_r = [
    (912, 74, 44, 72, (255, 206, 122)),
    (864, 130, 42, 82, (255, 198, 110)),
    (848, 248, 30, 74, (255, 202, 116)),
    (762, 168, 34, 68, (255, 210, 132)),
    (745, 272, 24, 62, (255, 196, 108)),
]

# Warm table candles & foreground cocktail glasses
candles = [
    (335, 369, 18, 118, (255, 214, 132)),
    (638, 369, 18, 118, (255, 214, 132)),
    (204, 421, 14, 72,  (255, 198, 112)),
    (245, 415, 14, 72,  (255, 198, 112)),
]

# Out-of-focus midnight skyline bokeh orbs behind the panoramic glass
bokeh = [
    (random.uniform(256, 718), random.uniform(255, 378), random.uniform(5, 15),
     random.choice([1, 2, 4]), random.uniform(0, math.tau), random.randint(46, 94),
     random.choice([(255, 208, 128), (255, 178, 124), (255, 228, 176), (238, 166, 144)]))
    for _ in range(34)
]

# Floating champagne-gold dust motes strictly below the upper ceiling lyric zone
motes = [
    (random.uniform(145, 815), random.uniform(200, 455), random.uniform(7, 16),
     random.uniform(14, 30), random.uniform(0, 1.0), random.uniform(0, math.tau),
     random.uniform(0.9, 1.8), random.choice([2, 4]))
    for _ in range(28)
]

out = sys.stdout.buffer
for f in range(FRAMES):
    t = f / FRAMES
    ar = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    bk = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    fl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    mt = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ard, bkd, fld, mtd = (ImageDraw.Draw(im) for im in (ar, bk, fl, mt))

    # 101 BPM subtle pocket pulse (8 beats/loop) + alternating L/R bar call-and-response
    beat = (0.5 + 0.5 * math.sin(math.tau * t * 8 - math.pi / 2)) ** 2.2
    call_l = 0.52 + 0.30 * (0.5 + 0.5 * math.sin(math.tau * t * 2)) + 0.18 * beat
    ans_r  = 0.52 + 0.30 * (0.5 + 0.5 * math.sin(math.tau * t * 2 + math.pi)) + 0.18 * beat

    for grp, lv in ((arches_l, call_l), (arches_r, ans_r)):
        for x, y, r, ma, col in grp:
            for sc, af in ((1.4, 0.35), (0.85, 0.65), (0.42, 1.0)):
                rr, a = r * sc, int(ma * lv * af)
                ard.ellipse([x - rr, y - rr, x + rr, y + rr], fill=(*col, a))

    # Subtle diagonal golden light shafts pouring gently from the inner arches
    beam_a = int(28 + 18 * beat)
    ard.polygon([(182, 188), (228, 198), (348, 348), (272, 348)], fill=(255, 208, 134, beam_a))
    ard.polygon([(778, 188), (732, 198), (612, 348), (688, 348)], fill=(255, 208, 134, beam_a))

    # Living table candles & cocktail glass reflections
    flk = 0.62 + 0.20 * math.sin(math.tau * t * 4 + 0.4) + 0.18 * math.sin(math.tau * t * 3 + 2.0)
    for x, y, r, ma, col in candles:
        for sc, af in ((1.35, 0.4), (0.6, 1.0)):
            rr, a = r * sc, int(ma * flk * af)
            ard.ellipse([x - rr, y - rr, x + rr, y + rr], fill=(*col, a))

    # Dreamy skyline bokeh breathing softly behind the glass
    for x, y, r, cyc, ph, ma, col in bokeh:
        lv = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(math.tau * t * cyc + ph))
        rr, a = r * (0.88 + 0.22 * lv), int(ma * lv)
        bkd.ellipse([x - rr, y - rr, x + rr, y + rr], fill=(*col, a))

    # Liquid champagne-gold reflection sweeping & pulsing on the veined marble floor
    sweep_x = 390 + (t * 580)
    fld.ellipse([sweep_x - 115, 425, sweep_x + 115, 525], fill=(255, 206, 128, int(44 + 24 * beat)))
    for fx, fy, rx, ry in ((468, 466, 68, 28), (754, 495, 58, 34), (846, 495, 62, 36)):
        a = int(52 + 34 * beat)
        fld.ellipse([fx - rx, fy - ry, fx + rx, fy + ry], fill=(255, 196, 108, a))

    # Slow rising champagne-gold alchemy dust motes
    for x0, y0, ax, rise, ph, sp, r, cyc in motes:
        p = (t + ph) % 1.0
        yy = y0 - p * rise
        xx = x0 + math.sin(math.tau * t + sp) * ax
        tw = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(math.tau * t * cyc + sp))
        a = int(118 * math.sin(math.pi * p) * tw)
        if a > 8:
            mtd.ellipse([xx - r, yy - r, xx + r, yy + r], fill=(255, 228, 174, a))

    ar = ar.filter(ImageFilter.GaussianBlur(18.0))
    bk = bk.filter(ImageFilter.GaussianBlur(7.5))
    fl = fl.filter(ImageFilter.GaussianBlur(16.0))
    bk.putalpha(ImageChops.multiply(bk.getchannel("A"), win_mask))
    fl.putalpha(ImageChops.multiply(fl.getchannel("A"), floor_mask))
    fx = Image.alpha_composite(Image.alpha_composite(Image.alpha_composite(bk, fl), ar), mt)
    try:
        out.write(fx.tobytes())
    except BrokenPipeError:
        break
