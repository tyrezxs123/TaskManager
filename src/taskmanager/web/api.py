"""The bridge between the window's web interface and the Python services.

Every public method on `Api` can be called from JavaScript as
``window.pywebview.api.<name>(...)``. The contract is deliberately small and
the same for every call:

* **One lock.** pywebview runs each call on its own thread, and the services
  are not written for concurrent use, so every call is serialised. A quick
  double-click can no longer interleave two saves.
* **Never raises across the bridge.** Each call returns an envelope::

      {"ok": true,  "data": <result>, "state": <snapshot>}
      {"ok": false, "error": "what went wrong, in plain words"}

  so the interface handles every error in exactly one place.
* **Fresh state after every change.** Calls that change something include a
  full snapshot of the data. The interface renders from that and never keeps
  its own copy of business rules (what counts as overdue, how things sort).
* **Disk is the source of truth.** `sync()` notices when a data file was
  changed outside the window — by the command line, or by hand — and reloads
  it, instead of silently overwriting those edits on the next save.

Nothing here imports pywebview at module level, so the bridge can be tested
without a window (see tests/test_api.py).
"""

from __future__ import annotations

import base64
import logging
import os
import re
import secrets
import threading
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from .. import config
from ..models import Event, Exam, Note, Resource, Task
from ..services import (EventService, ExamService, NoteService,
                        ResourceService, TaskService)
from ..services.exam_service import COMMON_FORMATS
from ..storage import (EventRepository, ExamRepository, NoteRepository,
                       ResourceRepository, StorageError, TaskRepository)
from ..utils import parse_event_input, parse_task_input
from .frame import TOP_EDGES, WINDOW_ACTIONS

log = logging.getLogger(__name__)

THEMES = ("light", "dark")
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")

# Picture formats accepted for a custom background. Pillow is told to try
# only these, so an odd file can never reach a decoder that shells out.
_PHOTO_FORMATS = ["JPEG", "PNG", "WEBP", "BMP", "GIF"]
_PHOTO_TYPES = ("Pictures (*.jpg;*.jpeg;*.png;*.webp;*.bmp;*.gif)",)
_PHOTO_MAX_BYTES = 60 * 1024 * 1024
_PHOTO_TARGET_BYTES = 650 * 1024   # keeps the page well under WebView2's 2 MB cap


def prepare_photo(source: Path, target: Path) -> dict:
    """Copy a picture in as a background: upright, resized, re-encoded.

    Returns what the interface needs to keep text readable over it: the
    average colour along the top edge (for the title bar) and the overall
    brightness from 0 to 1.
    """
    from PIL import Image, ImageOps, ImageStat, UnidentifiedImageError

    source = Path(source)
    try:
        size = source.stat().st_size
    except OSError:
        raise ValueError("That picture could not be found.") from None
    if size > _PHOTO_MAX_BYTES:
        raise ValueError("That picture is over 60 MB. Pick a smaller one.")

    try:
        with Image.open(source, formats=_PHOTO_FORMATS) as opened:
            picture = ImageOps.exif_transpose(opened).convert("RGB")
    except UnidentifiedImageError:
        raise ValueError("That file isn't a picture PAME can use. "
                         "Try a JPG, PNG or WebP.") from None
    except Image.DecompressionBombError:
        raise ValueError("That picture is too large to use.") from None
    except OSError as exc:
        raise ValueError(f"That picture could not be read ({exc}).") from None

    picture.thumbnail((1920, 1280), Image.LANCZOS)
    strip = picture.crop((0, 0, picture.width, max(1, picture.height // 25)))
    red, green, blue = strip.resize((1, 1), Image.BOX).getpixel((0, 0))
    luma = ImageStat.Stat(picture.convert("L").resize((64, 64))).mean[0] / 255

    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_suffix(".tmp")
    for quality, longest in ((84, 1920), (74, 1920), (70, 1600), (62, 1280)):
        if max(picture.size) > longest:
            picture.thumbnail((longest, longest), Image.LANCZOS)
        picture.save(temp, "JPEG", quality=quality, optimize=True, progressive=True)
        if temp.stat().st_size <= _PHOTO_TARGET_BYTES:
            break
    os.replace(temp, target)
    return {"top": f"#{red:02x}{green:02x}{blue:02x}", "luma": round(luma, 3)}


def photo_url(path: Path) -> Optional[str]:
    """The stored background picture as a data: URL, or None."""
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None
    return "data:image/jpeg;base64," + base64.b64encode(data).decode("ascii")


# --- the services, and keeping them in step with the files -----------------


@dataclass
class _Source:
    """One data file and how to (re)build the service that owns it."""

    path: Path
    build: Callable[[], Any]


class Backend:
    """Owns every service and notices when their files change on disk."""

    def __init__(self) -> None:
        self._sources: Dict[str, _Source] = {
            "tasks": _Source(config.DATA_FILE,
                             lambda: TaskService(TaskRepository(config.DATA_FILE))),
            "events": _Source(config.EVENTS_FILE,
                              lambda: EventService(EventRepository(config.EVENTS_FILE))),
            "notes": _Source(config.NOTES_FILE,
                             lambda: NoteService(NoteRepository(config.NOTES_FILE))),
            "exams": _Source(config.EXAMS_FILE,
                             lambda: ExamService(ExamRepository(config.EXAMS_FILE))),
            "resources": _Source(config.RESOURCES_FILE,
                                 lambda: ResourceService(
                                     ResourceRepository(config.RESOURCES_FILE),
                                     config.RESOURCES_DIR)),
        }
        # Raises StorageError for an unreadable file — the caller decides how
        # to tell the user. Nothing is modified on disk by loading.
        self._services = {key: source.build() for key, source in self._sources.items()}
        self._stamps = {key: _stamp(source.path) for key, source in self._sources.items()}

    @property
    def tasks(self) -> TaskService:
        return self._services["tasks"]

    @property
    def events(self) -> EventService:
        return self._services["events"]

    @property
    def notes(self) -> NoteService:
        return self._services["notes"]

    @property
    def exams(self) -> ExamService:
        return self._services["exams"]

    @property
    def resources(self) -> ResourceService:
        return self._services["resources"]

    def remember_files(self) -> None:
        """Record the files as they are now — called after our own saves."""
        self._stamps = {key: _stamp(source.path)
                        for key, source in self._sources.items()}

    def reload_changed(self) -> bool:
        """Reload any service whose file changed since we last looked.

        Returns True if anything was reloaded. A file that has become
        unreadable raises StorageError and the old in-memory copy is kept, so
        a half-finished hand edit can't blank the window.
        """
        changed = False
        for key, source in self._sources.items():
            stamp = _stamp(source.path)
            if stamp != self._stamps[key]:
                self._services[key] = source.build()
                self._stamps[key] = stamp
                changed = True
        return changed


def _stamp(path: Path):
    try:
        info = path.stat()
    except OSError:
        return None
    return (info.st_mtime_ns, info.st_size)


# --- turning models into plain JSON ---------------------------------------


def _task(task: Task) -> dict:
    return {
        "id": task.id,
        "title": task.title,
        "description": task.description,
        "due": task.due_date.isoformat() if task.due_date else None,
        "done": task.done,
        "overdue": task.is_overdue,
        "created": task.created_at.date().isoformat(),
    }


def _event(event: Event) -> dict:
    return {
        "id": event.id,
        "date": event.date.isoformat(),
        "title": event.title,
        "time": event.time,
        "note": event.note,
        "meeting": event.is_meeting,
        "displayTime": event.display_time,
        "shortTime": event.short_time,
    }


def _note(note: Note) -> dict:
    return {
        "id": note.id,
        "title": note.title,
        "date": note.date.isoformat(),
        "body": note.body,
        "created": note.created_at.isoformat(),
    }


def _exam(exam: Exam) -> dict:
    return {
        "id": exam.id,
        "name": exam.name,
        "subject": exam.subject,
        "location": exam.location,
        "time": exam.time,
        "format": exam.exam_format,
    }


def _resource(resource: Resource, path: Path) -> dict:
    return {
        "id": resource.id,
        "name": resource.name,
        "folder": resource.folder,
        "category": resource.category,
        "originalName": resource.original_name,
        "note": resource.note,
        "created": resource.created_at.date().isoformat(),
        "missing": not path.exists(),
    }


# --- small input checks ------------------------------------------------------


def _as_id(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or int(value) != value:
        raise ValueError("That item could not be found.")
    return int(value)


def _as_date(value: Any) -> date:
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise ValueError("That date isn't valid.") from None


def _as_text(value: Any, limit: int = 10_000) -> str:
    return value[:limit] if isinstance(value, str) else ""


class _NotFound(Exception):
    """Raised for a request about something that no longer exists."""


# --- the bridge ---------------------------------------------------------------


class Api:
    """Everything the web interface may ask Python to do."""

    def __init__(self, backend: Backend, settings: Optional[dict] = None,
                 on_chrome: Optional[Callable[[str, str, bool], None]] = None,
                 frame: Optional[Any] = None,
                 on_ready: Optional[Callable[[], None]] = None) -> None:
        self._backend = backend
        self._settings = dict(settings or config.load_settings())
        self._on_chrome = on_chrome
        self._frame = frame        # frame.WindowFrame, when PAME draws its title bar
        self._on_ready = on_ready  # swaps the loading card for the window (splash.py)
        self._chrome: Optional[tuple] = None   # last title-bar colours asked for
        self._window = None
        self._lock = threading.RLock()
        self._picked: Dict[str, Path] = {}   # token -> file chosen in a dialog

    def _attach(self, window) -> None:
        """Give the bridge the window, for file dialogs."""
        self._window = window

    def _apply_chrome(self) -> None:
        """Re-apply the last title-bar colours (used when the window appears)."""
        if self._chrome is not None and self._on_chrome is not None:
            try:
                self._on_chrome(*self._chrome)
            except Exception:  # purely cosmetic
                log.debug("Could not colour the title bar", exc_info=True)

    # --- the envelope -----------------------------------------------------

    def _run(self, action: Callable[[], Any], changes: bool = True) -> dict:
        with self._lock:
            try:
                data = action()
            except _NotFound as exc:
                return {"ok": False, "error": str(exc)}
            except KeyError:
                # The services raise KeyError for an id that is gone — most
                # often because it was deleted from the command line.
                self._sync_quietly()
                return {"ok": False, "error": "That item no longer exists.",
                        "state": self._snapshot()}
            except (ValueError, StorageError) as exc:
                return {"ok": False, "error": str(exc)}
            except OSError as exc:
                return {"ok": False, "error": f"Windows refused: {exc.strerror or exc}"}
            except Exception as exc:  # never let a bug kill the bridge
                log.exception("Bridge call failed")
                return {"ok": False, "error": f"Something went wrong ({exc})."}

            result = {"ok": True, "data": data}
            if changes:
                self._backend.remember_files()
                result["state"] = self._snapshot()
            return result

    def _sync_quietly(self) -> None:
        try:
            self._backend.reload_changed()
        except StorageError:
            pass

    def _snapshot(self) -> dict:
        b = self._backend
        resources = b.resources
        return {
            "today": date.today().isoformat(),
            "settings": {"theme": self._settings.get("theme", "dark"),
                         "name": self._settings.get("name", ""),
                         "background": self._settings.get("background", "sky"),
                         "photo": self._settings.get("photo")},
            "backgrounds": [{"id": key, "name": name}
                            for key, name in config.BACKGROUNDS.items()],
            "tasks": [_task(task) for task in b.tasks.list(include_done=True)],
            "events": [_event(event) for event in
                       sorted(b.events.all(), key=lambda e: (e.date, e.sort_key))],
            "notes": [_note(note) for note in b.notes.list()],
            "exams": [_exam(exam) for exam in b.exams.list()],
            "examFormats": list(COMMON_FORMATS),
            "folders": [{"name": name, "count": resources.count(name)}
                        for name in resources.folders()],
            "materials": [_resource(r, resources.path_for(r))
                          for r in resources.resources()],
            "categories": resources.categories(),
        }

    # --- reading ----------------------------------------------------------

    def snapshot(self) -> dict:
        """The whole state, for the first paint."""
        with self._lock:
            return self._snapshot()

    def get_state(self) -> dict:
        return self._run(lambda: None)

    def page_ready(self) -> dict:
        """The page is built and waiting behind the loading card.

        Runs the hand-over once, on its own thread, so this call returns at
        once and the hand-over is free to talk back to the page.
        """
        with self._lock:
            callback, self._on_ready = self._on_ready, None
        if callback is not None:
            threading.Thread(target=callback, name="pame-reveal", daemon=True).start()
        return {"ok": True, "data": None}

    def sync(self) -> dict:
        """Pick up changes made outside the window. Cheap when nothing changed."""
        def action():
            return self._backend.reload_changed()

        with self._lock:
            try:
                changed = action()
            except StorageError as exc:
                return {"ok": False, "error": str(exc)}
            if not changed:
                return {"ok": True, "data": False}
            return {"ok": True, "data": True, "state": self._snapshot()}

    def parse_task(self, text: Any) -> dict:
        """What a typed line will become — for the live preview."""
        def action():
            parsed = parse_task_input(_as_text(text, 2000))
            return {"title": parsed.title,
                    "due": parsed.due_date.isoformat() if parsed.due_date else None,
                    "note": parsed.description}
        return self._run(action, changes=False)

    def parse_event(self, text: Any) -> dict:
        def action():
            parsed = parse_event_input(_as_text(text, 2000))
            preview = Event(id=0, date=date.today(), title=parsed.title,
                            time=parsed.time, note=parsed.note)
            return {"title": parsed.title, "time": parsed.time,
                    "displayTime": preview.display_time if parsed.time else None,
                    "note": parsed.note}
        return self._run(action, changes=False)

    # --- settings ---------------------------------------------------------

    def set_theme(self, theme: Any) -> dict:
        if theme not in THEMES:
            return {"ok": False, "error": "Unknown theme."}

        def action():
            self._settings["theme"] = theme
            config.save_settings(self._settings)
        return self._run(action, changes=False)

    def set_background(self, background: Any) -> dict:
        """Switch to a built-in background, or back to your own picture."""
        def action():
            if background == config.CUSTOM:
                if not (self._settings.get("photo") and config.CUSTOM_BACKGROUND.is_file()):
                    raise _NotFound("Choose a picture first.")
            elif background not in config.BACKGROUNDS:
                raise ValueError("Unknown background.")
            self._settings["background"] = background
            config.save_settings(self._settings)
            return background
        return self._run(action, changes=False)

    def choose_background_image(self) -> dict:
        """Let the user pick a picture, copy it in and make it the background.

        The dialog, the copy and the resize all happen here in Python; the page
        only ever receives the finished picture, never a path on disk.
        """
        chosen = self._open_dialog(_PHOTO_TYPES)
        if not chosen:
            return {"ok": True, "data": None}

        def action():
            meta = prepare_photo(Path(chosen), config.CUSTOM_BACKGROUND)
            self._settings["photo"] = meta
            self._settings["background"] = config.CUSTOM
            config.save_settings(self._settings)
            return {"url": photo_url(config.CUSTOM_BACKGROUND), "photo": meta}
        return self._run(action, changes=False)

    def get_background_image(self) -> dict:
        """The stored picture, for when it was too big to put in the page."""
        return self._run(lambda: photo_url(config.CUSTOM_BACKGROUND)
                         if self._settings.get("photo") else None, changes=False)

    def remove_background_image(self) -> dict:
        """Forget the custom picture. Falls back to Sky if it was in use."""
        def action():
            config.CUSTOM_BACKGROUND.unlink(missing_ok=True)
            self._settings["photo"] = None
            if self._settings.get("background") == config.CUSTOM:
                self._settings["background"] = "sky"
            config.save_settings(self._settings)
            return self._settings["background"]
        return self._run(action, changes=False)

    def style_window(self, caption: Any, text: Any, dark: Any) -> dict:
        """Tint the Windows title bar to match whatever background is showing."""
        if not (isinstance(caption, str) and _HEX.match(caption)
                and isinstance(text, str) and _HEX.match(text)
                and isinstance(dark, bool)):
            return {"ok": False, "error": "Not a colour."}
        self._chrome = (caption, text, dark)
        self._apply_chrome()
        return {"ok": True, "data": None}

    # --- PAME's own title bar (no data is touched, so no lock) -----------

    def window_state(self) -> dict:
        """Whether the page draws the title bar, and whether it is maximized."""
        if self._frame is None:
            return {"ok": True, "data": {"custom": False, "nativeDrag": False, "maximized": False}}
        return {"ok": True, "data": self._frame.state()}

    def window_control(self, action: Any) -> dict:
        """The minimize, maximize/restore and close buttons."""
        if not isinstance(action, str) or action not in WINDOW_ACTIONS:
            return {"ok": False, "error": "Unknown window action."}
        if self._frame is None:
            return {"ok": False, "error": "There is no window to control."}
        self._frame.control(action)
        return {"ok": True, "data": None}

    def begin_resize(self, edge: Any) -> dict:
        """Resize from the top edge (the other edges are Windows' own)."""
        if not isinstance(edge, str) or edge not in TOP_EDGES:
            return {"ok": False, "error": "Unknown window edge."}
        if self._frame is not None:
            self._frame.begin_resize(edge)
        return {"ok": True, "data": None}

    def begin_drag(self) -> dict:
        """Move the window, on WebView2 runtimes without drag regions."""
        if self._frame is not None:
            self._frame.begin_drag()
        return {"ok": True, "data": None}

    def set_name(self, name: Any) -> dict:
        def action():
            self._settings["name"] = _as_text(name, 200).strip()[:30]
            config.save_settings(self._settings)
            return self._settings["name"]
        return self._run(action)

    # --- tasks ------------------------------------------------------------

    def add_task(self, text: Any) -> dict:
        def action():
            line = _as_text(text, 6000).strip()
            if not line:
                raise ValueError("Type what you need to do first.")
            parsed = parse_task_input(line)
            if not parsed.title:
                raise ValueError("That didn't leave anything to do. "
                                 "Try a few more words.")
            return _task(self._backend.tasks.add(
                parsed.title, parsed.due_date, parsed.description))
        return self._run(action)

    def toggle_task(self, task_id: Any) -> dict:
        def action():
            tasks = self._backend.tasks
            task = tasks._require(_as_id(task_id))
            changed = tasks.reopen(task.id) if task.done else tasks.complete(task.id)
            return _task(changed)
        return self._run(action)

    def update_task(self, task_id: Any, title: Any, description: Any) -> dict:
        def action():
            return _task(self._backend.tasks.update(
                _as_id(task_id), title=_as_text(title, 600),
                description=_as_text(description, 6000)))
        return self._run(action)

    def set_task_due(self, task_id: Any, due: Any) -> dict:
        def action():
            when = _as_date(due) if due else None
            return _task(self._backend.tasks.set_due(_as_id(task_id), when))
        return self._run(action)

    def delete_task(self, task_id: Any) -> dict:
        return self._run(lambda: _task(self._backend.tasks.remove(_as_id(task_id))))

    # --- calendar ---------------------------------------------------------

    def add_event(self, day: Any, text: Any) -> dict:
        def action():
            line = _as_text(text, 6000).strip()
            if not line:
                raise ValueError("Type a meeting or a note first.")
            return _event(self._backend.events.add_from_text(_as_date(day), line))
        return self._run(action)

    def delete_event(self, event_id: Any) -> dict:
        return self._run(lambda: _event(self._backend.events.remove(_as_id(event_id))))

    # --- notes ------------------------------------------------------------

    def add_note(self, title: Any, day: Any, body: Any) -> dict:
        def action():
            return _note(self._backend.notes.add(
                _as_text(title, 400), _as_date(day) if day else None,
                _as_text(body, 12000)))
        return self._run(action)

    def update_note(self, note_id: Any, title: Any, day: Any, body: Any) -> dict:
        def action():
            return _note(self._backend.notes.update(
                _as_id(note_id), _as_text(title, 400),
                _as_date(day) if day else None, _as_text(body, 12000)))
        return self._run(action)

    def delete_note(self, note_id: Any) -> dict:
        return self._run(lambda: _note(self._backend.notes.remove(_as_id(note_id))))

    # --- exams ------------------------------------------------------------

    @staticmethod
    def _exam_fields(fields: Any) -> dict:
        if not isinstance(fields, dict):
            raise ValueError("The exam form was empty.")
        return {key: _as_text(fields.get(key), 400)
                for key in ("name", "subject", "location", "time", "format")}

    def add_exam(self, fields: Any) -> dict:
        def action():
            f = self._exam_fields(fields)
            return _exam(self._backend.exams.add(
                f["name"], f["subject"], f["location"], f["time"], f["format"]))
        return self._run(action)

    def update_exam(self, exam_id: Any, fields: Any) -> dict:
        def action():
            f = self._exam_fields(fields)
            return _exam(self._backend.exams.update(
                _as_id(exam_id), f["name"], f["subject"], f["location"],
                f["time"], f["format"]))
        return self._run(action)

    def delete_exam(self, exam_id: Any) -> dict:
        return self._run(lambda: _exam(self._backend.exams.remove(_as_id(exam_id))))

    def export_exams(self) -> dict:
        """Ask where to save, then write every exam to a text file."""
        with self._lock:
            count = self._backend.exams.count()
        if count == 0:
            return {"ok": False, "error": "Add an exam before exporting."}
        # The dialog is shown outside the lock so the window stays usable.
        target = self._save_dialog("exams.txt", ("Text file (*.txt)",))
        if not target:
            return {"ok": True, "data": None}

        def action():
            path = self._backend.exams.export_text(Path(target))
            return {"count": self._backend.exams.count(), "file": path.name}
        return self._run(action, changes=False)

    # --- resources --------------------------------------------------------

    def add_folder(self, name: Any) -> dict:
        return self._run(lambda: self._backend.resources.add_folder(_as_text(name, 200)))

    def delete_folder(self, name: Any) -> dict:
        def action():
            folder = _as_text(name, 200)
            if folder not in self._backend.resources.folders():
                raise _NotFound("That folder no longer exists.")
            self._backend.resources.remove_folder(folder)
            return folder
        return self._run(action)

    def pick_material(self) -> dict:
        """Open a file dialog. Returns a token for the chosen file, not its path.

        The interface hands the token back to `add_material`, so the page can
        only ever add a file the user picked in this dialog — it cannot name
        an arbitrary path on disk itself.
        """
        chosen = self._open_dialog()
        if not chosen:
            return {"ok": True, "data": None}
        path = Path(chosen)
        token = secrets.token_urlsafe(12)
        with self._lock:
            self._picked = {token: path}   # only the latest pick is valid
        return {"ok": True, "data": {"token": token, "fileName": path.name,
                                     "stem": path.stem}}

    def add_material(self, token: Any, name: Any, folder: Any, category: Any,
                     note: Any) -> dict:
        def action():
            source = self._picked.pop(_as_text(token, 100), None)
            if source is None:
                raise _NotFound("Choose the file again — that selection expired.")
            resource = self._backend.resources.add_resource(
                source, _as_text(name, 300), _as_text(folder, 120),
                _as_text(category, 60), _as_text(note, 2000))
            return {"id": resource.id, "name": resource.name,
                    "folder": resource.folder}
        return self._run(action)

    def open_material(self, resource_id: Any) -> dict:
        def action():
            resources = self._backend.resources
            resource = resources._require(_as_id(resource_id))
            path = resources.path_for(resource)
            if not path.exists():
                raise _NotFound("That file is missing from the hub.")
            os.startfile(str(path))  # noqa: S606 — opening it is the feature
        return self._run(action, changes=False)

    def delete_material(self, resource_id: Any) -> dict:
        def action():
            removed = self._backend.resources.remove_resource(_as_id(resource_id))
            return {"id": removed.id, "name": removed.name}
        return self._run(action)

    # --- native dialogs -----------------------------------------------------

    def _open_dialog(self, types=()) -> Optional[str]:
        if self._window is None:
            return None
        from webview import FileDialog

        result = self._window.create_file_dialog(FileDialog.OPEN, file_types=tuple(types))
        return _first(result)

    def _save_dialog(self, filename: str, types) -> Optional[str]:
        if self._window is None:
            return None
        from webview import FileDialog

        result = self._window.create_file_dialog(
            FileDialog.SAVE, save_filename=filename, file_types=types)
        return _first(result)


def _first(result) -> Optional[str]:
    if not result:
        return None
    if isinstance(result, (list, tuple)):
        return str(result[0]) if result else None
    return str(result)
