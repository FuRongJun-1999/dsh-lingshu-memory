"""仅随持有人确认的旧人格转接 1.0.10 生成的连接片段，不备份宿主设置正文。"""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path

from ..kernel import Rejected
from ..kernel.ledger import digest
from ..kernel.model import check
from . import assistant as host, assistant_targets as registry, transition
from .assistant_document import inspect
from .durability import check_local_file

# 已公开的 1.0.10 Windows 正式包入口与 Python wheel 中的入口，按字节核对，不执行。
_WINDOWS = "4cad0c89adb1c347f97200b900248f8de82bcdd5034c58605187873cbf78a4fd"
_PYTHON = "67309453e3f534ccf26582738f08f29192edcbc89017d2433cb1486c919432d7"
_ERRORS = (OSError, ValueError, RuntimeError, ImportError, Rejected)


def _local(path):
    """功能名：检查已知程序的位置。适用条件：识别旧版生成的绝对路径。
    子功能：排除网络盘语法、目录跳转、链接和空文件。不适用条件：读取参数指定的任意脚本。
    """
    check(
        path.is_absolute()
        and ".." not in path.parts
        and not path.anchor.startswith(("//", "\\\\")),
        "selection",
    )
    host._directories(path.parent)
    check_local_file(path)
    check(
        path.is_file() and 0 < path.stat().st_size < 64 * 1024 * 1024, "missing_runtime"
    )


def _legacy(entry, root):
    """功能名：核对旧连接。适用条件：设置片段的标记和校验均有效。
    子功能：只认旧版自带的固定命令行与这个实例。不适用条件：手工脚本、额外参数或其他人格。
    """
    check(
        isinstance(entry, dict)
        and set(entry) == {"command", "args"}
        and type(entry["command"]) is str,
        "selection",
    )
    args = entry["args"]
    check(
        type(args) is list
        and all(type(v) is str for v in args)
        and len(args) >= 2
        and args[-2] == "--instance"
        and registry.matches_directory(root, args[-1]),
        "selection",
    )
    program = Path(entry["command"])
    if len(args) == 2:
        check(program.name.casefold() == "lingshu-mcp.exe", "selection")
        _local(program)
        check(sha256(program.read_bytes()).hexdigest() == _WINDOWS, "missing_runtime")
        manifest = program.parent / "_internal" / "lingshu-mcp.sha256"
        _local(manifest)
        check(manifest.read_text("ascii") == _WINDOWS, "missing_runtime")
    else:
        check(len(args) == 7 and args[:4] == ["-I", "-B", "-X", "utf8"], "selection")
        script = Path(args[4])
        check(
            script.name == "persona_mcp.py"
            and script.parent.name == "lingshu"
            and script.parent.parent.name == "site-packages"
            and program.name.lower() in ("python.exe", "python", "python3"),
            "selection",
        )
        _local(program)
        _local(script)
        check(sha256(script.read_bytes()).hexdigest() == _PYTHON, "missing_runtime")
    return sha256(program.read_bytes()).hexdigest()


def inspect_links(root):
    """功能名：盘点旧版接入。适用条件：升级前只读核对。
    子功能：只保留可还原的固定启动片段与目录、文件摘要。不适用条件：保存宿主密钥或自定义配置。
    """
    moves, held, stamps = [], [], []
    for name in registry.FILES:
        try:
            paths = set(host._targets(name, root))
            receipt = registry.receipt(root)
            if receipt:
                paths.update(registry.registered(transition._read(receipt), name))
        except _ERRORS:
            held.append(name)
            continue
        for path in sorted(paths):
            try:
                raw = host._read(path)
                stamps.append(digest([name, str(path), raw]))
                doc = inspect(name, raw)
                if doc.entry is None or not host._same_instance(doc.entry, root):
                    if doc.entry is not None:
                        held.append(name)
                    continue
                if name == "dsh":
                    host._profiles(path.parent)
                check(doc.managed, "selection")
                fingerprint = _legacy(doc.entry, root)
                check(doc.insert(name, doc.entry) == raw, "integrity")
                moves.append(
                    dict(
                        host=name,
                        folder=str(path.parent),
                        identity=registry._identity(path.parent),
                        entry=doc.entry,
                        runtime=fingerprint,
                        stamp=digest(raw),
                    )
                )
            except _ERRORS:
                held.append(name)
    return dict(moves=moves, held=held, stamp=digest(stamps))


def _replace(root, active, item, undo):
    """功能名：切换单个受管片段。适用条件：有经持有人确认的升级回执。
    子功能：复核版本、目录和本人格，保留断开及其他设置，重复执行不重复接入。不适用条件：替换用户设置。
    """
    name = item["host"]
    path = Path(item["folder"]) / registry.FILES[name]
    registry.verify(path, item["identity"], active)
    with host.locked_paths(path):
        registry.verify(path, item["identity"], active)
        raw = host._read(path)
        doc = inspect(name, raw)
        if not doc.managed:
            return "left"
        if undo:
            if doc.entry == item["entry"]:
                return "restored"
            if not host._same_instance(doc.entry, active):
                return "left"
            check(_legacy(item["entry"], root) == item["runtime"], "missing_runtime")
            # 回执采用规范键序，DSH 片段则要求按初次生成的命令、参数顺序复原。
            prior = dict(command=item["entry"]["command"], args=item["entry"]["args"])
            new = host._verified(doc, prior, name)
        else:
            entry = host._linked(host.host_entry(active, name), path)
            if doc.entry == entry:
                registry.track(active, name, path)
                return "connected"
            if doc.entry != item["entry"] or digest(raw) != item["stamp"]:
                return "left"
            check(_legacy(item["entry"], root) == item["runtime"], "missing_runtime")
            registry.track(active, name, path)
            new = host._verified(doc, entry, name)
        host.save_connection(path, raw, new, name)
        return "restored" if undo else "connected"


def move(root, active, reviewed, *, undo=False):
    """功能名：接续或还原已核验的助手。适用条件：两份实例均停写且持有迁移锁。
    子功能：报告逐项结果，旧程序不在时不写失效地址。不适用条件：执行旧程序、声称未核对的助手已断开。
    """
    report = {"left": list(reviewed["held"]), "restored": [], "connected": []}
    for item in reviewed["moves"]:
        try:
            state = _replace(root, active, item, undo)
        except _ERRORS:
            state = "left"
        report[state].append(item["host"])
    return report
