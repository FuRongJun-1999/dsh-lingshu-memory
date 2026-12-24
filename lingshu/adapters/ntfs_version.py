"""本机 NTFS 原件检查。只查询库目录和各原件自己的 USN，不枚举卷上的记录。"""

import ctypes as c
from ctypes import wintypes as w
import os
import struct

from ..kernel.model import check

_OPEN_EXISTING = 3
_EXCLUSIVE = 0
_NO_FOLLOW = 0x00200000
_DIRECTORY = 0x02000000
_QUERY_JOURNAL = 0x900F4
_FILE_USN = 0x900EB
_INVALID = w.HANDLE(-1).value


def _api(name, result, *args):
    """功能名：声明 Windows 文件接口。
    适用条件：仅在 Windows 加载本模块。
    子功能：显式设置句柄宽度、参数和返回类型。
    不适用条件：其他文件系统不使用此优化。
    """
    fn = getattr(_kernel, name)
    fn.argtypes, fn.restype = args, result
    return fn


if os.name == "nt":
    _kernel = c.WinDLL("kernel32")
    _open = _api(
        "CreateFileW",
        w.HANDLE,
        w.LPCWSTR,
        w.DWORD,
        w.DWORD,
        c.c_void_p,
        w.DWORD,
        w.DWORD,
        w.HANDLE,
    )
    _info = _api("GetFileInformationByHandle", w.BOOL, w.HANDLE, c.c_void_p)
    _basic = _api(
        "GetFileInformationByHandleEx", w.BOOL, w.HANDLE, c.c_int, c.c_void_p, w.DWORD
    )
    _control = _api(
        "DeviceIoControl",
        w.BOOL,
        w.HANDLE,
        w.DWORD,
        c.c_void_p,
        w.DWORD,
        c.c_void_p,
        w.DWORD,
        c.c_void_p,
        c.c_void_p,
    )
    _read = _api(
        "ReadFile", w.BOOL, w.HANDLE, c.c_void_p, w.DWORD, c.c_void_p, c.c_void_p
    )
    _close = _api("CloseHandle", w.BOOL, w.HANDLE)
    _volume = _api(
        "GetVolumeInformationByHandleW",
        w.BOOL,
        w.HANDLE,
        w.LPWSTR,
        w.DWORD,
        c.c_void_p,
        c.c_void_p,
        c.c_void_p,
        w.LPWSTR,
        w.DWORD,
    )
    _drive = _api("GetDriveTypeW", w.UINT, w.LPCWSTR)


def journal(root):
    """功能名：取得本地 NTFS 日志边界。
    适用条件：资料库位于固定盘且系统可提供更新序号。
    子功能：确认卷类型、卷号、日志代次、有效起点和下一个序号。
    不适用条件：共享盘、无日志或不认识的返回结构必须回退。
    """
    if os.name != "nt" or _drive(root.anchor) != 3:
        return None
    handle = _open(str(root), 0, 7, None, _OPEN_EXISTING, _DIRECTORY | _NO_FOLLOW, None)
    if handle == _INVALID:
        return None
    try:
        name = c.create_unicode_buffer(32)
        serial = w.DWORD()
        if (
            not _volume(handle, None, 0, c.byref(serial), None, None, name, len(name))
            or name.value != "NTFS"
        ):
            return None
        data = c.create_string_buffer(128)
        used = w.DWORD()
        if (
            not _control(
                handle, _QUERY_JOURNAL, None, 0, data, len(data), c.byref(used), None
            )
            or used.value < 56
        ):
            return None
        identity, first, next_usn, lowest = struct.unpack_from("<Qqqq", data)
        if not identity or not 0 <= max(first, lowest) <= next_usn:
            return None
        return serial.value, identity, max(first, lowest), next_usn
    finally:
        _close(handle)


class Probe:
    """一个工作线程独占一组定长输出缓冲区。"""

    def __init__(self, volume):
        """功能名：分配单次复核缓冲。
        适用条件：已取得同卷的连续日志边界。
        子功能：隔离每个线程的文件属性和更新序号。
        不适用条件：不保留任何跨次打开的文件句柄。
        """
        self.volume = volume
        self.info = c.create_string_buffer(52)
        self.basic = c.create_string_buffer(40)
        self.data = c.create_string_buffer(1024)
        self.used = w.DWORD()

    def inspect(self, leaf, size, previous):
        """功能名：在独占读取句柄上比较文件版本。
        适用条件：已逐层检查目录，目标为内容寻址的普通文件。
        子功能：核对单链接、长度、卷号、文件号、父目录号和 USN。未知或变动的原件在同一打开期间复验字节。
        不适用条件：不支持写入冲突、未知记录版本或以时间戳代替日志。系统能力缺失时由上层全核。
        """
        handle = _open(
            leaf, 0x80000000, _EXCLUSIVE, None, _OPEN_EXISTING, _NO_FOLLOW, None
        )
        if handle == _INVALID:
            raise OSError("file_busy")
        try:
            if not _info(handle, self.info):
                raise OSError("file_info")
            # BY_HANDLE_FILE_INFORMATION，排除目录、重解析点和硬链接。
            flags, mtime, volume, high, low, links, hi, lo = struct.unpack_from(
                "<I16xQ6I", self.info
            )
            check(
                not flags & 0x410 and links == 1 and not high and low == size,
                "integrity",
            )
            if (
                volume != self.volume
                or not _control(
                    handle,
                    _FILE_USN,
                    None,
                    0,
                    self.data,
                    len(self.data),
                    c.byref(self.used),
                    None,
                )
                or self.used.value < 60
            ):
                raise OSError("file_usn")
            length, major, minor, ident, parent, usn = struct.unpack_from(
                "<IHHQQq", self.data
            )
            if (
                major != 2
                or minor
                or not 60 <= length <= self.used.value
                or usn <= 0
                or ident != (hi << 32 | lo)
            ):
                raise OSError("file_version")
            # NTFS 可能合并一次打开期间的多次改写，额外核对系统变更时间。
            if not _basic(handle, 0, self.basic, len(self.basic)):
                raise OSError("file_basic")
            changed = struct.unpack_from("<q", self.basic, 24)[0]
            stamp = (ident, parent, usn, mtime, changed, flags)
            if previous == stamp:
                return stamp, None
            raw = c.create_string_buffer(size + 1)
            if not _read(handle, raw, size + 1, c.byref(self.used), None):
                raise OSError("read_file")
            check(self.used.value == size, "integrity")
            return stamp, raw[:size]
        finally:
            _close(handle)
