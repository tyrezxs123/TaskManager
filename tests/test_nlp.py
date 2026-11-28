"""Check the natural-language parser against a table of realistic inputs.

Run it with:  python tests/test_nlp.py
"""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from taskmanager.utils.nlp import parse_task_input  # noqa: E402

TODAY = date(2026, 7, 20)  # a Monday

CASES = [
    # (input, expected title, expected due, expected description)
    ("Call the dentist tomorrow", "Call the dentist", date(2026, 7, 21), ""),
    ("submit the report by friday", "Submit the report", date(2026, 7, 24), ""),
    ("Pay rent on 25/07", "Pay rent", date(2026, 7, 25), ""),
    ("Pay rent on 2026-08-01", "Pay rent", date(2026, 8, 1), ""),
    ("Book flights in 3 weeks", "Book flights", date(2026, 8, 10), ""),
    ("Water the plants today", "Water the plants", date(2026, 7, 20), ""),
    ("Team sync next monday", "Team sync", date(2026, 7, 27), ""),
    ("Renew passport end of the month", "Renew passport", date(2026, 7, 31), ""),
    ("dinner with sam this weekend", "Dinner with sam", date(2026, 7, 25), ""),
    ("File taxes on 15 September", "File taxes", date(2026, 9, 15), ""),
    ("File taxes Sept 15 2027", "File taxes", date(2027, 9, 15), ""),
    ("remind me to buy milk", "Buy milk", None, ""),
    ("i need to finish the deck by wednesday", "Finish the deck", date(2026, 7, 22), ""),
    ("Groceries", "Groceries", None, ""),
    ("Doctor visit in 2 days: bring the old prescription and the x-rays",
     "Doctor visit", date(2026, 7, 22), "Bring the old prescription and the x-rays"),
    ("Fix the login bug - it only happens on mobile safari",
     "Fix the login bug", None, "It only happens on mobile safari"),
    ("Prepare slides tomorrow. Focus on the revenue section.",
     "Prepare slides", date(2026, 7, 21), "Focus on the revenue section"),
    ("Call mum note: her flight lands next friday",
     "Call mum", date(2026, 7, 31), "Her flight lands next friday"),
    ("Review PR #42 by tomorrow", "Review PR #42", date(2026, 7, 21), ""),
    # A colon straight after a date still separates the note.
    ("Call the dentist on 2026-07-16: ask about the crown",
     "Call the dentist", date(2026, 7, 16), "Ask about the crown"),
    # A clock time must not be mistaken for a title/note separator.
    ("Standup at 9:30 tomorrow", "Standup at 9:30", date(2026, 7, 21), ""),
    ("day after tomorrow submit timesheet", "Submit timesheet", date(2026, 7, 22), ""),
    ("", "", None, ""),
    ("tomorrow", "Tomorrow", date(2026, 7, 21), ""),
]

failures = 0
for text, want_title, want_due, want_desc in CASES:
    got = parse_task_input(text, today=TODAY)
    ok = (got.title == want_title and got.due_date == want_due
          and got.description == want_desc)
    if not ok:
        failures += 1
        print(f"FAIL  {text!r}")
        print(f"      title  got {got.title!r}   want {want_title!r}")
        print(f"      due    got {got.due_date}   want {want_due}")
        print(f"      desc   got {got.description!r}   want {want_desc!r}")

print(f"\n{len(CASES) - failures}/{len(CASES)} cases passed")
sys.exit(1 if failures else 0)
