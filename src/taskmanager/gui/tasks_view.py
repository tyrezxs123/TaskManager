"""The Tasks page: every task as a card you can read and edit.

Each card holds the title and the description in editable fields. Nothing is
written until you press Save, and Save only appears once something actually
changed — so clicking around can't quietly alter your tasks.
"""

from __future__ import annotations

import tkinter as tk
from datetime import date
from typing import List, Optional

from ..models import Task
from ..storage import StorageError
from . import theme as t
from .dialogs import confirm
from .widgets import Card, PillButton, ScrollFrame

FILTERS = ("All", "In progress", "Completed", "Overdue")
COLUMNS = 2


class TaskCard(Card):
    """One task, with its title and description open for editing."""

    def __init__(self, parent, task: Task, view: "TasksView"):
        super().__init__(parent, radius=t.RADIUS, padx=16, pady=14,
                         fill=t.C.CARD_SOFT, page=t.C.CARD)
        self._task = task
        self._view = view
        self._fonts = view.fonts
        body = self.body

        # --- top line: tick, title, due pill --------------------------------
        head = tk.Frame(body, bg=self.fill)
        head.pack(fill="x")

        self._check = tk.Canvas(head, width=22, height=22, bg=self.fill,
                                highlightthickness=0, bd=0, cursor="hand2")
        self._check.pack(side="left", anchor="n")
        self._draw_check()
        self._check.bind("<Button-1>", lambda _e: view.toggle(task))

        pill_text, pill_fg, pill_bg = self._pill_style()
        tk.Label(head, text=pill_text, font=self._fonts.pill, bg=pill_bg,
                 fg=pill_fg, padx=9, pady=3).pack(side="right", anchor="n")

        self._title = tk.Entry(
            head, font=self._fonts.task, bd=0, relief="flat", bg=self.fill,
            fg=t.C.TEXT_FAINT if task.done else t.C.TEXT,
            insertbackground=t.C.ACCENT, highlightthickness=0)
        self._title.insert(0, task.title)
        self._title.pack(side="left", fill="x", expand=True, padx=(10, 10))
        self._title.bind("<KeyRelease>", lambda _e: self._check_dirty())

        # --- description ----------------------------------------------------
        box = Card(body, radius=10, padx=10, pady=8, fill=t.C.CARD,
                   page=self.fill)
        box.pack(fill="x", pady=(10, 0))
        self._note = tk.Text(
            box.body, height=3, wrap="word", font=self._fonts.note, bd=0,
            relief="flat", bg=box.fill, fg=t.C.TEXT_MUTED,
            insertbackground=t.C.ACCENT, highlightthickness=0,
            padx=0, pady=0)
        self._note.pack(fill="x")
        if task.description:
            self._note.insert("1.0", task.description)
        else:
            self._show_note_hint()
        self._note.bind("<KeyRelease>", lambda _e: self._check_dirty())
        self._note.bind("<FocusIn>", self._clear_note_hint)
        self._note.bind("<FocusOut>", lambda _e: self._restore_note_hint())

        # --- footer: when it was added, and the actions ---------------------
        foot = tk.Frame(body, bg=self.fill)
        foot.pack(fill="x", pady=(10, 0))
        tk.Label(foot, text=f"added {task.created_at.strftime('%d %b')}",
                 font=self._fonts.caption, bg=self.fill,
                 fg=t.C.TEXT_FAINT).pack(side="left")

        self._delete = tk.Label(foot, text="Delete", font=self._fonts.caption,
                                bg=self.fill, fg=t.C.TEXT_FAINT, cursor="hand2")
        self._delete.pack(side="right")
        self._delete.bind("<Button-1>", lambda _e: view.delete(task, self))
        self._delete.bind("<Enter>", lambda _e: self._delete.configure(fg=t.C.DANGER))
        self._delete.bind("<Leave>",
                          lambda _e: self._delete.configure(fg=t.C.TEXT_FAINT))

        # Save / Discard only exist while there are unsaved changes.
        self._actions = tk.Frame(body, bg=self.fill)
        self._save_button = PillButton(
            self._actions, "Save", self._fonts.small_bold, command=self._save,
            fill=t.C.ACCENT, fg=t.C.ON_ACCENT, hover=t.C.ACCENT_HOVER,
            page=self.fill, padx=14, height=28)
        self._save_button.pack(side="right")
        self._discard_button = PillButton(
            self._actions, "Discard", self._fonts.small_bold,
            command=self._discard, fill=t.C.CARD, fg=t.C.TEXT_MUTED,
            hover=t.C.CARD_HOVER, page=self.fill, padx=14, height=28)
        self._discard_button.pack(side="right", padx=(0, 8))

    # --- description placeholder -----------------------------------------

    def _show_note_hint(self):
        self._hint_showing = True
        self._note.delete("1.0", "end")
        self._note.insert("1.0", "Add a description…")
        self._note.configure(fg=t.C.TEXT_FAINT)

    def _clear_note_hint(self, _event=None):
        if getattr(self, "_hint_showing", False):
            self._note.delete("1.0", "end")
            self._hint_showing = False
        self._note.configure(fg=t.C.TEXT_MUTED)

    def _restore_note_hint(self):
        if not self._note.get("1.0", "end").strip() and not self._dirty():
            self._show_note_hint()

    def note_text(self) -> str:
        if getattr(self, "_hint_showing", False):
            return ""
        return self._note.get("1.0", "end").strip()

    # --- editing ----------------------------------------------------------

    def _dirty(self) -> bool:
        return (self._title.get().strip() != self._task.title
                or self.note_text() != self._task.description)

    def _check_dirty(self):
        if self._dirty():
            self._actions.pack(fill="x", pady=(10, 0))
        else:
            self._actions.pack_forget()

    def _save(self):
        title = self._title.get().strip()
        if not title:
            self._view.app.toast("A task needs a title.", t.C.DANGER)
            self._title.focus_set()
            return
        try:
            self._view.app.tasks.update(self._task.id, title=title,
                                        description=self.note_text())
        except (ValueError, StorageError) as exc:
            self._view.app.toast(str(exc), t.C.DANGER)
            return
        self._actions.pack_forget()
        self._view.app.toast(f"Saved “{title}”.", t.C.SUCCESS)

    def _discard(self):
        self._title.delete(0, "end")
        self._title.insert(0, self._task.title)
        self._note.delete("1.0", "end")
        self._hint_showing = False
        if self._task.description:
            self._note.insert("1.0", self._task.description)
            self._note.configure(fg=t.C.TEXT_MUTED)
        else:
            self._show_note_hint()
        self._actions.pack_forget()

    # --- appearance -------------------------------------------------------

    def _draw_check(self):
        self._check.delete("all")
        if self._task.done:
            self._check.create_oval(2, 2, 20, 20, fill=t.C.SUCCESS,
                                    outline=t.C.SUCCESS)
            self._check.create_line(7, 11, 10, 14, 15, 8, fill=t.C.ON_ACCENT,
                                    width=2, capstyle="round",
                                    joinstyle="round")
        else:
            self._check.create_oval(2, 2, 20, 20, outline=t.C.BORDER_STRONG,
                                    width=2)

    def _pill_style(self):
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


class TasksView:
    """Every task as an editable card."""

    def __init__(self, parent: tk.Frame, app):
        self.app = app
        self.fonts = app.fonts
        self._filter = "All"
        self._filter_pills = {}
        self._cards: List[TaskCard] = []

        card = Card(parent, autosize=False, padx=16, pady=14)
        card.pack(fill="both", expand=True, padx=28, pady=(4, 0))
        self._fill = card.fill

        head = tk.Frame(card.body, bg=card.fill)
        head.pack(fill="x")
        self._heading = tk.Label(head, text="ALL TASKS",
                                 font=self.fonts.card_title, bg=card.fill,
                                 fg=t.C.TEXT_MUTED)
        self._heading.pack(side="left")

        search_card = Card(head, radius=15, padx=12, pady=7,
                           fill=t.C.CARD_SOFT, page=card.fill)
        search_card.pack(side="right")
        from .app import PlaceholderEntry  # local import avoids a cycle

        self._search = PlaceholderEntry(search_card.body, "Search tasks",
                                        self.fonts, on_change=self.refresh,
                                        width=20)
        self._search.pack(fill="x")

        pills = tk.Frame(card.body, bg=card.fill)
        pills.pack(fill="x", pady=(14, 12))
        for name in FILTERS:
            pill = PillButton(pills, name, self.fonts.small,
                              command=lambda n=name: self._set_filter(n),
                              fill=t.C.CARD_SOFT, fg=t.C.TEXT_MUTED,
                              hover=t.C.CARD_HOVER, page=card.fill,
                              padx=13, height=29)
            pill.pack(side="left", padx=(0, 7))
            self._filter_pills[name] = pill

        self._list = ScrollFrame(card.body, bg=card.fill)
        self._list.pack(fill="both", expand=True)
        for column in range(COLUMNS):
            self._list.body.columnconfigure(column, weight=1, uniform="cards")

        self._paint_pills()
        self.refresh()

    # --- actions ----------------------------------------------------------

    def focus_search(self):
        self._search.focus_set()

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

    def toggle(self, task: Task):
        self.app.toggle_task(task)

    def delete(self, task: Task, card=None):
        self.app.delete_task(task, card)

    # --- painting ---------------------------------------------------------

    def _visible(self) -> List[Task]:
        tasks = self.app.tasks.list(include_done=True)
        if self._filter == "In progress":
            tasks = [task for task in tasks if not task.done]
        elif self._filter == "Completed":
            tasks = [task for task in tasks if task.done]
        elif self._filter == "Overdue":
            tasks = [task for task in tasks if task.is_overdue]

        query = self._search.get().strip().lower()
        if query:
            tasks = [task for task in tasks
                     if query in task.title.lower()
                     or query in task.description.lower()]
        return tasks

    def refresh(self):
        for child in self._list.body.winfo_children():
            child.destroy()
        self._cards = []

        tasks = self._visible()
        self._heading.configure(
            text="ALL TASKS" if not tasks else f"ALL TASKS  ({len(tasks)})")

        if not tasks:
            holder = tk.Frame(self._list.body, bg=self._fill)
            holder.grid(row=0, column=0, columnspan=COLUMNS, pady=50)
            tk.Label(holder, text="Nothing to show", font=self.fonts.body_bold,
                     bg=self._fill, fg=t.C.TEXT_MUTED).pack()
            tk.Label(holder,
                     text="Add tasks on Home — they all appear here as cards.",
                     font=self.fonts.small, bg=self._fill,
                     fg=t.C.TEXT_FAINT).pack(pady=(6, 0))
            return

        for index, task in enumerate(tasks):
            card = TaskCard(self._list.body, task, self)
            card.grid(row=index // COLUMNS, column=index % COLUMNS,
                      sticky="nsew", padx=(0, 8) if index % COLUMNS == 0 else 0,
                      pady=(0, 8))
            self._cards.append(card)
