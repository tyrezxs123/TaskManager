"""The Exams page: every exam with its details, and a text export.

Each exam holds a name, subject, location, time and format. Add or edit one
through a themed form; the Export button writes the whole list to a plain text
file you can print or share.

Like the other views this is presentation only — every change goes through
ExamService, reached via `app.exams`.
"""

from __future__ import annotations

import calendar as _calendar
import tkinter as tk
from datetime import date, datetime
from tkinter import filedialog
from typing import Optional

from ..models import Exam
from ..services.exam_service import COMMON_FORMATS
from ..storage import StorageError
from . import theme as t
from .dialogs import confirm
from .widgets import Card, PillButton, ScrollFrame

COLUMNS = 2

# What the date-time picker writes and reads back, e.g. "28 July 2026, 9:00 AM".
_TIME_PARSE = "%d %B %Y, %I:%M %p"


def _format_datetime(day: date, hour12: int, minute: int, ampm: str) -> str:
    return f"{day.strftime('%d %B %Y')}, {hour12}:{minute:02d} {ampm}"


class ExamsView:
    """Every exam as a card, with add / edit / delete and a text export."""

    def __init__(self, parent: tk.Frame, app):
        self._app = app
        self._fonts = app.fonts
        self._service = app.exams
        self._cards = []

        card = Card(parent, autosize=False, padx=16, pady=14)
        card.pack(fill="both", expand=True, padx=28, pady=(4, 0))
        self._fill = card.fill

        head = tk.Frame(card.body, bg=card.fill)
        head.pack(fill="x")
        self._heading = tk.Label(head, text="EXAMS", font=self._fonts.card_title,
                                 bg=card.fill, fg=t.C.TEXT_MUTED)
        self._heading.pack(side="left")

        PillButton(head, "＋  Add exam", self._fonts.small_bold,
                   command=self._add_exam, fill=t.C.ACCENT, fg=t.C.ON_ACCENT,
                   hover=t.C.ACCENT_HOVER, page=card.fill,
                   height=30).pack(side="right")
        PillButton(head, "⭳  Export to text", self._fonts.small_bold,
                   command=self._export, fill=t.C.CARD_SOFT, fg=t.C.TEXT_MUTED,
                   hover=t.C.CARD_HOVER, page=card.fill,
                   height=30).pack(side="right", padx=(0, 8))

        self._list = ScrollFrame(card.body, bg=card.fill)
        self._list.pack(fill="both", expand=True, pady=(14, 0))
        for column in range(COLUMNS):
            self._list.body.columnconfigure(column, weight=1, uniform="exams")

        self.refresh()

    # --- actions ----------------------------------------------------------

    def focus_add(self):
        """Nothing to type into directly; open the add form instead."""
        self._add_exam()

    def _add_exam(self):
        dialog = ExamDialog(self._app, self._fonts, title="Add exam")
        self._app.wait_window(dialog)
        if not dialog.result:
            return
        data = dialog.result
        try:
            exam = self._service.add(data["name"], data["subject"],
                                     data["location"], data["time"],
                                     data["format"])
        except (ValueError, StorageError) as exc:
            self._app.toast(str(exc), t.C.DANGER)
            return
        self.refresh()
        self._app.toast(f"Added “{exam.name}”.", t.C.SUCCESS)

    def _edit_exam(self, exam: Exam):
        dialog = ExamDialog(self._app, self._fonts, title="Edit exam", exam=exam)
        self._app.wait_window(dialog)
        if not dialog.result:
            return
        data = dialog.result
        try:
            self._service.update(exam.id, data["name"], data["subject"],
                                 data["location"], data["time"], data["format"])
        except (ValueError, KeyError, StorageError) as exc:
            self._app.toast(str(exc), t.C.DANGER)
            return
        self.refresh()
        self._app.toast(f"Updated “{data['name']}”.", t.C.SUCCESS)

    def _delete_exam(self, exam: Exam, widget=None):
        if not confirm(self._app, "Delete this exam?",
                       f"“{exam.name}” will be removed for good — there is no "
                       "undo."):
            return

        def remove():
            try:
                self._service.remove(exam.id)
            except (KeyError, StorageError) as exc:
                self._app.toast(str(exc), t.C.DANGER)
                return
            self.refresh()
            self._app.toast(f"Deleted “{exam.name}”.", t.C.TEXT_MUTED)

        if widget is not None and widget.winfo_exists():
            widget.collapse(on_done=remove)
        else:
            remove()

    def _export(self):
        if self._service.count() == 0:
            self._app.toast("Add an exam before exporting.", t.C.DANGER)
            return
        path = filedialog.asksaveasfilename(
            parent=self._app, title="Export exams",
            defaultextension=".txt", initialfile="exams.txt",
            filetypes=[("Text file", "*.txt"), ("All files", "*.*")])
        if not path:
            return
        try:
            self._service.export_text(path)
        except StorageError as exc:
            self._app.toast(str(exc), t.C.DANGER)
            return
        self._app.toast(f"Exported {self._service.count()} exam(s) to a text "
                        "file.", t.C.SUCCESS)

    # --- painting ---------------------------------------------------------

    def _exam_card(self, exam: Exam, row: int, column: int):
        card = Card(self._list.body, radius=t.RADIUS, padx=16, pady=14,
                    fill=t.C.CARD_SOFT, page=self._fill)
        card.grid(row=row, column=column, sticky="nsew",
                  padx=(0, 8) if column == 0 else 0, pady=(0, 8))
        body = card.body

        top = tk.Frame(body, bg=card.fill)
        top.pack(fill="x")
        tk.Label(top, text=exam.name, font=self._fonts.task, bg=card.fill,
                 fg=t.C.TEXT, anchor="w").pack(side="left")
        if exam.subject:
            tk.Label(top, text=exam.subject.upper(), font=self._fonts.pill,
                     bg=t.C.ACCENT_SOFT, fg=t.C.ACCENT, padx=9,
                     pady=3).pack(side="right", anchor="n")

        for label, value in (("Time", exam.time), ("Location", exam.location),
                             ("Format", exam.exam_format)):
            line = tk.Frame(body, bg=card.fill)
            line.pack(fill="x", pady=(8 if label == "Time" else 4, 0))
            tk.Label(line, text=label.upper(), font=self._fonts.caption,
                     bg=card.fill, fg=t.C.TEXT_FAINT, width=8,
                     anchor="w").pack(side="left")
            tk.Label(line, text=value or "—", font=self._fonts.small,
                     bg=card.fill, fg=t.C.TEXT_MUTED if value else t.C.TEXT_FAINT,
                     anchor="w", justify="left").pack(side="left", fill="x",
                                                      expand=True)

        actions = tk.Frame(body, bg=card.fill)
        actions.pack(fill="x", pady=(12, 0))
        delete = tk.Label(actions, text="Delete", font=self._fonts.caption,
                          bg=card.fill, fg=t.C.TEXT_FAINT, cursor="hand2")
        delete.pack(side="left")
        delete.bind("<Button-1>", lambda _e: self._delete_exam(exam, card))
        delete.bind("<Enter>", lambda _e: delete.configure(fg=t.C.DANGER))
        delete.bind("<Leave>", lambda _e: delete.configure(fg=t.C.TEXT_FAINT))

        PillButton(actions, "Edit", self._fonts.small_bold,
                   command=lambda: self._edit_exam(exam), fill=t.C.CARD,
                   fg=t.C.TEXT_MUTED, hover=t.C.CARD_HOVER, page=card.fill,
                   padx=14, height=28).pack(side="right")

    def refresh(self):
        for child in self._list.body.winfo_children():
            child.destroy()
        self._cards = []

        exams = self._service.list()
        self._heading.configure(
            text="EXAMS" if not exams else f"EXAMS  ({len(exams)})")

        if not exams:
            holder = tk.Frame(self._list.body, bg=self._fill)
            holder.grid(row=0, column=0, columnspan=COLUMNS, pady=50)
            tk.Label(holder, text="No exams yet", font=self._fonts.body_bold,
                     bg=self._fill, fg=t.C.TEXT_MUTED).pack()
            tk.Label(holder, text="Click “Add exam” to record one — its name, "
                                  "subject, time, location and format.",
                     font=self._fonts.small, bg=self._fill,
                     fg=t.C.TEXT_FAINT).pack(pady=(6, 0))
            return

        for index, exam in enumerate(exams):
            self._exam_card(exam, index // COLUMNS, index % COLUMNS)


class ExamDialog(tk.Toplevel):
    """A themed form to add or edit an exam's five fields."""

    WIDTH = 430

    def __init__(self, parent, fonts, title: str, exam: Optional[Exam] = None):
        super().__init__(parent, bg=t.C.BORDER_STRONG)
        self.result: Optional[dict] = None
        self._fonts = fonts

        self.overrideredirect(True)
        self.transient(parent)
        self.resizable(False, False)

        self._pad = 20
        card = Card(self, radius=t.RADIUS, padx=22, pady=self._pad,
                    page=t.C.BORDER_STRONG)
        card.pack(fill="both", expand=True, padx=1, pady=1)
        self._card = card
        fill = card.fill

        tk.Label(card.body, text=title, font=fonts.body_bold, bg=fill,
                 fg=t.C.TEXT, anchor="w").pack(fill="x")

        self._name = self._field(card.body, "NAME", exam.name if exam else "",
                                 hint="e.g. Final Exam")
        self._subject = self._field(card.body, "SUBJECT",
                                    exam.subject if exam else "")
        self._time = self._time_field(card.body, exam.time if exam else "")
        self._location = self._field(card.body, "LOCATION",
                                     exam.location if exam else "")
        self._format = self._field(card.body, "FORMAT",
                                   exam.exam_format if exam else "")
        self._format.bind("<KeyRelease>", lambda _e: self._paint_format_chips())

        # Quick-pick format chips. Clicking one toggles it in the field, so you
        # can combine several (e.g. "Written, MCQ"). Two rows so the wider
        # labels don't run off the edge of the dialog.
        chips = tk.Frame(card.body, bg=fill)
        chips.pack(fill="x", pady=(6, 0))
        self._format_chips = {}
        half = (len(COMMON_FORMATS) + 1) // 2
        for group in (COMMON_FORMATS[:half], COMMON_FORMATS[half:]):
            row = tk.Frame(chips, bg=fill)
            row.pack(fill="x")
            for fmt in group:
                pill = PillButton(row, fmt, fonts.caption,
                                  command=lambda f=fmt: self._toggle_format(f),
                                  fill=t.C.CARD_SOFT, fg=t.C.TEXT_MUTED,
                                  hover=t.C.CARD_HOVER, page=fill, padx=10,
                                  height=24)
                pill.pack(side="left", padx=(0, 5), pady=(0, 5))
                self._format_chips[fmt] = pill
        self._paint_format_chips()

        buttons = tk.Frame(card.body, bg=fill)
        buttons.pack(fill="x", pady=(18, 0))
        PillButton(buttons, "Save" if exam else "Add", fonts.small_bold,
                   command=self._accept, fill=t.C.ACCENT, fg=t.C.ON_ACCENT,
                   hover=t.C.ACCENT_HOVER, page=fill, height=33).pack(side="right")
        PillButton(buttons, "Cancel", fonts.small_bold, command=self._cancel,
                   fill=t.C.CARD_SOFT, fg=t.C.TEXT_MUTED, hover=t.C.CARD_HOVER,
                   page=fill, height=33).pack(side="right", padx=(0, 8))

        self.bind("<Escape>", lambda _e: self._cancel())
        self.bind("<Return>", lambda _e: self._accept())
        self.protocol("WM_DELETE_WINDOW", self._cancel)

        # Settle nested boxes before measuring, or the window comes out too
        # tall. Guarded so closing the app while the form opens can't crash.
        try:
            self.update()
            self._place_over(parent)
            self.lift()
            self.attributes("-topmost", True)
            self.grab_set()
            self.focus_force()
            self._name.focus_set()
            self._name.select_range(0, "end")
        except tk.TclError:
            pass

    def _field(self, parent, caption: str, value: str, hint: str = ""):
        tk.Label(parent, text=caption, font=self._fonts.caption,
                 bg=self._card.fill, fg=t.C.TEXT_FAINT, anchor="w").pack(
                     fill="x", pady=(12, 4))
        box = Card(parent, radius=11, padx=11, pady=8, fill=t.C.CARD_SOFT,
                   page=self._card.fill)
        box.pack(fill="x")
        entry = tk.Entry(box.body, font=self._fonts.body, bd=0, relief="flat",
                         bg=box.fill, fg=t.C.TEXT, insertbackground=t.C.ACCENT,
                         highlightthickness=0)
        if value:
            entry.insert(0, value)
        entry.pack(fill="x")
        entry.bind("<Button-1>", lambda _e: entry.focus_force())
        if hint:
            tk.Label(parent, text=hint, font=self._fonts.caption,
                     bg=self._card.fill, fg=t.C.TEXT_FAINT, anchor="w").pack(
                         fill="x", pady=(3, 0))
        return entry

    def _time_field(self, parent, value: str):
        """A TIME row: an editable entry plus a button that opens the picker."""
        tk.Label(parent, text="TIME", font=self._fonts.caption,
                 bg=self._card.fill, fg=t.C.TEXT_FAINT, anchor="w").pack(
                     fill="x", pady=(12, 4))
        row = tk.Frame(parent, bg=self._card.fill)
        row.pack(fill="x")

        # Pack the button first (side=right) so it reserves its width; then the
        # entry box fills whatever is left. Doing it the other way lets the
        # expanding box swallow all the space and the button never shows.
        PillButton(row, "Pick date", self._fonts.small_bold,
                   command=self._pick_datetime, fill=t.C.ACCENT,
                   fg=t.C.ON_ACCENT, hover=t.C.ACCENT_HOVER,
                   page=self._card.fill, padx=13,
                   height=34).pack(side="right", padx=(8, 0))

        box = Card(row, radius=11, padx=11, pady=8, fill=t.C.CARD_SOFT,
                   page=self._card.fill)
        box.pack(side="left", fill="x", expand=True)
        entry = tk.Entry(box.body, font=self._fonts.body, bd=0, relief="flat",
                         bg=box.fill, fg=t.C.TEXT, insertbackground=t.C.ACCENT,
                         highlightthickness=0)
        if value:
            entry.insert(0, value)
        entry.pack(fill="x")
        entry.bind("<Button-1>", lambda _e: entry.focus_force())
        tk.Label(parent, text="pick a date & time, or type your own",
                 font=self._fonts.caption, bg=self._card.fill,
                 fg=t.C.TEXT_FAINT, anchor="w").pack(fill="x", pady=(3, 0))
        return entry

    def _pick_datetime(self):
        """Open the calendar/time popup and drop its result into the field."""
        try:
            self.grab_release()   # hand the grab to the picker
        except tk.TclError:
            pass
        picker = DateTimePicker(self, self._fonts, initial=self._time.get())
        self.wait_window(picker)
        try:
            self.grab_set()       # take it back once the picker closes
            self.focus_force()
        except tk.TclError:
            pass
        if picker.result:
            self._time.delete(0, "end")
            self._time.insert(0, picker.result)

    def _toggle_format(self, fmt: str):
        """Add or remove `fmt` from the (comma-separated) format field."""
        parts = [p.strip() for p in self._format.get().split(",") if p.strip()]
        lowered = [p.lower() for p in parts]
        if fmt.lower() in lowered:
            parts = [p for p in parts if p.lower() != fmt.lower()]
        else:
            parts.append(fmt)
        self._format.delete(0, "end")
        self._format.insert(0, ", ".join(parts))
        self._paint_format_chips()

    def _paint_format_chips(self):
        chosen = {p.strip().lower()
                  for p in self._format.get().split(",") if p.strip()}
        for fmt, pill in self._format_chips.items():
            if fmt.lower() in chosen:
                pill.restyle(t.C.ACCENT, t.C.ON_ACCENT, t.C.ACCENT_HOVER)
            else:
                pill.restyle(t.C.CARD_SOFT, t.C.TEXT_MUTED, t.C.CARD_HOVER)

    def _accept(self):
        name = self._name.get().strip()
        if not name:
            self._name.focus_set()
            return  # the service would reject it anyway; just keep the form open
        self.result = {
            "name": name,
            "subject": self._subject.get().strip(),
            "location": self._location.get().strip(),
            "time": self._time.get().strip(),
            "format": self._format.get().strip(),
        }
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
        y = py + max(20, (ph - height) // 3)
        self.geometry(f"{width}x{height}+{max(0, x)}+{max(0, y)}")


_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


class DateTimePicker(tk.Toplevel):
    """A themed popup: a mini month calendar plus hour / minute / AM-PM."""

    WIDTH = 300
    CELL_H = 30
    HEADER_H = 24

    def __init__(self, parent, fonts, initial: str = ""):
        super().__init__(parent, bg=t.C.BORDER_STRONG)
        self.result: Optional[str] = None
        self._fonts = fonts

        moment = self._parse(initial)
        self._selected = moment.date()
        self._month = self._selected.replace(day=1)
        self._hour12 = ((moment.hour + 11) % 12) + 1     # 1..12
        self._minute = (moment.minute // 5) * 5          # snap to 5 minutes
        self._ampm = "AM" if moment.hour < 12 else "PM"

        self.overrideredirect(True)
        self.transient(parent)
        self.resizable(False, False)

        self._pad = 18
        card = Card(self, radius=t.RADIUS, padx=18, pady=self._pad,
                    page=t.C.BORDER_STRONG)
        card.pack(fill="both", expand=True, padx=1, pady=1)
        self._card = card
        fill = card.fill

        # --- month header ---------------------------------------------------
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

        # --- the day grid ---------------------------------------------------
        self._grid = tk.Canvas(card.body, height=self.HEADER_H + 6 * self.CELL_H,
                               bg=fill, highlightthickness=0, bd=0)
        self._grid.pack(fill="x", pady=(10, 0))
        self._grid.bind("<Configure>", lambda _e: self._draw_grid())
        self._grid.bind("<Button-1>", self._on_grid_click)

        # --- the time steppers ---------------------------------------------
        tk.Label(card.body, text="TIME", font=fonts.caption, bg=fill,
                 fg=t.C.TEXT_FAINT, anchor="w").pack(fill="x", pady=(14, 4))
        time_row = tk.Frame(card.body, bg=fill)
        time_row.pack()
        self._hour_label = self._stepper(time_row, self._step_hour)
        tk.Label(time_row, text=":", font=fonts.percent, bg=fill,
                 fg=t.C.TEXT).pack(side="left", padx=4)
        self._min_label = self._stepper(time_row, self._step_minute)
        self._ampm_button = PillButton(
            time_row, self._ampm, fonts.small_bold, command=self._toggle_ampm,
            fill=t.C.ACCENT_SOFT, fg=t.C.ACCENT, hover=t.C.CARD_HOVER,
            page=fill, padx=16, height=40)
        self._ampm_button.pack(side="left", padx=(14, 0))

        # --- buttons --------------------------------------------------------
        buttons = tk.Frame(card.body, bg=fill)
        buttons.pack(fill="x", pady=(18, 0))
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
        self._update_labels()

        try:
            self.update()
            self._place_over(parent)
            self.lift()
            self.attributes("-topmost", True)
            self.grab_set()
            self.focus_force()
        except tk.TclError:
            pass

    # --- time steppers ----------------------------------------------------

    def _stepper(self, parent, on_step):
        """A vertical up/value/down control. Returns the value label."""
        column = tk.Frame(parent, bg=self._card.fill)
        column.pack(side="left")
        PillButton(column, "▲", self._fonts.caption,
                   command=lambda: on_step(1), fill=t.C.CARD_SOFT,
                   fg=t.C.TEXT_MUTED, hover=t.C.CARD_HOVER, page=self._card.fill,
                   padx=14, height=20).pack()
        label = tk.Label(column, text="", font=self._fonts.stat,
                         bg=self._card.fill, fg=t.C.TEXT, width=2)
        label.pack(pady=1)
        PillButton(column, "▼", self._fonts.caption,
                   command=lambda: on_step(-1), fill=t.C.CARD_SOFT,
                   fg=t.C.TEXT_MUTED, hover=t.C.CARD_HOVER, page=self._card.fill,
                   padx=14, height=20).pack()
        return label

    def _step_hour(self, delta):
        self._hour12 = ((self._hour12 - 1 + delta) % 12) + 1
        self._update_labels()

    def _step_minute(self, delta):
        self._minute = (self._minute + delta * 5) % 60
        self._update_labels()

    def _toggle_ampm(self):
        self._ampm = "PM" if self._ampm == "AM" else "AM"
        self._update_labels()

    def _update_labels(self):
        self._month_label.configure(
            text=self._month.strftime("%B %Y"))
        self._hour_label.configure(text=str(self._hour12))
        self._min_label.configure(text=f"{self._minute:02d}")
        self._ampm_button.set_text(self._ampm)
        self._draw_grid()

    # --- month grid -------------------------------------------------------

    def _weeks(self):
        return _calendar.Calendar(firstweekday=0).monthdatescalendar(
            self._month.year, self._month.month)

    def _shift(self, delta: int):
        month = self._month.month - 1 + delta
        year = self._month.year + month // 12
        self._month = date(year, month % 12 + 1, 1)
        self._update_labels()

    def _go_today(self):
        self._selected = date.today()
        self._month = self._selected.replace(day=1)
        self._update_labels()

    def _draw_grid(self):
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

    def _on_grid_click(self, event):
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
            self._update_labels()

    # --- lifecycle --------------------------------------------------------

    def _parse(self, value: str) -> datetime:
        try:
            return datetime.strptime(value.strip(), _TIME_PARSE)
        except (ValueError, AttributeError):
            return datetime.now().replace(hour=9, minute=0, second=0,
                                          microsecond=0)

    def _accept(self):
        self.result = _format_datetime(self._selected, self._hour12,
                                       self._minute, self._ampm)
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
