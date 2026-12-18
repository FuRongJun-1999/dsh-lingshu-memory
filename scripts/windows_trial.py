"""未签名的本机工作台入口。仅显式自检使用临时合成资料。"""

import sys
from importlib.resources import files
from tempfile import TemporaryDirectory

from lingshu import desktop
from lingshu.studio.server import ASSETS


def smoke() -> int:
    """功能名：核对解压后的 Windows 试用包。
    适用条件：构建者显式指定自检，系统可启动 Tk。
    子功能：检查页面资源、临时建库和重开，并对合成资料实际检索。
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
            opened = desktop.session_for("open", folder)
            if created.store.read().head != opened.store.read().head:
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
    raise SystemExit(smoke() if sys.argv[1:] == ["--self-test"] else desktop.main())
