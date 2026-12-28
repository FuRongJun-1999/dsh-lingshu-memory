"""启动失败时给桌面和标准流同一条提示，不变更目录、身份或系统策略。"""
from __future__ import annotations

import ctypes
import os

from .durability import LockBusyError


def _below_medium() -> bool:
    """功能名：识别 Windows 低完整性进程。适用条件：本进程在读写资料时已被拒绝。
    子功能：只查询当前进程令牌的完整性 SID，比较末段等级，无法查询时用通用说明。
    不适用条件：不推断具体目录授权，不提权、不调整标签或访问控制。
    """
    if os.name != "nt":
        return False
    from ctypes import wintypes as wt

    try:
        api = ctypes.WinDLL("advapi32", use_last_error=True)
        query = api.GetTokenInformation
        query.argtypes = (wt.HANDLE, ctypes.c_int, wt.LPVOID, wt.DWORD, wt.LPDWORD)
        query.restype = wt.BOOL
        count = api.GetSidSubAuthorityCount
        count.argtypes = (wt.LPVOID,)
        count.restype = ctypes.POINTER(ctypes.c_ubyte)
        part = api.GetSidSubAuthority
        part.argtypes = (wt.LPVOID, wt.DWORD)
        part.restype = wt.LPDWORD
        # GetCurrentProcessToken() 是只读伪句柄，无需 CloseHandle。
        token, integrity_level = wt.HANDLE(-4), 25
        size = wt.DWORD()
        query(token, integrity_level, None, 0, ctypes.byref(size))
        if not ctypes.sizeof(wt.LPVOID) <= size.value <= 4096:
            return False
        label = ctypes.create_string_buffer(size.value)
        if not query(token, integrity_level, label, len(label), ctypes.byref(size)):
            return False
        # TOKEN_MANDATORY_LABEL 的首个字段指向系统返回的 SID。
        sid = wt.LPVOID.from_buffer(label).value
        length = count(sid)[0] if sid else 0
        return bool(length and part(sid, length - 1)[0] < 0x2000)
    except (AttributeError, OSError, ValueError):
        return False


def storage_hint(error: BaseException) -> str | None:
    """功能名：解释启动时的文件访问问题。适用条件：打开记忆已失败。
    子功能：区分持锁超时、无法打开锁文件、低完整性写入限制和普通权限错误。
    不适用条件：不显示原始异常和路径，不用其他记忆替代原件，不判定端口和校验错误。
    """
    locking = isinstance(error, LockBusyError)
    if locking and str(error) == "LOCK_BUSY":
        return "资料库可能正被占用。请稍后重试。"
    cause = error.__cause__ if locking else error
    if isinstance(cause, PermissionError):
        if _below_medium():
            return ("Windows 限制了当前程序写入记忆。请将原压缩包重新解压到桌面的新文件夹，"
                    "再双击里面的「灵枢.exe」。无需修改权限。")
        return "无法读写记忆文件夹。请查看系统是否提示拒绝访问，保留原资料。"
    if locking:
        return "无法读写记忆的锁文件。请保留原文件，不要删除它。"
    return None
