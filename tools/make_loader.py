"""Draw PAME's loading card.

Makes two things from the same drawing:

* ``assets/splash.png`` - the still card the .exe shows the moment it is
  double-clicked, while it unpacks itself (build_exe.py builds it in).
* ``src/taskmanager/web/ui/loader/`` - the card's background and the
  globe's animation (one turn, a seamless 4-second loop), shown while the
  app starts and faded away when it is ready (see taskmanager/web/splash.py).

A holographic globe in the night sky: continents drawn as a grid of glowing
dots that turn with the sphere, the far side showing faintly through the
glass, and a web of linked points floating round it. Everything is drawn here
with Pillow from the simplified outlines in world_outline.py - no images from
anywhere else - at twice the size and scaled down, so edges stay smooth.

Run it after changing the look:   python tools/make_loader.py
build_exe.py runs it by itself when the files are missing.
"""

from __future__ import annotations

import math
import random
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from world_outline import LAND

ROOT = Path(__file__).resolve().parents[1]
FONT = ROOT / "src" / "taskmanager" / "web" / "ui" / "fonts" / "BricolageGrotesque-latin.woff2"
OUT_DIR = ROOT / "src" / "taskmanager" / "web" / "ui" / "loader"
SPLASH = ROOT / "assets" / "splash.png"

W, H = 600, 420              # the card
GLOBE_BOX = 300                    # the animated square, placed on the card at GLOBE_AT
GLOBE_AT = ((W - GLOBE_BOX) // 2, 30)
FRAMES, FPS = 96, 24         # one turn of the globe: a 4-second loop
SS = 2                       # drawn at twice the size, then scaled down
MARGIN = 6                   # drawn a little larger and trimmed, so scaling leaves no edge

GLOBE_R = 94 * SS            # globe radius (in supersampled pixels)
TILT = math.radians(20)      # we look down on the northern hemisphere a little
DOT_STEP = 2.4               # degrees between the dots on the globe
TAU = math.tau

LAND_DOT, OCEAN_DOT, GLOW = (90, 222, 255), (9, 34, 64), (60, 190, 255)

_RADIAL = Image.radial_gradient("L")   # 256x256: 0 at the centre, 181 at the edges, 255 at the corners
_EDGE = _RADIAL.getpixel((0, 128))     # the value at the middle of an edge (radius 128)


# --- small helpers -----------------------------------------------------------

def paste_clipped(dest: Image.Image, src: Image.Image, x: int, y: int) -> None:
    """Paste src at (x, y), cropping whatever falls outside dest."""
    left, top = max(0, x), max(0, y)
    right, bottom = min(dest.width, x + src.width), min(dest.height, y + src.height)
    if right > left and bottom > top:
        dest.paste(src.crop((left - x, top - y, right - x, bottom - y)), (left, top))


def radial_mask(size, cx, cy, radius, power=2.0) -> Image.Image:
    """An L mask: 255 at (cx, cy) falling to 0 at `radius`, shaped by `power`."""
    mask = Image.new("L", size, 0)
    d = max(2, int(radius * 2))
    blob = _RADIAL.resize((d, d), Image.BILINEAR).point(
        lambda v: int(255 * max(0.0, 1 - v / _EDGE) ** power))
    paste_clipped(mask, blob, int(cx - radius), int(cy - radius))
    return mask


def tint(mask: Image.Image, colour, gain=1.0) -> Image.Image:
    """Coloured light shaped by a mask (black where the mask is 0)."""
    r, g, b = (min(255, int(c * gain)) for c in colour)
    return ImageChops.multiply(Image.new("RGB", mask.size, (r, g, b)), Image.merge("RGB", (mask,) * 3))


def add(base: Image.Image, light: Image.Image) -> Image.Image:
    return ImageChops.add(base, light)


def brighten(img: Image.Image, gain: float) -> Image.Image:
    return img.point(lambda v: min(255, int(v * gain)))


def font(size: int, weight: int, opsz: int) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(str(FONT), size)
    try:
        f.set_variation_by_axes([opsz, weight, 100])
    except Exception:   # a non-variable font: use it as it is
        pass
    return f


# --- the card background -------------------------------------------------------

def card_background() -> Image.Image:
    w, h = W * SS, H * SS
    cx, cy = (GLOBE_AT[0] + GLOBE_BOX / 2) * SS, (GLOBE_AT[1] + GLOBE_BOX / 2) * SS
    img = Image.new("RGB", (w, h), (6, 9, 26))
    img = add(img, tint(radial_mask((w, h), cx, cy, 420 * SS, 1.6), (20, 30, 84)))
    img = add(img, tint(radial_mask((w, h), w * 0.14, h * 0.08, 330 * SS, 2.2), (58, 34, 132)))
    img = add(img, tint(radial_mask((w, h), w * 0.88, h * 0.96, 320 * SS, 2.2), (8, 66, 78)))
    img = add(img, tint(radial_mask((w, h), w * 0.93, h * 0.04, 220 * SS, 2.4), (46, 18, 58)))

    # vignette
    corner = math.hypot(w, h) / 2
    shade = radial_mask((w, h), w / 2, h / 2, corner * 1.25, 0.9).point(lambda v: int(120 + v * 135 / 255))
    img = ImageChops.multiply(img, Image.merge("RGB", (shade,) * 3))

    # a sprinkle of faint stars
    rnd = random.Random(7)
    stars = Image.new("RGB", (w, h), 0)
    d = ImageDraw.Draw(stars)
    for _ in range(80):
        x, y = rnd.uniform(0, w), rnd.uniform(0, h)
        s = rnd.uniform(0.7, 1.6) * SS
        v = int(rnd.uniform(70, 210))
        d.ellipse((x - s, y - s, x + s, y + s), fill=(v, v, min(255, v + 25)))
    img = add(img, stars.filter(ImageFilter.GaussianBlur(0.5 * SS)))

    # the words
    over = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    title, spacing = "PAME", 7 * SS
    tf = font(34 * SS, 800, 48)
    widths = [tf.getlength(ch) for ch in title]
    x = (w - (sum(widths) + spacing * (len(title) - 1))) / 2
    for ch, cw in zip(title, widths):
        d.text((x, 356 * SS), ch, font=tf, fill=(240, 243, 255, 245), anchor="lm")
        x += cw + spacing
    sf = font(15 * SS, 500, 14)
    d.text((w / 2, 392 * SS), "Getting your tasks ready", font=sf, fill=(220, 226, 255, 150), anchor="mm")
    img = Image.alpha_composite(img.convert("RGBA"), over).convert("RGB")

    # a hairline edge so the card sits cleanly on any desktop
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, w - 1, h - 1), outline=(40, 48, 88), width=SS)
    return img


# --- the globe ------------------------------------------------------------------

def land_map() -> Image.Image:
    """Where the land is: an equirectangular mask, half a degree per pixel."""
    w, h = 720, 360
    img = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(img)
    for points in LAND.values():
        d.polygon([((lon + 180) * 2, (90 - lat) * 2) for lat, lon in points], fill=255)
    return img.filter(ImageFilter.GaussianBlur(1.2)).point(lambda v: 255 if v > 110 else 0)


def ring_mask(size, cx, cy, radius, inner, power=2.0) -> Image.Image:
    """An L mask rising from 0 at `inner` (a fraction of radius) to 255 at the rim."""
    mask = Image.new("L", size, 0)
    d = max(2, int(radius * 2))
    blob = _RADIAL.resize((d, d), Image.BILINEAR).point(
        lambda v: 0 if v > _EDGE else int(255 * max(0.0, (v / _EDGE - inner) / (1 - inner)) ** power))
    paste_clipped(mask, blob, int(cx - radius), int(cy - radius))
    return mask


class Globe:
    def __init__(self, background: Image.Image):
        s = (GLOBE_BOX + 2 * MARGIN) * SS
        self.size, self.c = s, s / 2
        x0, y0 = (GLOBE_AT[0] - MARGIN) * SS, (GLOBE_AT[1] - MARGIN) * SS
        self.bg = background.crop((x0, y0, x0 + s, y0 + s))
        rnd = random.Random(2026)
        c, r = self.c, GLOBE_R

        # dots on a latitude/longitude grid, evenly spread; land or sea is fixed
        land = land_map().load()
        self.dots = []
        lat = -90 + DOT_STEP / 2
        while lat < 90:
            phi = math.radians(lat)
            count = max(6, round(360 * math.cos(phi) / DOT_STEP))
            for k in range(count):
                lon = -180 + (k + 0.5) * 360 / count
                lam = math.radians(lon)
                is_land = land[int((lon + 180) * 2) % 720, min(359, int((90 - lat) * 2))] > 0
                self.dots.append((math.cos(phi), math.sin(phi), math.cos(lam), math.sin(lam), is_land))
            lat += DOT_STEP

        # a web of linked points around the globe, some resting on its surface
        self.nodes = []
        for k in range(70):
            z = rnd.uniform(-1, 1)
            a = rnd.uniform(0, TAU)
            dist = rnd.uniform(1.0, 1.06) if k < 26 else rnd.uniform(1.08, 1.42)
            ring = math.sqrt(1 - z * z)
            self.nodes.append(((ring * math.cos(a) * dist, z * dist, ring * math.sin(a) * dist),
                               rnd.choice((1, 2, 3)), rnd.uniform(0, TAU)))
        self.links = []
        for i, (pi, _, _) in enumerate(self.nodes):
            near = sorted(((math.dist(pi, pj), j) for j, (pj, _, _) in enumerate(self.nodes) if j != i))[:3]
            for d, j in near:
                if d < 0.7 and (j, i) not in {(a, b) for a, b, _ in self.links}:
                    self.links.append((i, j, 1 - d / 0.7))

        self.halo = radial_mask((s, s), c, c, r + 52 * SS, 2.4)
        self.fresnel = ring_mask((s, s), c, c, r, 0.72, 2.2)
        rim = Image.new("L", (s, s), 0)
        ImageDraw.Draw(rim).ellipse((c - r, c - r, c + r, c + r), outline=255, width=int(1.4 * SS))
        self.rim = rim.filter(ImageFilter.GaussianBlur(1.3 * SS))
        # the glass body: dark blue, a touch lighter in the middle, mostly opaque
        disc = Image.new("L", (s, s), 0)
        ImageDraw.Draw(disc).ellipse((c - r, c - r, c + r, c + r), fill=222)
        body = add(Image.new("RGB", (s, s), (4, 16, 40)), tint(radial_mask((s, s), c, c, r, 1.4), (10, 30, 62)))
        self.body = body.convert("RGBA")
        self.body.putalpha(disc)

    def project(self, x, y, z, ct, st):
        """Turn a point with the globe, tilt it towards us; -> (screen x, screen y, depth)."""
        ca, sa = math.cos(TILT), math.sin(TILT)
        x2, z2 = x * ct + z * st, -x * st + z * ct
        y3, z3 = y * ca - z2 * sa, y * sa + z2 * ca
        return self.c + GLOBE_R * x2, self.c - GLOBE_R * y3, z3

    # one frame, p in [0, 1): the globe makes exactly one turn per loop
    def frame(self, p: float) -> Image.Image:
        s, c = self.size, self.c
        th = TAU * p
        ct, st = math.cos(th), math.sin(th)
        ca, sa = math.cos(TILT), math.sin(TILT)
        img = add(self.bg.copy(), tint(self.halo, (12, 64, 104), 0.92 + 0.08 * math.sin(TAU * p)))

        # the web: links behind the globe now, in front of it at the end
        behind, front = Image.new("RGB", (s, s), 0), Image.new("RGB", (s, s), 0)
        db, df = ImageDraw.Draw(behind), ImageDraw.Draw(front)
        pts = [self.project(*pos, ct, st) for pos, _, _ in self.nodes]
        for i, j, strength in self.links:
            (x1, y1, z1), (x2, y2, z2) = pts[i], pts[j]
            near = (z1 + z2) / 2 > 0
            k = strength * (0.62 if near else 0.3)
            (df if near else db).line((x1, y1, x2, y2), fill=tuple(int(v * k) for v in GLOW), width=max(1, int(0.8 * SS)))
        for (x, y, z), (_, twinkle, phase) in zip(pts, self.nodes):
            glow = 0.45 + 0.55 * (0.5 + 0.5 * math.sin(TAU * twinkle * p + phase)) ** 2
            k = glow * (1.0 if z > 0 else 0.4)
            size = (1.6 if z > 0 else 1.1) * SS
            (df if z > 0 else db).ellipse((x - size, y - size, x + size, y + size),
                                          fill=tuple(int(v * k) for v in (190, 245, 255)))
        img = add(img, brighten(behind.filter(ImageFilter.GaussianBlur(1.6 * SS)), 1.4))
        img = add(img, behind)

        # the glass body, then its dots: far-side land faintly through it, sea, near land
        img = Image.alpha_composite(img.convert("RGBA"), self.body).convert("RGB")
        far, sea, near = (Image.new("RGB", (s, s), 0) for _ in range(3))
        dfar, dsea, dnear = ImageDraw.Draw(far), ImageDraw.Draw(sea), ImageDraw.Draw(near)
        for cp, sp, cl, sl, is_land in self.dots:
            x = cp * (sl * ct + cl * st)
            z2 = cp * (cl * ct - sl * st)
            y3, z3 = sp * ca - z2 * sa, sp * sa + z2 * ca
            sx, sy = c + GLOBE_R * x, c - GLOBE_R * y3
            if z3 > 0:
                if is_land:
                    h = (0.48 + 0.36 * z3) * SS
                    b = 0.74 + 0.26 * z3
                    dnear.rectangle((sx - h, sy - h, sx + h, sy + h), fill=tuple(int(v * b) for v in LAND_DOT))
                else:
                    h = (0.28 + 0.26 * z3) * SS
                    b = 0.6 + 0.4 * z3
                    dsea.rectangle((sx - h, sy - h, sx + h, sy + h), fill=tuple(int(v * b) for v in OCEAN_DOT))
            elif is_land:
                h = 0.55 * SS
                b = 0.16 + 0.1 * -z3
                dfar.rectangle((sx - h, sy - h, sx + h, sy + h), fill=tuple(int(v * b) for v in LAND_DOT))
        img = add(img, far)
        img = add(img, sea)
        img = add(img, brighten(near.filter(ImageFilter.GaussianBlur(6 * SS)), 0.55))
        img = add(img, brighten(near.filter(ImageFilter.GaussianBlur(1.2 * SS)), 0.5))
        img = add(img, near)
        img = add(img, tint(self.fresnel, (16, 74, 122)))
        img = add(img, tint(self.rim, (110, 220, 255), 0.9))

        img = add(img, brighten(front.filter(ImageFilter.GaussianBlur(1.6 * SS)), 1.5))
        img = add(img, front)
        full = GLOBE_BOX + 2 * MARGIN
        return img.resize((full, full), Image.LANCZOS).crop((MARGIN, MARGIN, MARGIN + GLOBE_BOX, MARGIN + GLOBE_BOX))


def no_magenta(img: Image.Image) -> Image.Image:
    """PyInstaller's splash treats pure magenta as see-through; nudge it away."""
    r, g, b = img.split()
    key = ImageChops.multiply(ImageChops.multiply(r.point(lambda v: 255 if v == 255 else 0),
                                                  g.point(lambda v: 255 if v == 0 else 0)),
                              b.point(lambda v: 255 if v == 255 else 0))
    if key.getbbox():
        img = Image.composite(Image.new("RGB", img.size, (254, 1, 254)), img, key)
    return img


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    background = card_background()
    card = background.resize((W, H), Image.LANCZOS)
    card.save(OUT_DIR / "card.png", optimize=True)

    globe = Globe(background)
    frames = []
    for i in range(FRAMES):
        frames.append(globe.frame(i / FRAMES))
        print(f"\rframe {i + 1}/{FRAMES}", end="", flush=True)
    print()
    frames[0].save(OUT_DIR / "globe.webp", save_all=True, append_images=frames[1:],
                   duration=round(1000 / FPS), loop=0, quality=86, method=6)

    still = card.copy()
    still.paste(frames[0], GLOBE_AT)
    SPLASH.parent.mkdir(parents=True, exist_ok=True)
    no_magenta(still).save(SPLASH, optimize=True)

    for path in (OUT_DIR / "card.png", OUT_DIR / "globe.webp", SPLASH):
        print(f"{path.relative_to(ROOT)}  {path.stat().st_size / 1024:.0f} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
