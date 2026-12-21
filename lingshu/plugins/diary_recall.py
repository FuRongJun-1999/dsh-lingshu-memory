"""把日记的可信原件交给当前对话。每次调用都必须由宿主绑定读者和来源。"""

from dataclasses import dataclass

from ..kernel import Engine, Horizon, Scope
from ..kernel.model import check, key, text
from .answer_review import Turn, _instant
from .chat_recall import _LABEL, Conversation, Recall


@dataclass(frozen=True)
class DiaryRecall:
    """同一快照的交付包，以及包内每一轮对应的确切日记版本。"""

    head: str
    packet: Recall
    sources: tuple[tuple[int, str], ...]
    omitted_format: int = 0


def review_diary(
    engine: Engine,
    scope: Scope,
    event: str,
    originals: tuple[tuple[int, str], ...],
    message: str,
    *,
    horizon: Horizon,
    max_chars: int = 3200,
) -> DiaryRecall:
    """功能名：从明确归属于用户的日记版本主动联想。
    适用条件：宿主已认证当前读者并给出同一会话内的用户轮号、确切版本和事项。
    子功能：先核对双时间和完整依据，再读同事项用户原话，交付前复查快照并附来源。
    不适用条件：不能自动认领消息，不重定向到新版，不从助手回复或受争议材料推断用户事实。
    """
    check(type(scope) is Scope and scope == engine.scope, "scope")
    check(type(horizon) is Horizon and text(event, 96), "request")
    check(type(originals) is tuple, "sources")
    last = 0
    seen = set()
    for pair in originals:
        check(type(pair) is tuple and len(pair) == 2, "sources")
        n, ident = pair
        check(
            type(n) is int and last < n < 2**63 and key(ident) and ident not in seen,
            "sources",
        )
        last = n
        seen.add(ident)
    view = engine.snapshot(horizon)
    readable = view.readable(event)
    rows = []
    refs = {}
    omitted = 0
    for n, ident in originals:
        if ident not in readable:
            continue
        note = view.live[ident]
        if (
            (note.part, note.kind) != ("diary", "message")
            or not note.root
            or note.origin != "stated"
            or note.role != "normal"
        ):
            continue
        row = Turn(n, note.occurred.isoformat(), note.body)
        try:
            _instant(row)
            # 与 Conversation._append 共用保留标记判据，单条隔离而非整包失败。
            if _LABEL.search(note.body):
                raise ValueError("marker")
        except ValueError:
            # 不截断长文，避免把末尾的否定或更正丢掉。
            omitted += 1
            continue
        rows.append(row)
        refs[n] = ident
    window = Conversation(view.head)
    window.extend(view.head, tuple(rows))
    result = window.review(
        view.head, message, now=horizon.valid_at, max_chars=max_chars
    )
    engine.validate(view)
    return DiaryRecall(
        view.head, result, tuple((n, refs[n]) for n in result.used_turns), omitted
    )
