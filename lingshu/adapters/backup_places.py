"""只核对本机已经打开、已导出、默认和已恢复的实例。不搜索私人文件夹。"""

from __future__ import annotations

import os
from pathlib import Path

from ..kernel.ledger import digest, loads
from ..kernel.model import check
from . import backup_seal as seal, renewal_data, transition, upgrade
from .connection import default_home
from .durability import check_directory, check_local_file
from .persona_catalog import safe_id
from .persona_status import directories


def area() -> Path:
    """功能名：取得本机恢复管理目录。适用条件：本机持有人操作。
    子功能：仅定位，拒绝远端路径和重定向。不适用条件：不会新建默认工作库。
    """
    path = default_home().parent / "recovered"
    check(path.is_absolute() and not path.anchor.startswith(("//", "\\\\")), "backup_location")
    directories(path)
    return path


def remember(store) -> None:
    """功能名：在本机登记自选位置或导出来源。适用条件：已在本机核对的当前人格。
    子功能：记录人格编号和工作目录，便于从启动页识别自选来源。不适用条件：不存正文、主机设置或恢复材料。
    """
    owner = safe_id(store.scope.owner)
    root = store.path.parent
    from . import persona_registry
    persona_registry.bind(store, track=False)
    folder = area() / "sources" / owner
    directories(folder, create=True)
    name = str(root)
    index = folder / (digest(name) + ".json")
    row = dict(owner=owner, path=name)
    if os.path.lexists(index):
        check(transition._read(index) == row, "backup_entry")
    else:
        transition._write(index, row)


def restored() -> list[dict]:
    """功能名：列出可打开的独立恢复实例。适用条件：本机启动器。
    子功能：只接受已经确认且完成整体登记的相对位置。不适用条件：不读隔离预览或按照外部输入开库。
    """
    folder = area() / "active"
    directories(folder)
    if not os.path.lexists(folder):
        return []
    items = []
    for path in folder.iterdir():
        check_directory(path)
        owner = safe_id(path.name)
        row = transition._read(path / "entry.json")
        check(set(row) == {"owner", "slot", "name", "at"} and row["owner"] == owner
              and type(row["name"]) is str and 0 < len(row["name"]) <= 64 and type(row["at"]) is str,
              "backup_entry")
        root = path / safe_id(row["slot"])
        check_directory(root)
        check(read_owner(root) == owner, "backup_entry")
        items.append(dict(row, root=root))
    return sorted(items, key=lambda row: row["at"], reverse=True)


def read_owner(root: Path) -> str:
    """功能名：只读核对已有库归属。适用条件：默认、已登记或已经打开的本机目录。
    子功能：按原格式读取标记并限制大小。不适用条件：不创建文件、不处理升级或启动服务。
    """
    with seal.reader(root / "journal.json", upgrade.MAX_BYTES) as file:
        return safe_id(loads(file.read().decode("utf8"))["scope"]["owner"])


def existing(owner: str, directory, store) -> bool:
    """功能名：判定是否已经存在此人格。适用条件：从文件隔离查看。
    子功能：比对当前组、恢复目录、默认与本机曾导出的自选地址。无法核对时保持只读。
    不适用条件：不按名字推定相同人格，不扫描未登记的外部地址。
    """
    safe_id(owner)
    roots = [default_home()]
    if directory is not None:
        roots.append(directory.anchor.path.parent)
    if store is not None:
        roots.append(store.path.parent)
    folder = area()
    if os.path.lexists(folder / "active" / owner):
        return True
    try:
        from . import quick_upgrade, persona_registry
        if persona_registry.load(owner):
            return True
        dest = quick_upgrade.location()
        roots.extend([dest / "instance", dest / "return" / "complete"])
        sources = folder / "sources" / owner
        directories(sources)
        if sources.is_dir():
            for path in sources.iterdir():
                check_local_file(path)
                row = transition._read(path)
                check(row["owner"] == owner and path.name == digest(row["path"]) + ".json", "backup_entry")
                roots.append(Path(row["path"]))
        for root in set(roots):
            check(root.is_absolute() and not root.anchor.startswith(("//", "\\\\")), "backup_entry")
            directories(root)
            if not os.path.lexists(root / "journal.json"):
                continue
            ident = read_owner(root)
            if ident == owner:
                return True
            member = root.with_name(root.name + ".personas") / ident / "members" / owner
            directories(member)
            if member.exists():
                return True
    except (OSError, KeyError, TypeError, ValueError, RuntimeError):
        return True
    return False


def context(directory, store) -> tuple:
    """功能名：绑定预览时的工作范围。适用条件：启动页或当前人格工作台。
    子功能：检查当前库、入口库和默认地址的文件身份及内容。不适用条件：不为检查而启动新实例。
    """
    marks = []
    # 核验过程不打开原工作库。只读取现存标记与副本指纹，不为默认库创建锁或升级资料。
    paths = {item.path.parent for item in (store, directory.anchor if directory else None) if item}
    paths.add(default_home())
    try:
        for path in sorted(paths):
            directories(path)
            if not os.path.lexists(path):
                marks.append((str(path), "absent"))
                continue
            info = path.stat()
            if not os.path.lexists(path / "journal.json") and not any(path.iterdir()):
                marks.append((str(path), "empty", info.st_dev, info.st_ino))
                continue
            marks.append((str(path), info.st_dev, info.st_ino, read_owner(path), renewal_data.stamp(path)))
        return str(area()), tuple(marks)
    except (OSError, KeyError, ValueError, RuntimeError, TypeError):
        return str(area()), None


def plan(owner: str, slot: str) -> tuple[Path, str]:
    """功能名：生成全新启用位置。适用条件：完成归属核对的预览。
    子功能：每次使用随机子目录，防止继承旧助手所指向的路径。不适用条件：不触碰目标工作库。
    """
    return area() / "active" / safe_id(owner), safe_id(slot)


def register(source: Path, destination: Path):
    """功能名：同卷一次登记完整的恢复目录。适用条件：核对完成且持有人已明确确认。
    子功能：系统在登记时排除并发创建的同名目标，包括空目录。不适用条件：不支持时停下，不改走覆盖式移动。
    """
    directories(source)
    directories(destination.parent)
    check(not os.path.lexists(destination), "backup_exists")
    if os.name == "nt":
        source.rename(destination)
        return
    import ctypes
    import sys
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform.startswith("linux") and hasattr(libc, "renameat2"):
        # RENAME_NOREPLACE，https://man7.org/linux/man-pages/man2/rename.2.html
        call = libc.renameat2
        call.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
        call.restype = ctypes.c_int
        old = os.open(source.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            new = os.open(destination.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                result = call(old, os.fsencode(source.name), new, os.fsencode(destination.name), 1)
                error = ctypes.get_errno()
            finally:
                os.close(new)
        finally:
            os.close(old)
    elif sys.platform == "darwin" and hasattr(libc, "renamex_np"):
        # RENAME_EXCL，https://github.com/apple-oss-distributions/xnu/blob/main/bsd/sys/stdio.h
        call = libc.renamex_np
        call.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
        call.restype = ctypes.c_int
        result = call(os.fsencode(source), os.fsencode(destination), 4)
        error = ctypes.get_errno()
    else:
        raise OSError("no exclusive directory move")
    if result:
        raise OSError(error, "exclusive directory move")
