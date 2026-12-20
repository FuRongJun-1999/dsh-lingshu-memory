"""持有人可选择对已核对的结果窗口调序。关注反馈不创建事实，也不提升证据资格。"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta

from ..kernel import Change, Feeling, Horizon, Note, Query
from ..kernel.ledger import digest
from ..kernel.model import check, key
from .matching import clean


@dataclass(frozen=True)
class Signal:
    id: str
    target: str
    preference: int
    deviation: float | None
    expires: datetime
    factor: float


def _binding(view, target):
    """功能名：将一次关注设置绑定到明确的可见原件。
    适用条件：给出当前视图和目标版本编号。
    子功能：对持有人范围、登记版次和该版记录内容计算摘要。
    不适用条件：不以标题或相似度替换版本，不认证持有人。
    """
    row = view.editions[target]
    return digest([asdict(view.scope), row.revision, asdict(row.note)])


def active(view):
    """功能名：汇总当前仍可用的关注设置。
    适用条件：联系人关注功能启用，当前原件与控制记录均可读取。
    子功能：排除过期、归档、归属有误、依据不可用和义务目标，按十四天与一天两种半衰期计算偏好和偏差系数，每版只留最后一项。
    不适用条件：不把外在表达当作个人情绪，不把权重当成事实可信度。
    """
    if ("contacts", "attention") not in view.enabled:
        return ()
    available = view.readable()
    out = {}
    for row in view.controls:
        n = row.note
        k = n.body
        if (
            (n.part, n.kind) != ("contacts", "attention")
            or row.state != "live"
            or row.archived
            or k not in available
            or n.title not in ("-1", "0", "1")
            or n.until is None
            or view.live[k].event != n.event
            or view.live[k].role == "duty"
            or n.source != _binding(view, k)
        ):
            continue
        days = max(0, (view.horizon.valid_at - n.occurred).total_seconds() / 86400)
        preference = int(n.title)
        deviation = n.feeling.deviation
        # 长期偏好和短期偏差分开衰减。没有个人偏差时不以外在表达填补。
        factor = (
            1
            + 0.12 * preference * 2 ** (-days / 14)
            + 0.06 * (deviation or 0) * 2 ** (-days)
        )
        out[k] = Signal(n.id, k, preference, deviation, n.until, round(factor, 8))
    return tuple(out.values())


def record(
    engine, *, target, preference, deviation, days, expected, token, now, previous=None
):
    """功能名：给一份可读原件设置有期限的关注信号。
    适用条件：持有人指定偏好或本人偏差，并提交预期版本、旧设置及有效天数。
    子功能：核对输入、部件、可见性、目标与旧设置，只保存引用和控制参数。
    不适用条件：不允许改变义务优先级，不给原件增添事实依据。
    """
    check(
        type(preference) is int
        and preference in (-1, 0, 1)
        and type(days) is int
        and 1 <= days <= 365,
        "feedback",
    )
    feeling = Feeling(deviation)
    check(preference or deviation, "no_effect")
    view = engine.snapshot(Horizon(now, now))
    check(view.head == expected, "stale_snapshot")
    check(("contacts", "attention") in view.enabled, "unavailable")
    check(key(target) and target in view.readable(), "missing_target")
    note = view.live[target]
    check(note.role != "duty", "protected")
    old = next((s.id for s in active(view) if s.target == target), None)
    check(old == previous, "stale_target")
    check(key(token), "stamp")
    id = "attention-" + digest([view.head, target, token])[:32]
    setting = Note(
        id,
        "contacts",
        "attention",
        str(preference),
        target,
        note.event,
        now,
        _binding(view, target),
        role="control",
        complete=False,
        feeling=feeling,
        until=now + timedelta(days=days),
    )
    return engine.submit(
        (Change("change" if old else "add", old, setting),),
        expected=expected,
        token=token,
        known=now,
    )


def clear(engine, *, id, expected, token, now):
    """功能名：撤回指定的当前关注设置。
    适用条件：指向这份视图中仍生效的联系人关注记录。
    子功能：核对账本版本和控制记录的类别后提交撤回。
    不适用条件：不对原件、其他类别或已失效设置执行撤回。
    """
    view = engine.snapshot(Horizon(now, now))
    check(view.head == expected, "stale_snapshot")
    check(
        key(id)
        and any(
            r.note.id == id
            and r.note.part == "contacts"
            and r.note.kind == "attention"
            and r.state == "live"
            for r in view.controls
        ),
        "missing_target",
    )
    return engine.submit(
        (Change("withdraw", id),), expected=expected, token=token, known=now
    )


@dataclass(frozen=True)
class Position:
    id: str
    before: int
    after: int
    score: float
    factor: float
    fixed: bool


def order(view, phrase, hits):
    """功能名：在核对过的结果窗口内微调顺序。
    适用条件：命中编号不重复且都在本次可读集合中。
    子功能：固定同名标题和义务，用关注系数在相邻固定项之间稳定排序并保留变动前后位置。
    不适用条件：不增加候选，不跨越固定项，不改变任何条目的证明状态。
    """
    signals = {s.target: s.factor for s in active(view)}
    readable = view.readable()
    check(
        len({h.document.id for h in hits}) == len(hits)
        and all(h.document.id in readable for h in hits),
        "selection",
    )
    ordered = []
    group = []

    def flush():
        """功能名：输出两个固定位置之间的可变片段。
        适用条件：已收集当前片段，遇到固定项或到达末尾。
        子功能：按原分乘系数降序追加，同分保留原序，随后清空临时片段。
        不适用条件：不移动已经输出的条目，不比较不同片段的得分。
        """
        ordered.extend(sorted(group, key=lambda row: -(row.score * row.factor)))
        group.clear()

    for i, hit in enumerate(hits, 1):
        k = hit.document.id
        n = view.live[k]
        fixed = n.role == "duty" or clean(n.title) == clean(phrase)
        row = Position(k, i, 0, hit.score, 1.0 if fixed else signals.get(k, 1.0), fixed)
        if fixed:
            flush()
            ordered.append(row)
        else:
            group.append(row)
    flush()
    return tuple(
        Position(row.id, row.before, i, row.score, row.factor, row.fixed)
        for i, row in enumerate(ordered, 1)
    )


def compare(engine, view, *, phrase, limit=50, max_bytes=262144):
    """功能名：让持有人比较同一次检索前后的名次。
    适用条件：提供可复核的视图、非空问题和各部件读取上限。
    子功能：先限定适用对象，汇总各部件命中和缺口，再比较排序并复核视图，对象有歧义时单列。
    不适用条件：不附带原件正文，不查询历史或待核材料，不把各部件限额当作全局限额。
    """
    query = Query(phrase, limit, max_bytes)
    check(bool(phrase), "query")
    if limit and max_bytes and not engine.paused:
        engine.validate(view)
        view = engine.focus(view, phrase)
        if view is None:
            return {
                "ranking": [],
                "omitted": 0,
                "bytes_used": 0,
                "subject": None,
                "ambiguous": True,
                "disputed": False,
                "weak": 0,
            }
    results = [engine.in_view(part, query, view) for part in engine.registry.readers]
    check(all(r.status != "invalid" for r in results), "invalid")
    hits = [h for r in results for h in r.hits]
    hits.sort(key=lambda h: -h.score)
    ranking = order(view, phrase, hits)
    engine.validate(view)
    return {
        "ranking": [asdict(p) for p in ranking],
        "subject": view.horizon.subject,
        "ambiguous": False,
        "disputed": any(r.disputes for r in results),
        "weak": sum(r.weak for r in results),
        "omitted": sum(r.omitted for r in results),
        "bytes_used": sum(r.bytes_used for r in results),
    }
