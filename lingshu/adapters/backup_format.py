"""备份文件的布局、封装和逐项核验，不决定是否交付。"""
from __future__ import annotations

from datetime import datetime
import hashlib
import json
import os
import re
import shutil
from pathlib import Path
from typing import BinaryIO

from ..kernel.model import check, Rejected
from . import backup_seal as seal, originals, renewal_data, upgrade
from .backup_scratch import capacity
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
