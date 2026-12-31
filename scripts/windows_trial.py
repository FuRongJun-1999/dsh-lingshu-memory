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


PINS = ()
_MANIFEST = "_internal/bundle.json"
_SIDECAR = "_internal/lingshu-mcp.sha256"
REQUIRED = frozenset({"灵枢.exe", "lingshu-mcp.exe", _SIDECAR, "先读我.txt", "LICENSE.txt",
                      "恢复完整程序.cmd", "_internal/lingshu/adapters/dsh_chat.mjs",
                      "_internal/lingshu/studio/index.html", "_internal/lingshu/studio/persona.js"})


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


def pinned(folder: Path, metadata: dict, *, pins=PINS) -> bool:
    """功能名：复查嵌入的发行清单。适用条件：本机冻结程序在打开工作台或接受请求前。
    子功能：独立核对程序来源、外部依赖、界面、基础库目录和恢复脚本。不适用条件：不检查个人资料或提供发行签名。
    """
    from zipfile import BadZipFile, ZipFile

    if not pins:
        return False
    source, libraries, stdlib, reference, _, template = pins
    items = metadata["files"]
    if (set(metadata) != {"files", "source", "version", "schema", "format"} or metadata["source"] != source
            or any(items.get(k) != v for k, v in reference.items())):
        return False
    special = {"灵枢.exe", "lingshu-mcp.exe", _SIDECAR, "恢复完整程序.cmd", "_internal/base_library.zip"}
    if not special <= items.keys():
        return False
    runtime = {k: v for k, v in items.items() if k not in special and k not in reference}
    if sha256(json.dumps(runtime, sort_keys=True).encode("ascii")).hexdigest() != libraries:
        return False
    try:
        with ZipFile(folder / "_internal/base_library.zip") as archive:
            if sha256(json.dumps(sorted(archive.namelist())).encode("ascii")).hexdigest() != stdlib:
                return False
    except BadZipFile:
        return False
    recovery = template.replace(b"__GUI__", items["灵枢.exe"].encode("ascii")).replace(
        b"__SERVICE__", items["lingshu-mcp.exe"].encode("ascii"))
    if sha256(recovery).hexdigest() != items["恢复完整程序.cmd"]:
        return False
    stamp = ("Lingshu-" + source).encode("utf-16-le")
    return all(stamp in (folder / name).read_bytes() for name in ("灵枢.exe", "lingshu-mcp.exe"))


def offer_recovery(program: Path) -> None:
    """功能名：程序缺件时提供恢复按钮。适用条件：启动器可运行且还未打开资料库。
    子功能：从自身已固定的恢复逻辑请求同一构建，拒绝执行安装目录中未知的脚本。不适用条件：不在后台自动联网或升级。
    """
    import base64
    import ctypes
    import os
    import subprocess

    box = ctypes.windll.user32.MessageBoxW
    text = ("安装文件缺失、多余或版本不一致，已停止启动。记忆没有改动。\n"
            "是否恢复完整程序？将从 GitHub 取得同一版，在新文件夹核对后接回原助手。原程序和资料均保留。")
    if box(None, text, desktop.TITLE, 0x34) != 6:
        return
    try:
        script = PINS[4].replace("__GUI__", sha256(program.read_bytes()).hexdigest()).replace("__SERVICE__", "")
        env = dict(os.environ, LINGSHU_RESTORE_FILE=str(program))
        command = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
        system = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        subprocess.Popen([str(system), "-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand", command],
                         cwd=system.parent, env=env, creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, ValueError, KeyError):
        box(None, "无法打开恢复入口。请双击同目录的「恢复完整程序.cmd」重试。", desktop.TITLE, 0x30)


def compatible(folder: Path, *, pins=PINS) -> bool:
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
        if not pinned(folder, metadata, pins=pins):
            return False
        if (folder / _SIDECAR).read_text(encoding="ascii") != contents["lingshu-mcp.exe"]:
            return False
        return all(sha256((folder / label).read_bytes()).hexdigest() == expected
                   for label, expected in contents.items())
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, RecursionError):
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
            offer_recovery(Path(sys.executable))
        raise SystemExit(12)
    if Path(sys.executable).stem == "lingshu-mcp":
        from lingshu.persona_mcp import main
        raise SystemExit(main())
    if sys.argv[1:2] == ["--restore-links"] and len(sys.argv) == 3 and getattr(sys, "frozen", False):
        from lingshu.adapters.repair import reconnect
        raise SystemExit(reconnect(Path(sys.argv[2])))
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
