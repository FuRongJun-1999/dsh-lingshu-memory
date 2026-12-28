"""单人格实例复用工作台的原件、清单、SQLite 版本目录和同一把文件锁。"""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from ..kernel import Scope
from ..kernel.ledger import loads
from ..kernel.model import check
from .durability import check_directory, check_local_file
from .journal import FileStore, MAX_BYTES, _marker, check_layout
from .journal_documents import _database

PROJECT = "lingshu-persona-v1"
SCHEMA = (
    "CREATE TABLE persona (id TEXT PRIMARY KEY, mode TEXT NOT NULL CHECK(mode IN ('ask','full')), revision INTEGER NOT NULL)",
    "CREATE TABLE jobs (id TEXT PRIMARY KEY, name TEXT NOT NULL, normalized TEXT NOT NULL UNIQUE)",
    "CREATE TABLE conversations (id TEXT PRIMARY KEY, job TEXT NOT NULL, reason TEXT NOT NULL, created TEXT NOT NULL)",
    "CREATE TABLE requests (id TEXT PRIMARY KEY, sid TEXT NOT NULL, job TEXT NOT NULL, area TEXT NOT NULL, "
    "action TEXT NOT NULL, target TEXT, draft TEXT, state TEXT NOT NULL, actor TEXT, created TEXT NOT NULL, "
    "stamp TEXT NOT NULL, revision INTEGER NOT NULL)",
    "CREATE INDEX requests_state ON requests(state,created)",
    "CREATE TABLE decisions (seq INTEGER PRIMARY KEY, action TEXT NOT NULL, ref TEXT NOT NULL, at TEXT NOT NULL)",
)


def open_instance(directory: str | Path, *, create: bool = False) -> FileStore:
    """功能名：打开唯一人格的正式账本。适用条件：本机绝对路径，首次须指定新建。
    子功能：拒绝混用已有目录，在原 SQLite 内初始化管理表，重开时同时比对清单与人格。
    不适用条件：旧版直接接管、修复损坏表或自动重置授权。
    """
    root = Path(directory)
    check(root.is_absolute() and not root.anchor.startswith(("//", "\\\\")), "selection")
    if create:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
    check_directory(root)
    if create:
        check(not any(root.iterdir()), "not_empty")
        scope = Scope(PROJECT, uuid4().hex)
    else:
        marker = root / "journal.json"
        check_local_file(marker)
        check(marker.is_file(), "missing_journal")
        data = loads(_marker(marker, None, MAX_BYTES))
        check(isinstance(data, dict) and isinstance(data.get("scope"), dict), "scope")
        check(data["scope"].get("project") == PROJECT, "migration_required")
        scope = Scope(PROJECT, data["scope"].get("owner"))
    store = FileStore(root, scope, create=create, logical_limit=64 * 1024 * 1024)
    with store.lock, _database(root, scope, writing=create, initial=create) as db:
        if create:
            for statement in SCHEMA:
                db.execute(statement)
            db.execute("INSERT INTO persona VALUES(?, 'ask', 0)", (scope.owner,))
        check(db.execute("SELECT id FROM persona LIMIT 2").fetchall() == [(scope.owner,)], "scope")
    return store


@contextmanager
def catalog(store: FileStore, *, write: bool = False):
    """功能名：在当前实例读写管理信息。适用条件：已核对的单人格账本。
    子功能：共用文件锁和版本目录，验证仅有一份配置，失败由 SQLite 回滚。
    不适用条件：不能持有本事务再发布原件，跨步骤操作要在外层持有同一把锁。
    """
    check(store.scope.project == PROJECT, "scope")
    with store.lock, _database(store.path.parent, store.scope, writing=write) as db:
        check_layout(store.path.parent)
        check(db.execute("SELECT id FROM persona LIMIT 2").fetchall() == [(store.scope.owner,)], "scope")
        yield db
