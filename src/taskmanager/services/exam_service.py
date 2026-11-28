"""Business logic for exams.

Adds, edits and removes exams, and exports the whole list to a plain text file
the user can print or share. Everything the GUI needs comes from here, so the
same rules would hold if another interface were added later.
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from ..models import Exam
from ..storage import ExamRepository, StorageError

# Common exam formats, offered as quick picks in the add/edit form.
COMMON_FORMATS = ("Written", "MCQ", "Open book", "Closed book", "Online",
                  "Oral", "Practical")


class ExamService:
    """Loads, stores and exports exams."""

    def __init__(self, repository: ExamRepository) -> None:
        self._repo = repository
        self._exams: List[Exam] = repository.load()

    # --- reading ----------------------------------------------------------

    def list(self) -> List[Exam]:
        """Every exam, grouped by subject then name."""
        return sorted(self._exams, key=lambda e: (e.subject.lower(),
                                                  e.name.lower(), e.id))

    def count(self) -> int:
        return len(self._exams)

    # --- writing ----------------------------------------------------------

    def add(self, name: str, subject: str = "", location: str = "",
            time: str = "", exam_format: str = "") -> Exam:
        """Create a new exam and persist it."""
        name = name.strip()
        if not name:
            raise ValueError("An exam needs a name.")
        exam = Exam(id=self._next_id(), name=name, subject=subject.strip(),
                    location=location.strip(), time=time.strip(),
                    exam_format=exam_format.strip())
        self._exams.append(exam)
        self._repo.save(self._exams)
        return exam

    def update(self, exam_id: int, name: str, subject: str = "",
               location: str = "", time: str = "",
               exam_format: str = "") -> Exam:
        """Overwrite an exam's fields. Name still cannot be empty."""
        exam = self._require(exam_id)
        name = name.strip()
        if not name:
            raise ValueError("An exam needs a name.")
        exam.name = name
        exam.subject = subject.strip()
        exam.location = location.strip()
        exam.time = time.strip()
        exam.exam_format = exam_format.strip()
        self._repo.save(self._exams)
        return exam

    def remove(self, exam_id: int) -> Exam:
        """Delete an exam."""
        exam = self._require(exam_id)
        self._exams.remove(exam)
        self._repo.save(self._exams)
        return exam

    # --- export -----------------------------------------------------------

    def export_text(self, path: Path) -> Path:
        """Write every exam to a readable plain-text file at `path`."""
        exams = self.list()
        lines = ["EXAMS", "=====", ""]
        if not exams:
            lines.append("No exams yet.")
        else:
            for index, exam in enumerate(exams, start=1):
                heading = exam.name
                if exam.subject:
                    heading += f"  —  {exam.subject}"
                lines.append(f"{index}. {heading}")
                for label, value in (("Time", exam.time),
                                     ("Location", exam.location),
                                     ("Format", exam.exam_format)):
                    if value:
                        lines.append(f"     {label + ':':<10}{value}")
                lines.append("")
        lines.append(f"{len(exams)} exam(s) total.")

        path = Path(path)
        try:
            with path.open("w", encoding="utf-8") as fh:
                fh.write("\n".join(lines))
        except OSError as exc:
            raise StorageError(f"Could not write the file: {exc}") from exc
        return path

    # --- internal helpers -------------------------------------------------

    def _next_id(self) -> int:
        return max((e.id for e in self._exams), default=0) + 1

    def _require(self, exam_id: int) -> Exam:
        for exam in self._exams:
            if exam.id == exam_id:
                return exam
        raise KeyError(f"No exam with id {exam_id}.")
