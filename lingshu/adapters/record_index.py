"""核对受管目录的版本、状态和重建边界。不得从索引猜测原件和撤回状态。"""

from hashlib import sha256

from ..kernel.ledger import canonical, digest, loads
from ..kernel.model import check
from ..kernel.records import retention_of
from . import record_buckets, record_cues, record_documents, record_terms
from .record_store import FORMAT, folded, has_state, identity_of, transaction


def _source(db, row):
    """功能名：核对受管记录与来源。
    适用条件：账户内一件完整记录。
    子功能：原件摘要、来源批次和身份必须一致。
    不适用条件：从展示文本重造原始字节。
    """
    ident = identity_of(row)
    raw = None
    if ident["origin"] == "legacy":
        check(
            row["run"] is not None
            and row["plan"] is not None
            and digest(loads(row["plan"])) == row["run"],
            "source",
        )
        raw = record_documents.source(db, ident, row["original"])
    else:
        check(
            ident["origin"] == "recorded"
            and row["original"] is None
            and row["run"] is None,
            "origin",
        )
    return ident, raw


def _revision(db, row, ident, previous, pointer):
    """功能名：核对连续版本。
    适用条件：按序遍历同一条记录。
    子功能：复算完整版本、前驱、动作和核验状态，审阅与重开必须沿用对应原件。
    不适用条件：以检索列替代缺失原文，或根据历史标签授予新资格。
    """
    stored = record_documents.decode_entry(row["entry"])
    if db.markdown:
        expected = stored.pop("projection", None)
        event = record_documents.resolve(db.reads, ident, stored)
        if event["action"] in ("verify", "reopen"):
            check(stored["content"] == pointer, "history")
        pointer = stored["content"]
    else:
        event = stored
    check(
        event["previous"] == previous and digest([ident, event]) == row["version"],
        "integrity",
    )
    first = "import" if ident["origin"] == "legacy" else "add"
    action = event["action"]
    if retention_of(ident) == "immutable":
        check(db.guarded and action != "edit", "integrity")
    check(
        action == first
        if previous is None
        else action in ("edit", "verify", "reopen", "withdraw"),
        "history",
    )
    state = {"verify": "verified", "withdraw": "withdrawn"}.get(action, "unverified")
    check(
        event["status"] == state
        and (event["review"] is not None) == (action == "verify")
        and (action != "verify" or event["review"]["reviewed_version"] == previous),
        "review",
    )
    text = folded(event["title"], event["content"])
    if db.markdown:
        check(expected == digest([ident, stored, row["version"], text]), "integrity")
    return event, text, pointer


def _inspect(db, account, *, rebuild=False, converting=False):
    """功能名：在同一次锁内扫描版本。
    适用条件：已核对整户维护权。
    子功能：逐记录重放，可修复派生列，或将旧版内联内容分离到独立原件并验证。
    不适用条件：自选权限、丢弃暂存和已撤回记忆，或跳过坏行继续迁移。
    """
    check(
        db.execute("PRAGMA foreign_key_check").fetchone() is None
        and db.execute("PRAGMA quick_check").fetchone()[0] == "ok",
        "integrity",
    )
    terms = record_terms.coverage(db)
    had_routes = record_buckets.present(db)
    routes_ready = had_routes and record_buckets.ready(db)
    route_columns = ("," + ",".join(record_buckets.COLUMNS)) if had_routes else ""
    stale_routes = 0
    had_cues = record_cues.ready(db)
    stale_cues = legacy_count = 0
    if rebuild:
        record_buckets.install(db)
        record_cues.install(db)
        db.execute("DELETE FROM legacy_terms_v1")
        db.execute("DELETE FROM legacy_cues_v1")
    had_column = has_state(db)
    had_index = any(
        x[1] == "by_state" for x in db.execute("PRAGMA index_list(revisions)")
    )
    if rebuild and not had_column:
        db.execute("ALTER TABLE revisions ADD COLUMN state TEXT")
    state = "state" if had_column else "NULL"
    records = versions = stale_rows = stale_heads = documents = 0
    docs = db.execute(
        "SELECT r.*,i.plan FROM records r LEFT JOIN imports i ON i.ticket=r.run ORDER BY r.id"
    )
    for doc in docs:
        records += 1
        ident, raw = _source(db, doc)
        if raw is not None:
            legacy_count += 1
            if rebuild:
                record_cues.store(db, ident, raw, rebuild=True)
            elif not had_cues or not record_cues.aligned(db, ident, raw):
                stale_cues += 1
        check(ident["account"] == account.actor.account, "account")
        previous = pointer = None
        known = closed = False
        cursor = db.execute(
            "SELECT seq,version,entry,folded,"
            + state
            + " AS cached"
            + route_columns
            + " FROM revisions WHERE id=? ORDER BY seq",
            (doc["id"],),
        )
        for row in cursor:
            check(not closed, "closed")
            event, text, pointer = _revision(db, row, ident, previous, pointer)
            status = event["status"]
            closed = status == "withdrawn"
            versions += 1
            documents += event["action"] in ("add", "edit", "import")
            previous = row["version"]
            known |= doc["latest"] == previous
            stale = (row["folded"], row["cached"]) != (text, status)
            stale_rows += stale
            if converting:
                encoded, pointer = record_documents.encode(
                    db.pending,
                    ident,
                    event,
                    previous,
                    text,
                    previous=pointer,
                    raw=doc["original"] if event["action"] == "import" else None,
                )
                db.execute(
                    "UPDATE revisions SET entry=? WHERE seq=?", (encoded, row["seq"])
                )
            address = record_buckets.values(ident, event)
            aligned = (
                had_routes and tuple(row[k] for k in record_buckets.COLUMNS) == address
            )
            stale_routes += not aligned
            if rebuild and (not aligned or converting):
                record_buckets.update(db, row["seq"], address)
            if rebuild and stale:
                db.execute(
                    "UPDATE revisions SET folded=?,state=? WHERE seq=?",
                    (text, status, row["seq"]),
                )
        check(previous is not None and known, "missing_head")
        if converting and doc["original"] is not None:
            db.execute("UPDATE records SET original=NULL WHERE id=?", (doc["id"],))
        if previous != doc["latest"]:
            stale_heads += 1
            if rebuild:
                db.execute(
                    "UPDATE records SET latest=? WHERE id=?", (previous, doc["id"])
                )
    if converting:
        db.pending.flush()
        db.execute("UPDATE vault SET format=?", (FORMAT,))
        db.markdown = True
    if rebuild:
        db.execute("CREATE INDEX IF NOT EXISTS by_state ON revisions(state,seq DESC)")
        db.execute("REINDEX by_state")
        record_terms.rebuild(db)
        check(record_buckets.ready(db), "integrity")
    if had_cues and not rebuild:
        found = db.execute("SELECT count(*) FROM legacy_cues_v1").fetchone()[0]
        stale_cues = max(stale_cues, abs(found - legacy_count))
    clean = (
        not stale_cues
        and had_column
        and had_index
        and not (stale_rows or stale_heads)
        and (not had_routes or (routes_ready and not stale_routes))
        and terms in ("ready", "unavailable")
    )
    return dict(
        status="REBUILT" if rebuild else "OK" if clean else "REBUILD_REQUIRED",
        records=records,
        revisions=versions,
        documents=documents,
        stale_rows=stale_rows,
        stale_heads=stale_heads,
        missing_column=not had_column,
        missing_index=not had_index,
        terms_before=terms,
        buckets_before=(
            "missing"
            if not had_routes
            else "ready"
            if routes_ready and not stale_routes
            else "stale"
        ),
        stale_buckets=stale_routes,
        legacy_index="rebuilt"
        if rebuild
        else "missing"
        if not had_cues
        else "stale"
        if stale_cues
        else "ready",
    )


def maintain(account, *, rebuild=False):
    """功能名：检查或重建受管索引。
    适用条件：持有人单独授予账户级维护权。
    子功能：从完整版本链修复检索文本、状态列、末端与候选目录，统一提交。
    不适用条件：改写原件、授权、回执和撤回，或从残缺历史中强制生成可读记录。
    """
    check(type(rebuild) is bool, "mode")
    with transaction(account.home, account.actor, writing=rebuild) as (db, policy):
        check(account.actor.session in policy.maintainers, "maintenance")
        return _inspect(db, account, rebuild=rebuild)


def _fingerprint(db, actor):
    """功能名：冻结迁移前后的业务状态。
    适用条件：已按顺序核对所有版号和原始字节。
    子功能：绑定账户与授权、顺序、当前版、所有回执、迁入发布及批次。每个版号已包含归属和完整内容。
    不适用条件：代替源数据验证、证明作者身份或公开明文。
    """
    stamp = sha256(canonical(["markdown/1", actor.account, actor.stamp]).encode())
    counts = {}
    for name, query in (
        ("heads", "SELECT id,latest FROM records ORDER BY id"),
        ("versions", "SELECT seq,version FROM revisions ORDER BY seq"),
        (
            "receipts",
            "SELECT request,fingerprint,version FROM receipts ORDER BY request",
        ),
        ("imports", "SELECT ticket,state,plan,finished FROM imports ORDER BY ticket"),
        ("batches", "SELECT ticket,number,receipt FROM batches ORDER BY ticket,number"),
    ):
        n = 0
        for row in db.execute(query):
            stamp.update(canonical([name, *row]).encode())
            n += 1
        counts[name] = n
    return stamp.hexdigest(), counts


def migrate(account, mode, expected=None):
    """功能名：将独立工作副本升级为 Markdown 受管库。
    适用条件：同一授权版的整户维护者。
    子功能：预演、按摘要提交、重建目录、逐件复验。中断后可用同一摘要继续，只复用逐字匹配的原件。
    不适用条件：自动迁入旧影子库、开放新读者、恢复已撤回内容或自动切换现役宿主。
    """
    check(
        mode in ("plan", "apply", "verify", "index")
        and (mode == "plan") == (expected is None),
        "mode",
    )
    with transaction(
        account.home, account.actor, writing=mode in ("apply", "index"), upgrading=True
    ) as (db, _):
        before = _inspect(db, account)
        check(not before["stale_heads"], "missing_head")
        stamp, counts = _fingerprint(db, account.actor)
        check(counts["versions"] == before["revisions"], "integrity")
        check(mode == "plan" or stamp == expected, "stale_snapshot")
        written = 0
        if mode == "index":
            check(db.markdown, "markdown_upgrade_required")
            _inspect(db, account, rebuild=True)
            before = _inspect(db, account)
            check(_fingerprint(db, account.actor) == (stamp, counts), "mismatch")
        if mode == "apply" and not db.markdown:
            _inspect(db, account, rebuild=True, converting=True)
            written = before["documents"]
            before = _inspect(db, account)
            check(_fingerprint(db, account.actor) == (stamp, counts), "mismatch")
        if mode != "plan":
            check(db.markdown and before["status"] == "OK", "incomplete")
        return dict(
            status="PLANNED" if mode == "plan" else "MATCHED",
            markdown=db.markdown,
            ticket=stamp,
            written=written,
            legacy_index=before["legacy_index"],
            records=before["records"],
            revisions=before["revisions"],
            documents=before["documents"],
            receipts=counts["receipts"],
            imports=counts["imports"],
            batches=counts["batches"],
        )
