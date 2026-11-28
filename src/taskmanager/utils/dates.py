"""Helpers for parsing and formatting due dates."""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Optional

from .nlp import find_date


def parse_due(text: Optional[str]) -> Optional[date]:
    """Parse a due-date string into a date.

    Accepts:
      - ISO dates:      2026-07-25
      - "today", "tomorrow"
      - "in N days":    "in 3 days"
      - "Nd" shorthand: "3d"

    Returns None if text is empty. Raises ValueError if it cannot be parsed.
    """
    if text is None:
        return None

    value = text.strip().lower()
    if not value:
        return None

    if value == "today":
        return date.today()
    if value == "tomorrow":
        return date.today() + timedelta(days=1)

    match = re.fullmatch(r"in\s+(\d+)\s+days?", value)
    if match:
        return date.today() + timedelta(days=int(match.group(1)))

    match = re.fullmatch(r"(\d+)d", value)
    if match:
        return date.today() + timedelta(days=int(match.group(1)))

    try:
        return date.fromisoformat(value)
    except ValueError:
        pass

    # Fall back to the natural-language rules ("next friday", "end of month",
    # "15 September"), but only if they explain the whole string — a partial
    # match would silently ignore the rest of what was typed.
    found = find_date(value)
    if found is not None:
        due, start, end = found
        if value[:start].strip() == "" and value[end:].strip() == "":
            return due

    raise ValueError(
        f"Could not understand due date: '{text}'. "
        "Try YYYY-MM-DD, 'today', 'tomorrow', 'next friday' or 'in 3 days'."
    )


def format_due(due: Optional[date]) -> str:
    """Format a due date for display, with a friendly relative hint."""
    if due is None:
        return "no due date"

    delta = (due - date.today()).days
    if delta == 0:
        hint = "today"
    elif delta == 1:
        hint = "tomorrow"
    elif delta < 0:
        hint = f"{abs(delta)}d overdue"
    else:
        hint = f"in {delta}d"

    return f"{due.isoformat()} ({hint})"
