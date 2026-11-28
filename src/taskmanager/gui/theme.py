"""Colours, fonts and drawing helpers shared by the GUI.

Two palettes with identical field names, both built around a warm amber accent
on a warm neutral surface. `C` points at the one in use; the window rebuilds
itself when it changes, so widgets simply read `t.C.BG` at build time.
"""

from __future__ import annotations

from tkinter import font as tkfont

from PIL import Image, ImageDraw, ImageTk

RADIUS = 16       # corner radius for cards
ROW_RADIUS = 12   # corner radius for task rows


class Palette:
    """A named set of colours. Both palettes define exactly these fields."""

    def __init__(self, name: str, **colours: str) -> None:
        self.name = name
        self.__dict__.update(colours)


DARK = Palette(
    "dark",
    BG="#0E0C0B",              # page — warm near-black
    CARD="#1A1614",            # panels
    CARD_SOFT="#211C19",       # rows and inner surfaces
    CARD_HOVER="#292320",      # row under the cursor
    BORDER="#2B2421",
    BORDER_STRONG="#3D332D",
    TEXT="#F4EFEA",
    TEXT_MUTED="#A99C92",
    TEXT_FAINT="#7A6D64",
    ACCENT="#E8913C",          # amber
    ACCENT_HOVER="#F2A455",
    ACCENT_SOFT="#2E2013",
    ON_ACCENT="#1B1206",       # dark text on amber reads far better than white
    SUCCESS="#6FCF97",
    SUCCESS_SOFT="#152A1E",
    DANGER="#F27A63",
    DANGER_SOFT="#2E1714",
    ON_DANGER="#2A0F0B",       # dark text on the salmon button reads better
    WARN="#E8B84B",
    WARN_SOFT="#2C2412",
    INFO="#9BAEDC",            # the "later" pill — a cool note against the amber
    INFO_SOFT="#1A1E2A",
    TRACK="#2B2421",
)

LIGHT = Palette(
    "light",
    BG="#F7F3EE",
    CARD="#FFFFFF",
    CARD_SOFT="#FBF7F2",
    CARD_HOVER="#F4EDE4",
    BORDER="#EBE2D8",
    BORDER_STRONG="#D9CCBE",
    TEXT="#1D1714",
    TEXT_MUTED="#7A6C61",
    TEXT_FAINT="#A5968A",
    ACCENT="#C4741A",          # deepened so it holds contrast on white
    ACCENT_HOVER="#A85F0F",
    ACCENT_SOFT="#FDF0E0",
    ON_ACCENT="#FFFFFF",
    SUCCESS="#1F8A5B",
    SUCCESS_SOFT="#E8F6EE",
    DANGER="#C4432B",
    DANGER_SOFT="#FCEDE9",
    ON_DANGER="#FFFFFF",
    WARN="#9A6B10",
    WARN_SOFT="#FDF4E1",
    INFO="#4C63A6",
    INFO_SOFT="#EDF0FA",
    TRACK="#EBE2D8",
)

PALETTES = {"light": LIGHT, "dark": DARK}

C = DARK  # the palette currently in use


def use(name: str) -> Palette:
    """Switch the active palette. Returns the palette now in use."""
    global C
    C = PALETTES.get(name, DARK)
    return C


class Fonts:
    """Font objects, built once the Tk root exists."""

    def __init__(self) -> None:
        family = "Segoe UI"
        self.greeting = tkfont.Font(family=family, size=21, weight="bold")
        self.greeting_sub = tkfont.Font(family=family, size=21)
        self.percent = tkfont.Font(family=family, size=27, weight="bold")
        self.stat = tkfont.Font(family=family, size=15, weight="bold")
        self.card_title = tkfont.Font(family=family, size=10, weight="bold")
        self.body = tkfont.Font(family=family, size=10)
        self.body_bold = tkfont.Font(family=family, size=10, weight="bold")
        self.task = tkfont.Font(family=family, size=11)
        self.task_done = tkfont.Font(family=family, size=11, overstrike=True)
        self.note = tkfont.Font(family=family, size=9)
        self.small = tkfont.Font(family=family, size=9)
        self.small_bold = tkfont.Font(family=family, size=9, weight="bold")
        self.pill = tkfont.Font(family=family, size=8, weight="bold")
        self.caption = tkfont.Font(family=family, size=8)
        self.day = tkfont.Font(family=family, size=11, weight="bold")


def hex_to_rgb(value: str):
    value = value.lstrip("#")
    return (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))


def blend(bottom: str, top: str, amount: float) -> str:
    """Mix two hex colours. amount=0 gives `bottom`, 1 gives `top`."""
    amount = max(0.0, min(1.0, amount))
    br, bg, bb = hex_to_rgb(bottom)
    tr, tg, tb = hex_to_rgb(top)
    return "#{:02x}{:02x}{:02x}".format(
        round(br + (tr - br) * amount),
        round(bg + (tg - bg) * amount),
        round(bb + (tb - bb) * amount),
    )


# Tk's canvas draws no anti-aliased shapes at all, so arcs, ovals and diagonal
# lines all come out visibly stair-stepped. Instead every curved or diagonal
# shape in the app — rounded corners, the checkmark, the nav-rail icons — is
# drawn once at several times its final size with Pillow, then downsampled
# with a high-quality filter, which is what actually produces the smooth
# edge (Pillow's own drawing is just as hard-edged as Tk's at native size).
# The result is a real RGBA image, so Tk alpha-composites it against whatever
# ends up behind it on the canvas — no need to know that colour up front, and
# no risk of the stale-looking hard edges you get if that step is skipped.
_IMAGE_CACHE = {}
_SUPERSAMPLE = 4


def render_image(key, width: int, height: int, draw) -> ImageTk.PhotoImage:
    """Render an anti-aliased RGBA image once, cached by `key`.

    `draw(pil_draw, scale)` paints onto a canvas `scale` times larger than
    (width, height) using PIL's ImageDraw; downsampling afterwards is what
    smooths the edges. Keep `key` specific enough to vary with anything the
    drawing depends on (size, colour, state) but no more — every distinct key
    costs one render, kept alive in the cache for the life of the process.
    """
    cached = _IMAGE_CACHE.get(key)
    if cached is not None:
        return cached

    width, height = max(1, width), max(1, height)
    big = Image.new("RGBA", (width * _SUPERSAMPLE, height * _SUPERSAMPLE), (0, 0, 0, 0))
    draw(ImageDraw.Draw(big), _SUPERSAMPLE)
    small = big.resize((width, height), Image.LANCZOS)

    photo = ImageTk.PhotoImage(small)
    _IMAGE_CACHE[key] = photo  # also keeps it alive; Tk won't hold a reference
    return photo


def _quad(p0, p1, p2, steps: int = 12):
    """Points along a quadratic Bezier curve, excluding its start point."""
    out = []
    for i in range(1, steps + 1):
        t = i / steps
        out.append(tuple((1 - t) ** 2 * p0[k] + 2 * (1 - t) * t * p1[k] + t * t * p2[k]
                         for k in (0, 1)))
    return out


# The ribbon in assets/logo.svg: straight runs joined by quarter curves.
_RIBBON = ([(80, 18), (38, 18)] + _quad((38, 18), (26, 18), (26, 30))
           + [(26, 48)] + _quad((26, 48), (26, 60), (38, 60))
           + [(82, 60)] + _quad((82, 60), (94, 60), (94, 72))
           + [(94, 90)] + _quad((94, 90), (94, 102), (82, 102))
           + [(26, 102)])
_RIBBON_STOPS = ((0xF0, 0xAB, 0xFC), (0xA7, 0x8B, 0xFA), (0x60, 0xA5, 0xFA))
_LOGO_GREEN = (0x34, 0xD3, 0x99)


def logo_image(size: int) -> ImageTk.PhotoImage:
    """The PAME logo (assets/logo.svg), drawn with Pillow for the classic window."""
    key = ("logo", size)
    cached = _IMAGE_CACHE.get(key)
    if cached is not None:
        return cached

    n = size * _SUPERSAMPLE
    k = n / 1024

    def pt(x, y):  # logo units (the SVG's scaled group) to pixels
        return (112 + 6.6667 * x) * k, (112 + 6.6667 * y) * k

    def round_line(draw, points, width, fill):
        draw.line(points, fill=fill, width=round(width), joint="curve")
        for cx, cy in (points[0], points[-1]):
            draw.ellipse((cx - width / 2, cy - width / 2,
                          cx + width / 2, cy + width / 2), fill=fill)

    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle((0, 0, n - 1, n - 1), radius=230 * k,
                                          fill="#1B1640")
    stroke = 14 * 6.6667 * k

    # Ribbon: pink -> violet -> blue across its bounding box, top-left to
    # bottom-right, exactly like the SVG's gradient.
    mask = Image.new("L", (n, n), 0)
    round_line(ImageDraw.Draw(mask), [pt(*p) for p in _RIBBON], stroke, 255)
    (x0, y0), (x1, y1) = pt(26, 18), pt(94, 102)
    gradient = Image.new("RGB", (n, n))
    pixels = gradient.load()
    for y in range(n):
        v = (y - y0) / (y1 - y0)
        for x in range(n):
            t = min(1.0, max(0.0, ((x - x0) / (x1 - x0) + v) / 2)) * 2
            a, b = (_RIBBON_STOPS[0], _RIBBON_STOPS[1]) if t <= 1 else \
                   (_RIBBON_STOPS[1], _RIBBON_STOPS[2])
            f = t if t <= 1 else t - 1
            pixels[x, y] = tuple(round(a[i] + (b[i] - a[i]) * f) for i in range(3))
    img.paste(gradient, (0, 0), mask)

    # Green stem (90% opaque) and dot.
    overlay = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    round_line(od, [pt(60, 60), pt(60, 102)], stroke, _LOGO_GREEN + (230,))
    img.alpha_composite(overlay)
    cx, cy = pt(96, 26)
    r = 8 * 6.6667 * k
    ImageDraw.Draw(img).ellipse((cx - r, cy - r, cx + r, cy + r), fill=_LOGO_GREEN)

    photo = ImageTk.PhotoImage(img.resize((size, size), Image.LANCZOS))
    _IMAGE_CACHE[key] = photo
    return photo


def _corner_images(radius: int, fill: str) -> dict:
    """The four anti-aliased rounded corners for one (radius, fill) pair.

    Rendered as one circle and cropped into quadrants, rather than four
    separate renders, so the curve lines up perfectly between corners.
    """
    key = ("corner", radius, fill)
    cached = _IMAGE_CACHE.get(key)
    if cached is not None:
        return cached

    diameter = radius * 2
    big = Image.new("RGBA", (diameter * _SUPERSAMPLE, diameter * _SUPERSAMPLE),
                    (0, 0, 0, 0))
    ImageDraw.Draw(big).ellipse(
        (0, 0, diameter * _SUPERSAMPLE - 1, diameter * _SUPERSAMPLE - 1),
        fill=hex_to_rgb(fill) + (255,))
    circle = big.resize((diameter, diameter), Image.LANCZOS)

    corners = {}
    quadrants = {"nw": (0, 0), "ne": (radius, 0),
                 "sw": (0, radius), "se": (radius, radius)}
    for corner, (x, y) in quadrants.items():
        tile = circle.crop((x, y, x + radius, y + radius))
        corners[corner] = ImageTk.PhotoImage(tile)

    _IMAGE_CACHE[key] = corners  # keeps every tile alive; Tk won't hold a reference
    return corners


def round_rect(canvas, x1, y1, x2, y2, radius, fill, tags=()):
    """Draw a filled rounded rectangle with smooth, anti-aliased corners."""
    x1, y1, x2, y2 = round(x1), round(y1), round(x2), round(y2)
    radius = int(max(0, min(radius, (x2 - x1) / 2, (y2 - y1) / 2)))
    items = []

    if radius < 1:
        items.append(canvas.create_rectangle(x1, y1, x2, y2, fill=fill,
                                             outline=fill, tags=tags))
        return items

    corners = _corner_images(radius, fill)
    positions = (("nw", x1, y1), ("ne", x2 - radius, y1),
                 ("sw", x1, y2 - radius), ("se", x2 - radius, y2 - radius))
    for corner, x, y in positions:
        items.append(canvas.create_image(x, y, image=corners[corner],
                                         anchor="nw", tags=tags))

    items.append(canvas.create_rectangle(x1 + radius, y1, x2 - radius, y2,
                                         fill=fill, outline=fill, tags=tags))
    items.append(canvas.create_rectangle(x1, y1 + radius, x2, y2 - radius,
                                         fill=fill, outline=fill, tags=tags))
    return items
