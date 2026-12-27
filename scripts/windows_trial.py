"""未签名的本机工作台入口。仅显式自检使用临时合成资料。"""

import sys
import os
from datetime import date
from pathlib import Path
from importlib.resources import files
from tempfile import TemporaryDirectory

from lingshu import desktop
from lingshu.demo import examples
from lingshu.studio.server import ASSETS


def first_use() -> int:
    """功能名：核验首次启动。适用条件：Windows 的临时应用目录。
    子功能：点击两次开始使用并核对默认权限与同一人格。不适用条件：不启动系统浏览器或访问日常目录。
    """
    import tkinter as tk
    from unittest.mock import patch
    from lingshu.adapters.connection import configuration

    with TemporaryDirectory(prefix="灵枢 桌面测试 ") as folder, patch.dict(os.environ, {"LOCALAPPDATA": folder}):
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
            return 0
        finally:
            shell.service.stop()
            root.destroy()


def smoke() -> int:
    """功能名：核对解压后的 Windows 试用包。
    适用条件：构建者显式指定自检，系统可启动 Tk。
    子功能：检查页面资源、合成原件与提交索引、重开前后账本和练习检索。
    不适用条件：不打开已有个人资料或启动默认浏览器。
    """
    import tkinter as tk

    root = tk.Tk()
    root.withdraw()
    try:
        for name in ASSETS:
            if not files("lingshu.studio").joinpath(name).read_bytes():
                raise RuntimeError("工作台资源缺失")
        with TemporaryDirectory() as folder:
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
    if Path(sys.executable).stem == "lingshu-mcp":
        from lingshu.persona_mcp import main
        raise SystemExit(main())
    if sys.argv[1:] == ["--v4-self-test"] and sys.platform == "win32":
        raise SystemExit(first_use())
    raise SystemExit(smoke() if sys.argv[1:] == ["--self-test"] else desktop.main())
