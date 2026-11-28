"""Reads and writes exams to a JSON file on disk.

Loading is defensive: every entry is validated before it becomes an Exam, and
nonsensical entries are skipped rather than crashing the app. Saving is atomic
(see storage/jsonfile.py).
"""

from __future__ import annotations

from pathlib import Path
from typing import List

from ..models import Exam
from .jsonfile import StorageError, read_list, write_list_atomic

__all__ = ["StorageError", "ExamRepository"]


class ExamRepository:
    """Loads and saves the list of exams from/to a JSON file."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.skipped = 0  # entries dropped during the last load

    def load(self) -> List[Exam]:
        """Return all stored exams (empty list if the file does not exist yet)."""
        self.skipped = 0
        exams: List[Exam] = []
        seen_ids = set()

        for item in read_list(self.path):
            try:
                exam = Exam.from_dict(item)
            except (ValueError, TypeError):
                self.skipped += 1
                continue
            if exam.id in seen_ids:
                self.skipped += 1
                continue
            seen_ids.add(exam.id)
            exams.append(exam)
        return exams

    def save(self, exams: List[Exam]) -> None:
        """Write all exams to disk atomically, creating the folder if needed."""
        write_list_atomic(self.path, [exam.to_dict() for exam in exams])
