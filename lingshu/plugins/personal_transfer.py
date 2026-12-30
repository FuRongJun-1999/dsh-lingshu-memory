"""在旧版本人明确选定的个人资料内校验并转移普通业务注记。"""

from dataclasses import replace
from datetime import UTC, datetime

from ..kernel import Horizon, Rejected, View
from ..kernel.ledger import Edition
from ..kernel.model import check
from . import (
    catalog_records,
    contact_records,
    event_links,
    network,
    planner,
    work_records,
)
from .search import builtins


def permitted(n):
    """功能名：辨认旧版业务注记。适用条件：私人旧库已核对持有人。
    子功能：只接受具备原读写规则的普通资料。 不适用条件：权限、授权、评审和未知注记。
    """
    return (
        n.role == "control"
        and not n.id.startswith("ai.")
        and (
            (n.part == "contacts" and n.kind in contact_records.KINDS)
            or n.kind in ("filing", "schedule")
            or (n.part, n.kind) in (work_records.KIND, event_links.KIND)
        )
    )


def rebind(old, new, change, known, revision):
    """功能名：迁移注记的库标识。适用条件：旧库和新库的所有者均已核对。
    子功能：按原始前件核对每个版本，保留原编号、内容、证据和疑似标识。不适用条件：补签失效来源。
    """
    n = change.note
    if not n or n.role != "control":
        return change
    check(permitted(n) and change.op in ("add", "correct", "change"), "review_required")
    row = Edition(n, known, revision, change.target, "live", False)
    if n.part == "contacts" and n.kind in contact_records.KINDS:
        contact_records._decode(row, old)
        source = contact_records._seal(
            new, n, change.target, clue=contact_records.tentative(n)
        )
    else:
        catalog_records.decode(old, row)
        source = catalog_records._seal(new, n, change.target)
    return replace(change, note=replace(n, source=source))


def audit(log):
    """功能名：复用原生读者核对资料。适用条件：旧个人资料带有人物、计划、归档或关联。
    子功能：核对原版、含撤回的历史版本和新库现状。不适用条件：从标题猜测归属。
    """
    now = datetime.now(UTC)
    view = View(log, Horizon(now, now), builtins().enabled)
    try:
        for rev, c in enumerate(log.commits, 1):
            for change in c.changes:
                rebind(log.scope, log.scope, change, c.known, rev)
        catalog_records.Files(view)
        planner.Board(view)
        network.Network(view)
        for pair, reader in (
            (work_records.KIND, work_records.Records),
            (event_links.KIND, event_links.Register),
        ):
            for event in {
                row.note.event
                for row in view.controls
                if (row.note.part, row.note.kind) == pair
            }:
                reader(view, event)
    except (
        Rejected,
        TypeError,
        KeyError,
        ValueError,
        AttributeError,
        IndexError,
    ) as exc:
        raise Rejected("review_required") from exc
