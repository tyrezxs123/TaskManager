"""Command-line interface: parses arguments and calls the service layer."""

from __future__ import annotations

import argparse
from typing import List, Optional

from ..config import DATA_FILE
from ..models import Task
from ..services import TaskService
from ..storage import StorageError, TaskRepository
from ..utils import format_due, parse_due, parse_task_input


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pame",
        description="A simple task manager. Add tasks with due dates and track them.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    add_p = sub.add_parser(
        "add",
        help="Add a task, written however you like",
        description="Write the task naturally — the due date and any note are "
                    "picked out for you. Example: "
                    "add \"Call the dentist next friday: ask about the crown\"",
    )
    add_p.add_argument("text", help="The task, in plain English")
    add_p.add_argument(
        "--due",
        help="Set the due date explicitly instead of reading it from the text",
        default=None,
    )
    add_p.add_argument(
        "--note",
        help="Set the description explicitly instead of reading it from the text",
        default=None,
    )
    add_p.add_argument(
        "--literal",
        action="store_true",
        help="Use the text exactly as the title, without interpreting it",
    )

    list_p = sub.add_parser("list", help="List tasks")
    list_p.add_argument(
        "--all",
        action="store_true",
        help="Include completed tasks",
    )

    done_p = sub.add_parser("done", help="Mark a task as complete")
    done_p.add_argument("id", type=int, help="The task ID (see 'list')")

    reopen_p = sub.add_parser("reopen", help="Mark a completed task as not done")
    reopen_p.add_argument("id", type=int, help="The task ID (see 'list')")

    remove_p = sub.add_parser("remove", help="Delete a task")
    remove_p.add_argument("id", type=int, help="The task ID (see 'list')")

    gui_p = sub.add_parser("gui", help="Open the desktop window")
    gui_p.add_argument("--classic", action="store_true",
                       help="Open the original Tk window instead")

    return parser


def _print_task_line(task: Task) -> None:
    box = "[x]" if task.done else "[ ]"
    flag = "  !! OVERDUE" if task.is_overdue else ""
    print(f"  {box} #{task.id:<3} {task.title}  -  {format_due(task.due_date)}{flag}")
    if task.description:
        print(f"          {task.description}")


def _print_tasks(tasks: List[Task]) -> None:
    if not tasks:
        print("No tasks. Add one with:  python main.py add \"My task tomorrow\"")
        return
    print(f"\n{len(tasks)} task(s):")
    for task in tasks:
        _print_task_line(task)
    print()


def _add(service: TaskService, args) -> Task:
    """Build a task from the command-line arguments."""
    if args.literal:
        title, due, note = args.text.strip(), None, ""
    else:
        parsed = parse_task_input(args.text)
        title, due, note = parsed.title, parsed.due_date, parsed.description

    # Explicit flags always win over anything read out of the text.
    if args.due is not None:
        due = parse_due(args.due)
    if args.note is not None:
        note = args.note

    return service.add(title, due, note)


def main(argv: Optional[List[str]] = None) -> int:
    """Entry point. Returns a process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "gui":
        from ..web import main as run_gui

        return run_gui(["--classic"] if args.classic else [])

    try:
        service = TaskService(TaskRepository(DATA_FILE))

        if args.command == "add":
            task = _add(service, args)
            print(f"Added task #{task.id}: {task.title}  ({format_due(task.due_date)})")
            if task.description:
                print(f"  note: {task.description}")

        elif args.command == "list":
            _print_tasks(service.list(include_done=args.all))

        elif args.command == "done":
            task = service.complete(args.id)
            print(f"Completed task #{task.id}: {task.title}")

        elif args.command == "reopen":
            task = service.reopen(args.id)
            print(f"Reopened task #{task.id}: {task.title}")

        elif args.command == "remove":
            task = service.remove(args.id)
            print(f"Removed task #{task.id}: {task.title}")

    except StorageError as exc:
        print(f"Error reading your tasks: {exc}")
        return 1
    except (ValueError, KeyError) as exc:
        print(f"Error: {exc}")
        return 1

    return 0
