"""离线封装。只接受本程序生成的原生 age 身份，不读取外部插件、SSH 代理或系统凭据。"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import BinaryIO

from ..kernel.model import Rejected, check
from .durability import _open_local
from .persona_status import directories

MAGIC = b"Lingshu-backup\x00\x01"
RECOVERY = b"Lingshu-recovery\x00\x01"
MAX_KEY = 16 * 1024
MAX_ARCHIVE = 8 * 1024**3
BUFFER = 1024 * 1024


def provider():
    """功能名：载入随安装包提供的加密组件。适用条件：持有人点选加密导出或核验。
    子功能：按需加载原生绑定，检查流式入口。不适用条件：不可用时不降级为明文。
    """
    try:
        import pyrage

        if not (pyrage.x25519.Identity and pyrage.encrypt_io and pyrage.decrypt_io):
            raise AttributeError
        return pyrage
    except (ImportError, OSError, AttributeError):
        raise Rejected("backup_component") from None


def account(data: bytes, *, unlock: bool) -> bytes:
    """功能名：通过 Windows 当前用户保护每份备份的解锁材料。适用条件：本机账户方式。
    子功能：禁止交互和整机共享，用后释放系统分配的缓冲区。不适用条件：不保证漫游用户只限原机。
    """
    check(os.name == "nt", "backup_windows")
    check(0 < len(data) <= MAX_KEY, "backup_key")
    import ctypes as c
    from ctypes import wintypes as w

    class Blob(c.Structure):
        _fields_ = [("count", w.DWORD), ("ptr", c.c_void_p)]

    system = c.WinDLL("crypt32")
    run = system.CryptUnprotectData if unlock else system.CryptProtectData
    run.argtypes = [c.POINTER(Blob), c.c_void_p, c.POINTER(Blob), c.c_void_p,
                    c.c_void_p, w.DWORD, c.POINTER(Blob)]
    run.restype = w.BOOL
    free = c.WinDLL("kernel32").LocalFree
    free.argtypes = [c.c_void_p]
    free.restype = c.c_void_p
    buf = c.create_string_buffer(data)
    source = Blob(len(data), c.addressof(buf))
    result = Blob()
    try:
        # CRYPTPROTECT_UI_FORBIDDEN only, never CRYPTPROTECT_LOCAL_MACHINE.
        ok = run(c.byref(source), None, None, None, None, 1, c.byref(result))
        check(ok and result.ptr and 0 < result.count <= MAX_KEY, "backup_key" if unlock else "backup_account")
        return c.string_at(result.ptr, result.count)
    finally:
        c.memset(source.ptr, 0, source.count)
        if result.ptr:
            c.memset(result.ptr, 0, result.count)
            free(result.ptr)


def local(path: Path) -> None:
    """功能名：约束持有人选择的本地文件。适用条件：由原生选择器提供的绝对路径。
    子功能：拒绝网络、设备、回跳、链接父目录与数据流。不适用条件：不识别所有同步软件。
    """
    check(path.is_absolute() and path.name and ".." not in path.parts and
          not path.anchor.startswith(("//", "\\\\")) and ":" not in path.name, "backup_location")
    if os.name == "nt":
        for component in path.parts[1:]:
            check(component == component.rstrip(" .") and not re.search(r'[\x00-\x1f:*?<>|"]', component)
                  and not re.fullmatch(r"(?i)(con|prn|aux|nul|conin\$|conout\$|com[0-9¹²³]|lpt[0-9¹²³])",
                                       component.partition(".")[0].rstrip(" ")), "backup_location")
    directories(path.parent)
    check(path.parent.is_dir(), "backup_location")
    if os.name == "nt":
        import ctypes
        drive = ctypes.windll.kernel32.GetDriveTypeW(path.anchor)
        check(drive in (2, 3, 6), "backup_location")


def reader(path: Path, limit: int = MAX_ARCHIVE) -> BinaryIO:
    """功能名：以只读方式打开所选文件。适用条件：普通本地单链接文件。
    子功能：校验文件大小及同一对象。不适用条件：不打开设备或目录。
    """
    local(path)
    raw = _open_local(path, os.O_RDONLY | getattr(os, "O_BINARY", 0))
    size = os.fstat(raw).st_size
    if not 0 < size <= limit:
        os.close(raw)
        raise Rejected("backup_size")
    return os.fdopen(raw, "rb")


def writer(path: Path) -> BinaryIO:
    """功能名：独占创建临时文件。适用条件：经过检查的本机位置。
    子功能：拒绝重名和替换已有文件。不适用条件：不以追加方式生成备份。
    """
    local(path)
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0)
    return os.fdopen(_open_local(path, flags), "wb")


def header(source: BinaryIO) -> bytes:
    """功能名：识别保护方式。适用条件：只读的外部备份。
    子功能：只接受当前版本和受限封装长度，空段表示配套文件方式。不适用条件：文件头不能证明内容完整。
    """
    check(source.read(len(MAGIC)) == MAGIC, "backup_format")
    size = source.read(4)
    check(len(size) == 4 and int.from_bytes(size, "big") <= MAX_KEY, "backup_format")
    expected = int.from_bytes(size, "big")
    value = source.read(expected)
    check(len(value) == expected, "backup_format")
    return value


def identity():
    """功能名：为单次导出生成新的材料。适用条件：已核对原件。
    子功能：仅通过标准库绑定产生随机值。不适用条件：不复用过往恢复文件。
    """
    return provider().x25519.Identity.generate()


def separate(path: Path, recovery: Path) -> None:
    """功能名：核对两份文件的放置位置。适用条件：持有人已选本机和可移动盘的目录。
    子功能：按目录实体排除同一路径。不适用条件：不宣称不同目录等同于不同设备。
    """
    local(path)
    local(recovery)
    check(not path.parent.samefile(recovery.parent), "backup_separate")


def sync_label(path: Path) -> str | None:
    """功能名：给出可能同步到一起的提示。适用条件：只查看用户选择的目录。
    子功能：比较已知同步根和常见目录名。不适用条件：不扫描用户文件或断言未识别的位置没有同步。
    """
    for variable in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        home = os.environ.get(variable)
        if home and path.is_relative_to(Path(home)):
            return "OneDrive"
    for item in path.parent.parts:
        for label in ("OneDrive", "Dropbox", "iCloudDrive", "iCloud Drive", "Google Drive", "百度网盘", "坚果云"):
            if item.casefold().startswith(label.casefold()):
                return label.replace(" ", "")
    return None


def read_recovery(path: Path) -> bytes:
    """功能名：读取配套恢复文件。适用条件：已选独立文件。
    子功能：校验大小、版本和单一原生身份。不适用条件：不调用解锁插件或接受口令。
    """
    try:
        with reader(path, MAX_KEY) as stream:
            raw = stream.read(MAX_KEY + 1)
    except FileNotFoundError:
        raise Rejected("backup_missing") from None
    check(raw.startswith(RECOVERY + b"AGE-SECRET-KEY-1") and len(raw) <= MAX_KEY, "backup_pair")
    return raw[len(RECOVERY):]


def seal(plain: BinaryIO, path: Path, recovery: Path | None = None, *, created=None,
         key_target=None) -> bytes | None:
    """功能名：加密快照。适用条件：已持锁核对且停止变化的本地副本。
    子功能：每份独立生成原生身份，流式写出并落盘。不适用条件：不复用助手密钥或输出明文。
    """
    age = provider()
    key = identity()
    raw = str(key).encode("ascii")
    wrapped = account(raw, unlock=False) if recovery is None else b""
    with writer(path) as out:
        out.write(MAGIC + len(wrapped).to_bytes(4, "big") + wrapped)
        plain.seek(0)
        age.encrypt_io(plain, out, [key.to_public()])
        out.flush()
        os.fsync(out.fileno())

    if recovery is None:
        return None
    from .durability import fsync_dir
    if key_target is not None:
        local(recovery)
        check(os.path.samestat(key_target, recovery.parent.stat()), "backup_location")
    with writer(recovery) as out:
        if created is not None:
            created.append(recovery)
        out.write(RECOVERY + raw)
        out.flush()
        os.fsync(out.fileno())
    fsync_dir(recovery.parent)
    check(read_recovery(recovery) == raw, "backup_pair")
    return raw


def unseal(path: Path, plain: BinaryIO, recovery: Path | None = None) -> None:
    """功能名：完整验证加密流。适用条件：空的本机私有临时文件。
    子功能：原账户解封或读取配套身份，调用标准库绑定读至结束，核对末尾。不适用条件：未完成前不得解析内容。
    """
    age = provider()
    with reader(path) as source:
        wrapped = header(source)
        if wrapped:
            check(recovery is None, "backup_key")
            data = account(wrapped, unlock=True)
        else:
            check(recovery is not None, "backup_missing")
            data = read_recovery(recovery)
        try:
            key = age.x25519.Identity.from_str(data.decode("ascii"))
            age.decrypt_io(source, plain, [key])
        except OSError as exc:
            if exc.errno is not None:
                raise
            raise Rejected("backup_invalid") from None
        except (ValueError, age.IdentityError, age.DecryptError):
            raise Rejected("backup_invalid" if wrapped else "backup_pair") from None
        check(not source.read(1) and 0 < plain.tell() <= MAX_ARCHIVE, "backup_invalid")
        plain.seek(0)
