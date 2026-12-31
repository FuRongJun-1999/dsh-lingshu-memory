"""只为维护者的隔离自动化编译，不得导入交付入口或进入发行目录。"""
import json
import os
import shutil
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from importlib.resources import files
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory
from unittest.mock import patch

from lingshu import desktop
from lingshu.demo import examples
from lingshu.studio.server import ASSETS
from scripts.windows_trial import compatible


@contextmanager
def trial_home(prefix: str) -> Iterator[str]:
    """功能名：在指定的应用目录内隔离联验。适用条件：已指定绝对的本机目录。
    子功能：在 Windows 只创建一次，拒绝时立即失败，结束时仅回收本次独占的原目录。
    不适用条件：不在写入被拒时换目录，其他平台的原有源码练习仍使用系统临时目录。
    """
    if os.name != "nt" and "LOCALAPPDATA" not in os.environ:
        with TemporaryDirectory(prefix=prefix) as tmp:
            yield tmp
        return
    base = Path(os.environ.get("LOCALAPPDATA", ""))
    if not base.is_absolute() or base.anchor.startswith(("//", "\\\\")):
        raise OSError("需要本机应用数据目录")
    base = base.resolve(strict=True)
    folder = base / (prefix + token_hex(8))
    if folder.parent != base:
        raise OSError("自检位置不符")
    # Windows 上临时目录函数可能把拒绝写入误判为重名，反复申请新目录。
    folder.mkdir(mode=0o700)
    created = folder.lstat()
    try:
        yield str(folder)
    finally:
        if folder.resolve(strict=True) != folder or not os.path.samestat(created, folder.lstat()):
            raise OSError("自检目录已变更")
        shutil.rmtree(folder)


def isolated_studio() -> int:
    """功能名：独立测试程序工作台联验。适用条件：隔离测试进程在标准输入等待关闭。
    子功能：在临时主目录开服，隔离两个助手，回传本次地址和临时位置，断开即回收。
    不适用条件：不接收外部实例目录，不能代替首次使用者计时。
    """
    import tkinter as tk

    with trial_home("灵枢 临时联验 ") as tmp, patch.dict(os.environ, {
        "LOCALAPPDATA": tmp, "USERPROFILE": tmp, "HOME": tmp, "DSH_HOME": "", "CODEX_HOME": "",
    }):
        root = tk.Tk()
        root.withdraw()
        shell = desktop.Launcher(root)
        try:
            with patch.object(desktop.webbrowser, "open", return_value=True) as browser:
                panel = shell.area.winfo_children()[0]
                next(b for b in panel.winfo_children() if b.cget("text") == "开始使用").invoke()
                if not shell.url or not browser.called or not (Path(tmp) / "Lingshu/default").is_dir():
                    return 2
            print(shell.url, flush=True)
            print(json.dumps(tmp), flush=True)
            sys.stdin.readline()
        finally:
            shell.service.stop()
            root.destroy()
    return 0


def preview_click(root, accept: bool) -> list[str]:
    """功能名：在隔离启动器里点击实际的回退清单。适用条件：本进程创建的隐藏测试窗口。
    子功能：读出可滚动的说明，按可见按钮文字取消或确认。不适用条件：不查找桌面其他窗口。
    """
    import tkinter as tk

    results = []

    def choose():
        """功能名：核对单个预览窗。适用条件：本次测试的模态对话框。
        子功能：只点击指定的回退按钮，找不到时关闭窗口并让检查失败。不适用条件：不向命令行传入路径。
        """
        windows = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
        if len(windows) != 1:
            return
        dialog, = windows
        try:
            widgets = [child for box in dialog.winfo_children() for child in box.winfo_children()]
            listing, = [w for w in widgets if isinstance(w, tk.Text)]
            button, = [w for w in widgets if isinstance(w, tk.Button)
                       and w.cget("text") == ("确认退回" if accept else "暂不回退")]
            if dialog.title() == "回退前核对" and listing.cget("state") == "disabled":
                results.append(listing.get("1.0", "end"))
                button.invoke()
        finally:
            if dialog.winfo_exists():
                dialog.destroy()

    root.after(0, choose)
    return results


def repeat_click(shell, click, label: str, choice: str) -> None:
    """功能名：点击再次升级的真实副本选择。适用条件：隔离驱动的隐藏启动器。
    子功能：核对提示、位置和三个明确选项，再按文字点选。不适用条件：不查找其他窗口。
    """
    import tkinter as tk
    root = shell.root
    selected = []

    def choose():
        """功能名：核对单个选择框。适用条件：完整副本已发生变化。
        子功能：检查两份路径、分开保留的说明和取消按钮。不适用条件：不使用屏幕坐标或默认选中值。
        """
        dialog, = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
        try:
            widgets = dialog.winfo_children()
            labels = " ".join(w.cget("text") for w in widgets if isinstance(w, tk.Label))
            buttons = {w.cget("text"): w for w in widgets if isinstance(w, tk.Button)}
            if (dialog.title() == "选择继续使用的记忆" and "不会自动合并" in labels
                    and "complete" in labels and "previous" in labels
                    and set(buttons) == {"暂不选择", "仅升级旧版副本", "打开新版完整副本"}):
                selected.append(choice)
                buttons[choice].invoke()
        finally:
            if dialog.winfo_exists():
                dialog.destroy()

    after = root.after(0, choose)
    click(shell, label)
    root.after_cancel(after)
    if selected != [choice]:
        raise ValueError("未明确选择再次升级来源")


def repeat_steps(shell, click, full: Path) -> None:
    """功能名：回退后分开使用两份记忆。适用条件：仅在指定的临时样本中已有新记录。
    子功能：取消、打开完整副本、取消切换、恢复再选和只升级旧版，最后重开完整副本。
    不适用条件：不触碰实际用户会话、助手设置或日常升级。
    """
    again = full.parent.parent.with_name("2")
    shell.stop()
    repeat_click(shell, click, "再次升级", "暂不选择")
    if shell.url or again.exists():
        raise ValueError("取消后出现新升级")
    repeat_click(shell, click, "再次升级", "打开新版完整副本")
    if not shell.url or again.exists() or shell.service.server.session.store.path.parent != full:
        raise ValueError("未打开完整副本")
    shell.stop()
    repeat_click(shell, click, "再次升级", "仅升级旧版副本")
    if shell.url or shell.upgrade_state != (again, "prepared"):
        raise ValueError("未保留备份")
    repeat_click(shell, click, "继续升级", "打开新版完整副本")
    if not shell.url or shell.service.server.session.store.path.parent != full:
        raise ValueError("恢复时遗漏上次的完整副本")
    shell.stop()
    repeat_click(shell, click, "继续升级", "仅升级旧版副本")
    if not shell.url or shell.service.server.session.store.path.parent != again / "instance":
        raise ValueError("没有按所选来源切换")
    shell.stop()
    click(shell, "上次的完整副本")
    if not shell.url or shell.service.server.session.store.path.parent != full:
        raise ValueError("未能找回上次的完整副本")


def isolated_renewal() -> int:
    """功能名：逐步点击单人格升级界面。适用条件：只含合成资料的独立工作区。
    子功能：测试首次选择、取消、重开、回退和再次选择。不适用条件：任意目录、真实审批或发布程序。
    """
    import tkinter as tk
    from tkinter import messagebox

    with trial_home("灵枢 单人格联验 ") as tmp, patch.dict(os.environ, {
        "LOCALAPPDATA": tmp, "USERPROFILE": tmp, "HOME": tmp,
        "DSH_HOME": str(Path(tmp)/".dsh"), "CODEX_HOME": str(Path(tmp)/".codex"),
    }):
        root = tk.Tk()
        root.withdraw()
        shell = desktop.Launcher(root)
        print(json.dumps(tmp), flush=True)
        selected = []
        labels = []
        choices = {"view": "单独查看新版完整副本", "old": "仅升级旧版副本",
                   "complete": "继续使用新版完整副本", "cancel": "暂不选择"}

        def select():
            """功能名：在独立窗口点选。适用条件：回退后再次使用。
            子功能：核对两份路径、变化、按钮和取消。不适用条件：通过坐标操作桌面。
            """
            dialog, = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
            try:
                controls = dialog.winfo_children()
                text = " ".join(w.cget("text") for w in controls if isinstance(w, tk.Label))
                buttons = {w.cget("text"):w for w in controls if isinstance(w, tk.Button)}
                if (set(buttons) == set(choices.values()) and "不会自动合并" in text
                        and "complete" in text and "default" in text):
                    labels.append(text)
                    selected.append(action)
                    buttons[choices[action]].invoke()
            finally:
                if dialog.winfo_exists():
                    dialog.destroy()

        try:
            for line in sys.stdin:
                action = line.strip()
                if action == "exit":
                    return 0
                if action not in ("start", "deny", "stop", "undo", "back", *choices):
                    return 2
                expected = {"stop": "结束服务", "undo": "退回 1.0.10", "back": "退回 1.0.10"}.get(action,"开始使用")
                buttons = [w for row in shell.area.winfo_children() for w in row.winfo_children()
                           if isinstance(w, tk.Button) and w.cget("text") == expected]
                if len(buttons)!=1:
                    raise ValueError("启动器入口缺失")
                selected.clear()
                labels.clear()
                with (patch.object(messagebox, "askokcancel", return_value=action not in ("deny", "undo")) as ok,
                      patch.object(messagebox, "showinfo") as info, patch.object(messagebox, "showerror") as error,
                      patch.object(desktop.webbrowser, "open", return_value=True)):
                    token = root.after(0, select) if action in choices else None
                    buttons[0].invoke()
                    if token:
                        root.after_cancel(token)
                        if selected!=[action]:
                            raise ValueError("未进入副本选择")
                    if error.called:
                        raise ValueError("升级未完成")
                    print(json.dumps(dict(opened=bool(shell.url), url=shell.url, choice=labels, notice=shell.notice.cget("text"),
                                         review=[v.kwargs.get("detail","") for v in ok.call_args_list],
                                         notices=[v.kwargs.get("detail","") for v in info.call_args_list])), flush=True)
            return 2
        finally:
            shell.close()


def isolated_upgrade() -> int:
    """功能名：用单独冻结的启动器按钮联验旧版升级和退回。适用条件：只在本进程生成的空白测试目录操作。
    子功能：等待测试器放入旧版样本，模拟一次文件夹点选和确认，分段供真实助手核对。
    不适用条件：拒绝外部路径与任意动作，不读日常应用配置或真正打开系统浏览器。
    """
    import tkinter as tk
    from tkinter import filedialog, messagebox

    def click(shell, label):
        """功能名：定位并点击唯一按钮。适用条件：真实启动器的当前菜单。
        子功能：按用户可见名称定位，缺失或重复均报错。不适用条件：不代为编辑配置。
        """
        buttons = [button for row in shell.area.winfo_children() for button in row.winfo_children()
                   if isinstance(button, tk.Button) and button.cget("text") == label]
        if len(buttons) != 1:
            raise ValueError("missing button")
        buttons[0].invoke()

    with trial_home("灵枢 旧版联验 ") as tmp, patch.dict(os.environ, {
        "LOCALAPPDATA": tmp, "USERPROFILE": tmp, "HOME": tmp, "DSH_HOME": "", "CODEX_HOME": "",
    }):
        print(json.dumps(tmp), flush=True)
        if sys.stdin.readline().strip() != "ready":
            return 2
        root = tk.Tk()
        root.withdraw()
        shell = desktop.Launcher(root)
        try:
            with (patch.object(filedialog, "askdirectory", side_effect=[str(Path(tmp) / "旧个人记忆")]) as pick,
                  patch.object(messagebox, "askokcancel", side_effect=[True, False, True, False, True]) as confirm,
                  patch.object(messagebox, "showinfo") as show, patch.object(messagebox, "showerror") as error,
                  patch.object(desktop.webbrowser, "open", return_value=True) as browser):
                click(shell, "从 1.0.9 升级")
                if shell.url or shell.upgrade_state[1] != "prepared":
                    return 3
                click(shell, "继续升级")
                if not shell.url or shell.upgrade_state[1] != "active":
                    return 4
                shell.stop()
                click(shell, "开始使用")
                if error.called or not shell.url or browser.call_count != 2:
                    return 5
                print(shell.url, flush=True)
                if sys.stdin.readline().strip() != "return":
                    return 6
                shell.stop()
                cancel = preview_click(root, False)
                click(shell, "退回 1.0.9")
                if len(cancel) != 1 or shell.upgrade_state[1] != "active" or shell.url:
                    return 7
                approved = preview_click(root, True)
                click(shell, "退回 1.0.9")
                if (error.called or pick.call_count != 1 or confirm.call_count != 3 or show.call_count != 1
                        or shell.upgrade_state[1] != "returned" or not shell.url or approved != cancel
                        or "打开新版完整副本" not in approved[0] or "旧版副本" not in show.call_args.kwargs["detail"]):
                    return 8
                result = shell.upgrade_state[0] / "return"
                if shell.service.server.session.store.path.parent != result / "previous":
                    return 10
                shell.stop()
                click(shell, "打开新版完整副本")
                if shell.url:
                    return 11
                click(shell, "打开新版完整副本")
                if not shell.url or shell.service.server.session.store.path.parent != result / "complete":
                    return 12
                shell.stop()
                click(shell, "打开旧版记忆")
                if not shell.url or browser.call_count != 5 or confirm.call_count != 5 or pick.call_count != 1:
                    return 9
                print(shell.url, flush=True)
                if sys.stdin.readline().strip() == "repeat":
                    confirm.side_effect = [True, False, True, True]
                    repeat_steps(shell, click, result / "complete")
                    if error.called or pick.call_count != 1 or confirm.call_count != 9:
                        return 13
                    print(shell.url, flush=True)
                    sys.stdin.readline()
        finally:
            shell.service.stop()
            root.destroy()
    return 0


def first_use() -> int:
    """功能名：核验首次启动。适用条件：Windows 的临时应用目录。
    子功能：验证应用目录可写，两次打开同一人格并核对权限及高级回退。不适用条件：不启动系统浏览器或访问日常目录。
    """
    import tkinter as tk
    from lingshu.adapters.connection import configuration

    with trial_home("灵枢 桌面测试 ") as folder, patch.dict(os.environ, {
        "LOCALAPPDATA": folder, "USERPROFILE": folder, "HOME": folder, "DSH_HOME": "", "CODEX_HOME": "",
    }):
        root = tk.Tk()
        root.withdraw()
        shell = desktop.Launcher(root)
        path = Path(folder) / "Lingshu" / "default"
        try:
            with patch.object(desktop.webbrowser, "open", return_value=True) as browser:
                previous = None
                for _ in range(2):
                    panel = shell.area.winfo_children()[0]
                    next(b for b in panel.winfo_children() if b.cget("text") == "开始使用").invoke()
                    if not shell.url or not path.is_dir() or not browser.called:
                        return 2
                    session = desktop.session_for("open_instance", path)
                    if session.persona.dashboard()["mode"] != "ask" or not configuration(path):
                        return 3
                    if previous and previous != session.store.scope:
                        return 4
                    previous = session.store.scope
                    shell.service.stop()
                    shell.url = ""
                    shell.menu()
                    browser.reset_mock()
            from tkinter import filedialog, messagebox
            from lingshu.adapters.journal import local_store
            single = Path(folder)/"旧副本"
            single.mkdir(mode=0o700)
            local_store(single, create=True)
            plan = Path(folder)/"灵枢升级"
            button = next(b for row in shell.area.winfo_children()
                          for b in row.winfo_children() if isinstance(b, tk.Button) and b.cget("text") == "其他升级选项")
            with (patch.object(filedialog, "askdirectory", side_effect=[single, folder, single, plan]),
                  patch.object(messagebox, "askyesnocancel", side_effect=[True, True, False]),
                  patch.object(messagebox, "askokcancel", return_value=True),
                  patch.object(messagebox, "showinfo") as show, patch.object(messagebox, "showerror") as error):
                button.invoke()
                preview = preview_click(root, True)
                button.invoke()
                if (error.called or show.call_count != 2 or not (plan/"return/complete/journal.json").exists()
                        or not preview or "不自动打开" not in preview[0] or "没有新增变更" not in preview[0]):
                    return 5
            return 0
        finally:
            shell.service.stop()
            root.destroy()


def storage_probe() -> None:
    """功能名：用独立验收程序复查写入与重开。适用条件：维护者创建的一次性目录。
    子功能：核对合成原件、提交索引和重开结果。不适用条件：不使用真实账本。
    """
    with trial_home("灵枢 资源自检 ") as folder:
        created = desktop.session_for("create", folder)
        store = created.store
        for index, (known, changes) in enumerate(examples(date(2026, 12, 1))):
            store.write(
                changes,
                expected=store.read().head,
                token=f"trial-{index}",
                known=known,
            )
        home = Path(folder)
        if not (home / "journal.sqlite3").is_file() or not any(
            (home / "originals").rglob("*.md")
        ):
            raise RuntimeError("试用库缺少提交索引或 Markdown 原件")
        opened = desktop.session_for("open", folder)
        if store.read().dump() != opened.store.read().dump():
            raise RuntimeError("临时库重开不一致")


def main(pins: tuple) -> int:
    """功能名：运行独立联验程序。适用条件：同源安装件、单独构建且只含合成资料的隔离进程。
    子功能：用同源构建期核验表检查工作目录、程序清单和工作台资源，仅在驱动内指定同批 MCP 所在位置。
    不适用条件：不接受用户资料位置，不打开在用助手，不可用于发布。
    """
    if not getattr(sys, "frozen", False) or len(sys.argv) != 3:
        return 2
    _, mode, path = sys.argv
    home, bundle = Path.cwd().resolve(), Path(path).resolve(strict=True)
    if (not all(os.environ.get(name) and Path(os.environ[name]).resolve() == home
                for name in ("HOME", "USERPROFILE", "TMP", "TEMP", "APPDATA"))
            or not os.environ.get("LOCALAPPDATA") or not compatible(bundle, pins=pins)):
        return 2
    base = Path(os.environ["LOCALAPPDATA"]).resolve()
    if base != home and not (base.parent == home and base.is_file()):
        return 2
    metadata = json.loads((bundle / "_internal/bundle.json").read_bytes())
    if metadata.get("source") != pins[0]:
        return 12
    for name in ASSETS:
        if files("lingshu.studio").joinpath(name).read_bytes() != (bundle / "_internal/lingshu/studio" / name).read_bytes():
            return 12
    with patch.object(sys, "executable", str(bundle / "灵枢.exe")):
        try:
            if mode == "studio":
                return isolated_studio()
            if mode == "renewal":
                return isolated_renewal()
            if mode == "upgrade":
                return isolated_upgrade()
            if mode == "first":
                storage_probe()
                return first_use()
            return 2
        except OSError:
            return 10
