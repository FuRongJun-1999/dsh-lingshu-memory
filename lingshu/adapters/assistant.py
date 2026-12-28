"""本机工作台的助手接入。只接受固定动作，文件位置与服务命令由本机决定。"""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import sys

from ..kernel import Rejected
from ..kernel.model import check
from .assistant_document import BEGIN, check_profile, inspect
from .connection import configuration
from .dsh_home import web_homes
from .durability import _open_local, atomic_write_text, check_directory


_LIMIT = 2 * 1024 * 1024
_SALT = secrets.token_bytes(32)


def _location(host, root):
    """功能名：定位用户级设置。适用条件：本机默认路径或助手指定的主目录。
    子功能：固定文件名，排除相对路径、实例内路径和网络路径。不适用条件：不搜项目、登录凭据或历史。
    """
    name = "cordis.patch.yml" if host == "dsh" else "config.toml"
    override = os.environ.get(host.upper() + "_HOME", "")
    folder = Path(override).expanduser() if override.strip() else Path.home() / ("." + host)
    if (not folder.is_absolute() or ".." in folder.parts or str(folder).startswith(("\\\\", "//"))
            or folder.is_relative_to(root)):
        raise OSError("invalid assistant home")
    return folder / name


def _directories(folder, create=False):
    """功能名：逐级检查助手目录。适用条件：固定的本地设置路径。
    子功能：拒绝链接，写入时按需建立私有目录。不适用条件：不跟随重定向。
    """
    for part in (*reversed(folder.parents), folder):
        try:
            check_directory(part, missing_ok=not create)
        except FileNotFoundError:
            part.mkdir(mode=0o700, exist_ok=True)
            check_directory(part)


def _read(path):
    """功能名：读取设置快照。适用条件：本机普通文件或首次安装。
    子功能：限制长度，核对文件句柄，保留换行和字节序标记。不适用条件：不打印、不缓存副本。
    """
    _directories(path.parent)
    try:
        fd = _open_local(path, os.O_RDONLY | getattr(os, "O_BINARY", 0))
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "rb") as stream:
        raw = stream.read(_LIMIT + 1)
    if len(raw) > _LIMIT:
        raise ValueError("oversize")
    return raw.decode("utf-8")


def _profiles(folder):
    """功能名：避免重复挂载。适用条件：DSH 可能有单独的桌面、网页或命令行设置。
    子功能：只检查各组合的固定补丁文件。不适用条件：不读取对话、运行日志或自定义程序。
    """
    profiles = folder / "profiles"
    _directories(profiles)
    if profiles.exists():
        for profile in profiles.iterdir():
            if profile.is_dir() and profile.name != "node_modules":
                patch = _read(profile / "cordis.patch.yml")
                if patch:
                    check_profile(patch)


@contextmanager
def _locked(path):
    """功能名：串行编辑单个设置。适用条件：用户点击安装、切换或移除。
    子功能：按 DSH 约定排他创建同名锁，只清理自己取得的文件。不适用条件：不假定其他编辑器会遵守锁。
    """
    _directories(path.parent, True)
    lock = path.with_name(path.name + ".lock")
    fd = _open_local(lock, os.O_CREAT | os.O_WRONLY | os.O_EXCL)
    identity = os.fstat(fd)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(f"{os.getpid()}\n".encode("ascii"))
        yield
    finally:
        if os.path.samestat(identity, lock.lstat()):
            lock.unlink()


def _save(path, old, new, host):
    """功能名：保存已校验的助手设置。适用条件：持有本进程的编辑锁。
    子功能：替换前复核快照与组合冲突，替换后回读。不适用条件：不重试覆盖其他编辑者的变化。
    """
    def verify(stage, _):
        """功能名：核对提交前快照。适用条件：临时文件即将替换原件。
        子功能：发现变动时终止替换。不适用条件：不合并并发编辑。
        """
        if stage == "write:before_replace":
            if host == "dsh":
                _profiles(path.parent)
            if _read(path) != old:
                raise FileExistsError("changed")

    if new is None:
        verify("write:before_replace", None)
        path.unlink()
    else:
        if len(new.encode()) > _LIMIT:
            raise ValueError("oversize")
        atomic_write_text(path, new, durable=False, fault_hook=verify)
    if _read(path) != new:
        raise FileExistsError("changed")


def _stamp(*parts):
    """功能名：绑定本次点击。适用条件：本进程给出的助手选项和确认。
    子功能：区分实例、程序、目标地址和文件快照。不适用条件：不存地址或长期授权。
    """
    return sha256(_SALT + json.dumps(parts, sort_keys=True).encode()).hexdigest()


def _targets(host, root):
    """功能名：汇总可点击的助手。适用条件：用户未指定独立 DSH 主目录时识别已安装的网页版。
    子功能：明确指定时沿用原路径，有多套时按名称分别展示。不适用条件：不猜正在使用哪一套，不向多个位置批量写入。
    """
    default = _location(host, root)
    if host != "dsh" or os.environ.get("DSH_HOME", "").strip():
        return {default: ""}
    found = {folder / default.name: label for folder, label in web_homes(root, _read)}
    if not found:
        return {default: ""}
    _directories(default.parent)
    if default.parent.is_dir():
        found[default] = "系统默认版"
    return found


def _verified(doc, entry, host):
    """功能名：校验新连接。适用条件：灵枢准备添加或替换自身段。
    子功能：反向解析并比对可还原的原文。不适用条件：不修改其他条目。
    """
    new = doc.insert(host, entry)
    check_doc = inspect(host, new)
    if not check_doc.managed or check_doc.entry != entry or check_doc.base != doc.base:
        raise ValueError("cannot verify")
    return new


def _apply(path, host, action, stamp, root, entry):
    """功能名：决定接入动作。适用条件：已生成当前实例的固定启动参数。
    子功能：区分原有服务、换实例和移动目录，变更须核对当前快照。不适用条件：不接管用户自建服务。
    """
    old = _read(path)
    if host == "dsh":
        _profiles(path.parent)
    doc = inspect(host, old)
    if doc.entry is None:
        if action != "connect":
            return {"state": "available"}
    elif not doc.managed:
        return {"state": "existing" if doc.entry == entry else "conflict"}
    else:
        token = _stamp(str(path), old, entry)
        state = "ready" if doc.entry == entry else "elsewhere"
        if state == "elsewhere" and doc.entry["args"][-2:] == ["--instance", str(root)]:
            state = "moved"
        if action in ("connect", "status"):
            return dict(state=state, stamp=token)
        if token != stamp or (action == "disconnect") != (state == "ready"):
            return {"state": "changed"}
    if action == "disconnect":
        new = doc.base
        result = {"state": "available"}
    else:
        new = _verified(doc, entry, host)
        result = dict(state="ready", stamp=_stamp(str(path), new, entry))
    _save(path, old, new, host)
    return result


def _repair_info(default, path, root, entry):
    """功能名：识别可搬回的旧连接。适用条件：默认版是本实例受管连接，独立版尚无连接。
    子功能：绑定两边原文，允许在已写新位置但尚未撤掉旧位置时继续修复。不适用条件：不搬用户自建、被改过或其他人格的连接。
    """
    before, old = _read(default), _read(path)
    source, dest = inspect("dsh", before), inspect("dsh", old)
    if not source.managed or source.entry["args"][-2:] != ["--instance", str(root)]:
        return None
    if dest.entry is not None and not (dest.managed and dest.entry == entry and source.entry != entry):
        return None
    stamp = _stamp(str(default), before, str(path), old, entry)
    return stamp, before, source, old, dest


def _choices(paths, root, entry):
    """功能名：分开反馈每套 DSH。适用条件：识别到独立网页版。
    子功能：只返回短名称和临时凭据，旧连接可修复时明确给出动作。不适用条件：不将设置成功显示为已上线。
    """
    default = _location("dsh", root)
    choices = []
    for path, label in paths.items():
        try:
            result = _apply(path, "dsh", "status", None, root, entry)
            if path != default and default in paths and result["state"] in ("available", "ready"):
                info = _repair_info(default, path, root, entry)
                if info:
                    result = dict(state="repair", stamp=info[0])
        except (ValueError, RecursionError):
            result = {"state": "conflict"}
        except (OSError, RuntimeError):
            result = {"state": "unavailable"}
        choices.append(dict(result, label=label, target=_stamp(str(path), entry)))
    return dict(state="choose", choices=choices)


def _repair(default, path, stamp, root, entry):
    """功能名：按确认修复 DSH 接入。适用条件：持有两把锁，用户选择了独立网页版。
    子功能：先装好并回读目标，再撤掉原受管段，撤销失败时尽量还原目标。不适用条件：不覆盖外部更改，不碰记忆。
    """
    _profiles(default.parent)
    _profiles(path.parent)
    info = _repair_info(default, path, root, entry)
    if not info or info[0] != stamp:
        return {"state": "changed"}
    _, before, source, old, dest = info
    new = _verified(dest, entry, "dsh") if dest.entry is None else old
    if new != old:
        _save(path, old, new, "dsh")
    try:
        _save(default, before, source.base, "dsh")
    except (OSError, ValueError, RecursionError):
        if new != old and _read(default) != source.base:
            _save(path, new, old, "dsh")
        raise
    return {"state": "ready"}


def retire(root: Path) -> None:
    """功能名：回退后移除对应连接。适用条件：用户已确认回退，升级实例已冻结。
    子功能：仅处理灵枢管理且指向本实例的段，逐端加锁复核。中断可重试。
    不适用条件：不改其他人格、未标记配置、被改动的条目或其他助手。
    """
    check((root / "v4-frozen.json").is_file(), "selection")
    for host in ("dsh", "codex"):
        for path in _targets(host, root):
            old = _read(path)
            if not old or BEGIN not in old:
                continue
            doc = inspect(host, old)
            if not doc.managed or doc.entry["args"][-2:] != ["--instance", str(root)]:
                continue
            with _locked(path):
                _save(path, old, doc.base, host)


def setup(root: Path, data: dict) -> dict:
    """功能名：从本机工作台连接助手。适用条件：已校验来源的本地交互。
    子功能：限定宿主和动作，拒绝为已冻结的实例接入，返回状态或短期确认凭据。不适用条件：不接收路径、命令、配置正文或权限选项。
    """
    host, action, stamp = data.get("host"), data.get("action"), data.get("stamp")
    target = data.get("target")
    keys = {"host", "action"}
    check(host in ("dsh", "codex") and action in ("status", "connect", "switch", "disconnect", "repair"),
          "arguments")
    if "target" in data:
        check(host == "dsh" and action != "status" and type(target) is str and len(target) == 64,
              "arguments")
        keys.add("target")
    if action == "repair":
        check(target is not None, "arguments")
    if action in ("switch", "disconnect", "repair"):
        check(type(stamp) is str and len(stamp) == 64, "arguments")
        keys.add("stamp")
    check(set(data) == keys, "arguments")
    try:
        paths = _targets(host, root)
        entry = json.loads(configuration(root))["mcpServers"]["lingshu"]
        path = next(iter(paths))
        if action == "status":
            if paths[path]:
                return _choices(paths, root, entry)
            return _apply(path, host, action, stamp, root, entry)
        if paths[path]:
            path = next((p for p in paths if _stamp(str(p), entry) == target), None)
            if path is None:
                return {"state": "changed"}
        elif target is not None:
            return {"state": "changed"}
        if action != "disconnect" and not getattr(sys, "frozen", False):
            from mcp.server import stdio
            if not stdio.stdio_server:
                raise ImportError
        with ExitStack() as locks:
            default = _location(host, root)
            if action == "repair":
                if path == default or default not in paths:
                    return {"state": "changed"}
                locks.enter_context(_locked(default))
            locks.enter_context(_locked(path))
            if action != "disconnect" and os.path.lexists(root / "v4-frozen.json"):
                return {"state": "unavailable"}
            if paths != _targets(host, root):
                return {"state": "changed"}
            if action == "repair":
                return _repair(default, path, stamp, root, entry)
            return _apply(path, host, action, stamp, root, entry)
    except FileExistsError:
        return {"state": "busy"}
    except (ImportError, Rejected):
        return {"state": "runtime"}
    except (ValueError, RecursionError):
        return {"state": "conflict"}
    except (OSError, RuntimeError):
        return {"state": "unavailable"}
