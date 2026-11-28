"""Small tweening helper built on Tk's `after`.

Every animation runs at roughly 60fps, eases out so it decelerates rather than
stopping dead, and can be cancelled — starting a new animation on the same
widget and property replaces the one already running instead of fighting it.
"""

from __future__ import annotations

import time
import tkinter as tk
from typing import Callable, Optional

FRAME_MS = 16  # ~60fps


def ease_out_cubic(progress: float) -> float:
    return 1 - (1 - progress) ** 3


def ease_in_out(progress: float) -> float:
    if progress < 0.5:
        return 4 * progress ** 3
    return 1 - ((-2 * progress + 2) ** 3) / 2


class Animation:
    """A running tween. Call `cancel()` to stop it where it is."""

    def __init__(self, widget: tk.Misc, duration: int,
                 on_frame: Callable[[float], None],
                 on_done: Optional[Callable[[], None]] = None,
                 easing: Callable[[float], float] = ease_out_cubic):
        self._widget = widget
        self._duration = max(1, duration) / 1000.0   # seconds
        self._on_frame = on_frame
        self._on_done = on_done
        self._easing = easing
        self._start = time.perf_counter()
        self._job: Optional[str] = None
        self._done = False
        self._tick()

    def _tick(self):
        if self._done:
            return
        try:
            if not self._widget.winfo_exists():
                self._done = True
                return
        except tk.TclError:
            self._done = True
            return

        # Measured against the wall clock rather than counted in fixed 16ms
        # steps, so a slow frame (a big render, a GC pause) makes the next
        # step jump further instead of the whole animation running long and
        # looking sluggish.
        elapsed = time.perf_counter() - self._start
        progress = min(1.0, elapsed / self._duration)
        try:
            self._on_frame(self._easing(progress))
        except tk.TclError:      # the widget went away mid-animation
            self._done = True
            return

        if progress >= 1.0:
            self._done = True
            if self._on_done is not None:
                try:
                    self._on_done()
                except tk.TclError:
                    pass
            return

        self._job = self._widget.after(FRAME_MS, self._tick)

    def cancel(self):
        self._done = True
        if self._job is not None:
            try:
                self._widget.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None


def start(widget: tk.Misc, key: str, duration: int,
          on_frame: Callable[[float], None],
          on_done: Optional[Callable[[], None]] = None,
          easing: Callable[[float], float] = ease_out_cubic) -> Animation:
    """Run an animation, replacing any earlier one with the same `key`.

    The handle is stored on the widget, so a widget can run several unrelated
    animations at once as long as they use different keys.
    """
    running = getattr(widget, "_animations", None)
    if running is None:
        running = {}
        setattr(widget, "_animations", running)

    previous = running.get(key)
    if previous is not None:
        previous.cancel()

    animation = Animation(widget, duration, on_frame, on_done, easing)
    running[key] = animation
    return animation


def stop_all(widget: tk.Misc):
    """Cancel everything running on a widget (used before destroying it)."""
    for animation in getattr(widget, "_animations", {}).values():
        animation.cancel()
