"""登记、升级和试恢复共用的只读位置核对。"""
from __future__ import annotations

import re
from pathlib import Path

from ..kernel.ledger import loads
from ..kernel.model import check
from . import backup_seal as seal, upgrade
from .connection import default_home
from .persona_status import directories


def safe_id(value):
    """功能名：限定内部标识。适用条件：选择已登记的人格或备份。
    子功能：仅接受本机生成的十六进制编号。不适用条件：名称、相对路径和外来目录。
    """
    check(type(value) is str and re.fullmatch("[0-9a-f]{32}", value), "selection")
    return value


def area() -> Path:
    """功能名：取得本机恢复管理目录。适用条件：本机持有人操作。
    子功能：仅定位，拒绝远端路径和重定向。不适用条件：不会新建默认工作库。
    """
    path = default_home().parent / "recovered"
    check(path.is_absolute() and not path.anchor.startswith(("//", "\\\\")), "backup_location")
    directories(path)
    return path


def read_owner(root: Path) -> str:
    """功能名：只读核对已有库归属。适用条件：默认、已登记或已经打开的本机目录。
    子功能：按原格式读取标记并限制大小。不适用条件：不创建文件、不处理升级或启动服务。
    """
    with seal.reader(root / "journal.json", upgrade.MAX_BYTES) as file:
        return safe_id(loads(file.read().decode("utf8"))["scope"]["owner"])
