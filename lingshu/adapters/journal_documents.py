"""工作台的独立原件与 SQLite 提交目录。只有原子发布的 journal.json 决定可见历史。"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path
import sqlite3

from ..kernel.ledger import Ledger, canonical, loads
from ..kernel.model import Rejected, check
from . import journal_text, originals
from .durability import check_local_file

FILE = "journal.sqlite3"
FORMAT = "lingshu/markdown/1"


@dataclass(frozen=True)
class Snapshot:
    """经提交链校验的快照。检索列还需逐件比对原文，完整读取重验全部文件。"""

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
        target = root / (FILE + suffix)
        check_local_file(target)
        # 检索列可还原原话。数据库和回滚文件必须与原件采用相同的独占要求。
        try:
            info = target.lstat()
        except FileNotFoundError:
            continue
        originals._private(info, False)
    create = writing and not path.exists()
    if create:
        check(initial, "integrity")
        path.touch(mode=0o600, exist_ok=False)
    check(path.is_file(), "integrity")
    originals._private(path.lstat(), False)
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


def _manifest(blob, scope, limit):
    """功能名：核对发布清单。
    适用条件：当前宿主指定的个人目录。
    子功能：统一复查清单格式、范围、版本号及引用总量。内联旧库交回原有重放规则。
    不适用条件：据此授予读权、判为整库健康或替代提交链核对。
    """
    data = loads(blob.decode("utf8"))
    check(type(data) is dict, "integrity")
    if data.get("format") != FORMAT:
        return None
    check(data.get("scope") == asdict(scope), "scope")
    refs = data.get("batches")
    total = _refs(refs, limit * 8)
    head = data.get("head")
    check(type(head) is str and len(head) == 64, "integrity")
    check(blob == _marker(scope, head, refs), "integrity")
    return head, refs, total


def inspect(blob, scope, limit):
    """功能名：提取待锁定的版号。
    适用条件：桌面或宿主尚未在选中目录创建锁。
    子功能：从有效清单或旧版内联历史获取版号。
    不适用条件：作为完成核验的回执。
    """
    directory = _manifest(blob, scope, limit)
    if directory is None:
        return Ledger.load(blob.decode("utf8"), scope).head
    return directory[0]


def _frame(batch):
    """功能名：生成一批正文与来源的检索列。
    适用条件：尚未用地址替换文字。
    子功能：取与地址相同的字段顺序。
    不适用条件：索引未提交的独立文件。
    """
    return journal_text.prepare(batch, (b[f] for b, f in _pieces(batch)))


def _index(db, scope, refs, batches):
    """功能名：为已核对的提交生成检索列。
    适用条件：在写事务中，持有原账本及对应批次地址。
    子功能：新库按批追加，缺少索引的旧库在首次写入或显式维护时生成。
    不适用条件：修改原件、增加可读范围或发布清单。
    """
    check(len(refs) == len(batches), "integrity")
    journal_text.install(db)
    prev = Ledger(scope).head
    for ref, batch in zip(refs, batches, strict=True):
        _entry(db, ref)
        journal_text.put(db, ref, prev, _frame(batch))
        prev = batch["digest"]


def rebuild(root, pair, data):
    """功能名：持锁重建可丢弃的检索列。
    适用条件：完整核验且票据相同的个人 Markdown 库。
    子功能：在单个 SQLite 事务中重建，保持原发布点、原件与操作回执。
    不适用条件：修复损坏的提交、重建丢失的原件或处理受管库。
    """
    if pair.refs:
        with _database(root, pair.log.scope, writing=True) as db:
            _index(db, pair.log.scope, pair.refs, loads(data)["commits"])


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
            start = len(refs)
            if (
                start
                and not db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='search_frames'"
                ).fetchone()
            ):
                _index(db, log.scope, refs, batches[:start])
            else:
                journal_text.install(db)
            prev = log.commits[start - 1].digest if start else Ledger(log.scope).head
            for batch in batches[start:]:
                frame = _frame(batch)
                _split(pending, log.scope, batch)
                item = canonical(batch).encode("utf8")
                key = sha256(item).hexdigest()
                total = 0
                for box, field in _pieces(batch):
                    doc = box[field]
                    total += doc["size"]
                    sources.append((doc["bucket"], doc["md"], doc["size"], None))
                db.execute("INSERT OR IGNORE INTO batches VALUES(?,?)", (key, item))
                check(
                    db.execute(
                        "SELECT entry FROM batches WHERE key=?", (key,)
                    ).fetchone()
                    == (item,),
                    "integrity",
                )
                ref = (key, len(item), total)
                journal_text.put(db, ref, prev, frame)
                prev = batch["digest"]
                refs.append(ref)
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


def _entry(db, ref, *, shared=False):
    """功能名：核对一笔目录原始字节。
    适用条件：已计入本次读取额度的清单行。
    子功能：用精确长度限定 SQLite 读取并重算摘要。
    不适用条件：从未提交行推断可读状态。
    """
    key, n, _ = ref
    row = db.execute(
        "SELECT entry FROM personal_batches WHERE key=? AND length(entry)=?"
        if shared else "SELECT entry FROM batches WHERE key=? AND length(entry)=?",
        (key, n),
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


def _load_batch(tree, db, ref, sources, *, limit=None, shared=False):
    """功能名：还原一次完整提交。
    适用条件：清单已绑定范围且已扣输入额度。
    子功能：核对每项地址和剩余字节。按需检索时标记须与原件逐字比较的字段。
    不适用条件：从其他批次、标题或缓存推测遗失的正文。
    """
    remaining = ref[2]
    batch = loads(_entry(db, ref, shared=shared))
    values = None if tree is not None else journal_text.fields(db, ref, limit)
    position = 0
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
        bucket, key = source["bucket"], source["md"]
        expected = None
        if values is None:
            raw = originals.read(tree, bucket, key, size=size)
            box[field] = raw[start:].decode("utf8")
        else:
            originals.check_address(bucket, key, size)
            if position >= len(values):
                raise journal_text.Missing
            expected = box[field] = values[position]
            if size - start != len(expected.encode("utf8")):
                raise journal_text.Missing
            position += 1
        sources.append((bucket, key, size, expected))
        remaining -= size
    check(remaining == 0, "integrity")
    if values is not None and position != len(values):
        raise journal_text.Missing
    return batch


def restore(root, blob, scope, cached, budget, limit, *, mode="full"):
    """功能名：恢复并核验工作台快照。
    适用条件：清单字节已经读入。
    子功能：打开目录核对元数据。检索和整读都复算提交链，整读还核对全部文件。旧版继续走原件。
    不适用条件：用版本提示代替内容检查、从残缺历史交付部分记录或绕过读取上限。
    """
    if cached is not None and cached.marker == blob:
        return _warm(root, scope, cached, budget)
    header = _manifest(blob, scope, limit)
    cap = budget.max_changes if budget else None
    if header is None:
        log = Ledger.load(blob.decode("utf8"), scope, max_changes=cap)
        return Snapshot(blob, log, None, len(blob))
    head, refs, total = header
    if budget:
        budget.reserve(total)
        check(len(refs) <= cap, "input_budget")
    sources = []
    if not refs:
        log = Ledger._replay(scope, head, (), limit=limit)
    else:
        with _database(root, scope) as db:
            if mode == "open":
                return journal_text.directory(
                    db, scope, blob, head, refs, total, limit, _entry
                )
            tree = None if mode == "search" else originals.ReadTree(root)
            events = (_load_batch(tree, db, ref, sources, limit=limit) for ref in refs)
            try:
                log = Ledger._replay(scope, head, events, limit=limit, max_changes=cap)
            except Rejected as exc:
                if mode == "search" and str(exc) not in (
                    "journal_limit",
                    "input_budget",
                ):
                    raise journal_text.Missing from exc
                raise
            if tree is not None:
                tree.finish()
    return Snapshot(
        blob, log, tuple(tuple(row) for row in refs), len(blob) + total, tuple(sources)
    )
