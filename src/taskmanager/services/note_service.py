"""Business logic for notes: add, edit, remove and list.

Everything the GUI needs comes from here, so the same rules would hold if
another interface were added later.
"""

from __future__ import annotations

from datetime import date
from typing import List, Optional

from ..models import Note
from ..storage import NoteRepository


class NoteService:
    """Loads, stores and orders notes."""

    def __init__(self, repository: NoteRepository) -> None:
        self._repo = repository
        self._notes: List[Note] = repository.load()

    # --- reading ----------------------------------------------------------

    def list(self) -> List[Note]:
        """Every note, newest date first (ties broken by most recently added)."""
        return sorted(self._notes, key=lambda n: (n.date, n.created_at),
                      reverse=True)

    def count(self) -> int:
        return len(self._notes)

    # --- writing ----------------------------------------------------------

    def add(self, title: str, note_date: Optional[date] = None,
            body: str = "") -> Note:
        """Create a new note and persist it."""
        title = title.strip()
        if not title:
            raise ValueError("A note needs a title.")
        note = Note(id=self._next_id(), title=title,
                    date=note_date or date.today(), body=body.strip())
        self._notes.append(note)
        self._repo.save(self._notes)
        return note

    def update(self, note_id: int, title: str,
               note_date: Optional[date] = None, body: str = "") -> Note:
        """Overwrite a note's fields. Title still cannot be empty."""
        note = self._require(note_id)
        title = title.strip()
        if not title:
            raise ValueError("A note needs a title.")
        note.title = title
        note.date = note_date or note.date
        note.body = body.strip()
        self._repo.save(self._notes)
        return note

    def remove(self, note_id: int) -> Note:
        """Delete a note."""
        note = self._require(note_id)
        self._notes.remove(note)
        self._repo.save(self._notes)
        return note

    # --- internal helpers -------------------------------------------------

    def _next_id(self) -> int:
        return max((n.id for n in self._notes), default=0) + 1

    def _require(self, note_id: int) -> Note:
        for note in self._notes:
            if note.id == note_id:
                return note
        raise KeyError(f"No note with id {note_id}.")
