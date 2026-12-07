#!/usr/bin/env python3
"""Procedural renderer for 'Astral Age' — an 80s New Age space-magic fantasy pilot.

Everything is drawn from scratch with PIL/numpy: layered nebula gradients,
starfields, chrome geometry, glowing sigils and a hooded-traveller silhouette
built from primitives. No borrowed footage, art, music or models.

Output: 45 s vertical video, 720x1280, 24 fps, H.264 + AAC (audio.wav muxed).
Frames are piped as rawvideo into ffmpeg.

Story arc (5 shots x 9 s):
  1. The Traveller Appears — hooded traveller under a ringed chrome planet.
  2. Crystal Crossing — traveller walks a neon crystal field.
  3. The Sigil Ignites — close-up, traveller raises a hand, a sigil flares.
  4. The Chrome Gate — traveller small before a giant glowing portal ring.
  5. Remembered by the Stars — traveller lifts a crystal orb; title closes.
"""
import math
import random
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 720, 1280
FPS = 24
DUR = 45
NFRAMES = FPS * DUR
SHOT_LEN = 9.0

FONT_BIG = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


# ---------------------------------------------------------------- helpers
def vgrad(w, h, stops):
    """Vertical gradient. stops: list of (pos 0..1, (r,g,b))."""
    ys = np.linspace(0, 1, h)
    arr = np.zeros((h, w, 3), dtype=np.float32)
    for c in range(3):
        xp = [s[0] for s in stops]
        fp = [s[1][c] for s in stops]
        arr[:, :, c] = np.interp(ys, xp, fp)[:, None]
    return Image.fromarray(arr.astype(np.uint8), "RGB")


def nebula(w, h, seed, palette, scale=0.08, blur=30):
    """Soft coloured cloud layer from low-res noise, colourised by palette."""
    rng = np.random.default_rng(seed)
    sw, sh = max(8, int(w * scale)), max(8, int(h * scale))
    n = rng.random((sh, sw)).astype(np.float32)
    # a couple of octaves for structure
    n2 = rng.random((max(4, sh // 2), max(4, sw // 2))).astype(np.float32)
    img = Image.fromarray((n * 255).astype(np.uint8)).resize((sw, sh))
    img = img.filter(ImageFilter.GaussianBlur(blur * scale * 4))
    big = np.asarray(img).astype(np.float32) / 255.0
    big = np.clip(big * 0.85 + 0.15 * np.asarray(
        Image.fromarray((n2 * 255).astype(np.uint8)).resize((sw, sh))
    ).astype(np.float32) / 255.0, 0, 1)
    xp = [p[0] for p in palette]
    out = np.zeros((sh, sw, 3), dtype=np.float32)
    for c in range(3):
        out[:, :, c] = np.interp(big, xp, [p[1][c] for p in palette])
    im = Image.fromarray(out.astype(np.uint8), "RGB").resize((w, h), Image.BILINEAR)
    im = im.filter(ImageFilter.GaussianBlur(6))
    return im.convert("RGBA")


def screen(base, layer, alpha=1.0):
    """Screen-blend an RGBA layer onto an RGB base."""
    if alpha < 1.0:
        layer = layer.copy()
        a = layer.split()[3].point(lambda v: int(v * alpha))
        layer.putalpha(a)
    return Image.alpha_composite(base.convert("RGBA"), layer).convert("RGB")


def make_stars(seed, n, w=W, h=H):
    rng = random.Random(seed)
    stars = []
    for _ in range(n):
        x = rng.uniform(0, w)
        y = rng.uniform(0, h)
        r = rng.choice([1, 1, 1, 2, 2, 3])
        col = rng.choice([(255, 255, 255), (180, 230, 255), (255, 220, 170),
                          (200, 180, 255), (255, 255, 255)])
        b = rng.uniform(0.35, 1.0)
        ph = rng.uniform(0, 6.28)
        sp = rng.uniform(0.5, 2.0)
        stars.append((x, y, r, col, b, ph, sp))
    return stars


def draw_stars(img, stars, t, twinkle_idx=None):
    d = ImageDraw.Draw(img, "RGBA")
    for i, (x, y, r, col, b, ph, sp) in enumerate(stars):
        a = b
        if twinkle_idx is not None and i in twinkle_idx:
            a = b * (0.55 + 0.45 * math.sin(t * sp * 2.0 + ph))
        d.ellipse([x - r, y - r, x + r, y + r], fill=col + (int(255 * a),))
    return img


def glow_text(base, text, font, cx, y, fill, glow_col, glow_r=10, tracking=6):
    """Letterspaced glowing title, centred at cx."""
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    widths = [d.textlength(ch, font=font) for ch in text]
    total = sum(widths) + tracking * (len(text) - 1)
    x = cx - total / 2
    for ch, wd in zip(text, widths):
        d.text((x, y), ch, font=font, fill=fill)
        x += wd + tracking
    glow = layer.filter(ImageFilter.GaussianBlur(glow_r))
    tint = Image.new("RGBA", base.size, glow_col + (0,))
    glow_rgb = Image.composite(tint, Image.new("RGBA", base.size, (0, 0, 0, 0)),
                               glow.split()[3])
    out = Image.alpha_composite(base.convert("RGBA"), glow_rgb)
    out = Image.alpha_composite(out, layer)
    return out.convert("RGB")


def chrome_ball(size, seed, hue=(200, 220, 255)):
    """A chrome sphere: metallic horizontal bands + radial shading."""
    rng = np.random.default_rng(seed)
    s = size
    yy, xx = np.mgrid[0:s, 0:s]
    cx = cy = s / 2
    r = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / (s / 2)
    ang = np.arctan2(yy - cy, xx - cx)
    # bands fade to smooth near the centre, where the angle is undefined
    bands = 0.5 + 0.5 * np.sin(yy * 0.16 + 2.0 * np.sin(ang * 2)) * np.clip(r * 2.0, 0, 1)
    shade = np.clip(1.0 - r * r, 0, 1) ** 0.7
    light = np.clip(0.55 + 0.45 * np.cos(ang - 0.7), 0, 1)
    base = np.zeros((s, s, 3), dtype=np.float32)
    for c in range(3):
        base[:, :, c] = (60 + 195 * (0.62 + 0.38 * bands) * light) * shade
    # soft highlight, upper left
    hl = np.exp(-(((xx - s * 0.32) ** 2 + (yy - s * 0.30) ** 2) / (2 * (s * 0.22) ** 2)))
    base += (hl * 90)[:, :, None]
    # tint toward hue
    tint = np.array(hue, dtype=np.float32) / 255.0
    base *= (0.55 + 0.45 * tint)[None, None, :]
    alpha = (r <= 1.0).astype(np.uint8) * 255
    edge = np.clip((1.0 - r) * 14, 0, 1)
    alpha = (alpha * edge).astype(np.uint8)
    im = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
    im.putalpha(Image.fromarray(alpha, "L"))
    return im


def ring_layer(size, color, width, seed=0):
    """A glowing elliptical ring (drawn as a circle, caller may squash)."""
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    m = width
    d.ellipse([m, m, size - m, size - m], outline=color + (255,), width=width)
    d.ellipse([m + 6, m + 6, size - m - 6, size - m - 6],
              outline=(255, 255, 255, 140), width=2)
    return im


def draw_sigil(d, cx, cy, r, t, col=(120, 240, 255), col2=(255, 210, 120)):
    """Concentric rings, spokes and rune dots — the spell circle."""
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=col + (230,), width=4)
    d.ellipse([cx - r * 0.72, cy - r * 0.72, cx + r * 0.72, cy + r * 0.72],
              outline=col2 + (200,), width=3)
    d.ellipse([cx - r * 0.3, cy - r * 0.3, cx + r * 0.3, cy + r * 0.3],
              outline=col + (180,), width=2)
    for k in range(8):
        a = k * math.pi / 4 + t * 0.25
        x1 = cx + math.cos(a) * r * 0.72
        y1 = cy + math.sin(a) * r * 0.72
        x2 = cx + math.cos(a) * r
        y2 = cy + math.sin(a) * r
        d.line([x1, y1, x2, y2], fill=col + (200,), width=3)
        d.ellipse([x2 - 5, y2 - 5, x2 + 5, y2 + 5], fill=col2 + (230,))
    # inner triangle glyph, slowly rotating
    a0 = -math.pi / 2 + t * 0.4
    pts = []
    for k in range(3):
        a = a0 + k * 2 * math.pi / 3
        pts.append((cx + math.cos(a) * r * 0.3, cy + math.sin(a) * r * 0.3))
    d.polygon(pts, outline=col2 + (230,))
    d.ellipse([cx - 6, cy - 6, cx + 6, cy + 6], fill=(255, 255, 255, 240))


# ------------------------------------------------------- the traveller
def draw_traveller(base, cx, feet_y, h, t, pose="staff", rim=(120, 235, 255)):
    """Hooded traveller silhouette from primitives, on an RGBA overlay."""
    ov = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    bob = math.sin(t * 1.6) * h * 0.008
    feet_y = feet_y + bob
    w = h * 0.42
    shoulder_y = feet_y - h * 0.82
    head_y = feet_y - h * 0.875
    hr = h * 0.088
    cloak = (18, 12, 46, 255)
    cloak_light = (52, 38, 110, 255)
    hem_wave = math.sin(t * 1.2) * h * 0.012
    # cloak: shoulders flaring to a wavy hem
    pts = [
        (cx - w * 0.34, shoulder_y),
        (cx + w * 0.34, shoulder_y),
        (cx + w * 0.52, feet_y - h * 0.10),
        (cx + w * 0.44, feet_y - hem_wave),
        (cx + w * 0.18, feet_y + hem_wave * 0.5),
        (cx, feet_y - h * 0.02),
        (cx - w * 0.18, feet_y + hem_wave * 0.5),
        (cx - w * 0.44, feet_y - hem_wave),
        (cx - w * 0.52, feet_y - h * 0.10),
    ]
    d.polygon(pts, fill=cloak)
    # collar bridging hood to shoulders so the head never floats
    d.polygon([(cx - hr * 0.95, head_y + hr * 0.35), (cx + hr * 0.95, head_y + hr * 0.35),
               (cx + w * 0.36, shoulder_y + 8), (cx - w * 0.36, shoulder_y + 8)],
              fill=cloak)
    # inner shading panel (narrow, tapered)
    d.polygon([(cx - w * 0.10, shoulder_y + 4), (cx + w * 0.13, shoulder_y + 4),
               (cx + w * 0.20, feet_y - h * 0.12), (cx - w * 0.02, feet_y - h * 0.12)],
              fill=cloak_light)
    # hood: circle + wide pointed tip
    d.ellipse([cx - hr, head_y - hr, cx + hr, head_y + hr], fill=cloak)
    d.polygon([(cx - hr * 0.95, head_y - hr * 0.30), (cx + hr * 0.95, head_y - hr * 0.30),
               (cx + hr * 0.15, head_y - hr * 1.55)], fill=cloak)
    # face shadow
    d.ellipse([cx - hr * 0.62, head_y - hr * 0.42, cx + hr * 0.62, head_y + hr * 0.62],
              fill=(5, 3, 16, 255))
    # glowing eyes
    ey = head_y + hr * 0.05
    ex = hr * 0.26
    for sgn in (-1, 1):
        exx = cx + sgn * ex
        d.ellipse([exx - 4, ey - 4, exx + 4, ey + 4], fill=(190, 250, 255, 255))
        d.ellipse([exx - 9, ey - 9, exx + 9, ey + 9],
                  outline=(120, 235, 255, 120), width=2)
    # rim light along the cloak edges
    d.line([(cx - w * 0.34, shoulder_y), (cx - w * 0.52, feet_y - h * 0.10)],
           fill=rim + (210,), width=4)
    d.line([(cx + w * 0.34, shoulder_y), (cx + w * 0.52, feet_y - h * 0.10)],
           fill=(255, 120, 200, 170), width=3)
    d.arc([cx - hr, head_y - hr, cx + hr, head_y + hr], 180, 330,
          fill=rim + (200,), width=3)

    hand_y = shoulder_y + h * 0.16
    if pose == "staff":
        sx = cx + w * 0.50
        d.line([sx, feet_y - h * 0.05, sx + w * 0.08, shoulder_y - h * 0.22],
               fill=(170, 140, 105, 255), width=8)
        ox, oy = sx + w * 0.08, shoulder_y - h * 0.22
        pulse = 0.75 + 0.25 * math.sin(t * 2.2)
        for rr, al in ((34, 60), (22, 110), (13, 220)):
            d.ellipse([ox - rr * pulse, oy - rr * pulse, ox + rr * pulse, oy + rr * pulse],
                      fill=(140, 240, 255, int(al * pulse)))
        d.ellipse([ox - 9, oy - 9, ox + 9, oy + 9], fill=(230, 250, 255, 255))
    elif pose == "raised":
        # one arm up toward the sigil
        d.line([cx + w * 0.2, hand_y, cx + w * 0.55, shoulder_y - h * 0.30],
               fill=cloak, width=int(h * 0.045))
        hx, hy = cx + w * 0.55, shoulder_y - h * 0.30
        d.ellipse([hx - 8, hy - 8, hx + 8, hy + 8], fill=cloak_light)
    elif pose == "orb":
        # both hands cradling a glowing crystal at chest height
        ox, oy = cx, shoulder_y + h * 0.22
        pulse = 0.8 + 0.2 * math.sin(t * 1.8)
        for rr, al in ((46, 50), (30, 100), (18, 200)):
            d.ellipse([ox - rr * pulse, oy - rr * pulse, ox + rr * pulse, oy + rr * pulse],
                      fill=(150, 230, 255, int(al)))
        cr = h * 0.075
        d.polygon([(ox, oy - cr), (ox + cr * 0.7, oy), (ox, oy + cr),
                   (ox - cr * 0.7, oy)], fill=(200, 245, 255, 255),
                  outline=(255, 255, 255, 255))
        d.line([cx - w * 0.30, hand_y + h * 0.06, ox - cr * 0.5, oy + cr * 0.2],
               fill=cloak, width=int(h * 0.04))
        d.line([cx + w * 0.30, hand_y + h * 0.06, ox + cr * 0.5, oy + cr * 0.2],
               fill=cloak, width=int(h * 0.04))
    return ov


# ------------------------------------------------------- shot bases
def ground_glow(img, y, color, alpha=90, rx=340, ry=60):
    ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.ellipse([W // 2 - rx, y - ry, W // 2 + rx, y + ry], fill=color + (alpha,))
    ov = ov.filter(ImageFilter.GaussianBlur(30))
    return Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")


def shot1_base():
    sky = vgrad(W, H, [(0.0, (8, 6, 40)), (0.45, (38, 16, 88)),
                       (0.75, (96, 32, 110)), (1.0, (12, 8, 44))])
    img = sky
    img = screen(img, nebula(W, H, 11, [(0.0, (10, 8, 40)), (0.5, (120, 60, 160)),
                                        (1.0, (255, 120, 180))], blur=22), 0.85)
    img = screen(img, nebula(W, H, 23, [(0.0, (8, 10, 40)), (0.55, (40, 120, 170)),
                                        (1.0, (140, 240, 255))], blur=26), 0.7)
    stars = make_stars(7, 260)
    img = draw_stars(img, stars, 0)
    # ringed chrome planet, upper right
    planet = chrome_ball(400, 3, hue=(210, 225, 255))
    img.paste(planet, (380, 110), planet)
    ring = ring_layer(560, (190, 230, 255), 10)
    ring = ring.rotate(-24, resample=Image.BICUBIC, expand=False)
    ring = ring.resize((620, 290))
    img.paste(ring, (300, 210), ring)
    # ground glow
    img = ground_glow(img, 1180, (150, 90, 220), 110)
    return img, stars


def shot2_base():
    sky = vgrad(W, H, [(0.0, (10, 8, 46)), (0.5, (60, 20, 110)),
                       (0.8, (150, 50, 130)), (1.0, (16, 10, 50))])
    img = sky
    img = screen(img, nebula(W, H, 41, [(0.0, (12, 8, 44)), (0.5, (170, 70, 150)),
                                        (1.0, (255, 140, 120))], blur=24), 0.8)
    stars = make_stars(17, 220)
    img = draw_stars(img, stars, 0)
    d = ImageDraw.Draw(img, "RGBA")
    # chrome crystal field
    rng = random.Random(5)
    crystals = []
    for x0, cw, chh, col in [(40, 150, 620, (120, 220, 255)), (170, 110, 480, (255, 140, 210)),
                             (300, 170, 700, (150, 240, 255)), (470, 120, 540, (200, 160, 255)),
                             (580, 150, 660, (255, 120, 180))]:
        top = 1180 - chh
        crystals.append((x0, cw, top))
        d.polygon([(x0, 1180), (x0 + cw / 2, top), (x0 + cw, 1180)],
                  fill=(24, 18, 60, 255))
        d.polygon([(x0, 1180), (x0 + cw / 2, top), (x0 + cw * 0.62, 1180)],
                  fill=col + (255,))
        d.polygon([(x0 + cw * 0.62, 1180), (x0 + cw / 2, top), (x0 + cw, 1180)],
                  fill=(60, 40, 120, 255))
        d.line([(x0 + cw / 2, top), (x0 + cw * 0.62, 1180)],
               fill=(255, 255, 255, 200), width=3)
        d.line([(x0, 1180), (x0 + cw / 2, top)], fill=(255, 255, 255, 90), width=2)
    img = ground_glow(img, 1180, (120, 80, 220), 100)
    return img, stars


def shot3_base():
    sky = vgrad(W, H, [(0.0, (16, 10, 50)), (0.5, (80, 30, 110)),
                       (0.8, (170, 80, 90)), (1.0, (20, 10, 44))])
    img = sky
    img = screen(img, nebula(W, H, 71, [(0.0, (14, 10, 48)), (0.5, (200, 110, 60)),
                                        (1.0, (255, 200, 120))], blur=26), 0.85)
    img = screen(img, nebula(W, H, 73, [(0.0, (10, 10, 44)), (0.6, (80, 60, 180)),
                                        (1.0, (160, 220, 255))], blur=30), 0.6)
    stars = make_stars(27, 200)
    img = draw_stars(img, stars, 0)
    return img, stars


def shot4_base():
    sky = vgrad(W, H, [(0.0, (6, 8, 42)), (0.45, (30, 20, 90)),
                       (0.75, (110, 40, 120)), (1.0, (10, 8, 40))])
    img = sky
    img = screen(img, nebula(W, H, 91, [(0.0, (8, 8, 42)), (0.5, (90, 60, 170)),
                                        (1.0, (255, 130, 190))], blur=22), 0.9)
    img = screen(img, nebula(W, H, 97, [(0.0, (8, 12, 44)), (0.55, (50, 140, 190)),
                                        (1.0, (170, 250, 255))], blur=28), 0.7)
    stars = make_stars(37, 280)
    img = draw_stars(img, stars, 0)
    # giant portal ring, centre
    ring = ring_layer(900, (255, 200, 110), 26)
    glow = ring.filter(ImageFilter.GaussianBlur(24))
    img.paste(glow, (-90, 300), glow)
    img.paste(ring, (-90, 300), ring)
    # swirling light inside the ring
    swirl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(swirl)
    for k in range(60):
        a = k * 0.55
        rr = 30 + k * 4.6
        x = 360 + math.cos(a) * rr
        y = 750 + math.sin(a) * rr * 0.95
        c = (255, 210, 130) if k % 3 else (150, 230, 255)
        d.ellipse([x - 5, y - 5, x + 5, y + 5], fill=c + (200,))
    swirl = swirl.filter(ImageFilter.GaussianBlur(3))
    img = Image.alpha_composite(img.convert("RGBA"), swirl).convert("RGB")
    img = ground_glow(img, 1190, (200, 140, 90), 90)
    return img, stars


def shot5_base():
    sky = vgrad(W, H, [(0.0, (8, 8, 44)), (0.45, (44, 20, 96)),
                       (0.75, (120, 44, 120)), (1.0, (12, 10, 46))])
    img = sky
    img = screen(img, nebula(W, H, 111, [(0.0, (10, 8, 44)), (0.5, (140, 70, 170)),
                                         (1.0, (255, 150, 190))], blur=22), 0.85)
    img = screen(img, nebula(W, H, 113, [(0.0, (8, 10, 44)), (0.6, (60, 130, 180)),
                                         (1.0, (180, 250, 255))], blur=28), 0.65)
    stars = make_stars(47, 300)
    img = draw_stars(img, stars, 0)
    # constellation arc above the traveller
    d = ImageDraw.Draw(img, "RGBA")
    pts = []
    for k in range(7):
        a = math.pi * (0.15 + 0.7 * k / 6)
        pts.append((360 + math.cos(a) * 300, 330 - math.sin(a) * 190))
    d.line(pts, fill=(180, 230, 255, 130), width=2)
    for (x, y) in pts:
        d.ellipse([x - 6, y - 6, x + 6, y + 6], fill=(220, 245, 255, 230))
    img = ground_glow(img, 1180, (160, 100, 230), 110)
    return img, stars


BASES = [shot1_base, shot2_base, shot3_base, shot4_base, shot5_base]


# ------------------------------------------------------- per-frame render
def render_frame(base_img, stars, shot, u, t):
    img = base_img.copy()
    tw = set(range(0, len(stars), 11))
    img = draw_stars(img, stars, t, twinkle_idx=tw)

    if shot == 0:
        # traveller large, centre, staff with glowing orb
        ov = draw_traveller(img, 360, 1150, 640, t, pose="staff")
        img = Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")
        # ground sigil ring, seen in perspective (squashed ellipse)
        sg = Image.new("RGBA", img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(sg)
        draw_sigil(d, 360, 1150, 190, t)
        sg = sg.resize((W, int(H * 0.45)), Image.BILINEAR)
        sg = sg.crop((0, int(1150 * 0.45) - 130, W, int(1150 * 0.45) + 130))
        sg_full = Image.new("RGBA", img.size, (0, 0, 0, 0))
        sg_full.paste(sg, (0, 1150 - 130))
        sg_blur = sg_full.filter(ImageFilter.GaussianBlur(10))
        img = Image.alpha_composite(img.convert("RGBA"), sg_blur).convert("RGB")
        img = Image.alpha_composite(img.convert("RGBA"), sg_full).convert("RGB")
        font = ImageFont.truetype(FONT_BIG, 66)
        img = glow_text(img, "ASTRAL AGE", font, 360, 84, (235, 245, 255, 255),
                        (120, 220, 255), glow_r=12, tracking=10)
        font2 = ImageFont.truetype(FONT_BIG, 26)
        img = glow_text(img, "EPISODE ONE", font2, 360, 168, (200, 220, 255, 220),
                        (255, 160, 220), glow_r=8, tracking=8)
    elif shot == 1:
        # traveller mid-frame, walking through crystals; slow pan via offset
        cx = 360 + int(40 * math.sin(u * math.pi))
        ov = draw_traveller(img, cx, 1160, 560, t, pose="staff")
        img = Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")
        # floating sigil shards
        sg = Image.new("RGBA", img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(sg)
        for k in range(5):
            x = 120 + k * 120 + int(14 * math.sin(t * 1.1 + k))
            y = 300 + int(26 * math.sin(t * 0.9 + k * 1.7))
            r = 16 + 6 * math.sin(t + k)
            d.ellipse([x - r, y - r, x + r, y + r],
                      outline=(150, 240, 255, 220), width=3)
            d.ellipse([x - 3, y - 3, x + 3, y + 3], fill=(255, 255, 255, 240))
        img = Image.alpha_composite(img.convert("RGBA"),
                                    sg.filter(ImageFilter.GaussianBlur(2))).convert("RGB")
    elif shot == 2:
        # close-up: traveller large, raised hand, big sigil flaring at the hand
        ov = draw_traveller(img, 360, 1260, 780, t, pose="raised")
        img = Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")
        # raised hand sits at ~(540, 386) for this size/pose — sigil flares there
        sx, sy = 545, 380
        pulse = 1.0 + 0.10 * math.sin(t * 2.0)
        sg = Image.new("RGBA", img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(sg)
        draw_sigil(d, sx, sy, int(150 * pulse), t,
                   col=(255, 210, 120), col2=(140, 240, 255))
        img = Image.alpha_composite(img.convert("RGBA"),
                                    sg.filter(ImageFilter.GaussianBlur(12))).convert("RGB")
        img = Image.alpha_composite(img.convert("RGBA"), sg).convert("RGB")
        # light rays from the sigil
        rays = Image.new("RGBA", img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(rays)
        for k in range(12):
            a = k * math.pi / 6 + t * 0.15
            x2 = sx + math.cos(a) * 420
            y2 = sy + math.sin(a) * 420
            d.line([sx, sy, x2, y2], fill=(255, 220, 150, 26), width=10)
        img = Image.alpha_composite(img.convert("RGBA"), rays).convert("RGB")
    elif shot == 3:
        # wide: traveller tiny before the portal
        ov = draw_traveller(img, 360, 1170, 300, t, pose="staff")
        img = Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")
        # shooting star
        sx = 620 - u * 260
        sy = 180 + u * 130
        d = ImageDraw.Draw(img, "RGBA")
        d.line([sx, sy, sx + 70, sy - 34], fill=(255, 255, 255, 220), width=3)
        d.ellipse([sx - 5, sy - 5, sx + 5, sy + 5], fill=(255, 255, 255, 255))
    else:
        # finale: traveller lifts the crystal orb, constellation above
        ov = draw_traveller(img, 360, 1150, 640, t, pose="orb")
        img = Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")
        font2 = ImageFont.truetype(FONT_BIG, 26)
        img = glow_text(img, "ASTRAL AGE", font2, 360, 1180,
                        (220, 235, 255, 235), (140, 220, 255), glow_r=8, tracking=8)
    return img


def zoom(img, u):
    """Slow push-in: 1.00 -> 1.07 with a slight drift."""
    z = 1.0 + 0.07 * u
    nw, nh = int(W * z), int(H * z)
    big = img.resize((nw, nh), Image.BILINEAR)
    dx = int(10 * math.sin(u * math.pi))
    dy = int(8 * u)
    return big.crop((dx + (nw - W) // 2, dy + (nh - H) // 2,
                     dx + (nw - W) // 2 + W, dy + (nh - H) // 2 + H))


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "video.mp4"
    audio = sys.argv[2] if len(sys.argv) > 2 else None
    start = int(sys.argv[3]) if len(sys.argv) > 3 else 0
    end = int(sys.argv[4]) if len(sys.argv) > 4 else NFRAMES

    bases = []
    for fn in BASES:
        bases.append(fn())
        print("base ready", fn.__name__, flush=True)

    cmd = ["ffmpeg", "-v", "error", "-y",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-"]
    if audio:
        cmd += ["-i", audio]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
            "-preset", "medium", "-r", str(FPS)]
    if audio:
        cmd += ["-c:a", "aac", "-b:a", "128k", "-shortest"]
    cmd += [out]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for i in range(start, end):
            t = i / FPS
            shot = min(4, int(t // SHOT_LEN))
            u = (t - shot * SHOT_LEN) / SHOT_LEN
            base_img, stars = bases[shot]
            img = render_frame(base_img, stars, shot, u, t)
            img = zoom(img, u)
            proc.stdin.write(img.tobytes())
            if i % 120 == 0:
                print(f"frame {i}/{NFRAMES} t={t:.1f}s shot={shot}", flush=True)
    finally:
        proc.stdin.close()
        proc.wait()
    if proc.returncode != 0:
        raise SystemExit(f"ffmpeg failed rc={proc.returncode}")
    print("wrote", out)


if __name__ == "__main__":
    main()
