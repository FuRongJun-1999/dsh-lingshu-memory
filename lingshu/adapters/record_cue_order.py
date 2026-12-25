"""高频旧词的候选排序。只能给出完整排序的前段，不能决定授权、证据或结果总量。"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing

from . import record_buckets, record_terms

# 页长最多 100，另给近期补位、换版及条件核验留少量位置。用完就接回完整排序。
_WINDOW = 128
_SAMPLE = 16 * _WINDOW
_MAX_KEYS = 16
_Term = tuple[str, str, str]
_SOURCE = "legacy_terms_v1 AS l INDEXED BY by_legacy_term "
_POINT = "WHERE l.scope=? AND l.prefix=? AND l.term=? AND l.direct=1 "


def fragments(query: str) -> list[str]:
    """功能名：生成短问句中可查的完整片段。适用条件：人工查证至少两个字符的问句。
    子功能：按字符截取所有长度不小于二的片段并去重。不适用条件：单字、长问或主动查找。
    """
    return sorted(
        {
            query[i:j]
            for i in range(len(query) - 1)
            for j in range(i + 2, len(query) + 1)
        }
    )


def dense(
    db: sqlite3.Connection,
    scopes: tuple[str, ...],
    query: str,
    automatic: bool,
    constrained: bool,
) -> list[_Term]:
    """功能名：定位高频明示词。适用条件：已有可见范围和旧词目录。
    子功能：查清所有匹配的范围和明示词。指定观测条件时提高分段门槛。
    不适用条件：长问、范围或命中键过多、仅命中弱联想时仍走完整排序。
    """
    # 至多 496 个片段。超过限制仍按原查询执行，不裁切词项。
    if len(query) > 32 or len(scopes) > _MAX_KEYS:
        return []
    keys = [query] if automatic or len(query) == 1 else fragments(query)
    words = ",".join("(?)" for _ in keys)
    areas = ",".join("(?)" for _ in scopes)
    matches = db.execute(
        f"SELECT a.column1,w.column1 FROM (VALUES {words}) w CROSS JOIN (VALUES {areas}) a "
        "WHERE EXISTS(SELECT 1 FROM "
        + _SOURCE
        + "WHERE l.scope=a.column1 AND l.prefix=substr(w.column1,1,2) AND l.term=w.column1 AND l.direct=1) LIMIT ?",
        (*keys, *scopes, _MAX_KEYS + 1),
    ).fetchall()
    if len(matches) > _MAX_KEYS:
        return []
    points = [(scope, word[:2], word) for scope, word in matches]
    # 有观测条件时首段可能整段被排除。能一次取样查完的小组直接完整排序。
    threshold = _SAMPLE if constrained else 2 * _WINDOW
    sql = "SELECT 1 FROM " + _SOURCE + _POINT + "LIMIT 1 OFFSET ?"
    if any(
        db.execute(sql, (*key, threshold - 1)).fetchone() for key in points
    ) and record_buckets.ready(db):
        return points
    return []


def rare_state(db: sqlite3.Connection, state: str | None) -> bool:
    """功能名：判断指定核准状态能否一次查完。适用条件：核准列完整，已指定状态。
    子功能：同一状态的全部修订不超过试排长度时直接从修订找词，旧版也计入探测数。
    不适用条件：用核准数量限制实际交付或推定某个版本可见。
    """
    return (
        state is not None
        and db.execute(
            "SELECT 1 FROM revisions WHERE state=? LIMIT 1 OFFSET ?", (state, _WINDOW)
        ).fetchone()
        is None
    )


def _recent(
    db: sqlite3.Connection, scopes: tuple[str, ...], query: str, state: str
) -> sqlite3.Cursor:
    """功能名：取句中明示词的近期补位地址。适用条件：限定核准状态和授权范围。
    子功能：从各范围共有的近期段倒查，排除整问和弱关联。不适用条件：将近期段当作完整历史。
    """
    marks = ",".join("?" for _ in scopes)
    high = db.execute("SELECT max(seq) FROM revisions").fetchone()[0]
    floor = record_buckets.recent_floor(db, scopes, high, _WINDOW)
    # 首个子查询用主键的 id 找这一条的词，+ 使 SQLite 不会为每个编号遍历整桶范围索引。
    return db.execute(
        f"SELECT e.seq,e.route_scope,1 FROM revisions e INDEXED BY route_identity WHERE e.route_scope IN ({marks}) "
        "AND e.seq>? AND e.state=? "
        "AND EXISTS(SELECT 1 FROM legacy_terms_v1 l WHERE l.id=e.id AND +l.scope=e.route_scope "
        "AND l.direct=1 AND length(l.term)>1 AND instr(?,l.term)>0) "
        "AND NOT EXISTS(SELECT 1 FROM legacy_terms_v1 l WHERE l.id=e.id AND l.term=? AND l.direct=1) "
        "ORDER BY e.seq DESC LIMIT ?",
        (*scopes, floor, state, query, query, _WINDOW),
    )


def _floor(db: sqlite3.Connection, key: _Term) -> float | None:
    """功能名：估计单词首段的权重下限。适用条件：其他排序项同级或有相同上界。
    子功能：以少量编号试算门槛，全词表内达到门槛的每一项都参加试排，包括同分项。
    不适用条件：门槛只减少版次查询，不能排除后续低分候选。
    """
    row = db.execute(
        "SELECT c.weight FROM (SELECT l.id FROM " + _SOURCE + _POINT + "LIMIT ?) p "
        "CROSS JOIN legacy_cues_v1 c INDEXED BY by_legacy_weight ON c.id=p.id "
        "ORDER BY c.weight DESC LIMIT 1 OFFSET ?",
        (*key, _SAMPLE, _WINDOW - 1),
    ).fetchone()
    return row[0] if row else None


def _priority(
    db: sqlite3.Connection,
    keys: list[_Term],
    query: str,
    state: str | None,
    extra: dict[int, int],
) -> sqlite3.Cursor:
    """功能名：按可达到的最好名次试排。适用条件：明示词齐全，分桶和核准列可用。
    子功能：先排整问、核准、重合上界和词数，再排旧重要度和修订序。只取地址。
    不适用条件：上界不能作为实际分数，有低估风险时不能采用。
    """
    mixed = (
        state is None
        and db.execute(
            "SELECT 1 FROM revisions WHERE state='verified' LIMIT 1"
        ).fetchone()
    )
    if len(keys) == 1:
        source, bind, args = _SOURCE, _POINT, keys[0]
        exact = "1" if keys[0][2] == query else "0"
        count = ""
        # 只有一个词、同等核准优先级、相同重合上界时，权重才足以筛选首段。
        if not mixed and not extra:
            floor = _floor(db, args)
            if floor is not None:
                bind += "AND c.weight>=? "
                args = (*args, floor)
    else:
        values = ",".join("(?,?,?)" for _ in keys)
        source = (
            f"(SELECT x.id,x.scope,max(x.term=?) AS exact,count(*) AS matches FROM (VALUES {values}) w "
            "CROSS JOIN legacy_terms_v1 x INDEXED BY by_legacy_term ON x.scope=w.column1 "
            "AND x.prefix=w.column2 AND x.term=w.column3 AND x.direct=1 GROUP BY x.id,x.scope) l "
        )
        args = (query, *(a for k in keys for a in k))
        bind = ""
        exact, count = "l.exact", "l.matches DESC,"
    order = "l.exact DESC," if len(keys) > 1 else ""
    verified = ""
    if mixed:
        verified = "LEFT JOIN revisions v INDEXED BY by_state ON v.state='verified' AND v.seq=e.seq "
        order += "(v.seq IS NOT NULL) DESC,"
    if extra:
        # 常见双字的上界对所有句中候选相同。整问自成一组，不比较正文重合。
        db.create_function("legacy_extra", 1, extra.get, deterministic=True)
        order += (
            f"CASE WHEN {exact} THEN 0 ELSE coalesce(legacy_extra(e.seq),0) END DESC,"
        )
    return db.execute(
        f"SELECT e.seq,l.scope,{exact} FROM "
        + source
        + "CROSS JOIN legacy_cues_v1 c INDEXED BY by_legacy_weight ON c.id=l.id "
        "CROSS JOIN revisions e INDEXED BY by_record ON e.id=l.id "
        + verified
        + bind
        + "ORDER BY "
        + order
        + count
        + "c.weight DESC,e.seq DESC LIMIT ?",
        (*args, _WINDOW),
    )


def prefix(
    db: sqlite3.Connection,
    keys: list[_Term],
    query: str,
    state: str | None,
    pairs: set[str],
    recent: str | None,
    page_end: int,
) -> Iterator[tuple[int, str, int | None]]:
    """功能名：给出可复核的候选首段。适用条件：同一快照中的高频目录词。
    子功能：返回修订位置、匹配范围和应达到的重合上界。整问与近期顺序不使用重合分。
    不适用条件：索引条件不足、试排耗尽或位置被过滤，调用者须接回完整排序。
    """
    areas = tuple(dict.fromkeys(k[0] for k in keys))
    if recent:
        if state is not None:
            with closing(_recent(db, areas, query, state)) as cursor:
                for seq, scope, _ in cursor:
                    yield seq, scope, None
        return
    # 还要多看一条才能确定是否有下一页。深页直接完整排序，避免先排一次首段。
    # 近期补位最多只需五个合格位置，仍可单独使用上面的近期索引。
    if page_end >= _WINDOW:
        return
    available = {
        row[1] for row in db.execute("PRAGMA index_list(revisions)") if not row[4]
    }
    if (
        not {"by_record", "by_state"} <= available
        or db.execute("SELECT 1 FROM revisions WHERE state IS NULL LIMIT 1").fetchone()
    ):
        return
    common, extra = 0, {}
    if any(term != query for _, _, term in keys):
        bounds = record_terms.overlap_bound(db, areas, pairs)
        if bounds is None:
            return
        common, extra = bounds
    with closing(_priority(db, keys, query, state, extra)) as cursor:
        for seq, scope, exact in cursor:
            yield seq, scope, None if exact else common + extra.get(seq, 0)
