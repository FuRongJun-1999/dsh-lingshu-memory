"""计划时点与对话索引。日历和后台使用同一份已生效的任务。"""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime, time, timedelta

from ..kernel.ledger import digest
from . import planning_rules as rules
from .work_tasks import CONCLUDED

BUCKETS = {
    "overdue": "逾期",
    "today": "今天",
    "review": "待验收",
    "future": "将来",
    "unscheduled": "未排期",
}
ORDER = tuple(BUCKETS)
DEFAULT = "09:00"


def times(note, card):
    """功能名：列出实际提醒时间。适用条件：已发布的任务、日程或待履承诺。
    子功能：只有日期时早九点提示，逾期仍按日历日末；登记的承诺期限独立保留。不适用条件：不能代替已取消、未批准或暂停的安排。
    """
    if (
        card["state"] in CONCLUDED
        or card["state"] == "paused"
        or "target" in card["gaps"]
    ):
        return []
    events = set()
    if note.due:
        events.add(note.due.astimezone(rules.ZONE))
    if card["day"] and not card["handled"]:
        events.add(rules.moment(card["day"], card["time"] or DEFAULT))
    return sorted(events)


def bucket(card, now):
    """功能名：区分当日、逾期、未排和验收。适用条件：按统一时区查计划。
    子功能：以最早仍有效的时间为准，验收与已结案单列。不适用条件：不以通知时间提前断定逾期。
    """
    if card["state"] in CONCLUDED:
        return "ended"
    if card["state"] == "review":
        return "review"
    points = []
    if card["day"]:
        points.append(rules.moment(card["day"], card["time"]))
    if card["due"]:
        points.append(datetime.fromisoformat(card["due"]))
    if not points:
        return "unscheduled"
    point = min(points)
    if point < now:
        return "overdue"
    return (
        "today"
        if point.astimezone(rules.ZONE).date() == now.astimezone(rules.ZONE).date()
        else "future"
    )


def schedule(agenda):
    """功能名：生成按时点去重的提醒清单。适用条件：工作台和后台已核对当前实例。
    子功能：区分一天内补发、更早错过、下个唤醒时刻与日期边界，不保留标题和正文。不适用条件：不将错过显示为已经送达。
    """
    now = agenda.now
    today = now.astimezone(rules.ZONE).date()
    next_at = datetime.combine(today + timedelta(days=1), time.min, tzinfo=rules.ZONE)
    due = set()
    missed = set()
    for k in agenda.active:
        note = agenda.notes[k]
        for at in times(note, agenda.cards[k]):
            if at > now:
                next_at = min(next_at, at)
                continue
            ticket = digest(
                [agenda.d.view.scope.owner, k, at.astimezone(UTC).isoformat()]
            )
            if now - at <= timedelta(days=1):
                due.add(ticket)
            else:
                missed.add(ticket)
    return due, missed, next_at


def index(agenda, allowed, expose=None):
    """功能名：新会话取得当前可用安排。适用条件：已确认读权、用途及近期资料范围。
    子功能：重要任务、承诺、受阻状态和下步按需查原件，分开给出到期计数和参考标题。不适用条件：不将任务文字带入系统提示词。
    """
    records = []
    counts = Counter()
    for ident in agenda.active:
        note = agenda.notes[ident]
        card = agenda.cards[ident]
        if (
            (note.id not in allowed and ident not in agenda.held)
            or card["state"] in CONCLUDED
            or "target" in card["gaps"]
        ):
            continue
        line = agenda.d.summary(ident)
        category = bucket(card, agenda.now)
        row = dict(
            id=ident,
            category=category,
            title=line["title"],
            kind=note.kind,
            state=card["state"],
            important=card["important"],
            day=card["day"],
            time=card["time"],
            due=card["due"],
            next=card["next"] if ident not in agenda.held else None,
            reference_only=True,
        )
        if expose is None or expose(row):
            records.append(row)
            counts[category] += 1
    records.sort(
        key=lambda r: (
            ORDER.index(r["category"]),
            not r["important"],
            r["day"] or r["due"] or "",
            r["time"] or "",
            r["id"],
        )
    )
    return dict(
        counts={k: counts[k] for k in ORDER},
        items=records[:12],
        truncated=len(records) > 12,
        today=str(agenda.now.astimezone(rules.ZONE).date()),
    )
