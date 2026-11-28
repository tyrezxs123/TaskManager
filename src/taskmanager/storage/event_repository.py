"""Reads and writes calendar events to a JSON file on disk.

Same contract as TaskRepository: validated on load, atomic on save.
"""

from __future__ import annotations

from pathlib import Path
from typing import List

from ..models import Event
from .jsonfile import read_list, write_list_atomic


class EventRepository:
    """Loads and saves meetings and notes from/to a JSON file."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.skipped = 0  # entries dropped during the last load

    def load(self) -> List[Event]:
        """Return all stored events (empty list if the file does not exist)."""
        self.skipped = 0
        events: List[Event] = []
        seen_ids = set()

        for item in read_list(self.path):
            try:
                event = Event.from_dict(item)
            except (ValueError, TypeError):
                self.skipped += 1
                continue
            if event.id in seen_ids:
                self.skipped += 1
                continue
            seen_ids.add(event.id)
            events.append(event)
        return events

    def save(self, events: List[Event]) -> None:
        """Write all events to disk atomically."""
        write_list_atomic(self.path, [event.to_dict() for event in events])
