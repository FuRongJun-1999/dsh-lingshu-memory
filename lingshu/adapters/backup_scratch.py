"""仅由本机桌面管理的一次性暂存。中断后可核实本次目录再移除，不扫描工作库或外部文件。"""

from __future__ import annotations

import os
from pathlib import Path
import re
from secrets import token_hex
import shutil
import stat
from threading import Lock

from ..kernel.model import check, Rejected
from . import originals, renewal_data, transition
from .connection import default_home
from .durability import ExclusiveFileLock, LockBusyError, check_directory, check_local_file, fsync_dir
from .persona_status import directories

# 预览由窗口创建，异常销毁时交给工作线程收尾。这里只申请一次，不能跨线程释放 RLock。
_TRANSFER = Lock()
MARK = ".lingshu-checking"
NAME = re.compile(r"(export|review)-[0-9a-f]{32}")
FILES = {"journal.json", "journal.lock", "journal.sqlite3", *renewal_data.SIDECARS}
JOURNALS = {"journal.sqlite3-journal", "journal.sqlite3-wal", "journal.sqlite3-shm"}


class LowSpace(OSError):
    """只向本机窗口提供估算差额。"""

    def __init__(self, deficit: int):
        """功能名：保留需要释放的空间。适用条件：本机或已选目标盘。
        子功能：向上取整到兆字节。不适用条件：不记录文件名和目录。
        """
        self.missing_mb = (deficit + 1024**2 - 1) // 1024**2
        super().__init__("backup_space")


def capacity(path: Path, needed: int):
    """功能名：检查当前预计可用空间。适用条件：准备快照、解包或交付前。
    子功能：只用磁盘报告与本次估算。不适用条件：无法保证其他程序不会随后占用。
    """
    deficit = needed - shutil.disk_usage(path).free
    if deficit > 0:
        raise LowSpace(deficit)


class Residue(Exception):
    """暂存仍待用户处理，错误文本不含本机目录。"""

    def __init__(self, path):
        """功能名：标记未能清理的暂存区。适用条件：目录变化、占用或权限异常。
        子功能：仅在本机窗口传递位置。不适用条件：不向外发送路径。
        """
        self.area = path
        super().__init__("backup_cleanup")


def scratch(*, create=True) -> Path:
    """功能名：选取本机私有暂存区。适用条件：本机用户发起的数据搬运。
    子功能：与工作库及外部目标分开，逐级拒绝重定向。不适用条件：不在用户同步目标生成明文。
    """
    root = default_home().parent / "transfers"
    check(root.is_absolute() and not root.anchor.startswith(("//", "\\\\")), "backup_location")
    directories(root, create=create)
    return root


def lock(base):
    """功能名：各进程只允许一份正在核验的备份。适用条件：暂存、启动检查和重新清理。
    子功能：进程中断时由系统解除文件锁。不适用条件：不替代持有工作库锁的一致快照。
    """
    return ExclusiveFileLock(base.parent / "transfer.lock", timeout_s=0, local_lock=_TRANSFER)


def ticket(area):
    """功能名：定位单次暂存回执。适用条件：私有暂存区下的单级子目录。
    子功能：只从本机确定名称和上级目录。不适用条件：不依赖文件自报位置。
    """
    check(area.parent == scratch(create=False) and NAME.fullmatch(area.name), "backup_location")
    folder = area.parent.parent / "transfer-receipts"
    directories(folder)
    return folder / (area.name + ".json")


def identity(path):
    """功能名：标记已存在的目录实体。适用条件：当前用户暂存区。
    子功能：同名替换后停止清理。不适用条件：不依赖目录名或修改时间。
    """
    check_directory(path)
    info = path.lstat()
    check(info.st_ino > 0, "backup_location")
    return [info.st_dev, info.st_ino]


def evidence(area):
    """功能名：独立的暂存身份回执。适用条件：已确定内部暂存根。
    子功能：固定目录实体与任务，不保存正文或恢复信息。不适用条件：不采信外部文件名。
    """
    primary = ticket(area)
    folder = primary.parent.parent / "transfer-evidence"
    directories(folder)
    return folder / primary.name


def inventory(area):
    """功能名：核对批次里的实际对象。适用条件：独占暂存目录且内容已经落盘。
    子功能：记录文件实体、大小和时间，同名换件拒删。不适用条件：不接纳未声明的文件类型。
    """
    mark = area / MARK
    paths = entries(area, lambda path, folder: path == mark and not folder or admitted(area, path, folder))
    return {path.relative_to(area).as_posix(): [info.st_dev, info.st_ino] +
            ([] if folder else [info.st_size, info.st_mtime_ns]) for path, folder, info in paths}


def retained(area):
    """功能名：读独立回执。适用条件：收尾、自动恢复或重开清理。
    子功能：限制回执体积并拒绝目录替换。不适用条件：损坏时不猜测批次。
    """
    path = evidence(area)
    check_local_file(path)
    check(path.stat().st_size <= 32 * 1024**2, "backup_location")
    data = transition._read(path)
    check(type(data.get("record")) is dict and type(data.get("objects")) is dict, "backup_location")
    return data


def capture(area, record):
    """功能名：在文件步骤之间更新归属。适用条件：任务仍持有独占锁。
    子功能：先核对本次编号、父目录及内部标志，再更新已有对象。不适用条件：不从残留文件推测授权。
    """
    confirm(area, record)
    path = evidence(area)
    directories(path.parent, create=True)
    transition._write(path, dict(record=record, objects=inventory(area)))


def recoverable(area):
    """功能名：检查遗留项能否安全收尾。适用条件：清理前持有暂存锁。
    子功能：核对当前对象均为本批次已登记的对象，允许已移出的启用库。不适用条件：不接管旧版未知文件。
    """
    proof = retained(area)
    confirm(area, proof["record"])
    current = inventory(area)
    check(all(key == MARK or proof["objects"].get(key) == stamp for key, stamp in current.items()), "backup_location")
    return proof["record"]


def confirm(area, expected=None):
    """功能名：核对回执、实体和内部标记。适用条件：清理前、交付前和启用前。
    子功能：核对两处独立保存的编号，拒绝换名、链接和目录替换。不适用条件：不是系统账户鉴别。
    """
    path = ticket(area)
    try:
        check_local_file(path)
        check(path.stat().st_size <= 64 * 1024, "backup_location")
        info = transition._read(path)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError):
        info = retained(area)["record"]
    check(info.get("directory") == area.name and info.get("parent") == identity(area.parent)
          and info.get("node") == identity(area) and (expected is None or info == expected), "backup_location")
    mark = area / MARK
    check_local_file(mark)
    if not mark.exists() and not any(area.iterdir()):
        return info
    check(mark.stat().st_size == 64 and mark.read_bytes() == info["token"].encode("ascii"), "backup_location")
    return info


def allowed(relative: tuple, *, directory: bool, removing: bool):
    """功能名：只接受可能由本程序生成的暂存件。适用条件：启用和删除前。
    子功能：限制层数、分桶、分片和文件名。不适用条件：遇到外来文件要保留现场。
    """
    if not relative:
        return directory
    name = relative[0]
    if len(relative) == 1 and not directory:
        return name in FILES or (removing and name in JOURNALS)
    if name != "originals" or len(relative) > 4:
        return False
    if len(relative) > 1 and relative[1] not in originals.BUCKETS:
        return False
    if len(relative) > 2 and not re.fullmatch("[a-f0-9]{2}", relative[2]):
        return False
    if directory:
        return len(relative) <= 3
    return len(relative) == 4 and re.fullmatch(relative[2] + r"[a-f0-9]{62}\.md", relative[3])


def admitted(area, path, directory):
    """功能名：限制本次暂存用途。适用条件：中断恢复和正常清理。
    子功能：不接受任意文件、其他人格库或非本批次目录。不适用条件：不检查暂存区以外的内容。
    """
    parts = path.relative_to(area).parts
    if area.name.startswith("export-"):
        if parts == ("sealed",):
            return not directory
        return parts[0] == "data" and allowed(parts[1:], directory=directory, removing=True)
    if parts[0] != "verified":
        return False
    if len(parts) == 1:
        return directory
    if len(parts) == 2 and re.fullmatch(r"entry\.json(?:\.[a-z0-9_]{8}\.tmp)?", parts[1]):
        return not directory
    return re.fullmatch("[0-9a-f]{32}", parts[1]) and allowed(parts[2:], directory=directory, removing=True)


def entries(root, validate):
    """功能名：先核实整棵暂存目录再处理。适用条件：目录只允许固定结构。
    子功能：按子项在前的顺序记录实体，拒绝链接及特殊对象。不适用条件：不跟随任意目录。
    """
    for path in root.iterdir():
        info = path.lstat()
        directory = stat.S_ISDIR(info.st_mode)
        if directory:
            check_directory(path)
        else:
            check_local_file(path)
        check(validate(path, directory), "backup_location")
        if directory:
            yield from entries(path, validate)
        yield path, directory, info


def clean(area, expected=None):
    """功能名：带锁清理已核实的暂存文件。适用条件：本次结束或持有人点击重试。
    子功能：先清点全部实体，删除前重新核对，最后才清内部标记和回执。不适用条件：不删除外部目标和已登记的实例。
    """
    record = confirm(area, expected)
    if os.path.lexists(evidence(area)):
        check(recoverable(area) == record, "backup_location")
    elif not expected:
        raise Rejected("backup_location")
    mark = area / MARK
    paths = list(entries(area, lambda path, folder:
                         path == mark and not folder or admitted(area, path, folder)))
    confirm(area, record)
    for path, folder, info in paths:
        if path == mark:
            continue
        check(os.path.samestat(path.lstat(), info), "backup_location")
        if folder:
            check_directory(path)
            path.rmdir()
        else:
            check_local_file(path)
            path.unlink()
    confirm(area, record)
    mark.unlink(missing_ok=True)
    area.rmdir()
    for control in (ticket(area), evidence(area)):
        if os.path.lexists(control):
            check_local_file(control)
            control.unlink()


def abandoned():
    """功能名：启动时查找上次遗留项。适用条件：本机持有人打开桌面。
    子功能：只返回私有区的单级名称，不处理正在使用的副本。不适用条件：发现目录不等于可以删除。
    """
    root = scratch(create=False)
    if not root.exists():
        return []
    try:
        with lock(root):
            return sorted(p for p in root.iterdir() if NAME.fullmatch(p.name))
    except LockBusyError as exc:
        if str(exc) == "LOCK_BUSY":
            return []
        raise


def automatic(area):
    """功能名：在重开时自动处理可信的内部残件。适用条件：已排除另一任务且回执与对象一致。
    子功能：仅在私有暂存区工作，不清理外部交付。不适用条件：有歧义时必须保留。
    """
    try:
        with lock(scratch(create=False)):
            record = recoverable(area)
            clean(area, record)
            return True
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError):
        return False


def retry(area):
    """功能名：手动重试一次清理。适用条件：持有人确认当前本机位置。
    子功能：再次排除活动任务、目录替换和未知文件。不适用条件：不处理其他目录中的残件。
    """
    try:
        root = scratch(create=False)
        with lock(root):
            clean(area)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError, Rejected):
        raise Residue(area) from None


class Staging:
    """持有全程独占的暂存目录，正常退出时清理，异常退出时留待再次确认。"""

    def __init__(self, kind, *, parent=None):
        """功能名：在写出任何临时明文前登记。适用条件：本机导出或查看。
        子功能：记录目录实体和随机标记，分离保存。不适用条件：不在回执中放恢复材料。
        """
        root = scratch()
        check(kind in ("export", "review"), "backup_location")
        self.path = area = root / (kind + "-" + token_hex(16))
        if parent is not None:
            # 同一核验任务的独立继承副本，共用当前任务的排他锁，各自留回执。
            from contextlib import nullcontext
            check(isinstance(parent, Staging) and kind == "review" and parent.path.parent == root, "backup_location")
            parent.verify()
            self.guard = nullcontext()
        else:
            self.guard = lock(root)
        self.guard.__enter__()
        self.closed = False
        try:
            path = ticket(area)
            directories(path.parent, create=True)
            check(not os.path.lexists(path), "backup_location")
            area.mkdir(mode=0o700)
            self.record = dict(directory=area.name, parent=identity(root), node=identity(area), token=token_hex(32))
            transition._write(path, self.record)
            with (area / MARK).open("xb") as file:
                file.write(self.record["token"].encode("ascii"))
                file.flush()
                os.fsync(file.fileno())
            fsync_dir(area)
            self.verify()
            capture(area, self.record)
        except BaseException:
            self.guard.__exit__(None, None, None)
            raise

    def checkpoint(self):
        """功能名：记录本次已准备的文件。适用条件：每次独占文件操作后。
        子功能：登记完成阶段的物件，已知稳定文件发生替换时拒绝收尾。不适用条件：不保存原文。
        """
        self.verify()
        capture(self.path, self.record)

    def verify(self):
        """功能名：再次确认独占位置。适用条件：临时副本使用前。
        子功能：核对原始回执和标记。不适用条件：不恢复已关闭操作。
        """
        check(not self.closed, "stale_snapshot")
        confirm(self.path, self.record)
        check((self.path / MARK).is_file(), "backup_location")

    def close(self):
        """功能名：结束本批次。适用条件：成功、失败或取消。
        子功能：有残留时明确报告并释放锁供人工重试。不适用条件：不保证物理抹除。
        """
        if self.closed:
            return
        self.closed = True
        try:
            from time import sleep

            proof = retained(self.path)
            if len(proof["objects"]) == 1:
                # 尚未完成首次内容登记的失败任务，只在本进程仍持有原锁时补记。
                capture(self.path, self.record)
            for delay in (0, .04, .12):
                if delay:
                    sleep(delay)
                try:
                    clean(self.path, self.record)
                    break
                except (PermissionError, BlockingIOError):
                    if delay == .12:
                        raise
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError, Rejected) as exc:
            raise Residue(self.path) from exc
        finally:
            self.guard.__exit__(None, None, None)

    def __enter__(self):
        """功能名：进入一次导出。适用条件：已经独占目录。
        子功能：返回当前批次。不适用条件：不跨批次复用。
        """
        return self

    def __exit__(self, *_):
        """功能名：退出本次导出。适用条件：同步文件操作结束。
        子功能：触发安全清理。不适用条件：不抑制原有异常。
        """
        self.close()
