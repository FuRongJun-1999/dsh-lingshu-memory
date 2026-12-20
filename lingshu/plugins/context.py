"""只在持有人指定的事项内组装确切版本。宿主应提供本次实际在场的材料，旧发送记录不能替代。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime

from ..kernel import Engine, Horizon, Scope
from ..kernel.ledger import canonical, digest
from ..kernel.model import check, keys, text


@dataclass(frozen=True)
class Request:
    scope: Scope
    event: str
    required: tuple[str, ...]
    optional: tuple[str, ...] = ()
    max_bytes: int = 4096
    max_tokens: int | None = None

    def __post_init__(self):
        """功能名：核对上下文材料清单。
        适用条件：一次请求只涉及一个读者范围和一个事项。
        子功能：检查必需编号非空、可选编号无重复且两组互斥，核对字节和令牌上限。
        不适用条件：不读取账本，不保证清单中的条目当前可见。
        """
        check(type(self.scope) is Scope and text(self.event, 96), "scope")
        check(
            keys(self.required)
            and self.required
            and keys(self.optional)
            and set(self.required).isdisjoint(self.optional),
            "selection",
        )
        check(type(self.max_bytes) is int and 0 <= self.max_bytes <= 262144, "budget")
        check(
            self.max_tokens is None
            or type(self.max_tokens) is int
            and 0 <= self.max_tokens <= 262144,
            "budget",
        )


@dataclass(frozen=True)
class Packet:
    status: str
    head: str | None = None
    present: tuple[str, ...] = ()
    added: tuple[str, ...] = ()
    excluded: tuple[str, ...] = ()
    oversized: tuple[str, ...] = ()
    bytes_used: int = 0
    tokens_used: int | None = None
    append: str = ""
    # 即使进入本次输入，也不能认定人或模型实际使用了这份材料。
    used: None = None
    request_digest: str | None = None


def line(view, k, basis):
    """功能名：为一个版本写出可回查的原件行。
    适用条件：提供当前视图中的有效编号和已核对的直接依据。
    子功能：按固定格式写出原文、来源、时间、提交批次和依据，行末加换行。
    不适用条件：不在此处判读权限或递归取证，交给宿主前还需缩小字段范围。
    """
    n = view.live[k]
    row = view.editions[k]
    return (
        canonical(
            {
                "scope": asdict(view.scope),
                "id": k,
                "revision": row.revision,
                "event": n.event,
                "origin": n.origin,
                "part": n.part,
                "kind": n.kind,
                "source": n.source,
                "occurred": n.occurred,
                "learned": row.known,
                "due": n.due,
                "until": n.until,
                "title": n.title,
                "body": n.body,
                "basis": basis,
            }
        )
        + "\n"
    )


def prepare(
    engine: Engine,
    request: Request,
    *,
    now: datetime,
    present: str = "",
    count_tokens: Callable[[str], int] | None = None,
    expected: str | None = None,
) -> Packet:
    """功能名：组装同一事项可补入的原文。
    适用条件：持有人指定必需和可选版本，宿主提供当前实际在场的完整材料。
    子功能：在当前快照逐行比对已有材料，合计全部序列化开销，先装齐必需项，再按序尝试可选项，交付前复核快照。
    不适用条件：材料过时需重建，必需项受阻或超限时不交付部分正文，不声称模型实际使用。
    """
    check(type(request) is Request and request.scope == engine.scope, "scope")
    check(type(present) is str and len(present.encode("utf8")) <= 262144, "present")
    if engine.paused:
        return Packet("paused")
    if not request.max_bytes or request.max_tokens == 0:
        return Packet("budget")
    if request.max_tokens is not None and count_tokens is None:
        return Packet("meter_unavailable")
    view = engine.snapshot(Horizon(now, now))
    check(expected is None or expected == view.head, "stale_snapshot")
    order = request.required + request.optional
    # 整体成立的依据可能已经归档或来自别的事项。这里重新选择本事项内可读的那条路径。
    witnesses = {}
    eligible = view.readable(request.event, witnesses=witnesses)
    lines = {k: line(view, k, witnesses.get(k, ())) for k in order if k in eligible}
    excluded = tuple(k for k in order if k not in lines)
    # 若在场内容过期或属于别的事项，追加新行无法消除原来的影响。
    by_text = {line: k for k, line in lines.items()}
    prior = []
    if present:
        if not present.endswith("\n"):
            return Packet("rebuild")
        for chunk in present[:-1].split("\n"):
            k = by_text.get(chunk + "\n")
            if k is None or k in prior:
                return Packet("rebuild")
            prior.append(k)
    if any(k in excluded for k in request.required):
        return Packet("blocked", head=view.head, excluded=excluded)

    def measure(payload):
        """功能名：计量整段候选材料。
        适用条件：已有在场材料和准备增加的完整文本。
        子功能：先核对 UTF-8 字节，再按需调用宿主计量器并检查非负整数和令牌上限。
        不适用条件：不能把各行令牌数相加代替全文计量，不估算回答开销。
        """
        size = len(payload.encode("utf8"))
        if size > request.max_bytes:
            return None
        tokens = None
        if count_tokens is not None:
            tokens = count_tokens(payload)
            check(type(tokens) is int and tokens >= 0, "meter")
            if request.max_tokens is not None and tokens > request.max_tokens:
                return None
        return size, tokens

    new = []
    skipped = []
    complete = present
    # 令牌数未必可加，必须把在场材料和新增必需项一起计量。
    for k in request.required:
        if k not in prior:
            complete += lines[k]
            new.append(k)
    cost = measure(complete)
    if cost is None:
        return Packet("budget", head=view.head)
    for k in request.optional:
        if k not in lines or k in prior:
            continue
        candidate = complete + lines[k]
        charge = measure(candidate)
        if charge is None:
            skipped.append(k)
            continue
        complete = candidate
        new.append(k)
        cost = charge
    engine.validate(view)
    return Packet(
        "partial" if skipped or excluded else "ready",
        view.head,
        tuple(prior),
        tuple(new),
        excluded,
        tuple(skipped),
        *cost,
        complete[len(present) :],
        request_digest=digest(asdict(request)),
    )


def confirm(engine, request, draft, *, now, present="", count_tokens=None):
    """功能名：在使用草稿前复核当前可追加文本。
    适用条件：草稿已齐备或仅略去可选项，宿主能重新提供实际在场内容和相同计量条件。
    子功能：按当前时间、请求和视图重建材料，整个结果一致才返回追加部分。
    不适用条件：不使用过期回执推断内容仍在场，不替代对外发送授权。
    """
    if type(draft) is not Packet or draft.status not in ("ready", "partial"):
        return None
    current = prepare(
        engine, request, now=now, present=present, count_tokens=count_tokens
    )
    return current.append if current == draft else None
