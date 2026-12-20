"""按图书馆原件版本呈现知识页。引用绑定到具体版本，不另存第二份知识库。"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from ..kernel import Change, Horizon, Note
from ..kernel.ledger import digest
from ..kernel.model import check, key, keys, text
from . import levels


@dataclass(frozen=True)
class Draft:
    event: str
    title: str
    body: str
    paths: tuple[tuple[str, ...], ...]
    previous: str | None = None
    max_bytes: int = 32768

    def __post_init__(self):
        """功能名：约束一份知识草稿的内容和论证路线。
        适用条件：用户给出事项、题名、正文和若干组原件编号，可指定前版及读取额度。
        子功能：核对文本、前版、各组引用和合并后的上限，禁止等价路线重复及引用自身前版。
        不适用条件：结构完整不证明论证成立，不代表引用都可访问。
        """
        check(
            text(self.event, 96) and text(self.title, 96) and text(self.body, 16000),
            "content",
        )
        check(self.previous is None or key(self.previous), "target")
        check(
            type(self.paths) is tuple
            and 1 <= len(self.paths) <= 16
            and all(p and keys(p, 16) for p in self.paths)
            and len({frozenset(p) for p in self.paths}) == len(self.paths)
            and len(self.ids) <= 16
            and self.previous not in self.ids,
            "paths",
        )
        check(type(self.max_bytes) is int and 0 <= self.max_bytes <= 262144, "budget")

    @property
    def ids(self):
        """功能名：提取草稿中全部不同的原件编号。
        适用条件：路线结构已提供。
        子功能：按各条路线内的首次出现顺序去重。
        不适用条件：合并编号只用于读取，不消除各条路线的分组。
        """
        return tuple(dict.fromkeys(k for path in self.paths for k in path))


@dataclass(frozen=True)
class Preview:
    status: str
    packet: levels.Packet | None = None
    fingerprint: str | None = None


@dataclass(frozen=True)
class Route:
    state: str
    # 不可显示的位置留空，不透露缺失源于撤回、事项不同还是部件停用。
    refs: tuple[str | None, ...]
    roots: tuple[str, ...]
    distinct_sources: int


@dataclass(frozen=True)
class Entry:
    id: str
    revision: int
    previous: str | None
    category: str
    status: str
    routes: tuple[Route, ...]
    added: tuple[str, ...]
    removed: tuple[str, ...]


def _entry(n):
    """功能名：识别以复核条目登记的知识。
    适用条件：正在筛选图书馆里的记录。
    子功能：同时要求声明类别、复核角色与至少一组论证路线。
    不适用条件：不把任意方法或目标当作已发布的知识，不判断路线当前是否齐备。
    """
    return (
        n.part == "library"
        and n.kind == "claim"
        and n.role == "review"
        and bool(n.paths)
    )


def preview(view, draft):
    """功能名：为知识草稿备齐本次核对材料。
    适用条件：草稿结构已确认，当前范围启用图书馆声明。
    子功能：核对前版及事项，检查所有备选路线的原件，再按总额度打包并绑定草稿和交付内容。
    不适用条件：不能用中间结论代替原件，不能只核对其中一条可行路线就放行。
    """
    check(type(draft) is Draft, "draft")
    if ("library", "claim") not in view.enabled:
        return Preview("unavailable")
    if draft.previous:
        old = view.live.get(draft.previous)
        if (
            not old
            or not _entry(old)
            or old.event != draft.event
            or view.editions[old.id].archived
        ):
            return Preview("stale_target")
    # 必须引用确切原件。不得绕过中间结论的假设，仅将它的一组支撑原件挪给新结论。
    eligible = view.readable(draft.event)
    if any(k not in eligible or not view.live[k].root for k in draft.ids):
        return Preview("original_required")
    packet = levels.collect(
        view,
        levels.Request(draft.event, draft.ids, "evidence", max_bytes=draft.max_bytes),
    )
    if packet.status != "ready":
        return Preview(packet.status)
    return Preview("review", packet, digest([asdict(draft), asdict(packet)]))


def publish(engine, draft, *, expected, token, now, fingerprint):
    """功能名：按持有人确认的草稿登记知识。
    适用条件：提交时带上账本版本、操作标记和核对指纹。
    子功能：重读当前视图、重做预览和指纹核对，按新增或换版一次提交。
    不适用条件：不替持有人判断文字结论是否被原件充分支持。
    """
    check(key(token), "stamp")
    view = engine.snapshot(Horizon(now, now))
    check(view.head == expected, "stale_snapshot")
    proposal = preview(view, draft)
    check(
        proposal.status == "review" and proposal.fingerprint == fingerprint,
        "unreviewed",
    )
    k = "knowledge-" + digest([token, fingerprint])[:32]
    n = Note(
        k,
        "library",
        "claim",
        draft.title,
        draft.body,
        draft.event,
        now,
        k,
        role="review",
        paths=draft.paths,
    )
    change = Change("change" if draft.previous else "add", draft.previous, n)
    return engine.submit((change,), expected=expected, token=token, known=now)


def _status(n, readable):
    """功能名：区分待复核、部分可用和全部有据。
    适用条件：已有同事项可读集合和带路线的知识记录。
    子功能：先核对条目自身，再检查是否每组依据都可用。
    不适用条件：存在替代路线不能证明每条原有论证都成立。
    """
    if n.id not in readable:
        return "review"
    if all(readable.issuperset(path) for path in n.paths):
        return "grounded"
    return "alternative"


@dataclass(frozen=True)
class Followup:
    id: str
    status: str
    usable: int
    total: int


def pending(view):
    """功能名：列出当前知识条目需要的复核。
    适用条件：持有人需要按事项查看仍在用的知识。
    子功能：逐事项复用本次可读集合，分别记录条目状态和完整路线数，优先显示待核条目。
    不适用条件：不列已归档或历史版本，不读取正文，不把条目争议算作每条路线都失效。
    """
    scopes = {}
    result = []
    for row in reversed(view.history):
        n = row.note
        if row.archived or row.state != "live" or not _entry(n):
            continue
        if n.event not in scopes:
            scopes[n.event] = view.readable(n.event)
        available = scopes[n.event]
        status = _status(n, available)
        if status != "grounded":
            # 独立计算仍完整的依据组，即使条目本身受到质疑。
            valid = sum(available.issuperset(path) for path in n.paths)
            result.append(Followup(n.id, status, valid, len(n.paths)))
    result.sort(key=lambda item: item.status != "review")
    return tuple(result)


def page(view, event):
    """功能名：在一个事项中查看知识条目和候选的演化。
    适用条件：已明确事项，视图包含当前与可见历史。
    子功能：按版本逆序整理，列出新增与删除的可见引用，仅对当前记录重查路线。
    不适用条件：不展示归档记录，不沿用上次评估，不自动追到引用的新版本。
    """
    check(text(event, 96), "event")
    witnesses = {}
    readable = view.readable(event, witnesses=witnesses)
    visible = {
        r.note.id: r for r in view.history if r.note.event == event and not r.archived
    }

    def path_info(path):
        """功能名：核对一条路线能否回溯到原始依据。
        适用条件：已按同一事项求得可读集合及其中一套支撑关系。
        子功能：不可见位置留空，区分反对和缺失，完整路线沿支撑关系回溯到根并统计不同来源。
        不适用条件：不猜测不可见引用的身份或缺失原因，不把重复转述算作独立来源。
        """
        refs = tuple(k if k in visible else None for k in path)
        if any(k not in readable for k in path):
            reason = (
                "challenged"
                if any(
                    k in visible and k in view.proofs and view.proofs[k].objections
                    for k in path
                )
                else "incomplete"
            )
            return Route(reason, refs, (), 0)
        seen = set()
        pending = list(path)
        roots = set()
        while pending:
            k = pending.pop()
            if k in seen:
                continue
            seen.add(k)
            if k in witnesses:
                pending.extend(witnesses[k])
            else:
                roots.add(k)
        return Route(
            "clear",
            refs,
            tuple(sorted(roots)),
            len({view.live[k].source for k in roots}),
        )

    result = []
    for row in reversed(tuple(visible.values())):
        n = row.note
        if (
            n.part != "library"
            or not n.paths
            or n.kind not in ("claim", "method", "goal")
        ):
            continue
        prior = visible.get(row.predecessor)
        before = prior.note.references & visible.keys() if prior else set()
        current = n.references & visible.keys()
        routes = ()
        status = row.state
        if row.state == "live":
            routes = tuple(path_info(path) for path in n.paths)
            status = _status(n, readable)
        result.append(
            Entry(
                n.id,
                row.revision,
                prior.note.id if prior else None,
                "entry" if _entry(n) else "candidate",
                status,
                routes,
                tuple(sorted(current - before)),
                tuple(sorted(before - current)),
            )
        )
    return tuple(result)
