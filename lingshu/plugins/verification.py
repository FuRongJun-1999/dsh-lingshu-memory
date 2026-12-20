"""宿主主动查证一个事项。只交付完整的原文组，不代答、不触发提醒。"""

from dataclasses import dataclass

from ..kernel import Horizon, Scope
from ..kernel.ledger import canonical
from ..kernel.model import check, instant, key, text
from ..kernel.parts import document
from ..kernel.proof import closure
from .matching import clean
from .term_search import literal


@dataclass(frozen=True)
class Request:
    scope: Scope
    event: str
    query: str
    horizon: Horizon
    mode: str = "current"
    pin: str | None = None
    review: bool = False

    def __post_init__(self):
        """功能名：限定一次显式查证。
        适用条件：宿主已绑定范围、事项、时间和用途。
        子功能：检查题名或原文字词、版本钉选和争议查阅选项。
        不适用条件：请求自身不能证明授权，不从问题猜测截止日期或人物。
        """
        check(type(self.scope) is Scope and text(self.event, 96), "scope")
        check(type(self.horizon) is Horizon, "horizon")
        check(text(self.query, 96) and self.query == self.query.strip(), "query")
        check(
            type(self.mode) is str
            and self.mode in ("current", "history", "as_of", "source"),
            "mode",
        )
        check(self.pin is None or key(self.pin), "pin")
        check(type(self.review) is bool, "review")


@dataclass(frozen=True)
class Receipt:
    status: str
    payload: str = ""
    bytes_used: int = 0
    tokens_used: int | None = None
    head: str | None = None


def _matches(view, req, ready):
    """功能名：在可见事项内定位版本。
    适用条件：题名按统一写法查找，查原文时允许连续字词检索。
    子功能：先限制事项和版本，保留同名与争议信号，只向内置词面检索器交付合格文档。
    不适用条件：不接受外接向量排序，不把正文中的一次提及当作同名决定。
    """
    rows = [
        r
        for r in view.history
        if r.note.event == req.event
        and not r.archived
        and r.state == "live"
        and (req.pin is None or r.note.id == req.pin)
    ]
    if req.mode != "source":
        name = clean(req.query)
        return {r.note.id for r in rows if clean(r.note.title) == name}
    # 不在未获准交付的争议正文上进行探词，也不接受仅命中标签的“原文”。
    phrase = clean(req.query)
    docs = tuple(
        document(r.note, r.subject) for r in rows if r.note.id in ready and r.note.root
    )
    return {
        m.id
        for m in literal(req.query, docs, req.horizon.valid_at)
        if phrase in clean(view.live[m.id].body)
    }


def _history(view, target):
    """功能名：按明确的换版关系取旧原件。
    适用条件：查询指向当前版本，账本已应用当前撤回、归档和部件限制。
    子功能：只沿明确的上一版编号回查，碰到不可用的旧件就暂缓，绝不按同名拼接。
    不适用条件：不能重建被隐藏的记录或把曾经的派生判断作为旧原件。
    """
    row = view.editions.get(view.editions[target].predecessor)
    if (
        row is None
        or row.archived
        or row.state != "superseded"
        or not row.note.root
        or not row.note.complete
        or row.note.against
    ):
        return None
    return [row.note.id]


def _review(view, event, group):
    """功能名：只为待核组查找在本事项内成立的依据。
    适用条件：宿主显式允许争议复核，目标属于一个已知争议组。
    子功能：只对这一组放开争议限制，保留完整性和来源限制，重算有根路径。
    不适用条件：任一方停用、跨事项、归档或缺证时，整组不外发。
    """
    pool = {
        k: n
        for k, n in view.live.items()
        if n.event == event
        and not view.editions[k].archived
        and (
            k not in view.blocked
            or k in group
            and n.complete
            and n.kind != "hypothesis"
            and n.origin in ("observed", "stated")
        )
    }
    witnesses = {}
    if group <= closure(pool, witnesses=witnesses):
        return witnesses
    return None


def _assemble(view, req, status, targets, previous, witnesses, limit):
    """功能名：组装可回放的证据包。
    适用条件：已选定完整的目标组和本事项内的一套依据。
    子功能：共享原件去重，保留原始正文、状态、来源、版本与两种时间，逐条扣除字节。
    不适用条件：不截断原文，不返还未交付版本的引用或内部持有人信息。
    """
    pending = list(reversed(targets + previous))
    sources = {}
    remaining = limit
    while pending:
        k = pending.pop()
        if k in sources:
            continue
        row = view.editions[k]
        n = row.note
        check(n.event == req.event and not row.archived, "scope")
        basis = witnesses.get(k, ())
        item = {
            "id": k,
            "revision": row.revision,
            "state": row.state,
            "part": n.part,
            "kind": n.kind,
            "title": n.title,
            "body": n.body,
            "source": n.source,
            "origin": n.origin,
            "role": n.role,
            "occurred": n.occurred,
            "learned": row.known,
            "due": n.due,
            "until": n.until,
            "basis": basis,
        }
        if status == "disputed":
            item["against"] = [ref for ref in n.against if ref in targets]
        remaining -= len(canonical(item).encode("utf8"))
        if remaining < 0:
            return None
        sources[k] = item
        pending.extend(reversed(basis))
    return canonical(
        {
            "status": status,
            "event": req.event,
            "mode": req.mode,
            "head": view.head,
            "valid_at": view.horizon.valid_at,
            "known_by": view.horizon.known_by,
            "subject": view.horizon.subject,
            "targets": targets,
            "previous": previous,
            "sources": list(sources.values()),
        }
    )


def _prepare(view, req, limit, max_tokens, count_tokens):
    """功能名：判定可交付状态并计量。
    适用条件：使用同一授权时点和同一事项的查询视图。
    子功能：区分多解、冲突和依据缺失，按整包核算字节及可选的宿主词元。
    不适用条件：回执只说明可交付的材料，不证明模型读过或接受了它。
    """
    witnesses = {}
    ready = view.readable(req.event, witnesses=witnesses)
    matches = _matches(view, req, ready)
    if not matches:
        return Receipt("unknown")
    k = min(matches)
    group = view.disputes.get(k)
    if len(matches) > 1 and (not group or not matches <= group):
        return Receipt("ambiguous")
    previous = []
    if group:
        if not req.review or req.mode == "history":
            return Receipt("disputed")
        witnesses = _review(view, req.event, group)
        if witnesses is None:
            return Receipt("disputed")
        status, targets = "disputed", sorted(group)
    else:
        if k not in ready:
            return Receipt("needs_evidence")
        if req.mode == "history":
            previous = _history(view, k)
            if not previous:
                return Receipt("history_gap")
        status, targets = "found", [k]
    blob = _assemble(view, req, status, targets, previous, witnesses, limit)
    if blob is None:
        return Receipt("budget")
    used = len(blob.encode("utf8"))
    if used > limit:
        return Receipt("budget")
    tokens = None
    if count_tokens is not None:
        tokens = count_tokens(blob)
        check(type(tokens) is int and tokens >= 0, "meter")
        if max_tokens is not None and tokens > max_tokens:
            return Receipt("budget")
    return Receipt(status, blob, used, tokens, view.head)


def verify(
    engine,
    request,
    *,
    now,
    authorize,
    expected=None,
    max_bytes=8192,
    max_tokens=None,
    count_tokens=None,
):
    """功能名：在宿主授权下显式查证一项记忆。
    适用条件：可信宿主提供当前时钟，按请求和启用种类授权读取整个事项。
    子功能：限制双时间、绑定快照，组包前后两次检查权限，返回前核对账本摘要。
    不适用条件：不认证用户，不向自然聊天主动注入，不用旧回执替代新授权。
    """
    check(type(request) is Request and request.scope == engine.scope, "scope")
    h = request.horizon
    check(instant(now) and h.valid_at <= now and h.known_by <= now, "time")
    check(request.mode == "as_of" or h.valid_at == h.known_by == now, "time")
    check(type(max_bytes) is int and 0 <= max_bytes <= 262144, "budget")
    check(
        max_tokens is None or type(max_tokens) is int and 0 <= max_tokens <= 262144,
        "budget",
    )
    check(callable(authorize), "authorization")
    check(count_tokens is None or callable(count_tokens), "meter")
    enabled = engine.registry.enabled
    if authorize(request, enabled) is not True:
        return Receipt("denied")
    if max_tokens is not None and count_tokens is None:
        return Receipt("meter_unavailable")
    view = engine.snapshot(h)
    check(view.scope == request.scope and view.enabled == enabled, "scope")
    check(expected is None or expected == view.head, "stale_snapshot")
    result = _prepare(view, request, max_bytes, max_tokens, count_tokens)
    if authorize(request, view.enabled) is not True:
        return Receipt("denied")
    engine.validate(view)
    return result
