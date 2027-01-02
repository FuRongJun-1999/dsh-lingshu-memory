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
from . import assistant_targets, transition
from .assistant_document import check_profile, inspect
from .connection import configuration
from .dsh_home import web_homes
from .durability import ExclusiveFileLock, _open_local, atomic_write_text
from .persona_status import directories as _directories


_LIMIT = 2 * 1024 * 1024
_SALT = secrets.token_bytes(32)


def _location(host, root):
    """功能名：定位用户级设置。适用条件：本机默认路径或助手指定的主目录。
    子功能：固定文件名，排除相对路径、实例内路径和网络路径。不适用条件：不搜项目、登录凭据或历史。
    """
    name = assistant_targets.FILES[host]
    override = os.environ.get(host.upper() + "_HOME", "")
    folder = Path(override).expanduser() if override.strip() else Path.home() / ("." + host)
    if (not folder.is_absolute() or ".." in folder.parts or str(folder).startswith(("\\\\", "//"))
            or folder.is_relative_to(root)):
        raise OSError("invalid assistant home")
    return folder / name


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


def _profiles(folder, *, retiring=None):
    """功能名：避免重复挂载。适用条件：DSH 可能有单独的桌面、网页或命令行设置。
    子功能：只检查各组合的固定补丁，回退时保留已核实属于其他人格的服务。不适用条件：不读取对话、运行日志或自定义程序。
    """
    if folder.parent.name == "profiles":
        shared = _read(folder.parent.parent / "cordis.patch.yml")
        if shared:
            check_profile(shared)
    profiles = folder / "profiles"
    _directories(profiles)
    if profiles.exists():
        for profile in profiles.iterdir():
            if profile.is_dir() and profile.name != "node_modules":
                patch = _read(profile / "cordis.patch.yml")
                if not patch:
                    continue
                if retiring is None:
                    check_profile(patch)
                else:
                    entry = inspect("dsh", patch).entry
                    if entry is not None:
                        check(not _same_instance(entry, retiring, tracked=True), "selection")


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


@contextmanager
def locked_paths(*paths):
    """功能名：按相同次序锁住助手的整组入口。适用条件：直连、插件激活、换接和回退。
    子功能：共用主目录锁，去重现存组合，锁齐后再查一次。不适用条件：不为未使用的插件额外建目录。
    """
    from .dsh_home import layers

    def affected():
        """功能名：汇总本次会碰到的文件。适用条件：已经由工作台确认的本机路径。
        子功能：同组其他受管路径只在所属目录存在时加锁。不适用条件：不访问任意外部命令。
        """
        return {item for path in paths for item in layers(path) if item in paths or item.parent.is_dir()}

    required = affected()
    with ExitStack() as stack:
        for item in sorted(required, key=lambda p: (str(p).casefold(), str(p))):
            stack.enter_context(_locked(item))
        if affected() != required:
            raise FileExistsError("layers changed")
        yield


def _save(path, old, new, host, *, retiring=None, restoring=False):
    """功能名：保存已校验的助手设置。适用条件：持有本进程的编辑锁。
    子功能：替换前复核快照与组合冲突，替换后回读。不适用条件：不重试覆盖其他编辑者的变化。
    """
    from .persona_binding import read as binding_of
    expected = binding_of(path, host)

    def verify(stage, _):
        """功能名：核对提交前快照。适用条件：临时文件即将替换原件。
        子功能：发现变动时终止替换。不适用条件：不合并并发编辑。
        """
        if stage == "write:before_replace":
            if host == "dsh" and not restoring:
                _profiles(path.parent, retiring=retiring)
                if new and inspect(host, new).entry:
                    from .dsh_home import verify_target
                    verify_target(path, _read)
            if _read(path) != old or binding_of(path, host) != expected:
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


def save_connection(path, old, new, host, *, retiring=None, restoring=False):
    """功能名：只提交复核成功的助手设置。适用条件：已持有同组写锁，绑定保护已就绪。
    子功能：复核设置、绑定、插件开关，失败时只恢复本次写入且仍未变化的内容。
    不适用条件：不恢复外部编辑或将回退不完整当作已连接。
    """
    from .dsh_home import verify_target
    from .persona_binding import read

    binding = read(path, host)
    try:
        if retiring or restoring:
            _save(path, old, new, host, retiring=retiring, restoring=restoring)
        else:
            _save(path, old, new, host)
        if _read(path) != new or binding != read(path, host):
            raise FileExistsError("changed")
        if host == "dsh" and not restoring:
            _profiles(path.parent, retiring=retiring)
            if new and inspect(host, new).entry is not None:
                verify_target(path, _read)
            elif retiring is not None:
                _retiring_sides(path, retiring, verify_only=True)
        if _read(path) != new or binding != read(path, host):
            raise FileExistsError("changed")
    except (OSError, ValueError, RuntimeError, RecursionError):
        if not restoring and old != new and _read(path) == new:
            _save(path, new, old, host, restoring=True)
        raise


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
    if host != "dsh":
        return {default: ""}
    from .dsh_home import candidates, plugin_target
    locations = {} if os.environ.get("DSH_HOME", "").strip() else dict(web_homes(root, _read))
    found = {}
    for folder, title in [*locations.items(), (default.parent, "")]:
        _directories(folder)
        if not title and found and not folder.is_dir():
            continue
        path = folder / default.name
        profiles = list(candidates(folder, _read, external=bool(title)))
        # 原有主目录连接对全部 profile 生效。先保留该入口，不能重复装到下层。
        if not profiles or inspect("dsh", _read(path)).entry is not None:
            found[path] = title or ("系统默认版" if found else "")
        else:
            for location, kind in profiles:
                selected = plugin_target(location, _read)
                found[selected] = title.removesuffix("网页版") + kind + ("插件" if selected != location else "")
    return found


def _verified(doc, entry, host):
    """功能名：校验新连接。适用条件：灵枢准备添加或替换自身段。
    子功能：反向解析并比对可还原的原文。不适用条件：不修改其他条目。
    """
    new = doc.insert(host, entry)
    check_doc = inspect(host, new)
    if (not check_doc.managed or check_doc.entry != entry or check_doc.base != doc.base
            or check_doc.approval != doc.approval):
        raise ValueError("cannot verify")
    return new


def _same_instance(entry: dict, root: Path, *, tracked: bool = False) -> bool:
    """功能名：核对实例实际归属。适用条件：已解析的本机助手配置。
    子功能：比较文件系统实体，兼容短路径、拼写差异和指向同一实例的别名。
    不适用条件：不以同名、文本前缀或不明参数认定同一人格。
    """
    args = entry.get("args") if isinstance(entry, dict) else None
    if (not isinstance(args, list) or len(args) < 2 or args[-2] != "--instance"
            or args.count("--instance") != 1 or any(not isinstance(arg, str) or arg.startswith("--instance=")
                                                    for arg in args)):
        check(not tracked, "selection")
        return False
    other = Path(args[-1])
    if not other.is_absolute() or other.anchor.startswith(("//", "\\\\")):
        check(not tracked, "selection")
        return False
    try:
        return root.samefile(other)
    except FileNotFoundError:
        check(not tracked, "selection")
        return False


def _linked(entry,path):
    """功能名：绑定受管配置位置。适用条件：已由工作台选定本机助手设置。
    子功能：仅传受管文件的绝对位置供进程重验断开。不适用条件：不把路径交给模型，不接受用户填写路径。
    """
    args=entry["args"].copy()
    pos=-4 if len(args)>=4 and args[-4]=="--dsh-adapter" else -3
    args[pos:pos]=["--connection-file",str(path)]
    return dict(entry,args=args)


def _without_revision(args):
    """功能名：核对受管启动参数。适用条件：由灵枢工作台生成的 Codex 连接。
    子功能：忽略刷新握手用的单一随机版本，保留程序和实例位置。不适用条件：不接受任意额外参数。
    """
    if (len(args)>=5 and args[-5]=="--context-version" and args[-3]=="--codex"
            and len(args[-4])==24 and all(c in "0123456789abcdef" for c in args[-4])):
        return args[:-5]+args[-3:]
    return args


def codex_key(root):
    """功能名：确认本地接入位置。适用条件：由持有人显式接入 Codex。
    子功能：只保留配置位置摘要，限制后续刷新范围。不适用条件：不在实例内记录路径或配置内容。
    """
    return sha256(os.fsencode(_location("codex",root))).hexdigest()


def refresh_codex(root,key):
    """功能名：使 Codex 下次聊天更新握手。适用条件：持有人已连接并确认人格或更改暂停状态。
    子功能：只改受管段的随机版本，严格比对原实例及内容，重读验证。不适用条件：不重启应用、修改自建服务或接管已切换的实例。
    """
    try:
        if not key or key!=codex_key(root):
            return not key
        path=_location("codex",root)
        old=_read(path)
        doc=inspect("codex",old)
        if not doc.managed or not _same_instance(doc.entry,root):
            return True
        args=_without_revision(doc.entry["args"])
        if args[-5:]!=["--connection-file",str(path),"--codex","--instance",str(root)]:
            return False
        entry=dict(doc.entry,args=args[:-3]+["--context-version",secrets.token_hex(12)]+args[-3:])
        with _locked(path):
            save_connection(path,old,_verified(doc,entry,"codex"),"codex")
        return True
    except (OSError,Rejected,RuntimeError,ValueError,RecursionError):
        return False


def linked(path, host, root, *, require_association=False):
    """功能名：核实存活的受管接入。适用条件：本机服务进程正在交付更新。
    子功能：对照受管段、宿主位置、实例和本次启动命令，断开或更换服务后停止旧交付。
    不适用条件：不检查手动启动的第三方服务，不自动修复文件。
    """
    if path is None:
        return not require_association
    try:
        if host not in ("dsh","codex") or not path.is_absolute() or path.name!=assistant_targets.FILES[host]:
            return False
        _directories(path.parent)
        if host == "dsh" and path.parent.name == ".lingshu-plugin":
            from .dsh_home import available
            if not available(path.parent.parent, _read):
                return False
        raw = _read(path)
        doc = inspect(host, raw)
        if require_association and (not doc.approval or not doc.approval.active(raw, path)):
            return False
        return (doc.managed and _same_instance(doc.entry,root)
                and _without_revision(doc.entry["args"])[-len(_without_revision(sys.argv[1:])):]==_without_revision(sys.argv[1:])
                and Path(doc.entry["command"]).samefile(sys.executable))
    except (OSError,Rejected,RuntimeError,ValueError,RecursionError):
        return False


def _apply(path, host, action, stamp, root, entry, *, recheck=None):
    """功能名：决定接入动作。适用条件：已生成当前实例的固定启动参数。
    子功能：区分原有服务、换实例和移动目录，变更须核对当前快照。不适用条件：不接管用户自建服务。
    """
    entry=_linked(entry,path)
    old = _read(path)
    if host == "dsh":
        _profiles(path.parent)
    doc = inspect(host, old)
    if doc.entry is None:
        if action != "connect":
            return {"state": "available"}
    elif not doc.managed:
        same = doc.entry == entry
        if host == "codex" and not same:
            same = doc.entry == json.loads(configuration(root))["mcpServers"]["lingshu"]
        return {"state": "existing" if same else "conflict"}
    else:
        token = _stamp(str(path), old, entry)
        same=dict(doc.entry,args=_without_revision(doc.entry["args"])) if host=="codex" else doc.entry
        state = "ready" if same == entry else "elsewhere"
        if state == "elsewhere" and _same_instance(doc.entry, root):
            state = "moved"
            from .persona_status import reported
            recovery = None
            if reported(host, path):
                recovery = recheck(host, path) if recheck else "unknown"
            if recovery in ("unknown", "inactive", "failed", "incomplete"):
                return {"state": "conflict", "recovery": recovery}
            if (host == "dsh" and path.parent.name == ".lingshu-plugin"
                    and action != "switch" and not recovery):
                old_program = Path(doc.entry["command"])
                if (old_program.is_absolute() and not old_program.anchor.startswith(("//", "\\\\"))
                        and ".." not in old_program.parts and old_program.is_file()):
                    state = "ready"
        if action in ("connect", "status"):
            result = dict(state=state, stamp=token)
            if state == "moved" and recovery == "choose":
                result["recovery"] = "choose"
            if state == "ready":
                from .persona_status import LinkState
                from . import persona_binding
                if not persona_binding.matches(path, host, root):
                    return {"state": "conflict"}
                if action == "connect":
                    assistant_targets.track(root, host, path)
                link = LinkState(root, host, path)
                phase = link.status()
                if phase:
                    result["phase"] = phase
                    result["seen_version"] = link.read().get("delivered_version")
                if phase == "answered":
                    result["responded"] = True
            if doc.approval and state == "ready":
                result["association"] = True
                if not doc.approval.active(old, path):
                    result["association_disabled"] = True
            return result
        if token != stamp or (action == "disconnect") != (state == "ready"):
            return {"state": "changed"}
    if action == "disconnect":
        new = doc.base
        result = {"state": "available"}
    else:
        if action == "switch" and state == "elsewhere" and doc.approval:
            from dataclasses import replace
            doc = replace(doc, approval=None)
        new = _verified(doc, entry, host)
        result = dict(state="ready", stamp=_stamp(str(path), new, entry))
        if doc.approval:
            result["association"] = True
            if not doc.approval.active(new, path):
                result["association_disabled"] = True
        assistant_targets.track(root, host, path)
    from .persona_binding import changing
    with changing(path,host,root,replaced=action=="switch" and state=="elsewhere"):
        save_connection(path, old, new, host)
    if action == "disconnect":
        assistant_targets.track(root, host, path, forget=True)
    return result


def _repair_info(default, path, root, entry):
    """功能名：识别可搬回的旧连接。适用条件：默认版是本实例受管连接，独立版尚无连接。
    子功能：绑定两边原文，允许在已写新位置但尚未撤掉旧位置时继续修复。不适用条件：不搬用户自建、被改过或其他人格的连接。
    """
    entry=_linked(entry,path)
    before, old = _read(default), _read(path)
    source, dest = inspect("dsh", before), inspect("dsh", old)
    if not source.managed or not _same_instance(source.entry, root):
        return None
    if dest.entry is not None and not (dest.managed and dest.entry == entry and source.entry != entry):
        return None
    stamp = _stamp(str(default), before, str(path), old, entry)
    return stamp, before, source, old, dest


def _choices(paths, root, entry, *, recheck=None):
    """功能名：分开反馈每套 DSH。适用条件：识别到独立网页版。
    子功能：只返回短名称和临时凭据，旧连接可修复时明确给出动作。不适用条件：不将设置成功显示为已上线。
    """
    default = _location("dsh", root)
    choices = []
    for path, label in paths.items():
        try:
            from .dsh_home import alternate
            result = _apply(path, "dsh", "status", None, root, entry, recheck=recheck)
            if result["state"] == "available" and alternate(path, _read):
                result["alternative"] = True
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
    new = _verified(dest, _linked(entry,path), "dsh") if dest.entry is None else old
    assistant_targets.track(root, "dsh", default)
    assistant_targets.track(root, "dsh", path)
    from .persona_binding import changing
    with changing(path,"dsh",root):
        if new != old:
            save_connection(path, old, new, "dsh")
        try:
            save_connection(default, before, source.base, "dsh")
            check(_read(path) == new, "stale_snapshot")
        except (OSError, ValueError, RuntimeError, RecursionError):
            if _read(default) == source.base:
                save_connection(default, source.base, before, "dsh")
            if new != old and _read(path) == new:
                save_connection(path, new, old, "dsh")
            raise
    assistant_targets.track(root, "dsh", default, forget=True)
    return {"state": "ready"}


def _retiring_sides(path, root, *, verify_only):
    """功能名：清点直连遮住的插件。适用条件：回退已冻结实例时持有整组编辑锁或只做复核。
    子功能：只摘除同一实例的完整受管段，其他人格保留。不适用条件：不采用插件当前启停作为归属依据。
    """
    from . import dsh_home, persona_binding

    if path.parent.name == dsh_home.LOCAL:
        return
    for side in sorted(dsh_home.layers(path)):
        if side.parent.name != dsh_home.LOCAL:
            continue
        raw = _read(side)
        doc = inspect("dsh", raw)
        if not doc.entry or not _same_instance(doc.entry, root, tracked=True):
            continue
        check(not verify_only and doc.managed, "selection")
        with persona_binding.retiring(side, "dsh"):
            save_connection(side, raw, doc.base, "dsh", retiring=root)


def _detach(root: Path, path: Path, host: str, identity: list[int] | None, *, verify_only: bool) -> str:
    """功能名：移除指定升级实例的一个助手连接。适用条件：已确认快捷回退。
    子功能：先核对原目录、所有权和完整受管段，持锁重查并核对回读。
    不适用条件：不把手工接入当作可撤销的受管连接，不改其他人格。
    """
    assistant_targets.verify(path, identity, root)
    if host == "dsh":
        _profiles(path.parent, retiring=root)
        if verify_only:
            _retiring_sides(path, root, verify_only=True)
        elif path.parent.is_dir():
            with locked_paths(path):
                assistant_targets.verify(path, identity, root)
                _retiring_sides(path, root, verify_only=False)
    old = _read(path)
    if not old:
        return "absent"
    doc = inspect(host, old)
    if doc.entry is None:
        return "absent"
    if not _same_instance(doc.entry, root, tracked=True):
        return "other"
    if verify_only or not doc.managed:
        return "changed"
    with locked_paths(path):
        assistant_targets.verify(path, identity, root)
        if _read(path) != old or not _same_instance(doc.entry, root):
            return "changed"
        from . import persona_binding
        with persona_binding.retiring(path, host):
            save_connection(path, old, doc.base, host, retiring=root)
        if _read(path) != doc.base:
            return "changed"
    return "removed"


def retire(root: Path, *, missing: list | None = None) -> dict[str, list[str]]:
    """功能名：逐端核对已回退的连接。适用条件：已确认回退且升级实例已冻结。
    子功能：合并本机回执与当前发现的位置，分端记录未完成项，一处占用不妨碍其他助手。
    不适用条件：缺失目录仅供本机确认，不接管手工设置，不能追溯从未登记且已不可发现的位置。
    """
    check((root / "v4-frozen.json").is_file(), "selection")
    book = assistant_targets.receipt(root)
    data = transition._read(book) if book else {}
    report, checked, lost = {}, {}, {}

    def examine(host, path, identity, *, verify_only):
        """功能名：复核同一处连接。适用条件：逐端断开或回执前只读复查。
        子功能：登记位置消失时单列，二次核实时必须仍为同一缺失状态。不适用条件：不猜测搬迁后的路径。
        """
        try:
            state = _detach(root, path, host, identity, verify_only=verify_only)
        except FileNotFoundError:
            key = assistant_targets.missing_key(path, identity, root)
            if not verify_only:
                lost[host, path] = key
            return "missing" if lost.get((host, path)) == key else "changed"
        return "changed" if (host, path) in lost else state

    for host in assistant_targets.FILES:
        paths = assistant_targets.registered(data, host)
        states = report[host] = []
        checked[host] = paths
        try:
            for path in _targets(host, root):
                paths.setdefault(path, None)
        except (OSError, ValueError, RuntimeError, ImportError):
            states.append("unavailable")
        for path, identity in paths.items():
            try:
                states.append(examine(host, path, identity, verify_only=False))
            except FileExistsError:
                states.append("busy")
            except (ValueError, RecursionError):
                states.append("changed")
            except (OSError, RuntimeError, ImportError):
                states.append("unavailable")
    # 后处理的助手可能触发其他程序重写之前的连接。第二遍只查，不再替用户编辑。
    for host, paths in checked.items():
        if not set(report[host]) <= {"removed", "absent", "other", "missing"}:
            continue
        try:
            if (not _targets(host, root).keys() <= paths.keys()
                    or any(examine(host, path, identity, verify_only=True) == "changed"
                           for path, identity in paths.items())):
                report[host].append("changed")
        except (ValueError, RecursionError):
            report[host].append("changed")
        except (OSError, RuntimeError, ImportError):
            report[host].append("unavailable")
    if missing is not None:
        missing.extend((host, path.parent, key) for (host, path), key in lost.items())
    return report


def host_entry(root: Path, host: str) -> dict:
    """功能名：生成受管连接。适用条件：持有人点选接入或确认迁入旧连接。
    子功能：统一选择当前程序与宿主适配入口。不适用条件：复用外部传入的启动命令。
    """
    check(host in ("dsh", "codex"), "arguments")
    entry = json.loads(configuration(root))["mcpServers"]["lingshu"]
    if host == "dsh":
        adapter = ((Path(sys.executable).parent / "_internal/lingshu/adapters/dsh_chat.mjs")
                   if getattr(sys, "frozen", False) else Path(__file__).with_name("dsh_chat.mjs")).resolve()
        check(adapter.is_file() and not adapter.anchor.startswith(("//", "\\\\")), "missing_runtime")
        entry["args"][-2:-2] = ["--dsh-adapter", adapter.as_uri()]
    else:
        entry["args"][-2:-2] = ["--codex"]
    return entry


def _instance_location(root: Path) -> Path:
    """功能名：核对升级实例的本地别名。
    适用条件：工作台正在为已激活的快捷升级实例建立受管连接。
    子功能：同目录直连别名须与激活回执相符，后续登记、命令、锁与聊天归属均使用真实实例位置。
    不适用条件：不跟随助手目录、跨目录或多级链接，不为一般资料库开放链接入口。
    """
    if not root.is_symlink():
        return root
    if not root.is_absolute() or ".." in root.parts or root.anchor.startswith(("//", "\\\\")):
        raise OSError("invalid instance alias")
    active = root.parent / "instance"
    if root.readlink() not in (active, Path(active.name)):
        raise OSError("invalid instance alias")
    _directories(active)
    if assistant_targets.receipt(active) is None:
        raise OSError("unverified instance alias")
    return active


def setup(root: Path, data: dict, *, recheck=None) -> dict:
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
        root = _instance_location(root)
        paths = _targets(host, root)
        entry = host_entry(root, host)
        path = next(iter(paths))
        if action == "status":
            if paths[path]:
                return _choices(paths, root, entry, recheck=recheck)
            return _apply(path, host, action, stamp, root, entry, recheck=recheck)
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
            book = assistant_targets.receipt(root)
            if book is not None:
                locks.enter_context(ExclusiveFileLock(book.with_name("upgrade.lock")))
            default = _location(host, root)
            if action == "repair":
                if path == default or default not in paths:
                    return {"state": "changed"}
            locks.enter_context(locked_paths(default, path) if action == "repair" else locked_paths(path))
            if action != "disconnect" and os.path.lexists(root / "v4-frozen.json"):
                return {"state": "unavailable"}
            if paths != _targets(host, root):
                return {"state": "changed"}
            if action == "repair":
                return _repair(default, path, stamp, root, entry)
            return _apply(path, host, action, stamp, root, entry, recheck=recheck)
    except FileExistsError:
        return {"state": "busy"}
    except (ImportError, Rejected):
        return {"state": "runtime"}
    except (ValueError, RecursionError):
        return {"state": "conflict"}
    except (OSError, RuntimeError):
        return {"state": "unavailable"}
