"""冻结副本的文件清单与限量输入。清单仅供核对，从不拿清单里的名字拼接读取路径。"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path

from ..kernel.model import check
from .durability import _open_local, _write_all

CHUNK = 1024 * 1024
LINE = 16 * 1024
MAX_FILES = 500_000
MANIFEST_LIMIT = 256 * CHUNK
DIGEST = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True, repr=False)
class Member:
    """仅在进程内持有已枚举路径，不写入盘点回执。"""

    path: Path
    name: str
    size: int
    sha256: str


def _regular(path, directory=False):
    """功能名：核验本地对象类型。适用条件：静止、受控的本机副本。
    子功能：拒绝链接、重解析点、特殊文件和多硬链文件。不适用条件：隔离并发恶意写者。
    """
    info = path.lstat()
    check(
        not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
        "link",
    )
    check(
        stat.S_ISDIR(info.st_mode)
        if directory
        else stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
        "file",
    )
    return info


def local(path, directory=False):
    """功能名：检查显式输入路径。适用条件：本地绝对路径。
    子功能：检查逐级目录和最终对象。不适用条件：远程挂载识别、授权或冻结源库。
    """
    path = Path(path)
    check(
        path.is_absolute()
        and ".." not in path.parts
        and not str(path).startswith(("//", "\\\\")),
        "path",
    )
    for parent in reversed(path.parents):
        _regular(parent, True)
    _regular(path, directory)
    return path


def _triple(pairs):
    """功能名：读取清单行。适用条件：定长三字段。子功能：拒绝重复键。
    不适用条件：解析嵌套节点。
    """
    check(len(pairs) == 3, "manifest")
    return dict(pairs)


def _listed(path, digest):
    """功能名：校验逐行清单。适用条件：来自独立核对的清单摘要。
    子功能：限制总量、行长和条数，拒绝重名、歧义路径及重复字段。不适用条件：替操作者认证签发人。
    """
    check(type(digest) is str and DIGEST.fullmatch(digest), "digest")
    result, seen = {}, set()
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        while raw := stream.readline(LINE + 1):
            check(
                len(raw) <= LINE
                and stream.tell() <= MANIFEST_LIMIT
                and len(result) < MAX_FILES,
                "limit",
            )
            sha.update(raw)
            row = json.loads(
                raw.decode("utf-8-sig" if not result else "utf-8"),
                object_pairs_hook=_triple,
            )
            check(
                type(row) is dict and row.keys() == {"path", "size", "sha256"},
                "manifest",
            )
            name, size, mark = row["path"], row["size"], row["sha256"]
            check(
                type(name) is str
                and not re.search(r'[\\:*?"<>|\x00-\x1f]', name)
                and all(p and not p.endswith((" ", ".")) for p in name.split("/")),
                "path",
            )
            check(name.casefold() not in seen, "duplicate")
            check(
                type(size) is int
                and size >= 0
                and type(mark) is str
                and DIGEST.fullmatch(mark),
                "entry",
            )
            seen.add(name.casefold())
            result[name] = (size, mark)
    check(result and sha.hexdigest() == digest, "manifest")
    return result


def _walk_error(error):
    """功能名：阻断不完整遍历。适用条件：枚举失败。子功能：仅上抛失败状态。
    不适用条件：忽略不可读分支。
    """
    raise OSError("enumeration") from None


def inventory(root, manifest, digest):
    """功能名：双向核对目录与清单。适用条件：外置清单、固定副本。
    子功能：核实所有文件的存在、大小和类型，按相对路径稳定分批。
    不适用条件：凭大小断言正文一致，后续还须逐文件核验摘要。
    """
    root = local(root, True)
    manifest = local(manifest)
    check(not manifest.is_relative_to(root), "manifest")
    remaining = _listed(manifest, digest)
    files = []
    for base, dirs, names in os.walk(root, onerror=_walk_error, followlinks=False):
        folder = Path(base)
        for sub in dirs:
            _regular(folder / sub, True)
        for name in names:
            path = folder / name
            rel = path.relative_to(root).as_posix()
            check(rel in remaining, "unexpected")
            size, mark = remaining.pop(rel)
            check(_regular(path).st_size == size, "size")
            files.append(Member(path, rel, size, mark))
    check(not remaining, "missing")
    return tuple(sorted(files, key=lambda x: x.name))


def checked(member, keep=0, *, consume=None):
    """功能名：分块复核原件。适用条件：已枚举的静态文件。
    子功能：摘要覆盖全部字节，只返回约定前缀，临时消费者必须等整体核验后才可交付。
    不适用条件：将截断的前缀交给写入器或解析未授权的外部引用。
    """
    check(type(keep) is int and 0 <= keep <= 32 * CHUNK, "limit")
    before = _regular(member.path)
    sha, retained, size = hashlib.sha256(), bytearray(), 0
    with member.path.open("rb") as stream:
        check(os.path.samestat(before, os.fstat(stream.fileno())), "changed")
        while block := stream.read(CHUNK):
            size += len(block)
            check(size <= member.size, "changed")
            sha.update(block)
            if len(retained) < keep:
                retained.extend(block[: keep - len(retained)])
            if consume is not None:
                consume(block)
    check(
        os.path.samestat(before, _regular(member.path))
        and size == member.size
        and sha.hexdigest() == member.sha256,
        "changed",
    )
    return bytes(retained)


def batches(files, count, budget):
    """功能名：按件数和字节数稳定切批。适用条件：已核对清单且路径排序固定。
    子功能：超出单批字节的单件独批流式核对。不适用条件：据此放宽发往账本的写入上限。
    """
    check(
        type(count) is int
        and 1 <= count <= 4096
        and type(budget) is int
        and 1 <= budget <= 32 * CHUNK,
        "limits",
    )
    size, group = 0, []
    for item in files:
        if group and (len(group) >= count or size + item.size > budget):
            yield tuple(group)
            size, group = 0, []
        group.append(item)
        size += item.size
    if group:
        yield tuple(group)


def checked_lines(member, on_line, limit=CHUNK):
    """功能名：在整体校验中逐行读取。适用条件：需核对换行、位置和末行的原始日志。
    子功能：保留换行符和物理行号，过长行只报告一次且不影响后续定位。
    不适用条件：整体校验成功前将回调结果交付或提交。
    """
    check(type(limit) is int and 0 < limit <= 8 * CHUNK, "limit")
    tail, index, large = bytearray(), 0, False

    def accept(block):
        """功能名：承接下一块。适用条件：本次文件内。
        子功能：在字节层按换行拼接，避免截断多字节文字。不适用条件：跨文件续接。
        """
        nonlocal index, large
        start = 0
        while start < len(block):
            end = block.find(b"\n", start)
            stop = len(block) if end == -1 else end + 1
            if not large:
                if len(tail) + stop - start <= limit:
                    tail.extend(block[start:stop])
                else:
                    large = True
            if end != -1:
                index += 1
                on_line(index, None if large else bytes(tail))
                tail.clear()
                large = False
            start = stop

    checked(member, consume=accept)
    if tail or large:
        index += 1
        on_line(index, None if large else bytes(tail))
    return index


def write_draft(path, raw):
    """功能名：独占写出离线清单。适用条件：上层已核对持有人和库外输出目录。
    子功能：独占创建，按实际进度写完并同步。失败后只清理仍指向新建文件的路径。
    不适用条件：覆盖已有文件、应对不可信目录的并发替换或签发审批。
    """
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    fd = _open_local(path, flags)
    opened = None
    try:
        try:
            opened = os.fstat(fd)
            _write_all(fd, raw)
            check(os.fstat(fd).st_size == len(raw), "write")
            os.fsync(fd)
        finally:
            os.close(fd)
    except BaseException:
        try:
            if opened is not None and os.path.samestat(opened, path.lstat()):
                path.unlink()
        except FileNotFoundError:
            pass
        raise
