"""未签名的工作台和 MCP 交付入口。自检只读安装件并使用内存练习。"""

import sys
import json
import stat
from hashlib import sha256
from pathlib import Path
from importlib.resources import files

from lingshu import desktop
from lingshu.adapters.release import VERSION
from lingshu.studio.server import ASSETS


_MANIFEST = "_internal/bundle.json"
_SIDECAR = "_internal/lingshu-mcp.sha256"
REQUIRED = frozenset({"灵枢.exe", "lingshu-mcp.exe", _SIDECAR, "先读我.txt", "LICENSE.txt",
                      "_internal/lingshu/studio/index.html", "_internal/lingshu/studio/persona.js",
                      "_internal/lingshu/adapters/dsh_chat.mjs"})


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
        if (not isinstance(contents, dict) or not REQUIRED.issubset(contents)
                or actual - {_MANIFEST} != contents.keys()):
            return False
        if (folder / _SIDECAR).read_text(encoding="ascii") != contents["lingshu-mcp.exe"]:
            return False
        return all(sha256((folder / label).read_bytes()).hexdigest() == expected
                   for label, expected in contents.items())
    except (OSError, ValueError, RuntimeError):
        return False


def smoke() -> int:
    """功能名：核对解压后的 Windows 试用包。
    适用条件：构建者显式指定自检，系统可启动 Tk。
    子功能：检查页面资源和内存练习检索，不创建文件夹、不写入记忆。
    不适用条件：不打开已有个人资料或启动默认浏览器。
    """
    import tkinter as tk

    root = tk.Tk()
    root.withdraw()
    try:
        for name in ASSETS:
            if not files("lingshu.studio").joinpath(name).read_bytes():
                raise RuntimeError("工作台资源缺失")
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
        from lingshu.persona_mcp import main
        raise SystemExit(main())
    if sys.argv[1:2] == ["--reminders"]:
        from lingshu.reminder_worker import main
        raise SystemExit(main(sys.argv[2:]))
    if sys.argv[1:] == ["--self-test"]:
        try:
            raise SystemExit(smoke())
        except OSError:
            raise SystemExit(10) from None
    if sys.argv[1:]:
        raise SystemExit(2)
    raise SystemExit(desktop.main())
