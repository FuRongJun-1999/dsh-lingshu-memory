"""从当前可见且按来源去重的经历中分组和分页。"""

from __future__ import annotations

from collections import Counter
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from operator import itemgetter

from ..kernel.model import Rejected, check, instant, key, text

_BEIJING = timezone(timedelta(hours=8))


def calendar_fields(occurred: datetime) -> dict:
    """功能名：按北京时间给经历标记日期与时刻。
    适用条件：提供带时区的事件发生时间。
    子功能：换算为东八区，返回日期、分钟和完整时间戳。
    不适用条件：不使用主机时区或登记时间，不解析自然语言日期。
    """
    check(instant(occurred), "time")
    stamp = occurred.astimezone(_BEIJING).isoformat()
    return {"day": stamp[:10], "time": stamp[11:16], "occurred": stamp}


def _check_date(value):
    """功能名：检查可选的日期筛选条件。
    适用条件：调用者提供起日或止日，也可省略。
    子功能：限定十个字符，解析为公历日期并核对标准年月日写法。
    不适用条件：不接受周日期或附带时刻的输入。
    """
    if value is None:
        return
    check(type(value) is str and len(value) == 10, "date")
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise Rejected("date") from None
    # 标准库也接受周日期，回写比对可限定为常规年月日。
    check(parsed.isoformat() == value, "date")


def page(
    rows: list[dict],
    *,
    group="day",
    order="desc",
    since=None,
    through=None,
    topic=None,
    matter=None,
    offset=0,
    limit=40,
    locate=None,
) -> dict:
    """功能名：筛选并分页展示已去重的人物经历。
    适用条件：调用方已限定可见原件，并为每项生成同一时区的日期和来源编号。
    子功能：先按日期、主题和事项筛选，再按组、时间和编号排序，定位来源页，统计匹配与跨页分组，移除正文和原话字段。
    不适用条件：不复核授权，不把未命中的定位请求视为可越过筛选的指令。
    """
    check(type(rows) is list, "selection")
    check(type(group) is str and group in ("day", "topic"), "group")
    check(type(order) is str and order in ("asc", "desc"), "order")
    check(topic is None or text(topic, 96), "topic")
    check(matter is None or text(matter, 96), "matter")
    check(locate is None or key(locate), "selection")
    check(
        type(offset) is int
        and 0 <= offset <= 1_000_000
        and type(limit) is int
        and 1 <= limit <= 100,
        "budget",
    )
    _check_date(since)
    _check_date(through)
    check(since is None or through is None or since <= through, "date")

    matches = [
        r
        for r in rows
        if (since is None or r["day"] >= since)
        and (through is None or r["day"] <= through)
        and (topic is None or r["topic"] == topic)
        and (matter is None or r["matter"] == matter)
    ]
    # 从次要到主要条件稳定排序。时间戳统一为东八区，整秒排在同秒的小数时刻之前。
    descending = order == "desc"
    matches.sort(key=itemgetter("source"))
    matches.sort(key=itemgetter("occurred"), reverse=descending)
    matches.sort(key=itemgetter("topic"))
    if group == "day":
        matches.sort(key=itemgetter("day"), reverse=descending)

    total = len(matches)
    days = {r["day"] for r in matches}
    counts = Counter(r["topic"] for r in matches)
    located = None
    if locate is not None:
        located = False
        for index, row in enumerate(matches):
            if row["source"] == locate:
                offset = index - index % limit
                located = True
                break
    stop = offset + limit

    def split_at(index):
        """功能名：判断页边界是否切开同日同主题的一组记录。
        适用条件：当前筛选结果已排好顺序。
        子功能：检查边界是否在结果内部，再比较相邻记录的日期和主题。
        不适用条件：列表首尾或超出范围的偏移不算拆组。
        """
        return (
            0 < index < total
            and matches[index - 1]["day"] == matches[index]["day"]
            and matches[index - 1]["topic"] == matches[index]["topic"]
        )

    selected = [
        {k: v for k, v in r.items() if k not in ("body", "utterance")}
        for r in matches[offset:stop]
    ]
    return {
        "rows": deepcopy(selected),
        "total": total,
        "available": len(rows),
        "days": len(days),
        "first": min(days, default=None),
        "last": max(days, default=None),
        "topics": sorted({r["topic"] for r in rows}),
        "matters": sorted({r["matter"] for r in rows}),
        "topic_counts": dict(sorted(counts.items())),
        "offset": offset,
        "limit": limit,
        "located": located,
        "more": stop < total,
        "partial_start": split_at(offset),
        "partial_end": split_at(stop),
    }
