"""Reads and writes notes to a JSON file on disk.

Loading is defensive: every entry is validated before it becomes a Note, and
nonsensical entries are skipped rather than crashing the app. Saving is atomic
(see storage/jsonfile.py).
"""

from __future__ import annotations

from pathlib import Path
from typing import List

from ..models import Note
from .jsonfile import StorageError, read_list, write_list_atomic

__all__ = ["StorageError", "NoteRepository"]


class NoteRepository:
    """Loads and saves the list of notes from/to a JSON file."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.skipped = 0  # entries dropped during the last load

    def load(self) -> List[Note]:
        """Return all stored notes (empty list if the file does not exist yet)."""
        self.skipped = 0
        notes: List[Note] = []
        seen_ids = set()

        for item in read_list(self.path):
            try:
                note = Note.from_dict(item)
            except (ValueError, TypeError):
                self.skipped += 1
                continue
            if note.id in seen_ids:
                self.skipped += 1
                continue
            seen_ids.add(note.id)
            notes.append(note)
        return notes

    def save(self, notes: List[Note]) -> None:
        """Write all notes to disk atomically, creating the folder if needed."""
        write_list_atomic(self.path, [note.to_dict() for note in notes])
