"""工作台单条详情的依据链与复核状态。"""

from ..kernel.model import Horizon
from ..kernel.review import subjects, verdict


def _barrier(view, ident):
    """功能名：定位本地使用限制。适用条件：工作台可见的版本。
    子功能：区分时效、争议、来源、缺项和归档。不适用条件：不推断用户意图。
    """
    row = view.editions[ident]
    note = row.note
    if row.state != "live":
        return row.state
    if row.archived:
        return "archived"
    if note.archive_only:
        return "excerpt"
    if ident in view.disputes:
        return "disputed"
    if not note.complete:
        return "incomplete"
    if note.kind == "hypothesis" or note.origin in ("imagined", "retold", "inferred"):
        return "indirect"
    if ident not in view.readable():
        return "basis"
    return None


def inspect_chain(view, ident, now, resolve, requested):
    """功能名：查看当前事项的一条完整依据链。
    适用条件：会话已核对可见性，只有持有人明确点击时才调用宿主。
    子功能：按可读见证去重，逐项核验，首个失败即停，仅公开通过项的复核摘要。
    不适用条件：历史快照不套用今天的凭据，不写回等级，不尝试所有路径。
    """
    result = {"local": _barrier(view, ident), "status": "blocked"}
    if result["local"]:
        return result
    witnesses = {}
    event = view.live[ident].event
    if ident not in view.readable(event, witnesses=witnesses):
        return dict(result, local="outside")
    result["local"] = "eligible"
    if view.horizon != Horizon(now, now, view.horizon.subject):
        return dict(result, status="historical")
    if resolve is None:
        return dict(result, status="offline")
    if not requested:
        return dict(result, status="idle")
    chain = {}
    todo = [ident]
    while todo:
        k = todo.pop()
        if k in chain:
            continue
        if len(chain) >= 64:
            return dict(result, status="limit")
        chain[k] = None
        todo.extend(reversed(witnesses.get(k, ())))
    result.update(checked_at=now.isoformat(), total=len(chain), passed=[])
    for k, bound in subjects(view, chain, event).items():
        try:
            receipt = resolve(bound)
            status = verdict(bound, receipt, now, "recall")
        except Exception:
            # 宿主错误可能含凭据或路径，不向浏览器传递异常文本。
            status = "unavailable"
        if status != "verified":
            return dict(result, status=status, stopped_at=k)
        result["passed"].append(
            {
                "id": k,
                "verifier": receipt.verifier,
                "method": receipt.method,
                "verified_at": receipt.verified_at.isoformat(),
                "expires_at": receipt.expires_at.isoformat(),
            }
        )
    return dict(result, status="verified")
