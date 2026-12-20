"""按问题展开一次事件的子项和显式关系。只面向当前本机持有人。"""

import re
from collections import defaultdict
from dataclasses import asdict
from datetime import timedelta

from ..kernel import Horizon
from ..kernel.ledger import canonical, sequence
from ..kernel.model import check, key, text
from . import appointment as dates
from . import event_clues, event_links, reconstruction, trip_clues
from .planning_rules import ZONE
from .matching import clean

MAX_EVIDENCE = 64
FOLLOW_UP = timedelta(minutes=2)
_DAY_MARK = re.compile(rf"(?:{dates._DAY.pattern}|(?:星期|礼拜|周)[一二三四五六日天])")
_OTHER_SESSION = re.compile(
    r"大后天|前天|昨天|昨晚|上周|上星期|上礼拜|上次|下次|上场|另一场|上个月|下个月|"
    r"(?:[0-9一二三四五六七八九十]{1,3})(?:月|日|号)(?:的|这场|那场|去|参加)?"
)
_TRANSACTION_DAY = re.compile(
    rf"(?:{_DAY_MARK.pattern}|昨天|前天)(?:早上|上午|下午|晚上)?(?:我|刚刚|刚|才|已经)?"
    r"(?=买了|买好|买到|购入|订了|退了|付了)"
)


def _root(view, book, anchor, topics):
    """功能名：核对当前约定及其登记版本。
    适用条件：选定一条事项内可读的原话或通用事件。
    子功能：沿第一份依据定位已经确认的约定，复用原有重建与确认摘要。
    不适用条件：普通目标或记录不伪装成会合约定，不根据标题选择替换对象。
    """
    if anchor.kind != "message":
        return {"status": "record"}
    prior = [
        n.id
        for n in book.items.values()
        if n.kind == "promise"
        and n.id.startswith(("reconstructed-", "appointment-"))
        and len(n.paths) == 1
        and n.paths[0][0] == anchor.id
    ]
    request = {
        "event": anchor.event,
        "message_id": anchor.id,
        "topics": topics,
        "max_bytes": 262144,
    }
    # 只有明确且唯一的首条依据可以指向登记对象。
    if (
        len(prior) == 1
        and sum(
            1
            for n in view.live.values()
            if n.kind == "promise"
            and n.event == anchor.event
            and anchor.id in n.references
        )
        == 1
    ):
        request["replace_id"] = prior[0]
    result = reconstruction.reconstruct(view, **request)
    if result.get("status") != "candidate":
        return result
    if "replace_id" in request:
        result["replace_id"] = request["replace_id"]
    if result["operation"]:
        result["registration"] = "pending"
    elif "replace_id" in request:
        result["registration"] = "current"
    elif any(
        r.state == "closed"
        and r.note.event == anchor.event
        and r.note.kind == "promise"
        and anchor.id in r.note.references
        for r in view.history
    ):
        result["registration"] = "closed"
    else:
        result["registration"] = "unbound"
    if not {("contacts", "promise"), ("contacts", "schedule")} <= view.enabled:
        result.pop("operation", None)
        result.pop("fingerprint", None)
        result["registration"] = "unavailable"
    return result


def _dates(view, anchor, appointment, topics):
    """功能名：为每一版约定提取适用的场次日期。
    适用条件：主约定有唯一可重建的原始日期，改期均有明确的新日期。
    子功能：从原始日期和逐次改期原话复算，结案后仍能核对旧安排属于哪一场。
    不适用条件：这里的日期不代表付款、开售或退票时刻。
    """
    first = event_clues.read(anchor, topics)
    shifts = []
    for row in appointment["timeline"]:
        if row["change"] == "shift":
            note = view.live[row["id"]]
            shifts.append((note.occurred, event_clues.read(note, topics).day))
    return first.day, shifts


def _scope(content, at, name, dates_by_time, topics):
    """功能名：核对消息中可识别的活动场次。
    适用条件：已经确定主约定的题名与逐版日期，原话或问题也可能声明日期。
    子功能：按各自的发言日解释相对日期，在当时的约定中核对星期和日期，保留完整题名。
    不适用条件：不猜测未支持的日期和其他场次，也不据同名覆盖明确的日期冲突。
    """
    day, shifts = dates_by_time
    for changed, updated in shifts:
        if changed <= at:
            day = updated
    body = clean(content)
    # “今天心情好，周日去看展”中的今天不修饰活动。
    # “今天买了明天的门票”中的付款日期也不能替代场次日期。
    qualified = ",".join(
        _TRANSACTION_DAY.sub("", clause)
        for clause in re.split(r"[,。;!?]", body)
        if name in clause
        or trip_clues._SIGN.search(clause)
        or re.search(r"那场|这场|另一场", clause)
        or _DAY_MARK.fullmatch(clause.strip())
    )
    if _OTHER_SESSION.search(qualified):
        return None
    for marker in _DAY_MARK.finditer(qualified):
        label = marker[0]
        weekday = event_clues._WEEKDAY.fullmatch(label)
        if weekday:
            if min(6, "一二三四五六日天".index(weekday[1])) != day.weekday():
                return None
        elif dates.calendar_day(label, at) != day:
            return None
    # “明天的书展”中的“的”不属于题名。只在核对日期之后消去限定词。
    normalized = re.sub(
        _DAY_MARK.pattern + r"(?:的|这场|那场)?(?=" + re.escape(name) + r")", " ", body
    )
    labels = event_clues._names(normalized, (*topics, name))
    if labels - {name}:
        return None
    return labels


def _origin(note, prior, appointment, known, choices, dates_by_time, topics):
    """功能名：区分手工归属、明确题名和待核的相邻消息。
    适用条件：同一事项中有一个明确的会合候选。
    子功能：优先尊重排除和归属，核对完整题名，相邻消息须紧跟主证据并复现同伴称呼。
    不适用条件：相邻不证明属于同一活动，不沿未确认线索继续扩张。
    """
    decision = choices.get(note.id)
    if decision and decision != "contains":
        return None
    name = appointment["activity"]
    person = appointment["person"]
    body = clean(note.body)
    labels = _scope(body, note.occurred, name, dates_by_time, topics)
    if labels is None:
        return None
    if decision == "contains":
        return "owner"
    if note.id in known:
        return "anchor"
    if name in labels:
        return "named"
    if (
        prior
        and prior.id in known
        and person
        and person in body
        and timedelta(0) < note.occurred - prior.occurred <= FOLLOW_UP
    ):
        return "pending"
    return None


def _impact(field, status, appointment, history):
    """功能名：区别分支事实和受计划变动影响的安排。
    适用条件：当前分支已有独立原话，主约定可能刚改期或取消。
    子功能：保留票务说法，提示核对退款或适用日期，暂停依赖旧日程的安排。
    不适用条件：不把主活动取消解释为已经退票、已经取消拼车或改变随行决定。
    """
    if status == "conflict":
        return "conflict"
    if status in ("cancelled", "refunded", "unbought"):
        return "none"
    if appointment["state"] == "cancelled":
        if field == "order" and status == "purchased":
            return "check_refund"
        return "paused"
    if appointment["state"] == "rescheduled":
        latest = max(r["at"] for r in history)
        if latest <= appointment["changed_at"]:
            return "recheck"
    return "none"


def _branches(view, book, anchor, appointment, groups, dates_by_time, topics):
    """功能名：在同一视图内提取有据的出行分支。
    适用条件：主约定有唯一候选，问题命中至少一组。
    子功能：限定时间与步数，分开已关联和待核片段，按字段及随行对象独立维护状态。
    不适用条件：不读取其他事项，不把同伴姓名绑定为联系人身份或将转述作为到场凭证。
    """
    choices = {
        v.target: v.relation for v in book.links.values() if v.source == anchor.id
    }
    # 明确归给别的起点的原件，不能再依靠同名或相邻进入此处。
    for link in book.links.values():
        if link.relation == "contains" and link.source != anchor.id:
            choices[link.target] = "exclude"
        if link.relation == "related" and link.target == anchor.id:
            choices[link.source] = "related"
    known = {r["id"] for r in appointment["timeline"]}
    notes = sorted(
        (
            n
            for n in book.items.values()
            if n.kind == "message"
            and n.occurred - anchor.occurred >= -timedelta(days=2)
        ),
        key=lambda n: (n.occurred, n.id),
    )
    if len(notes) > 4096:
        return None
    actual = defaultdict(list)
    pending = defaultdict(list)
    count = 0
    for i, note in enumerate(notes):
        if len(note.body) > 4000:
            return None
        facts = trip_clues.extract(note.body, groups)
        if not facts:
            continue
        prior = notes[i - 1] if i else None
        if prior and i >= 2 and notes[i - 2].occurred == prior.occurred:
            prior = None
        method = _origin(
            note, prior, appointment, known, choices, dates_by_time, topics
        )
        if not method:
            continue
        for fact in facts:
            count += 1
            if count > MAX_EVIDENCE:
                return None
            row = {
                **asdict(fact),
                "id": note.id,
                "revision": view.editions[note.id].revision,
                "at": note.occurred.astimezone(ZONE).isoformat(),
                "known": view.editions[note.id].known.isoformat(),
                "method": method,
                "quote": note.body[fact.start : fact.end],
            }
            if method == "pending":
                row["via"] = prior.id
                pending[note.id].append(row)
            else:
                subject = fact.value if fact.field == "bring" else ""
                actual[(fact.field, subject)].append(row)
    branches = []
    for group in groups:
        rows = []
        for field in trip_clues.GROUPS[group]:
            items = [v for (k, _), v in actual.items() if k == field]
            if not items:
                rows.append(
                    {
                        "field": field,
                        "status": "unknown",
                        "value": None,
                        "history": [],
                        "sources": [],
                        "impact": "none",
                    }
                )
            for history in items:
                value = trip_clues.resolve(history)
                rows.append(
                    {
                        "field": field,
                        **value,
                        "impact": _impact(
                            field, value["status"], appointment, value["history"]
                        ),
                    }
                )
        branches.append({"group": group, "items": rows})
    return branches, list(pending.values())


def tree(view, *, event, message_id, topics=(), question=None, max_bytes=32768):
    """功能名：按原件查看事件关系和分支。
    适用条件：本机持有人已绑定事项、原件、视图和问题。
    子功能：概览保留原件时间线与关系图，具体问题只交付选中分支及其字面证据，整包计量。
    不适用条件：不能直接转给模型或未授权读者，超预算不截取半份争议。
    """
    check(text(event, 96) and key(message_id), "selection")
    check(type(max_bytes) is int and 0 <= max_bytes <= 262144, "budget")
    check(question is None or text(question, 256), "question")
    check(
        type(topics) is tuple
        and len(topics) <= 16
        and all(text(t, 48) and clean(t) == t and len(t) >= 2 for t in topics)
        and len(set(topics)) == len(topics),
        "topics",
    )
    groups = trip_clues.select(question)
    if not groups:
        return {"status": "no_route"}
    book = event_links.Register(view, event)
    anchor = book.items.get(message_id)
    if not anchor:
        return {"status": "unknown"}
    appointment = _root(view, book, anchor, topics)
    result = {"status": "ok", "branches": [], "pending": []}
    if appointment["status"] == "candidate":
        dates_by_time = _dates(view, anchor, appointment, topics)
        if (
            question
            and _scope(
                question,
                view.horizon.valid_at,
                appointment["activity"],
                dates_by_time,
                topics,
            )
            is None
        ):
            return {"status": "no_route"}
        if appointment["state"] == "rescheduled":
            changed = view.live[appointment["sources"]["state"][0]]
            appointment["changed_at"] = changed.occurred.astimezone(ZONE).isoformat()
        data = _branches(view, book, anchor, appointment, groups, dates_by_time, topics)
        if data is None:
            return {"status": "limit"}
        result["branches"], result["pending"] = data
    if question is None:
        result["root"] = {
            "id": message_id,
            "title": anchor.title,
            "event": event,
            "kind": anchor.kind,
        }
        result["links"] = book.branch(message_id)
        result["appointment"] = appointment
    else:
        if appointment["status"] != "candidate":
            return {"status": appointment["status"]}
        result["appointment"] = {k: appointment[k] for k in ("state", "activity")}
    if len(canonical(result).encode()) > max_bytes:
        return {"status": "budget"}
    return result


def run(engine, args, *, expected, now):
    """功能名：在本机工作流查阅当前事件图。
    适用条件：持有人选择当前原件并绑定最新账本版本。
    子功能：核对字段、启用状态、双时间与交付前账本版本。
    不适用条件：只读预览不批准归属或确认约定。
    """
    check(
        type(args) is dict
        and {"event", "message_id"}
        <= args.keys()
        <= {"event", "message_id", "topics", "question", "max_bytes"},
        "fields",
    )
    options = dict(args)
    if "topics" in options:
        options["topics"] = sequence(options["topics"])
    view = engine.snapshot(Horizon(now, now))
    check(view.head == expected, "stale_snapshot")
    result = tree(view, **options)
    engine.validate(view)
    return result
