"""Core task operations: add, list, complete, remove.

This layer holds the business logic and coordinates the repository. It knows
nothing about the command line, so it can be reused by any interface.
"""

from __future__ import annotations

from datetime import date
from typing import List, Optional

from ..models import Task
from ..storage import TaskRepository
from ..utils import parse_task_input


class TaskService:
    """High-level operations on the collection of tasks."""

    def __init__(self, repository: TaskRepository) -> None:
        self._repo = repository
        self._tasks: List[Task] = repository.load()

    def add(self, title: str, due_date: Optional[date] = None,
            description: str = "") -> Task:
        """Create a new task and persist it."""
        title = title.strip()
        if not title:
            raise ValueError("Task title cannot be empty.")
        task = Task(id=self._next_id(), title=title, due_date=due_date,
                    description=description.strip())
        self._tasks.append(task)
        self._repo.save(self._tasks)
        return task

    def add_from_text(self, text: str) -> Task:
        """Create a task from one line of plain English.

        "Call the dentist next friday: ask about the crown" becomes a title, a
        due date and a note. See utils.nlp for what it understands.
        """
        parsed = parse_task_input(text)
        return self.add(parsed.title, parsed.due_date, parsed.description)

    def list(self, include_done: bool = False) -> List[Task]:
        """Return tasks sorted by due date (open tasks first).

        Tasks with no due date sort after those that have one.
        """
        tasks = self._tasks if include_done else [t for t in self._tasks if not t.done]
        return sorted(tasks, key=self._sort_key)

    def complete(self, task_id: int) -> Task:
        """Mark a task as done."""
        task = self._require(task_id)
        task.done = True
        self._repo.save(self._tasks)
        return task

    def update(self, task_id: int, title: Optional[str] = None,
               description: Optional[str] = None) -> Task:
        """Change a task's wording. Anything left as None is untouched."""
        task = self._require(task_id)
        if title is not None:
            title = title.strip()
            if not title:
                raise ValueError("Task title cannot be empty.")
            task.title = title
        if description is not None:
            task.description = description.strip()
        self._repo.save(self._tasks)
        return task

    def set_due(self, task_id: int, due_date: Optional[date]) -> Task:
        """Move a task to another day, or clear its date with None."""
        task = self._require(task_id)
        task.due_date = due_date
        self._repo.save(self._tasks)
        return task

    def reopen(self, task_id: int) -> Task:
        """Mark a completed task as not done again."""
        task = self._require(task_id)
        task.done = False
        self._repo.save(self._tasks)
        return task

    def remove(self, task_id: int) -> Task:
        """Delete a task."""
        task = self._require(task_id)
        self._tasks.remove(task)
        self._repo.save(self._tasks)
        return task

    # --- internal helpers -------------------------------------------------

    def _next_id(self) -> int:
        return max((t.id for t in self._tasks), default=0) + 1

    def _require(self, task_id: int) -> Task:
        for task in self._tasks:
            if task.id == task_id:
                return task
        raise KeyError(f"No task with id {task_id}.")

    @staticmethod
    def _sort_key(task: Task):
        # Done last, then by due date (no-due-date last), then by id.
        return (task.done, task.due_date is None, task.due_date or date.max, task.id)
