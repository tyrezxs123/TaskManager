"""Reads and writes tasks to a JSON file on disk.

Loading is defensive: the file sits where anything could edit it, so every
entry is validated before it becomes a Task. Nonsensical entries are skipped
rather than crashing the app. Saving is atomic — see storage/jsonfile.py.
"""

from __future__ import annotations

from pathlib import Path
from typing import List

from ..models import Task
from .jsonfile import StorageError, read_list, write_list_atomic

__all__ = ["StorageError", "TaskRepository"]


class TaskRepository:
    """Loads and saves the list of tasks from/to a JSON file."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.skipped = 0  # entries dropped during the last load

    def load(self) -> List[Task]:
        """Return all stored tasks (empty list if the file does not exist yet)."""
        self.skipped = 0
        tasks: List[Task] = []
        seen_ids = set()

        for item in read_list(self.path):
            try:
                task = Task.from_dict(item)
            except (ValueError, TypeError):
                self.skipped += 1
                continue
            if task.id in seen_ids:
                self.skipped += 1
                continue
            seen_ids.add(task.id)
            tasks.append(task)
        return tasks

    def save(self, tasks: List[Task]) -> None:
        """Write all tasks to disk atomically, creating the folder if needed."""
        write_list_atomic(self.path, [task.to_dict() for task in tasks])
