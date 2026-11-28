"""Where PAME keeps its files, and the small settings file.

Everything lives beside the program itself — nothing is written to hidden
system folders and nothing leaves this machine.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Optional


def _base_folder() -> Path:
    """The folder PAME stores data in.

    Running from source that is the project root. Running as the built .exe it
    is the folder holding the .exe, so the program stays portable: copy the
    folder to a USB stick and your tasks travel with it.
    """
    if getattr(sys, "frozen", False):  # set by PyInstaller
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


PROJECT_ROOT = _base_folder()
# TASKMANAGER_DATA_DIR points the app at a different data folder — handy for
# trying things out or running tests without touching your real tasks.
DATA_DIR = (Path(os.environ["TASKMANAGER_DATA_DIR"]).expanduser().resolve()
            if os.environ.get("TASKMANAGER_DATA_DIR")
            else PROJECT_ROOT / "data")
DATA_FILE = DATA_DIR / "tasks.json"
EVENTS_FILE = DATA_DIR / "events.json"
SETTINGS_FILE = DATA_DIR / "settings.json"
RESOURCES_FILE = DATA_DIR / "resources.json"
EXAMS_FILE = DATA_DIR / "exams.json"
NOTES_FILE = DATA_DIR / "notes.json"
# The Resource Hub copies each study material into here, under a subfolder per
# user-named folder. Kept inside data/ so the whole folder stays portable.
RESOURCES_DIR = DATA_DIR / "resources"
# A background picture the user chose, stored as a resized copy.
CUSTOM_BACKGROUND = DATA_DIR / "backgrounds" / "custom.jpg"

# The built-in backgrounds, in the order the picker shows them. Each has a day
# and a night version; the colours live in web/ui/app.css.
BACKGROUNDS = {
    "sky": "Sky", "sunset": "Sunset", "ocean": "Ocean", "forest": "Forest",
    "blossom": "Blossom", "lavender": "Lavender", "dune": "Dune",
    "glacier": "Glacier", "ember": "Ember", "graphite": "Graphite",
}
CUSTOM = "custom"

DEFAULT_SETTINGS = {"theme": "dark", "name": "", "background": "sky", "photo": None}

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _clean_photo(value) -> Optional[dict]:
    """The measured colour and brightness of the custom picture, if valid."""
    if not isinstance(value, dict):
        return None
    top, luma = value.get("top"), value.get("luma")
    if not (isinstance(top, str) and _HEX.match(top)):
        return None
    if isinstance(luma, bool) or not isinstance(luma, (int, float)) or not 0 <= luma <= 1:
        return None
    return {"top": top.lower(), "luma": round(float(luma), 3)}


def load_settings() -> dict:
    """Read the settings file, falling back to defaults if it is missing.

    Values are checked rather than trusted — this file is plain text on disk
    and may have been edited by hand.
    """
    settings = dict(DEFAULT_SETTINGS)
    try:
        with SETTINGS_FILE.open("r", encoding="utf-8-sig") as fh:
            stored = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return settings

    if isinstance(stored, dict):
        theme = stored.get("theme")
        if theme in ("light", "dark"):
            settings["theme"] = theme
        name = stored.get("name")
        if isinstance(name, str):
            settings["name"] = name.strip()[:30]
        settings["photo"] = _clean_photo(stored.get("photo"))
        background = stored.get("background")
        if background in BACKGROUNDS:
            settings["background"] = background
        elif background == CUSTOM and settings["photo"] and CUSTOM_BACKGROUND.is_file():
            settings["background"] = CUSTOM
    if not CUSTOM_BACKGROUND.is_file():
        settings["photo"] = None
    return settings


def save_settings(settings: dict) -> None:
    """Persist settings. Failure here is never worth interrupting the user."""
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with SETTINGS_FILE.open("w", encoding="utf-8") as fh:
            json.dump(settings, fh, indent=2)
    except OSError:
        pass
