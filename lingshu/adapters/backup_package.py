"""单人格离线备份。白名单清单和原件一同封装，不读取包内指定的外部地址。"""

from __future__ import annotations

from contextlib import closing
import os
import sqlite3
from pathlib import Path
from tempfile import TemporaryFile
from uuid import uuid4

from ..kernel.model import check
from .backup_jobs import checkpoint
from . import backup_scope, backup_access, backup_format
from . import backup_places, backup_seal as seal, renewal_data, upgrade
from .backup_scratch import Residue, Staging, capacity, scratch
from . import backup_delivery as delivery
from .durability import check_local_file
from .persona_catalog import moment

from .backup_format import (
    MAX_LIST as MAX_LIST, MAX_FILES as MAX_FILES, REQUIRED as REQUIRED,
    canonical as canonical, inspect as inspect, valid_file as valid_file, inventory as inventory,
    pack as pack, unpack as unpack,
)


def structures(exporting: bool) -> dict[str, str]:
    """功能名：固定当前离线包支持的业务结构。适用条件：外部文件或本机工作库。
    子功能：逐表、逐列、约束和显式索引核对，复用主库的结构声明。不适用条件：不执行外部声明或推测其他版本。
    """
    from . import desk_receipts, drafts, instance_data, notifications, revisions

    statements = [
        *instance_data.SCHEMA, instance_data.FORMAT_SCHEMA, *revisions._SCHEMA,
        desk_receipts._CREATE, drafts._TABLE, drafts._LINKS,
        "CREATE TABLE workspace(binding TEXT NOT NULL)",
        "CREATE TABLE batches(key TEXT PRIMARY KEY, entry BLOB NOT NULL) WITHOUT ROWID",
        "CREATE TABLE host_chats (origin TEXT PRIMARY KEY, anchor TEXT NOT NULL, "
        "salt BLOB NOT NULL, sid TEXT UNIQUE NOT NULL, host TEXT NOT NULL)",
        "CREATE TABLE work_scenes (sid TEXT PRIMARY KEY, task TEXT NOT NULL,"
        "audience TEXT NOT NULL, limitation TEXT NOT NULL, seq INTEGER NOT NULL)",
        "CREATE TABLE work_corrections (sid TEXT, scene TEXT, role TEXT NOT NULL,"
        "via TEXT NOT NULL, PRIMARY KEY(sid,scene))",
        "CREATE TABLE draft_approvals (request TEXT PRIMARY KEY, first TEXT, at TEXT NOT NULL, "
        "delta TEXT NOT NULL, version TEXT NOT NULL)",
        "CREATE TABLE restricted_source (home TEXT, owner TEXT, policy TEXT, history TEXT)",
        "CREATE TABLE restricted_history (id TEXT, version TEXT PRIMARY KEY, identity TEXT, event TEXT)",
    ]
    if exporting:
        statements += [notifications._TABLE, "CREATE TABLE search_frames(batch TEXT PRIMARY KEY, "
                       "packed BLOB NOT NULL, receipt BLOB NOT NULL) WITHOUT ROWID"]
    expected = {}
    for stmt in statements:
        sql = stmt.replace(" IF NOT EXISTS", "", 1)
        name = sql.split("(", 1)[0].split()[2]
        expected[name] = sql
    return expected


def tables(db, *, exporting: bool) -> set[str]:
    """功能名：限制单人格数据的结构。适用条件：本机导出与独立恢复。
    子功能：接受明确的表结构、自动索引和必要的业务索引，排除触发器与视图。不适用条件：不解释旧版任意数据库。
    """
    expected = structures(exporting)
    entries = set()
    for kind, name, table, sql in db.execute("SELECT type,name,tbl_name,sql FROM sqlite_schema"):
        if kind == "index" and sql is None:
            check(table in expected and name.startswith("sqlite_autoindex_" + table + "_"), "backup_format")
            continue
        check(name in expected and expected[name] == sql and kind in ("table", "index")
              and sql.startswith("CREATE " + kind.upper() + " "), "backup_format")
        if kind == "table":
            check(table == name, "backup_format")
            entries.add(name)
    check({"workspace", "batches", "persona", "jobs", "conversations", "requests",
           "decisions", "lingshu_format"} <= entries, "backup_format")
    check(not db.execute("SELECT 1 FROM requests WHERE state='publishing' LIMIT 1").fetchone(), "stop_writers")
    if "work_publishing" in entries:
        check(not db.execute("SELECT 1 FROM work_publishing LIMIT 1").fetchone(), "stop_writers")
    return entries


def scrub(folder: Path, *, owner_for=None) -> dict:
    """功能名：去除原设备的解锁材料。适用条件：已逐文件核实的独占明文副本。
    子功能：保留作者和拒绝旧聊天所需来源摘要，清空原设备凭据、临时查询、日志和索引。不适用条件：不操作活动库或旧快照。
    """
    path = folder / "journal.sqlite3"
    check_local_file(path)
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA temp_store=MEMORY")
        db.execute("PRAGMA secure_delete=ON")
        entries = tables(db, exporting=True)
        backup_scope.history(db, entries)
        with db:
            db.execute("UPDATE decisions SET ref='' WHERE action='codex_link'")
        before = renewal_data.describe(folder, legacy=False)
        with db:
            if "host_chats" in entries:
                db.execute("UPDATE host_chats SET salt=x'',anchor=''")
            if "desk_saves" in entries:
                db.execute("UPDATE desk_saves SET ticket=''")
            if "contact_ranges" in entries:
                db.execute("DELETE FROM contact_ranges")
            backup_scope.clear_caches(db)
        checked = backup_scope.validate(db, tables(db, exporting=False))
        db.execute("VACUUM")
    checked["signals"] = backup_scope.usage(folder, exporting=True, owner_for=owner_for)
    check(renewal_data.describe(folder, legacy=False) == before, "history_changed")
    return backup_scope.summary(folder, checked)


def deliver(source: Path, path: Path, created=None) -> None:
    """功能名：提交同目录的密封准备件。适用条件：整套内容已核验。
    子功能：保留独立的交付故障测试点，复核已有文件。不适用条件：不复制解密后的内容。
    """
    delivery.publish(source, path, created)


def export(store, path: Path, recovery: Path | None = None, created=None, *, batch=None, migration=False, owner_for=None) -> dict:
    """功能名：导出本机账户或配套文件保护的单人格包。适用条件：本机持有人通过桌面选定目标。
    子功能：锁内冻结，锁外封装、重新解密、核对清单及目标读回。不适用条件：不执行恢复、联网或替换原件。
    """
    expected = backup_access.require(store)
    check(recovery is not None or backup_access.windows(), "backup_windows")
    seal.provider()
    root = store.path.parent
    home = scratch()
    kind = "account" if recovery is None else "portable"
    if recovery is not None:
        seal.separate(path, recovery)
    for target in [path] if recovery is None else [path, recovery]:
        seal.local(target)
        check(not target.resolve().is_relative_to(root.resolve())
              and not target.resolve().is_relative_to(home.resolve()), "backup_location")
        check(not os.path.lexists(target), "backup_exists")
    destination = path.parent.stat()
    key_target = recovery.parent.stat() if recovery is not None else None
    checkpoint("snapshot")
    result = None
    try:
        with Staging("export") as stage:
            result = _prepare(store, path, recovery, created, batch or uuid4().hex, root, kind, destination, key_target, stage, migration, expected, owner_for)
    except Residue as exc:
        if result is None:
            raise
        return dict(result, cleanup="pending", leftover=exc.area)
    return dict(result, cleanup="complete")


def _prepare(store, path, recovery, created, batch, root, kind, destination, key_target, stage, migration, expected, owner_for):
    """功能名：在交付前备齐两个目标。适用条件：正在独占本批次暂存区。
    子功能：锁内取得一致副本，锁外清理、密封、核验和交付。不适用条件：不把单件写成当整套可用。
    """
    area = stage.path
    copy = area / "data"
    box = area / "sealed"
    with store.lock:
        backup_access.require(store, expected)
        files = [*upgrade._files(root), *renewal_data._extras(root)]
        size = sum(file.stat().st_size for file in files)
        check(size < seal.MAX_ARCHIVE and len(files) <= backup_format.MAX_FILES, "backup_size")
        capacity(area, 3 * size + 4096 * len(files) + 1024**2)
        capacity(path.parent, size + 512 * len(files) + 65536)
        if recovery is not None:
            capacity(recovery.parent, 4096)
        at = moment()
        stamp = renewal_data.copy(root, copy)
    stage.checkpoint()
    checkpoint("pack")
    check(renewal_data.stamp(copy) == stamp, "history_changed")
    backup_access.require(store, expected)
    summary = scrub(copy, owner_for=owner_for)
    stage.checkpoint()
    backup_access.require(store, expected)
    row = delivery.Delivery.begin(store.scope.owner, batch, at, path, recovery, area)
    with TemporaryFile(dir=area) as plain:
        original = pack(copy, plain, kind, at=at, migration=migration)
        check(original["overview"]["owner"] == store.scope.owner, "history_changed")
        stage.verify()
        checkpoint("seal")
        backup_access.require(store, expected)
        seal.seal(plain, box, row.parts.get("key"), key_target=key_target)
    stage.checkpoint()
    if recovery is not None:
        row.prepared("key")
    checkpoint("verify")
    backup_access.require(store, expected)
    with TemporaryFile(dir=area) as verified:
        seal.unseal(box, verified, row.parts.get("key"))
        check(unpack(verified, kind) == original, "backup_invalid")
    stage.verify()
    check_local_file(box)
    check(os.path.samestat(destination, path.parent.stat()), "backup_location")
    if recovery is not None:
        seal.separate(path, recovery)
        check(os.path.samestat(key_target, recovery.parent.stat()), "backup_location")
    capacity(path.parent, box.stat().st_size)
    backup_access.require(store, expected)
    delivery.prepare(box, row.parts["box"])
    row.prepared("box")
    backup_places.remember(store)
    return dict(row.commit(stage, created, access=(store, expected), deliver=deliver), summary=summary,
                snapshot=stamp, migration=migration)
