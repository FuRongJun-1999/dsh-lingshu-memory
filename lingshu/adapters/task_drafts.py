"""按原聊天与原任务合并尚未批准的进度。"""

from __future__ import annotations

from ..kernel.ledger import loads
from ..kernel.model import check, key
from . import drafts


def pending(db, who, params, mode):
    """功能名：查找可接续的进展。适用条件：同一聊天和同一目标，或本聊天尚未获批的新建任务。
    子功能：核对协作范围、原版本与一次进度，拒绝混入其他对象。不适用条件：不因切换模式批准旧申请。
    """
    target = params.get("target")
    check(
        key(target)
        and params.keys()
        <= {"operation", "target", "cross", "plan", "reason", "version"}
        and type(params.get("plan")) is dict
        and params["plan"],
        "plan_fields",
    )
    matches = []
    for rid, action, raw, stamp, created in db.execute(
        "SELECT id,action,draft,stamp,created FROM requests WHERE sid=? AND job=? "
        "AND state='pending' AND (id=? OR target=?)",
        (who.sid, who.job, target, target),
    ):
        old = loads(raw)
        if (
            rid == target
            and action == "remember"
            and old.get("part") == "plan"
            or (
                mode == "ask"
                and action == "update_memory"
                and old.get("operation") == "progress"
                and old["target"] == target
            )
        ):
            matches.append((rid, old, stamp, created))
    if not matches:
        return None
    check(len(matches) == 1, "stale_snapshot")
    rid, old, stamp, created = matches[0]
    check(params.get("cross", False) == old.get("cross", False), "draft_fields")
    check(
        "version" not in params or params["version"] in (old.get("version"), stamp),
        "stale_snapshot",
    )
    record = dict(old.get("plan", {}))
    patch = params["plan"]
    if "state" in patch:
        for condition, name in (("waiting", "wait"), ("blocked", "blocker")):
            if patch["state"] != condition and name not in patch:
                record.pop(name, None)
    changes = dict(plan={**record, **patch})
    if "reason" in params:
        changes["reason"] = params["reason"]
    return dict(target=rid, version=stamp, changes=changes, operation="draft")


def append(old, new, old_time):
    """功能名：保留同一审批卡的历次进展。适用条件：明确追加任务进度。
    子功能：仅保留进度字段，不将普通修稿、原件私密信息和草稿正文作为正式历史传出。
    不适用条件：不替代各版草稿的持有人审阅。
    """
    previous = old.get("_steps", [])
    check(len(previous) < 1000, "plan_steps")
    prior = old.get("plan", {})
    fields = (
        "state",
        "note",
        "total",
        "done",
        "estimate",
        "unit",
        "next",
        "blocker",
        "wait",
    )
    data = {k: prior[k] for k in fields if k in prior}
    new["_steps"] = [*previous, dict(at=old_time, **data)]


def retained(db, rid, stamp, created):
    """功能名：定位前次进度上报时间。适用条件：已持锁确认申请编号和当前版。
    子功能：从已有修订链恢复真正的上报时间。不适用条件：不能指定过去时间。
    """
    edits = drafts.history(db, rid, stamp)
    return edits[-1]["at"] if edits else created


def confirm(book, original):
    """功能名：随最终任务确认阶段记录。适用条件：持有人已看过这份申请的原始版本。
    子功能：与正式任务同批绑定已展示进度。不适用条件：不公开草稿更正、退回或取消的记录。
    """
    if original.get("_steps"):
        key_ = ("task", book.receipt.get("task_id"))
        check(key_ in book.edits, "stale_snapshot")
        book.edits[key_]["steps"] = original["_steps"]
