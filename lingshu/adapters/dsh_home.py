"""识别 DSH 桌面、网页和独立配置。仅探测约定位置，不运行启动脚本。"""
from __future__ import annotations

from contextlib import closing
import json
import os
from pathlib import Path

from .durability import check_directory, check_local_file


def _locations():
    """功能名：列举独立版的约定位置。适用条件：图形程序未继承 DSH_HOME。
    子功能：只查用户目录和 Windows 本机固定盘下的 dsh-home。不适用条件：不扫描磁盘或进程，重定向用户不访问外部盘根。
    """
    home = Path.home()
    if not home.is_absolute() or ".." in home.parts or str(home).startswith(("\\\\", "//")):
        raise OSError("invalid user home")
    yield home / "dsh-home", "用户目录网页版"
    if os.name == "nt":
        import win32api
        import win32file
        import win32profile
        import win32security

        with closing(win32security.OpenProcessToken(win32api.GetCurrentProcess(), 8)) as token:
            if home != Path(win32profile.GetUserProfileDirectory(token)):
                return
        for drive in win32api.GetLogicalDriveStrings().split("\0"):
            if drive and win32file.GetDriveType(drive) == win32file.DRIVE_FIXED:
                yield Path(drive) / "dsh-home", drive[0].upper() + " 盘网页版"


def _owned(paths):
    """功能名：核对独立版归属。适用条件：自动发现的本地安装。
    子功能：比对目录与网页标记的所有者。不适用条件：不凭盘符、名称或修改时间认领其他用户的安装。
    """
    if os.name != "nt":
        return all(path.stat().st_uid == os.geteuid() for path in paths)
    import win32api
    import win32security as security

    with closing(security.OpenProcessToken(win32api.GetCurrentProcess(), 8)) as token:
        user, _ = security.GetTokenInformation(token, security.TokenUser)
    for path in paths:
        info = security.GetNamedSecurityInfo(str(path), security.SE_FILE_OBJECT, security.OWNER_SECURITY_INFORMATION)
        if info.GetSecurityDescriptorOwner() != user:
            return False
    return True


def web_homes(root, read):
    """功能名：处理系统访问失败。适用条件：独立网页版识别。
    子功能：将 Windows 访问错误交给工作台提示重试。不适用条件：不在识别出错时随意改写默认版。
    """
    if os.name != "nt":
        yield from _discover(root, read)
        return
    import pywintypes
    try:
        yield from _discover(root, read)
    except pywintypes.error as exc:
        raise OSError("cannot check DSH home") from exc


def _modern(folder, name, read, *, external=False):
    """功能名：核实 DSH 原生配置。适用条件：宿主新建且带 profile 标记的目录。
    子功能：匹配目录名、补丁、清单和所有者。不适用条件：不读取聊天、认证、插件脚本或命令。
    """
    profile = folder / "profiles" / name
    manifest, patch = profile / "package.json", profile / "cordis.patch.yml"
    try:
        for part in (*reversed(profile.parents), profile):
            check_directory(part)
        for marker in (manifest, patch):
            check_local_file(marker)
            marker.lstat()
        if external and not _owned((folder, profile.parent, profile, manifest, patch)):
            return False
        meta = json.loads((read(manifest) or "").lstrip("\ufeff"))
        return (isinstance(meta, dict) and meta.get("private") is True and meta.get("name") == "dsh-profile-" + name
                and isinstance(meta.get("dsh"), dict) and isinstance(meta["dsh"].get("profile"), dict)
                and isinstance(meta["dsh"]["profile"].get("bundles"), list))
    except (FileNotFoundError, NotADirectoryError):
        return False


def candidates(folder, read, *, external=False):
    """功能名：列出有来源的 DSH 入口。适用条件：默认、显式或已验证的独立安装。
    子功能：区分桌面、网页和命名入口，仅用短名称供点选。不适用条件：不将宿主未初始化的目录当作可写入口。
    """
    profiles = folder / "profiles"
    for part in (*reversed(profiles.parents), profiles):
        check_directory(part, missing_ok=True)
    if not profiles.is_dir():
        return
    for profile in sorted(profiles.iterdir()):
        name = profile.name
        if name == "node_modules" or not profile.is_dir() or not _modern(folder, name, read, external=external):
            continue
        label = {"web": "网页版", "desktop": "桌面版", "cli": "命令行版"}.get(name)
        if label is None:
            label = "独立入口 " + name[:40]
        yield profile / "cordis.patch.yml", label


def _discover(root, read):
    """功能名：确认独立网页版。适用条件：本机已有 DSH 创建的网页环境。
    子功能：核对链路、所有者、组合元数据和普通文件，返回固定名称。不适用条件：不解析启动命令，不读取会话、凭据或日志。
    """
    for folder, label in _locations():
        if folder.is_relative_to(root):
            continue
        try:
            if any(candidates(folder, read, external=True)):
                yield folder, label
                continue
        except (FileNotFoundError, NotADirectoryError):
            pass
        web = folder / "profiles" / "web"
        manifest, config = web / "package.json", web / "cordis.yml"
        try:
            for part in (*reversed(web.parents), web):
                check_directory(part)
            for marker in (manifest, config):
                check_local_file(marker)
                marker.lstat()
            if not _owned((folder, web.parent, web, manifest, config)):
                continue
            meta = json.loads((read(manifest) or "").lstrip("\ufeff"))
            if (isinstance(meta, dict) and meta.get("name") == "dsh-profile-web"
                    and isinstance(meta.get("dsh"), dict) and isinstance(meta["dsh"].get("profile"), dict)
                    and meta["dsh"]["profile"].get("bundles")):
                yield folder, label
        except (FileNotFoundError, NotADirectoryError):
            continue


PLUGIN = "@furongjun1999/dsh-memory"
ENTRY = "furongjun1999-dsh-memory-v1"
LOCAL = ".lingshu-plugin"


def enabled(profile, read):
    """功能名：复查原生插件资格。适用条件：DSH 确认启用随包的七工具入口。
    子功能：核对两层覆盖、profile、原生包选择和旧版绑定。不适用条件：不从包名推定用户同意或接管历史凭据。
    """
    from .assistant_document import _yaml, check_profile

    home = profile.parent.parent
    if (profile.parent.name != "profiles" or not _modern(home, profile.name, read)
            or profile.name in {"node_modules", LOCAL}):
        return False
    manifest = json.loads(read(profile / "package.json"))
    if (PLUGIN not in manifest.get("dependencies", {})
            or PLUGIN not in manifest["dsh"]["profile"]["bundles"]):
        return False
    on = False
    for place in (profile, home):
        raw = read(place / "cordis.patch.yml")
        if not raw:
            continue
        check_profile(raw)
        for row in _yaml(raw.removeprefix("\ufeff"))[0]:
            if isinstance(row, dict) and row.get("id") == ENTRY:
                if row.get("config") or row.keys() - {"id", "disabled", "config"}:
                    return False
                if "disabled" in row:
                    on = row["disabled"] == "false"
    return on


def alternate(path, read):
    """功能名：提示不一致的插件声明。适用条件：给已识别的 DSH 用户提供独立的直连入口。
    子功能：只比对原生清单中的精确声明，未知或不一致时提示保留原版。不适用条件：不推测已加载的包版本或替代原生管理器检查。
    """
    from .release import VERSION
    if path.parent.parent.name != "profiles":
        return False
    record = json.loads((read(path.parent / "package.json") or "{}").lstrip("\ufeff"))
    dependencies = record.get("dependencies")
    return isinstance(dependencies, dict) and PLUGIN in dependencies and dependencies[PLUGIN] != VERSION


def plugin_target(path, read):
    """功能名：定位插件专用连接。适用条件：工作台显示已启用的宿主入口。
    子功能：实际直连优先，停用后回到普通一键接入。不适用条件：不把安装包目录当作可写连接位置。
    """
    from .assistant_document import inspect
    if inspect("dsh", read(path)).entry is not None:
        return path
    side = path.parent / LOCAL / path.name
    if os.path.lexists(side) and enabled(path.parent, read):
        return side
    return path


def activate(profile):
    """功能名：由宿主启用随包程序。适用条件：Windows 完整包的 DSH 用户启用操作。
    子功能：使用独立受管连接、防重复、核实上次选择和断开标记，在同一实例上切换已自检程序。
    不适用条件：不自动恢复被撤销的连接、不导入旧库、不采用任意命令或改写宿主设置。
    """
    import sys
    from . import assistant, renewal
    from .connection import default_home
    from .instance import open_instance
    from ..kernel.model import check

    check(getattr(sys, "frozen", False) and profile.is_absolute() and ".." not in profile.parts
          and not profile.anchor.startswith(("//", "\\\\")), "selection")
    home = profile.parent.parent
    assistant._directories(profile)
    path = profile / LOCAL / "cordis.patch.yml"
    for folder in (profile, home):
        if assistant.inspect("dsh", assistant._read(folder / path.name)).entry is not None:
            return {"skip": True}
        if os.path.lexists(folder / ".lingshu-dsh-binding.json"):
            return {"skip": True}
    if not enabled(profile, assistant._read):
        return {"skip": True}
    with assistant._locked(path):
        previous = assistant.inspect("dsh", assistant._read(path))
        if previous.entry is None and (path.exists() or os.path.lexists(path.parent / ".lingshu-dsh-binding.json")):
            return {"skip": True}
        if previous.entry is not None:
            check(previous.managed, "selection")
            root = Path(previous.entry["args"][-1])
            check(assistant._same_instance(previous.entry, root), "selection")
        else:
            root = default_home()
            selected = renewal.status(root)
            if selected:
                check(selected[0] == "active", "selection")
                root = selected[1] / "instance"
        assistant._directories(root)
        check(not os.path.lexists(root / "v4-frozen.json"), "selection")
        open_instance(root, create=previous.entry is None and (not root.exists() or not any(root.iterdir())))
        root = assistant._instance_location(root)
        item = assistant.host_entry(root, "dsh")
        wanted = assistant._linked(item, path)
        if previous.entry and previous.entry != wanted:
            token = assistant._stamp(str(path), assistant._read(path), wanted)
            # 切换的是本实例的程序位置，旧资料及其工作身份不动。
            result = assistant._apply(path, "dsh", "switch", token, root, item)
        else:
            result = assistant._apply(path, "dsh", "connect", None, root, item)
        check(result["state"] == "ready" and enabled(profile, assistant._read), "selection")
        check(assistant.inspect("dsh", assistant._read(path)).entry == wanted, "selection")
        return wanted
