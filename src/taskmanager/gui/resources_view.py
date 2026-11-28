"""The Resource Hub: folders of study material you can open and classify.

Left column: the folders you have made, plus a box to create a new one.
Right column: the materials in the selected folder, each tagged with a
category (Lab, Study, Assignment or anything you type). Adding a material
copies the chosen file into the app; opening one hands it to Windows.

Like the other views this is presentation only — every change goes through
ResourceService, reached via `app.resources`.
"""

from __future__ import annotations

import os
import tkinter as tk
from pathlib import Path
from tkinter import filedialog
from typing import Optional

from ..models import Resource
from ..storage import StorageError
from . import theme as t
from .dialogs import confirm
from .widgets import Card, PillButton, ScrollFrame

ALL_FOLDERS = None  # the "All materials" pseudo-selection


def _open_path(path: Path) -> bool:
    """Hand a file to whatever program Windows uses for it. True on success."""
    try:
        os.startfile(str(path))  # noqa: S606 — the whole point of the feature
        return True
    except (OSError, AttributeError):
        return False


class ResourcesView:
    """Folders on the left, the selected folder's materials on the right."""

    def __init__(self, parent: tk.Frame, app):
        self._app = app
        self._fonts = app.fonts
        self._service = app.resources
        self._selected_folder = ALL_FOLDERS   # None means "All materials"
        self._filter_category: Optional[str] = None

        frame = tk.Frame(parent, bg=t.C.BG)
        frame.pack(fill="both", expand=True, padx=28, pady=(4, 0))
        frame.columnconfigure(0, weight=0, minsize=250)
        frame.columnconfigure(1, weight=1)
        frame.rowconfigure(0, weight=1)
        self._frame = frame

        self._build_folders_card(frame)
        self._build_materials_card(frame)
        self.refresh()

    # --- left: folders ----------------------------------------------------

    def _build_folders_card(self, parent):
        card = Card(parent, autosize=False, padx=14, pady=14)
        card.grid(row=0, column=0, sticky="nsew", padx=(0, 16))
        self._folders_fill = card.fill

        tk.Label(card.body, text="FOLDERS", font=self._fonts.card_title,
                 bg=card.fill, fg=t.C.TEXT_MUTED, anchor="w").pack(fill="x")

        # Create a new folder.
        entry_card = Card(card.body, radius=12, padx=10, pady=7,
                          fill=t.C.CARD_SOFT, page=card.fill)
        entry_card.pack(fill="x", pady=(12, 8))
        from .app import PlaceholderEntry  # local import avoids a cycle

        self._new_folder = PlaceholderEntry(entry_card.body, "New folder name",
                                            self._fonts, width=16)
        self._new_folder.pack(fill="x")
        self._new_folder.bind("<Return>", lambda _e: self._add_folder())
        PillButton(card.body, "＋  Create folder", self._fonts.small_bold,
                   command=self._add_folder, fill=t.C.CARD_SOFT,
                   fg=t.C.TEXT_MUTED, hover=t.C.CARD_HOVER, page=card.fill,
                   height=30).pack(fill="x", pady=(0, 8))

        self._folder_list = ScrollFrame(card.body, bg=card.fill)
        self._folder_list.pack(fill="both", expand=True, pady=(4, 0))

    def focus_new_folder(self):
        self._new_folder.focus_set()

    def _add_folder(self):
        name = self._new_folder.get().strip()
        if not name:
            self._app.toast("Type a folder name first.", t.C.DANGER)
            self._new_folder.focus_set()
            return
        try:
            self._service.add_folder(name)
        except (ValueError, StorageError) as exc:
            self._app.toast(str(exc), t.C.DANGER)
            return
        self._new_folder.clear()
        self._selected_folder = name
        self.refresh()
        self._app.toast(f"Created folder “{name}”.", t.C.SUCCESS)

    def _select_folder(self, folder: Optional[str]):
        self._selected_folder = folder
        self._filter_category = None
        self.refresh()

    def _delete_folder(self, folder: str):
        count = self._service.count(folder)
        detail = (f"“{folder}” and its {count} material(s) will be removed for "
                  "good — the files are deleted too. There is no undo."
                  if count else
                  f"The empty folder “{folder}” will be removed.")
        if not confirm(self._app, "Delete this folder?", detail):
            return
        try:
            self._service.remove_folder(folder)
        except StorageError as exc:
            self._app.toast(str(exc), t.C.DANGER)
            return
        if self._selected_folder == folder:
            self._selected_folder = ALL_FOLDERS
        self.refresh()
        self._app.toast(f"Deleted folder “{folder}”.", t.C.TEXT_MUTED)

    def _folder_row(self, label: str, folder: Optional[str], count: int):
        active = folder == self._selected_folder
        fill = t.C.ACCENT_SOFT if active else self._folders_fill
        card = Card(self._folder_list.body, radius=11, padx=11, pady=8,
                    fill=fill, page=self._folders_fill)
        card.pack(fill="x", pady=(0, 5))
        row = card.body

        name = tk.Label(row, text=label, font=self._fonts.small_bold,
                        bg=fill, fg=t.C.ACCENT if active else t.C.TEXT,
                        anchor="w", cursor="hand2")
        name.pack(side="left", fill="x", expand=True)
        tally = tk.Label(row, text=str(count), font=self._fonts.caption,
                         bg=fill, fg=t.C.TEXT_FAINT, cursor="hand2")
        tally.pack(side="right")

        for widget in (row, name, tally):
            widget.bind("<Button-1>", lambda _e, f=folder: self._select_folder(f))

        if folder is not None:   # the "All" row can't be deleted
            remove = tk.Label(row, text="✕", font=self._fonts.caption, bg=fill,
                              fg=t.C.TEXT_FAINT, cursor="hand2", padx=6)
            remove.pack(side="right", padx=(4, 6))
            remove.bind("<Button-1>", lambda _e, f=folder: self._delete_folder(f))
            remove.bind("<Enter>", lambda _e, w=remove: w.configure(fg=t.C.DANGER))
            remove.bind("<Leave>",
                        lambda _e, w=remove: w.configure(fg=t.C.TEXT_FAINT))

    # --- right: materials -------------------------------------------------

    def _build_materials_card(self, parent):
        card = Card(parent, autosize=False, padx=16, pady=14)
        card.grid(row=0, column=1, sticky="nsew")
        self._materials_fill = card.fill

        head = tk.Frame(card.body, bg=card.fill)
        head.pack(fill="x")
        self._heading = tk.Label(head, text="ALL MATERIALS",
                                 font=self._fonts.card_title, bg=card.fill,
                                 fg=t.C.TEXT_MUTED)
        self._heading.pack(side="left")
        PillButton(head, "＋  Add material", self._fonts.small_bold,
                   command=self._add_material, fill=t.C.ACCENT,
                   fg=t.C.ON_ACCENT, hover=t.C.ACCENT_HOVER, page=card.fill,
                   height=30).pack(side="right")

        self._filter_row = tk.Frame(card.body, bg=card.fill)
        self._filter_row.pack(fill="x", pady=(12, 10))

        self._list = ScrollFrame(card.body, bg=card.fill)
        self._list.pack(fill="both", expand=True)

    def _set_category_filter(self, category: Optional[str]):
        self._filter_category = category
        self._list.to_top()
        self.refresh()

    def _add_material(self):
        path = filedialog.askopenfilename(
            parent=self._app, title="Choose a file to add")
        if not path:
            return
        source = Path(path)
        dialog = ResourceDialog(
            self._app, source, self._service.folders(),
            self._service.categories(),
            default_folder=self._selected_folder or "")
        self._app.wait_window(dialog)
        if not dialog.result:
            return
        data = dialog.result
        try:
            resource = self._service.add_resource(
                source, data["name"], data["folder"], data["category"],
                data["note"])
        except (ValueError, StorageError) as exc:
            self._app.toast(str(exc), t.C.DANGER)
            return
        self._selected_folder = resource.folder or ALL_FOLDERS
        self._filter_category = None
        self.refresh()
        self._app.toast(f"Added “{resource.name}”.", t.C.SUCCESS)

    def _open_material(self, resource: Resource):
        path = self._service.path_for(resource)
        if not path.exists():
            self._app.toast("That file is missing from the hub.", t.C.DANGER)
            return
        if not _open_path(path):
            self._app.toast("Windows could not open that file.", t.C.DANGER)

    def _delete_material(self, resource: Resource, widget=None):
        if not confirm(self._app, "Delete this material?",
                       f"“{resource.name}” and its file will be removed for "
                       "good — there is no undo."):
            return

        def remove():
            try:
                self._service.remove_resource(resource.id)
            except (KeyError, StorageError) as exc:
                self._app.toast(str(exc), t.C.DANGER)
                return
            self.refresh()
            self._app.toast(f"Deleted “{resource.name}”.", t.C.TEXT_MUTED)

        if widget is not None and widget.winfo_exists():
            widget.collapse(on_done=remove)
        else:
            remove()

    def _material_card(self, resource: Resource):
        card = Card(self._list.body, radius=t.ROW_RADIUS, padx=14, pady=11,
                    fill=t.C.CARD_SOFT, page=self._materials_fill)
        card.pack(fill="x", pady=(0, 8))
        row = card.body

        top = tk.Frame(row, bg=card.fill)
        top.pack(fill="x")

        if resource.category:
            tk.Label(top, text=resource.category.upper(), font=self._fonts.pill,
                     bg=t.C.ACCENT_SOFT, fg=t.C.ACCENT, padx=9,
                     pady=3).pack(side="left")

        remove = tk.Label(top, text="✕", font=self._fonts.small, bg=card.fill,
                          fg=t.C.TEXT_FAINT, cursor="hand2", padx=6)
        remove.pack(side="right", anchor="n")
        remove.bind("<Button-1>",
                    lambda _e: self._delete_material(resource, card))
        remove.bind("<Enter>", lambda _e: remove.configure(fg=t.C.DANGER))
        remove.bind("<Leave>", lambda _e: remove.configure(fg=t.C.TEXT_FAINT))

        PillButton(top, "Open", self._fonts.small_bold,
                   command=lambda: self._open_material(resource),
                   fill=t.C.CARD, fg=t.C.TEXT_MUTED, hover=t.C.CARD_HOVER,
                   page=card.fill, padx=13, height=27).pack(side="right",
                                                            padx=(0, 8))

        name = tk.Label(row, text=resource.name, font=self._fonts.task,
                        bg=card.fill, fg=t.C.TEXT, anchor="w", justify="left",
                        cursor="hand2")
        name.pack(fill="x", pady=(8, 0))
        name.bind("<Button-1>", lambda _e: self._open_material(resource))

        meta_bits = []
        if self._selected_folder is ALL_FOLDERS and resource.folder:
            meta_bits.append(resource.folder)
        if resource.original_name:
            meta_bits.append(resource.original_name)
        meta_bits.append(resource.created_at.strftime("added %d %b"))
        tk.Label(row, text="  ·  ".join(meta_bits), font=self._fonts.caption,
                 bg=card.fill, fg=t.C.TEXT_FAINT, anchor="w").pack(fill="x",
                                                                   pady=(3, 0))

        if resource.note:
            note = tk.Label(row, text=resource.note, font=self._fonts.note,
                            bg=card.fill, fg=t.C.TEXT_MUTED, anchor="w",
                            justify="left")
            note.pack(fill="x", pady=(4, 0))
            row.bind("<Configure>",
                     lambda e, lbl=note: lbl.configure(
                         wraplength=max(60, e.width - 8)))

    # --- painting ---------------------------------------------------------

    def refresh(self):
        folders = self._service.folders()
        total = len(self._service.resources())

        # Left: the folder list.
        for child in self._folder_list.body.winfo_children():
            child.destroy()
        self._folder_row(f"All materials", ALL_FOLDERS, total)
        for folder in folders:
            self._folder_row(folder, folder, self._service.count(folder))

        # Right: heading + category filter + the materials themselves.
        where = self._selected_folder
        self._heading.configure(
            text="ALL MATERIALS" if where is ALL_FOLDERS
            else where.upper())

        in_scope = self._service.resources(
            folder=None if where is ALL_FOLDERS else where)
        self._paint_filter_row(in_scope)

        shown = ([r for r in in_scope if r.category == self._filter_category]
                 if self._filter_category else in_scope)

        for child in self._list.body.winfo_children():
            child.destroy()
        if not shown:
            self._empty_state(bool(in_scope))
            return
        for resource in shown:
            self._material_card(resource)

    def _paint_filter_row(self, in_scope):
        for child in self._filter_row.winfo_children():
            child.destroy()
        categories = []
        for resource in in_scope:
            if resource.category and resource.category not in categories:
                categories.append(resource.category)
        if not categories:
            return

        def chip(label, value):
            active = value == self._filter_category
            PillButton(self._filter_row, label, self._fonts.small,
                       command=lambda: self._set_category_filter(value),
                       fill=t.C.ACCENT if active else t.C.CARD_SOFT,
                       fg=t.C.ON_ACCENT if active else t.C.TEXT_MUTED,
                       hover=t.C.ACCENT_HOVER if active else t.C.CARD_HOVER,
                       page=self._materials_fill, padx=12,
                       height=27).pack(side="left", padx=(0, 7))

        chip("All", None)
        for category in categories:
            chip(category, category)

    def _empty_state(self, has_any: bool):
        holder = tk.Frame(self._list.body, bg=self._materials_fill)
        holder.pack(fill="both", expand=True, pady=50)
        if has_any:
            headline, hint = ("Nothing in this category",
                              "Pick a different category above.")
        else:
            headline, hint = ("No materials yet",
                              "Click “Add material” to bring in a file and "
                              "classify it.")
        tk.Label(holder, text=headline, font=self._fonts.body_bold,
                 bg=self._materials_fill, fg=t.C.TEXT_MUTED).pack()
        tk.Label(holder, text=hint, font=self._fonts.small,
                 bg=self._materials_fill, fg=t.C.TEXT_FAINT).pack(pady=(6, 0))


class ResourceDialog(tk.Toplevel):
    """A themed form to name, file and classify a material being added."""

    WIDTH = 430

    def __init__(self, parent, source: Path, folders, categories,
                 default_folder: str = ""):
        super().__init__(parent, bg=t.C.BORDER_STRONG)
        self.result: Optional[dict] = None
        self._category = categories[0] if categories else ""

        self.overrideredirect(True)
        self.transient(parent)
        self.resizable(False, False)

        self._pad = 20
        card = Card(self, radius=t.RADIUS, padx=22, pady=self._pad,
                    page=t.C.BORDER_STRONG)
        card.pack(fill="both", expand=True, padx=1, pady=1)
        self._card = card
        fill = card.fill
        fonts = t.Fonts()
        self._fonts = fonts

        tk.Label(card.body, text="Add material", font=fonts.body_bold,
                 bg=fill, fg=t.C.TEXT, anchor="w").pack(fill="x")
        tk.Label(card.body, text=source.name, font=fonts.small, bg=fill,
                 fg=t.C.TEXT_MUTED, anchor="w").pack(fill="x", pady=(2, 0))

        self._name = self._field(card.body, "NAME", source.stem)
        self._folder = self._field(card.body, "FOLDER", default_folder,
                                   hint="e.g. CECL — type a new one to create it")

        tk.Label(card.body, text="CATEGORY", font=fonts.caption, bg=fill,
                 fg=t.C.TEXT_FAINT, anchor="w").pack(fill="x", pady=(14, 4))
        self._cat_row = tk.Frame(card.body, bg=fill)
        self._cat_row.pack(fill="x")
        self._cat_pills = {}
        for category in categories:
            pill = PillButton(self._cat_row, category, fonts.small,
                              command=lambda c=category: self._pick_category(c),
                              fill=t.C.CARD_SOFT, fg=t.C.TEXT_MUTED,
                              hover=t.C.CARD_HOVER, page=fill, padx=12,
                              height=27)
            pill.pack(side="left", padx=(0, 6), pady=(0, 6))
            self._cat_pills[category] = pill
        self._custom = self._field(card.body, "OR TYPE YOUR OWN LABEL", "",
                                   hint="leave blank to use the choice above")
        self._custom.bind("<KeyRelease>", lambda _e: self._on_custom())

        self._note = self._field(card.body, "NOTE (OPTIONAL)", "")

        buttons = tk.Frame(card.body, bg=fill)
        buttons.pack(fill="x", pady=(18, 0))
        PillButton(buttons, "Add", fonts.small_bold, command=self._accept,
                   fill=t.C.ACCENT, fg=t.C.ON_ACCENT, hover=t.C.ACCENT_HOVER,
                   page=fill, height=33).pack(side="right")
        PillButton(buttons, "Cancel", fonts.small_bold, command=self._cancel,
                   fill=t.C.CARD_SOFT, fg=t.C.TEXT_MUTED, hover=t.C.CARD_HOVER,
                   page=fill, height=33).pack(side="right", padx=(0, 8))

        self.bind("<Escape>", lambda _e: self._cancel())
        self.protocol("WM_DELETE_WINDOW", self._cancel)

        self._paint_category_pills()
        # Let the nested rounded input boxes collapse to their real height
        # before measuring, or the window comes out far taller than the form.
        self.update()
        self._place_over(parent)
        self.lift()
        self.attributes("-topmost", True)
        self.grab_set()
        self.focus_force()
        self._name.focus_set()
        self._name.select_range(0, "end")

    def _field(self, parent, caption: str, value: str, hint: str = ""):
        tk.Label(parent, text=caption, font=self._fonts.caption,
                 bg=self._card.fill, fg=t.C.TEXT_FAINT, anchor="w").pack(
                     fill="x", pady=(14, 4))
        box = Card(parent, radius=11, padx=11, pady=8, fill=t.C.CARD_SOFT,
                   page=self._card.fill)
        box.pack(fill="x")
        entry = tk.Entry(box.body, font=self._fonts.body, bd=0, relief="flat",
                         bg=box.fill, fg=t.C.TEXT, insertbackground=t.C.ACCENT,
                         highlightthickness=0)
        if value:
            entry.insert(0, value)
        entry.pack(fill="x")
        if hint:
            tk.Label(parent, text=hint, font=self._fonts.caption,
                     bg=self._card.fill, fg=t.C.TEXT_FAINT, anchor="w").pack(
                         fill="x", pady=(3, 0))
        return entry

    def _pick_category(self, category: str):
        self._category = category
        self._custom.delete(0, "end")
        self._paint_category_pills()

    def _on_custom(self):
        typed = self._custom.get().strip()
        if typed:
            self._category = ""      # custom text wins
        elif not self._category and self._cat_pills:
            self._category = next(iter(self._cat_pills))
        self._paint_category_pills()

    def _paint_category_pills(self):
        for category, pill in self._cat_pills.items():
            if category == self._category and not self._custom.get().strip():
                pill.restyle(t.C.ACCENT, t.C.ON_ACCENT, t.C.ACCENT_HOVER)
            else:
                pill.restyle(t.C.CARD_SOFT, t.C.TEXT_MUTED, t.C.CARD_HOVER)

    def _chosen_category(self) -> str:
        typed = self._custom.get().strip()
        return typed if typed else self._category

    def _accept(self):
        name = self._name.get().strip()
        if not name:
            name = self._name.get() or ""  # service falls back to filename
        self.result = {
            "name": name,
            "folder": self._folder.get().strip(),
            "category": self._chosen_category(),
            "note": self._note.get().strip(),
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
