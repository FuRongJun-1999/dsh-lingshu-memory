"""在已签发的独立账户里核对和重建检索派生值。禁止从损坏的原件猜测历史。"""

from hashlib import sha256

from ..kernel.ledger import digest, loads
from ..kernel.model import check
from . import record_terms
from .record_store import folded, has_state, transaction


def _source(row):
    """功能名：核对受管记录与来源。适用条件：账户内一件完整记录。
    子功能：原件摘要、来源批次和身份必须一致。不适用条件：从展示文本重造原始字节。
    """
    ident = loads(row["identity"])
    check(
        ident["id"] == row["id"]
        and ident["scope"] == row["scope"]
        and ident.get("run") == row["run"],
        "identity",
    )
    if ident["origin"] == "legacy":
        check(
            type(row["original"]) is bytes
            and row["run"] is not None
            and sha256(row["original"]).hexdigest() == ident["source"]
            and row["plan"] is not None
            and digest(loads(row["plan"])) == row["run"],
            "source",
        )
    else:
        check(
            ident["origin"] == "recorded"
            and row["original"] is None
            and row["run"] is None,
            "origin",
        )
    return ident


def _revision(row, ident, previous):
    """功能名：核对连续版本。适用条件：按序遍历同一条记录。
    子功能：比对版本、前驱、初始动作和审阅资格，仅从已核对正文计算派生值。
    不适用条件：以现有检索值覆盖历史。
    """
    event = loads(row["entry"])
    check(
        event["previous"] == previous and digest([ident, event]) == row["version"],
        "integrity",
    )
    first = "import" if ident["origin"] == "legacy" else "add"
    action = event["action"]
    check(
        action == first
        if previous is None
        else action in ("edit", "verify", "reopen", "withdraw"),
        "history",
    )
    state = {"verify": "verified", "withdraw": "withdrawn"}.get(action, "unverified")
    check(
        event["status"] == state
        and (event["review"] is not None) == (action == "verify"),
        "review",
    )
    return folded(event["title"], event["content"]), state


def maintain(account, *, rebuild=False):
    """功能名：检查或重建受管索引。适用条件：持有人单独授予账户级维护权。
    子功能：从完整版本链修复搜索文本、状态列、末端与候选目录，统一提交，只报告计数与状态。
    不适用条件：改写原件、授权、回执和撤回，或从残缺历史中强制生成可读记录。
    """
    check(type(rebuild) is bool, "mode")
    with transaction(account.home, account.actor, writing=rebuild) as (db, policy):
        check(account.actor.session in policy.maintainers, "maintenance")
        check(
            db.execute("PRAGMA foreign_key_check").fetchone() is None
            and db.execute("PRAGMA quick_check").fetchone()[0] == "ok",
            "integrity",
        )
        terms = record_terms.coverage(db)
        had_column = has_state(db)
        had_index = any(
            x[1] == "by_state" for x in db.execute("PRAGMA index_list(revisions)")
        )
        if rebuild and not had_column:
            db.execute("ALTER TABLE revisions ADD COLUMN state TEXT")
        state = "state" if had_column else "NULL"
        records = versions = stale_rows = stale_heads = 0
        docs = db.execute(
            "SELECT r.*,i.plan FROM records r LEFT JOIN imports i ON i.ticket=r.run ORDER BY r.id"
        )
        for doc in docs:
            records += 1
            ident = _source(doc)
            check(ident["account"] == account.actor.account, "account")
            previous = None
            known = False
            closed = False
            cursor = db.execute(
                "SELECT seq,version,entry,folded,"
                + state
                + " AS cached FROM revisions WHERE id=? ORDER BY seq",
                (doc["id"],),
            )
            for row in cursor:
                check(not closed, "closed")
                text, status = _revision(row, ident, previous)
                closed = status == "withdrawn"
                versions += 1
                previous = row["version"]
                known |= doc["latest"] == previous
                if (row["folded"], row["cached"]) != (text, status):
                    stale_rows += 1
                    if rebuild:
                        db.execute(
                            "UPDATE revisions SET folded=?,state=? WHERE seq=?",
                            (text, status, row["seq"]),
                        )
            check(previous is not None and known, "missing_head")
            if previous != doc["latest"]:
                stale_heads += 1
                if rebuild:
                    db.execute(
                        "UPDATE records SET latest=? WHERE id=?", (previous, doc["id"])
                    )
        if rebuild:
            db.execute(
                "CREATE INDEX IF NOT EXISTS by_state ON revisions(state,seq DESC)"
            )
            db.execute("REINDEX by_state")
            record_terms.rebuild(db)
        clean = (
            had_column
            and had_index
            and not (stale_rows or stale_heads)
            and terms in ("ready", "unavailable")
        )
        return dict(
            status="REBUILT" if rebuild else "OK" if clean else "REBUILD_REQUIRED",
            records=records,
            revisions=versions,
            stale_rows=stale_rows,
            stale_heads=stale_heads,
            missing_column=not had_column,
            missing_index=not had_index,
            terms_before=terms,
        )
