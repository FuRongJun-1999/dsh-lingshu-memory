"""本机暂停开关和资料操作门槛。入口与执行都检查同一份人格设置。"""
from __future__ import annotations

import os
from pathlib import Path
from datetime import UTC, datetime

from ..kernel.ledger import loads
from ..kernel.builtin_parts import PARTS
from ..kernel.model import check, keys, Rejected
from .instance_data import catalog, open_clean


def settings(db):
    """功能名：读取实例开关。适用条件：已打开实例目录。
    子功能：未设置过的兼容旧试用包使用初始值。不可解析的设置拒绝使用。
    不适用条件：不影响旧个人库。
    """
    row = db.execute("SELECT ref FROM decisions WHERE action='configure' ORDER BY seq DESC LIMIT 1").fetchone()
    if row is None:
        return False, tuple(PARTS), 0
    value = loads(row[0])
    check(isinstance(value, dict) and type(value.get("paused")) is bool and type(value.get("enabled")) is list
          and type(value.get("version")) is int and value["version"] > 0, "integrity")
    names = tuple(value["enabled"])
    check(keys(names) and set(names) <= PARTS.keys(), "unknown_part")
    return value["paused"], names, value["version"]


def require(store, expected=None):
    """功能名：复查当前库是否允许操作。适用条件：准备、执行与交付前。
    子功能：暂停后即使恢复也不能沿用旧操作。不适用条件：不用于撤销正在收尾的成套写入。
    """
    if store is None:
        return None
    with catalog(store) as db:
        paused, _, version = settings(db)
    check(not paused, "paused")
    stamp = (store.scope.owner, version)
    check(expected is None or stamp == expected, "stale_settings")
    return stamp


def known(owner, current=None, expected=None):
    """功能名：从启动页核对本机现用人格。适用条件：已解出所属编号或已选本机文件夹。
    子功能：已知工作库暂停时不继续核验或切换。外来静态快照原本暂停则在新机启用后仍暂停。
    不适用条件：不借文件内容替其他工作库更改暂停状态。
    """
    from . import persona_registry
    if current and current.scope.owner == owner:
        return require(current, expected)
    row = persona_registry.load(owner)
    if not row:
        check(expected is None, "stale_settings")
        return None
    check(persona_registry.state(row["main"], owner) == "present", "backup_entry")
    store = open_clean(Path(row["main"]["path"]))
    check(store.scope.owner == owner, "scope")
    return require(store, expected)


def windows():
    """功能名：核实本机账户保护入口。适用条件：准备向持有人呈现选项。
    子功能：只在 Windows 加载系统保护入口。不适用条件：不发起加解密或检测其他账户。
    """
    if os.name != "nt":
        return False
    try:
        from ctypes import WinDLL
        api = WinDLL("crypt32")
        return bool(api.CryptProtectData and api.CryptUnprotectData)
    except (ImportError, AttributeError, OSError):
        return False


def capabilities():
    """功能名：按本机情况列出可用方式。适用条件：持有人主动进入备份页。
    子功能：核对封装组件和系统账户能力。不适用条件：不尝试写入设备或改为明文。
    """
    from . import backup_seal
    try:
        backup_seal.provider()
    except Rejected:
        return dict(portable=False, account=False)
    return dict(portable=True, account=windows())


def summary(store, directory=None):
    """功能名：备份前核对范围。适用条件：持有人本机已确定单个工作库。
    子功能：分开记忆原件、可见历史和待审批数，逐次获取人格名及编号。不适用条件：不以缺项代替零。
    """
    from . import backup_scope
    from .persona_catalog import active_profile, suggested
    with store.lock:
        require(store)
        owner = store.scope.owner
        profile = active_profile(store)
        name = (directory.member(owner)["name"] if directory and owner != directory.anchor.scope.owner
                else suggested(profile["prompt"]))
        with catalog(store) as db:
            pending, = db.execute("SELECT count(*) FROM requests WHERE state='pending'").fetchone()
        try:
            view = backup_scope.snapshot(store, datetime.now(UTC))
            active = sum(not view.editions[k].archived for k in view.live)
            versions = len(view.history)
        except (OSError, ValueError, TypeError, RuntimeError, Rejected):
            active = versions = None
        return dict(owner=owner, name=name, active=active, versions=versions, pending=pending, version=profile["version"])


def label(info):
    """功能名：组合面向持有人的短摘要。适用条件：系统文件对话框和工作台核对。
    子功能：同名加编号，统计失败明确说明。不适用条件：不显示凭据。
    """
    total = "数量未核实" if info["active"] is None else f"现行 {info['active']} 条"
    return f"{info['name']} · {info['owner'][-6:]} · {total} · 待批 {info['pending']} 条"
