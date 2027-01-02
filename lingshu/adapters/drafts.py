"""原聊天的普通申请修订。独立于正式记录，保留提交顺序与所见版本。"""

from __future__ import annotations

from ..kernel.model import check, key
from ..kernel.ledger import canonical, digest, loads

_TABLE = (
    "CREATE TABLE IF NOT EXISTS draft_edits ("
    "request TEXT NOT NULL, seq INTEGER NOT NULL, at TEXT NOT NULL,"
    "stamp TEXT NOT NULL, previous TEXT, payload TEXT NOT NULL, "
    "PRIMARY KEY(request,seq),UNIQUE(request,stamp))"
)


_LINKS = (
    "CREATE TABLE IF NOT EXISTS draft_links (old TEXT PRIMARY KEY, current TEXT NOT NULL, "
    "last INTEGER NOT NULL, stamp TEXT NOT NULL, sid TEXT NOT NULL, job TEXT NOT NULL, area TEXT NOT NULL, "
    "UNIQUE(current,last))"
)


def _linked(db):
    """功能名：兼容没有范围变更记录的旧实例。适用条件：实例事务内。
    子功能：只读检查目录。不适用条件：不在查询时建表或更改旧资料。
    """
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='draft_links'").fetchone()


def current(db, rid, who=None):
    """功能名：由原回执核对当前申请号。适用条件：同一聊天查询或已确认的本机历史页面。
    子功能：按原始归属及旧编号的范围校验，只有查询与幂等重放沿用新回执。不适用条件：旧号不能批准或取消新版本。
    """
    if not _linked(db):
        return rid
    row = db.execute("SELECT current,sid,job,area FROM draft_links WHERE old=?", (rid,)).fetchone()
    if not row or who and row[1:3] != (who.sid, who.job):
        return rid
    dest, sid, job, area = row
    nonce = rid.partition(".")[2].partition(".")[0]
    check(rid == "ai."+nonce+"."+digest([nonce, sid, job, area])[:32]
          and db.execute("SELECT 1 FROM requests WHERE id=? AND sid=? AND job=?", (dest,sid,job)).fetchone(), "integrity")
    return dest


def moved(db, rid):
    """功能名：查是否更正过范围。适用条件：已核对当前申请的归属。
    子功能：只返回是否有原范围。不适用条件：不暴露历史内容。
    """
    return bool(_linked(db) and db.execute("SELECT 1 FROM draft_links WHERE current=?", (rid,)).fetchone())


def terminal(row, allowed=("pending",)):
    """功能名：在原聊天内报告申请的真实结果。适用条件：已按申请号、会话和工作核对后的状态。
    子功能：维持 not_pending 拒绝码，给同一聊天附带可读结果。不适用条件：不暴露其他聊天的申请是否存在。
    """
    from ..kernel.model import Rejected
    if row and row[0] in allowed:
        return
    error = Rejected("not_pending")
    if row and row[0] in ("saved","cancelled","rejected","publishing"):
        error.draft_state = row[0]
    raise error


def public(data):
    """功能名：去除内部依赖信息。适用条件：原聊天或持有人检查申请。
    子功能：保留提交时可见的全部字段。不适用条件：不交付其他申请或内部校验值。
    """
    return {k: v for k, v in data.items() if not k.startswith("_")}


def history(db, rid, stamp, *, include=False):
    """功能名：读取单项修改记录。适用条件：已核验归属及请求状态。
    子功能：逐项核对连续版本，保留修订顺序和时间，终态可只读摘要。不适用条件：不按工作名查询其他聊天的草稿。
    """
    if not db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='draft_edits'"
    ).fetchone():
        return []
    moved = list(db.execute("SELECT old,last,stamp FROM draft_links WHERE current=? ORDER BY last",
                            (rid,))) if _linked(db) else []
    rows = []
    prior = None
    address = 0
    for seq, at, value, before, payload in db.execute(
        "SELECT seq,at,stamp,previous,payload FROM draft_edits WHERE request=? ORDER BY seq",
        (rid,),
    ):
        data = loads(payload)
        source = moved[address][0] if address < len(moved) else rid
        if address < len(moved) and seq == moved[address][1]:
            check(moved[address][2] == value, "integrity")
            address += 1
        check(
            seq == len(rows) + 1
            and before == prior == data.get("_previous")
            and value == digest([source, data]),
            "integrity",
        )
        row = dict(number=seq, version=value, at=at)
        if include:
            row["data"] = public(data)
            if moved:
                row["request"] = source
        rows.append(row)
        prior = value
    check(address == len(moved) and (not rows or prior == stamp), "integrity")
    return rows


def _has(db, name):
    """功能名：识别旧实例已有的申请历史。适用条件：在本实例目录事务内。
    子功能：无修改记录时保持只读。不适用条件：不在旧实例上补造历史。
    """
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone())


def edited(db):
    """功能名：列出可展开的申请历史编号。适用条件：持有人打开工作台。
    子功能：只查已保存的申请。不适用条件：不附带草稿内容。
    """
    return {row[0] for table in ("draft_edits","draft_approvals") if _has(db,table)
            for row in db.execute(f"SELECT DISTINCT request FROM {table} "
                                  "JOIN requests ON id=request WHERE state='saved'")}


def approving(db, rid, stamp, raw, edits, when):
    """功能名：保留人类批准时的修订。适用条件：草稿、所见版本与操作已经核对。
    子功能：复用已有版本，没有历史时留初稿，单独保留改动字段。不适用条件：未成功保存的修订不交付。
    """
    db.execute("CREATE TABLE IF NOT EXISTS draft_approvals (request TEXT PRIMARY KEY, "
               "first TEXT, at TEXT NOT NULL, delta TEXT NOT NULL, version TEXT NOT NULL)")
    at = when.isoformat()
    version = digest([rid,stamp,at,edits])
    db.execute("INSERT INTO draft_approvals VALUES(?,?,?,?,?)",
               (rid,None if "_previous" in loads(raw) else raw,at,canonical(edits),version))


def interrupted(db, rid):
    """功能名：撤销未发布的人类修改意图。适用条件：实例重开且账本证实没有落盘。
    子功能：原申请及其版本不变。不适用条件：不移除已经保存的版本。
    """
    if _has(db,"draft_approvals"):
        db.execute("DELETE FROM draft_approvals WHERE request=?", (rid,))


def _approved(db, rid, stamp, created, versions):
    """功能名：还原批准前后所有版本。适用条件：本机持有人检查已保存的申请。
    子功能：核对原始申请、修改字段和版本关联，只展示实际提交的修订。不适用条件：不用于助手查询回执。
    """
    if not _has(db, "draft_approvals"):
        return
    row=db.execute("SELECT first,at,delta,version FROM draft_approvals a JOIN requests r ON a.request=r.id "
                   "WHERE a.request=? AND r.actor='edited' AND r.state='saved'",(rid,)).fetchone()
    if row:
        first,at,delta,version=row
        changes=loads(delta)
        check(version==digest([rid,stamp,at,changes]) and bool(versions)==(first is None), "integrity")
        if not versions:
            original=loads(first)
            check(digest([rid,original])==stamp and "_previous" not in original, "integrity")
            versions.append(dict(number=1, version=stamp, at=created, data=public(original)))
        versions.append(dict(number=len(versions)+1, version=version, at=at, actor="edited",
                             data={**versions[-1]["data"], **changes}))


def inspect(db, rid, *, include=False, holder=False):
    """功能名：检查当前草稿和历史。适用条件：调用方已按聊天、工作和编号核对申请。
    子功能：默认只读修订版本。原聊天只在待批时可见自己写的内容，已处理的正文仅供持有人本机审阅。
    不适用条件：不把已拒绝、取消或撤回的内容当作记忆交付。
    """
    row = db.execute(
        "SELECT draft,stamp,state,created FROM requests WHERE id=?", (rid,)
    ).fetchone()
    check(row, "not_pending")
    raw, stamp, state, at = row
    reveal = holder or include and state == "pending"
    versions = history(db, rid, stamp, include=reveal)
    if holder and state=="saved":
        _approved(db,rid,stamp,at,versions)
    result = dict(version=stamp, history=versions, editable=state == "pending")
    if state == "pending":
        data = loads(raw)
        check(
            digest([rid, data]) == stamp and (not data.get("_previous") or versions),
            "integrity",
        )
        if reveal:
            result["draft"] = public(data)
        if not versions:
            first = dict(number=1, version=stamp, at=at)
            if reveal:
                first["data"] = result["draft"]
            versions.append(first)
    return result


def change(db, rid, who, params):
    """功能名：核对修改请求和当前草稿。适用条件：原会话、同一工作、单条未批准的普通申请。
    子功能：精确比对申请号和所见版本，只合并公开字段，允许清空选填值。不适用条件：不得更换申请人、审批状态、操作对象或改写人格。
    """
    check(
        set(params) == {"target", "operation", "version", "changes"}
        and key(rid)
        and key(params["version"])
        and type(params["changes"]) is dict
        and params["changes"],
        "draft_fields",
    )
    row = db.execute(
        "SELECT action,area,stamp,draft,state,created FROM requests WHERE id=? AND sid=? AND job=?",
        (rid, who.sid, who.job),
    ).fetchone()
    terminal(row[4:] if row else None)
    action, area, stamp, raw, state, created = row
    check(stamp == params["version"], "stale_snapshot")
    draft = loads(raw)
    check(digest([rid, draft]) == stamp, "integrity")
    new = public(draft)
    for k, value in params["changes"].items():
        check(
            type(k) is str
            and not k.startswith("_")
            and k
            not in (
                "target",
                "operation",
                "pending_only",
                "request_id",
                "conversation",
                "cross",
                "kind",
                "changes",
            ),
            "draft_fields",
        )
        if k == "area":
            check(action == "remember" and value in ("session","work","common")
                  and draft.get("part","diary") in ("diary","library","contacts","plan"), "draft_fields")
            # 提高共享范围只接受对本次更正明确说明的原因，经持有人查看后才可能生效。
            levels = ("session", "work", "common")
            if levels.index(value) > levels.index(area):
                check(params["changes"].get("reason"), "draft_fields")
        if value is None:
            new.pop(k, None)
        else:
            new[k] = value
    if (action == "remember" and new.get("content") != draft.get("content")
            and "participants" not in params["changes"]):
        # 改稿的主体和分工以新原件为准，不继承原稿中的人物标注。
        new.pop("participants", None)
    check(new != public(draft), "draft_unchanged")
    return action, area, draft, new, created


def save(db, rid, original, stamp, created, updated, when, *, destination=None):
    """功能名：原位修订申请。适用条件：新内容已走原写入路径复核，持有实例锁和数据库事务。
    子功能：首次修改补记初稿，每版都指向上一版，同一内容改回也不能复用旧批准。不适用条件：不发布到正式账本。
    """
    db.execute(_TABLE)
    previous = history(db, rid, stamp)
    if not previous:
        check("_previous" not in original, "integrity")
        db.execute(
            "INSERT INTO draft_edits VALUES(?,?,?,?,?,?)",
            (rid, 1, created, stamp, None, canonical(original)),
        )
    seq = max(1, len(previous)) + 1
    if destination:
        previous_id, rid = rid, destination
        db.execute(_LINKS)
        db.execute("UPDATE draft_links SET current=? WHERE current=?", (rid,previous_id))
        db.execute("INSERT INTO draft_links SELECT id,?,?,stamp,sid,job,area FROM requests "
                   "WHERE id=? AND stamp=? AND state='pending'",(rid,seq-1,previous_id,stamp))
        db.execute("UPDATE draft_edits SET request=? WHERE request=?", (rid,previous_id))
        check(db.execute("UPDATE requests SET id=?,area=? WHERE id=? AND stamp=? AND state='pending'",
                         (rid,updated["area"],previous_id,stamp)).rowcount == 1, "stale_snapshot")
    new = dict(updated, _previous=stamp)
    value = digest([rid, new])
    raw = canonical(new)
    check(
        db.execute(
            "UPDATE requests SET stamp=?,draft=? WHERE id=? AND stamp=? AND state='pending'",
            (value, raw, rid, stamp),
        ).rowcount
        == 1,
        "stale_snapshot",
    )
    db.execute(
        "INSERT INTO draft_edits VALUES(?,?,?,?,?,?)",
        (rid, seq, when.isoformat(), value, stamp, raw),
    )
    return value, seq
