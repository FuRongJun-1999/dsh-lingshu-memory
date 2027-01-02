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


def declared(manifest):
    """功能名：核对 DSH 已安装的灵枢插件。适用条件：原生清单已按本机文件规则读取。
    子功能：只认包名完全一致的映射及同名启用项。不适用条件：不按包含关系或相似名称接管插件。
    """
    if not isinstance(manifest, dict):
        return False
    dependencies = manifest.get("dependencies")
    dsh = manifest.get("dsh")
    profile = dsh.get("profile") if isinstance(dsh, dict) else None
    bundles = profile.get("bundles") if isinstance(profile, dict) else None
    return (isinstance(dependencies, dict) and isinstance(dependencies.get(PLUGIN), str)
            and bool(dependencies[PLUGIN].strip()) and isinstance(bundles, list) and PLUGIN in bundles)


def enabled(profile, read, *, omit=None):
    """功能名：复查原生插件资格。适用条件：DSH 确认启用随包的七工具入口。
    子功能：核对两层覆盖、profile、原生包选择和旧版绑定。不适用条件：不从包名推定用户同意或接管历史凭据。
    """
    from .assistant_document import _yaml, check_profile

    home = profile.parent.parent
    if (profile.parent.name != "profiles" or not _modern(home, profile.name, read)
            or profile.name in {"node_modules", LOCAL}):
        return False
    manifest = json.loads((read(profile / "package.json") or "{}").lstrip("\ufeff"))
    if not declared(manifest):
        return False
    on = False
    # dsh-app-boot 的 readProfilePatches → composeEntries，双版本四组合见 scripts/v4_j6.py。
    for place in (profile, home):
        patch = place / "cordis.patch.yml"
        raw = read(patch)
        if patch == omit:
            from .assistant_document import inspect
            raw = inspect("dsh", raw).base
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


def layers(path):
    """功能名：列出同一个 DSH 加载组合的连接位置。适用条件：受管配置、主目录或插件专属补丁。
    子功能：现存配置共用主目录锁，单独配置不阻止另一套独立助手。不适用条件：不扫描聊天或推断接入权。
    """
    if path.name != "cordis.patch.yml":
        return {path}
    folder = path.parent.parent if path.parent.name == LOCAL else path.parent
    if folder.parent.name == "profiles":
        return {folder.parent.parent / path.name, folder / path.name, folder / LOCAL / path.name}
    result = {path}
    profiles = folder / "profiles"
    check_directory(profiles, missing_ok=True)
    if profiles.is_dir():
        for profile in profiles.iterdir():
            if profile.is_dir() and profile.name not in ("node_modules", LOCAL):
                check_directory(profile)
                result.update((profile / path.name, profile / LOCAL / path.name))
    return result


def available(profile, read):
    """功能名：核对插件当前是否能独立生效。适用条件：插件激活或正在运行的受管服务。
    子功能：两层直连及断开记录均先于插件，按宿主实际顺序再核实启停。不适用条件：不恢复已撤销的连接。
    """
    from .assistant_document import inspect

    for folder in (profile, profile.parent.parent):
        if (os.path.lexists(folder / ".lingshu-dsh-binding.json")
                or inspect("dsh", read(folder / "cordis.patch.yml")).entry is not None):
            return False
    return enabled(profile, read)


def verify_target(path, read):
    """功能名：核对即将使用的连接位置。适用条件：DSH 直连、插件和同构建恢复。
    子功能：按当前启停状态排除可能同时生效的受管入口。不适用条件：不清理停用或其他人格的连接文件。
    """
    from .assistant_document import inspect

    if path.parent.name == LOCAL:
        if not available(path.parent.parent, read):
            raise ValueError("plugin changed")
        return
    for side in layers(path):
        if side.parent.name != LOCAL or not os.path.lexists(side):
            continue
        # 即使刚写了直连也不能借直连本身掩盖另一有效入口。
        profile = side.parent.parent
        if inspect("dsh", read(side)).entry and enabled(profile, read, omit=path):
            raise ValueError("plugin active")


def alternate(path, read):
    """功能名：提示不一致的插件声明。适用条件：给已识别的 DSH 用户提供独立的直连入口。
    子功能：只比对原生清单中的精确声明，未知或不一致时提示保留原版。不适用条件：不推测已加载的包版本或替代原生管理器检查。
    """
    from .release import VERSION
    if path.parent.parent.name != "profiles":
        return False
    record = json.loads((read(path.parent / "package.json") or "{}").lstrip("\ufeff"))
    if not isinstance(record, dict):
        return False
    dependencies = record.get("dependencies")
    return isinstance(dependencies, dict) and PLUGIN in dependencies and dependencies[PLUGIN] != VERSION


def plugin_target(path, read):
    """功能名：定位插件专用连接。适用条件：工作台显示已启用的宿主入口。
    子功能：实际直连优先，停用后回到普通一键接入。不适用条件：不把安装包目录当作可写连接位置。
    """
    from .assistant_document import inspect
    if inspect("dsh", read(path)).entry is not None:
        return path
    manifest = json.loads((read(path.parent / "package.json") or "{}").lstrip("\ufeff"))
    dsh = manifest.get("dsh") if isinstance(manifest, dict) else None
    profile = dsh.get("profile") if isinstance(dsh, dict) else None
    bundles = profile.get("bundles") if isinstance(profile, dict) else None
    if isinstance(bundles, list) and PLUGIN in bundles and not declared(manifest):
        raise ValueError("invalid plugin declaration")
    side = path.parent / LOCAL / path.name
    remembered = os.path.lexists(side) or os.path.lexists(side.with_name(".lingshu-dsh-binding.json"))
    if remembered and available(path.parent, read):
        return side
    return path
