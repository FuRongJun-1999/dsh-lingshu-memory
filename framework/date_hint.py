"""Resolve one host-selected Chinese date expression into review candidates.

No sentence classification, current clock, calendar download, reminder or
permission. The host selects one expression and supplies any named anchors
visible at the time of review. A day alone cannot identify an event.
"""

import calendar
import re
from dataclasses import dataclass
from datetime import date, timedelta

from framework.scalars import identifier


def _day(value):
    """功能名：核对日历日期的类型和范围。
    适用条件：发言日、标记日或结果需要以日为单位比较。
    子功能：只接受 1900 年至 2199 年的内置日期对象，含首尾两年。
    不适用条件：不截取带时分的时间戳，也不替宿主换算时区。
    """
    return type(value) is date and 1900 <= value.year <= 2199


def _expression(text):
    """功能名：核对单条日期短语的外形。
    适用条件：宿主已选出一个短语或日历标记名称。
    子功能：检查内置字符串、长度一至六十四、首尾无空白且字符可打印。
    不适用条件：不切分整句话，也不判定短语一定能换算为日期。
    """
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
        """功能名：核对一条带来源的日历标记。
        适用条件：宿主提供本次可见的名称、发生日和来源标识。
        子功能：核对短语与日期，对短标识另要求可打印且首尾没有空白。
        不适用条件：不访问来源，不判定标记是否真实，不替缺失标记编造日期。
        """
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
    """功能名：把天数片段换成整数。
    适用条件：完整匹配日期规则后传入其中的正整数部分。
    子功能：转换一至三位阿拉伯数字，或处理中文个位、十位和“两”。
    不适用条件：不单独校验任意数字文本，不处理负数、小数和中文百位。
    """
    if s.isascii():
        return int(s)
    if "十" not in s:
        return _DIGITS.index(s.replace("两", "二")) + 1
    tens, units = s.split("十")
    return 10 * (_DIGITS.index(tens or "一") + 1) + (
        _DIGITS.index(units) + 1 if units else 0
    )


def _relative(phrase, origin):
    """功能名：相对发言日推算日期。
    适用条件：短语和发言日已通过格式核对。
    子功能：处理明后天、天数偏移、以周一为起点的星期和月末，区分近似与确切日期，未识别时返回空值。
    不适用条件：不处理命名日历标记，不在这里裁掉今天、过去或超期的结果。
    """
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
    """功能名：列出待复核的日期及其依据。
    适用条件：已选一个短语、发言日及不超过六十四项的可见标记元组。
    子功能：先计算相对日和标记偏移，再取发言后第一至三百六十六天。保留同日各来源，区分未识别、超窗、多日、近似和单日候选。
    不适用条件：不因标记本身超窗而丢掉窗内偏移，不替用户消解歧义或创建提醒。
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
