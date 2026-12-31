"""Windows 解压版的 Shell 无参数启动验收。仅合成环境，不改系统默认浏览器。"""

from contextlib import contextmanager
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

from lingshu.adapters.release import VERSION
from scripts.v4_qa import sandbox

BROWSER = """from pathlib import Path
import http.client, os, sys, urllib.parse
url = sys.argv[1]
target = urllib.parse.urlsplit(url)
assert target.scheme == 'http' and target.hostname == '127.0.0.1'
connection = http.client.HTTPConnection(target.hostname, target.port, timeout=5)
connection.request('GET', '/')
response = connection.getresponse()
assert response.status == 200 and b'<html' in response.read().lower()
connection.close()
Path(os.environ['USERPROFILE'], 'opened').write_text(url, encoding='ascii')
"""


def start_process(gui, home, *, reopened=False):
    """功能名：按 Windows 打开动作启动发行入口。适用条件：由测试进程新建的临时用户目录。
    子功能：只继承系统路径、受限 CPU 环境和临时目录，接管本次浏览器请求。不适用条件：不修改用户注册表或日常配置。
    """
    import win32con
    from win32com.shell import shell, shellcon

    local = home / "AppData/Local"
    roaming = home / "AppData/Roaming"
    temp = local / "Temp"
    for path in (temp, roaming):
        path.mkdir(parents=True, exist_ok=reopened)
    env = sandbox(home)
    env.pop("DSH_HOME")
    env.pop("CODEX_HOME")
    sink = home / "browser.py"
    sink.write_text(BROWSER, encoding="ascii")
    python = Path(sys._base_executable).with_name("pythonw.exe")
    assert python.is_file() and gui.is_file()
    env.update(
        LOCALAPPDATA=str(local),
        APPDATA=str(roaming),
        TEMP=str(temp),
        TMP=str(temp),
        BROWSER=f'"{python.as_posix()}" -B -I "{sink.as_posix()}" %s',
    )
    with patch.dict(os.environ, env, clear=True):
        result = shell.ShellExecuteEx(
            fMask=shellcon.SEE_MASK_NOCLOSEPROCESS | shellcon.SEE_MASK_FLAG_NO_UI,
            lpVerb="open",
            lpFile=str(gui),
            lpDirectory=str(gui.parent),
            nShow=win32con.SW_HIDE,
        )
    return result["hProcess"]


def activate(pid, version=VERSION):
    """功能名：激活本次窗口的首个按钮。适用条件：程序标题和进程编号一致。
    子功能：只向新进程的启动窗口发送按键，核对当前构建版本。不适用条件：不接管桌面输入、现有窗口或其他实例。
    """
    import win32api
    import win32gui
    import win32process
    import win32con

    for _ in range(220):
        windows = []
        win32gui.EnumWindows(lambda w, l: l.append(w) or True, windows)
        matches = [
            w
            for w in windows
            if win32process.GetWindowThreadProcessId(w)[1] == pid
            and f"灵枢 {version} · 本机试用版" in win32gui.GetWindowText(w)
        ]
        if not matches:
            time.sleep(0.05)
            continue
        (top,) = matches
        children = []
        win32gui.EnumChildWindows(top, lambda w, l: l.append(w) or True, children)
        buttons = [
            w
            for w in children
            if win32gui.GetClassName(w) == "Button"
            and win32gui.GetWindowLong(w, win32con.GWL_STYLE) & win32con.WS_VISIBLE
        ]
        if len(buttons) < 6:
            time.sleep(0.05)
            continue
        time.sleep(0.15)
        btn = min(buttons, key=lambda w: win32gui.GetWindowRect(w)[1])
        assert win32process.GetWindowThreadProcessId(btn)[1] == pid
        for vk in (win32con.VK_TAB, win32con.VK_RETURN):
            code = win32api.MapVirtualKey(vk, 0) * 65536
            win32gui.PostMessage(btn, win32con.WM_KEYDOWN, vk, code + 1)
            win32gui.PostMessage(btn, win32con.WM_KEYUP, vk, 0xC0000001 + code)
            time.sleep(0.08)
        return top
    raise AssertionError("没有识别到本次构建的启动窗口")


@contextmanager
def launch(exe, folder, *, allow_stop=False):
    """功能名：等待实际工作台自动打开。适用条件：Windows、pywin32、独立解压目录。
    子功能：检查普通完整性、默认文件和浏览器回环，再交给 DSH 实测。不适用条件：不评估真人双击和默认浏览器弹窗。
    """
    with shell_pair(exe, folder) as open_window, open_window() as (url, home, stop):
        yield (url, home, stop) if allow_stop else (url, home)


@contextmanager
def shell_pair(exe, folder):
    """功能名：复用一次性用户目录。适用条件：已解压的可信测试包。
    子功能：可先完整退出再从原目录启动，原连接与原记录保留。不适用条件：不得指定已有用户主目录。
    """
    if not __debug__ or os.environ.get("CUDA_VISIBLE_DEVICES") != "-1":
        raise SystemExit("请使用隔离 CPU 验收环境")
    assert exe.resolve().is_relative_to(folder.resolve())
    with TemporaryDirectory(dir=folder, prefix="工作台 ") as tmp:
        home = Path(tmp)
        reopened = False

        @contextmanager
        def open_window():
            """功能名：重新启动同一窗口。适用条件：上一个测试进程已退出。
            子功能：同一临时目录重新取得地址。不适用条件：不并行启动两个工作台。
            """
            nonlocal reopened
            with _window(exe, home, reopened) as result:
                yield result
            reopened = True

        yield open_window


@contextmanager
def _window(exe, home, reopened, *, version=VERSION):
    """功能名：从 Windows Shell 启动。适用条件：当前测试创建的合成用户目录。
    子功能：重开时丢弃旧回环地址，要求本次程序完成新的加载。不适用条件：不复用桌面已有进程。
    """
    import win32con
    import win32gui
    import win32process
    import win32security
    import win32event

    gui = exe.with_name("灵枢.exe")
    if reopened:
        assert (home / "AppData/Local/Lingshu/default/journal.json").is_file()
        (home / "opened").write_text("", encoding="ascii")
    handle = start_process(gui, home, reopened=reopened)
    top = None
    pid = 0

    def stop():
        """功能名：提前关闭本次启动器。适用条件：独立启动器进程仍由本次调用持有。
        子功能：核对进程归属和正常退出，保留临时资料供提醒核验。不适用条件：不关闭其他窗口。
        """
        if win32event.WaitForSingleObject(handle, 0) == 0:
            return
        if (
            top
            and win32gui.IsWindow(top)
            and win32process.GetWindowThreadProcessId(top)[1] == pid
        ):
            win32gui.PostMessage(top, win32con.WM_CLOSE, 0, 0)
        if win32event.WaitForSingleObject(handle, 6000) != 0:
            win32process.TerminateProcess(handle, 9)
            win32event.WaitForSingleObject(handle, 3000)
            raise AssertionError("工作台未正常退出")

    try:
        token = win32security.OpenProcessToken(handle, win32con.TOKEN_QUERY)
        try:
            sid = win32security.GetTokenInformation(
                token, win32security.TokenIntegrityLevel
            )
            level = win32security.ConvertSidToStringSid(
                sid[0] if isinstance(sid, tuple) else sid
            )
            assert level.endswith("-8192")
        finally:
            token.Close()
        pid = win32process.GetProcessId(handle)
        assert pid and pid != os.getpid()
        top = activate(pid, version)
        response = home / "opened"
        for _ in range(260):
            if response.is_file() and response.stat().st_size:
                break
            time.sleep(0.05)
        url = response.read_text(encoding="ascii")
        assert url.startswith("http://127.0.0.1:")
        assert (home / "AppData/Local/Lingshu/default/journal.json").is_file()
        if not reopened:
            assert not any((home / p).exists() for p in (".dsh", ".codex"))
        print(
            "PASS Windows Shell open",
            version,
            "no arguments, medium integrity,",
            "reopened" if reopened else "new default",
            "automatic local HTTP",
            flush=True,
        )
        yield url, home, stop
    finally:
        try:
            stop()
        finally:
            handle.Close()
