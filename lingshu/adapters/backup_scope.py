"""单人格备份范围。工作历史与本机重新登录所需材料分开。"""
from __future__ import annotations

from datetime import datetime, UTC
from uuid import uuid4

from ..kernel import Engine, Horizon
from ..plugins.search import builtins
from ..kernel.model import check
from ..kernel.ledger import digest
from ..plugins import heat, heat_actions
from . import drafts, work_scene
from .activity import ActivityStore
from .instance_data import open_clean
from .revisions import Versions


def history(db, entries):
    """功能名：核验工作身份及草稿归属。适用条件：表结构已经逐一核对。
    子功能：保留早期会话和已停用作者的历史，检查改稿、范围变化及审批链。不适用条件：不向新会话授予原身份。
    """
    ids = set()
    for value, job in db.execute("SELECT c.id,j.id FROM conversations c LEFT JOIN jobs j ON j.id=c.job"):
        sid = value.removeprefix("revoked.") if type(value) is str else ""
        check(job is not None and len(sid) == 64 and all(c in "0123456789abcdef" for c in sid)
              and sid not in ids, "backup_invalid")
        ids.add(sid)
    for name in ("host_chats", "work_scenes", "work_corrections"):
        if name in entries:
            check(all(sid in ids for sid, in db.execute(f"SELECT sid FROM {name}")), "backup_invalid")
    if "host_chats" in entries:
        for origin, host in db.execute("SELECT origin,host FROM host_chats"):
            check(host in ("dsh", "codex", "mcp") and isinstance(origin, str) and len(origin) == 64
                  and all(x in "0123456789abcdef" for x in origin), "backup_invalid")
    if "work_corrections" in entries:
        check("work_scenes" in entries, "backup_invalid")
        for role, via, seq in db.execute("SELECT role,via,seq FROM work_corrections LEFT JOIN work_scenes USING(sid)"):
            check(role in work_scene.ROLES and via in ("会话指定", "工作台纠正")
                  and type(seq) is int and seq >= 1, "backup_invalid")
    if "draft_links" in entries:
        for old, current in db.execute("SELECT old,current FROM draft_links"):
            check(old != current and drafts.current(db, old) == current, "backup_invalid")
    requested = {rid for rid, in db.execute("SELECT id FROM requests WHERE state='pending'")}
    for table in ("draft_edits", "draft_approvals"):
        if table in entries:
            requested.update(rid for rid, in db.execute(f"SELECT DISTINCT request FROM {table}"))
    for rid in requested:
        drafts.inspect(db, rid, holder=True)
    book = Versions.read(db)
    owner, = db.execute("SELECT id FROM persona").fetchone()
    check(all(item == owner for series, item in book.history if series == "persona"), "backup_invalid")
    counts = {state: count for state, count in db.execute("SELECT state,count(*) FROM requests GROUP BY state")}
    return dict(revisions=sum(len(chain) for chain in book.history.values()),
                rejected=counts.get("rejected", 0), pending=counts.get("pending", 0),
                approvals=db.execute("SELECT count(*) FROM decisions").fetchone()[0])


def validate(db, entries):
    """功能名：双向核对不应进入新库的内容。适用条件：已清理的导出副本及外部试恢复。
    子功能：拒绝非空联系人范围、旧凭据、未完成的设备绑定和历史断裂。不适用条件：不通过清空异常授权让损坏的包蒙混过关。
    """
    if "host_chats" in entries:
        check(not db.execute("SELECT 1 FROM host_chats WHERE salt IS NOT x'' OR anchor IS NOT '' LIMIT 1").fetchone(),
              "backup_invalid")
    if "desk_saves" in entries:
        check(not db.execute("SELECT 1 FROM desk_saves WHERE ticket IS NOT '' LIMIT 1").fetchone(), "backup_invalid")
    if "contact_ranges" in entries:
        check(not db.execute("SELECT 1 FROM contact_ranges LIMIT 1").fetchone(), "backup_invalid")
    check(not db.execute("SELECT 1 FROM decisions WHERE action='codex_link' AND ref<>'' LIMIT 1").fetchone(),
          "backup_invalid")
    return history(db, entries)


def clear_caches(db):
    """功能名：移除可重建的检索缓存和本机投递日志。适用条件：已验证结构的独占临时副本。
    子功能：只操作已声明的两张派生表。不适用条件：不清空未识别的历史或修复授权异常。
    """
    db.execute("DROP TABLE IF EXISTS search_frames")
    db.execute("DROP TABLE IF EXISTS notification_log")


def snapshot(store, now):
    """功能名：读取单人格的当前可见版本。适用条件：结构和归属通过验证。
    子功能：复用工作台同一套可见性规则。不适用条件：不解析外部插件。
    """
    return Engine(store, store.scope, builtins("related", _whole_words=True)).snapshot(Horizon(now, now))


def summary(folder, checked):
    """功能名：返回最终快照计数。适用条件：已清理的临时副本。
    子功能：直接按原件、版本、申请和历史计数。不适用条件：不返回原文、路径和来源凭据。
    """
    view = snapshot(open_clean(folder), datetime.now(UTC))
    return dict(checked, active=sum(not view.editions[k].archived for k in view.live),
                versions=len(view.history))


def usage(folder, *, exporting):
    """功能名：仅保留允许的原件使用摘要。适用条件：副本含已启用的本机使用记录。
    子功能：每个有效版本只取最近一次明确信号，清空查询、未命中、原有会话票据。不适用条件：不把使用情况作为事实依据。
    """
    if not (folder / "search-activity.json").is_file():
        return 0
    store = open_clean(folder)
    log = store.read()
    data = ActivityStore(store)
    state, prior = data.read(log.head)
    heat_actions.validate(state)
    if not exporting:
        seen = set()
        check(state["enabled"] or not state["rows"], "backup_invalid")
        for row in state["rows"]:
            check(row["query"] is None and row["result"] == "direct" and not row["unresolved"],
                  "backup_invalid")
            (target, mark), = row["marks"].items()
            check(target not in seen and row["at"] == mark["at"] and mark["kind"] != "exact"
                  and row["id"] == digest(["summary", target, mark]), "backup_invalid")
            seen.add(target)
        return len(state["rows"])
    now = datetime.now(UTC)
    view = snapshot(store, now)
    latest = {}
    if state["enabled"]:
        for row in heat.visible(view, state["rows"], now):
            for target, mark in row["marks"].items():
                if mark["kind"] not in {"used", "mention", "wrong", "associate", "open"}:
                    continue
                if target not in latest or latest[target]["at"] < mark["at"]:
                    latest[target] = dict(id=digest(["summary", target, mark]), at=mark["at"],
                                          parts=row["parts"], query=None, result="direct",
                                          marks={target: mark}, unresolved=False)
    state = dict(enabled=state["enabled"], epoch=uuid4().hex,
                 rows=sorted(latest.values(), key=lambda row: row["at"])[-heat.CAPACITY:])
    heat_actions.validate(state)
    data.write(state, head=log.head, expected=prior)
    return len(state["rows"])
