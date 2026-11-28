"""The Event model — something that happens on a date.

Two flavours, told apart by whether they have a time:

* a **meeting** — "Standup at 9:30"
* a **note**    — "Ask Priya about the invoice"
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional

MAX_TITLE = 500
MAX_NOTE = 5000

_TIME_PATTERN = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def valid_time(value: object) -> Optional[str]:
    """Return a clean 'HH:MM' string, or None if it isn't one."""
    if isinstance(value, str) and _TIME_PATTERN.match(value.strip()):
        return value.strip()
    return None


@dataclass
class Event:
    """A meeting or a note pinned to one day."""

    id: int
    date: date
    title: str
    time: Optional[str] = None       # "HH:MM", 24-hour, or None for a note
    note: str = ""
    created_at: datetime = field(default_factory=datetime.now)

    @property
    def is_meeting(self) -> bool:
        return self.time is not None

    @property
    def display_time(self) -> str:
        """'9:30 am' for a meeting, 'Note' for anything untimed."""
        if self.time is None:
            return "Note"
        hour, minute = (int(part) for part in self.time.split(":"))
        suffix = "am" if hour < 12 else "pm"
        display_hour = hour % 12 or 12
        return f"{display_hour}:{minute:02d} {suffix}"

    @property
    def short_time(self) -> str:
        """'11am', '9:15am' — the compact form for narrow calendar cells."""
        if self.time is None:
            return ""
        hour, minute = (int(part) for part in self.time.split(":"))
        suffix = "am" if hour < 12 else "pm"
        display_hour = hour % 12 or 12
        if minute == 0:
            return f"{display_hour}{suffix}"
        return f"{display_hour}:{minute:02d}{suffix}"

    @property
    def sort_key(self):
        # Timed items first, in clock order; untimed notes after them.
        return (self.time is None, self.time or "", self.id)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "date": self.date.isoformat(),
            "title": self.title,
            "time": self.time,
            "note": self.note,
            "created_at": self.created_at.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Event":
        """Rebuild an Event from stored data, validating as it goes."""
        if not isinstance(data, dict):
            raise ValueError("Event entry is not an object.")

        event_id = data.get("id")
        if isinstance(event_id, bool) or not isinstance(event_id, int):
            raise ValueError(f"Event id must be a whole number, got {event_id!r}.")

        title = data.get("title")
        if not isinstance(title, str):
            raise ValueError(f"Event {event_id} has a non-text title.")

        when = data.get("date")
        if not isinstance(when, str) or not when:
            raise ValueError(f"Event {event_id} has no date.")

        note = data.get("note", "")
        if not isinstance(note, str):
            note = ""

        created_raw = data.get("created_at")
        created_at = (datetime.fromisoformat(created_raw)
                      if isinstance(created_raw, str) and created_raw
                      else datetime.now())

        return cls(
            id=event_id,
            date=date.fromisoformat(when),
            title=title[:MAX_TITLE],
            time=valid_time(data.get("time")),
            note=note[:MAX_NOTE],
            created_at=created_at,
        )
