"""The Task model — a single to-do item."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional

# Generous ceilings, purely so a corrupted or hand-edited tasks.json cannot
# push absurd amounts of text into the interface.
MAX_TITLE = 500
MAX_DESCRIPTION = 5000


@dataclass
class Task:
    """A task with a title, optional note, optional due date and a done flag."""

    id: int
    title: str
    due_date: Optional[date] = None
    done: bool = False
    description: str = ""
    created_at: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> dict:
        """Convert the task to a JSON-serializable dictionary."""
        return {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "due_date": self.due_date.isoformat() if self.due_date else None,
            "done": self.done,
            "created_at": self.created_at.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Task":
        """Rebuild a Task from a dictionary loaded from disk.

        Values are checked and coerced rather than trusted, so a corrupt or
        hand-edited file yields a sensible task or a clean error — never a
        half-built object. Files written by older versions (no description)
        still load.
        """
        if not isinstance(data, dict):
            raise ValueError("Task entry is not an object.")

        task_id = data.get("id")
        if isinstance(task_id, bool) or not isinstance(task_id, int):
            raise ValueError(f"Task id must be a whole number, got {task_id!r}.")

        title = data.get("title")
        if not isinstance(title, str):
            raise ValueError(f"Task {task_id} has a non-text title.")

        description = data.get("description", "")
        if not isinstance(description, str):
            description = ""

        due_raw = data.get("due_date")
        due_date = None
        if isinstance(due_raw, str) and due_raw:
            due_date = date.fromisoformat(due_raw)

        created_raw = data.get("created_at")
        created_at = (datetime.fromisoformat(created_raw)
                      if isinstance(created_raw, str) and created_raw
                      else datetime.now())

        return cls(
            id=task_id,
            title=title[:MAX_TITLE],
            due_date=due_date,
            done=bool(data.get("done", False)),
            description=description[:MAX_DESCRIPTION],
            created_at=created_at,
        )

    @property
    def is_overdue(self) -> bool:
        """True if the task has a past due date and is not yet done."""
        return bool(self.due_date and not self.done and self.due_date < date.today())
