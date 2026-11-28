"""Calendar operations: add, list by day or month, remove.

Like TaskService this knows nothing about the interface, so the window and the
command line could both use it.
"""

from __future__ import annotations

from datetime import date
from typing import Dict, List, Optional

from ..models import Event
from ..storage.event_repository import EventRepository
from ..utils import parse_event_input


class EventService:
    """High-level operations on the collection of meetings and notes."""

    def __init__(self, repository: EventRepository) -> None:
        self._repo = repository
        self._events: List[Event] = repository.load()

    def add(self, when: date, title: str, time: Optional[str] = None,
            note: str = "") -> Event:
        """Create an event on `when` and persist it."""
        title = title.strip()
        if not title:
            raise ValueError("Give the meeting or note a name.")
        event = Event(id=self._next_id(), date=when, title=title, time=time,
                      note=note.strip())
        self._events.append(event)
        self._repo.save(self._events)
        return event

    def add_from_text(self, when: date, text: str) -> Event:
        """Create an event from plain text, reading a time out of it.

        "Standup at 9:30" becomes a 09:30 meeting; text with no time becomes
        an untimed note.
        """
        parsed = parse_event_input(text)
        return self.add(when, parsed.title, parsed.time, parsed.note)

    def for_day(self, when: date) -> List[Event]:
        """Events on one day, timed ones first in clock order."""
        return sorted((e for e in self._events if e.date == when),
                      key=lambda e: e.sort_key)

    def all(self) -> List[Event]:
        """Every event, for callers that group them themselves."""
        return list(self._events)

    def counts_by_date(self) -> Dict[date, int]:
        """How many events fall on each date."""
        counts: Dict[date, int] = {}
        for event in self._events:
            counts[event.date] = counts.get(event.date, 0) + 1
        return counts

    def remove(self, event_id: int) -> Event:
        """Delete an event."""
        event = self._require(event_id)
        self._events.remove(event)
        self._repo.save(self._events)
        return event

    # --- internal helpers -------------------------------------------------

    def _next_id(self) -> int:
        return max((e.id for e in self._events), default=0) + 1

    def _require(self, event_id: int) -> Event:
        for event in self._events:
            if event.id == event_id:
                return event
        raise KeyError(f"No event with id {event_id}.")
