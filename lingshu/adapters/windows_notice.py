"""Windows 本机提醒。只向系统交付固定的无内容文字，区分请求被接收和系统报告展示。"""

from __future__ import annotations

import ctypes as c
from ctypes import wintypes as w
from contextlib import contextmanager
import os
from time import monotonic, sleep

CAPTION = "灵枢 · 任务提醒"
MESSAGE = "有安排到了提醒时间。请打开灵枢，在「任务」中查看。"


def _function(lib, name, result, *args):
    """功能名：绑定 Windows 接口。适用条件：平台检查通过且已知参数类型。
    子功能：固定句柄宽度及返回值，避免 64 位截断。不适用条件：不动态加载用户提供的程序。
    """
    func = getattr(lib, name)
    func.restype = result
    func.argtypes = args
    return func


@contextmanager
def worker(name):
    """功能名：标记本次提醒后台存活。适用条件：本机已启用的同一实例和设置版次。
    子功能：同一会话仅一进程持有该对象，进程结束时自动释放。不适用条件：不登记启动项、系统服务或常驻任务。
    """
    if os.name != "nt":
        yield False
        return
    k = c.WinDLL("kernel32", use_last_error=True)
    create = _function(k, "CreateMutexW", w.HANDLE, c.c_void_p, w.BOOL, w.LPCWSTR)
    close = _function(k, "CloseHandle", w.BOOL, w.HANDLE)
    c.set_last_error(0)
    handle = create(None, False, name)
    previous = c.get_last_error()
    if not handle:
        raise c.WinError(previous)
    try:
        yield previous != 183
    finally:
        close(handle)


def running(name):
    """功能名：检查本会话的后台。适用条件：Windows 工作台。
    子功能：仅打开已存在的具名对象，无需靠写心跳确认。不适用条件：不以设置值代替进程运行情况。
    """
    if os.name != "nt":
        return False
    k = c.WinDLL("kernel32", use_last_error=True)
    handle = _function(k, "OpenMutexW", w.HANDLE, w.DWORD, w.BOOL, w.LPCWSTR)(
        0x100000, False, name
    )
    if not handle:
        return False
    _function(k, "CloseHandle", w.BOOL, w.HANDLE)(handle)
    return True


def show(on_result, enabled):
    """功能名：发送一次不带内容的系统提醒。适用条件：工作台已启用，确有生效安排到点。
    子功能：等待通知区域回调，只有系统报告展示才记 displayed。尊重静默设置，关闭后移除图标。
    不适用条件：不能证明真人已看、执行或核准，不携带任务正文，不唤醒模型。
    """
    if os.name != "nt":
        on_result("unsupported")
        return
    shell = c.WinDLL("shell32", use_last_error=True)
    user = c.WinDLL("user32", use_last_error=True)
    kernel = c.WinDLL("kernel32", use_last_error=True)
    proc = c.WINFUNCTYPE(c.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)

    class Window(c.Structure):
        """消息接收窗口定义。"""

        _fields_ = [
            ("style", w.UINT),
            ("proc", proc),
            ("classExtra", c.c_int),
            ("wndExtra", c.c_int),
            ("module", w.HINSTANCE),
            ("icon", w.HICON),
            ("cursor", w.HANDLE),
            ("brush", w.HBRUSH),
            ("menu", w.LPCWSTR),
            ("name", w.LPCWSTR),
        ]

    class Notification(c.Structure):
        """通知区域约定的完整宽字符布局。"""

        _fields_ = [
            ("size", w.DWORD),
            ("hwnd", w.HWND),
            ("id", w.UINT),
            ("flags", w.UINT),
            ("callback", w.UINT),
            ("icon", w.HICON),
            ("tip", w.WCHAR * 128),
            ("state", w.DWORD),
            ("mask", w.DWORD),
            ("info", w.WCHAR * 256),
            ("version", w.UINT),
            ("heading", w.WCHAR * 64),
            ("style", w.DWORD),
            ("guid", w.BYTE * 16),
            ("balloon", w.HICON),
        ]

    register = _function(user, "RegisterClassW", w.ATOM, c.POINTER(Window))
    remove = _function(user, "UnregisterClassW", w.BOOL, w.LPCWSTR, w.HINSTANCE)
    create = _function(
        user,
        "CreateWindowExW",
        w.HWND,
        w.DWORD,
        w.LPCWSTR,
        w.LPCWSTR,
        w.DWORD,
        c.c_int,
        c.c_int,
        c.c_int,
        c.c_int,
        w.HWND,
        w.HMENU,
        w.HINSTANCE,
        c.c_void_p,
    )
    destroy = _function(user, "DestroyWindow", w.BOOL, w.HWND)
    default = _function(
        user, "DefWindowProcW", c.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM
    )
    peek = _function(
        user, "PeekMessageW", w.BOOL, c.POINTER(w.MSG), w.HWND, w.UINT, w.UINT, w.UINT
    )
    dispatch = _function(user, "DispatchMessageW", c.c_ssize_t, c.POINTER(w.MSG))
    notify = _function(
        shell, "Shell_NotifyIconW", w.BOOL, w.DWORD, c.POINTER(Notification)
    )
    icon = _function(user, "LoadIconW", w.HICON, w.HINSTANCE, c.c_void_p)(None, 32516)
    module = _function(kernel, "GetModuleHandleW", w.HINSTANCE, w.LPCWSTR)(None)
    callback = 0x8018
    events = []

    @proc
    def receive(hwnd, message, wp, lp):
        """功能名：接收系统显示反馈。适用条件：当前进程内的单个临时通知。
        子功能：只接纳通知消息，不执行任何点击指令。不适用条件：不以窗口创建成功表示送达。
        """
        if message == callback:
            events.append(lp & 0xFFFF)
            return 0
        return default(hwnd, message, wp, lp)

    name = "LingshuReminder." + str(os.getpid())
    cls = Window(proc=receive, module=module, name=name)
    if not register(c.byref(cls)):
        on_result("failed")
        return
    hwnd = None
    added = False
    try:
        hwnd = create(0, name, None, 0, 0, 0, 0, 0, None, None, module, None)
        if not hwnd or not icon or not enabled():
            on_result("failed" if not hwnd or not icon else "stopped")
            return
        job = Notification(
            size=c.sizeof(Notification),
            hwnd=hwnd,
            id=1,
            flags=7,
            callback=callback,
            icon=icon,
            tip=CAPTION,
            version=4,
        )
        ptr = c.byref(job)
        added = notify(0, ptr)
        if not added or not notify(4, ptr):
            on_result("failed")
            return
        job.flags = 0x10
        job.info = MESSAGE
        job.heading = CAPTION
        job.style = 0x91
        if not enabled():
            on_result("stopped")
            return
        if not notify(1, ptr):
            on_result("failed")
            return
        limit = monotonic() + 12
        sent = False
        next_check = monotonic() + 0.5
        msg = w.MSG()
        while monotonic() < limit:
            while peek(c.byref(msg), None, 0, 0, 1):
                dispatch(c.byref(msg))
            if 0x402 in events and not sent:
                sent = True
                on_result("displayed")
                limit = monotonic() + 9
            if any(x in events for x in (0x403, 0x404, 0x405)):
                break
            if monotonic() >= next_check:
                if not enabled():
                    break
                next_check = monotonic() + 0.5
            sleep(0.08)
        if not sent:
            on_result("unconfirmed")
    finally:
        if added:
            notify(2, ptr)
        if hwnd:
            destroy(hwnd)
        remove(name, module)
