"""PAME's loading card, shown from the moment PAME starts until it is ready.

Double-clicking PAME.exe takes several seconds before the window can appear:
the .exe unpacks itself, then Python and WebView2 start. The card covers all
of it, so there is never a stretch with nothing on screen:

1. While the .exe unpacks, PyInstaller's launcher shows a still picture of the
   card (assets/splash.png, built in by build_exe.py).
2. As soon as Python runs, this module puts the same card, now animated,
   exactly on top of that picture, then closes the picture.
3. The app window loads hidden behind the card. When the page says it is
   ready, the window is shown, the card fades away and the app's intro plays
   (see web/__init__.py).

The card is a plain Windows layered window, drawn from frames made by
tools/make_loader.py on a thread of its own. It is deliberately not Tk: Tk
takes half a second to start and must never be touched from two threads.
If anything here fails, PAME simply opens without it.
"""

from __future__ import annotations

import ctypes
import logging
import os
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path
from typing import Optional, Tuple

log = logging.getLogger(__name__)

LOADER_DIR = Path(__file__).resolve().parent / "ui" / "loader"
CARD_FILE = LOADER_DIR / "card.png"
GLOBE_FILE = LOADER_DIR / "globe.webp"
CARD_SIZE = (600, 420)       # these three must match tools/make_loader.py
GLOBE_AT = (150, 30)
FPS = 24
FADE_SECONDS = 0.4


class LoadingCard:
    """The animated card. Start it first thing; close it when the app is ready."""

    def __init__(self) -> None:
        self._launcher = None                    # PyInstaller's still picture, if showing
        self._launcher_lock = threading.Lock()
        self._settled = threading.Event()        # the card is on screen, or gave up
        self._shown = False
        self._fade = threading.Event()

    @classmethod
    def start(cls) -> "LoadingCard":
        """Put the card on screen as soon as possible. Returns at once."""
        card = cls()
        # Must happen here, on the main thread and before the network is
        # locked: the module talks to the launcher over a local connection.
        card._launcher = _launcher_splash()
        if (sys.platform != "win32" or os.environ.get("PAME_NO_LOADER") == "1"
                or not (CARD_FILE.is_file() and GLOBE_FILE.is_file())):
            card._close_launcher()
            card._settled.set()
            return card
        # The same setting pywebview applies later; it has to be in place
        # before the first window appears, or the app would end up blurry on
        # scaled screens.
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass
        threading.Thread(target=card._run, name="pame-loading-card", daemon=True).start()
        return card

    def wait_shown(self, timeout: float = 2.0) -> bool:
        """True once the card is on screen; False if it could not be shown."""
        self._settled.wait(timeout)
        return self._shown

    def close(self) -> None:
        """Fade the card away. Returns at once; safe to call more than once."""
        self._close_launcher()
        self._fade.set()

    # --- the card's thread ------------------------------------------------

    def _run(self) -> None:
        window = None
        try:
            from PIL import Image

            x, y, w, h = _placement()
            scale = w / CARD_SIZE[0]
            card = Image.open(CARD_FILE).convert("RGBA")
            if card.size != (w, h):
                card = card.resize((w, h), Image.LANCZOS)
            globe = Image.open(GLOBE_FILE)
            side = round(globe.width * scale)
            ox, oy = round(GLOBE_AT[0] * scale), round(GLOBE_AT[1] * scale)
            count = getattr(globe, "n_frames", 1)
            frames = []   # unpacked in order as they are first needed

            def frame(i: int):
                while len(frames) <= i:          # never seek backwards: that re-decodes from 0
                    globe.seek(len(frames))
                    img = globe.convert("RGBA")
                    if side != img.width:
                        img = img.resize((side, side), Image.LANCZOS)
                    frames.append(ctypes.create_string_buffer(img.tobytes("raw", "BGRA"), side * side * 4))
                return frames[i]

            window = _LayeredWindow(x, y, w, h, card.tobytes("raw", "BGRA"))
            window.draw(frame(0), ox, oy, side, alpha=255)
            window.show()
            self._shown = True
            self._settled.set()
            self._close_launcher()   # the animated card now covers the still one

            start = time.perf_counter()
            shown, fading_since = 0, None
            while True:
                window.pump()
                now = time.perf_counter()
                index = int((now - start) * FPS) % count
                alpha = 255
                if self._fade.is_set():
                    fading_since = fading_since or now
                    k = (now - fading_since) / FADE_SECONDS
                    if k >= 1:
                        break
                    alpha = round(255 * (1 - k * k * (3 - 2 * k)))
                if index != shown or alpha != 255:
                    window.draw(frame(index), ox, oy, side, alpha)
                    shown = index
                next_frame = start + (int((now - start) * FPS) + 1) / FPS
                wait = 0.012 if fading_since else max(0.001, next_frame - time.perf_counter())
                window.wait(wait)
        except Exception:
            log.exception("Loading card unavailable; starting without it")
        finally:
            if window is not None:
                window.close()
            self._settled.set()
            self._close_launcher()

    def _close_launcher(self) -> None:
        with self._launcher_lock:
            launcher, self._launcher = self._launcher, None
        if launcher is not None:
            try:
                launcher.close()
            except Exception:
                log.debug("Could not close the launcher's picture", exc_info=True)


# --- a bare Windows layered window ----------------------------------------------

_LRESULT = ctypes.c_ssize_t
_WNDPROC = ctypes.WINFUNCTYPE(_LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


class _WNDCLASSEXW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("style", wintypes.UINT), ("lpfnWndProc", _WNDPROC),
                ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR),
                ("hIconSm", wintypes.HICON)]


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD),
                ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD),
                ("biXPelsPerMeter", ctypes.c_long), ("biYPelsPerMeter", ctypes.c_long),
                ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]


class _BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]


_DLLS = {}


def _dlls():
    """Private handles on user32/gdi32/kernel32 with their signatures declared.

    Separate from ctypes.windll so these declarations never clash with other
    modules' (frame.py declares its own).
    """
    if not _DLLS:
        u = ctypes.WinDLL("user32", use_last_error=True)
        g = ctypes.WinDLL("gdi32", use_last_error=True)
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        P = ctypes.POINTER
        u.RegisterClassExW.argtypes = [P(_WNDCLASSEXW)]
        u.RegisterClassExW.restype = wintypes.ATOM
        u.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                      ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                      wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
        u.CreateWindowExW.restype = wintypes.HWND
        u.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        u.DefWindowProcW.restype = _LRESULT
        u.LoadCursorW.argtypes = [wintypes.HINSTANCE, wintypes.LPVOID]
        u.LoadCursorW.restype = wintypes.HANDLE
        u.GetDC.argtypes = [wintypes.HWND]
        u.GetDC.restype = wintypes.HDC
        u.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
        u.UpdateLayeredWindow.argtypes = [wintypes.HWND, wintypes.HDC, P(wintypes.POINT), P(wintypes.SIZE),
                                          wintypes.HDC, P(wintypes.POINT), wintypes.DWORD,
                                          P(_BLENDFUNCTION), wintypes.DWORD]
        u.UpdateLayeredWindow.restype = wintypes.BOOL
        u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        u.PeekMessageW.argtypes = [P(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT]
        u.TranslateMessage.argtypes = [P(wintypes.MSG)]
        u.DispatchMessageW.argtypes = [P(wintypes.MSG)]
        u.DispatchMessageW.restype = _LRESULT
        u.MsgWaitForMultipleObjects.argtypes = [wintypes.DWORD, wintypes.LPVOID, wintypes.BOOL,
                                                wintypes.DWORD, wintypes.DWORD]
        u.MsgWaitForMultipleObjects.restype = wintypes.DWORD
        u.DestroyWindow.argtypes = [wintypes.HWND]
        u.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
        g.CreateCompatibleDC.argtypes = [wintypes.HDC]
        g.CreateCompatibleDC.restype = wintypes.HDC
        g.CreateDIBSection.argtypes = [wintypes.HDC, wintypes.LPVOID, wintypes.UINT,
                                       P(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]
        g.CreateDIBSection.restype = wintypes.HBITMAP
        g.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
        g.SelectObject.restype = wintypes.HGDIOBJ
        g.DeleteObject.argtypes = [wintypes.HGDIOBJ]
        g.DeleteDC.argtypes = [wintypes.HDC]
        k.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        k.GetModuleHandleW.restype = wintypes.HMODULE
        _DLLS.update(user32=u, gdi32=g, kernel32=k)
    return _DLLS["user32"], _DLLS["gdi32"], _DLLS["kernel32"]


class _LayeredWindow:
    """A borderless, always-on-top window that never takes focus, showing a bitmap.

    Drawn with UpdateLayeredWindow, so Windows composites it - and fades it -
    with no painting code at all.
    """

    _CLASS = "PAMELoadingCard"

    def __init__(self, x: int, y: int, w: int, h: int, background: bytes) -> None:
        u, g, k = _dlls()
        self._u, self._g = u, g
        self.x, self.y, self.w, self.h = x, y, w, h
        self._hinst = k.GetModuleHandleW(None)
        self._proc = _WNDPROC(self._wndproc)    # keep a reference: Windows calls it
        wc = _WNDCLASSEXW(cbSize=ctypes.sizeof(_WNDCLASSEXW), lpfnWndProc=self._proc,
                          hInstance=self._hinst, lpszClassName=self._CLASS,
                          hCursor=u.LoadCursorW(None, ctypes.c_void_p(32650)))   # IDC_APPSTARTING
        u.RegisterClassExW(ctypes.byref(wc))
        ex_style = 0x00080000 | 0x00000008 | 0x00000080 | 0x08000000   # LAYERED|TOPMOST|TOOLWINDOW|NOACTIVATE
        self.hwnd = u.CreateWindowExW(ex_style, self._CLASS, "PAME is starting…", 0x80000000,   # WS_POPUP
                                      x, y, w, h, None, None, self._hinst, None)
        if not self.hwnd:
            raise ctypes.WinError(ctypes.get_last_error())
        self._screen = u.GetDC(None)
        self._dc = g.CreateCompatibleDC(self._screen)
        info = _BITMAPINFOHEADER(biSize=ctypes.sizeof(_BITMAPINFOHEADER), biWidth=w, biHeight=-h,
                                 biPlanes=1, biBitCount=32)
        self._bits = ctypes.c_void_p()
        self._bitmap = g.CreateDIBSection(self._dc, ctypes.byref(info), 0, ctypes.byref(self._bits), None, 0)
        if not self._bitmap:
            raise ctypes.WinError(ctypes.get_last_error())
        self._old = g.SelectObject(self._dc, self._bitmap)
        ctypes.memmove(self._bits, background, w * h * 4)

    def _wndproc(self, hwnd, msg, wparam, lparam):
        if msg == 0x0021:      # WM_MOUSEACTIVATE: a click on the card never takes focus
            return 3           # MA_NOACTIVATE
        return self._u.DefWindowProcW(hwnd, msg, wparam, lparam)

    def draw(self, pixels, ox: int, oy: int, side: int, alpha: int) -> None:
        """Put one globe frame on the card and show it at the given opacity."""
        base, src, row, stride = self._bits.value, ctypes.addressof(pixels), side * 4, self.w * 4
        for r in range(side):
            ctypes.memmove(base + (oy + r) * stride + ox * 4, src + r * row, row)
        blend = _BLENDFUNCTION(0, 0, alpha, 1)       # AC_SRC_OVER with per-pixel alpha
        self._u.UpdateLayeredWindow(self.hwnd, self._screen, ctypes.byref(wintypes.POINT(self.x, self.y)),
                                    ctypes.byref(wintypes.SIZE(self.w, self.h)), self._dc,
                                    ctypes.byref(wintypes.POINT(0, 0)), 0, ctypes.byref(blend), 2)

    def show(self) -> None:
        self._u.ShowWindow(self.hwnd, 4)             # SW_SHOWNOACTIVATE

    def pump(self) -> None:
        msg = wintypes.MSG()
        while self._u.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):   # PM_REMOVE
            self._u.TranslateMessage(ctypes.byref(msg))
            self._u.DispatchMessageW(ctypes.byref(msg))

    def wait(self, seconds: float) -> None:
        """Sleep until the next frame, waking early for window messages."""
        self._u.MsgWaitForMultipleObjects(0, None, False, max(1, int(seconds * 1000)), 0x04FF)

    def close(self) -> None:
        u, g = self._u, self._g
        for step in (lambda: u.DestroyWindow(self.hwnd),
                     lambda: g.SelectObject(self._dc, self._old),
                     lambda: g.DeleteObject(self._bitmap),
                     lambda: g.DeleteDC(self._dc),
                     lambda: u.ReleaseDC(None, self._screen),
                     lambda: u.UnregisterClassW(self._CLASS, self._hinst)):
            try:
                step()
            except Exception:
                pass


def close_launcher_splash() -> None:
    """Close PyInstaller's still picture (for paths that skip the card)."""
    launcher = _launcher_splash()
    if launcher is not None:
        try:
            launcher.close()
        except Exception:
            pass


# --- helpers ---------------------------------------------------------------------


def _launcher_splash():
    """PyInstaller's splash module, if this .exe was built with one and it shows."""
    if not getattr(sys, "frozen", False):
        return None
    try:
        import pyi_splash  # only exists inside a build made with --splash
    except Exception:
        return None
    try:
        return pyi_splash if pyi_splash.is_alive() else None
    except Exception:
        return None


class _RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


def _placement() -> Tuple[int, int, int, int]:
    """Where the card goes (x, y, width, height in screen pixels).

    Exactly over the launcher's still picture when it is showing, so the hand
    over can't be seen whatever the screen scaling. Otherwise centred on the
    main screen, sized for its scaling.
    """
    rect = _launcher_window_rect()
    if rect is not None:
        return rect
    try:
        scale = ctypes.windll.user32.GetDpiForSystem() / 96
    except Exception:
        scale = 1.0
    w, h = round(CARD_SIZE[0] * scale), round(CARD_SIZE[1] * scale)
    area = _RECT()
    if not ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(area), 0):
        area.left, area.top = 0, 0
        area.right = ctypes.windll.user32.GetSystemMetrics(0)
        area.bottom = ctypes.windll.user32.GetSystemMetrics(1)
    return (area.left + (area.right - area.left - w) // 2,
            area.top + (area.bottom - area.top - h) // 2, w, h)


def _launcher_window_rect() -> Optional[Tuple[int, int, int, int]]:
    """The launcher's still picture on screen, if this is a one-file .exe."""
    if not getattr(sys, "frozen", False):
        return None
    parent = os.getppid()
    found = []
    user32 = ctypes.windll.user32
    enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def visit(hwnd, _):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == parent and user32.IsWindowVisible(hwnd):
            r = _RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(r))
            w, h = r.right - r.left, r.bottom - r.top
            # the picture keeps the card's shape, scaled with the screen
            if w > 100 and abs(w / max(h, 1) - CARD_SIZE[0] / CARD_SIZE[1]) < 0.03:
                found.append((r.left, r.top, w, h))
        return True

    try:
        user32.EnumWindows(enum_proc(visit), 0)
    except Exception:
        return None
    return found[0] if found else None
