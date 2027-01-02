"""单人格离线备份。白名单清单和原件一同封装，不读取包内指定的外部地址。"""

from __future__ import annotations

from contextlib import closing
from datetime import datetime
import hashlib
import json
import os
import re
import shutil
import sqlite3
from pathlib import Path
from tempfile import TemporaryFile
from typing import BinaryIO
from uuid import uuid4

from ..kernel.model import check, Rejected
from .backup_jobs import checkpoint
from . import backup_scope, backup_access
from . import backup_places, backup_seal as seal, originals, renewal_data, upgrade
from .backup_scratch import Residue, Staging, capacity, scratch
from . import backup_delivery as delivery
from .durability import check_local_file
from .persona_catalog import moment
from .persona_status import directories

MAX_LIST = 32 * 1024**2
MAX_FILES = 120_000
REQUIRED = {"journal.json", "journal.sqlite3"}


def canonical(value: dict) -> bytes:
    """功能名：固定清单表示。适用条件：由本机生成或已解密的清单。
    子功能：排序、严格数字与唯一写法。不适用条件：不作为独立来源签名。
    """
    return json.dumps(value, separators=(",", ":"), allow_nan=False, sort_keys=True).encode("ascii")


def valid_file(name: str, size: int) -> None:
    """功能名：核对记录文件范围。适用条件：写出和解开清单前。
    子功能：按原件分桶、分片和完整摘要重建相对地址。不适用条件：无链接、设备或自由子目录。
    """
    check(type(name) is str and type(size) is int and 0 < size <= seal.MAX_ARCHIVE, "backup_invalid")
    if name in REQUIRED:
        check(name != "journal.json" or size <= upgrade.MAX_BYTES, "backup_size")
    elif name in renewal_data.SIDECARS:
        check(size <= 64 * 1024**2, "backup_size")
    else:
        parts = name.split("/")
        check(len(parts) == 4 and parts[3].endswith(".md"), "backup_invalid")
        key = parts[3][:-3]
        originals.check_address(parts[1], key, size)
        check(name == originals.location(parts[1], key).as_posix(), "backup_invalid")


# 只包含单人格实例。检索列可从原件重建，旧聊天和界面回执只保留历史依据。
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


def scrub(folder: Path) -> dict:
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
    checked["signals"] = backup_scope.usage(folder, exporting=True)
    check(renewal_data.describe(folder, legacy=False) == before, "history_changed")
    return backup_scope.summary(folder, checked)


def inventory(folder: Path, kind: str) -> dict:
    """功能名：记录可恢复的私有清单。适用条件：独占的副本，工作库已释放锁。
    子功能：核对账本、归属、请求、逐文件地址及内容。不适用条件：不携带连接配置和其他人格。
    """
    overview = renewal_data.describe(folder, legacy=False)
    files = {}
    for path in (*upgrade._files(folder), *renewal_data._extras(folder)):
        name = path.relative_to(folder).as_posix()
        with seal.reader(path) as file:
            size = os.fstat(file.fileno()).st_size
            valid_file(name, size)
            files[name] = [size, hashlib.file_digest(file, "sha256").hexdigest()]
    return dict(format=1, kind=kind, at=moment(), files=files, overview=overview)


def inspect(data: dict, kind: str) -> int:
    """功能名：拒绝未知和过量内容。适用条件：清单已完整解密或准备导出。
    子功能：验证字段、相对文件名、数量、摘要和总量。不适用条件：未解密时不得据此分配外部路径。
    """
    check(type(data) is dict and set(data) - {"migration"} == {"format", "kind", "at", "files", "overview"}
          and ("migration" not in data or kind == "portable" and data["migration"] is True)
          and type(data["format"]) is int and data["format"] == 1 and data["kind"] == kind
          and type(data["overview"]) is dict and type(data["at"]) is str
          and re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00", data["at"]), "backup_format")
    try:
        datetime.fromisoformat(data["at"])
    except ValueError:
        raise Rejected("backup_format") from None
    files = data["files"]
    check(type(files) is dict and REQUIRED <= files.keys() and len(files) <= MAX_FILES, "backup_size")
    total = 0
    for name, fields in files.items():
        check(type(fields) is list and len(fields) == 2 and type(fields[1]) is str
              and re.fullmatch("[0-9a-f]{64}", fields[1]), "backup_invalid")
        valid_file(name, fields[0])
        total += fields[0]
    check(total < seal.MAX_ARCHIVE, "backup_size")
    return total


def pack(folder: Path, payload: BinaryIO, kind: str, *, at=None, migration=False) -> dict:
    """功能名：流式整理固定顺序的原件。适用条件：独立副本。
    子功能：限制清单与总大小，写入明文仅限本机临时句柄。不适用条件：不能把临时内容交给外部位置。
    """
    data = inventory(folder, kind)
    if at:
        data["at"] = at
    if migration:
        data["migration"] = True
    total = inspect(data, kind)
    head = canonical(data)
    check(len(head) <= MAX_LIST and total + len(head) + 4 < seal.MAX_ARCHIVE, "backup_size")
    payload.write(len(head).to_bytes(4, "big") + head)
    for name in sorted(data["files"]):
        with seal.reader(folder / name) as file:
            shutil.copyfileobj(file, payload, seal.BUFFER)
    check(payload.tell() == 4 + len(head) + total, "history_changed")
    return data


def unpack(payload: BinaryIO, kind: str, destination: Path | None = None) -> dict:
    """功能名：逐件验证解密结果。适用条件：完整认证成功的私有临时流。
    子功能：先检查全部地址和长度，逐件核对，不接受重复键、额外字节或旧目录。不适用条件：不启用工作库。
    """
    length = int.from_bytes(payload.read(4), "big")
    check(0 < length <= MAX_LIST, "backup_format")
    raw = payload.read(length)
    try:
        data = json.loads(raw)
        check(canonical(data) == raw, "backup_invalid")
    except (ValueError, RecursionError, OverflowError):
        raise Rejected("backup_invalid") from None
    total = inspect(data, kind)
    check(payload.seek(0, os.SEEK_END) == total + length + 4, "backup_invalid")
    payload.seek(length + 4)
    if destination is not None:
        directories(destination.parent)
        capacity(destination.parent, total + len(data["files"]) * 4096)
        destination.mkdir(mode=0o700)
    for name, (size, expected) in data["files"].items():
        out = None
        if destination is not None:
            path = destination / name
            directories(path.parent, create=True)
            out = seal.writer(path)
        digest = hashlib.sha256()
        try:
            while size:
                block = payload.read(min(size, seal.BUFFER))
                check(block, "backup_invalid")
                size -= len(block)
                digest.update(block)
                if out:
                    out.write(block)
            check(digest.hexdigest() == expected, "backup_invalid")
        finally:
            if out:
                out.close()
    return data


def deliver(source: Path, path: Path, created=None) -> None:
    """功能名：提交同目录的密封准备件。适用条件：整套内容已核验。
    子功能：保留独立的交付故障测试点，复核已有文件。不适用条件：不复制解密后的内容。
    """
    delivery.publish(source, path, created)


def export(store, path: Path, recovery: Path | None = None, created=None, *, batch=None, migration=False) -> dict:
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
            result = _prepare(store, path, recovery, created, batch or uuid4().hex, root, kind, destination, key_target, stage, migration, expected)
    except Residue as exc:
        if result is None:
            raise
        return dict(result, cleanup="pending", leftover=exc.area)
    return dict(result, cleanup="complete")


def _prepare(store, path, recovery, created, batch, root, kind, destination, key_target, stage, migration, expected):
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
        check(size < seal.MAX_ARCHIVE and len(files) <= MAX_FILES, "backup_size")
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
    summary = scrub(copy)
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
    return dict(row.commit(stage, created, access=(store, expected)), summary=summary,
                snapshot=stamp, migration=migration)
