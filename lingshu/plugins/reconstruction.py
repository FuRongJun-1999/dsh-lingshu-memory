"""从同一事项的可读原话复原一个待持有人核对的约定。"""

from dataclasses import asdict
from datetime import datetime, timedelta, timezone

from ..kernel import Change, Horizon, Note
from ..kernel.ledger import canonical, digest, sequence
from ..kernel.model import check, key, text
from . import event_clues
from .matching import clean

ACTIONS = ("reconstruct_event", "confirm_event")
_PREFIX = "reconstructed-"
_WINDOW = timedelta(days=14)


def _eligible(note):
    """功能名：核对单条消息的用途。
    适用条件：当前事项内的原件已通过可读检查。
    子功能：只取陈述型完整原话，拒绝反证、转述与派生说明。
    不适用条件：本人发言归属仍须由导入端保证。
    """
    return (
        (note.part, note.kind, note.origin, note.role)
        == ("diary", "message", "stated", "normal")
        and note.root
        and note.complete
        and not note.against
    )


def _compatible(anchor, clue):
    """功能名：核对未点名约定的时地条件。
    适用条件：两条原话都说到碰面，日期已在一方明确。
    子功能：要求同一地点及相同钟点或相同日期，排除日期、星期、时间和人物冲突。
    不适用条件：不以同一天、同一人或相邻轮次单独建立联系。
    """
    day = anchor.day
    return (
        anchor.meeting
        and clue.meeting
        and anchor.place
        and anchor.place == clue.place
        and (clue.clock == anchor.clock and anchor.clock is not None or clue.day == day)
        and clue.clock in (None, anchor.clock)
        and clue.day in (None, day)
        and clue.weekday in (None, day.weekday())
        and (not anchor.person or clue.person in (None, anchor.person))
        and not clue.change
    )


def _timeline(view, rows):
    """功能名：按发生时间交付可核对的原句。
    适用条件：只保留本次重建所用的原件。
    子功能：分别展示账本版本、获知时刻、原话和变更性质。
    不适用条件：同刻排序只便于显示，不用编号裁决冲突。
    """
    return [
        {
            "id": r.note.id,
            "revision": view.editions[r.note.id].revision,
            "occurred": r.note.occurred.isoformat(),
            "learned": view.editions[r.note.id].known.isoformat(),
            "body": r.note.body,
            "change": r.change,
        }
        for r in rows
    ]


def _merge(view, anchor, rows, name):
    """功能名：根据各自的来源合并约定。
    适用条件：题名已唯一确定，当前事项内的直接原件已经按发生时间排列。
    子功能：核对日期与钟点来源偏移，按明确改期替换时间，保留旧依据，取消压住旧提醒。
    不适用条件：不猜同刻先后，不把另一场同名活动当改期，不用未说明日期的改期覆盖原话。
    """
    values = {"person": None, "place": None, "day": None, "clock": None}
    sources = {k: [] for k in (*values, "activity", "state")}
    state = "planned"
    last_change = None
    used = []
    for r in rows:
        k = r.note.id
        if r.uncertain:
            return {"status": "ambiguous", "reason": "multiple_values"}
        if r.change:
            if (
                r.note.occurred <= anchor.note.occurred
                or last_change == r.note.occurred
            ):
                return {"status": "ambiguous", "reason": "order"}
            if state == "cancelled":
                return {"status": "ambiguous", "reason": "after_cancel"}
            if r.change == "cancel":
                state = "cancelled"
            else:
                if not r.day or not r.clock:
                    return {"status": "incomplete", "reason": "reschedule"}
                state = "rescheduled"
                for field in ("day", "clock"):
                    values[field] = None
                    sources[field] = []
            last_change = r.note.occurred
            sources["state"] = [k]
        elif last_change and (state == "cancelled" or r.note.occurred == last_change):
            return {"status": "ambiguous", "reason": "order"}
        if (r.meeting or r.commit) and not r.change and not sources["state"]:
            sources["state"].append(k)
        if name in r.names:
            sources["activity"].append(k)
        for field, old in values.items():
            value = getattr(r, field)
            if value is None:
                continue
            if old is not None and value != old:
                return {"status": "ambiguous", "reason": field}
            values[field] = value
            sources[field].append(k)
        if (
            r.weekday is not None
            and r.weekday != (values["day"] or anchor.day).weekday()
        ):
            return {"status": "ambiguous", "reason": "weekday"}
        used.append(r)
    if (
        not values["clock"]
        or not values["day"]
        or not any(r.commit or r.meeting for r in used if not r.change)
    ):
        return {"status": "incomplete", "reason": "appointment"}
    offsets = {
        r.note.occurred.utcoffset()
        for r in used
        if r.note.id in sources["day"] or r.note.id in sources["clock"]
    }
    if len(offsets) != 1:
        return {"status": "ambiguous", "reason": "timezone"}
    due = datetime.combine(values["day"], values["clock"], timezone(offsets.pop()))
    if state != "cancelled" and due <= max(
        view.horizon.known_by, view.horizon.valid_at
    ):
        return {"status": "unknown", "reason": "past"}
    return {
        "status": "candidate",
        "activity": name,
        "person": values["person"],
        "place": values["place"],
        "due": due.isoformat() if state != "cancelled" else None,
        "state": state,
        "sources": sources,
        "timeline": _timeline(view, used),
    }


def _binding(view, event, message_id, replace_id, result):
    """功能名：确定持有人能复核的变更动作。
    适用条件：活动已复原且消息编号已固定。
    子功能：仅允许改动同一事项内引用同一原话的当前承诺，重复登记和无目标取消均不写入。
    不适用条件：不按标题、时间或姓名选择替换对象。
    """
    prior = [
        n
        for n in view.live.values()
        if n.event == event
        and (n.part, n.kind) == ("contacts", "promise")
        and n.paths
        and any(message_id in path for path in n.paths)
    ]
    if replace_id is not None:
        check(
            len(prior) == 1
            and prior[0].id == replace_id
            and replace_id in view.readable(event)
            and not prior[0].against
            and prior[0].id.startswith((_PREFIX, "appointment-"))
            and len(prior[0].paths) == 1
            and prior[0].paths[0][0] == message_id,
            "event_target",
        )
        old = prior[0]
        if (
            old.title == result["activity"]
            and old.body == _summary(result)
            and old.due
            and old.due.isoformat() == result["due"]
            and set(old.paths[0]) == {row["id"] for row in result["timeline"]}
        ):
            return None
        return "close" if result["state"] == "cancelled" else "change"
    if (
        prior
        or result["state"] == "cancelled"
        or any(
            row.state == "closed"
            and row.note.event == event
            and row.note.kind == "promise"
            and message_id in row.note.references
            for row in view.history
        )
    ):
        return None
    return "add"


def reconstruct(view, *, event, message_id, topics=(), replace_id=None, max_bytes=8192):
    """功能名：从多条消息还原一件未来约定并提供复核摘要。
    适用条件：持有人已选定一条带日期的本人发言，限定同一事项，可提供额外题名词表。
    子功能：固定可读范围，先找明确的时地连接，再按唯一活动核查字段、版本、来源和预算。
    不适用条件：不跨事项猜测、不把候选视作确认、不从残缺扫描中选优。
    """
    check(
        text(event, 96) and key(message_id) and (replace_id is None or key(replace_id)),
        "selection",
    )
    check(
        type(topics) is tuple
        and len(topics) <= 16
        and all(text(t, 48) and clean(t) == t and len(t) >= 2 for t in topics)
        and len(set(topics)) == len(topics),
        "topics",
    )
    check(type(max_bytes) is int and 0 <= max_bytes <= 262144, "budget")
    ready = view.readable(event)
    if message_id not in ready or not _eligible(view.live[message_id]):
        return {"status": "unknown"}
    n = view.live[message_id]
    if len(n.body) > 4000 or view.horizon.valid_at - n.occurred > _WINDOW:
        return {"status": "limit"}
    anchor = event_clues.read(n, topics)
    if not anchor or not anchor.day or anchor.change:
        return {"status": "incomplete", "reason": "anchor"}
    if anchor.uncertain:
        return {"status": "ambiguous", "reason": "anchor"}
    pool = []
    for ident in sorted(ready):
        note = view.live[ident]
        if not _eligible(note) or note.occurred - n.occurred < -timedelta(days=2):
            continue
        if len(note.body) > 4000 or len(pool) >= 4096:
            return {"status": "limit"}
        pool.append(note)
    clues = [r for note in pool if (r := event_clues.read(note, topics))]
    names = set(anchor.names)
    if not names:
        for r in clues:
            if _compatible(anchor, r):
                names.update(r.names)
    if len(names) != 1:
        return {"status": "ambiguous" if names else "incomplete", "reason": "activity"}
    name = next(iter(names))
    # Only the original anchor can recruit an unnamed event. No transitive topic drift.
    rows = [
        r
        for r in clues
        if r.note.id == message_id
        or (
            name in r.names
            and (
                r.commit
                or r.meeting
                or r.person
                or r.place
                or r.day
                or r.clock
                or r.change
            )
        )
    ]
    if len(rows) > 32:
        return {"status": "limit"}
    rows.sort(key=lambda r: (r.note.occurred, r.note.id))
    result = _merge(view, anchor, rows, name)
    if result["status"] != "candidate":
        return result
    result["operation"] = _binding(view, event, message_id, replace_id, result)
    result["fingerprint"] = digest(
        [
            asdict(view.scope),
            view.head,
            sorted(view.enabled),
            event,
            message_id,
            topics,
            replace_id,
            result,
        ]
    )
    if len(canonical(result).encode()) > max_bytes:
        return {"status": "budget"}
    return result


def _summary(result):
    """功能名：写出已复核的简短说明。
    适用条件：题名和时间已获得持有人确认。
    子功能：列出原话称呼与会合地点，省略未提及的字段。
    不适用条件：不声明联系人身份、活动开场时刻或已实际参加。
    """
    return " · ".join(
        v for v in (result["activity"], result["person"], result["place"]) if v
    )


def current(view, note):
    """功能名：在提醒前检查新到线索。
    适用条件：由重建入口写入的约定进入当天日历。
    子功能：按原先选定的日期消息复核状态和现值，发现疑似改期、取消或冲突就暂停。
    不适用条件：不会替持有人修改原日程，不为手工输入的无来源日程推测变更。
    """
    if not note.id.startswith(_PREFIX):
        return True
    if (
        not note.paths
        or len(note.title) > 48
        or clean(note.title) != note.title
        or len(note.title) < 2
        or not note.due
    ):
        return False
    result = reconstruct(
        view,
        event=note.event,
        message_id=note.paths[0][0],
        topics=(note.title,),
        max_bytes=262144,
    )
    return (
        result["status"] == "candidate"
        and result["state"] != "cancelled"
        and result["activity"] == note.title
        and result["due"] == note.due.isoformat()
        and _summary(result) == note.body
    )


def run(engine, action, args, *, expected, now):
    """功能名：本机持有人复核并登记多条原话共同支持的约定。
    适用条件：复核时已核对当前摘要，写入另需确认摘要和令牌。
    子功能：重新计算候选，绑定原话联合依据，改期换版，按明确对象结案。
    不适用条件：不允许模型自行批准，不为取消新增承诺，不重放旧版本确认。
    """
    writing = action == "confirm_event"
    check(action in ACTIONS and type(args) is dict, "request")
    data = dict(args)
    required = {"event", "message_id"} | (
        {"token", "fingerprint"} if writing else set()
    )
    check(
        required <= data.keys() <= required | {"topics", "replace_id", "max_bytes"},
        "fields",
    )
    if "topics" in data:
        data["topics"] = sequence(data["topics"])
    token = data.pop("token", None)
    fingerprint = data.pop("fingerprint", None)
    view = engine.snapshot(Horizon(now, now))
    check(view.head == expected, "stale_snapshot")
    result = reconstruct(view, **data)
    engine.validate(view)
    if not writing:
        return result
    check(result.get("operation") and result["fingerprint"] == fingerprint, "proposal")
    check(
        ("contacts", "promise") in view.enabled
        and ("contacts", "schedule") in view.enabled,
        "unavailable",
    )
    prior = data.get("replace_id")
    if result["operation"] == "close":
        change = Change(
            "close", prior, utterance=view.live[result["sources"]["state"][0]].body
        )
    else:
        source = view.live[data["message_id"]]
        path = tuple(dict.fromkeys([source.id] + [r["id"] for r in result["timeline"]]))
        ident = _PREFIX + digest([data["event"], source.id, prior])[:32]
        note = Note(
            ident,
            "contacts",
            "promise",
            result["activity"],
            _summary(result),
            source.event,
            now,
            source.source,
            role="duty",
            due=datetime.fromisoformat(result["due"]),
            paths=(path,),
        )
        change = Change(result["operation"], prior, note)
    return asdict(engine.submit((change,), expected=expected, token=token, known=now))
