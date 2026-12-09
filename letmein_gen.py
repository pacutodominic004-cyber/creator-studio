import math, random, sys
from PIL import Image, ImageChops, ImageDraw, ImageFilter

W, H, FRAMES = 960, 540, 144
random.seed(144)

# Exterior rain mask (keeps the sheltered warm interior inside the open doorway dry)
rain_mask = Image.new("L", (W, H), 255)
rd = ImageDraw.Draw(rain_mask)
rd.polygon([(168, 192), (336, 208), (336, 366), (168, 372)], fill=0)
rain_mask = rain_mask.filter(ImageFilter.GaussianBlur(1.5))

# Rain-wet dark slate courtyard & puddles zone (for subtle splash rings & golden sheen)
puddle_mask = Image.new("L", (W, H), 0)
pd = ImageDraw.Draw(puddle_mask)
pd.polygon([(0, 410), (470, 385), (960, 392), (960, 540), (0, 540)], fill=255)
puddle_mask = puddle_mask.filter(ImageFilter.GaussianBlur(2.0))

# Warm doorway interior glow, exterior wall sconce, step reflection & courtyard spill
lights = [
    (266, 286, 46, 118, (255, 204, 118)),
    (220, 294, 42, 74,  (255, 186, 94)),
    (368, 250, 22, 125, (255, 208, 124)),
    (368, 292, 40, 68,  (255, 178, 86)),
    (304, 376, 54, 62,  (255, 184, 92)),
    (388, 444, 72, 56,  (255, 178, 88)),
    (284, 476, 56, 52,  (255, 182, 92)),
    (452, 480, 66, 46,  (255, 172, 82)),
    (356, 514, 54, 48,  (255, 186, 98)),
]

# Diagonal twilight rain streaks
rain = [
    (random.uniform(0, 960), random.uniform(0, 540), random.uniform(13, 24),
     random.choice([2, 3]), random.randint(36, 78))
    for _ in range(135)
]

# Expanding raindrop splash ripples on the wet stone courtyard
ripples = [
    (random.uniform(75, 910), random.uniform(405, 526), random.uniform(9, 20),
     random.uniform(0.0, 1.0), random.randint(58, 112))
    for _ in range(28)
]

# Subtle glowing mist motes drifting inside the warm doorway & sconce light beams
motes = [
    (random.uniform(210, 405), random.uniform(225, 395), random.uniform(6, 14),
     random.uniform(4, 10), random.uniform(0, math.tau), random.uniform(0, math.tau),
     random.uniform(0.7, 1.3), random.randint(1, 2), random.uniform(0, math.tau))
    for _ in range(18)
]

out = sys.stdout.buffer
for f in range(FRAMES):
    t = f / FRAMES
    lg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rn = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rp = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    mt = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    lgd, rnd, rpd, mtd = (ImageDraw.Draw(im) for im in (lg, rn, rp, mt))

    # Organic warm tungsten doorway & wall-sconce breathing
    flk = 0.62 + 0.22 * math.sin(math.tau * t + 0.5) + 0.16 * math.sin(math.tau * t * 2 + 2.2)
    for x, y, r, ma, col in lights:
        for sc, af in ((1.35, 0.35), (0.85, 0.65), (0.42, 1.0)):
            rr, a = r * sc, int(ma * flk * af)
            lgd.ellipse([x - rr, y - rr, x + rr, y + rr], fill=(*col, a))

    # Diagonal evening drizzle across sky, trees & courtyard
    for x0, y0, ln, cyc, al in rain:
        y = (y0 + t * cyc * 540) % 540
        x = (x0 + y * 0.06) % 960
        rnd.line([(x, y), (x + 1.4, y + ln)], fill=(192, 212, 236, al), width=1)

    # Expanding puddle splash rings across the wet slate courtyard
    for rx, ry, rmax, ph, ma in ripples:
        p = (t + ph) % 1.0
        rad = 2.0 + p * rmax
        a = int(ma * math.sin(math.pi * p) * (1.0 - 0.4 * p))
        if a > 8:
            warm = 250 <= rx <= 530
            col = (255, 216, 152, a) if warm else (188, 214, 240, a)
            rpd.ellipse([rx - rad, ry - rad * 0.34, rx + rad, ry + rad * 0.34], outline=col, width=1)

    # Faint glowing mist motes floating in the doorway & sconce light
    for x0, y0, ax, ay, px, py, r, cyc, bp in motes:
        x = x0 + math.sin(math.tau * t + px) * ax
        y = y0 + math.cos(math.tau * t + py) * ay
        a = int(92 * (0.25 + 0.75 * (0.5 + 0.5 * math.sin(math.tau * t * cyc + bp))))
        mtd.ellipse([x - r, y - r, x + r, y + r], fill=(255, 224, 166, a))

    lg = lg.filter(ImageFilter.GaussianBlur(18.0))
    rp = rp.filter(ImageFilter.GaussianBlur(0.6))
    rn.putalpha(ImageChops.multiply(rn.getchannel("A"), rain_mask))
    rp.putalpha(ImageChops.multiply(rp.getchannel("A"), puddle_mask))
    fx = Image.alpha_composite(Image.alpha_composite(Image.alpha_composite(rn, rp), lg), mt)
    try:
        out.write(fx.tobytes())
    except BrokenPipeError:
        break
