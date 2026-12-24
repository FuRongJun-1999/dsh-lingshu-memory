"""独立 Markdown 原件。只有已提交的定位信息才能引用文件，目录本身不授予读取资格。"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from itertools import islice
import os
from pathlib import Path
import re
import secrets
import stat

from ..kernel.ledger import canonical
from ..kernel.model import Rejected, check
from .durability import check_directory, fsync_dir

ROOT = "originals"
BUCKETS = frozenset({"diary", "library", "contacts", "legacy", "utterance", "other"})
MAX_BYTES = 4 * 1024 * 1024
_BINARY = getattr(os, "O_BINARY", 0)
_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)


def document(title: str, fields: dict, body: str) -> tuple[bytes, int]:
    """功能名：生成可独立阅读的原文。
    适用条件：已校验的新内容与固定元数据字段。
    子功能：用 JSON 标量逐行写文件头，标题仅在展示行合并换行，记录正文的字节偏移。
    不适用条件：改写旧 Markdown 原始字节，或把文件头当作最新审批结果。
    """
    lines = ["---", "lingshu: 1"]
    lines.extend(f"{k}: {canonical(v)}" for k, v in fields.items())
    heading = " ".join(title.splitlines())
    lines.extend([f"title: {canonical(title)}", "---", "", "# " + heading, "", ""])
    head = "\n".join(lines).encode("utf8")
    return head + body.encode("utf8"), len(head)


def _validate(bucket: str, key: str) -> None:
    """功能名：从受控分类和内容摘要定位原件。
    适用条件：内核已确定记录归属。
    子功能：固定分桶和分片，禁止传入路径、原始文件名和任意扩展名。
    不适用条件：从用户问题、标题或外部引用推断文件位置。
    """
    check(
        type(bucket) is str
        and bucket in BUCKETS
        and type(key) is str
        and re.fullmatch(r"[a-f0-9]{64}", key),
        "integrity",
    )


def check_address(bucket: str, key: str, size: int) -> None:
    """功能名：在使用检索列前核对原件地址。
    适用条件：从个人库清单读取的位置。
    子功能：核对分桶、摘要和单件上限。
    不适用条件：断言原件存在或内容正确。
    """
    _validate(bucket, key)
    check(0 < size <= MAX_BYTES, "integrity")


def location(bucket: str, key: str) -> Path:
    """功能名：生成新文件相对位置。
    适用条件：原件分类和内容摘要已确定。
    子功能：再次限制路径组件，只使用稳定分片。
    不适用条件：拼接自选文件名。
    """
    _validate(bucket, key)
    return Path(ROOT, bucket, key[:2], key + ".md")


def _private(info, directory):
    """功能名：检查文件对象。
    适用条件：原件专用目录或单链接普通文件。
    子功能：拒绝链接、重解析点与其他对象，POSIX 同时要求当前所有者独占。
    不适用条件：替 Windows 管理员评估继承的访问控制、云盘或同一系统账户的程序。
    """
    check(
        (
            stat.S_ISDIR(info.st_mode)
            if directory
            else stat.S_ISREG(info.st_mode) and info.st_nlink == 1
        )
        and not getattr(info, "st_file_attributes", 0)
        & stat.FILE_ATTRIBUTE_REPARSE_POINT
        and (
            os.name != "posix"
            or (info.st_uid == os.geteuid() and not info.st_mode & 0o077)
        ),
        "original_permissions",
    )


def _folder(home, path):
    """功能名：逐级检查原件路径。
    适用条件：已取得资料库锁。
    子功能：仅写入时建立缺少的目录，限制权限并检查每一级，拒绝路径转向。
    不适用条件：保护已被同一系统账户接管的宿主或祖先目录。
    """
    check_directory(home)
    folder = home
    for component in path.parts[:-1]:
        folder = folder / component
        try:
            info = folder.lstat()
        except FileNotFoundError:
            folder.mkdir(mode=0o700, exist_ok=True)
            info = folder.lstat()
            if os.name == "posix":
                fsync_dir(folder.parent)
        _private(info, True)
    return folder


class ReadTree:
    """一次持锁读取中的目录检查。没有跨调用缓存，文件类型、字节与摘要每次重查。"""

    def __init__(self, home: Path):
        """功能名：建立本次路径核对表。
        适用条件：已取得单库锁。
        子功能：只记受控目录的身份和已复用的层级。
        不适用条件：缓存文件、权限、结果或跨事务共用。
        """
        self.home = home
        self.directories = {}
        self.reused = set()

    def locate(self, bucket: str, digest: str) -> str:
        """功能名：定位已获准的文件。
        适用条件：路径完全由固定分类和摘要构造。
        子功能：逐层核对目录，同一次读取中重复的目录交付前再验。叶文件独立核查。
        不适用条件：根据路径是否存在决定读取资格。
        """
        if not self.directories:
            check_directory(self.home)
        folder = self.home
        _validate(bucket, digest)
        parts = (ROOT, bucket, digest[:2])
        for i in range(1, len(parts) + 1):
            key = parts[:i]
            prior = self.directories.get(key)
            if prior is None:
                folder = folder / parts[i - 1]
                info = folder.lstat()
                _private(info, True)
                self.directories[key] = (folder, info)
            else:
                folder = prior[0]
                self.reused.add(key)
        return os.path.join(str(folder), digest + ".md")

    def finish(self):
        """功能名：交付前复核复用的目录。
        适用条件：本次锁仍未释放。
        子功能：复查类型、权限和文件系统对象身份，目录更换或变得不可访问即停止。
        不适用条件：防范同一系统账户并发接管并还原全部文件。
        """
        try:
            if self.directories:
                check_directory(self.home)
            for key in self.reused:
                folder, previous = self.directories[key]
                info = folder.lstat()
                _private(info, True)
                check(os.path.samestat(previous, info), "integrity")
        except OSError as exc:
            raise Rejected("original_unavailable") from exc


def _read_bytes(leaf, key, size):
    """功能名：检验单个文件并读取。
    适用条件：本次核对表生成的路径。
    子功能：核对类型、链接、长度、打开对象及完整摘要。
    不适用条件：只读文件头或按时间戳放行。
    """
    info = os.lstat(leaf)
    _private(info, False)
    check(
        0 < info.st_size <= MAX_BYTES and (size is None or info.st_size == size),
        "integrity",
    )
    fd = os.open(leaf, os.O_RDONLY | _BINARY | _NOFOLLOW | getattr(os, "O_NONBLOCK", 0))
    try:
        opened = os.fstat(fd)
        _private(opened, False)
        check(os.path.samestat(info, opened), "integrity")
        raw = os.read(fd, info.st_size + 1)
    finally:
        os.close(fd)
    verify_content(raw, key, info.st_size)
    return raw


def verify_content(raw, key, size, expected=None):
    """功能名：核对原文字节。
    适用条件：从已核对对象的句柄读取了完整正文。
    子功能：校验长度与摘要，按需比对检索列的正文后缀。
    不适用条件：不验证文件系统对象身份或目录权限。
    """
    check(len(raw) == size and sha256(raw).hexdigest() == key, "integrity")
    if expected is not None:
        check(raw.endswith(expected.encode("utf8")), "integrity")


def read(tree: ReadTree, bucket: str, key: str, *, size: int | None = None) -> bytes:
    """功能名：取回已获准的原件。
    适用条件：调用方已核对读者、范围和用途，或持有整户维护权。
    子功能：检查受限路径，逐字核验，隔离文件系统报错。
    不适用条件：缓存上次核验、按时间戳放行、索引代读或直接路由到网页。
    """
    try:
        return _read_bytes(tree.locate(bucket, key), key, size)
    except OSError as exc:
        raise Rejected("original_unavailable") from exc


def _verify_group(group):
    """功能名：复核一组已定位文件。
    适用条件：目录已核对，原件列表来自已验证的批次。
    子功能：逐个读完文件并比对摘要，不保留正文。
    不适用条件：放过损坏或未检查的文件。
    """
    for leaf, key, size, expected in group:
        raw = _read_bytes(leaf, key, size)
        if expected is not None:
            # 还原时已核对 size - start 等于该字段的 UTF-8 长度。
            check(raw.endswith(expected.encode("utf8")), "integrity")


def recheck(home, sources):
    """功能名：复读个人库指定的全部原件。
    适用条件：清单与批次元数据已复核，调用方传入整库或本次交付的依赖集合。
    子功能：重新核对每一级目录与原件内容。大批次的文件分组并行，交付前等待所有检查。
    不适用条件：重用上次的读取资格、跨范围检索、按旧缓存返回损坏的内容。
    """
    tree = ReadTree(home)
    try:
        items = (
            (tree.locate(part, key), key, size, expected)
            for part, key, size, expected in sources
        )
        if os.name == "nt" and len(sources) >= 128:
            with ThreadPoolExecutor(max_workers=6) as pool:
                while batch := list(islice(items, 768)):
                    for _ in pool.map(_verify_group, (batch[i::6] for i in range(6))):
                        pass
        else:
            _verify_group(items)
        tree.finish()
    except OSError as exc:
        raise Rejected("original_unavailable") from exc


def _publish(folder: Path, name: str, raw: bytes) -> None:
    """功能名：以独占文件发布不可变内容。
    适用条件：可信目录，串行提交。
    子功能：写完并同步临时文件才发布，目标已存在时绝不覆盖，只清理本次新建的临时名。
    不适用条件：把发布文件视为提交成功，或承诺真实断电后必定持久。
    """
    tmp = folder / ("." + secrets.token_hex(16) + ".tmp")
    target = folder / name
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _BINARY | _NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            check(stream.write(raw) == len(raw), "integrity")
            stream.flush()
            os.fsync(fd)
        if os.name == "nt":
            os.rename(tmp, target)  # Windows 对已有目标失败。
        else:
            os.link(tmp, target, follow_symlinks=False)
    finally:
        tmp.unlink(missing_ok=True)
    if os.name == "posix":
        fsync_dir(folder)


def _clear_residual(folder: Path, name: str) -> None:
    """功能名：清理发布中断残留的临时硬链接名。
    适用条件：POSIX 上目标已存在，调用方持有资料库锁并将复读目标。
    子功能：目标为当前所有者独占的普通文件且链接数大于一时，只删除同分片内
    与目标同一 inode、且符合发布临时名格式的名字，随后同步目录。其他链接
    仍在时复读照常拒绝。
    不适用条件：删除目录外链接、自选文件名，或替内容与权限不合格的目标放行。
    """
    if os.name != "posix":
        return
    try:
        info = (folder / name).lstat()
    except FileNotFoundError:
        return
    if (
        info.st_nlink <= 1
        or not stat.S_ISREG(info.st_mode)
        or info.st_uid != os.geteuid()
        or info.st_mode & 0o077
    ):
        return
    removed = False
    for entry in folder.iterdir():
        if re.fullmatch(r"\.[a-f0-9]{32}\.tmp", entry.name) is None:
            continue
        try:
            other = entry.lstat()
        except FileNotFoundError:
            continue
        if os.path.samestat(info, other):
            entry.unlink()
            removed = True
    if removed:
        fsync_dir(folder)


class Pending:
    """只保存当前事务内有上限的一批原件，索引提交之前必须完成文件发布。"""

    def __init__(self, home: Path):
        """功能名：为当前操作准备独立原件。
        适用条件：调用方已持有资料库锁。
        子功能：起始队列为空，按文件数和字节数限流。
        不适用条件：跨事务复用。
        """
        self.home = home
        self.items = {}
        self.size = 0

    def add(self, bucket: str, raw: bytes) -> str:
        """功能名：计算原件定位。
        适用条件：本次修订已经获准。
        子功能：仅收取经过约束的独立文档，按摘要去重，达到限额时分批发布。
        不适用条件：将排队或文件发布等同于账本提交。
        """
        check(type(raw) is bytes and 0 < len(raw) <= MAX_BYTES, "original_size")
        key = sha256(raw).hexdigest()
        _validate(bucket, key)
        if len(self.items) >= 128 or self.size + len(raw) > 8 * 1024 * 1024:
            self.flush()
        check(self.items.setdefault((bucket, key), raw) == raw, "integrity")
        self.size += len(raw)
        return key

    def _save(self, item):
        """功能名：独占发布单份文件。
        适用条件：仅限按字节编号的队内原件。
        子功能：同名文件必须逐字相同，已损坏时停止。
        不适用条件：写入 SQLite 或覆盖用户文档。
        """
        (bucket, key), raw = item
        path = location(bucket, key)
        folder = _folder(self.home, path)
        try:
            (folder / path.name).lstat()
        except FileNotFoundError:
            _publish(folder, path.name, raw)
        else:
            # 发布在 link 与 unlink 之间中断时，残留临时名使链接数为二；
            # 重试先清自有残留，再走下面的完整复读。
            _clear_residual(folder, path.name)
        # 新发布和断点重试同样复读实际文件。写入回执不能先于这次核对。
        check(
            read(ReadTree(self.home), bucket, key, size=len(raw)) == raw,
            "integrity",
        )

    def flush(self):
        """功能名：在当前锁内等候全部原件落盘。
        适用条件：单笔提交或整户升级。
        子功能：小笔直写，Windows 大批用至多六路同步独立文件。任何失败都向上层报告，中止提交。
        不适用条件：并发修改账本、后台延迟写回或将目录散件自动纳入检索。
        """
        if os.name == "nt" and len(self.items) >= 32:
            with ThreadPoolExecutor(max_workers=6) as executor:
                for _ in executor.map(self._save, self.items.items()):
                    pass
        else:
            for item in self.items.items():
                self._save(item)
        self.items.clear()
        self.size = 0
