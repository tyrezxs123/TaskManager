"""The PAME desktop window — a two-column dashboard.

This is a presentation layer only: every change goes through TaskService, the
same one the command line uses, so both interfaces stay in sync.

Switching theme rebuilds the widgets rather than repainting them one by one —
simpler, and fast enough that it looks instant.
"""

from __future__ import annotations

import tkinter as tk
from datetime import date, datetime
from typing import Optional

from ..config import (DATA_FILE, EVENTS_FILE, EXAMS_FILE, NOTES_FILE,
                      RESOURCES_DIR, RESOURCES_FILE, load_settings,
                      save_settings)
from ..models import Task
from ..services import (EventService, ExamService, NoteService,
                        ResourceService, TaskService)
from ..storage import (EventRepository, ExamRepository, NoteRepository,
                       ResourceRepository, StorageError, TaskRepository)
from . import animate
from . import theme as t
from .dialogs import alert, confirm
from .widgets import NavRail, PillButton

NAV_ITEMS = (("home", "Home"), ("tasks", "Tasks"), ("calendar", "Calendar"),
             ("resources", "Resources"), ("exams", "Exams"), ("notes", "Notes"))


def _greeting() -> str:
    """"Good morning" / "afternoon" / "evening", by the clock."""
    hour = datetime.now().hour
    if hour < 12:
        return "Good morning"
    if hour < 18:
        return "Good afternoon"
    return "Good evening"


class PlaceholderEntry(tk.Entry):
    """An entry showing grey hint text until the user actually types.

    The hint survives focus (like a web placeholder) so the box never looks
    blank and unexplained.
    """

    def __init__(self, master, placeholder: str, fonts: t.Fonts,
                 on_change=None, **kwargs):
        super().__init__(master, font=fonts.body, bd=0, relief="flat",
                         bg=master.cget("bg"), fg=t.C.TEXT,
                         insertbackground=t.C.ACCENT, highlightthickness=0,
                         **kwargs)
        self._placeholder = placeholder
        self._showing = False
        self._on_change = on_change
        self.bind("<KeyPress>", self._on_key)
        self.bind("<KeyRelease>", lambda _e: self._changed())
        self.bind("<FocusOut>", lambda _e: self._show_placeholder())
        # A click must take real keyboard focus even when Tk still thinks this
        # box is focused from an earlier focus_set() — otherwise the first
        # click after adding a task lands on a "focused" box that isn't really
        # receiving keys, and you have to click elsewhere first. focus_force
        # settles that; the class binding after it still places the cursor.
        self.bind("<Button-1>", lambda _e: self.focus_force())
        self._show_placeholder()

    def _changed(self):
        if self._on_change is not None:
            self._on_change()

    def _show_placeholder(self):
        if not super().get():
            self._showing = True
            self.insert(0, self._placeholder)
            self.configure(fg=t.C.TEXT_FAINT)
            self.icursor(0)

    def _on_key(self, event):
        if not self._showing:
            return None
        if event.keysym in ("BackSpace", "Delete"):
            return "break"  # don't let the user nibble at the hint text
        if not event.char or not event.char.isprintable():
            return None  # Tab, Return, arrows and friends pass through
        self.delete(0, "end")
        self.configure(fg=t.C.TEXT)
        self._showing = False
        return None

    def get(self) -> str:
        return "" if self._showing else super().get()

    def set(self, text: str):
        self.delete(0, "end")
        self._showing = False
        if text:
            self.configure(fg=t.C.TEXT)
            self.insert(0, text)
        else:
            self._show_placeholder()

    def clear(self):
        self.set("")


class TaskManagerApp(tk.Tk):
    def __init__(self, service: TaskService, events: EventService,
                 resources: ResourceService, exams: ExamService,
                 notes: NoteService):
        super().__init__()
        self._service = service
        self._events = events
        self._resources = resources
        self._exams = exams
        self._notes = notes
        self._settings = load_settings()
        t.use(self._settings.get("theme", "dark"))

        self._fonts = t.Fonts()
        self._view = "home"
        self._home = None
        self._calendar = None
        self._tasks_page = None
        self._resources_page = None
        self._exams_page = None
        self._notes_page = None
        self._toast_job: Optional[str] = None

        self.title("PAME")
        self.minsize(1040, 680)
        self._centre(1320, 840)
        self.bind("<Control-d>", lambda _e: self._toggle_theme())

        self._container: Optional[tk.Frame] = None
        self._build_ui()
        self.after(50, self._focus_input)

    # --- small surface the views use --------------------------------------

    @property
    def fonts(self) -> t.Fonts:
        return self._fonts

    @property
    def tasks(self) -> TaskService:
        return self._service

    @property
    def events(self) -> EventService:
        return self._events

    @property
    def resources(self) -> ResourceService:
        return self._resources

    @property
    def exams(self) -> ExamService:
        return self._exams

    @property
    def notes(self) -> NoteService:
        return self._notes

    def toast(self, message: str, colour: str):
        self._toast(message, colour)

    def toggle_task(self, task: Task):
        self._toggle_task(task)

    def delete_task(self, task: Task, widget=None):
        self._delete_task(task, widget)

    def _focus_input(self):
        """Put the cursor where typing makes sense on the current page."""
        if self._view == "home" and self._home is not None:
            self._home.focus_input()
        elif self._view == "tasks" and self._tasks_page is not None:
            self._tasks_page.focus_search()
        elif self._view == "resources" and self._resources_page is not None:
            self._resources_page.focus_new_folder()
        elif self._view == "calendar" and self._calendar is not None:
            self._calendar.focus_entry()

    def _focus_composer(self):
        """The header's Add task button — jump home and put the cursor in."""
        self._go_to("home")
        self._focus_input()

    def _show_today(self):
        """The header's Today button, in whichever view is open."""
        if self._view == "calendar" and self._calendar is not None:
            self._calendar.select_day(date.today())
            return
        self._go_to("home")
        if self._home is not None:
            self._home.pick_day(date.today())

    # --- construction -----------------------------------------------------

    def _centre(self, width: int, height: int):
        width = min(width, self.winfo_screenwidth() - 80)
        height = min(height, self.winfo_screenheight() - 120)
        x = (self.winfo_screenwidth() - width) // 2
        y = max(0, (self.winfo_screenheight() - height) // 2 - 30)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def _build_ui(self, keep_input: str = "", keep_search: str = ""):
        """Create every widget. Called again when the theme changes."""
        self.configure(bg=t.C.BG)
        if self._container is not None:
            self._container.destroy()

        self._container = tk.Frame(self, bg=t.C.BG)
        self._container.pack(fill="both", expand=True)

        self._rail = NavRail(self._container, NAV_ITEMS, self._view,
                             on_select=self._go_to, fonts=self._fonts)
        self._rail.pack(side="left", fill="y")

        main = tk.Frame(self._container, bg=t.C.BG)
        main.pack(side="left", fill="both", expand=True)
        self._main = main

        self._build_header()
        self._view_area = tk.Frame(main, bg=t.C.BG)
        self._view_area.pack(fill="both", expand=True)
        self._build_statusbar()

        self._build_view(keep_input=keep_input, keep_search=keep_search)

    def _build_view(self, keep_input: str = "", keep_search: str = ""):
        """Fill the view area with whichever page is selected."""
        for child in self._view_area.winfo_children():
            child.destroy()
        self._home = None
        self._calendar = None
        self._tasks_page = None
        self._resources_page = None
        self._exams_page = None
        self._notes_page = None

        if self._view == "home":
            from .home_view import HomeView

            self._home = HomeView(self._view_area, self, keep_input, keep_search)
        elif self._view == "tasks":
            from .tasks_view import TasksView

            self._tasks_page = TasksView(self._view_area, self)
        elif self._view == "resources":
            from .resources_view import ResourcesView

            self._resources_page = ResourcesView(self._view_area, self)
        elif self._view == "exams":
            from .exams_view import ExamsView

            self._exams_page = ExamsView(self._view_area, self)
        elif self._view == "notes":
            from .notes_view import NotesView

            self._notes_page = NotesView(self._view_area, self)
        else:
            from .calendar_view import CalendarView

            self._calendar = CalendarView(self._view_area, self)
        self.refresh()
        # Settle the new page's geometry so its cards paint in the same frame
        # they appear, rather than flashing as blank panels for an instant.
        self._view_area.update_idletasks()

    def _go_to(self, view: str):
        """Switch pages from the left rail."""
        if view == self._view:
            return
        self._view = view
        self._rail.set_active(view)
        self._build_view()
        self.after(30, self._focus_input)

    def _build_header(self):
        header = tk.Frame(self._main, bg=t.C.BG)
        header.pack(fill="x", padx=28, pady=(20, 16))

        left = tk.Frame(header, bg=t.C.BG)
        left.pack(side="left")
        tk.Label(left, text=date.today().strftime("%a, %d %b"),
                 font=self._fonts.small, bg=t.C.BG,
                 fg=t.C.TEXT_MUTED).pack(anchor="w")

        line = tk.Frame(left, bg=t.C.BG)
        line.pack(anchor="w", pady=(6, 0))
        name = self._settings.get("name", "").strip()
        self._hello = tk.Label(
            line, text=f"{_greeting()}, {name}!" if name else f"{_greeting()}!",
            font=self._fonts.greeting, bg=t.C.BG, fg=t.C.TEXT, cursor="hand2")
        self._hello.pack(side="left")
        self._hello.bind("<Button-1>", lambda _e: self._edit_name())
        tk.Label(left, text="What would you like to get done?",
                 font=self._fonts.greeting_sub, bg=t.C.BG,
                 fg=t.C.TEXT_FAINT).pack(anchor="w")

        actions = tk.Frame(header, bg=t.C.BG)
        actions.pack(side="right", pady=(10, 0))
        PillButton(actions, "＋  Add task", self._fonts.small_bold,
                   command=self._focus_composer,
                   fill=t.C.ACCENT, fg=t.C.ON_ACCENT, hover=t.C.ACCENT_HOVER,
                   page=t.C.BG).pack(side="left", padx=(0, 8))
        PillButton(actions, "Today", self._fonts.small_bold,
                   command=self._show_today,
                   fill=t.C.CARD, fg=t.C.TEXT_MUTED, hover=t.C.CARD_HOVER,
                   page=t.C.BG).pack(side="left", padx=(0, 8))
        PillButton(actions,
                   "☀  Light" if t.C.name == "dark" else "☾  Dark",
                   self._fonts.small_bold, command=self._toggle_theme,
                   fill=t.C.CARD, fg=t.C.TEXT_MUTED, hover=t.C.CARD_HOVER,
                   page=t.C.BG).pack(side="left")

    def _build_statusbar(self):
        self._status = tk.Label(self._main, text="", font=self._fonts.small,
                                bg=t.C.BG, fg=t.C.TEXT_MUTED, anchor="w")
        self._status.pack(fill="x", padx=30, pady=(10, 14))

    # --- theme and name ---------------------------------------------------

    def _toggle_theme(self):
        new_theme = "light" if t.C.name == "dark" else "dark"
        t.use(new_theme)
        self._settings["theme"] = new_theme
        save_settings(self._settings)

        # Carry the Home composer/search text across the rebuild, if shown.
        on_home = self._view == "home" and self._home is not None
        kept_input = self._home.input_text() if on_home else ""
        kept_search = self._home.search_text() if on_home else ""
        self._fonts = t.Fonts()
        self._build_ui(keep_input=kept_input, keep_search=kept_search)

    def _edit_name(self):
        """Click the greeting to set who it greets."""
        entry = tk.Entry(self._hello.master, font=self._fonts.greeting,
                         bd=0, relief="flat", bg=t.C.BG, fg=t.C.TEXT,
                         insertbackground=t.C.ACCENT, highlightthickness=1,
                         highlightbackground=t.C.BORDER_STRONG,
                         highlightcolor=t.C.ACCENT, width=14)
        entry.insert(0, self._settings.get("name", ""))
        self._hello.pack_forget()
        entry.pack(side="left")
        entry.focus_set()
        entry.select_range(0, "end")

        def finish(_event=None):
            name = entry.get().strip()[:30]
            self._settings["name"] = name
            save_settings(self._settings)
            entry.destroy()
            self._hello.configure(
                text=f"{_greeting()}, {name}!" if name else f"{_greeting()}!")
            self._hello.pack(side="left")

        entry.bind("<Return>", finish)
        entry.bind("<Escape>", lambda _e: (entry.destroy(),
                                           self._hello.pack(side="left")))
        entry.bind("<FocusOut>", finish)

    # --- behaviour --------------------------------------------------------

    def refresh(self):
        """Redraw whichever view is showing."""
        page = {"home": self._home, "tasks": self._tasks_page,
                "calendar": self._calendar,
                "resources": self._resources_page,
                "exams": self._exams_page,
                "notes": self._notes_page}.get(self._view)
        if page is not None:
            page.refresh()

    def _toggle_task(self, task: Task):
        try:
            if task.done:
                self._service.reopen(task.id)
                message = f"Moved “{task.title}” back to in progress."
            else:
                self._service.complete(task.id)
                message = f"Completed “{task.title}”."
        except StorageError as exc:
            self._toast(str(exc), t.C.DANGER)
            return
        self.refresh()
        self._toast(message, t.C.SUCCESS)

    def _delete_task(self, task: Task, widget=None):
        if not confirm(self, "Delete this task?",
                       f"“{task.title}” will be removed for good — "
                       "there is no undo."):
            return

        def remove():
            try:
                self._service.remove(task.id)
            except StorageError as exc:
                self._toast(str(exc), t.C.DANGER)
                return
            self.refresh()
            self._toast(f"Deleted “{task.title}”.", t.C.TEXT_MUTED)

        # Let the card shrink away first so the list doesn't just jump.
        if widget is not None and widget.winfo_exists():
            widget.collapse(on_done=remove)
        else:
            remove()

    def _toast(self, message: str, colour: str):
        if self._toast_job is not None:
            self.after_cancel(self._toast_job)
        self._status.configure(text=message)
        self._toast_colour = colour
        animate.start(self._status, "fade", 200,
                      lambda p: self._status.configure(
                          fg=t.blend(t.C.BG, colour, p)))
        self._toast_job = self.after(5000, self._clear_toast)

    def _clear_toast(self):
        self._toast_job = None
        colour = getattr(self, "_toast_colour", t.C.TEXT_MUTED)
        animate.start(self._status, "fade", 450,
                      lambda p: self._status.configure(
                          fg=t.blend(colour, t.C.BG, p)),
                      lambda: self._status.configure(text=""))


def main() -> int:
    """Open the PAME window. Returns a process exit code."""
    _enable_dpi_awareness()
    try:
        service = TaskService(TaskRepository(DATA_FILE))
        events = EventService(EventRepository(EVENTS_FILE))
        resources = ResourceService(ResourceRepository(RESOURCES_FILE),
                                    RESOURCES_DIR)
        exams = ExamService(ExamRepository(EXAMS_FILE))
        notes = NoteService(NoteRepository(NOTES_FILE))
    except StorageError as exc:
        # Themed even here, so the very first thing you might see still looks
        # like the app rather than a Windows system box.
        root = tk.Tk()
        root.withdraw()
        t.use(load_settings().get("theme", "dark"))
        alert(root, "PAME could not start", str(exc))
        root.destroy()
        return 1

    TaskManagerApp(service, events, resources, exams, notes).mainloop()
    return 0


def _enable_dpi_awareness() -> None:
    """Ask Windows for crisp text on high-DPI displays. Harmless elsewhere."""
    try:
        from ctypes import windll

        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
