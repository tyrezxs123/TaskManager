"""Shared JSON file handling for the repositories.

Reading is defensive and writing is atomic — see the notes on each function.
Both the tasks file and the events file go through here.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import List


class StorageError(RuntimeError):
    """A data file exists but could not be read or written."""


def read_list(path: Path) -> List:
    """Read a JSON list from `path`. Returns [] when the file is absent.

    Raises StorageError — never destroys the file — if the contents are not
    the list of objects we expect.
    """
    if not path.exists():
        return []

    try:
        # utf-8-sig so a file saved by Notepad or PowerShell — which add a
        # byte-order mark — still loads. Plain UTF-8 reads fine too.
        with path.open("r", encoding="utf-8-sig") as fh:
            raw = json.load(fh)
    except json.JSONDecodeError as exc:
        raise StorageError(
            f"{path.name} is not valid JSON (line {exc.lineno}). "
            "Fix or delete the file to continue — it has not been changed."
        ) from exc
    except OSError as exc:
        raise StorageError(f"Could not read {path}: {exc}") from exc

    if not isinstance(raw, list):
        raise StorageError(
            f"{path.name} should hold a list. It has not been changed.")
    return raw


def read_object(path: Path) -> dict:
    """Read a JSON object (mapping) from `path`. Returns {} when absent.

    Like `read_list`, this never destroys the file: a file that is present but
    not a JSON object raises StorageError instead.
    """
    if not path.exists():
        return {}

    try:
        with path.open("r", encoding="utf-8-sig") as fh:
            raw = json.load(fh)
    except json.JSONDecodeError as exc:
        raise StorageError(
            f"{path.name} is not valid JSON (line {exc.lineno}). "
            "Fix or delete the file to continue — it has not been changed."
        ) from exc
    except OSError as exc:
        raise StorageError(f"Could not read {path}: {exc}") from exc

    if not isinstance(raw, dict):
        raise StorageError(
            f"{path.name} should hold an object. It has not been changed.")
    return raw


def write_atomic(path: Path, data) -> None:
    """Write any JSON-serializable `data` to `path` via a temporary file and an
    atomic rename.

    A crash or power cut mid-write leaves the previous file intact rather than
    a half-written one.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, indent=2)

    # Write beside the real file so the final move stays on one volume.
    handle, temp_name = tempfile.mkstemp(dir=str(path.parent),
                                         prefix=f".{path.stem}-", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(temp_name, path)  # atomic on Windows and POSIX
    except OSError as exc:
        Path(temp_name).unlink(missing_ok=True)
        raise StorageError(f"Could not save to {path}: {exc}") from exc


def write_list_atomic(path: Path, items: List[dict]) -> None:
    """Write a JSON list to `path` atomically. See `write_atomic`."""
    write_atomic(path, items)
