"""A small themed date picker — a mini month calendar in a popup.

`DatePicker(parent, fonts, initial).result` is the chosen `date`, or None if
cancelled. Use it modally with `parent.wait_window(picker)`.
"""

from __future__ import annotations

import calendar as _calendar
import tkinter as tk
from datetime import date
from typing import Optional

from . import theme as t
from .widgets import Card, PillButton

_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


class DatePicker(tk.Toplevel):
    """A month calendar you click a day on."""

    WIDTH = 300
    CELL_H = 30
    HEADER_H = 24

    def __init__(self, parent, fonts, initial: Optional[date] = None):
        super().__init__(parent, bg=t.C.BORDER_STRONG)
        self.result: Optional[date] = None
        self._fonts = fonts
        self._selected = initial or date.today()
        self._month = self._selected.replace(day=1)

        self.overrideredirect(True)
        self.transient(parent)
        self.resizable(False, False)

        self._pad = 18
        card = Card(self, radius=t.RADIUS, padx=18, pady=self._pad,
                    page=t.C.BORDER_STRONG)
        card.pack(fill="both", expand=True, padx=1, pady=1)
        self._card = card
        fill = card.fill

        head = tk.Frame(card.body, bg=fill)
        head.pack(fill="x")
        self._month_label = tk.Label(head, text="", font=fonts.body_bold,
                                     bg=fill, fg=t.C.TEXT)
        self._month_label.pack(side="left")
        PillButton(head, "›", fonts.body_bold, command=lambda: self._shift(1),
                   fill=t.C.CARD_SOFT, fg=t.C.TEXT_MUTED, hover=t.C.CARD_HOVER,
                   page=fill, padx=11, height=26).pack(side="right")
        PillButton(head, "‹", fonts.body_bold, command=lambda: self._shift(-1),
                   fill=t.C.CARD_SOFT, fg=t.C.TEXT_MUTED, hover=t.C.CARD_HOVER,
                   page=fill, padx=11, height=26).pack(side="right", padx=(0, 6))

        self._grid = tk.Canvas(card.body, height=self.HEADER_H + 6 * self.CELL_H,
                               bg=fill, highlightthickness=0, bd=0)
        self._grid.pack(fill="x", pady=(10, 0))
        self._grid.bind("<Configure>", lambda _e: self._draw())
        self._grid.bind("<Button-1>", self._on_click)

        buttons = tk.Frame(card.body, bg=fill)
        buttons.pack(fill="x", pady=(14, 0))
        PillButton(buttons, "Set", fonts.small_bold, command=self._accept,
                   fill=t.C.ACCENT, fg=t.C.ON_ACCENT, hover=t.C.ACCENT_HOVER,
                   page=fill, height=33).pack(side="right")
        PillButton(buttons, "Cancel", fonts.small_bold, command=self._cancel,
                   fill=t.C.CARD_SOFT, fg=t.C.TEXT_MUTED, hover=t.C.CARD_HOVER,
                   page=fill, height=33).pack(side="right", padx=(0, 8))
        PillButton(buttons, "Today", fonts.small_bold, command=self._go_today,
                   fill=t.C.CARD_SOFT, fg=t.C.TEXT_MUTED, hover=t.C.CARD_HOVER,
                   page=fill, height=33).pack(side="left")

        self.bind("<Escape>", lambda _e: self._cancel())
        self.protocol("WM_DELETE_WINDOW", self._cancel)
        self._refresh_label()

        try:
            self.update()
            self._place_over(parent)
            self.lift()
            self.attributes("-topmost", True)
            self.grab_set()
            self.focus_force()
        except tk.TclError:
            pass

    # --- month navigation -------------------------------------------------

    def _weeks(self):
        return _calendar.Calendar(firstweekday=0).monthdatescalendar(
            self._month.year, self._month.month)

    def _shift(self, delta: int):
        month = self._month.month - 1 + delta
        year = self._month.year + month // 12
        self._month = date(year, month % 12 + 1, 1)
        self._refresh_label()

    def _go_today(self):
        self._selected = date.today()
        self._month = self._selected.replace(day=1)
        self._refresh_label()

    def _refresh_label(self):
        self._month_label.configure(text=self._month.strftime("%B %Y"))
        self._draw()

    # --- drawing ----------------------------------------------------------

    def _draw(self):
        self._grid.delete("all")
        width = self._grid.winfo_width()
        if width <= 1:
            return
        cell_w = width / 7
        today = date.today()

        for column, name in enumerate(_WEEKDAYS):
            self._grid.create_text(column * cell_w + cell_w / 2,
                                   self.HEADER_H / 2, text=name.upper(),
                                   font=self._fonts.caption, fill=t.C.TEXT_FAINT)

        for r, week in enumerate(self._weeks()):
            for c, day in enumerate(week):
                cx = c * cell_w + cell_w / 2
                cy = self.HEADER_H + r * self.CELL_H + self.CELL_H / 2
                if day == self._selected:
                    t.round_rect(self._grid, cx - cell_w / 2 + 3, cy - 13,
                                 cx + cell_w / 2 - 3, cy + 13, 9, t.C.ACCENT)
                    colour = t.C.ON_ACCENT
                elif day.month != self._month.month:
                    colour = t.C.TEXT_FAINT
                elif day == today:
                    colour = t.C.ACCENT
                else:
                    colour = t.C.TEXT
                self._grid.create_text(cx, cy, text=str(day.day),
                                       font=self._fonts.small, fill=colour)

    def _on_click(self, event):
        width = self._grid.winfo_width()
        if width <= 1:
            return
        column = int(event.x / (width / 7))
        row = int((event.y - self.HEADER_H) / self.CELL_H)
        weeks = self._weeks()
        if 0 <= row < len(weeks) and 0 <= column < 7:
            day = weeks[row][column]
            self._selected = day
            if day.month != self._month.month:
                self._month = day.replace(day=1)
            self._refresh_label()

    # --- lifecycle --------------------------------------------------------

    def _accept(self):
        self.result = self._selected
        self._close()

    def _cancel(self):
        self.result = None
        self._close()

    def _close(self):
        try:
            self.grab_release()
        except tk.TclError:
            pass
        try:
            self.destroy()
        except tk.TclError:
            pass

    def _place_over(self, parent):
        width = self.WIDTH
        height = self._card.body.winfo_reqheight() + 2 * self._pad + 2
        try:
            px, py = parent.winfo_rootx(), parent.winfo_rooty()
            pw, ph = parent.winfo_width(), parent.winfo_height()
            if pw <= 1:
                raise ValueError
        except (tk.TclError, ValueError):
            px, py = 0, 0
            pw, ph = self.winfo_screenwidth(), self.winfo_screenheight()
        x = px + (pw - width) // 2
        y = py + max(20, (ph - height) // 4)
        self.geometry(f"{width}x{height}+{max(0, x)}+{max(0, y)}")
