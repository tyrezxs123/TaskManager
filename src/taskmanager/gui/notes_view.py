"""The Notes page: free-form notes, each with a title and a date.

Add or edit a note through a themed form — title, a date picked from a mini
calendar, and a multi-line body. Notes show newest date first.

Like the other views this is presentation only — every change goes through
NoteService, reached via `app.notes`.
"""

from __future__ import annotations

import tkinter as tk
from datetime import date
from typing import Optional

from ..models import Note
from ..storage import StorageError
from . import theme as t
from .datepicker import DatePicker
from .dialogs import confirm
from .widgets import Card, PillButton, ScrollFrame

COLUMNS = 2


class NotesView:
    """Every note as a card, with add / edit / delete."""

    def __init__(self, parent: tk.Frame, app):
        self._app = app
        self._fonts = app.fonts
        self._service = app.notes

        card = Card(parent, autosize=False, padx=16, pady=14)
        card.pack(fill="both", expand=True, padx=28, pady=(4, 0))
        self._fill = card.fill

        head = tk.Frame(card.body, bg=card.fill)
        head.pack(fill="x")
        self._heading = tk.Label(head, text="NOTES", font=self._fonts.card_title,
                                 bg=card.fill, fg=t.C.TEXT_MUTED)
        self._heading.pack(side="left")
        PillButton(head, "＋  Add note", self._fonts.small_bold,
                   command=self._add_note, fill=t.C.ACCENT, fg=t.C.ON_ACCENT,
                   hover=t.C.ACCENT_HOVER, page=card.fill,
                   height=30).pack(side="right")

        self._list = ScrollFrame(card.body, bg=card.fill)
        self._list.pack(fill="both", expand=True, pady=(14, 0))
        for column in range(COLUMNS):
            self._list.body.columnconfigure(column, weight=1, uniform="notes")

        self.refresh()

    # --- actions ----------------------------------------------------------

    def focus_add(self):
        self._add_note()

    def _add_note(self):
        dialog = NoteDialog(self._app, self._fonts, title="Add note")
        self._app.wait_window(dialog)
        if not dialog.result:
            return
        data = dialog.result
        try:
            note = self._service.add(data["title"], data["date"], data["body"])
        except (ValueError, StorageError) as exc:
            self._app.toast(str(exc), t.C.DANGER)
            return
        self.refresh()
        self._app.toast(f"Added “{note.title}”.", t.C.SUCCESS)

    def _edit_note(self, note: Note):
        dialog = NoteDialog(self._app, self._fonts, title="Edit note", note=note)
        self._app.wait_window(dialog)
        if not dialog.result:
            return
        data = dialog.result
        try:
            self._service.update(note.id, data["title"], data["date"],
                                 data["body"])
        except (ValueError, KeyError, StorageError) as exc:
            self._app.toast(str(exc), t.C.DANGER)
            return
        self.refresh()
        self._app.toast(f"Updated “{data['title']}”.", t.C.SUCCESS)

    def _delete_note(self, note: Note, widget=None):
        if not confirm(self._app, "Delete this note?",
                       f"“{note.title}” will be removed for good — there is no "
                       "undo."):
            return

        def remove():
            try:
                self._service.remove(note.id)
            except (KeyError, StorageError) as exc:
                self._app.toast(str(exc), t.C.DANGER)
                return
            self.refresh()
            self._app.toast(f"Deleted “{note.title}”.", t.C.TEXT_MUTED)

        if widget is not None and widget.winfo_exists():
            widget.collapse(on_done=remove)
        else:
            remove()

    # --- painting ---------------------------------------------------------

    def _note_card(self, note: Note, row: int, column: int):
        card = Card(self._list.body, radius=t.RADIUS, padx=16, pady=14,
                    fill=t.C.CARD_SOFT, page=self._fill)
        card.grid(row=row, column=column, sticky="nsew",
                  padx=(0, 8) if column == 0 else 0, pady=(0, 8))
        body = card.body

        top = tk.Frame(body, bg=card.fill)
        top.pack(fill="x")
        tk.Label(top, text=note.title, font=self._fonts.task, bg=card.fill,
                 fg=t.C.TEXT, anchor="w", justify="left").pack(side="left")
        tk.Label(top, text=note.date.strftime("%d %b %Y").upper(),
                 font=self._fonts.pill, bg=t.C.ACCENT_SOFT, fg=t.C.ACCENT,
                 padx=9, pady=3).pack(side="right", anchor="n")

        preview = note.body.strip() or "No details."
        text = tk.Label(body, text=preview, font=self._fonts.note, bg=card.fill,
                        fg=t.C.TEXT_MUTED if note.body.strip() else t.C.TEXT_FAINT,
                        anchor="w", justify="left")
        text.pack(fill="x", pady=(8, 0))
        body.bind("<Configure>",
                  lambda e, lbl=text: lbl.configure(
                      wraplength=max(60, e.width - 8)))

        actions = tk.Frame(body, bg=card.fill)
        actions.pack(fill="x", pady=(12, 0))
        delete = tk.Label(actions, text="Delete", font=self._fonts.caption,
                          bg=card.fill, fg=t.C.TEXT_FAINT, cursor="hand2")
        delete.pack(side="left")
        delete.bind("<Button-1>", lambda _e: self._delete_note(note, card))
        delete.bind("<Enter>", lambda _e: delete.configure(fg=t.C.DANGER))
        delete.bind("<Leave>", lambda _e: delete.configure(fg=t.C.TEXT_FAINT))

        PillButton(actions, "Edit", self._fonts.small_bold,
                   command=lambda: self._edit_note(note), fill=t.C.CARD,
                   fg=t.C.TEXT_MUTED, hover=t.C.CARD_HOVER, page=card.fill,
                   padx=14, height=28).pack(side="right")

    def refresh(self):
        for child in self._list.body.winfo_children():
            child.destroy()

        notes = self._service.list()
        self._heading.configure(
            text="NOTES" if not notes else f"NOTES  ({len(notes)})")

        if not notes:
            holder = tk.Frame(self._list.body, bg=self._fill)
            holder.grid(row=0, column=0, columnspan=COLUMNS, pady=50)
            tk.Label(holder, text="No notes yet", font=self._fonts.body_bold,
                     bg=self._fill, fg=t.C.TEXT_MUTED).pack()
            tk.Label(holder, text="Click “Add note” to jot something down — "
                                  "with a title and a date.",
                     font=self._fonts.small, bg=self._fill,
                     fg=t.C.TEXT_FAINT).pack(pady=(6, 0))
            return

        for index, note in enumerate(notes):
            self._note_card(note, index // COLUMNS, index % COLUMNS)


class NoteDialog(tk.Toplevel):
    """A themed form to add or edit a note: title, date and body."""

    WIDTH = 440

    def __init__(self, parent, fonts, title: str, note: Optional[Note] = None):
        super().__init__(parent, bg=t.C.BORDER_STRONG)
        self.result: Optional[dict] = None
        self._fonts = fonts
        self._date = note.date if note else date.today()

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

        # Title
        tk.Label(card.body, text="TITLE", font=fonts.caption, bg=fill,
                 fg=t.C.TEXT_FAINT, anchor="w").pack(fill="x", pady=(14, 4))
        title_box = Card(card.body, radius=11, padx=11, pady=8,
                         fill=t.C.CARD_SOFT, page=fill)
        title_box.pack(fill="x")
        self._title = tk.Entry(title_box.body, font=fonts.body, bd=0,
                               relief="flat", bg=title_box.fill, fg=t.C.TEXT,
                               insertbackground=t.C.ACCENT, highlightthickness=0)
        if note:
            self._title.insert(0, note.title)
        self._title.pack(fill="x")
        self._title.bind("<Button-1>", lambda _e: self._title.focus_force())

        # Date — a read-out plus a button that opens the mini calendar.
        tk.Label(card.body, text="DATE", font=fonts.caption, bg=fill,
                 fg=t.C.TEXT_FAINT, anchor="w").pack(fill="x", pady=(14, 4))
        date_row = tk.Frame(card.body, bg=fill)
        date_row.pack(fill="x")
        PillButton(date_row, "Pick date", fonts.small_bold,
                   command=self._pick_date, fill=t.C.ACCENT, fg=t.C.ON_ACCENT,
                   hover=t.C.ACCENT_HOVER, page=fill, padx=13,
                   height=34).pack(side="right", padx=(8, 0))
        date_box = Card(date_row, radius=11, padx=11, pady=8,
                        fill=t.C.CARD_SOFT, page=fill)
        date_box.pack(side="left", fill="x", expand=True)
        self._date_label = tk.Label(date_box.body, text="", font=fonts.body,
                                    bg=date_box.fill, fg=t.C.TEXT, anchor="w")
        self._date_label.pack(fill="x")
        self._paint_date()

        # Body — multi-line.
        tk.Label(card.body, text="NOTE", font=fonts.caption, bg=fill,
                 fg=t.C.TEXT_FAINT, anchor="w").pack(fill="x", pady=(14, 4))
        body_box = Card(card.body, radius=11, padx=11, pady=8,
                        fill=t.C.CARD_SOFT, page=fill)
        body_box.pack(fill="x")
        self._body = tk.Text(body_box.body, height=6, wrap="word",
                             font=fonts.body, bd=0, relief="flat",
                             bg=body_box.fill, fg=t.C.TEXT,
                             insertbackground=t.C.ACCENT, highlightthickness=0,
                             padx=0, pady=0)
        if note and note.body:
            self._body.insert("1.0", note.body)
        self._body.pack(fill="x")

        buttons = tk.Frame(card.body, bg=fill)
        buttons.pack(fill="x", pady=(18, 0))
        PillButton(buttons, "Save" if note else "Add", fonts.small_bold,
                   command=self._accept, fill=t.C.ACCENT, fg=t.C.ON_ACCENT,
                   hover=t.C.ACCENT_HOVER, page=fill, height=33).pack(side="right")
        PillButton(buttons, "Cancel", fonts.small_bold, command=self._cancel,
                   fill=t.C.CARD_SOFT, fg=t.C.TEXT_MUTED, hover=t.C.CARD_HOVER,
                   page=fill, height=33).pack(side="right", padx=(0, 8))

        self.bind("<Escape>", lambda _e: self._cancel())
        self.protocol("WM_DELETE_WINDOW", self._cancel)

        try:
            self.update()
            self._place_over(parent)
            self.lift()
            self.attributes("-topmost", True)
            self.grab_set()
            self.focus_force()
            self._title.focus_set()
            self._title.select_range(0, "end")
        except tk.TclError:
            pass

    def _paint_date(self):
        self._date_label.configure(text=self._date.strftime("%A, %d %B %Y"))

    def _pick_date(self):
        try:
            self.grab_release()
        except tk.TclError:
            pass
        picker = DatePicker(self, self._fonts, initial=self._date)
        self.wait_window(picker)
        try:
            self.grab_set()
            self.focus_force()
        except tk.TclError:
            pass
        if picker.result:
            self._date = picker.result
            self._paint_date()

    def _accept(self):
        title = self._title.get().strip()
        if not title:
            self._title.focus_set()
            return
        self.result = {
            "title": title,
            "date": self._date,
            "body": self._body.get("1.0", "end").strip(),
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
        y = py + max(20, (ph - height) // 4)
        self.geometry(f"{width}x{height}+{max(0, x)}+{max(0, y)}")
