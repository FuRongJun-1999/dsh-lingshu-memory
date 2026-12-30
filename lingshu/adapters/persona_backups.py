"""本机独立备份。原件、版本目录和侧表一起恢复，连接与其他实例不进备份。"""

from __future__ import annotations

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from ..kernel.model import check
from . import assistant, renewal_data, transition
from .durability import check_directory, check_local_file, ExclusiveFileLock
from .instance import open_instance
from .personas import active_profile, connections, moment, safe_id

FILES = ("originals", "journal.sqlite3", *renewal_data.SIDECARS, "journal.json")
BARRIER = ".lingshu-restore"


def archive(vault, store):
    """功能名：独立快照。适用条件：持有人已选当前实例，调用者持锁。
    子功能：校验全库副本、版本和内容印记，原子登记。不适用条件：不携带宿主连接和其他人格。
    """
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


def replace_files(root, source, stamp):
    """功能名：在写锁内替换备份涉及的文件。适用条件：已保存回退副本。
    子功能：只处理白名单中的正式资料，最后发布清单。不适用条件：不移动锁、恢复标记、连接或其他文件。
    """
    with TemporaryDirectory(dir=root.parent) as folder:
        incoming = Path(folder) / "incoming"
        check(renewal_data.copy(source, incoming) == stamp, "history_changed")
        for key in FILES:
            old, new = root / key, incoming / key
            if os.path.lexists(old):
                if key == "originals":
                    check_directory(old)
                else:
                    check_local_file(old)
                old.rename(Path(folder) / key)
            if new.exists():
                new.rename(old)
        check(renewal_data.stamp(root) == stamp, "integrity")


def recover(root):
    """功能名：恢复中断前的状态。适用条件：开库发现完整的本机回退标记。
    子功能：取得原锁，验证本地副本再恢复，成功前保持阻断。不适用条件：不从用户指定路径恢复。
    """
    marker = root / BARRIER
    with ExclusiveFileLock(root / "journal.lock"):
        if not os.path.lexists(marker):
            return
        check_directory(marker)
        proof = transition._read(marker / "rollback.json")
        source = marker / "data"
        check_directory(source)
        check(
            renewal_data.stamp(source) == proof["stamp"]
            and renewal_data.describe(source, legacy=False)["owner"] == proof["owner"],
            "integrity",
        )
        replace_files(root, source, proof["stamp"])
        with TemporaryDirectory(dir=root.parent) as tmp:
            marker.rename(Path(tmp) / "complete")


def restore(store, vault, box, row):
    """功能名：恢复当前人格。适用条件：已核对同一实例、时间、版本、权限和批准。
    子功能：留存恢复前的永久备份，暂存崩溃回退点，替换失败恢复原数据。不适用条件：不修改其他实例或外部配置。
    """
    root = store.path.parent
    prior = archive(vault, store)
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
            replace_files(root, box / "data", row["stamp"])
        except Exception:
            replace_files(root, marker / "data", prior["stamp"])
            marker.rename(block)
            raise
        marker.rename(block)


def request(directory, store, data):
    """功能名：备份、预览、确认同人格恢复。适用条件：本机管理会话。
    子功能：旧记录自动保留，复验摘要，旧预览和其他人格的恢复均拒绝。不适用条件：不自动切换已连接的助手。
    """
    action = data["action"]
    owner = safe_id(store.scope.owner)
    vault = directory.folder / "archives" / owner
    if action == "history" and len(data) == 1:
        if not os.path.lexists(vault):
            return dict(items=[])
        assistant._directories(vault)
        rows = [
            receipt(item, owner)
            for item in vault.iterdir()
            if len(item.name) == 32 and all(c in "0123456789abcdef" for c in item.name)
        ]
        return dict(items=sorted(rows, key=lambda r: r["at"], reverse=True))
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
        target = open_instance(box / "data")
        check(target.scope.owner == owner, "scope")
        prompt = active_profile(target)["prompt"]
        value = [owner, row, renewal_data.stamp(store.path.parent), prompt]
        if action == "restore_preview":
            return dict(
                summary=row, prompt=prompt, stamp=directory.offer("restore", value)
            )
        directory.accept("restore", value, data)
        check(
            not any(not c.get("unknown") for c in connections(store.path.parent)),
            "disconnect_first",
        )
        restore(store, vault, box, row)
        return dict(open=owner, restored=True)
