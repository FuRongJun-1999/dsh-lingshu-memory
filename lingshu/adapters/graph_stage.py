"""离线迁移专用目录。一个批次只发布整套离线文件，不切换运行库。"""

import hashlib
import re
from pathlib import Path

from ..kernel.model import check
from .durability import (
    ExclusiveFileLock,
    atomic_write_text,
    check_directory,
    check_local_file,
)

LIMIT = 32 * 1024 * 1024


def read_copy(path):
    """功能名：读取限定副本。适用条件：可信本地父目录。子功能：拒绝链接与超限。不适用条件：不读实时目录。"""
    check_local_file(path)
    check(path.is_file(), "missing")
    with path.open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    check(len(raw) <= LIMIT, "size")
    return raw


def member(root, name):
    """功能名：定位清单文件。适用条件：显式相对路径。子功能：逐级核目录。不适用条件：不跟随节点内的路径。"""
    check(type(name) is str and name and "\\" not in name and ":" not in name, "path")
    parts = name.split("/")
    check(
        all(s and s not in (".", "..") and not s.endswith((" ", ".")) for s in parts),
        "path",
    )
    for part in parts[:-1]:
        root = root / part
        check_directory(root)
    return root / parts[-1]


def _ensure(root, path, content, create):
    """功能名：核对暂存文件。适用条件：同批恢复。子功能：只补缺件，已存在时逐字节比较。不适用条件：不覆盖变更。"""
    check_local_file(path)
    raw = content.encode()
    check(len(raw) <= LIMIT, "size")
    if create and not path.exists():
        # 写中途被强停时，未完成的临时文件留在仓根，不会进入完成批次。
        scratch = root / ("transfer-" + hashlib.sha256(raw).hexdigest())
        check_local_file(scratch)
        if not scratch.exists():
            atomic_write_text(scratch, content, durable=False)
        check(read_copy(scratch) == raw, "scratch")
        scratch.rename(path)
    check(read_copy(path) == raw, "changed")


def publish(root: Path, batch, files, action):
    """功能名：发布或撤回整批离线副本。
    适用条件：持有人提供独立目录，文件表由本机试迁器生成。
    子功能：排他锁、补齐中断批次、核实回执、同目录改名、保留撤回副本。
    不适用条件：不与桌面并发编辑，不提供掉电保证或物理擦除。
    """
    check(action in ("stage", "verify", "rollback"), "action")
    check_directory(root)
    check(
        all(
            re.fullmatch(
                r"graph-stage\.lock|trial-[a-f0-9]{64}\.(partial|ready|retired)|transfer-[a-f0-9]{64}(\.[a-z0-9_]+\.tmp)?",
                p.name,
            )
            for p in root.iterdir()
        ),
        "vault",
    )
    check(len(batch) == 64 and all(c in "0123456789abcdef" for c in batch), "batch")
    prefix = "trial-" + batch
    pending, ready, retired = (
        root / (prefix + s) for s in (".partial", ".ready", ".retired")
    )
    with ExclusiveFileLock(root / "graph-stage.lock"):
        for path in (pending, ready, retired):
            check_directory(path, missing_ok=True)
        check(sum(p.exists() for p in (pending, ready, retired)) <= 1, "ambiguous")
        if retired.exists():
            check(action == "rollback", "retired")
            folder = retired
        elif ready.exists():
            folder = ready
        else:
            check(action == "stage", "not_ready")
            folder = pending
            folder.mkdir(mode=0o700, exist_ok=True)
        create = folder == pending
        expected = set()
        for name, content in files.items():
            path = folder / name
            check(path.is_relative_to(folder) and ".." not in path.parts, "output")
            if path.parent != folder:
                if create:
                    path.parent.mkdir(mode=0o700, exist_ok=True)
                check_directory(path.parent)
                expected.add(path.parent.name)
                check(
                    all(
                        p.name in ("journal.json", "journal.lock")
                        for p in path.parent.iterdir()
                    ),
                    "unexpected",
                )
            else:
                expected.add(name)
            _ensure(root, path, content, create)
        check({p.name for p in folder.iterdir()} == expected, "unexpected")
        if create:
            folder.rename(ready)
        elif action == "rollback" and folder == ready:
            folder.rename(retired)
        return "retired" if action == "rollback" else "ready"
