"""仅限同一 Windows 构建在独立目录通过自检后，重新指向损坏程序的受管连接。"""
from __future__ import annotations

from contextlib import ExitStack
from pathlib import Path
import os
import re
import sys

from ..kernel import Rejected
from ..kernel.model import check
from . import assistant
from .connection import default_home
from .durability import check_directory, check_local_file
from .persona_access import private_path


def _personal(root: Path):
    """功能名：列举当前工作台管理的入口位置。适用条件：同一用户的默认库和登记的独立人格。
    子功能：只读目录与标识，不读写记忆或建立实例。不适用条件：不按程序目录扫描其他工作台。
    """
    yield root
    parent = root.with_name(root.name + ".personas")
    if os.path.lexists(parent):
        assistant._directories(parent)
        for group in parent.iterdir():
            members = group / "members"
            if not re.fullmatch("[0-9a-f]{32}", group.name) or not members.exists():
                continue
            assistant._directories(members)
            for child in members.iterdir():
                if re.fullmatch("[0-9a-f]{32}", child.name):
                    assistant._directories(child)
                    yield child / "instance"


def _locations():
    """功能名：确定需要复核的助手文件。适用条件：用户直接点击完整恢复。
    子功能：包括本机实际助手和本工作台独立入口。不适用条件：不搜索任意配置，不重新创建已断开的连接。
    """
    anchor = default_home()
    found = {}
    for host in ("codex", "dsh"):
        for path in assistant._targets(host, anchor):
            if path.is_file():
                found[path] = host
    for root in _personal(anchor):
        for host in ("codex", "dsh"):
            path = private_path(root, host)
            if path.is_file():
                found[path] = host
    return found


def _plan(old: Path):
    """功能名：只更新受管程序路径。适用条件：恢复前原始目录与新程序已核对。
    子功能：复验实例、启动参数、宿主适配、用户原文和既有联想许可。不适用条件：不接管自建服务或恢复已撤销的设置。
    """
    changes = []
    for path, host in sorted(_locations().items()):
        raw = assistant._read(path)
        if not raw or "lingshu-mcp.exe" not in raw:
            continue
        doc = assistant.inspect(host, raw)
        if not doc.managed or Path(doc.entry["command"]) != old / "lingshu-mcp.exe":
            continue
        args = doc.entry["args"]
        root = Path(args[-1])
        check(assistant._same_instance(doc.entry, root, tracked=True), "selection")
        assistant._directories(root)
        check_directory(root)
        check_local_file(root / "journal.json")
        entry = assistant._linked(assistant.host_entry(root, host), path)
        prior = (old / "_internal/lingshu/adapters/dsh_chat.mjs").as_uri()
        after = (Path(sys.executable).parent / "_internal/lingshu/adapters/dsh_chat.mjs").as_uri()
        updated = [after if x == prior and host == "dsh" else x for x in args]
        check(entry["args"] == (assistant._without_revision(updated) if host == "codex" else updated), "selection")
        text = assistant._verified(doc, dict(entry, args=updated), host)
        if host == "dsh":
            assistant._profiles(path.parent)
        changes.append((path, host, raw, text))
    return changes


def _switch(changes) -> int:
    """功能名：一并切换已核对的目标。适用条件：所有连接均可复原。
    子功能：锁定所有文件并逐一重验，失败时逆序还原本次已写的内容。不适用条件：不覆盖其他编辑者的改动。
    """
    applied = []
    with ExitStack() as stack:
        for path, _, raw, _ in changes:
            stack.enter_context(assistant._locked(path))
            check(assistant._read(path) == raw, "stale_snapshot")
        try:
            for item in changes:
                path, host, raw, text = item
                applied.append(item)
                assistant._save(path, raw, text, host)
        except BaseException:
            code = 15
            for path, host, raw, text in reversed(applied):
                try:
                    if assistant._read(path) != raw:
                        assistant._save(path, text, raw, host)
                except (OSError, ValueError, RuntimeError, Rejected):
                    code = 16
            return code
    return 0


def reconnect(old: Path) -> int:
    """功能名：恢复同构建程序的原有助手连接。适用条件：本机独立恢复入口已校验压缩包和两个程序。
    子功能：对照原启动器或原恢复脚本，成功后沿用原库和权限。不适用条件：不同构建、网络路径或人类未管理的服务。
    """
    try:
        new = Path(sys.executable).parent
        check(old.is_absolute() and ".." not in old.parts and not old.anchor.startswith(("//", "\\\\")), "selection")
        assistant._directories(old)
        check_directory(old)
        check(not new.samefile(old), "selection")
        for name in ("恢复完整程序.cmd", "灵枢.exe"):
            path = old / name
            if path.is_file():
                check_local_file(path)
                if path.stat().st_size == (new / name).stat().st_size and path.read_bytes() == (new / name).read_bytes():
                    return _switch(_plan(old))
        return 15
    except (OSError, ValueError, RuntimeError, Rejected, KeyError, TypeError, IndexError):
        return 15
