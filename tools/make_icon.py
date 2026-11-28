"""Generate assets/icon.ico, the PAME program icon, from assets/logo.svg.

Windows wants an .ico holding the picture at several sizes. Microsoft Edge
(already on every PC that can run PAME) draws the SVG exactly as designed in
headless mode, and Pillow scales that drawing down to each size.

Run it with:  .venv-build\\Scripts\\python.exe tools/make_icon.py
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
LOGO = ROOT / "assets" / "logo.svg"
ICON = ROOT / "assets" / "icon.ico"

SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
RENDER = 1024  # drawn large, then scaled down, for clean edges at every size

EDGE = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
)


def find_edge() -> str:
    for candidate in (shutil.which("msedge"), *EDGE):
        if candidate and Path(candidate).is_file():
            return candidate
    raise SystemExit("Microsoft Edge wasn't found, so the logo can't be drawn.")


def render_logo(size: int = RENDER) -> Image.Image:
    """Draw logo.svg at size x size on a transparent background."""
    svg = LOGO.read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        page = Path(tmp) / "logo.html"
        shot = Path(tmp) / "logo.png"
        page.write_text(
            "<!doctype html><html><head><style>"
            "html,body{margin:0;background:transparent;overflow:hidden}"
            f"svg{{display:block;width:{size}px;height:{size}px}}"
            f"</style></head><body>{svg}</body></html>",
            encoding="utf-8")
        subprocess.run(
            [find_edge(), "--headless=new", "--disable-gpu", "--hide-scrollbars",
             "--no-first-run", "--disable-extensions",
             f"--user-data-dir={Path(tmp) / 'profile'}",
             "--default-background-color=00000000",
             f"--window-size={size},{size}",
             f"--screenshot={shot}", page.as_uri()],
            check=True, timeout=90, capture_output=True)
        with Image.open(shot) as img:
            img = img.convert("RGBA")
    if img.size != (size, size):
        img = img.crop((0, 0, size, size))
    if img.getpixel((size // 2, 4))[3] == 0 and img.getpixel((4, 4))[3] != 0:
        raise SystemExit("The logo rendered with a solid background corner.")
    return img


def main() -> int:
    big = render_logo()
    frames = [big.resize((s, s), Image.LANCZOS) for s in SIZES]
    ICON.parent.mkdir(parents=True, exist_ok=True)
    frames[-1].save(ICON, format="ICO", sizes=[(s, s) for s in SIZES],
                    append_images=frames[:-1])
    if "--preview" in sys.argv:
        preview = Path(sys.argv[sys.argv.index("--preview") + 1])
        big.resize((256, 256), Image.LANCZOS).save(preview)
    print(f"Wrote {ICON} ({ICON.stat().st_size:,} bytes, "
          f"sizes: {', '.join(str(s) for s in SIZES)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
