"""The Calendar view: a month grid on the left, the chosen day on the right.

The grid is drawn on a single canvas rather than built from 42 widgets — it
repaints in one pass and keeps the cells pixel-aligned at any window size.
"""

from __future__ import annotations

import calendar
import tkinter as tk
from datetime import date, timedelta
from typing import Callable, Dict, List, Optional

from ..models import Event, Task
from ..storage import StorageError
from . import theme as t
from .widgets import Card, PillButton, ScrollFrame

WEEKDAY_LABELS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def _add_months(when: date, months: int) -> date:
    index = when.month - 1 + months
    year = when.year + index // 12
    month = index % 12 + 1
    return date(year, month, 1)


class MonthGrid(tk.Canvas):
    """A month of day cells, drawn in one pass."""

    HEADER = 26        # room for the Mon..Sun labels
    MIN_CELL_HEIGHT = 52

    def __init__(self, master, fonts: t.Fonts, page: str,
                 on_pick: Callable[[date], None]):
        super().__init__(master, bg=page, highlightthickness=0, bd=0)
        self._fonts = fonts
        self._on_pick = on_pick

        self._month = date.today().replace(day=1)
        self._selected = date.today()
        self._hover: Optional[date] = None
        self._tasks_by_day: Dict[date, List[Task]] = {}
        self._events_by_day: Dict[date, List[Event]] = {}

        self.bind("<Configure>", lambda _e: self.redraw())
        self.bind("<Button-1>", self._on_click)
        self.bind("<Motion>", self._on_motion)
        self.bind("<Leave>", lambda _e: self._set_hover(None))

    # --- state ------------------------------------------------------------

    def show_month(self, first_of_month: date):
        self._month = first_of_month.replace(day=1)
        self.redraw()

    def set_selected(self, when: date):
        self._selected = when
        self.redraw()

    def set_data(self, tasks: Dict[date, List[Task]],
                 events: Dict[date, List[Event]]):
        self._tasks_by_day = tasks
        self._events_by_day = events
        self.redraw()

    @property
    def month(self) -> date:
        return self._month

    # --- geometry ---------------------------------------------------------

    def _weeks(self) -> List[List[date]]:
        """The month as whole weeks, padded with neighbouring days."""
        first = self._month
        start = first - timedelta(days=first.weekday())  # back to Monday
        total_days = calendar.monthrange(first.year, first.month)[1]
        last = first.replace(day=total_days)
        end = last + timedelta(days=6 - last.weekday())
        weeks, cursor = [], start
        while cursor <= end:
            weeks.append([cursor + timedelta(days=offset) for offset in range(7)])
            cursor += timedelta(days=7)
        return weeks

    def _cell_size(self, rows: int):
        width = max(1, self.winfo_width())
        height = max(1, self.winfo_height() - self.HEADER)
        return width / 7, max(self.MIN_CELL_HEIGHT, height / max(1, rows))

    def _day_at(self, x: float, y: float) -> Optional[date]:
        weeks = self._weeks()
        cell_w, cell_h = self._cell_size(len(weeks))
        if y < self.HEADER:
            return None
        row = int((y - self.HEADER) // cell_h)
        column = int(x // cell_w)
        if 0 <= row < len(weeks) and 0 <= column < 7:
            return weeks[row][column]
        return None

    def _on_click(self, event):
        day = self._day_at(event.x, event.y)
        if day is not None:
            self._on_pick(day)

    def _on_motion(self, event):
        self._set_hover(self._day_at(event.x, event.y))

    def _set_hover(self, day: Optional[date]):
        if day != self._hover:
            self._hover = day
            self.configure(cursor="hand2" if day else "")
            self.redraw()

    # --- painting ---------------------------------------------------------

    def redraw(self):
        self.delete("all")
        width = self.winfo_width()
        if width <= 2:
            return

        weeks = self._weeks()
        cell_w, cell_h = self._cell_size(len(weeks))
        today = date.today()

        for column, label in enumerate(WEEKDAY_LABELS):
            self.create_text(column * cell_w + cell_w / 2, self.HEADER / 2,
                             text=label.upper(), font=self._fonts.caption,
                             fill=t.C.TEXT_FAINT)

        for row, week in enumerate(weeks):
            for column, day in enumerate(week):
                x1 = column * cell_w + 2
                y1 = self.HEADER + row * cell_h + 2
                x2 = x1 + cell_w - 4
                y2 = y1 + cell_h - 4
                self._draw_cell(day, x1, y1, x2, y2, today)

    def _draw_cell(self, day: date, x1, y1, x2, y2, today: date):
        in_month = day.month == self._month.month
        selected = day == self._selected
        hovered = day == self._hover

        if selected:
            t.round_rect(self, x1, y1, x2, y2, 10, t.C.ACCENT)
            number_fill = t.C.ON_ACCENT
        elif hovered:
            t.round_rect(self, x1, y1, x2, y2, 10, t.C.CARD_HOVER)
            number_fill = t.C.TEXT
        else:
            if day == today:
                t.round_rect(self, x1, y1, x2, y2, 10, t.C.ACCENT_SOFT)
            number_fill = (t.C.ACCENT if day == today
                           else (t.C.TEXT if in_month else t.C.TEXT_FAINT))

        self.create_text(x1 + 10, y1 + 14, text=str(day.day), anchor="w",
                         font=self._fonts.small_bold, fill=number_fill)

        events = self._events_by_day.get(day, [])
        tasks = self._tasks_by_day.get(day, [])
        if not (events or tasks):
            return

        # Entries fill the cell when there is room; otherwise fall back to dots.
        available = (y2 - 4) - (y1 + 24)
        line_height = 17
        max_lines = int(available // line_height)
        if max_lines < 1:
            self._draw_dots(day, x1, y1, selected, len(events), len(tasks))
            return

        entries = ([(f"{event.short_time} {event.title}"
                     if event.is_meeting else event.title, True)
                    for event in events]
                   + [(task.title, False) for task in tasks])

        shown = entries[:max_lines]
        if len(entries) > max_lines and max_lines >= 1:
            shown = entries[:max_lines - 1] if max_lines > 1 else []

        y = y1 + 26
        for label, is_event in shown:
            self._draw_chip(label, is_event, selected, x1 + 6, y, x2 - 6)
            y += line_height

        hidden = len(entries) - len(shown)
        if hidden > 0:
            self.create_text(x1 + 9, y + 6, text=f"+{hidden} more", anchor="w",
                             font=self._fonts.caption,
                             fill=t.C.ON_ACCENT if selected else t.C.TEXT_FAINT)

    def _draw_chip(self, label: str, is_event: bool, selected: bool,
                   x1: float, y: float, x2: float):
        """One entry inside a day cell, clipped to the cell width."""
        if selected:
            background = t.C.ON_ACCENT
            foreground = t.C.ACCENT
        elif is_event:
            background, foreground = t.C.ACCENT_SOFT, t.C.ACCENT
        else:
            background, foreground = t.C.INFO_SOFT, t.C.INFO

        t.round_rect(self, x1, y, x2, y + 15, 5, background)
        self.create_text(x1 + 5, y + 8, anchor="w", font=self._fonts.caption,
                         fill=foreground,
                         text=self._clip(label, x2 - x1 - 10))

    def _clip(self, text: str, width: float) -> str:
        """Trim `text` until it fits `width` pixels."""
        font = self._fonts.caption
        if font.measure(text) <= width:
            return text
        for size in range(len(text) - 1, 0, -1):
            trimmed = text[:size].rstrip() + "…"
            if font.measure(trimmed) <= width:
                return trimmed
        return ""

    def _draw_dots(self, day: date, x1, y1, selected: bool,
                   events: int, tasks: int):
        """Compact fallback when a cell is too short for text."""
        dot_x, dot_y = x1 + 11, y1 + 30
        for _ in range(min(events, 4)):
            fill = t.C.ON_ACCENT if selected else t.C.ACCENT
            self.create_oval(dot_x - 3, dot_y - 3, dot_x + 3, dot_y + 3,
                             fill=fill, outline=fill)
            dot_x += 9
        for _ in range(min(tasks, 4)):
            fill = t.C.ON_ACCENT if selected else t.C.INFO
            self.create_oval(dot_x - 2, dot_y - 2, dot_x + 2, dot_y + 2,
                             fill=fill, outline=fill)
            dot_x += 8


class CalendarView:
    """Month grid plus the selected day's meetings, notes and tasks."""

    def __init__(self, parent: tk.Frame, app):
        self._app = app
        self._fonts = app.fonts
        self._selected = date.today()

        frame = tk.Frame(parent, bg=t.C.BG)
        frame.pack(fill="both", expand=True, padx=28, pady=(4, 0))
        frame.columnconfigure(0, weight=1)
        frame.columnconfigure(1, weight=0, minsize=330)
        frame.rowconfigure(0, weight=1)
        self._frame = frame

        self._build_month_card(frame)
        self._build_day_card(frame)
        self.refresh()

    def _build_month_card(self, parent):
        card = Card(parent, autosize=False, padx=16, pady=14)
        card.grid(row=0, column=0, sticky="nsew", padx=(0, 16))
        self._month_fill = card.fill

        head = tk.Frame(card.body, bg=card.fill)
        head.pack(fill="x")
        self._month_label = tk.Label(head, text="", font=self._fonts.card_title,
                                     bg=card.fill, fg=t.C.TEXT)
        self._month_label.pack(side="left")

        controls = tk.Frame(head, bg=card.fill)
        controls.pack(side="right")
        for text, step in (("‹", -1), ("›", 1)):
            PillButton(controls, text, self._fonts.body_bold,
                       command=lambda s=step: self._shift_month(s),
                       fill=t.C.CARD_SOFT, fg=t.C.TEXT_MUTED,
                       hover=t.C.CARD_HOVER, page=card.fill,
                       padx=12, height=28).pack(side="left", padx=(6, 0))
        PillButton(controls, "Today", self._fonts.small_bold,
                   command=self._go_today, fill=t.C.CARD_SOFT,
                   fg=t.C.TEXT_MUTED, hover=t.C.CARD_HOVER, page=card.fill,
                   padx=13, height=28).pack(side="left", padx=(6, 0))

        self._grid = MonthGrid(card.body, self._fonts, card.fill,
                               on_pick=self.select_day)
        self._grid.pack(fill="both", expand=True, pady=(12, 0))

        legend = tk.Frame(card.body, bg=card.fill)
        legend.pack(fill="x", pady=(10, 0))
        for colour, label in ((t.C.ACCENT, "meeting or note"),
                              (t.C.INFO, "task due")):
            dot = tk.Canvas(legend, width=10, height=10, bg=card.fill,
                            highlightthickness=0, bd=0)
            dot.create_oval(2, 2, 8, 8, fill=colour, outline=colour)
            dot.pack(side="left", padx=(0, 5))
            tk.Label(legend, text=label, font=self._fonts.caption,
                     bg=card.fill, fg=t.C.TEXT_FAINT).pack(side="left",
                                                           padx=(0, 16))

    def _build_day_card(self, parent):
        card = Card(parent, autosize=False, padx=16, pady=14)
        card.grid(row=0, column=1, sticky="nsew")
        self._day_fill = card.fill

        self._day_label = tk.Label(card.body, text="", font=self._fonts.card_title,
                                   bg=card.fill, fg=t.C.TEXT_MUTED, anchor="w")
        self._day_label.pack(fill="x")

        # Add a meeting or note to the selected day.
        entry_card = Card(card.body, radius=13, padx=12, pady=8,
                          fill=t.C.CARD_SOFT, page=card.fill)
        entry_card.pack(fill="x", pady=(12, 0))
        from .app import PlaceholderEntry  # local import avoids a cycle

        self._entry = PlaceholderEntry(entry_card.body, "Standup at 9:30",
                                       self._fonts)
        self._entry.pack(fill="x")
        self._entry.bind("<Return>", lambda _e: self._add_event())

        PillButton(card.body, "Add to this day", self._fonts.small_bold,
                   command=self._add_event, fill=t.C.ACCENT, fg=t.C.ON_ACCENT,
                   hover=t.C.ACCENT_HOVER, page=card.fill,
                   height=30).pack(anchor="w", pady=(8, 0))

        self._day_list = ScrollFrame(card.body, bg=card.fill)
        self._day_list.pack(fill="both", expand=True, pady=(14, 0))

    # --- actions ----------------------------------------------------------

    def focus_entry(self):
        """So you can type a meeting the moment the calendar opens."""
        self._entry.focus_set()

    def _shift_month(self, step: int):
        self._grid.show_month(_add_months(self._grid.month, step))
        self.refresh()

    def _go_today(self):
        self._grid.show_month(date.today().replace(day=1))
        self.select_day(date.today())

    def select_day(self, when: date):
        self._selected = when
        if when.month != self._grid.month.month or when.year != self._grid.month.year:
            self._grid.show_month(when.replace(day=1))
        self._grid.set_selected(when)
        self.refresh()

    def _add_event(self):
        text = self._entry.get().strip()
        if not text:
            self._app.toast("Type a meeting or a note first.", t.C.DANGER)
            self._entry.focus_set()
            return
        try:
            event = self._app.events.add_from_text(self._selected, text)
        except (ValueError, StorageError) as exc:
            self._app.toast(str(exc), t.C.DANGER)
            return
        self._entry.clear()
        self._entry.focus_set()
        self.refresh()
        self._app.toast(
            f"Added “{event.title}” on {self._selected.strftime('%d %b')}.",
            t.C.SUCCESS)

    def _delete_event(self, event: Event, widget=None):
        def remove():
            try:
                self._app.events.remove(event.id)
            except (KeyError, StorageError) as exc:
                self._app.toast(str(exc), t.C.DANGER)
                return
            self.refresh()
            self._app.toast(f"Removed “{event.title}”.", t.C.TEXT_MUTED)

        if widget is not None and widget.winfo_exists():
            widget.collapse(on_done=remove)
        else:
            remove()

    # --- painting ---------------------------------------------------------

    def refresh(self):
        tasks = self._app.tasks.list(include_done=True)
        tasks_by_day: Dict[date, List[Task]] = {}
        for task in tasks:
            if task.due_date and not task.done:
                tasks_by_day.setdefault(task.due_date, []).append(task)

        events_by_day: Dict[date, List[Event]] = {}
        for event in self._app.events.all():
            events_by_day.setdefault(event.date, []).append(event)
        for day_events in events_by_day.values():
            day_events.sort(key=lambda e: e.sort_key)

        self._grid.set_data(tasks_by_day, events_by_day)
        self._grid.set_selected(self._selected)
        self._month_label.configure(
            text=self._grid.month.strftime("%B %Y").upper())
        self._day_label.configure(
            text=self._selected.strftime("%A, %d %B").upper())

        for child in self._day_list.body.winfo_children():
            child.destroy()

        events = self._app.events.for_day(self._selected)
        due_today = [task for task in tasks if task.due_date == self._selected]

        if not events and not due_today:
            tk.Label(self._day_list.body,
                     text="Nothing on this day yet.\nAdd a meeting or a note "
                          "above.",
                     font=self._fonts.small, bg=self._day_fill,
                     fg=t.C.TEXT_FAINT, justify="left",
                     anchor="w").pack(fill="x")
            return

        if events:
            self._section("MEETINGS & NOTES")
            for event in events:
                self._event_row(event)
        if due_today:
            self._section("TASKS DUE", top=14 if events else 0)
            for task in due_today:
                self._task_row(task)

    def _section(self, title: str, top: int = 0):
        tk.Label(self._day_list.body, text=title, font=self._fonts.caption,
                 bg=self._day_fill, fg=t.C.TEXT_FAINT,
                 anchor="w").pack(fill="x", pady=(top, 6))

    def _event_row(self, event: Event):
        card = Card(self._day_list.body, radius=t.ROW_RADIUS, padx=12, pady=9,
                    fill=t.C.CARD_SOFT, page=self._day_fill)
        card.pack(fill="x", pady=(0, 6))
        row = card.body

        remove = tk.Label(row, text="✕", font=self._fonts.small, bg=card.fill,
                          fg=t.C.TEXT_FAINT, cursor="hand2")
        remove.pack(side="right", anchor="n")
        remove.bind("<Button-1>", lambda _e: self._delete_event(event, card))
        remove.bind("<Enter>", lambda _e: remove.configure(fg=t.C.DANGER))
        remove.bind("<Leave>", lambda _e: remove.configure(fg=t.C.TEXT_FAINT))

        block = tk.Frame(row, bg=card.fill)
        block.pack(side="left", fill="x", expand=True)
        stamp = tk.Label(block, text=event.display_time, font=self._fonts.pill,
                         bg=card.fill,
                         fg=t.C.ACCENT if event.is_meeting else t.C.TEXT_FAINT,
                         anchor="w")
        stamp.pack(fill="x")
        title = tk.Label(block, text=event.title, font=self._fonts.small,
                         bg=card.fill, fg=t.C.TEXT, anchor="w", justify="left")
        title.pack(fill="x", pady=(2, 0))
        if event.note:
            note = tk.Label(block, text=event.note, font=self._fonts.caption,
                            bg=card.fill, fg=t.C.TEXT_MUTED, anchor="w",
                            justify="left")
            note.pack(fill="x", pady=(2, 0))
            block.bind("<Configure>",
                       lambda e, lbl=note: lbl.configure(
                           wraplength=max(60, e.width - 8)))

    def _task_row(self, task: Task):
        card = Card(self._day_list.body, radius=t.ROW_RADIUS, padx=12, pady=8,
                    fill=t.C.CARD_SOFT, page=self._day_fill)
        card.pack(fill="x", pady=(0, 6))
        row = card.body

        mark = tk.Label(row, text="✓" if task.done else "○",
                        font=self._fonts.small, bg=card.fill,
                        fg=t.C.SUCCESS if task.done else t.C.TEXT_FAINT,
                        cursor="hand2")
        mark.pack(side="left")
        title = tk.Label(row, text=task.title, font=self._fonts.small,
                         bg=card.fill,
                         fg=t.C.TEXT_FAINT if task.done else t.C.TEXT,
                         anchor="w", cursor="hand2")
        title.pack(side="left", fill="x", expand=True, padx=(8, 0))
        for widget in (mark, title):
            widget.bind("<Button-1>", lambda _e: self._app.toggle_task(task))
