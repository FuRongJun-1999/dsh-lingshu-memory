"""实例的基础读写。恢复副本只允许打开没有中断标记的完整库。"""

from __future__ import annotations

import os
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
FORMAT = "1.1"
FORMAT_SCHEMA = "CREATE TABLE lingshu_format (version TEXT PRIMARY KEY)"
CONTACT_RANGES = "CREATE TABLE contact_ranges (edition TEXT PRIMARY KEY, ranges TEXT NOT NULL)"
SCHEMA = (
    CONTACT_RANGES,
    "CREATE TABLE persona (id TEXT PRIMARY KEY, mode TEXT NOT NULL CHECK(mode IN ('ask','full')), revision INTEGER NOT NULL)",
    "CREATE TABLE jobs (id TEXT PRIMARY KEY, name TEXT NOT NULL, normalized TEXT NOT NULL UNIQUE)",
    "CREATE TABLE conversations (id TEXT PRIMARY KEY, job TEXT NOT NULL, reason TEXT NOT NULL, created TEXT NOT NULL)",
    "CREATE TABLE requests (id TEXT PRIMARY KEY, sid TEXT NOT NULL, job TEXT NOT NULL, area TEXT NOT NULL, "
    "action TEXT NOT NULL, target TEXT, draft TEXT, state TEXT NOT NULL, actor TEXT, created TEXT NOT NULL, "
    "stamp TEXT NOT NULL, revision INTEGER NOT NULL)",
    "CREATE INDEX requests_state ON requests(state,created)",
    "CREATE TABLE decisions (seq INTEGER PRIMARY KEY, action TEXT NOT NULL, ref TEXT NOT NULL, at TEXT NOT NULL)",
)


def _validate_changes(store, previous, changes):
    """功能名：在单人格写入出口复查保护。适用条件：通过原件及预期版本校验后的同锁提交。
    子功能：覆盖直接订正、归档及自动整理。不适用条件：不读取其他实例或决定是否批准。
    """
    from .revisions import Versions
    from ..kernel.protection import enforce
    with catalog(store) as db:
        enforce(Versions.read(db), previous, changes)


def open_clean(
    directory: str | Path, *, create: bool = False, allow_legacy: bool = False
) -> FileStore:
    """功能名：打开唯一人格的正式账本。适用条件：本机绝对路径，首次须指定新建。
    子功能：拒绝混用已有目录，在原 SQLite 内初始化管理表，重开时同时比对清单与人格。
    不适用条件：旧版直接接管、修复损坏表或自动重置授权。
    """
    root = Path(directory)
    check(
        root.is_absolute() and not root.anchor.startswith(("//", "\\\\")), "selection"
    )
    if create:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
    check_directory(root)
    check(not os.path.lexists(root / ".lingshu-restore"), "history_changed")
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
    store = FileStore(root, scope, create=create, logical_limit=64 * 1024 * 1024,
                      validate_changes=_validate_changes)
    with store.lock, _database(root, scope, writing=create, initial=create) as db:
        check(not os.path.lexists(root / ".lingshu-restore"), "history_changed")
        if create:
            for statement in SCHEMA:
                db.execute(statement)
            db.execute("INSERT INTO persona VALUES(?, 'ask', 0)", (scope.owner,))
            mark_current(db)
        check(
            db.execute("SELECT id FROM persona LIMIT 2").fetchall() == [(scope.owner,)],
            "scope",
        )
        if not current_format(db):
            check(allow_legacy, "older_instance")
    return store


def mark_current(db) -> None:
    """功能名：标注当前实例格式。适用条件：新库或已获批准且核对过的独立副本。
    子功能：以独立事务的一部分写入版本。不适用条件：直接标注旧版原件。
    """
    db.execute(FORMAT_SCHEMA)
    db.execute("INSERT INTO lingshu_format VALUES(?)", (FORMAT,))


def current_format(db) -> bool:
    """功能名：核验单人格资料版本。适用条件：已校验库归属。
    子功能：识别无版本标记的 1.0.10，拒绝未知版本。不适用条件：按文件夹名推断。
    """
    if not db.execute(
        "SELECT 1 FROM sqlite_master WHERE name='lingshu_format'"
    ).fetchone():
        return False
    check(
        db.execute("SELECT version FROM lingshu_format LIMIT 2").fetchall()
        == [(FORMAT,)],
        "newer_instance",
    )
    return True


@contextmanager
def catalog(store: FileStore, *, write: bool = False):
    """功能名：在当前实例读写管理信息。适用条件：已核对的单人格账本。
    子功能：共用文件锁和版本目录，验证仅有一份配置，失败由 SQLite 回滚。
    不适用条件：不能持有本事务再发布原件，跨步骤操作要在外层持有同一把锁。
    """
    check(store.scope.project == PROJECT, "scope")
    with store.lock, _database(store.path.parent, store.scope, writing=write) as db:
        check(
            not os.path.lexists(store.path.parent / ".lingshu-restore"),
            "history_changed",
        )
        check_layout(store.path.parent)
        check(
            db.execute("SELECT id FROM persona LIMIT 2").fetchall()
            == [(store.scope.owner,)],
            "scope",
        )
        yield db
