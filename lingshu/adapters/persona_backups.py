"""本机独立备份。原件、版本目录和侧表一起恢复，连接与其他实例不进备份。"""

from __future__ import annotations

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from ..kernel.model import check, Rejected
from . import assistant, renewal_data, transition, backup_access
from .durability import check_directory, check_local_file
from .persona_recovery import BARRIER, replace_files
from .instance_data import open_clean
from .persona_catalog import active_profile, connections, moment, safe_id

def archive(vault, store):
    """功能名：独立快照。适用条件：持有人已选当前实例，调用者持锁。
    子功能：校验全库副本、版本和内容印记，原子登记。不适用条件：不携带宿主连接和其他人格。
    """
    backup_access.require(store)
    assistant._directories(vault, create=True)
    ident = uuid4().hex
    with TemporaryDirectory(dir=vault) as tmp:
        box = Path(tmp) / "copy"
        raw = renewal_data.copy(store.path.parent, box / "data")
        info = renewal_data.describe(box / "data", legacy=False)
        check(
            info["owner"] == store.scope.owner
            and renewal_data.stamp(box / "data") == raw,
            "integrity",
        )
        row = dict(
            id=ident,
            owner=store.scope.owner,
            at=moment(),
            batches=info["batches"],
            pending=info["pending"],
            mode=info["mode"],
            stamp=raw,
        )
        transition._write(box / "receipt.json", row)
        box.rename(vault / ident)
    return row


def receipt(box, owner):
    """功能名：复核备份归属。适用条件：管理目录中本人格的副本。
    子功能：拒绝路径重定向、错库和错编号。不适用条件：不接受外带任意归档。
    """
    assistant._directories(box)
    row = transition._read(box / "receipt.json")
    check(row["id"] == box.name and row["owner"] == owner, "integrity")
    return row


def restore(store, vault, box, row, *, source=None, before=None, register=None):
    """功能名：恢复当前人格。适用条件：已核对同一实例、时间、版本、权限和批准。
    子功能：留存恢复前的永久备份，暂存崩溃回退点，替换失败恢复原数据。不适用条件：不修改其他实例或外部配置。
    """
    backup_access.require(store)
    root = store.path.parent
    prior = archive(vault, store)
    check(before is None or prior["stamp"] == before, "history_changed")
    backup = vault / prior["id"]
    check(receipt(backup, prior["owner"]) == prior
          and renewal_data.stamp(backup / "data") == prior["stamp"], "backup_changed")
    marker = root / BARRIER
    check(not os.path.lexists(marker), "history_changed")
    with TemporaryDirectory(dir=vault) as tmp:
        block = Path(tmp) / "rollback"
        check(
            renewal_data.copy(root, block / "data") == prior["stamp"], "history_changed"
        )
        transition._write(block / "rollback.json", prior)
        block.rename(marker)
        try:
            replace_files(root, source or box / "data", row["stamp"])
            if register:
                register(store)
        except Exception:
            replace_files(root, marker / "data", prior["stamp"])
            marker.rename(block)
            raise
        marker.rename(block)
    return prior


def locations(root: Path, vault: Path) -> dict:
    """功能名：列出当前资料的明文范围。适用条件：持有人打开本机备份页。
    子功能：仅列出工作库和本次管理目录可核实的附属件。不适用条件：不扫描宿主日志和外部同步目录。
    """
    from .backup_scratch import scratch

    parts = []
    names = ("记忆原件", "资料库和索引", "资料库标识", "导航记录", "检索活动", "继承的人格原文")
    files = ("originals", "journal.sqlite3", "journal.json", *renewal_data.SIDECARS)
    for label, name in zip(names, files, strict=True):
        path = root / name
        try:
            path.lstat()
            if name == "originals":
                check_directory(path)
            else:
                check_local_file(path)
            present = True
        except FileNotFoundError:
            present = False
        except OSError:
            present = None
        parts.append(dict(label=label, path=str(path), present=present))
    try:
        temporary = str(scratch(create=False))
    except (KeyError, OSError, Rejected):
        temporary = None
    return dict(work=str(root), backups=str(vault), parts=parts, temporary=temporary)


def request(directory, store, data):
    """功能名：备份、预览、确认同人格恢复。适用条件：本机管理会话。
    子功能：旧记录自动保留，复验摘要，旧预览和其他人格的恢复均拒绝。不适用条件：不自动切换已连接的助手。
    """
    backup_access.require(store)
    action = data["action"]
    owner = safe_id(store.scope.owner)
    vault = directory.folder / "archives" / owner
    from . import backup_delivery
    if action in ("backup_recheck", "backup_discard"):
        check(set(data) == {"action", "id", "confirmed"} and data["confirmed"] is True, "arguments")
        return backup_delivery.reconcile(store, safe_id(data["id"]), discard=action == "backup_discard")
    if action == "history" and len(data) == 1:
        exports = backup_delivery.history(owner)
        from . import persona_registry
        places = locations(store.path.parent, vault)
        try:
            places["known"] = persona_registry.entries(owner)
        except (RuntimeError, OSError, KeyError, ValueError, TypeError, Rejected):
            places["known"] = [dict(state="unknown", path="", primary=False)]
        extra = dict(summary=backup_access.summary(store, directory), capabilities=backup_access.capabilities())
        if not os.path.lexists(vault):
            return dict(items=[], places=places, exports=exports, **extra)
        assistant._directories(vault)
        rows = [
            receipt(item, owner)
            for item in vault.iterdir()
            if len(item.name) == 32 and all(c in "0123456789abcdef" for c in item.name)
        ]
        return dict(items=sorted(rows, key=lambda r: r["at"], reverse=True), places=places, exports=exports, **extra)
    with store.lock:
        if action == "backup" and len(data) == 1:
            return archive(vault, store)
        check(
            action in ("restore", "restore_preview")
            and set(data)
            == {"action", "id"}
            | ({"stamp", "confirmed"} if action == "restore" else set()),
            "arguments",
        )
        box = vault / safe_id(data["id"])
        row = receipt(box, owner)
        check_directory(box / "data")
        check(renewal_data.stamp(box / "data") == row["stamp"], "history_changed")
        target = open_clean(box / "data")
        check(target.scope.owner == owner, "scope")
        prompt = active_profile(target)["prompt"]
        value = [owner, row, renewal_data.stamp(store.path.parent), prompt]
        if action == "restore_preview":
            return dict(
                summary=row, prompt=prompt, backups=str(vault), stamp=directory.offer("restore", value)
            )
        directory.accept("restore", value, data)
        check(
            not any(not c.get("unknown") for c in connections(store.path.parent)),
            "disconnect_first",
        )
        restore(store, vault, box, row)
        return dict(open=owner, restored=True)
