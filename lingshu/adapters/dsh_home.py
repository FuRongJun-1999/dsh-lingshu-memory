"""识别独立启动的 DSH 网页版。仅探测约定位置，不运行启动脚本。"""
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


def _discover(root, read):
    """功能名：确认独立网页版。适用条件：本机已有 DSH 创建的网页环境。
    子功能：核对链路、所有者、组合元数据和普通文件，返回固定名称。不适用条件：不解析启动命令，不读取会话、凭据或日志。
    """
    for folder, label in _locations():
        if folder.is_relative_to(root):
            continue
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
