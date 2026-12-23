"""工作台的独立原件与 SQLite 提交目录。只有原子发布的 journal.json 决定可见历史。"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path
import sqlite3

from ..kernel.ledger import Ledger, canonical, loads
from ..kernel.model import Rejected, check
from . import originals
from .durability import check_local_file

FILE = "journal.sqlite3"
FORMAT = "lingshu/markdown/1"


@dataclass(frozen=True)
class Snapshot:
    """已完成核验的不可变快照。完整读取重验所有文件，内置检索重验交付的原件及依据。"""

    marker: bytes
    log: Ledger
    refs: tuple | None
    size: int
    sources: tuple = ()


@contextmanager
def _database(root: Path, scope, *, writing=False, initial=False):
    """功能名：开启本目录的版本目录。
    适用条件：已确认工作区和范围。
    子功能：拒绝重定向和不同范围，读操作不创建数据库，写入时按提交摘要保留元数据。
    不适用条件：以目录中最新记录作为已提交的依据。
    """
    path = root / FILE
    for suffix in ("", "-journal", "-shm", "-wal"):
        check_local_file(root / (FILE + suffix))
    create = writing and not path.exists()
    if create:
        check(initial, "integrity")
        path.touch(mode=0o600, exist_ok=False)
    check(path.is_file(), "integrity")
    try:
        db = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, isolation_level=None)
        try:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA synchronous=FULL")
            if not writing:
                db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN IMMEDIATE" if writing else "BEGIN")
            identity = canonical([FORMAT, asdict(scope)])
            # 首笔写入中断可能只留下尚无任何表的空文件。已有清单不允许重建。
            if (
                initial
                and writing
                and db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone() is None
            ):
                db.execute("CREATE TABLE workspace(binding TEXT NOT NULL)")
                db.execute("INSERT INTO workspace VALUES(?)", (identity,))
                db.execute(
                    "CREATE TABLE batches(key TEXT PRIMARY KEY, entry BLOB NOT NULL) WITHOUT ROWID"
                )
            rows = db.execute("SELECT binding FROM workspace LIMIT 2").fetchall()
            check(rows == [(identity,)], "scope")
            yield db
            db.commit()
        finally:
            db.close()
    except sqlite3.Error as exc:
        raise Rejected("integrity") from exc


def _write_text(pending, bucket, title, labels, body):
    """功能名：分开保存正文和来源原话。
    适用条件：已经核验的变更。
    子功能：生成固定文件头与便于逐字回读的字节坐标。
    不适用条件：把发言人的陈述升级为已核事实。
    """
    raw, start = originals.document(title, labels, body)
    key = pending.add(bucket, raw)
    return dict(bucket=bucket, md=key, size=len(raw), start=start)


def _split(pending, scope, batch):
    """功能名：拆分一笔工作台提交。
    适用条件：已通过完整账本验证的标准数据。
    子功能：变更顺序、来源、条件和关联保留在提交目录，按版本生成带标题和时间的独立原件。
    不适用条件：将旧版正文复制到新版本，或单独公开来源原话。
    """
    for pos, change in enumerate(batch["changes"]):
        note = change["note"]
        labels = dict(
            project=scope.project,
            owner=scope.owner,
            known_at=batch["known"],
            commit=batch["digest"],
            position=pos,
            action=change["op"],
            target=change["target"],
        )
        if note is not None:
            labels.update(
                {
                    k: note[k]
                    for k in (
                        "id",
                        "part",
                        "kind",
                        "event",
                        "occurred",
                        "origin",
                        "source",
                    )
                }
            )
            bucket = (
                note["part"]
                if note["part"] in ("library", "contacts", "diary")
                else "other"
            )
            note["body"] = _write_text(
                pending, bucket, note["title"], labels, note["body"]
            )
        if "utterance" in change:
            change["utterance"] = _write_text(
                pending, "utterance", "来源原话", labels, change["utterance"]
            )


def _pieces(batch):
    """功能名：依次定位一个批次的原件。
    适用条件：由工作台记录的元数据。
    子功能：拆开正文和来源原话，包含无正文撤回附带的原话。
    不适用条件：枚举未提交文件。
    """
    for change in batch["changes"]:
        if change["note"] is not None:
            yield change["note"], "body"
        if "utterance" in change:
            yield change, "utterance"


def _marker(scope, head, refs):
    """功能名：计算工作台可见清单。
    适用条件：每笔提交都已生成稳定引用。
    子功能：固定范围、原版号、批次顺序、摘要与输入长度。
    不适用条件：替代正文完整性检查。
    """
    return (
        canonical(dict(format=FORMAT, scope=asdict(scope), head=head, batches=refs))
        + "\n"
    ).encode("utf8")


def stage(root, log, data, previous=None):
    """功能名：在可见清单变更前准备内容。
    适用条件：新建、追加或显式升级。
    子功能：只处理新批次，使用不可变文件和按摘要查找的 SQLite 行，重复投递必须逐字匹配。
    不适用条件：把中断后多出的文件或数据库行自动交给读者。
    """
    refs = list(previous.refs if previous is not None else ())
    sources = list(previous.sources if previous is not None else ())
    if len(refs) < len(log.commits):
        batches = loads(data)["commits"]
        pending = originals.Pending(root)
        with _database(root, log.scope, writing=True, initial=not refs) as db:
            for batch in batches[len(refs) :]:
                _split(pending, log.scope, batch)
                item = canonical(batch).encode("utf8")
                key = sha256(item).hexdigest()
                total = 0
                for box, field in _pieces(batch):
                    doc = box[field]
                    total += doc["size"]
                    sources.append((doc["bucket"], doc["md"], doc["size"]))
                db.execute("INSERT OR IGNORE INTO batches VALUES(?,?)", (key, item))
                check(
                    db.execute(
                        "SELECT entry FROM batches WHERE key=?", (key,)
                    ).fetchone()
                    == (item,),
                    "integrity",
                )
                refs.append((key, len(item), total))
            pending.flush()
    marker = _marker(log.scope, log.head, refs)
    return Snapshot(
        marker,
        log,
        tuple(refs),
        len(marker) + sum(n + m for _, n, m in refs),
        tuple(sources),
    )


def _refs(rows, limit):
    """功能名：预检引用和占用。
    适用条件：还没有读取 SQLite 元数据和 Markdown。
    子功能：逐笔核对三个字段的类型、长度和合计上限。
    不适用条件：从未经校验的路径取正文。
    """
    check(type(rows) is list, "integrity")
    for row in rows:
        check(type(row) is list and len(row) == 3, "integrity")
        key, n, m = row
        check(
            type(key) is str
            and len(key) == 64
            and type(n) is int
            and n > 0
            and type(m) is int
            and m >= 0,
            "integrity",
        )
    total = sum(n + m for _, n, m in rows)
    check(total <= limit, "journal_limit")
    return total


def _entry(db, ref):
    """功能名：核对一笔目录原始字节。
    适用条件：已计入本次读取额度的清单行。
    子功能：用精确长度限定 SQLite 读取并重算摘要。
    不适用条件：从未提交行推断可读状态。
    """
    key, n, _ = ref
    row = db.execute(
        "SELECT entry FROM batches WHERE key=? AND length(entry)=?", (key, n)
    ).fetchone()
    check(
        row and type(row[0]) is bytes and sha256(row[0]).hexdigest() == key, "integrity"
    )
    return row[0]


def _warm(root, scope, cached, budget):
    """功能名：复核相同清单的已解析工作台。
    适用条件：清单完整字节相同。
    子功能：分摊额度、检查范围，每笔元数据及所有原件重新读盘，验完才复用解析结果。
    不适用条件：单凭清单号相同返回命中，或绕过冻结时点和历史上限。
    """
    check(cached.log.scope == scope, "scope")
    if budget:
        check(
            sum(len(c.changes) for c in cached.log.commits) <= budget.max_changes,
            "input_budget",
        )
        budget.reserve(cached.size - len(cached.marker))
    if cached.refs:
        with _database(root, scope) as db:
            for ref in cached.refs:
                _entry(db, ref)
            originals.recheck(root, cached.sources)
    return cached


def _load_batch(tree, db, ref, sources):
    """功能名：还原一次完整提交。
    适用条件：清单已绑定范围且已扣输入额度。
    子功能：逐行核对元数据，按声明的剩余字节读取真实文件并保留原始换行。
    不适用条件：从其他批次、标题或缓存推测遗失的正文。
    """
    remaining = ref[2]
    batch = loads(_entry(db, ref))
    for box, field in _pieces(batch):
        source = box[field]
        check(
            type(source) is dict and set(source) == {"bucket", "md", "size", "start"},
            "integrity",
        )
        size, start = source["size"], source["start"]
        check(
            type(size) is int and type(start) is int and 0 <= start < size <= remaining,
            "integrity",
        )
        raw = originals.read(tree, source["bucket"], source["md"], size=size)
        box[field] = raw[start:].decode("utf8")
        sources.append((source["bucket"], source["md"], size))
        remaining -= len(raw)
    check(remaining == 0, "integrity")
    return batch


def restore(root, blob, scope, cached, budget, limit):
    """功能名：恢复并核验工作台快照。
    适用条件：清单字节已经读入。
    子功能：旧版继续读，新版核对所有被引用的文件与元数据，复算原摘要链，合计输入额度。
    不适用条件：用版本提示代替内容检查、从残缺历史交付部分记录或绕过读取上限。
    """
    if cached is not None and cached.marker == blob:
        return _warm(root, scope, cached, budget)
    data = loads(blob.decode("utf8"))
    check(type(data) is dict, "integrity")
    cap = budget.max_changes if budget else None
    if data.get("format") != FORMAT:
        log = Ledger.load(blob.decode("utf8"), scope, max_changes=cap)
        return Snapshot(blob, log, None, len(blob))
    check(data["scope"] == asdict(scope), "scope")
    refs = data["batches"]
    total = _refs(refs, limit * 8)
    check(blob == _marker(scope, data["head"], refs), "integrity")
    if budget:
        budget.reserve(total)
        check(len(refs) <= cap, "input_budget")
    events = []
    sources = []
    if refs:
        with _database(root, scope) as db:
            tree = originals.ReadTree(root)
            for ref in refs:
                events.append(_load_batch(tree, db, ref, sources))
            tree.finish()
    data.update(format="lingshu/1", commits=events)
    del data["batches"]
    raw = canonical(data) + "\n"
    check(len(raw.encode("utf8")) <= limit, "journal_limit")
    log = Ledger.load(raw, scope, max_changes=cap)
    return Snapshot(
        blob, log, tuple(tuple(row) for row in refs), len(blob) + total, tuple(sources)
    )
