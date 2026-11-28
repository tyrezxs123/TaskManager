"""PAME's own title bar: a window without Windows' caption strip.

The page draws minimize / maximize / close over the sky, so the background
runs to the very top of the window. This module keeps the borderless window
behaving like any other Windows window:

* The top strip of the page moves the window natively (WebView2's
  `app-region: drag`): Aero Snap, double-click to maximize and the
  right-click window menu all work.
* Left, right and bottom edges resize through Windows' own invisible borders
  (WS_THICKFRAME). WM_NCCALCSIZE drops only the top border, which would
  otherwise show as a coloured strip; thin grips in the page resize the top.
* Maximizing fills the work area, leaving one pixel free when the taskbar
  auto-hides so it can still slide up (a window covering the whole screen
  counts as full-screen and keeps it hidden).

Windows only, and cosmetic: if anything here fails, the window falls back to
the normal Windows title bar and the page hides its own buttons.
"""

from __future__ import annotations

import ctypes
import logging
import sys
from typing import Optional

log = logging.getLogger(__name__)

_WS_THICKFRAME, _WS_SYSMENU = 0x00040000, 0x00080000
_WS_MINIMIZEBOX, _WS_MAXIMIZEBOX = 0x00020000, 0x00010000
_GWL_STYLE = -16
_WM_NCCALCSIZE, _WM_GETMINMAXINFO, _WM_NCDESTROY = 0x0083, 0x0024, 0x0082
_WM_SYSCOMMAND, _WM_NCLBUTTONDOWN, _HTCAPTION = 0x0112, 0x00A1, 2
_SC_SIZE, _SC_MINIMIZE, _SC_MAXIMIZE, _SC_RESTORE, _SC_CLOSE = 0xF000, 0xF020, 0xF030, 0xF120, 0xF060
_SWP_FRAME_ONLY = 0x0001 | 0x0002 | 0x0004 | 0x0020   # no size/move/z-order, frame changed
_DWMWA_WINDOW_CORNER_PREFERENCE, _DWMWCP_ROUND = 33, 2

# The page's top grips -> WMSZ_* edge codes for SC_SIZE.
TOP_EDGES = {"top": 3, "topleft": 4, "topright": 5}
WINDOW_ACTIONS = ("minimize", "toggle", "close")

# Set once WebView2 has agreed to treat `app-region: drag` as a title bar.
_native_drag = False
_patched = False


def enable_drag_regions() -> None:
    """Switch on WebView2's non-client regions before the page loads.

    pywebview creates the WebView2 settings and navigates in one handler, so
    the setting is slipped in just ahead of it. Older WebView2 runtimes don't
    have it; the page then drags the window through `begin_drag` instead.
    """
    global _patched
    if _patched or sys.platform != "win32":
        return
    try:
        from webview.platforms import edgechromium
    except Exception:
        log.debug("WebView2 platform unavailable", exc_info=True)
        return
    original = edgechromium.EdgeChrome.on_webview_ready

    def on_webview_ready(self, sender, args):
        global _native_drag
        try:
            if args.IsSuccess:
                sender.CoreWebView2.Settings.IsNonClientRegionSupportEnabled = True
                _native_drag = True
        except Exception:
            log.debug("WebView2 has no drag regions; using the fallback", exc_info=True)
        return original(self, sender, args)

    edgechromium.EdgeChrome.on_webview_ready = on_webview_ready
    _patched = True


if sys.platform == "win32":
    from ctypes import wintypes

    _user32 = ctypes.windll.user32
    _comctl32 = ctypes.windll.comctl32
    _dwmapi = ctypes.windll.dwmapi
    _LRESULT = ctypes.c_ssize_t
    _SUBCLASSPROC = ctypes.WINFUNCTYPE(_LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM,
                                       wintypes.LPARAM, ctypes.c_size_t, ctypes.c_size_t)
    _comctl32.SetWindowSubclass.argtypes = [wintypes.HWND, _SUBCLASSPROC, ctypes.c_size_t, ctypes.c_size_t]
    _comctl32.SetWindowSubclass.restype = wintypes.BOOL
    _comctl32.RemoveWindowSubclass.argtypes = [wintypes.HWND, _SUBCLASSPROC, ctypes.c_size_t]
    _comctl32.DefSubclassProc.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _comctl32.DefSubclassProc.restype = _LRESULT
    _user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _user32.SendMessageW.restype = _LRESULT
    _user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
    _user32.IsZoomed.argtypes = [wintypes.HWND]
    _user32.GetDpiForWindow.argtypes = [wintypes.HWND]
    _user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    _user32.MonitorFromWindow.restype = wintypes.HMONITOR


class WindowFrame:
    """Owns the borderless window's behaviour. Hook `install` to before_show."""

    def __init__(self, width: int, height: int) -> None:
        self.width, self.height = width, height   # logical pixels
        self.custom = False      # True once the custom title bar is in place
        self._window = None
        self._hwnd = 0
        self._proc = None        # the ctypes callback; must stay alive

    # --- set-up (runs on the window's thread, before it is shown) ---------

    def install(self, window) -> None:
        self._window = window
        form = window.native
        self._hwnd = form.Handle.ToInt32()
        try:
            self._make_borderless_but_sizable()
            self.custom = True
        except Exception:
            log.warning("Custom title bar unavailable; using the Windows one", exc_info=True)
            self.custom = False
            try:
                import System.Windows.Forms as WinForms  # noqa: N813
                form.FormBorderStyle = WinForms.FormBorderStyle.Sizable
            except Exception:
                log.debug("Could not restore the Windows frame", exc_info=True)
        # Taking the frame off keeps the old inner size, so set the size again.
        try:
            from System.Drawing import Size
            scale = (_user32.GetDpiForWindow(self._hwnd) or 96) / 96
            form.Size = Size(int(self.width * scale), int(self.height * scale))
        except Exception:
            log.debug("Could not size the window", exc_info=True)

    def _make_borderless_but_sizable(self) -> None:
        hwnd = self._hwnd
        proc = _SUBCLASSPROC(self._window_proc)
        if not _comctl32.SetWindowSubclass(hwnd, proc, 1, 0):
            raise OSError("SetWindowSubclass failed")
        self._proc = proc
        style = _user32.GetWindowLongW(hwnd, _GWL_STYLE)
        _user32.SetWindowLongW(hwnd, _GWL_STYLE, style | _WS_THICKFRAME | _WS_SYSMENU
                               | _WS_MINIMIZEBOX | _WS_MAXIMIZEBOX)
        _user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, _SWP_FRAME_ONLY)
        corner = ctypes.c_int(_DWMWCP_ROUND)   # Windows 11 rounded corners
        _dwmapi.DwmSetWindowAttribute(hwnd, _DWMWA_WINDOW_CORNER_PREFERENCE,
                                      ctypes.byref(corner), ctypes.sizeof(corner))

    def _window_proc(self, hwnd, msg, wparam, lparam, _id, _data):
        if msg == _WM_NCCALCSIZE and wparam:
            if _user32.IsZoomed(hwnd):
                return 0   # sized to the work area exactly: all of it is page
            top = ctypes.c_long.from_address(lparam + 4).value   # rgrc[0].top
            result = _comctl32.DefSubclassProc(hwnd, msg, wparam, lparam)
            ctypes.c_long.from_address(lparam + 4).value = top    # no top border
            return result
        if msg == _WM_GETMINMAXINFO:
            result = _comctl32.DefSubclassProc(hwnd, msg, wparam, lparam)
            try:
                _fit_maximized_to_work_area(hwnd, lparam)
            except Exception:
                log.debug("Could not size the maximized window", exc_info=True)
            return result
        if msg == _WM_NCDESTROY:
            _comctl32.RemoveWindowSubclass(hwnd, self._proc, 1)
        return _comctl32.DefSubclassProc(hwnd, msg, wparam, lparam)

    # --- asked for by the page --------------------------------------------

    def state(self) -> dict:
        maximized = bool(self._hwnd) and bool(_user32.IsZoomed(self._hwnd))
        return {"custom": self.custom, "nativeDrag": _native_drag, "maximized": maximized}

    def control(self, action: str) -> None:
        """Minimize, maximize/restore or close, exactly as the Windows buttons do."""
        if not self._hwnd:
            return
        if action == "toggle":
            command = _SC_RESTORE if _user32.IsZoomed(self._hwnd) else _SC_MAXIMIZE
        else:
            command = {"minimize": _SC_MINIMIZE, "close": _SC_CLOSE}[action]
        _user32.PostMessageW(self._hwnd, _WM_SYSCOMMAND, command, 0)

    def begin_resize(self, edge: str) -> None:
        """Hand a top-edge drag over to Windows' own resize loop."""
        code = TOP_EDGES[edge]
        self._on_window_thread(lambda: (
            _user32.ReleaseCapture(),
            _user32.SendMessageW(self._hwnd, _WM_SYSCOMMAND, _SC_SIZE | code, 0)))

    def begin_drag(self) -> None:
        """Fallback move for WebView2 runtimes without drag regions."""
        self._on_window_thread(lambda: (
            _user32.ReleaseCapture(),
            _user32.SendMessageW(self._hwnd, _WM_NCLBUTTONDOWN, _HTCAPTION, 0)))

    def _on_window_thread(self, fn) -> None:
        if not (self.custom and self._window is not None):
            return
        from System import Action
        self._window.native.Invoke(Action(fn))


def _fit_maximized_to_work_area(hwnd, lparam) -> None:
    """Maximize onto the monitor's work area instead of over the taskbar."""
    info = (ctypes.c_long * 10)()      # MONITORINFO: size, rcMonitor, rcWork, flags
    info[0] = ctypes.sizeof(info)
    if not _user32.GetMonitorInfoW(_user32.MonitorFromWindow(hwnd, 2), info):
        return
    m_left, m_top, m_right, m_bottom = info[1:5]
    w_left, w_top, w_right, w_bottom = info[5:9]
    if (w_left, w_top, w_right, w_bottom) == (m_left, m_top, m_right, m_bottom):
        w_bottom -= 1   # auto-hide taskbar: don't count as a full-screen window
    points = (ctypes.c_long * 10).from_address(lparam)   # MINMAXINFO as five POINTs
    points[2], points[3] = w_right - w_left, w_bottom - w_top    # ptMaxSize
    points[4], points[5] = w_left - m_left, w_top - m_top        # ptMaxPosition


__all__ = ["WindowFrame", "enable_drag_regions", "TOP_EDGES", "WINDOW_ACTIONS"]
