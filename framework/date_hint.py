"""Resolve one host-selected Chinese date expression into review candidates.

No sentence classification, current clock, calendar download, reminder or
permission. The host selects one expression and supplies any named anchors
visible at the time of review. A day alone cannot identify an event.
"""

import calendar
import re
from dataclasses import dataclass
from datetime import date, timedelta

from framework.review_bundle import identifier


def _day(value):
    return type(value) is date and 1900 <= value.year <= 2199


def _expression(text):
    return (
        type(text) is str
        and 1 <= len(text) <= 64
        and text.strip() == text
        and text.isprintable()
    )


@dataclass(frozen=True)
class CalendarMark:
    """One trusted occurrence, preserving the calendar or record behind it."""

    label: str
    on: date
    source: str

    def __post_init__(self):
        if (
            not _expression(self.label)
            or not _day(self.on)
            or not identifier(self.source)
            or not self.source.isprintable()
            or self.source.strip() != self.source
        ):
            raise ValueError("INVALID_CALENDAR_MARK")


@dataclass(frozen=True)
class Possibility:
    on: date
    basis: CalendarMark | None
    approximate: bool = False


@dataclass(frozen=True)
class DateHint:
    phrase: str
    spoken_on: date
    status: str
    options: tuple[Possibility, ...]


_DIGITS = "一二三四五六七八九"
_NUMBER = r"([1-9][0-9]{0,2}|[一二两三四五六七八九]|[二三四五六七八九]?十[一二三四五六七八九]?)"
_AFTER = re.compile(_NUMBER + "天后")
_OFFSET = re.compile(r"(.+?)(前|后)(第?)" + _NUMBER + "天")
_WEEK = re.compile(r"(这|本|下个?)(?:周|星期|礼拜)([一二三四五六日天])")
_END = re.compile(r"(下个?|这个?|本)?月(底|末|最后一天)")
_TOMORROW = {"明天": 1, "明早": 1, "明晚": 1, "后天": 2, "大后天": 3}


def _number(s):
    # Only called after matching the complete, bounded numeral grammar.
    if s.isascii():
        return int(s)
    if "十" not in s:
        return _DIGITS.index(s.replace("两", "二")) + 1
    tens, units = s.split("十")
    return 10 * (_DIGITS.index(tens or "一") + 1) + (
        _DIGITS.index(units) + 1 if units else 0
    )


def _relative(phrase, origin):
    if phrase in _TOMORROW:
        return origin + timedelta(days=_TOMORROW[phrase]), False
    if m := _AFTER.fullmatch(phrase):
        return origin + timedelta(days=_number(m[1])), False
    if m := _WEEK.fullmatch(phrase):
        extra = 7 if m[1].startswith("下") else 0
        weekday = "一二三四五六日".index(m[2].replace("天", "日"))
        return origin + timedelta(days=weekday - origin.weekday() + extra), False
    if m := _END.fullmatch(phrase):
        month = origin.month + int((m[1] or "").startswith("下"))
        year = origin.year + int(month == 13)
        month = 1 if month == 13 else month
        return date(year, month, calendar.monthrange(year, month)[1]), m[
            2
        ] != "最后一天"
    return None


def date_hint(phrase, spoken_on, *, marks=()):
    """Consider the next 366 days, excluding the day on which the words were said.

    A named day may itself be beyond the window if its offset is inside.
    Retain every matching basis. Never silently break a tie between dates.
    """
    if (
        not _expression(phrase)
        or not _day(spoken_on)
        or type(marks) is not tuple
        or len(marks) > 64
        or any(type(m) is not CalendarMark for m in marks)
    ):
        raise ValueError("INVALID_DATE_QUERY")

    possible = []
    if resolved := _relative(phrase, spoken_on):
        target, approximate = resolved
        possible.append(Possibility(target, None, approximate))

    offset = _OFFSET.fullmatch(phrase)
    for mark in marks:
        if mark.label == phrase:
            possible.append(Possibility(mark.on, mark))
        if offset and mark.label == offset[1]:
            delta = _number(offset[4]) * (1 if offset[2] == "后" else -1)
            # "前两天" may refer to an interval. Keep the arithmetic interpretation
            # visible for review, without asserting that a deadline exists.
            possible.append(
                Possibility(mark.on + timedelta(days=delta), mark, not offset[3])
            )

    options = tuple(
        p for p in possible if _day(p.on) and 0 < (p.on - spoken_on).days <= 366
    )
    if not possible:
        status = "unresolved"
    elif not options:
        status = "outside"
    elif len({p.on for p in options}) > 1:
        status = "ambiguous"
    elif any(p.approximate for p in options):
        status = "approximate"
    else:
        status = "candidate"
    return DateHint(phrase, spoken_on, status, options)
