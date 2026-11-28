"""Reusable widgets: rounded cards, the scrolling list, progress, week strip
and a task row.

Tk has no rounded containers, so `Card` draws its background on a canvas and
puts a normal frame on top of it. Everything else is ordinary Tk widgets
sitting inside those frames.

Colours are read from the active palette when a widget is built; the window
rebuilds these widgets when the theme changes.
"""

from __future__ import annotations

import tkinter as tk
from datetime import date, timedelta
from typing import Callable, Dict, List, Optional

from ..models import Task
from . import animate
from . import theme as t

# Animated colours are rounded to a fixed grid so the corner-image cache sees
# the same shades over and over instead of a new one per frame. The grid is
# fine enough that no animation (the longest run ~11 frames at 60fps) ever
# repeats a shade across consecutive frames, so the eye reads it as a smooth
# blend rather than a handful of visible steps.
_COLOUR_STEPS = 20


def _step(amount: float) -> float:
    return round(amount * _COLOUR_STEPS) / _COLOUR_STEPS


def _is_descendant(widget, ancestor) -> bool:
    """True if `widget` is `ancestor` or sits inside it."""
    while widget is not None:
        if widget is ancestor:
            return True
        widget = getattr(widget, "master", None)
    return False


class Card(tk.Frame):
    """A rounded panel. Put content in `.body`.

    With `autosize` the card grows to fit its contents; without it the card
    fills whatever space its parent gives it (used for the scrolling list).
    """

    def __init__(self, master, radius: int = t.RADIUS, padx: int = 18,
                 pady: int = 16, autosize: bool = True,
                 fill: Optional[str] = None, page: Optional[str] = None):
        self._radius = radius
        self._padx, self._pady = padx, pady
        self._autosize = autosize
        self._fill = fill or t.C.CARD
        self._page = page or t.C.BG

        super().__init__(master, bg=self._page, highlightthickness=0, bd=0)
        self._canvas = tk.Canvas(self, bg=self._page, highlightthickness=0, bd=0)
        self._canvas.pack(fill="both", expand=True)

        self.body = tk.Frame(self._canvas, bg=self._fill)
        self._window = self._canvas.create_window(padx, pady, window=self.body,
                                                  anchor="nw")
        self._canvas.bind("<Configure>", self._on_canvas)
        if autosize:
            self.body.bind("<Configure>", self._on_body)

    def _on_canvas(self, event):
        self._canvas.itemconfigure(self._window,
                                   width=max(1, event.width - 2 * self._padx))
        if not self._autosize:
            self._canvas.itemconfigure(self._window,
                                       height=max(1, event.height - 2 * self._pady))
        self._draw()

    def _on_body(self, _event=None):
        needed = self.body.winfo_reqheight() + 2 * self._pady
        if abs(self._canvas.winfo_height() - needed) > 1:
            self._canvas.configure(height=needed)

    def _draw(self):
        self._canvas.delete("cardbg")
        width = self._canvas.winfo_width()
        height = self._canvas.winfo_height()
        if width <= 2 or height <= 2:
            return
        t.round_rect(self._canvas, 0, 0, width - 1, height - 1,
                     self._radius, self._fill, tags=("cardbg",))
        self._canvas.tag_lower("cardbg")

    def set_fill(self, fill: str):
        """Repaint the card (used for row hover)."""
        self._fill = fill
        self.body.configure(bg=fill)
        self._draw()

    @property
    def fill(self) -> str:
        return self._fill

    def collapse(self, on_done=None, duration: int = 170):
        """Shrink and fade away, then call `on_done` — used when deleting."""
        if self._autosize:
            self.body.unbind("<Configure>")   # stop it re-growing mid-collapse
        start_height = max(1, self._canvas.winfo_height())
        start_fill = self._fill

        def frame(progress: float):
            self._canvas.configure(
                height=max(1, int(start_height * (1 - progress))))
            self.set_fill(t.blend(start_fill, self._page, _step(progress)))

        animate.start(self, "collapse", duration, frame, on_done,
                      animate.ease_in_out)


class NavItem(tk.Canvas):
    """One row of the left rail: a drawn icon plus a label.

    The icons are drawn rather than typed, so they don't depend on which
    symbol fonts happen to be installed.
    """

    HEIGHT = 42

    def __init__(self, master, key: str, label: str, font,
                 command: Callable[[str], None], width: int, page: str):
        super().__init__(master, width=width, height=self.HEIGHT, bg=page,
                         highlightthickness=0, bd=0, cursor="hand2")
        self._key = key
        self._label = label
        self._font = font
        self._page = page
        self._active = False
        self._hover = False
        self._colours = self._target()   # what is painted right now
        self.bind("<Button-1>", lambda _e: command(key))
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        self.bind("<Configure>", lambda _e: self._draw())
        self._draw()

    def _target(self):
        """(background, icon, label) for the current state."""
        if self._active:
            return (t.C.ACCENT_SOFT, t.C.ACCENT, t.C.TEXT)
        if self._hover:
            return (t.C.CARD_HOVER, t.C.TEXT_MUTED, t.C.TEXT)
        return (self._page, t.C.TEXT_FAINT, t.C.TEXT_MUTED)

    def set_active(self, active: bool):
        self._active = active
        self._animate_to()

    def _set_hover(self, hover: bool):
        self._hover = hover
        self._animate_to()

    def _animate_to(self, duration: int = 130):
        start = self._colours
        end = self._target()

        def frame(progress: float):
            eased = _step(progress)
            self._colours = tuple(t.blend(a, b, eased)
                                  for a, b in zip(start, end))
            self._draw()

        animate.start(self, "colour", duration, frame)

    def _draw(self):
        self.delete("all")
        width = int(self["width"])
        background, tint, text_fill = self._colours
        if background != self._page:
            t.round_rect(self, 0, 0, width, self.HEIGHT, 11, background)

        self._draw_icon(tint)
        self.create_text(48, self.HEIGHT / 2, text=self._label, anchor="w",
                         font=self._font, fill=text_fill)
        if self._active:  # a small amber marker on the left edge
            t.round_rect(self, 0, 12, 3, self.HEIGHT - 12, 1.5, t.C.ACCENT)

    def _draw_icon(self, colour: str):
        drawer = _ICON_DRAWERS.get(self._key, _draw_calendar_icon)
        rgba = t.hex_to_rgb(colour) + (255,)
        image = t.render_image(("nav-icon", self._key, colour),
                               _ICON_SIZE, _ICON_SIZE,
                               lambda d, s, rgba=rgba: drawer(d, s, rgba))
        self.create_image(26, self.HEIGHT / 2, anchor="center", image=image)


# Nav-rail icon glyphs, drawn once per (key, colour) at high resolution and
# downsampled — see `NavItem._draw_icon`. Coordinates are relative to a
# 24x24 tile centred on (12, 12), matching the icons' original hand-drawn
# geometry (each stroke used to be an offset from a 26, HEIGHT/2 centre).
_ICON_SIZE = 24
_ICON_CENTRE = _ICON_SIZE // 2


def _draw_home_icon(draw, scale, rgba):
    c, w = _ICON_CENTRE * scale, 2 * scale
    draw.line([(c - 9 * scale, c - 1 * scale), (c, c - 9 * scale),
               (c + 9 * scale, c - 1 * scale)], fill=rgba, width=w, joint="curve")
    draw.rectangle((c - 6 * scale, c - 1 * scale, c + 6 * scale, c + 8 * scale),
                   outline=rgba, width=w)


def _draw_tasks_icon(draw, scale, rgba):
    c, w = _ICON_CENTRE * scale, 2 * scale
    draw.line([(c - 9 * scale, c - 5 * scale), (c - 6 * scale, c - 2 * scale),
               (c - 1 * scale, c - 8 * scale)], fill=rgba, width=w, joint="curve")
    draw.line([(c + 2 * scale, c - 4 * scale), (c + 9 * scale, c - 4 * scale)],
              fill=rgba, width=w)
    draw.line([(c - 9 * scale, c + 5 * scale), (c - 6 * scale, c + 8 * scale),
               (c - 1 * scale, c + 2 * scale)], fill=rgba, width=w, joint="curve")
    draw.line([(c + 2 * scale, c + 6 * scale), (c + 9 * scale, c + 6 * scale)],
              fill=rgba, width=w)


def _draw_calendar_icon(draw, scale, rgba):
    c, w = _ICON_CENTRE * scale, 2 * scale
    draw.rectangle((c - 8 * scale, c - 6 * scale, c + 8 * scale, c + 8 * scale),
                   outline=rgba, width=w)
    draw.line([(c - 8 * scale, c - 1 * scale), (c + 8 * scale, c - 1 * scale)],
              fill=rgba, width=w)
    draw.line([(c - 4 * scale, c - 9 * scale), (c - 4 * scale, c - 5 * scale)],
              fill=rgba, width=w)
    draw.line([(c + 4 * scale, c - 9 * scale), (c + 4 * scale, c - 5 * scale)],
              fill=rgba, width=w)


def _draw_resources_icon(draw, scale, rgba):
    # A folder: a small tab, then the body below it.
    c, w = _ICON_CENTRE * scale, 2 * scale
    draw.line([(c - 9 * scale, c - 5 * scale), (c - 2 * scale, c - 5 * scale),
               (c, c - 2 * scale), (c + 9 * scale, c - 2 * scale)],
              fill=rgba, width=w, joint="curve")
    draw.rectangle((c - 9 * scale, c - 2 * scale, c + 9 * scale, c + 7 * scale),
                   outline=rgba, width=w)


def _draw_exams_icon(draw, scale, rgba):
    # A graduation cap: the diamond board, a base under it, and a tassel.
    c, w, s = _ICON_CENTRE * scale, 2 * scale, scale
    draw.line([(c, c - 8 * s), (c + 10 * s, c - 3 * s), (c, c + 2 * s),
               (c - 10 * s, c - 3 * s), (c, c - 8 * s)],
              fill=rgba, width=w, joint="curve")
    draw.line([(c - 5 * s, c), (c - 5 * s, c + 5 * s), (c + 5 * s, c + 5 * s),
               (c + 5 * s, c)], fill=rgba, width=w, joint="curve")
    draw.line([(c + 10 * s, c - 3 * s), (c + 10 * s, c + 4 * s)],
              fill=rgba, width=w)


def _draw_notes_icon(draw, scale, rgba):
    # A note page with a folded bottom-right corner and two lines of text.
    c, w, s = _ICON_CENTRE * scale, 2 * scale, scale
    draw.line([(c - 8 * s, c - 8 * s), (c + 8 * s, c - 8 * s),
               (c + 8 * s, c + 3 * s), (c + 3 * s, c + 8 * s),
               (c - 8 * s, c + 8 * s), (c - 8 * s, c - 8 * s)],
              fill=rgba, width=w, joint="curve")
    draw.line([(c + 8 * s, c + 3 * s), (c + 3 * s, c + 3 * s),
               (c + 3 * s, c + 8 * s)], fill=rgba, width=w, joint="curve")
    draw.line([(c - 5 * s, c - 3 * s), (c + 4 * s, c - 3 * s)], fill=rgba, width=w)
    draw.line([(c - 5 * s, c + 1 * s), (c + 1 * s, c + 1 * s)], fill=rgba, width=w)


_ICON_DRAWERS = {"home": _draw_home_icon, "tasks": _draw_tasks_icon,
                 "calendar": _draw_calendar_icon,
                 "resources": _draw_resources_icon,
                 "exams": _draw_exams_icon,
                 "notes": _draw_notes_icon}


class NavRail(tk.Frame):
    """The left-hand navigation panel."""

    WIDTH = 186

    def __init__(self, master, items, active: str,
                 on_select: Callable[[str], None], fonts: t.Fonts):
        super().__init__(master, bg=t.C.CARD, width=self.WIDTH)
        self.pack_propagate(False)

        brand = tk.Frame(self, bg=t.C.CARD)
        brand.pack(fill="x", padx=16, pady=(22, 18))
        mark = tk.Canvas(brand, width=26, height=26, bg=t.C.CARD,
                         highlightthickness=0, bd=0)
        mark.pack(side="left")
        mark.create_image(0, 0, anchor="nw", image=t.logo_image(26))
        tk.Label(brand, text="PAME", font=fonts.body_bold, bg=t.C.CARD,
                 fg=t.C.TEXT).pack(side="left", padx=(10, 0))

        self._items = {}
        for key, label in items:
            item = NavItem(self, key, label, fonts.body, on_select,
                           width=self.WIDTH - 24, page=t.C.CARD)
            item.pack(padx=12, pady=(0, 4))
            self._items[key] = item
        self.set_active(active)

    def set_active(self, key: str):
        for item_key, item in self._items.items():
            item.set_active(item_key == key)


class PillButton(tk.Canvas):
    """A rounded pill-shaped button drawn on a canvas."""

    def __init__(self, master, text: str, font, command: Callable[[], None],
                 fill: str, fg: str, hover: Optional[str] = None,
                 page: Optional[str] = None, padx: int = 16, height: int = 32):
        self._page = page or master.cget("bg")
        self._text = text
        self._font = font
        self._fill = fill
        self._fg = fg
        self._hover = hover or fill
        self._active = False
        self._current = fill      # the colour actually painted right now

        width = font.measure(text) + 2 * padx
        super().__init__(master, width=width, height=height, bg=self._page,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.bind("<Button-1>", lambda _e: command())
        self.bind("<Enter>", lambda _e: self._set_active(True))
        self.bind("<Leave>", lambda _e: self._set_active(False))
        self.bind("<Configure>", lambda _e: self._draw())
        self._draw()

    def _set_active(self, active: bool):
        self._active = active
        start = self._current
        end = self._hover if active else self._fill

        def frame(progress: float):
            self._current = t.blend(start, end, _step(progress))
            self._draw()

        animate.start(self, "colour", 120, frame)

    def restyle(self, fill: str, fg: str, hover: Optional[str] = None):
        """Change the colours, e.g. when a filter becomes the selected one."""
        start = self._current
        self._fill, self._fg = fill, fg
        self._hover = hover or fill

        def frame(progress: float):
            self._current = t.blend(start, fill, _step(progress))
            self._draw()

        animate.start(self, "colour", 160, frame)

    def set_text(self, text: str):
        """Change the label (kept the same width, so use for equal-length text)."""
        self._text = text
        self._draw()

    def _draw(self):
        self.delete("all")
        width = int(self["width"])
        height = int(self["height"])
        t.round_rect(self, 0, 0, width, height, height / 2, self._current)
        self.create_text(width / 2, height / 2, text=self._text,
                         font=self._font, fill=self._fg)


class SlimScrollbar(tk.Canvas):
    """A thin rounded scrollbar. Tk's own one ignores colours on Windows."""

    WIDTH = 6

    def __init__(self, master, command, page: str):
        super().__init__(master, width=self.WIDTH, bg=page,
                         highlightthickness=0, bd=0)
        self._command = command
        self._first, self._last = 0.0, 1.0
        self._drag_origin: Optional[float] = None
        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Button-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", lambda _e: self._end_drag())
        self.bind("<Enter>", lambda _e: self._draw(hover=True))
        self.bind("<Leave>", lambda _e: self._draw())

    def set(self, first, last):
        self._first, self._last = float(first), float(last)
        self._draw()

    def _draw(self, hover: bool = False):
        self.delete("all")
        height = self.winfo_height()
        if height <= 1:
            return
        top = self._first * height
        bottom = max(self._last * height, top + 24)  # keep a grabbable thumb
        colour = t.C.BORDER_STRONG if hover else t.C.BORDER
        t.round_rect(self, 1, top, self.WIDTH - 1, min(bottom, height),
                     (self.WIDTH - 2) / 2, colour)

    def _on_press(self, event):
        height = max(1, self.winfo_height())
        thumb_top = self._first * height
        thumb_bottom = self._last * height
        if thumb_top <= event.y <= thumb_bottom:
            self._drag_origin = event.y - thumb_top     # grab where clicked
        else:
            span = thumb_bottom - thumb_top
            self._command("moveto", max(0.0, (event.y - span / 2) / height))
            self._drag_origin = span / 2

    def _on_drag(self, event):
        if self._drag_origin is None:
            return
        height = max(1, self.winfo_height())
        self._command("moveto", max(0.0, (event.y - self._drag_origin) / height))

    def _end_drag(self):
        self._drag_origin = None


class ScrollFrame(tk.Frame):
    """A vertically scrolling container. Put children in `.body`."""

    def __init__(self, master, bg: Optional[str] = None, **kwargs):
        background = bg or t.C.CARD
        super().__init__(master, bg=background, **kwargs)

        self._canvas = tk.Canvas(self, bg=background, highlightthickness=0, bd=0)
        self._bar = SlimScrollbar(self, command=self._canvas.yview,
                                  page=background)
        self._canvas.configure(yscrollcommand=self._on_scroll)

        self._canvas.pack(side="left", fill="both", expand=True)
        self._bar.pack(side="right", fill="y", padx=(6, 0))

        self.body = tk.Frame(self._canvas, bg=background)
        self._window = self._canvas.create_window((0, 0), window=self.body,
                                                  anchor="nw")

        self.body.bind("<Configure>", self._on_body_configure)
        self._canvas.bind("<Configure>", self._on_canvas_configure)
        self._canvas.bind("<Enter>", lambda _e: self._bind_wheel())
        self._canvas.bind("<Leave>", lambda _e: self._unbind_wheel())
        self.bind("<Destroy>", lambda _e: self._unbind_wheel())

    def _on_scroll(self, first, last):
        if float(first) <= 0.0 and float(last) >= 1.0:
            self._bar.pack_forget()  # hide it entirely when everything fits
        else:
            self._bar.pack(side="right", fill="y", padx=(6, 0))
        self._bar.set(first, last)

    def _on_body_configure(self, _event=None):
        self._canvas.configure(scrollregion=self._canvas.bbox("all"))

    def _on_canvas_configure(self, event):
        self._canvas.itemconfigure(self._window, width=event.width)

    def _bind_wheel(self):
        self._canvas.bind_all("<MouseWheel>", self._on_wheel)

    def _unbind_wheel(self):
        self._canvas.unbind_all("<MouseWheel>")

    def _on_wheel(self, event):
        if self._bar.winfo_ismapped():
            self._canvas.yview_scroll(int(-event.delta / 120), "units")

    def to_top(self):
        self._canvas.yview_moveto(0.0)


class ProgressPanel:
    """Percentage, bar and four counters. Builds into an existing frame."""

    def __init__(self, parent: tk.Frame, fonts: t.Fonts):
        self._fonts = fonts
        self._ratio = 0.0     # where the bar is heading
        self._shown = 0.0     # where it is right now, mid-animation
        bg = parent.cget("bg")

        top = tk.Frame(parent, bg=bg)
        top.pack(fill="x")

        self._percent = tk.Label(top, text="0%", font=fonts.percent,
                                 bg=bg, fg=t.C.ACCENT)
        self._percent.pack(side="left")

        right = tk.Frame(top, bg=bg)
        right.pack(side="left", fill="x", expand=True, padx=(14, 0))
        self._summary = tk.Label(right, text="", font=fonts.small, bg=bg,
                                 fg=t.C.TEXT_MUTED, anchor="w", justify="left")
        self._summary.pack(fill="x", pady=(6, 8))
        self._bar = tk.Canvas(right, height=8, bg=bg, highlightthickness=0, bd=0)
        self._bar.pack(fill="x")
        self._bar.bind("<Configure>", lambda _e: self._draw_bar())

        tiles = tk.Frame(parent, bg=bg)
        tiles.pack(fill="x", pady=(16, 0))
        self._tiles: Dict[str, tk.Label] = {}
        specs = [
            ("total", "TOTAL", t.C.TEXT),
            ("open", "IN PROGRESS", t.C.ACCENT),
            ("done", "COMPLETED", t.C.SUCCESS),
            ("overdue", "OVERDUE", t.C.DANGER),
        ]
        for column, (key, caption, colour) in enumerate(specs):
            tiles.columnconfigure(column, weight=1, uniform="tile")
            tile = tk.Frame(tiles, bg=bg)
            tile.grid(row=0, column=column, sticky="ew")
            value = tk.Label(tile, text="0", font=fonts.stat, bg=bg, fg=colour)
            value.pack(anchor="w")
            tk.Label(tile, text=caption, font=fonts.caption, bg=bg,
                     fg=t.C.TEXT_FAINT).pack(anchor="w", pady=(1, 0))
            self._tiles[key] = value

    def update_stats(self, total: int, done: int, overdue: int) -> None:
        open_count = total - done
        previous = self._shown
        self._ratio = (done / total) if total else 0.0

        # Slide the bar and count the percentage up rather than jumping.
        def frame(progress: float):
            self._shown = previous + (self._ratio - previous) * progress
            self._percent.configure(text=f"{round(self._shown * 100)}%")
            self._draw_bar()

        animate.start(self._bar, "fill", 420, frame)
        if total == 0:
            self._summary.configure(text="No tasks yet — add your first one below.")
        elif done == total:
            self._summary.configure(text=f"All {total} task(s) complete. "
                                         "Nicely done.")
        else:
            self._summary.configure(text=f"{done} of {total} complete · "
                                         f"{open_count} still to go")

        self._tiles["total"].configure(text=str(total))
        self._tiles["open"].configure(text=str(open_count))
        self._tiles["done"].configure(text=str(done))
        self._tiles["overdue"].configure(text=str(overdue))
        self._draw_bar()

    def _draw_bar(self):
        self._bar.delete("all")
        width = self._bar.winfo_width()
        if width <= 1:
            return
        t.round_rect(self._bar, 0, 0, width, 8, 4, t.C.TRACK)
        filled = width * self._shown
        if filled >= 4:
            colour = t.C.SUCCESS if self._shown >= 1.0 else t.C.ACCENT
            t.round_rect(self._bar, 0, 0, filled, 8, 4, colour)


class WeekStrip:
    """Seven days from today, each showing how many tasks are due.

    Clicking a day filters the list to that date; clicking it again clears.
    """

    CELL_WIDTH = 40
    CELL_HEIGHT = 62

    def __init__(self, parent: tk.Frame, fonts: t.Fonts,
                 on_pick: Callable[[Optional[date]], None]):
        self._fonts = fonts
        self._on_pick = on_pick
        self._selected: Optional[date] = None
        self._counts: Dict[date, int] = {}
        bg = parent.cget("bg")

        self._canvas = tk.Canvas(parent, height=self.CELL_HEIGHT, bg=bg,
                                 highlightthickness=0, bd=0)
        self._canvas.pack(fill="x")
        self._canvas.bind("<Configure>", lambda _e: self._draw())
        self._canvas.bind("<Button-1>", self._on_click)
        self._canvas.bind("<Motion>", self._on_motion)
        self._canvas.bind("<Leave>", lambda _e: self._set_hover(None))
        self._hover: Optional[date] = None
        self._days = [date.today() + timedelta(days=offset) for offset in range(7)]

    def update(self, counts: Dict[date, int], selected: Optional[date]):
        self._days = [date.today() + timedelta(days=offset) for offset in range(7)]
        self._counts = counts
        self._selected = selected
        self._draw()

    # --- geometry ---------------------------------------------------------

    def _slot_width(self) -> float:
        return max(1.0, self._canvas.winfo_width() / len(self._days))

    def _day_at(self, x: float) -> Optional[date]:
        index = int(x // self._slot_width())
        if 0 <= index < len(self._days):
            return self._days[index]
        return None

    def _on_click(self, event):
        day = self._day_at(event.x)
        if day is None:
            return
        self._on_pick(None if day == self._selected else day)

    def _on_motion(self, event):
        self._set_hover(self._day_at(event.x))

    def _set_hover(self, day: Optional[date]):
        if day != self._hover:
            self._hover = day
            self._canvas.configure(cursor="hand2" if day else "")
            self._draw()

    # --- painting ---------------------------------------------------------

    def _draw(self):
        self._canvas.delete("all")
        width = self._canvas.winfo_width()
        if width <= 1:
            return
        slot = self._slot_width()
        today = date.today()

        for index, day in enumerate(self._days):
            x1 = index * slot + 2
            x2 = x1 + slot - 4
            selected = day == self._selected
            hovered = day == self._hover

            if selected:
                t.round_rect(self._canvas, x1, 0, x2, self.CELL_HEIGHT, 12,
                             t.C.ACCENT)
                label_fg = t.C.ON_ACCENT
                number_fg = t.C.ON_ACCENT
            else:
                if hovered:
                    t.round_rect(self._canvas, x1, 0, x2, self.CELL_HEIGHT,
                                 12, t.C.CARD_HOVER)
                label_fg = t.C.TEXT_FAINT
                number_fg = t.C.ACCENT if day == today else t.C.TEXT

            centre = (x1 + x2) / 2
            self._canvas.create_text(centre, 15, text=day.strftime("%a")[:3],
                                     font=self._fonts.caption, fill=label_fg)
            self._canvas.create_text(centre, 34, text=str(day.day),
                                     font=self._fonts.day, fill=number_fg)

            count = self._counts.get(day, 0)
            if count:
                dot_fill = t.C.ON_ACCENT if selected else t.C.ACCENT
                self._canvas.create_text(centre, 50, text="•" * min(count, 3),
                                         font=self._fonts.small, fill=dot_fill)


# The task-row checkmark, drawn once per (state, colour) — see
# `TaskRow._draw_check`. A 22x22 tile matching the check canvas exactly, so
# the image can simply be stamped at its origin.
def _draw_check_done(draw, scale, fill_rgba, tick_rgba):
    draw.ellipse((2 * scale, 2 * scale, 20 * scale, 20 * scale), fill=fill_rgba)
    draw.line([(7 * scale, 11 * scale), (10 * scale, 14 * scale),
               (15 * scale, 8 * scale)], fill=tick_rgba, width=2 * scale,
              joint="curve")


def _draw_check_empty(draw, scale, outline_rgba):
    draw.ellipse((2 * scale, 2 * scale, 20 * scale, 20 * scale),
                 outline=outline_rgba, width=2 * scale)


class TaskRow(Card):
    """One task: a tick circle, the title, an optional note, a pill, a ✕."""

    def __init__(self, master, task: Task, fonts: t.Fonts,
                 on_toggle: Callable[[Task], None],
                 on_delete: Callable[[Task], None]):
        super().__init__(master, radius=t.ROW_RADIUS, padx=14, pady=11,
                         fill=t.C.CARD_SOFT, page=t.C.CARD)
        self._task = task
        self._fonts = fonts
        self._on_toggle = on_toggle
        self._on_delete = on_delete

        row = self.body
        self._check = tk.Canvas(row, width=22, height=22, bg=self.fill,
                                highlightthickness=0, bd=0, cursor="hand2")
        self._check.pack(side="left", anchor="n")
        self._draw_check()
        self._check.bind("<Button-1>", lambda _e: self._on_toggle(self._task))

        self._delete = tk.Label(row, text="✕", font=fonts.small, bg=self.fill,
                                fg=t.C.TEXT_FAINT, cursor="hand2", padx=6)
        self._delete.pack(side="right", anchor="n")
        self._delete.bind("<Button-1>",
                          lambda _e: self._on_delete(self._task, self))
        self._delete.bind("<Enter>", lambda _e: self._delete.configure(fg=t.C.DANGER))
        self._delete.bind("<Leave>",
                          lambda _e: self._delete.configure(fg=t.C.TEXT_FAINT))

        pill_text, pill_fg, pill_bg = self._pill_style()
        self._pill = tk.Label(row, text=pill_text, font=fonts.pill,
                              bg=pill_bg, fg=pill_fg, padx=10, pady=4)
        self._pill.pack(side="right", anchor="n", padx=(10, 6))

        block = tk.Frame(row, bg=self.fill)
        block.pack(side="left", fill="x", expand=True, padx=(12, 8))
        self._block = block

        self._title = tk.Label(
            block, text=task.title,
            font=fonts.task_done if task.done else fonts.task,
            bg=self.fill, fg=t.C.TEXT_FAINT if task.done else t.C.TEXT,
            anchor="w", justify="left", cursor="hand2",
        )
        self._title.pack(fill="x")
        self._title.bind("<Button-1>", lambda _e: self._on_toggle(self._task))

        self._note = None
        if task.description:
            self._note = tk.Label(
                block, text=task.description, font=fonts.note, bg=self.fill,
                fg=t.C.TEXT_FAINT if task.done else t.C.TEXT_MUTED,
                anchor="w", justify="left",
            )
            self._note.pack(fill="x", pady=(3, 0))
            block.bind("<Configure>", self._rewrap)

        for widget in (row, block, self._title, self._check):
            widget.bind("<Enter>", self._enter, add="+")
            widget.bind("<Leave>", self._leave, add="+")
        if self._note is not None:
            self._note.bind("<Enter>", self._enter, add="+")
            self._note.bind("<Leave>", self._leave, add="+")

    # --- appearance -------------------------------------------------------

    def _rewrap(self, event):
        if self._note is not None and event.width > 40:
            self._note.configure(wraplength=event.width - 8)

    def _draw_check(self, hover: bool = False):
        self._check.delete("all")
        if self._task.done:
            fill_rgba = t.hex_to_rgb(t.C.SUCCESS) + (255,)
            tick_rgba = t.hex_to_rgb(t.C.CARD) + (255,)
            image = t.render_image(
                ("check-done", t.C.SUCCESS, t.C.CARD), 22, 22,
                lambda d, s: _draw_check_done(d, s, fill_rgba, tick_rgba))
        else:
            outline = t.C.ACCENT if hover else t.C.BORDER_STRONG
            outline_rgba = t.hex_to_rgb(outline) + (255,)
            image = t.render_image(
                ("check-empty", outline), 22, 22,
                lambda d, s: _draw_check_empty(d, s, outline_rgba))
        self._check.create_image(0, 0, anchor="nw", image=image)

    def _pill_style(self):
        """Due dates become coloured pills, most urgent first."""
        due = self._task.due_date
        if self._task.done:
            return "DONE", t.C.SUCCESS, t.C.SUCCESS_SOFT
        if due is None:
            return "SOMEDAY", t.C.TEXT_FAINT, t.C.CARD_HOVER
        delta = (due - date.today()).days
        if delta < 0:
            return f"{abs(delta)}D OVERDUE", t.C.DANGER, t.C.DANGER_SOFT
        if delta == 0:
            return "TODAY", t.C.WARN, t.C.WARN_SOFT
        if delta == 1:
            return "TOMORROW", t.C.WARN, t.C.WARN_SOFT
        if delta <= 7:
            return due.strftime("%a %d").upper(), t.C.INFO, t.C.INFO_SOFT
        return due.strftime("%d %b").upper(), t.C.TEXT_MUTED, t.C.CARD_HOVER

    def _paint(self, fill: str):
        self.set_fill(fill)
        widgets = [self._block, self._title, self._check, self._delete]
        if self._note is not None:
            widgets.append(self._note)
        for widget in widgets:
            widget.configure(bg=fill)

    def _fade_to(self, colour: str, duration: int = 120):
        start = self.fill

        def frame(progress: float):
            self._paint(t.blend(start, colour, _step(progress)))

        animate.start(self, "hover", duration, frame)

    def _enter(self, _event=None):
        self._fade_to(t.C.CARD_HOVER)
        self._draw_check(hover=not self._task.done)

    def _leave(self, event=None):
        if event is not None:
            under = self.winfo_containing(event.x_root, event.y_root)
            if _is_descendant(under, self):
                return
        self._fade_to(t.C.CARD_SOFT)
        self._draw_check()
