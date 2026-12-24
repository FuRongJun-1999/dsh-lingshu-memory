"""只给获准迁入的旧原件建立派生目录。索引可重建，绝不提供正文或授予资格。"""

from ..kernel import legacy_cues
from ..kernel.ledger import canonical, digest, loads
from ..kernel.model import Rejected, check
from . import record_buckets


# 旧客户端也会写 records，但不认识目录。新旧客户端共用的事务让未编目的编号留下；
# 对目录的插入、更新、删除也会使它失效。只有同笔重建完一项才清除此项。
_WATCH = {
    "queue_legacy_import": ("INSERT", "records", "WHEN NEW.run IS NOT NULL"),
    **{
        f"queue_legacy_{part}_{action.lower()}": (action, f"legacy_{part}_v1", "")
        for part in ("terms", "cues")
        for action in ("INSERT", "UPDATE", "DELETE")
    },
}
_SCHEMA = {
    "legacy_cues_v1": (
        "CREATE TABLE legacy_cues_v1("
        "id TEXT PRIMARY KEY REFERENCES records(id), catalog TEXT NOT NULL, "
        "weight REAL NOT NULL, stamp TEXT NOT NULL)"
    ),
    "legacy_terms_v1": (
        "CREATE TABLE legacy_terms_v1("
        "id TEXT NOT NULL REFERENCES legacy_cues_v1(id), scope TEXT NOT NULL, "
        "prefix TEXT NOT NULL, term TEXT NOT NULL, direct INTEGER NOT NULL, PRIMARY KEY(id,term)) WITHOUT ROWID"
    ),
    "legacy_pending_v1": "CREATE TABLE legacy_pending_v1(id TEXT PRIMARY KEY) WITHOUT ROWID",
    "by_legacy_term": "CREATE INDEX by_legacy_term ON legacy_terms_v1(scope,prefix,term,direct)",
    "by_legacy_weight": "CREATE INDEX by_legacy_weight ON legacy_cues_v1(id,weight)",
    "by_legacy_head": "CREATE INDEX by_legacy_head ON records(id,scope,run,latest) WHERE run IS NOT NULL",
}
for _name, (_action, _table, _when) in _WATCH.items():
    _row = "NEW" if _action == "INSERT" else "OLD"
    _SCHEMA[_name] = (
        f"CREATE TRIGGER {_name} AFTER {_action} ON {_table} {_when} "
        f"BEGIN INSERT OR IGNORE INTO legacy_pending_v1 VALUES({_row}.id); END"
    )


def _schema(db):
    """功能名：读取旧词目录定义。适用条件：当前事务。
    子功能：只检查内部表、范围索引和增量登记规则。不适用条件：接受同名替代或执行库中提供的 SQL。
    """
    marks = ",".join("?" for _ in _SCHEMA)
    return dict(
        db.execute(
            f"SELECT name,sql FROM sqlite_master WHERE name IN ({marks})",
            tuple(_SCHEMA),
        )
    )


def installed(db):
    """功能名：辨认旧词目录的结构。适用条件：已打开受管库。
    子功能：与编目时的定义逐项对照。不适用条件：由结构推定每行内容正确。
    """
    return _schema(db) == _SCHEMA


def ready(db):
    """功能名：快速检查目录是否跟上旧件。适用条件：同一次受管事务。
    子功能：遇到早期客户端漏编、缺表或目录变动时退回显式字面检索。不适用条件：检查原件或替代整户维护。
    """
    return (
        installed(db)
        and db.execute("SELECT 1 FROM legacy_pending_v1 LIMIT 1").fetchone() is None
    )


def install(db):
    """功能名：初始化可重建的旧词检索表。适用条件：建库或整户重建。
    子功能：分开每条记录的条件和按范围分桶的词项索引。不适用条件：改写原件或在只读查询中升级。
    """
    actual = _schema(db)
    for name, sql in _SCHEMA.items():
        if actual.get(name) == sql:
            continue
        if name in actual:
            check(name in _WATCH or name.startswith("by_legacy_"), "integrity")
            kind = "TRIGGER" if name in _WATCH else "INDEX"
            db.execute(f"DROP {kind} {name}")
        db.execute(sql)


def reset(db):
    """功能名：为整户重建清空旧词投影。适用条件：已持整户维护权并在写事务内。
    子功能：只清除可重建表和待编编号，失败随整笔事务还原。不适用条件：在普通查询或单批迁入时清空。
    """
    install(db)
    db.execute("DELETE FROM legacy_terms_v1")
    db.execute("DELETE FROM legacy_cues_v1")
    db.execute("DELETE FROM legacy_pending_v1")


def _rows(identity, raw):
    """功能名：由旧件生成可核对的目录行。适用条件：原件摘要一致。
    子功能：词项去重，权重和目录与源摘要、记录及范围绑定。不适用条件：把来源标志作为事实。
    """
    cues = legacy_cues.project(raw)
    catalog = canonical(cues)
    weight = float(cues["importance"] or 0)
    key, scope = identity["id"], identity["scope"]
    stamp = digest([key, scope, identity["source"], catalog, weight])
    return (key, catalog, weight, stamp), [
        (key, scope, term[:2], term, int(term in cues["terms"]))
        for term in sorted([*cues["terms"], *cues["related"]])
    ]


def store(db, identity, raw, *, rebuild=False):
    """功能名：追加或重建一件旧词索引。适用条件：迁入或已核验完整历史的维护事务。
    子功能：同一事务更新目录和词表，旧库未升级时保持原有读取能力。不适用条件：审批、再分配或写用户原话。
    """
    if not rebuild and not installed(db):
        return
    row, terms = _rows(identity, raw)
    db.execute("INSERT INTO legacy_cues_v1 VALUES(?,?,?,?)", row)
    db.executemany("INSERT INTO legacy_terms_v1 VALUES(?,?,?,?,?)", terms)
    db.execute("DELETE FROM legacy_pending_v1 WHERE id=?", (identity["id"],))


def aligned(db, identity, raw):
    """功能名：对照原件核对目录。适用条件：具有整户维护权。
    子功能：逐条比对内容、权重、索引前缀和范围。不适用条件：通过派生目录修复旧件。
    """
    row, terms = _rows(identity, raw)
    key = (identity["id"],)
    found = db.execute("SELECT * FROM legacy_cues_v1 WHERE id=?", key).fetchone()
    postings = db.execute("SELECT * FROM legacy_terms_v1 WHERE id=? ORDER BY term", key)
    return (
        found is not None
        and tuple(found) == row
        and list(map(tuple, postings)) == terms
    )


def lookup(db, identity):
    """功能名：检查授权候选的目录。适用条件：仍沿用原旧件的版本。
    子功能：复核范围、旧件摘要、词表及排序权重的绑定。不适用条件：跳过交付前的原始字节复算。
    """
    key, scope = identity["id"], identity["scope"]
    row = db.execute(
        "SELECT catalog,weight,stamp FROM legacy_cues_v1 WHERE id=?", (key,)
    ).fetchone()
    check(row is not None, "integrity")
    catalog, weight, stamp = row
    check(
        stamp == digest([key, scope, identity["source"], catalog, weight]), "integrity"
    )
    try:
        return loads(catalog)
    except Rejected as exc:
        raise Rejected("integrity") from exc


def _words(scopes, query, automatic):
    """功能名：挑选词表的查法。适用条件：非空规范问句与已绑定范围。
    子功能：主动只查明示整词，短问枚举完整片段走等值索引，长问才按前缀收窄再核对。
    不适用条件：按未授权范围查词，或把片段相同当作交付依据。
    """
    areas = ",".join("?" for _ in scopes)
    source = "legacy_terms_v1 AS l INDEXED BY by_legacy_term "
    if automatic or len(query) == 1:
        return (
            source
            + f"WHERE l.scope IN ({areas}) AND l.prefix=? AND l.term=? AND l.direct=1 ",
            [*scopes, query[:2], query],
        )
    if len(query) <= 16:
        # 最多 120 个不重复片段。用完整键定位，避免翻遍同一编号前缀下的所有原件。
        words = sorted(
            {
                query[i:j]
                for i in range(len(query) - 1)
                for j in range(i + 2, len(query) + 1)
            }
        )
        rows = ",".join("(?,?)" for _ in words)
        return (
            f"(VALUES {rows}) AS w CROSS JOIN "
            + source
            + f"WHERE l.scope IN ({areas}) AND l.prefix=w.column1 AND l.term=w.column2 ",
            [*(part for word in words for part in (word[:2], word)), *scopes],
        )
    prefixes = sorted({query[i : i + 2] for i in range(len(query) - 1)})
    marks = ",".join("?" for _ in prefixes)
    return (
        source
        + f"WHERE l.scope IN ({areas}) AND l.prefix IN ({marks}) AND instr(?,l.term)>0 ",
        [*scopes, *prefixes, query],
    )


def candidates(
    db,
    scopes,
    query,
    needle,
    visible,
    verification,
    automatic,
    part,
    filters,
    *,
    recent=None,
):
    """功能名：按旧词补充原文字面未命中的候选。适用条件：当前事务的受管范围和明确问句。
    子功能：先核对索引中的状态与范围，按相关性或修订顺序排候选序号，需要时才取完整投影。
    不适用条件：提前截断、替代上层资格与条件核验、读其他工作区或交付正文。
    """
    state = recent or verification
    if (
        state
        and db.execute("SELECT 1 FROM revisions WHERE state IS NULL LIMIT 1").fetchone()
    ):
        state = None
    if (
        state
        and db.execute(
            "SELECT 1 FROM revisions WHERE state=? LIMIT 1", (state,)
        ).fetchone()
        is None
    ):
        return
    source, args = _words(scopes, query, automatic)
    criteria = ["instr(e.folded,?)=0", visible]
    args.append(needle)
    if state:
        criteria.append("e.state=?")
        args.append(state)
    if (part or filters.active) and record_buckets.ready(db):
        conditions, params = record_buckets.predicates(scopes, part, filters)
        criteria.extend(conditions)
        args.extend(params)
    pairs = {
        query[i : i + 2] for i in range(len(query) - 1) if query[i : i + 2].isalnum()
    }

    def coverage(folded):
        """功能名：检查命中目录词之外的原文重合。适用条件：已在范围内按完整旧词找到候选。
        子功能：按不重复的相邻双字计数，整问命中另排在前。不适用条件：用正文重合推定核准或身份。
        """
        return sum(pair in folded for pair in pairs)

    if recent is None:
        db.create_function("legacy_overlap", 1, coverage, deterministic=True)
        suffix = (
            " ORDER BY t.direct DESC,t.exact DESC,(e.state='verified') DESC, "
            "CASE WHEN t.exact=1 THEN 0 ELSE legacy_overlap(e.folded) END DESC, "
            "t.matches DESC,c.weight DESC,e.seq DESC"
        )
    else:
        suffix = " AND t.direct=1 AND t.exact=0 ORDER BY e.seq DESC"
    ranked = db.execute(
        "SELECT e.seq FROM (SELECT l.id,l.scope,max(l.direct) AS direct, max(l.direct AND l.term=?) AS exact, "
        "sum(l.direct) AS matches FROM " + source + "GROUP BY l.id,l.scope) t "
        "CROSS JOIN records r INDEXED BY by_legacy_head ON r.run IS NOT NULL AND r.id=t.id AND r.scope=t.scope "
        "CROSS JOIN legacy_cues_v1 c INDEXED BY by_legacy_weight ON c.id=r.id "
        "CROSS JOIN revisions e ON e.version=r.latest AND e.id=r.id "
        "WHERE " + " AND ".join(criteria) + suffix,
        (query, *args),
    )
    try:
        for (seq,) in ranked:
            yield db.execute(
                "SELECT r.id,r.scope,r.identity,r.run,e.entry,e.version,e.folded,e.seq "
                "FROM revisions e JOIN records r ON r.id=e.id WHERE e.seq=?",
                (seq,),
            ).fetchone()
    finally:
        ranked.close()
