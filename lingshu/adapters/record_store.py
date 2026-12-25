"""本机受管资料的原件、版本和操作回执。与授权发布共用同一把账户锁。"""

from __future__ import annotations

import hashlib
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from ..kernel.ledger import canonical, digest
from ..kernel.model import Rejected, check
from ..kernel.records import Reader, available, retention_of, revision
from . import originals, record_buckets, record_cues, record_documents, record_terms
from .durability import ExclusiveFileLock, check_directory, check_local_file
from .issued_access import LOCK, load_policy
from .dsh_personal import PersonalReader

FILE = "managed.sqlite3"
INLINE = "lingshu-managed/1"
FORMAT = "lingshu-managed/2"
GUARDED = "lingshu-managed/3"
SCHEMA = """
CREATE TABLE vault(format TEXT NOT NULL,account TEXT NOT NULL);
CREATE TABLE records(
 id TEXT PRIMARY KEY, scope TEXT NOT NULL, identity TEXT NOT NULL, original BLOB,
 latest TEXT, run TEXT);
CREATE TABLE revisions(
 seq INTEGER PRIMARY KEY, id TEXT NOT NULL REFERENCES records(id),
 version TEXT NOT NULL UNIQUE, entry TEXT NOT NULL, folded TEXT NOT NULL, state TEXT);
CREATE INDEX by_state ON revisions(state,seq DESC);
CREATE INDEX by_record ON revisions(id,seq DESC);
CREATE INDEX by_scope ON records(scope);
CREATE INDEX by_run ON records(run);
CREATE TABLE receipts(
 request TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, version TEXT NOT NULL REFERENCES revisions(version));
CREATE TABLE imports(
 ticket TEXT PRIMARY KEY, state TEXT NOT NULL, plan TEXT NOT NULL, finished TEXT);
CREATE TABLE batches(
 ticket TEXT NOT NULL REFERENCES imports(ticket), number INTEGER NOT NULL, receipt TEXT NOT NULL,
 PRIMARY KEY(ticket,number));
"""
VISIBLE = (
    "e.seq=(SELECT max(v.seq) FROM revisions v WHERE v.id=r.id) "
    "AND (r.run IS NULL OR EXISTS(SELECT 1 FROM imports i WHERE i.ticket=r.run AND i.state='visible'))"
)


def path_for(home: Path) -> Path:
    """功能名：检查受管数据文件。适用条件：受信任的本机账户专用目录。
    子功能：要求绝对路径，检查主文件与事务伴随文件类型，并与个人库同等
    要求当前所有者独占。不适用条件：网络服务或认证宿主。
    """
    check(isinstance(home, Path) and home.is_absolute(), "home")
    check_directory(home)
    path = home / FILE
    for suffix in ("", "-journal", "-shm", "-wal"):
        target = home / (FILE + suffix)
        check_local_file(target)
        # folded 检索列可还原原话。数据库和伴随文件必须与原件、
        # 个人库采用相同的独占要求，备份恢复放宽权限后拒绝交付。
        try:
            info = target.lstat()
        except FileNotFoundError:
            continue
        originals._private(info, False)
    return path


class Connection(sqlite3.Connection):
    """只在本次已加锁操作中持有原件根目录及存储格式。"""

    markdown: bool
    guarded: bool
    reads: originals.ReadTree
    pending: originals.Pending


def _bind(db: Connection, account: str) -> None:
    """功能名：核对受管库归属与格式。
    适用条件：已从授权表确定账户。
    子功能：区分旧版内联、独立 Markdown 与承接不可覆盖保护的库，拒绝陌生标记。
    不适用条件：猜测格式或改变身份。
    """
    rows = db.execute("SELECT format,account FROM vault LIMIT 2").fetchall()
    check(
        len(rows) == 1
        and rows[0][1] == account
        and rows[0][0] in (INLINE, FORMAT, GUARDED),
        "account",
    )
    db.guarded = rows[0][0] == GUARDED
    db.markdown = rows[0][0] != INLINE


def _open(home: Path, create: bool) -> Connection:
    """功能名：连接受管账本。
    适用条件：已有账户锁。
    子功能：工作期间只打开现存文件，初始化独占新文件。
    不适用条件：自动重建遗失的账本。
    """
    path = path_for(home)
    if create:
        # 只在显式初始化时续建独占空文件。不能覆盖非空库或接管待恢复事务。
        check(not path.exists() or path.stat().st_size == 0, "occupied")
        check(
            not any(
                os.path.lexists(home / name)
                for name in (
                    FILE + "-journal",
                    FILE + "-shm",
                    FILE + "-wal",
                    "journal.json",
                    "journal.sqlite3",
                    "originals",
                    "store.json",
                    "manifest.json",
                )
            ),
            "occupied",
        )
        if not path.exists():
            path.touch(mode=0o600, exist_ok=False)
    check(path.is_file(), "missing_store")
    db = sqlite3.connect(
        path.as_uri() + "?mode=rw",
        uri=True,
        timeout=5,
        isolation_level=None,
        factory=Connection,
    )
    try:
        db.reads = originals.ReadTree(home)
        db.pending = originals.Pending(home)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        return db
    except BaseException:
        db.close()
        raise


def check_handover(home: Path, account: str) -> None:
    """功能名：核对换版前提。适用条件：持有人预览或在账户锁内确认授权。
    子功能：仅核对账本归属和暂存批次，防止中途换版使同一迁入单失去续传依据。
    不适用条件：代替批次核验、修复或对实际正文做审批。
    """
    try:
        db = _open(home, False)
        try:
            db.execute("PRAGMA query_only=ON")
            _bind(db, account)
            check(
                db.execute(
                    "SELECT 1 FROM imports WHERE state NOT IN ('visible','cancelled') LIMIT 1"
                ).fetchone()
                is None,
                "import_pending",
            )
        finally:
            db.close()
    except sqlite3.Error as exc:
        raise Rejected("store_unavailable") from exc


def _create_vault(home, account):
    """功能名：独占建立空账本。
    适用条件：已持账户锁并确认首次签发或当前账户。
    子功能：原子初始化库内表、可选检索目录和账户标记。
    不适用条件：打开既有账本、从缺失原件自动重建。
    """
    try:
        db = _open(home, True)
        try:
            db.executescript("BEGIN IMMEDIATE;" + SCHEMA)
            record_terms.create(db)
            record_buckets.install(db)
            record_cues.install(db)
            db.execute("INSERT INTO vault VALUES(?,?)", (FORMAT, account))
            db.commit()
        finally:
            db.close()
    except sqlite3.Error as exc:
        raise Rejected("store_unavailable") from exc


def initialize(home: Path, *, expected: str) -> None:
    """功能名：初始化一个受管账本。适用条件：持有人已签发首份授权，独立目录。
    子功能：固定账户和格式，建原件、版本及回执表。不适用条件：覆盖、修复或从旧库即时启动。
    """
    path_for(home)
    with ExclusiveFileLock(home / LOCK):
        policy = load_policy(home, require_issued=True)
        check(policy.stamp == expected, "stale_access")
        _create_vault(home, policy.account)


@contextmanager
def transaction(home: Path, actor: Reader, *, writing=False, upgrading=False):
    """功能名：固定一次授权和账本事务。
    适用条件：本机同一账户目录和连接身份。
    子功能：与发证串行，事务内验证账户，旧版仅准读取或显式迁移，提交前和交付前复查授权。
    不适用条件：多机一致性或排除外部替换整个账户目录。
    """
    path_for(home)
    try:
        with ExclusiveFileLock(home / LOCK):
            policy = load_policy(home, require_issued=True)
            actor.check(policy)
            if isinstance(actor, PersonalReader):
                actor.check_file()
            db = _open(home, False)
            try:
                if not writing:
                    db.execute("PRAGMA query_only=ON")
                db.execute("BEGIN IMMEDIATE" if writing else "BEGIN")
                _bind(db, actor.account)
                if upgrading:
                    check(actor.session in policy.maintainers, "maintenance")
                if writing:
                    check(db.markdown or upgrading, "markdown_upgrade_required")
                yield db, policy
                db.reads.finish()
                actor.check(load_policy(home, require_issued=True))
                if isinstance(actor, PersonalReader):
                    actor.check_file()
                db.pending.flush()
                db.commit()
                actor.check(load_policy(home, require_issued=True))
            finally:
                db.close()
    except sqlite3.Error as exc:
        raise Rejected("store_unavailable") from exc


def has_state(db) -> bool:
    """功能名：核对可选的状态列。适用条件：已打开受管事务。
    子功能：兼容尚未重建的早期账本。不适用条件：根据版本号臆造已存在的索引。
    """
    return any(row[1] == "state" for row in db.execute("PRAGMA table_info(revisions)"))


def folded(title: str, body: str) -> str:
    """功能名：构造字面检索列。适用条件：受管正文和标题。
    子功能：大小写折叠，分开两列边界。不适用条件：扩大读者或将元数据用作正文。
    """
    return title.casefold() + "\n" + body.casefold()


def identity_of(row) -> dict:
    """功能名：核对记录身份。
    适用条件：同一受管事务的候选行。
    子功能：核准编号、范围和迁入批次的字段一致性。
    不适用条件：替代当前读者检查或正文核对。
    """
    ident = record_documents.decode_identity(row["identity"])
    check(
        ident["id"] == row["id"]
        and ident["scope"] == row["scope"]
        and ident.get("run") == row["run"],
        "integrity",
    )
    return ident


def checked(db, row, *, identity=None, projection=False) -> tuple[dict, dict]:
    """功能名：核对版本及对应原文。
    适用条件：已判资格的查询、历史回查和回执重放。
    子功能：跳页只查投影，实际交付时从 Markdown 读回原话，按原语义复算版本与字面索引。
    不适用条件：交付投影中的原件指针、代替持有人整库核验。
    """
    ident = identity if identity is not None else identity_of(row)
    event = record_documents.decode_entry(row["entry"])
    if retention_of(ident) == "immutable":
        check(db.guarded and event["action"] != "edit", "integrity")
    if db.markdown:
        record_documents.verify_projection(ident, event, row["version"], row["folded"])
        if projection:
            return ident, event
    return ident, materialize(db, row, ident, event)


def materialize(db, row, ident, event, *, cues=None):
    """功能名：在筛选通过后读取受管原文。
    适用条件：授权与版本投影已在同一事务核验。
    子功能：解析独立文件并复算版本与字面索引，内嵌旧版沿用原有校验。
    不适用条件：只按序号或标签取出正文。
    """
    if db.markdown:
        event = record_documents.resolve(db.reads, ident, event, cues=cues)
    check(
        type(event["content"]) is str
        and digest([ident, event]) == row["version"]
        and folded(event["title"], event["content"]) == row["folded"],
        "integrity",
    )
    return event


def head_row(db, rid: str, scope=None):
    """功能名：定位待核的当前修订。适用条件：持有受管读事务。
    子功能：固定范围、发布状态和最新版本。不适用条件：代替当前读者、撤回与原件核对。
    """
    row = db.execute(
        "SELECT r.id,r.scope,r.identity,r.run,e.entry,e.version,e.folded,e.seq "
        "FROM records r JOIN revisions e ON e.version=r.latest AND e.id=r.id "
        "WHERE r.id=? AND " + VISIBLE,
        (rid,),
    ).fetchone()
    check(row is not None, "unavailable")
    check(
        scope is None or (type(scope) is str and scope == row["scope"]), "unavailable"
    )
    return row


def current(db, actor: Reader, policy, rid: str, *, include_closed=False, scope=None):
    """功能名：取一条当前版本。
    适用条件：按稳定编号查受管账本。
    子功能：读取前核对成员上限、导入可见状态和两个编号的撤回。
    不适用条件：区分越权与不存在。
    """
    row = head_row(db, rid, scope)
    ident = identity_of(row)
    check(available(policy, actor, ident), "unavailable")
    _, event = checked(db, row, identity=ident)
    check(include_closed or event["status"] != "withdrawn", "unavailable")
    return ident, event, row["version"]


def append(
    db,
    actor: Reader,
    identity: dict,
    action: str,
    data: dict,
    now,
    previous=None,
    *,
    original: bytes | None = None,
    position: str | None = None,
) -> tuple[dict, str]:
    """功能名：在同一事务创建原件或追加版本。
    适用条件：上层已检查对应动作的资格。
    子功能：承接不可覆盖约束，绑定原始字节、任职与归属，在同一事务更新修订、词表和末端。
    不适用条件：原地修改正文或自行签发操作权限。
    """
    check(db.markdown, "markdown_upgrade_required")
    rid = identity["id"]
    if retention_of(identity) == "immutable":
        check(action != "edit", "immutable")
        if action == "import" and not db.guarded:
            # 旧客户端无法执行不可覆盖约束。首件与格式标记同批提交，不在查阅或预演时升级。
            db.execute("UPDATE vault SET format=?", (GUARDED,))
            db.guarded = True
    if previous is None:
        check((action == "import") == (original is not None), "source")
        if original is not None:
            check(hashlib.sha256(original).hexdigest() == identity["source"], "source")
        check(
            db.execute("SELECT 1 FROM records WHERE id=?", (rid,)).fetchone() is None,
            "occupied",
        )
        db.execute(
            "INSERT INTO records(id,scope,identity,original,run) VALUES(?,?,?,?,?)",
            (
                rid,
                identity["scope"],
                canonical(identity),
                None,
                identity.get("run"),
            ),
        )
    if original is not None:
        record_cues.store(db, identity, original)
    entry = revision(actor, action, data, now, previous)
    if position is not None:
        entry["position"] = position
    version = digest([identity, entry])
    ref = None
    if action in ("verify", "reopen"):
        prior = db.execute(
            "SELECT entry FROM revisions WHERE id=? AND version=?",
            (rid, entry["previous"]),
        ).fetchone()
        check(prior is not None, "missing_head")
        ref = record_documents.decode_entry(prior["entry"])["content"]
    index = folded(entry["title"], entry["content"])
    meta, _ = record_documents.encode(
        db.pending,
        identity,
        entry,
        version,
        index,
        raw=original,
        previous=ref,
    )
    values = [rid, version, meta, index]
    fields = ["id", "version", "entry", "folded"]
    stateful = has_state(db)
    if stateful:
        fields.append("state")
        values.append(entry["status"])
    if record_buckets.present(db):
        fields.extend(record_buckets.COLUMNS)
        values.extend(record_buckets.values(identity, entry))
    marks = ",".join("?" for _ in values)
    inserted = db.execute(
        "INSERT INTO revisions(" + ",".join(fields) + ") VALUES(" + marks + ")", values
    )
    if stateful:
        record_terms.extend(db, inserted.lastrowid)
    changed = db.execute(
        "UPDATE records SET latest=? WHERE id=? AND latest IS ?",
        (version, rid, entry["previous"]),
    )
    check(changed.rowcount == 1, "stale_snapshot")
    return entry, version
