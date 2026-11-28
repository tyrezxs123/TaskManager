"""Understand a plain-English task sentence.

Turns one line of text into three parts::

    "Call the dentist next friday: ask about the crown"
        title       -> "Call the dentist"
        due_date    -> the coming Friday
        description -> "Ask about the crown"

Everything here is offline string matching — no network, no external service.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Callable, List, Optional, Tuple

# --- vocabulary -----------------------------------------------------------

WEEKDAYS = {
    "monday": 0, "mon": 0,
    "tuesday": 1, "tues": 1, "tue": 1,
    "wednesday": 2, "weds": 2, "wed": 2,
    "thursday": 3, "thurs": 3, "thur": 3, "thu": 3,
    "friday": 4, "fri": 4,
    "saturday": 5, "sat": 5,
    "sunday": 6, "sun": 6,
}

MONTHS = {
    "january": 1, "jan": 1,
    "february": 2, "feb": 2,
    "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "may": 5,
    "june": 6, "jun": 6,
    "july": 7, "jul": 7,
    "august": 8, "aug": 8,
    "september": 9, "sept": 9, "sep": 9,
    "october": 10, "oct": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}

NUMBER_WORDS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "couple": 2, "three": 3, "few": 3,
    "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "fourteen": 14,
}

# Phrases people put in front of a task without meaning them as the title.
LEAD_INS = re.compile(
    r"^\s*(?:please\s+)?(?:"
    r"remind\s+me\s+to|remind\s+me|remember\s+to|don'?t\s+forget\s+to|"
    r"i\s+need\s+to|i\s+have\s+to|i\s+must|i\s+should|i\s+want\s+to|"
    r"need\s+to|have\s+to|make\s+sure\s+to|make\s+sure|"
    r"add\s+(?:a\s+)?task\s*(?:to|:)?|new\s+task\s*:?|task\s*:|todo\s*:?"
    r")\s+",
    re.IGNORECASE,
)

# Where a description starts when the user names it outright.
NOTE_MARKER = re.compile(
    r"\b(?:note|notes|details?|description|desc|context|about)\s*:\s*",
    re.IGNORECASE,
)

_WEEKDAY_ALT = "|".join(sorted(WEEKDAYS, key=len, reverse=True))
_MONTH_ALT = "|".join(sorted(MONTHS, key=len, reverse=True))
_NUMWORD_ALT = "|".join(sorted(NUMBER_WORDS, key=len, reverse=True))

# An optional "due"/"by"/"on" in front of a date, swallowed so it disappears
# from the title along with the date itself.
_LEAD = r"(?:\b(?:due|by|on|before|until|till|for)\s+)?"

_ORDINAL = r"(?:st|nd|rd|th)?"


@dataclass
class ParsedTask:
    """The result of reading one line of user input."""

    title: str
    due_date: Optional[date] = None
    description: str = ""
    date_phrase: Optional[str] = None


@dataclass
class ParsedEvent:
    """The result of reading one line as a calendar entry."""

    title: str
    time: Optional[str] = None   # "HH:MM", 24-hour
    note: str = ""


# --- date rules -----------------------------------------------------------
# Each rule is (regex, resolver). The resolver turns a match into a date, or
# returns None if the numbers don't make sense (e.g. "31/02").


def _count(token: str) -> int:
    token = token.strip().lower()
    return NUMBER_WORDS.get(token, 0) if not token.isdigit() else int(token)


def _add_units(today: date, amount: int, unit: str) -> Optional[date]:
    unit = unit.rstrip("s")
    if unit == "day":
        return today + timedelta(days=amount)
    if unit == "week":
        return today + timedelta(weeks=amount)
    if unit == "month":
        return _add_months(today, amount)
    if unit == "year":
        try:
            return today.replace(year=today.year + amount)
        except ValueError:  # 29 Feb
            return today.replace(year=today.year + amount, day=28)
    return None


def _add_months(today: date, months: int) -> date:
    month_index = today.month - 1 + months
    year = today.year + month_index // 12
    month = month_index % 12 + 1
    day = min(today.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def _next_weekday(today: date, weekday: int, force_next_week: bool = False) -> date:
    ahead = (weekday - today.weekday()) % 7
    if ahead == 0:
        ahead = 7  # "friday" said on a Friday means the next one
    result = today + timedelta(days=ahead)
    if force_next_week and ahead < 7:
        # "next friday" when Friday is only a day or two away still means the
        # Friday of next week.
        result += timedelta(days=7)
    return result


def _make_date(year: int, month: int, day: int) -> Optional[date]:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _resolve_iso(m, today):
    return _make_date(int(m.group("y")), int(m.group("m")), int(m.group("d")))


def _resolve_numeric(m, today):
    first, second = int(m.group("a")), int(m.group("b"))
    year_text = m.group("y")
    if year_text:
        year = int(year_text)
        if year < 100:
            year += 2000
    else:
        year = today.year
    # Day first (25/07), the common form outside the US. If that is impossible
    # but the reverse works, take the reverse.
    result = _make_date(year, second, first)
    if result is None:
        result = _make_date(year, first, second)
    if result is not None and not year_text and result < today:
        result = _make_date(year + 1, result.month, result.day)
    return result


def _resolve_word(m, today):
    word = m.group("word").lower().replace(" ", "")
    if word in ("today", "tonight", "thisevening", "thisafternoon"):
        return today
    if word in ("tomorrow", "tmrw", "tmr", "tmw"):
        return today + timedelta(days=1)
    if word in ("dayaftertomorrow", "overmorrow"):
        return today + timedelta(days=2)
    return None


def _resolve_in_units(m, today):
    amount = _count(m.group("n"))
    return _add_units(today, amount, m.group("unit").lower()) if amount else None


def _resolve_next_period(m, today):
    period = m.group("period").lower()
    if period == "week":
        return _next_weekday(today, 0)  # Monday of next week
    if period == "month":
        return _add_months(today.replace(day=1), 1)
    if period == "year":
        return date(today.year + 1, 1, 1)
    return None


def _resolve_weekday(m, today):
    qualifier = (m.group("q") or "").strip().lower()
    weekday = WEEKDAYS[m.group("day").lower()]
    return _next_weekday(today, weekday, force_next_week=qualifier == "next")


def _resolve_day_month(m, today):
    day, month = int(m.group("d")), MONTHS[m.group("mon").lower()]
    year = int(m.group("y")) if m.group("y") else today.year
    result = _make_date(year, month, day)
    if result is not None and not m.group("y") and result < today:
        result = _make_date(year + 1, month, day)
    return result


def _resolve_month_day(m, today):
    month, day = MONTHS[m.group("mon").lower()], int(m.group("d"))
    year = int(m.group("y")) if m.group("y") else today.year
    result = _make_date(year, month, day)
    if result is not None and not m.group("y") and result < today:
        result = _make_date(year + 1, month, day)
    return result


def _resolve_end_of(m, today):
    period = m.group("period").lower()
    if period == "week":
        return _next_weekday(today, 6)  # Sunday
    if period == "month":
        return today.replace(day=calendar.monthrange(today.year, today.month)[1])
    if period == "year":
        return date(today.year, 12, 31)
    return None


def _resolve_weekend(m, today):
    return _next_weekday(today, 5)  # Saturday


Rule = Tuple[re.Pattern, Callable[[re.Match, date], Optional[date]]]

RULES: List[Rule] = [
    (re.compile(_LEAD + r"(?P<y>\d{4})-(?P<m>\d{1,2})-(?P<d>\d{1,2})\b",
                re.IGNORECASE), _resolve_iso),
    (re.compile(_LEAD + r"\b(?P<a>\d{1,2})[/-](?P<b>\d{1,2})(?:[/-](?P<y>\d{2,4}))?\b",
                re.IGNORECASE), _resolve_numeric),
    (re.compile(_LEAD + r"\b(?P<word>day after tomorrow|overmorrow|tomorrow|tmrw|tmr|tmw|"
                        r"today|tonight|this evening|this afternoon)\b",
                re.IGNORECASE), _resolve_word),
    (re.compile(_LEAD + r"\bin\s+(?P<n>\d+|" + _NUMWORD_ALT +
                r")\s+(?P<unit>days?|weeks?|months?|years?)\b",
                re.IGNORECASE), _resolve_in_units),
    (re.compile(_LEAD + r"\bnext\s+(?P<period>week|month|year)\b",
                re.IGNORECASE), _resolve_next_period),
    (re.compile(_LEAD + r"\b(?P<q>this|next|coming)?\s*(?P<day>" + _WEEKDAY_ALT + r")\b",
                re.IGNORECASE), _resolve_weekday),
    (re.compile(_LEAD + r"\b(?P<d>\d{1,2})" + _ORDINAL + r"\s+(?:of\s+)?(?P<mon>" +
                _MONTH_ALT + r")\b(?:,?\s*(?P<y>\d{4}))?",
                re.IGNORECASE), _resolve_day_month),
    (re.compile(_LEAD + r"\b(?P<mon>" + _MONTH_ALT + r")\s+(?P<d>\d{1,2})" + _ORDINAL +
                r"\b(?:,?\s*(?P<y>\d{4}))?",
                re.IGNORECASE), _resolve_month_day),
    (re.compile(_LEAD + r"\b(?:the\s+)?end\s+of\s+(?:the\s+|this\s+)?(?P<period>week|month|year)\b",
                re.IGNORECASE), _resolve_end_of),
    (re.compile(_LEAD + r"\b(?:this|next|the)?\s*weekend\b",
                re.IGNORECASE), _resolve_weekend),
]


def find_date(text: str, today: Optional[date] = None
              ) -> Optional[Tuple[date, int, int]]:
    """Find the first date phrase in `text`.

    Returns (due_date, start, end) with the character span of the phrase, or
    None when nothing looks like a date. The earliest phrase wins; ties go to
    the longer match so "next friday" beats "friday".
    """
    today = today or date.today()
    best: Optional[Tuple[date, int, int]] = None
    for pattern, resolve in RULES:
        for match in pattern.finditer(text):
            resolved = resolve(match, today)
            if resolved is None:
                continue
            start, end = match.start(), match.end()
            if best is None or start < best[1] or (start == best[1] and end > best[2]):
                best = (resolved, start, end)
            break  # first usable match per rule is enough
    return best


# --- title / description --------------------------------------------------

_SEPARATORS = (" -- ", " — ", " – ", " - ", "; ", " | ", ", note ")


def _split_parts(text: str) -> Tuple[str, str]:
    """Split raw input into (title part, description part)."""
    marker = NOTE_MARKER.search(text)
    if marker:
        return text[:marker.start()], text[marker.end():]

    if "\n" in text:
        head, tail = text.split("\n", 1)
        return head, tail

    for sep in _SEPARATORS:
        if sep in text:
            head, tail = text.split(sep, 1)
            return head, tail

    # "Title: the rest". Requiring whitespace after the colon is enough to
    # leave clock times ("5:30") and dates ("2026-07-16") alone.
    colon = re.search(r":\s+", text)
    if colon:
        return text[:colon.start()], text[colon.end():]

    # Otherwise the first sentence is the title and the rest is detail.
    sentence = re.search(r"(?<=[.!?])\s+", text)
    if sentence and len(text[:sentence.start()].split()) >= 2:
        return text[:sentence.start()], text[sentence.end():]

    return text, ""


_TRAILING_JUNK = re.compile(
    r"(?:[\s,;:.\-–—]+|\b(?:on|by|due|at|in|from|to|the|a|an|and|for)\b\s*)+$",
    re.IGNORECASE,
)
_LEADING_JUNK = re.compile(r"^(?:[\s,;:.\-–—]+|\b(?:and|then)\b\s+)+", re.IGNORECASE)


def _tidy(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    text = _LEADING_JUNK.sub("", text)
    text = _TRAILING_JUNK.sub("", text)
    return text.strip()


def _sentence_case(text: str) -> str:
    if not text:
        return text
    if text[0].islower() and not text.isupper():
        return text[0].upper() + text[1:]
    return text


# --- times ----------------------------------------------------------------
# Ordered most specific first, same as the date rules.

_TIME_RULES = [
    # 9:30 am / 9.30pm / 09:30
    re.compile(r"\b(?:at\s+|from\s+)?(?P<h>\d{1,2})[:.](?P<m>\d{2})\s*"
               r"(?P<ap>am|pm|a\.m\.|p\.m\.)?", re.IGNORECASE),
    # 9am / 9 pm
    re.compile(r"\b(?:at\s+|from\s+)?(?P<h>\d{1,2})\s*(?P<ap>am|pm|a\.m\.|p\.m\.)",
               re.IGNORECASE),
    # "at 9" — only with the preposition, so plain numbers stay in the title
    re.compile(r"\bat\s+(?P<h>\d{1,2})\b(?P<ap>)", re.IGNORECASE),
    # noon / midnight
    re.compile(r"\b(?P<word>noon|midday|midnight)\b", re.IGNORECASE),
]


def find_time(text: str) -> Optional[Tuple[str, int, int]]:
    """Find a clock time in `text`.

    Returns ("HH:MM", start, end) for the first one found, or None. The
    earliest match wins; ties go to the longer one so "9:30 am" beats "9:30".
    """
    best: Optional[Tuple[str, int, int]] = None
    for pattern in _TIME_RULES:
        for match in pattern.finditer(text):
            groups = match.groupdict()
            if groups.get("word"):
                word = groups["word"].lower()
                hour, minute = (0, 0) if word == "midnight" else (12, 0)
            else:
                hour = int(groups["h"])
                minute = int(groups.get("m") or 0)
                suffix = (groups.get("ap") or "").replace(".", "").lower()
                if suffix == "pm" and hour < 12:
                    hour += 12
                elif suffix == "am" and hour == 12:
                    hour = 0
                if hour > 23 or minute > 59:
                    continue
            candidate = (f"{hour:02d}:{minute:02d}", match.start(), match.end())
            if best is None or candidate[1] < best[1] or (
                    candidate[1] == best[1] and candidate[2] > best[2]):
                best = candidate
            break
    return best


def parse_event_input(text: str) -> ParsedEvent:
    """Read one line as a calendar entry: title, optional time, optional note.

    The day comes from whichever date is selected in the calendar, so no date
    phrases are read here — only the time.
    """
    raw = (text or "").strip()
    if not raw:
        return ParsedEvent(title="")

    title_part, note_part = _split_parts(raw)

    time_value = None
    found = find_time(title_part)
    if found:
        time_value, start, end = found
        title_part = title_part[:start] + " " + title_part[end:]

    title = _sentence_case(_tidy(title_part))
    note = _sentence_case(_tidy(note_part))
    if not title:
        title = note or _sentence_case(_tidy(raw))
        if title == note:
            note = ""
    return ParsedEvent(title=title, time=time_value, note=note)


def parse_task_input(text: str, today: Optional[date] = None) -> ParsedTask:
    """Read one line of natural input into a title, a due date and a note.

    Never raises: anything it cannot interpret simply stays in the title.
    """
    today = today or date.today()
    raw = (text or "").strip()
    if not raw:
        return ParsedTask(title="")

    raw = LEAD_INS.sub("", raw, count=1)
    title_part, description_part = _split_parts(raw)

    # Look for the date in the title first; fall back to the description so
    # "Call mum: her flight lands tomorrow" still gets a due date.
    due_date = None
    phrase = None
    found = find_date(title_part, today)
    if found:
        due_date, start, end = found
        phrase = title_part[start:end].strip()
        title_part = title_part[:start] + " " + title_part[end:]
    elif description_part:
        found = find_date(description_part, today)
        if found:
            due_date, start, end = found
            phrase = description_part[start:end].strip()

    title = _sentence_case(_tidy(title_part))
    description = _sentence_case(_tidy(description_part))

    if not title:
        # The whole line was a date ("tomorrow") or punctuation — keep the
        # user's words rather than inventing an empty task.
        title = _sentence_case(_tidy(description)) or _sentence_case(_tidy(raw))
        if title == description:
            description = ""

    return ParsedTask(title=title, due_date=due_date,
                      description=description, date_phrase=phrase)
