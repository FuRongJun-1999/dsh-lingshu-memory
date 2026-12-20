"""供旧图核对和试迁共同使用的只读副本入口。"""

from pathlib import Path

from ..kernel.model import check
from .durability import check_local_file

LIMIT = 32 * 1024 * 1024


def read_copy(path: Path, *, allow_empty: bool = True) -> bytes:
    """功能名：限量读取获准的旧图副本。
    适用条件：可信本机上显式指定的文件，试迁的审计分片可以为空。
    子功能：核对直接父目录和普通文件，最多读取上限外一个字节，按调用者要求拒绝空副本。
    不适用条件：不验证整条祖先路径、内容摘要或访问资格，不打开节点内的路径。
    """
    check_local_file(path)
    check(path.is_file(), "missing")
    with path.open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    check(len(raw) <= LIMIT and (allow_empty or bool(raw)), "size")
    return raw
