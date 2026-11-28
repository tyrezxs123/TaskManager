"""The Note model — one free-form note with a title and a date."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

MAX_TITLE = 300
MAX_BODY = 10000


@dataclass
class Note:
    """A note: a title, the date it is about, and the body text."""

    id: int
    title: str
    date: date = field(default_factory=date.today)
    body: str = ""
    created_at: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> dict:
        """Convert the note to a JSON-serializable dictionary."""
        return {
            "id": self.id,
            "title": self.title,
            "date": self.date.isoformat(),
            "body": self.body,
            "created_at": self.created_at.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Note":
        """Rebuild a Note from a dictionary loaded from disk.

        Values are validated and coerced rather than trusted, so a corrupt or
        hand-edited file yields a sensible record or a clean error.
        """
        if not isinstance(data, dict):
            raise ValueError("Note entry is not an object.")

        note_id = data.get("id")
        if isinstance(note_id, bool) or not isinstance(note_id, int):
            raise ValueError(f"Note id must be a whole number, got {note_id!r}.")

        title = data.get("title")
        if not isinstance(title, str) or not title.strip():
            raise ValueError(f"Note {note_id} has no title.")

        day_raw = data.get("date")
        note_date = date.today()
        if isinstance(day_raw, str) and day_raw:
            try:
                note_date = date.fromisoformat(day_raw)
            except ValueError:
                pass

        body = data.get("body", "")
        if not isinstance(body, str):
            body = ""

        created_raw = data.get("created_at")
        created_at = (datetime.fromisoformat(created_raw)
                      if isinstance(created_raw, str) and created_raw
                      else datetime.now())

        return cls(
            id=note_id,
            title=title.strip()[:MAX_TITLE],
            date=note_date,
            body=body[:MAX_BODY],
            created_at=created_at,
        )
