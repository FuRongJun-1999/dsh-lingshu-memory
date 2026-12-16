"""Calendar slices over one owner's already visible, source-deduplicated rows."""

from __future__ import annotations

from collections import Counter
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from operator import itemgetter

from ..kernel.model import Rejected, check, instant, key, text

_BEIJING = timezone(timedelta(hours=8))


def calendar_fields(occurred: datetime) -> dict:
    """Use the event instant, independent of the host clock or local zone."""
    check(instant(occurred), "time")
    stamp = occurred.astimezone(_BEIJING).isoformat()
    return {"day": stamp[:10], "time": stamp[11:16], "occurred": stamp}


def _check_date(value):
    if value is None:
        return
    check(type(value) is str and len(value) == 10, "date")
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise Rejected("date") from None
    # fromisoformat also accepts week dates.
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
    """Filter before paging. Each (day, topic) block stays contiguous.

    Dates and instants follow order. Topic names and tied source IDs always
    ascend in Unicode order. Facets describe the input. Counts and partial
    blocks describe only matches, including the matches beyond this page.
    A source anchor selects its aligned page only if it survives filtering.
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
    # Stable sorts from least to most significant. Full ISO instants share
    # +08:00, whose '+' sorts before '.' for a fractional second.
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
