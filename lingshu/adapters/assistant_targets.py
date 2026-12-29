"""快捷升级的本机连接位置。只存助手目录与文件系统标识，不保存配置内容。"""
from __future__ import annotations

import os
from pathlib import Path

from ..kernel.ledger import digest
from ..kernel.model import check
from . import transition
from .durability import check_directory

FILES = {"dsh": "cordis.patch.yml", "codex": "config.toml"}


def receipt(root: Path) -> Path | None:
    """功能名：识别快捷升级位置。适用条件：接入、移除或回退时。
    子功能：用实际路径和激活回执区分升级实例与普通实例。不适用条件：不为普通人格创建登记文件。
    """
    if not os.path.lexists(root / "activated.json"):
        return None
    active = root.resolve(strict=True)
    selected = active.parent / "selected.json"
    if active.name.casefold() != "instance" or not os.path.lexists(selected):
        return None
    marker = transition._read(active / "activated.json")
    check(marker.get("plan") == digest(transition._read(active.parent / "upgrade.json")), "history_changed")
    return selected


def _identity(folder: Path) -> list[int]:
    """功能名：核实原助手目录。适用条件：本机操作系统提供文件标识。
    子功能：逐级拒绝链接，区分原目录、改名与另建同名目录。不适用条件：不识别网络路径或跟随目录重定向。
    """
    check(folder.is_absolute() and ".." not in folder.parts and not folder.anchor.startswith(("//", "\\\\")),
          "selection")
    for parent in (*reversed(folder.parents), folder):
        check_directory(parent)
    info = folder.stat()
    check(bool(info.st_ino), "selection")
    return [info.st_dev, info.st_ino]


def matches_directory(folder: Path, recorded: str) -> bool:
    """功能名：核对原目录与已记录路径。适用条件：本机升级前后比对旧位置。
    子功能：Windows 长短名称须同时符合卷、目录标识和规范路径。不适用条件：网络位置、重定向或同名副本。
    """
    if not isinstance(recorded, str):
        return False
    if str(folder) == recorded:
        return True
    if os.name != "nt":
        return False
    try:
        other = Path(recorded)
        if (str(other) != recorded or other.anchor.casefold() != folder.anchor.casefold()
                or ".." in other.parts):
            return False
        return (_identity(other) == _identity(folder)
                and other.resolve(strict=True) == folder.resolve(strict=True))
    except (OSError, ValueError, RuntimeError):
        return False


def registered(selected: dict, host: str) -> dict[Path, list[int]]:
    """功能名：读取已登记的助手位置。适用条件：已核对本机快捷升级回执。
    子功能：固定文件名，只接受该助手的目录和标识。不适用条件：不接受配置文本或外来文件名。
    """
    targets = selected.get("targets", {})
    check(isinstance(targets, dict) and targets.keys() <= FILES.keys(), "integrity")
    saved = targets.get(host, {})
    check(isinstance(saved, dict), "integrity")
    result = {}
    for folder, identity in saved.items():
        path = Path(folder) / FILES[host]
        check(isinstance(identity, list) and len(identity) == 2 and all(type(i) is int for i in identity)
              and path not in result, "integrity")
        result[path] = identity
    return result


def verify(path: Path, identity: list[int] | None, root: Path) -> None:
    """功能名：阻止误用已替换的目录。适用条件：回退时检查当初连接的位置。
    子功能：重验文件系统标识与本机边界。不适用条件：不搜索改名目录，不替换丢失的路径。
    """
    if identity is not None:
        check(not path.parent.is_relative_to(root) and _identity(path.parent) == identity, "selection")


def missing_key(path: Path, identity: list[int] | None, root: Path) -> tuple:
    """功能名：区分原目录消失和暂时不可访问。适用条件：已登记的本机助手目录未找到。
    子功能：核对上一级目录仍可访问，绑定原登记标识和当前父目录标识，供确认后复查。
    不适用条件：不跳过未挂载盘、重定向、同名替换、权限不足或仅设置文件缺失。
    """
    folder = path.parent
    check(identity is not None and not folder.is_relative_to(root) and folder != folder.parent
          and ".." not in folder.parts, "selection")
    parent = _identity(folder.parent)
    try:
        folder.lstat()
    except FileNotFoundError:
        return (*identity, *parent)
    raise OSError("assistant directory available")


def track(root: Path, host: str, path: Path, *, forget: bool = False) -> None:
    """功能名：记录一次已核对的接入位置。适用条件：持有升级锁与目标助手的编辑锁。
    子功能：写入连接前先登记，移除成功后注销。仅在快捷升级的本机定位回执保留目录。
    不适用条件：不接受助手传入的路径，不记录配置正文或写进记忆及导出副本。
    """
    book = receipt(root)
    if book is None:
        return
    data = transition._read(book)
    entries = registered(data, host)
    identity = _identity(path.parent)
    if forget:
        if path not in entries:
            return
        del entries[path]
    elif entries.get(path) == identity:
        return
    else:
        entries[path] = identity
    if "targets" not in data:
        data.update(targets={}, partial=True)
    data["targets"][host] = {str(p.parent): value for p, value in entries.items()}
    transition._write(book, data)
