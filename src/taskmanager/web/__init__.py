"""The PAME window: a web interface rendered by Windows' own WebView2.

The interface is plain HTML, CSS and JavaScript in the `ui` folder. It is
inlined into one page and handed to WebView2 as a string — no local web
server is started and nothing is loaded from the internet. The page talks to
Python only through `api.Api` (see that module for the contract).

If WebView2 or pywebview is unavailable the classic Tk window opens instead,
so the program always starts.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import sys
import threading
import time
from pathlib import Path

from .. import config

log = logging.getLogger(__name__)

UI_DIR = Path(__file__).resolve().parent / "ui"

# The window's base colour per theme, used before the page paints and for the
# window border (and the Windows title bar, if the custom one is unavailable),
# so it blends into the sky behind the app.
WINDOW_COLOURS = {
    "light": {"background": "#A9C8EE", "caption": "#A9C8EE", "text": "#14213D"},
    "dark": {"background": "#0A1130", "caption": "#0A1130", "text": "#EEF1FF"},
}

# Every request the page could make is refused by its Content-Security-Policy:
# no fetches, no remote scripts, styles, images or fonts. Only inline code and
# data: URIs (the bundled font, the grain texture) are allowed.
_CSP = ("default-src 'none'; script-src 'unsafe-inline'; "
        "style-src 'unsafe-inline'; img-src data:; font-src data:; "
        "connect-src 'none'; media-src 'none'; frame-src 'none'; "
        "form-action 'none'; base-uri 'none'")


# WebView2 refuses pages over 2 MB. A custom background picture is put in the
# page only while everything stays under this; otherwise the page fetches it
# over the bridge a moment after it opens.
_PAGE_BUDGET = 1_800_000


def build_page(state: dict, theme: str, photo: str = None, frame: str = "native",
               hold: bool = False) -> str:
    """Inline the CSS, script, font and first state into one HTML string.

    `photo` is the custom background picture as a data: URL, if there is one.
    `frame` is "custom" when the page draws the window's title bar buttons.
    `hold` keeps the intro back until the loading card hands over (splash.py).
    """
    html = (UI_DIR / "index.html").read_text(encoding="utf-8")
    css = (UI_DIR / "app.css").read_text(encoding="utf-8")
    js = (UI_DIR / "app.js").read_text(encoding="utf-8")
    font = base64.b64encode(
        (UI_DIR / "fonts" / "BricolageGrotesque-latin.woff2").read_bytes()
    ).decode("ascii")

    # "</" is escaped so text in a task can never close the script tag.
    boot = json.dumps(state, ensure_ascii=False).replace("</", "<\\/")
    css = css.replace("__FONT_DATA__", font)

    background = state.get("settings", {}).get("background", "sky")
    if not (background in config.BACKGROUNDS or background == config.CUSTOM):
        background = "sky"
    page = (html.replace("{{THEME}}", theme if theme in WINDOW_COLOURS else "dark")
                .replace("{{BG}}", background)
                .replace("{{FRAME}}", "custom" if frame == "custom" else "native")
                .replace("{{CSP}}", _CSP)
                .replace("/*{{CSS}}*/", css)
                .replace("/*{{JS}}*/", js))
    # Only base64 characters go into the picture's slot, so it is safe here.
    fits = bool(photo) and photo.startswith("data:image/jpeg;base64,") \
        and len(page) + len(boot) + len(photo) < _PAGE_BUDGET
    page = page.replace("/*{{PHOTO}}*/", f':root{{--bg-photo:url("{photo}")}}' if fits else "")
    hold_flag = " window.__PAME_HOLD__ = true;" if hold else ""
    # User data goes in last, so no later replace() can touch it.
    return page.replace("/*{{BOOT}}*/", f"window.__BOOT__ = {boot};{hold_flag}")


def main(argv=None) -> int:
    """Open the window. Returns a process exit code."""
    argv = sys.argv[1:] if argv is None else argv
    from .splash import LoadingCard, close_launcher_splash

    if "--classic" in argv or not _webview2_installed():
        close_launcher_splash()
        return _classic()

    # The loading card goes up first: everything below takes a few seconds.
    card = LoadingCard.start()

    try:
        import webview
    except Exception:  # pywebview or pythonnet missing/broken
        log.exception("pywebview unavailable; opening the classic window")
        card.close()
        return _classic()

    _forbid_network()

    from ..storage import StorageError
    from .api import Api, Backend, photo_url
    from .frame import WindowFrame, enable_drag_regions

    try:
        backend = Backend()
    except StorageError:
        # The classic window already shows a themed explanation for this.
        card.close()
        return _classic()

    settings = config.load_settings()
    theme = settings.get("theme", "dark")
    holder = {}

    def restyle(caption: str, text: str, dark: bool) -> None:
        window = holder.get("window")
        if window is not None:
            _style_title_bar(window, caption, text, dark)

    width, height, x, y = _initial_geometry(webview)
    # PAME draws its own title bar so the sky reaches the top (see frame.py).
    frame = WindowFrame(width, height)
    enable_drag_regions()

    # With the card up, the window loads hidden behind it and appears only
    # when the page is ready, so nobody sees a half-drawn window.
    held = card.wait_shown(timeout=2.0)
    revealed = threading.Event()

    def reveal() -> None:
        """Swap the card for the app: show the window, fade the card, play the intro."""
        if revealed.is_set():
            return
        revealed.set()
        window = holder.get("window")
        try:
            window.show()
        except Exception:
            log.exception("Could not show the window")
        time.sleep(0.15)   # let the window paint once, still under the card
        card.close()
        try:
            window.evaluate_js("window.__pameReveal && window.__pameReveal()")
        except Exception:
            log.debug("Could not start the intro", exc_info=True)

    api = Api(backend, settings, on_chrome=restyle, frame=frame,
              on_ready=reveal if held else None)
    colours = WINDOW_COLOURS.get(theme, WINDOW_COLOURS["dark"])
    # Until the page reports the exact colour of its sky, use the theme's.
    api.style_window(colours["caption"], colours["text"], theme == "dark")
    photo = photo_url(config.CUSTOM_BACKGROUND) if settings.get("photo") else None
    page = build_page(api.snapshot(), theme, photo, frame="custom", hold=held)

    window = webview.create_window(
        "PAME", html=page, js_api=api,
        width=width, height=height, x=x, y=y, min_size=(1000, 680),
        background_color=WINDOW_COLOURS.get(theme, WINDOW_COLOURS["dark"])["background"],
        text_select=True, frameless=True, easy_drag=False, hidden=held,
    )
    holder["window"] = window
    if held:
        # Never leave anyone waiting: show the app even if the page stays quiet.
        threading.Thread(target=lambda: revealed.wait(25) or reveal(),
                         name="pame-reveal-watchdog", daemon=True).start()
    else:
        card.close()
    api._attach(window)
    window.events.before_show += frame.install
    window.events.shown += api._apply_chrome

    def push_frame_state() -> None:
        """Tell the page when the window is maximized or restored."""
        try:
            window.evaluate_js("window.__pameFrame && window.__pameFrame(%s)"
                               % json.dumps(frame.state()))
        except Exception:
            log.debug("Could not update the title bar buttons", exc_info=True)

    window.events.maximized += push_frame_state
    window.events.restored += push_frame_state

    debug = os.environ.get("TASKMANAGER_DEBUG") == "1"
    # private_mode keeps WebView2's browser profile in a temporary folder that
    # is deleted on exit: no cookies, caches or history left behind.
    webview.start(gui="edgechromium", private_mode=True, debug=debug)
    card.close()   # in case the window closed before it was ever revealed
    return 0


def _initial_geometry(webview):
    """A comfortable size, centred in the screen area above the taskbar.

    Returns (width, height, x, y) in logical pixels, or None for x and y to
    let Windows decide if the screen can't be measured.
    """
    width, height = 1320, 860
    try:
        screen = webview.screens[0]
        scale = screen.scale or 1.0
        left, top, right, bottom = 0, 0, screen.width, screen.height
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            rect = wintypes.RECT()
            if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):
                left, top = rect.left / scale, rect.top / scale
                right, bottom = rect.right / scale, rect.bottom / scale
        area_w, area_h = right - left, bottom - top
        width = int(min(width, area_w - 40))
        height = int(min(height, area_h - 24))
        return (width, height,
                int(left + (area_w - width) / 2), int(top + (area_h - height) / 2))
    except Exception:
        return width, height, None, None


def _forbid_network() -> None:
    """Make every socket connect or listen fail inside this process.

    pywebview ships with a small web server and so pulls in Python's
    networking modules, but PAME never uses it: the page is handed over
    as a string. This turns "doesn't use the network" into "can't": any
    attempt to connect, listen or even look up a host name raises instead.
    The page itself is fenced in separately by its Content-Security-Policy.
    """
    import socket

    def refuse(*_args, **_kwargs):
        raise OSError("PAME works offline and never opens a connection.")

    socket.socket.connect = refuse
    socket.socket.connect_ex = refuse
    socket.socket.bind = refuse
    socket.create_connection = refuse
    socket.create_server = refuse
    socket.getaddrinfo = refuse


def _classic() -> int:
    from ..gui.app import main as classic_main

    return classic_main()


def _webview2_installed() -> bool:
    """True if the Microsoft Edge WebView2 runtime is installed."""
    if sys.platform != "win32":
        return True   # pywebview picks a native engine elsewhere
    try:
        import winreg
    except ImportError:
        return False

    clients = ("{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}",   # stable runtime
               "{2CD8A007-E189-409D-A2C8-9AF4EF3C72AA}",   # beta
               "{0D50BFEC-CD6A-4F9A-964C-C7416E3ACB10}",   # dev
               "{65C35B14-6C1D-4122-AC46-7148CC9D6497}")   # canary
    places = []
    for client in clients:
        places += [
            (winreg.HKEY_LOCAL_MACHINE,
             rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{client}"),
            (winreg.HKEY_LOCAL_MACHINE,
             rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{client}"),
            (winreg.HKEY_CURRENT_USER,
             rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{client}"),
        ]
    for hive, path in places:
        try:
            with winreg.OpenKey(hive, path) as key:
                version, _ = winreg.QueryValueEx(key, "pv")
        except OSError:
            continue
        if version and str(version) not in ("0", "0.0.0.0"):
            return True
    return False


def _style_title_bar(window, caption: str, text: str, dark: bool) -> None:
    """Tint the Windows title bar to match the background (Windows 11).

    The page measures the colour at the top of whatever background is showing
    and passes it here. Purely cosmetic: older Windows ignores it.
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes

        hwnd = window.native.Handle.ToInt32()
        set_attr = ctypes.windll.dwmapi.DwmSetWindowAttribute
        set_attr.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p,
                             wintypes.DWORD]

        def colorref(hex_colour: str) -> int:
            red, green, blue = (int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))
            return red | (green << 8) | (blue << 16)

        for attribute, value in (
                (20, 1 if dark else 0),                     # dark frame
                (34, colorref(caption)),                    # border colour
                (35, colorref(caption)),                    # caption colour
                (36, colorref(text))):                      # caption text
            set_attr(hwnd, attribute, ctypes.byref(ctypes.c_int(value)), 4)
    except Exception:
        log.debug("Title bar styling unavailable", exc_info=True)


__all__ = ["main", "build_page"]
