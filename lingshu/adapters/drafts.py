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
    rows = []
    prior = None
    for seq, at, value, before, payload in db.execute(
        "SELECT seq,at,stamp,previous,payload FROM draft_edits WHERE request=? ORDER BY seq",
        (rid,),
    ):
        data = loads(payload)
        check(
            seq == len(rows) + 1
            and before == prior == data.get("_previous")
            and value == digest([rid, data]),
            "integrity",
        )
        row = dict(number=seq, version=value, at=at)
        if include:
            row["data"] = public(data)
        rows.append(row)
        prior = value
    check(not rows or prior == stamp, "integrity")
    return rows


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
    check(row and row[4] == "pending", "not_pending")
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
                "area",
                "kind",
                "changes",
            ),
            "draft_fields",
        )
        if value is None:
            new.pop(k, None)
        else:
            new[k] = value
    check(new != public(draft), "draft_unchanged")
    return action, area, draft, new, created


def save(db, rid, original, stamp, created, updated, when):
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
