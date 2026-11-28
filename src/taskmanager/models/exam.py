"""The Exam model — one exam the user is preparing for.

Every field except the name is free text, so it copes with however a timetable
phrases things ("Hall A", "28 July, 9:00 AM", "Written, closed book"). The
name is the one thing that must be present.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

MAX_FIELD = 300


def _clean(value, limit: int = MAX_FIELD) -> str:
    return value.strip()[:limit] if isinstance(value, str) else ""


@dataclass
class Exam:
    """An exam with a name, subject, location, time and format."""

    id: int
    name: str
    subject: str = ""
    location: str = ""
    time: str = ""
    exam_format: str = ""
    created_at: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> dict:
        """Convert the exam to a JSON-serializable dictionary."""
        return {
            "id": self.id,
            "name": self.name,
            "subject": self.subject,
            "location": self.location,
            "time": self.time,
            "format": self.exam_format,
            "created_at": self.created_at.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Exam":
        """Rebuild an Exam from a dictionary loaded from disk.

        Values are validated and coerced rather than trusted, so a corrupt or
        hand-edited file yields a sensible record or a clean error.
        """
        if not isinstance(data, dict):
            raise ValueError("Exam entry is not an object.")

        exam_id = data.get("id")
        if isinstance(exam_id, bool) or not isinstance(exam_id, int):
            raise ValueError(f"Exam id must be a whole number, got {exam_id!r}.")

        name = _clean(data.get("name"))
        if not name:
            raise ValueError(f"Exam {exam_id} has no name.")

        created_raw = data.get("created_at")
        created_at = (datetime.fromisoformat(created_raw)
                      if isinstance(created_raw, str) and created_raw
                      else datetime.now())

        return cls(
            id=exam_id,
            name=name,
            subject=_clean(data.get("subject")),
            location=_clean(data.get("location")),
            time=_clean(data.get("time")),
            exam_format=_clean(data.get("format")),
            created_at=created_at,
        )
