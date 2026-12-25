"""受管字面检索的可重建候选索引。候选须回查账本、读取资格和相应原件。"""

from __future__ import annotations

import sqlite3
from itertools import zip_longest

from ..kernel.model import check
from .record_documents import decode_identity

# 固定分词方式和格式。缺少位置的倒排只负责缩小候选，最终仍须核对连续子串。
_SCHEMA = (
    "CREATE VIRTUAL TABLE record_terms_v1 USING fts5("
    "terms,content='',detail=none,tokenize='trigram case_sensitive 1')"
)
_INSERT = "INSERT INTO record_terms_v1(rowid,terms) VALUES(?,?)"
_PAD = "\x01"
_MAX_TERMS = 12
_GROUP = 64
_PAIR_BUDGET = 16_384


def supported(db: sqlite3.Connection) -> bool:
    """功能名：检查三字分词支持。适用条件：当前受管连接。
    子功能：只查询内置模块和版本，不加载扩展。不适用条件：依赖外部模型或安装第三方分词器。
    """
    return (
        sqlite3.sqlite_version_info >= (3, 34, 0)
        and db.execute("SELECT 1 FROM pragma_module_list WHERE name='fts5'").fetchone()
        is not None
    )


def create(db: sqlite3.Connection) -> None:
    """功能名：在空库准备派生目录。适用条件：初始化事务。
    子功能：有内置支持时创建无正文索引。不适用条件：在读请求里改变旧库结构。
    """
    if supported(db):
        db.execute(_SCHEMA)


def _head(db: sqlite3.Connection) -> int | None:
    """功能名：读取索引覆盖的末端。适用条件：当前账本事务。
    子功能：先辨认表定义，再取最大行号，空表返回零。不适用条件：推断中间行均完好。
    """
    schema = db.execute(
        "SELECT sql FROM sqlite_master WHERE name='record_terms_v1'"
    ).fetchone()
    if schema is None or schema[0] != _SCHEMA or not supported(db):
        return None
    row = db.execute(
        "SELECT rowid FROM record_terms_v1 ORDER BY rowid DESC LIMIT 1"
    ).fetchone()
    return row[0] if row else 0


def _area(scope: str) -> str:
    """功能名：生成范围提示。适用条件：已绑定的受管范围。
    子功能：取末两字与分隔符组成三字片段，降低稀疏范围的无关读取。
    不适用条件：区分同尾范围或决定权限，原范围仍须精确复核。
    """
    return scope[-2:] + "\x02"


def _state(status: str) -> str:
    """功能名：生成核验筛选提示。适用条件：已知受管版本状态。
    子功能：区分已核验、未核验和撤回首字母。不适用条件：替代版本或复核记录。
    """
    return "\x03" + status[0] + "\x03"


def _part(part: str) -> str:
    """功能名：生成部件提示。适用条件：受管记录的原始分类。
    子功能：为日记、图书馆、联系人取不同片段。不适用条件：以分类代替身份或授权范围。
    """
    return "\x04" + part[0] + "\x04"


def _document(text: str, scope: str, status: str, identity: str) -> str:
    """功能名：同时登记原三字、双字和单字。适用条件：已按账本规则折叠的标题和正文。
    子功能：在另一份字符序列两端和字间插入分隔符，使单字和相邻双字也各占三个字符。
    不适用条件：改变原文字面、保存额外全文或推断分词语义。
    """
    tags = _area(scope) + _state(status) + _part(decode_identity(identity)["part"])
    return tags + text + _PAD + _PAD.join(text) + _PAD


def _literal(term: str) -> str:
    """功能名：限定查询片段。适用条件：恰好三个字符。
    子功能：按全文检索的字符串规则转义引号。不适用条件：接受外部查询表达式。
    """
    return '"' + term.replace('"', '""') + '"'


def match(
    db: sqlite3.Connection,
    text: str,
    scopes: tuple[str, ...],
    state: str | None,
    part: str | None,
    through: int,
    high: int,
) -> str | None:
    """功能名：生成必要条件。适用条件：同一事务内的查询和允许范围。
    子功能：按需组合字面、状态、部件和范围提示。旧写入未入索引时退回扫描。
    不适用条件：用片段命中认定原文匹配、可读或已核准。
    """
    head = _head(db)
    if head is None or not through <= head <= high:
        return None
    if not text:
        pieces = []
    elif len(text) == 1:
        pieces = [_PAD + text + _PAD]
    elif len(text) == 2:
        pieces = [_PAD.join(text)]
    else:
        # 长串均匀取样，保留首尾。省略片段只能增加待复查的候选。
        end = len(text) - 3
        indices = (
            range(end + 1)
            if end < _MAX_TERMS
            else (i * end // (_MAX_TERMS - 1) for i in range(_MAX_TERMS))
        )
        pieces = list(dict.fromkeys(text[i : i + 3] for i in indices))
    if state:
        pieces.append(_state(state))
    if part:
        pieces.append(_part(part))
    allowed = " OR ".join(dict.fromkeys(_literal(_area(s)) for s in scopes))
    return " AND ".join([*map(_literal, pieces), "(" + allowed + ")"])


def _entries(db: sqlite3.Connection, after: int):
    """功能名：顺序读取待编目的修订。适用条件：已持有写事务。
    子功能：读取序号、折叠文本、范围、状态和原始分类。不适用条件：向读者交付正文。
    """
    return db.execute(
        "SELECT e.seq,e.folded,r.scope,e.state,r.identity FROM revisions e "
        "JOIN records r ON r.id=e.id WHERE e.seq>? ORDER BY e.seq",
        (after,),
    )


def extend(db: sqlite3.Connection, seq: int) -> None:
    """功能名：成组追加索引。适用条件：受管写事务与可连续覆盖的修订序号。
    子功能：每满一组才写倒排。组内最新原文始终可直接检索，旧端留下大段空档时交给维护者。
    不适用条件：跨过未登记的历史，或改写旧版本。
    """
    if seq % _GROUP:
        return
    head = _head(db)
    if head is None or not 0 < seq - head <= _GROUP:
        return
    rows = _entries(db, head).fetchall()
    if len(rows) == seq - head and all(
        row[3] in ("verified", "unverified", "withdrawn") for row in rows
    ):
        db.executemany(
            _INSERT,
            ((row[0], _document(*row[1:])) for row in rows),
        )


def coverage(db: sqlite3.Connection) -> str:
    """功能名：核对索引覆盖。适用条件：持有人指定的整户维护。
    子功能：比对账本与派生表的有序行号，分开报告功能不可用、未建立和缺行。
    不适用条件：逐词认证索引或判断原件可信性。
    """
    if not supported(db):
        return "unavailable"
    head = _head(db)
    if head is None:
        return "missing"
    high = db.execute("SELECT coalesce(max(seq),0) FROM revisions").fetchone()[0]
    if not 0 <= high - head < _GROUP:
        return "stale"
    rows = db.execute("SELECT seq FROM revisions WHERE seq<=? ORDER BY seq", (head,))
    indexed = db.execute("SELECT rowid FROM record_terms_v1 ORDER BY rowid")
    return (
        "ready"
        if all(a and b and a[0] == b[0] for a, b in zip_longest(rows, indexed))
        else "stale"
    )


def rebuild(db: sqlite3.Connection) -> None:
    """功能名：重建全文候选索引。适用条件：维护事务已核对并修复原件与版本。
    子功能：依修订序号流式写入，合并索引并自检，失败随整笔事务回退。
    不适用条件：无权读者触发维护或自动修复损坏的原件。
    """
    if not supported(db):
        return
    if _head(db) is None:
        create(db)
    else:
        db.execute("INSERT INTO record_terms_v1(record_terms_v1) VALUES('delete-all')")
    rows = _entries(db, 0)
    db.executemany(
        _INSERT,
        ((row[0], _document(*row[1:])) for row in rows),
    )
    db.execute("INSERT INTO record_terms_v1(record_terms_v1) VALUES('optimize')")
    db.execute("INSERT INTO record_terms_v1(record_terms_v1) VALUES('integrity-check')")
    check(coverage(db) == "ready", "integrity")


def overlap_bound(
    db: sqlite3.Connection, scopes: tuple[str, ...], pairs: set[str]
) -> tuple[int, dict[int, int]] | None:
    """功能名：估计各修订与问句重合的双字数上界。适用条件：固定事务、分桶就绪。
    子功能：稀疏双字只对可能命中的序号计分。常见双字给所有候选计分，组尾按原投影补算。
    不适用条件：索引缺行、覆盖不明或尾段过长时不能用来定序。
    """
    if not pairs:
        return 0, {}
    head = _head(db)
    if not head:
        return None
    high = db.execute("SELECT max(seq) FROM revisions").fetchone()[0]
    if not 0 <= high - head < _GROUP:
        return None
    # 最大行号不保证中间连续。倒排 rowid 唯一，正行数等于最大正行号才覆盖整个前段。
    if (
        db.execute("SELECT count(*) FROM record_terms_v1 WHERE rowid>0").fetchone()[0]
        != head
    ):
        return None
    marks = ",".join("?" for _ in scopes)
    tail = list(
        db.execute(
            f"SELECT seq,folded FROM revisions WHERE seq>? AND route_scope IN ({marks})",
            (head, *scopes),
        )
    )
    allowed = " OR ".join(dict.fromkeys(_literal(_area(s)) for s in scopes))
    common, extra = 0, {}
    remaining = _PAIR_BUDGET
    for pair in sorted(pairs):
        match = _literal(_PAD.join(pair)) + " AND (" + allowed + ")"
        # 只需一个保守上界。范围尾字相同、非末版和不相关原件至多高估，不可用于授权。
        # 每题最多跟踪 16,384 个倒排位置，避免把全库共用片段搬进内存。
        cap = min(remaining, max(128, head // 4))
        hits = db.execute(
            "SELECT rowid FROM record_terms_v1 WHERE record_terms_v1 MATCH ? LIMIT ?",
            (match, cap + 1),
        ).fetchall()
        if len(hits) > cap:
            common += 1
            continue
        remaining -= len(hits)
        for (seq,) in hits:
            extra[seq] = extra.get(seq, 0) + 1
        for seq, text in tail:
            if pair in text:
                extra[seq] = extra.get(seq, 0) + 1
    return common, extra
