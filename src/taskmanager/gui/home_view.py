"""The Home page: the composer, the progress/week/someday column and the
main task list.

Like the other views this is presentation only — it reads and writes through
the shared services reached via `app`, and hands task toggles and deletes back
to the app so every view treats them the same way.
"""

from __future__ import annotations

import tkinter as tk
from datetime import date
from typing import Dict, List, Optional

from ..models import Task
from ..storage import StorageError
from ..utils import parse_task_input
from . import theme as t
from .widgets import (Card, PillButton, ProgressPanel, ScrollFrame, TaskRow,
                      WeekStrip)

FILTERS = ("All", "In progress", "Completed", "Overdue")

PLACEHOLDER = "Try:  Call the dentist next friday: ask about the crown"


class HomeView:
    """The dashboard: add a task, see progress, browse and filter the list."""

    def __init__(self, parent: tk.Frame, app, keep_input: str = "",
                 keep_search: str = ""):
        self._app = app
        self._service = app.tasks
        self._fonts = app.fonts
        self._parent = parent
        self._filter = "All"
        self._day_filter: Optional[date] = None
        self._filter_pills: Dict[str, PillButton] = {}
        self._rows: List[TaskRow] = []

        self._build_composer(parent)
        self._build_content(parent)
        if keep_input:
            self._input.set(keep_input)
        if keep_search:
            self._search.set(keep_search)
        self._update_preview()

    # --- surface the app uses ---------------------------------------------

    def focus_input(self):
        self._input.focus_set()

    def input_text(self) -> str:
        return self._input.get()

    def search_text(self) -> str:
        return self._search.get()

    def pick_day(self, day: Optional[date]):
        """Filter to one day (or clear it) — also used by the Today button."""
        self._day_filter = day
        self._list.to_top()
        self.refresh()

    # --- construction -----------------------------------------------------

    def _build_composer(self, parent):
        card = Card(parent, padx=16, pady=12)
        card.pack(fill="x", padx=28)

        inner = tk.Frame(card.body, bg=card.fill)
        inner.pack(fill="x")

        from .app import PlaceholderEntry  # local import avoids a cycle

        self._input = PlaceholderEntry(inner, PLACEHOLDER, self._fonts,
                                       on_change=self._update_preview)
        self._input.pack(side="left", fill="x", expand=True, ipady=7)
        self._input.bind("<Return>", lambda _e: self._add_task())

        PillButton(inner, "Add task", self._fonts.small_bold,
                   command=self._add_task, fill=t.C.ACCENT, fg=t.C.ON_ACCENT,
                   hover=t.C.ACCENT_HOVER, page=card.fill,
                   height=34).pack(side="left", padx=(12, 0))

        # Live read-out of what the typed line will become.
        self._preview = tk.Frame(card.body, bg=card.fill)
        self._preview_chips = {}
        for key, caption, colour in (("title", "TITLE", t.C.TEXT),
                                     ("due", "DUE", t.C.ACCENT),
                                     ("note", "NOTE", t.C.TEXT_MUTED)):
            chip = tk.Frame(self._preview, bg=card.fill)
            tk.Label(chip, text=caption, font=self._fonts.caption,
                     bg=card.fill, fg=t.C.TEXT_FAINT).pack(side="left")
            value = tk.Label(chip, text="", font=self._fonts.small,
                             bg=card.fill, fg=colour)
            value.pack(side="left", padx=(6, 0))
            self._preview_chips[key] = (chip, value)

    def _build_content(self, parent):
        content = tk.Frame(parent, bg=t.C.BG)
        content.pack(fill="both", expand=True, padx=28, pady=(16, 0))
        content.columnconfigure(0, weight=0, minsize=340)
        content.columnconfigure(1, weight=1)
        content.rowconfigure(0, weight=1)

        left = tk.Frame(content, bg=t.C.BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 16))
        left.columnconfigure(0, weight=1)
        left.rowconfigure(2, weight=1)  # the last card takes the leftover height
        self._build_progress_card(left)
        self._build_week_card(left)
        self._build_someday_card(left)

        self._build_tasks_card(content)

    def _card_heading(self, parent, text: str) -> tk.Frame:
        """A card's small caps title, with room for controls on the right."""
        bar = tk.Frame(parent, bg=parent.cget("bg"))
        bar.pack(fill="x")
        tk.Label(bar, text=text, font=self._fonts.card_title,
                 bg=parent.cget("bg"), fg=t.C.TEXT_MUTED).pack(side="left")
        return bar

    def _build_progress_card(self, parent):
        card = Card(parent)
        card.grid(row=0, column=0, sticky="ew")
        self._card_heading(card.body, "MY PROGRESS")
        holder = tk.Frame(card.body, bg=card.fill)
        holder.pack(fill="x", pady=(14, 0))
        self._progress = ProgressPanel(holder, self._fonts)

    def _build_someday_card(self, parent):
        """Tasks with no due date — otherwise the easiest ones to forget."""
        card = Card(parent, autosize=False)
        card.grid(row=2, column=0, sticky="nsew", pady=(16, 0))
        self._card_heading(card.body, "SOMEDAY")
        self._someday = ScrollFrame(card.body, bg=card.fill)
        self._someday.pack(fill="both", expand=True, pady=(10, 0))
        self._someday_fill = card.fill

    def _build_week_card(self, parent):
        card = Card(parent)
        card.grid(row=1, column=0, sticky="ew", pady=(16, 0))
        bar = self._card_heading(card.body, "THIS WEEK")
        self._day_hint = tk.Label(bar, text="", font=self._fonts.caption,
                                  bg=card.fill, fg=t.C.ACCENT, cursor="hand2")
        self._day_hint.pack(side="right")
        self._day_hint.bind("<Button-1>", lambda _e: self.pick_day(None))

        holder = tk.Frame(card.body, bg=card.fill)
        holder.pack(fill="x", pady=(12, 0))
        self._week = WeekStrip(holder, self._fonts, on_pick=self.pick_day)

    def _build_tasks_card(self, parent):
        card = Card(parent, autosize=False, padx=16, pady=14)
        card.grid(row=0, column=1, sticky="nsew")

        head = tk.Frame(card.body, bg=card.fill)
        head.pack(fill="x")
        self._tasks_title = tk.Label(head, text="MY TASKS",
                                     font=self._fonts.card_title,
                                     bg=card.fill, fg=t.C.TEXT_MUTED)
        self._tasks_title.pack(side="left")

        search_card = Card(head, radius=15, padx=12, pady=7,
                           fill=t.C.CARD_SOFT, page=card.fill)
        search_card.pack(side="right")
        from .app import PlaceholderEntry  # local import avoids a cycle

        self._search = PlaceholderEntry(search_card.body, "Search tasks",
                                        self._fonts, on_change=self.refresh,
                                        width=20)
        self._search.pack(fill="x")

        pills = tk.Frame(card.body, bg=card.fill)
        pills.pack(fill="x", pady=(14, 12))
        for name in FILTERS:
            pill = PillButton(pills, name, self._fonts.small,
                              command=lambda n=name: self._set_filter(n),
                              fill=t.C.CARD_SOFT, fg=t.C.TEXT_MUTED,
                              hover=t.C.CARD_HOVER, page=card.fill,
                              padx=13, height=29)
            pill.pack(side="left", padx=(0, 7))
            self._filter_pills[name] = pill

        self._list = ScrollFrame(card.body, bg=card.fill)
        self._list.pack(fill="both", expand=True)
        self._paint_pills()

    # --- behaviour --------------------------------------------------------

    def _set_filter(self, name: str):
        self._filter = name
        self._paint_pills()
        self._list.to_top()
        self.refresh()

    def _paint_pills(self):
        for name, pill in self._filter_pills.items():
            if name == self._filter:
                pill.restyle(t.C.ACCENT, t.C.ON_ACCENT, t.C.ACCENT_HOVER)
            else:
                pill.restyle(t.C.CARD_SOFT, t.C.TEXT_MUTED, t.C.CARD_HOVER)

    def _update_preview(self):
        """Show what the typed line will become, as it is typed."""
        text = self._input.get().strip()
        if not text:
            self._preview.pack_forget()
            return

        parsed = parse_task_input(text)
        values = {
            "title": parsed.title,
            "due": parsed.due_date.strftime("%a, %d %b") if parsed.due_date else "",
            "note": parsed.description,
        }
        for key, (chip, label) in self._preview_chips.items():
            value = values[key]
            if value:
                label.configure(text=value if len(value) <= 60
                                else value[:57].rstrip() + "…")
                chip.pack(side="left", padx=(0, 18))
            else:
                chip.pack_forget()
        self._preview.pack(fill="x", pady=(10, 2))

    def _visible_tasks(self) -> List[Task]:
        tasks = self._service.list(include_done=True)
        if self._filter == "In progress":
            tasks = [task for task in tasks if not task.done]
        elif self._filter == "Completed":
            tasks = [task for task in tasks if task.done]
        elif self._filter == "Overdue":
            tasks = [task for task in tasks if task.is_overdue]

        if self._day_filter is not None:
            tasks = [task for task in tasks if task.due_date == self._day_filter]

        query = self._search.get().strip().lower()
        if query:
            tasks = [task for task in tasks
                     if query in task.title.lower()
                     or query in task.description.lower()]
        return tasks

    def refresh(self):
        every = self._service.list(include_done=True)
        self._progress.update_stats(
            total=len(every),
            done=sum(1 for task in every if task.done),
            overdue=sum(1 for task in every if task.is_overdue),
        )

        counts: Dict[date, int] = {}
        for task in every:
            if task.due_date and not task.done:
                counts[task.due_date] = counts.get(task.due_date, 0) + 1
        self._week.update(counts, self._day_filter)
        self._day_hint.configure(
            text=("clear " + self._day_filter.strftime("%d %b").lstrip("0")
                  if self._day_filter else ""))

        self._refresh_someday(every)

        for child in self._list.body.winfo_children():
            child.destroy()
        self._rows = []

        tasks = self._visible_tasks()
        self._tasks_title.configure(
            text="MY TASKS" if not tasks else f"MY TASKS  ({len(tasks)})")

        if not tasks:
            self._show_empty_state(bool(every))
            return

        for task in tasks:
            row = TaskRow(self._list.body, task, self._fonts,
                          on_toggle=self._app.toggle_task,
                          on_delete=self._app.delete_task)
            row.pack(fill="x", pady=(0, 8))
            self._rows.append(row)

    def _refresh_someday(self, every: List[Task]):
        """Fill the SOMEDAY card with the open, undated tasks."""
        for child in self._someday.body.winfo_children():
            child.destroy()

        undated = [task for task in every if task.due_date is None and not task.done]
        bg = self._someday_fill
        if not undated:
            tk.Label(self._someday.body,
                     text="Nothing without a date.\nTasks you add without a day "
                          "land here.",
                     font=self._fonts.small, bg=bg, fg=t.C.TEXT_FAINT,
                     justify="left", anchor="w").pack(fill="x", pady=(4, 0))
            return

        for task in undated:
            row = tk.Frame(self._someday.body, bg=bg, cursor="hand2")
            row.pack(fill="x", pady=(0, 2))
            dot = tk.Label(row, text="○", font=self._fonts.small, bg=bg,
                           fg=t.C.TEXT_FAINT)
            dot.pack(side="left")
            title = tk.Label(row, text=task.title, font=self._fonts.small, bg=bg,
                             fg=t.C.TEXT_MUTED, anchor="w")
            title.pack(side="left", fill="x", expand=True, padx=(8, 0))

            for widget in (row, dot, title):
                widget.bind("<Button-1>",
                            lambda _e, item=task: self._app.toggle_task(item))
                widget.bind("<Enter>", lambda _e, lbl=title, d=dot: (
                    lbl.configure(fg=t.C.TEXT), d.configure(fg=t.C.ACCENT)))
                widget.bind("<Leave>", lambda _e, lbl=title, d=dot: (
                    lbl.configure(fg=t.C.TEXT_MUTED),
                    d.configure(fg=t.C.TEXT_FAINT)))

    def _show_empty_state(self, has_tasks: bool):
        holder = tk.Frame(self._list.body, bg=t.C.CARD)
        holder.pack(fill="both", expand=True, pady=54)
        if has_tasks:
            headline = "Nothing here"
            hint = "Try a different filter, day or search term."
        else:
            headline = "No tasks yet"
            hint = ("Write a task the way you'd say it — "
                    "\"pay rent on the 25th\" — and press Enter.")
        tk.Label(holder, text=headline, font=self._fonts.body_bold,
                 bg=t.C.CARD, fg=t.C.TEXT_MUTED).pack()
        tk.Label(holder, text=hint, font=self._fonts.small,
                 bg=t.C.CARD, fg=t.C.TEXT_FAINT).pack(pady=(6, 0))

    def _add_task(self):
        text = self._input.get().strip()
        if not text:
            self._app.toast("Type what you need to do first.", t.C.DANGER)
            self._input.focus_set()
            return

        parsed = parse_task_input(text)
        if not parsed.title:
            self._app.toast(
                "That didn't leave anything to do — try a few more words.",
                t.C.DANGER)
            return

        try:
            task = self._service.add(parsed.title, parsed.due_date,
                                     parsed.description)
        except (ValueError, StorageError) as exc:
            self._app.toast(str(exc), t.C.DANGER)
            return

        self._input.clear()
        self._update_preview()
        self.refresh()
        self._app.toast(f"Added “{task.title}”.", t.C.SUCCESS)
        # Refocus last, after the list rebuild has settled, so the box is
        # genuinely ready for the next task rather than left in a stale
        # "focused but not receiving keys" state.
        self._input.focus_set()
