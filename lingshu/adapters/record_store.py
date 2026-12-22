"""本机受管资料的原件、版本和操作回执。与授权发布共用同一把账户锁。"""

from __future__ import annotations

import hashlib
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from ..kernel.ledger import canonical, digest, loads
from ..kernel.model import Rejected, check
from ..kernel.records import Reader, available, revision
from . import record_terms
from .durability import ExclusiveFileLock, check_directory, check_local_file
from .issued_access import LOCK, load_policy

FILE = "managed.sqlite3"
FORMAT = "lingshu-managed/1"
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
    子功能：要求绝对路径，检查主文件与事务伴随文件类型。不适用条件：网络服务或认证宿主。
    """
    check(isinstance(home, Path) and home.is_absolute(), "home")
    check_directory(home)
    path = home / FILE
    for suffix in ("", "-journal", "-shm", "-wal"):
        check_local_file(home / (FILE + suffix))
    return path


def _open(home: Path, create: bool) -> sqlite3.Connection:
    """功能名：连接受管账本。适用条件：已有账户锁。
    子功能：工作期间只打开现存文件，初始化独占新文件。不适用条件：自动重建遗失的账本。
    """
    path = path_for(home)
    if create:
        check(not path.exists(), "occupied")
        path.touch(mode=0o600, exist_ok=False)
    check(path.is_file(), "missing_store")
    db = sqlite3.connect(
        path.as_uri() + "?mode=rw", uri=True, timeout=5, isolation_level=None
    )
    try:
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
            rows = db.execute("SELECT format,account FROM vault LIMIT 2").fetchall()
            check(len(rows) == 1 and tuple(rows[0]) == (FORMAT, account), "account")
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
    """功能名：独占建立空账本。适用条件：已持账户锁并确认首次签发或当前账户。
    子功能：原子初始化库内表、可选检索目录和账户标记。不适用条件：打开既有账本、从缺失原件自动重建。
    """
    try:
        db = _open(home, True)
        try:
            db.executescript("BEGIN IMMEDIATE;" + SCHEMA)
            record_terms.create(db)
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
def transaction(home: Path, actor: Reader, *, writing=False):
    """功能名：固定一次授权和账本事务。适用条件：本机同一账户目录和连接身份。
    子功能：与发证串行，写入时按需使用页缓存，事务内验证账户，提交前和交付前复查授权。
    不适用条件：多机一致性或排除外部替换整个账户目录。
    """
    path_for(home)
    try:
        with ExclusiveFileLock(home / LOCK):
            policy = load_policy(home, require_issued=True)
            actor.check(policy)
            db = _open(home, False)
            try:
                if writing:
                    # 只调整本次连接的缓存建议值。让千件批次在提交前尽量少把脏页写回。
                    db.execute("PRAGMA cache_size=-32768")
                else:
                    db.execute("PRAGMA query_only=ON")
                db.execute("BEGIN IMMEDIATE" if writing else "BEGIN")
                rows = db.execute("SELECT format,account FROM vault LIMIT 2").fetchall()
                check(
                    len(rows) == 1 and tuple(rows[0]) == (FORMAT, actor.account),
                    "account",
                )
                yield db, policy
                actor.check(load_policy(home, require_issued=True))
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


def checked(row) -> tuple[dict, dict]:
    """功能名：核对记录及指定版本。适用条件：从同一读事务取得一对原件和版本。
    子功能：校验账户内记录、范围、版本摘要和索引值。不适用条件：代替独立签名或检查未命中行。
    """
    ident, event = loads(row["identity"]), loads(row["entry"])
    check(
        ident["id"] == row["id"]
        and ident["scope"] == row["scope"]
        and ident.get("run") == row["run"]
        and digest([ident, event]) == row["version"]
        and folded(event["title"], event["content"]) == row["folded"],
        "integrity",
    )
    return ident, event


def current(db, actor: Reader, policy, rid: str, *, include_closed=False):
    """功能名：取一条当前版本。适用条件：按稳定编号查受管账本。
    子功能：读取前核对成员上限、导入可见状态和两个编号的撤回。不适用条件：区分越权与不存在。
    """
    row = db.execute(
        "SELECT r.id,r.scope,r.identity,r.run,e.entry,e.version,e.folded,e.seq "
        "FROM records r JOIN revisions e ON e.version=r.latest AND e.id=r.id "
        "WHERE r.id=? AND " + VISIBLE,
        (rid,),
    ).fetchone()
    check(row is not None, "unavailable")
    ident, event = checked(row)
    check(
        available(policy, actor, ident)
        and (include_closed or event["status"] != "withdrawn"),
        "unavailable",
    )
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
) -> tuple[dict, str]:
    """功能名：在同一事务创建原件或追加版本。适用条件：上层已检查对应动作的资格。
    子功能：绑定原始字节和归属，同步追加修订与可用的候选索引，按前版更新末端。
    不适用条件：原地修改正文或自行签发操作权限。
    """
    rid = identity["id"]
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
                original,
                identity.get("run"),
            ),
        )
    entry = revision(actor, action, data, now, previous)
    version = digest([identity, entry])
    values = (rid, version, canonical(entry), folded(entry["title"], entry["content"]))
    if has_state(db):
        inserted = db.execute(
            "INSERT INTO revisions(id,version,entry,folded,state) VALUES(?,?,?,?,?)",
            (*values, entry["status"]),
        )
        record_terms.extend(db, inserted.lastrowid)
    else:
        db.execute(
            "INSERT INTO revisions(id,version,entry,folded) VALUES(?,?,?,?)", values
        )
    changed = db.execute(
        "UPDATE records SET latest=? WHERE id=? AND latest IS ?",
        (version, rid, entry["previous"]),
    )
    check(changed.rowcount == 1, "stale_snapshot")
    return entry, version
