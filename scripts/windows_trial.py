"""未签名的本机工作台入口。仅显式自检使用临时合成资料。"""

import sys
import os
import json
import stat
from hashlib import sha256
from datetime import date
from pathlib import Path
from importlib.resources import files
from collections.abc import Iterator
from contextlib import contextmanager
from secrets import token_hex
import shutil
from tempfile import TemporaryDirectory

from lingshu import desktop
from lingshu.adapters.release import VERSION
from lingshu.demo import examples
from lingshu.studio.server import ASSETS


_MANIFEST = "_internal/bundle.json"
_SIDECAR = "_internal/lingshu-mcp.sha256"


def _unique(pairs):
    """功能名：检查清单键。适用条件：逐层解码安装清单。
    子功能：拒绝重复字段及仅大小写不同的名称。不适用条件：不依赖 JSON 对重名字段的覆盖顺序。
    """
    if len({name.casefold() for name, _ in pairs}) != len(pairs):
        raise ValueError("安装清单含重复项")
    return dict(pairs)


def _inventory(folder: Path) -> set[str]:
    """功能名：逐层清点解压文件。适用条件：启动时检查固定的程序目录。
    子功能：先检查目录再进入，拒绝链接、重解析点、异常文件及路径重名。
    不适用条件：不跟随重定向，不执行或删除多余内容。
    """
    from lingshu.adapters.durability import check_directory, check_local_file

    pending, files, seen = [folder], set(), set()
    while pending:
        directory = pending.pop()
        check_directory(directory)
        for path in directory.iterdir():
            label = path.relative_to(folder).as_posix()
            if "\\" in label or ":" in label or label.casefold() in seen:
                raise ValueError("安装目录包含无效或重复路径")
            seen.add(label.casefold())
            if stat.S_ISDIR(path.lstat().st_mode):
                pending.append(path)
            else:
                check_local_file(path)
                files.add(label)
    return files


def compatible(folder: Path) -> bool:
    """功能名：启动前检查安装件。适用条件：本机构建的单人格试用目录。
    子功能：只用实际清点的路径核对完整集合、清单、两个程序、配对摘要和资源。
    不适用条件：不能替代发行签名，也不能从可改写的本机文件证明来源。
    """
    from lingshu.adapters.instance import PROJECT

    try:
        actual = _inventory(folder)
        if _MANIFEST not in actual:
            return False
        metadata = json.loads((folder / _MANIFEST).read_text(encoding="utf8"), object_pairs_hook=_unique)
        if (not isinstance(metadata, dict) or type(metadata.get("format")) is not int or metadata["format"] != 1
                or metadata.get("version") != VERSION or metadata.get("schema") != PROJECT):
            return False
        contents = metadata.get("files")
        required = {"灵枢.exe", "lingshu-mcp.exe", _SIDECAR, "先读我.txt", "LICENSE.txt",
                    "_internal/lingshu/studio/index.html", "_internal/lingshu/studio/persona.js"}
        if (not isinstance(contents, dict) or not required.issubset(contents)
                or actual - {_MANIFEST} != contents.keys()):
            return False
        if (folder / _SIDECAR).read_text(encoding="ascii") != contents["lingshu-mcp.exe"]:
            return False
        return all(sha256((folder / label).read_bytes()).hexdigest() == expected
                   for label, expected in contents.items())
    except (OSError, ValueError, RuntimeError):
        return False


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
    """功能名：同包工作台联验。适用条件：隔离测试进程在标准输入等待关闭。
    子功能：在临时主目录开服，隔离两个助手，回传本次地址和临时位置，断开即回收。
    不适用条件：不接收外部实例目录，不能代替首次使用者计时。
    """
    import tkinter as tk
    from unittest.mock import patch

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


def isolated_upgrade() -> int:
    """功能名：用打包后的实际按钮联验旧版升级和退回。适用条件：只在本进程生成的空白测试目录操作。
    子功能：等待测试器放入旧版样本，模拟一次文件夹点选和确认，分段供真实助手核对。
    不适用条件：拒绝外部路径与任意动作，不读日常应用配置或真正打开系统浏览器。
    """
    import tkinter as tk
    from tkinter import filedialog, messagebox
    from unittest.mock import patch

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
                click(shell, "退回 1.0.9")
                if shell.upgrade_state[1] != "active" or shell.url:
                    return 7
                click(shell, "退回 1.0.9")
                if (error.called or pick.call_count != 1 or confirm.call_count != 5 or show.call_count != 1
                        or shell.upgrade_state[1] != "returned" or not shell.url):
                    return 8
                shell.stop()
                click(shell, "打开旧版记忆")
                if not shell.url or browser.call_count != 4:
                    return 9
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
    from unittest.mock import patch
    from lingshu.adapters.connection import configuration

    with trial_home("灵枢 桌面测试 ") as folder, patch.dict(os.environ, {"LOCALAPPDATA": folder}):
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
                button.invoke()
                if error.called or show.call_count != 2 or not (plan/"return/complete/journal.json").exists():
                    return 5
            return 0
        finally:
            shell.service.stop()
            root.destroy()


def smoke() -> int:
    """功能名：核对解压后的 Windows 试用包。
    适用条件：构建者显式指定自检，系统可启动 Tk。
    子功能：在应用目录检查页面资源、合成原件与提交索引、重开前后账本和练习检索。
    不适用条件：不打开已有个人资料或启动默认浏览器。
    """
    import tkinter as tk

    root = tk.Tk()
    root.withdraw()
    try:
        for name in ASSETS:
            if not files("lingshu.studio").joinpath(name).read_bytes():
                raise RuntimeError("工作台资源缺失")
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
        session = desktop.session_for("practice")
        state = session.request({"op": "state"})
        result = session.request(
            {
                "op": "find",
                "head": state["head"],
                "config": state["config"],
                "phrase": "资料",
                "history": False,
            }
        )
        if "shelf-1" not in result["ids"]:
            raise RuntimeError("试用检索未命中")
        return 0
    finally:
        root.destroy()


if __name__ == "__main__":
    if getattr(sys, "frozen", False) and not compatible(Path(sys.executable).parent):
        if Path(sys.executable).stem == "灵枢" and not sys.argv[1:]:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, "安装文件有缺失、多余或版本不一致。请把原压缩包全部提取到新文件夹，"
                                             "或重新打开保留的上一个版本。本次未打开资料。", desktop.TITLE, 0x30)
        raise SystemExit(12)
    if Path(sys.executable).stem == "lingshu-mcp":
        if sys.argv[1:] == ["--v4-test-studio"]:
            raise SystemExit(isolated_studio())
        if sys.argv[1:] == ["--v4-test-upgrade"]:
            raise SystemExit(isolated_upgrade())
        from lingshu.persona_mcp import main
        raise SystemExit(main())
    if sys.argv[1:] == ["--self-test"] or (sys.argv[1:] == ["--v4-self-test"] and sys.platform == "win32"):
        try:
            raise SystemExit(first_use() if sys.argv[1] == "--v4-self-test" else smoke())
        except OSError:
            raise SystemExit(10) from None
    raise SystemExit(desktop.main())
