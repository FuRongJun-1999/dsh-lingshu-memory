"""仅限 DSH 可信桥接进程的情景日记。原文和索引共用受管库的账户锁。"""

from hashlib import sha256
from pathlib import Path
import re
import sys

from .adapters import dsh_personal, originals
from .adapters.issued_access import load_policy
from .adapters.record_store import folded, transaction
from .kernel.ledger import canonical, digest, loads
from .kernel.model import check, text
from .plugins.scene_filing import describe

MAX_REQUEST = 64 * 1024 * 1024
SHA = re.compile("[0-9a-f]{64}")


def _setup(db):
    """功能名：登记情景。适用条件：获准的首次导入。
    子功能：分离去重后的文字及每次出现的位置，约束同位置的唯一性。
    不适用条件：通用知识、已核验索引、自我或其他来源的共享记录。"""
    db.execute("""CREATE TABLE IF NOT EXISTS dsh_scene(
        scope TEXT, id TEXT, role TEXT, parts TEXT, summary TEXT, folded TEXT,
        PRIMARY KEY(scope,id)) WITHOUT ROWID""")
    db.execute("""CREATE TABLE IF NOT EXISTS dsh_occurrence(
        scope TEXT, seq INTEGER, block INTEGER, at INTEGER, id TEXT,
        PRIMARY KEY(scope,seq,block),
        FOREIGN KEY(scope,id) REFERENCES dsh_scene(scope,id)) WITHOUT ROWID""")


def _index(scope, role, body):
    """功能名：构造可复算的情景索引。适用条件：同一主体、执行人和会话。
    子功能：给相同发言去重，线索可检索，保留原文。不适用条件：相似即合并或跨角色背书。"""
    summary = describe(role, body)
    fields = [
        summary["summary"],
        summary["function_name"],
        *summary["terms"],
        *summary["tags"],
    ]
    return (
        digest([scope, role, body]),
        canonical(summary),
        folded(" ".join(fields), body),
    )


def _put(db, scope, row):
    """功能名：保留一条发言。适用条件：宿主交付的原话已校验。
    子功能：独立 Markdown 分片，冲突拒绝整笔，重复发言保留出现位置。
    不适用条件：用后来同位置的内容改写旧证据。"""
    role, body = row["role"], row["text"]
    rid, summary, index = _index(scope, role, body)
    parts = []
    for start in range(0, len(body), 512000):
        raw, offset = originals.document(
            "对话原文",
            dict(
                source=scope,
                role=role,
                id=rid,
                start=start,
                part="diary",
                verification="unverified",
            ),
            body[start : start + 512000],
        )
        parts.append([db.pending.add("diary", raw), offset])
    values = (scope, rid, role, canonical(parts), summary, index)
    fresh = db.execute(
        "INSERT OR IGNORE INTO dsh_scene VALUES(?,?,?,?,?,?)", values
    ).rowcount
    if not fresh:
        prior = db.execute(
            "SELECT * FROM dsh_scene WHERE scope=? AND id=?", (scope, rid)
        ).fetchone()
        check(tuple(prior) == values, "integrity")
    return rid, fresh


def _ingest(db, scope, rows):
    """功能名：全量对账和增量登记。适用条件：持有人明确批准整份来源。
    子功能：检查顺序、摘要、历史前缀及完整性，追加遗漏项，返回新增和总量。
    不适用条件：删除旧片段、覆盖冲突或用重复次数提高可信度。"""
    check(type(rows) is list and 0 < len(rows) <= 50000, "rows")
    _setup(db)
    prior = db.execute(
        "SELECT seq,block,at,id FROM dsh_occurrence WHERE scope=? ORDER BY seq,block",
        (scope,),
    ).fetchall()
    check(len(prior) <= len(rows), "history_changed")
    seen = {}
    new = size = 0
    last = (-1, -1)
    for n, row in enumerate(rows):
        check(
            set(row) == {"seq", "block", "role", "time", "text", "sha256"}
            and row["role"] in ("user", "assistant")
            and all(
                type(row[k]) is int and 0 <= row[k] < 2**53
                for k in ("seq", "block", "time")
            )
            and type(row["text"]) is str
            and row["text"].strip(),
            "row",
        )
        body = row["text"]
        size += len(body.encode("utf-16-le")) // 2
        check(
            size <= 8000000 and row["sha256"] == sha256(body.encode()).hexdigest(),
            "integrity",
        )
        pos = row["seq"], row["block"]
        check(pos > last, "order")
        last = pos
        pair = row["role"], row["sha256"]
        if pair not in seen:
            if n < len(prior):
                # 核对完整前缀，但不重建旧摘要，也不重写旧原件。实际交付时再校验命中的文件。
                seen[pair] = digest([scope, row["role"], body])
            else:
                rid, fresh = _put(db, scope, row)
                seen[pair] = rid
                new += fresh
        location = (*pos, row["time"], seen[pair])
        if n < len(prior):
            check(location == tuple(prior[n]), "history_changed")
        else:
            db.execute(
                "INSERT INTO dsh_occurrence VALUES(?,?,?,?,?)", (scope, *location)
            )
    return dict(
        total=len(rows), added=len(rows) - len(prior), unique=len(seen), new=new
    )


def _read(db, scope, rid):
    """功能名：交付前复核。适用条件：已获准来源中的命中。
    子功能：读取所需原件，重建标题线索及内容键，检测原文或投影偏差。
    不适用条件：直接把检索列当作原件。"""
    row = db.execute(
        "SELECT * FROM dsh_scene WHERE scope=? AND id=?", (scope, rid)
    ).fetchone()
    check(row and row["role"] in ("user", "assistant"), "integrity")
    parts = loads(row["parts"])
    check(0 < len(parts) <= 16, "integrity")
    body = "".join(
        originals.read(db.reads, "diary", key)[offset:].decode()
        for key, offset in parts
    )
    check(
        _index(scope, row["role"], body) == (rid, row["summary"], row["folded"]),
        "integrity",
    )
    return body, row["role"], loads(row["summary"])


def _find(db, sources, args):
    """功能名：按需找情景。适用条件：只搜索本次授权且已经成功导入的当前来源。
    子功能：合并同源同角色的重复文字，返回最近出处、原文摘要和有界的原话窗口。
    不适用条件：将发言时间当作事件时间，或用于知识核准和自动注入。"""
    check(
        type(args) is dict and set(args) in ({"query"}, {"id"}, {"id", "offset"}),
        "query",
    )
    query = args.get("query")
    offset = args.get("offset", 0)
    check(type(offset) is int and offset >= 0, "offset")
    if "query" in args:
        check(text(query, 128) and "\0" not in query, "query")
        clause, param = "instr(s.folded,?)", query.casefold()
    else:
        check(type(args["id"]) is str and SHA.fullmatch(args["id"]), "id")
        clause, param = "s.id=?", args["id"]
    slots = ",".join("?" for _ in sources)
    rows = db.execute(
        f"""WITH ranked AS (
        SELECT o.*, count(*) OVER(PARTITION BY o.scope,o.id) AS repeats,
        row_number() OVER(PARTITION BY o.scope,o.id ORDER BY seq DESC,block DESC) AS rank
        FROM dsh_occurrence o JOIN dsh_scene s USING(scope,id)
        WHERE o.scope IN ({slots}) AND {clause})
        SELECT * FROM ranked WHERE rank=1 ORDER BY at DESC,seq DESC,block DESC,id LIMIT 6""",
        (*sources, param),
    ).fetchall()
    hits = []
    for row in rows[:5]:
        scope, rid = row["scope"], row["id"]
        body, role, summary = _read(db, scope, rid)
        check(offset < len(body), "offset")
        if query:
            # 长文命中尽量把证据放在窗口中心；别名命中时保留开头。
            offset = max(0, body.find(query) - 100)
        end = min(len(body), offset + (320 if query else 1600))
        hits.append(
            dict(
                id=rid,
                source=sources[scope],
                role=role,
                seq=row["seq"],
                block=row["block"],
                time=row["at"],
                occurrences=row["repeats"],
                sha256=sha256(body.encode()).hexdigest(),
                part="diary",
                verification="unverified",
                use="reference_only",
                **summary,
                start=offset,
                end=end,
                length=len(body),
                text=body[offset:end],
            )
        )
    return dict(hits=hits, truncated=len(rows) > 5, time_unit="unix_ms")


def dispatch(request):
    """功能名：复核本次模板与导入范围。适用条件：本机专用子进程。
    子功能：从已签发绑定取得主体、人格与来源，锁内查撤权和写入上限，隔离索引。
    不适用条件：允许模型传入路径、发证、调整角色或发布到图书馆。"""
    path = Path(request["path"])
    data, fp = dsh_personal.read_binding(path)
    check(data.get("ingest") is True and fp == request["fingerprint"], "binding")
    home = Path(data["home"])
    policy = load_policy(home, require_issued=True)
    actor = dsh_personal.reader(
        home,
        data["account"],
        data["subject"],
        request["session"],
        policy,
        path=path,
        fingerprint=fp,
        stamp=request["stamp"],
        until=request["until"],
        write=data["write"],
    )
    names = request["sources"]
    writing = "rows" in request
    check(
        type(names) is list and 0 < len(names) <= 32 and len(set(names)) == len(names),
        "sources",
    )
    with transaction(home, actor, writing=writing) as (db, policy):
        entry = policy.governance["personal"][actor.source]
        check(
            entry.get("ingest") is True
            and actor.source in policy.rights[data["recordScope"]]["write"],
            "access",
        )
        allowed = dict(data["history"])
        scopes = {}
        for name in names:
            check(type(name) is str and name in allowed, "access")
            source = allowed[name]
            check(
                source in entry["sources"]
                and source in policy.audiences[data["recordScope"]],
                "access",
            )
            scope = digest(
                [
                    "dsh-diary/1",
                    data["account"],
                    data["profile"],
                    actor.subject,
                    actor.operator,
                    source,
                ]
            )
            scopes[scope] = name
        if writing:
            check(len(names) == 1, "sources")
            return _ingest(db, scope, request["rows"])
        return _find(db, scopes, request["args"])


def main():
    """功能名：一次本机交换。适用条件：受信插件在私有管道中提交。
    子功能：限制输入、只输出本次回执、错误不回显正文。不适用条件：网络或通用工具写入。"""
    try:
        raw = sys.stdin.buffer.read(MAX_REQUEST + 1)
        check(len(raw) <= MAX_REQUEST, "input")
        result = dispatch(loads(raw))
        sys.stdout.buffer.write(canonical(result).encode())
        return 0
    except Exception:
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
