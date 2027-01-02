"""单人格开库入口。正式实例核对中断标记后才允许打开。"""

from __future__ import annotations

import os
from pathlib import Path

from ..kernel.model import check
from .durability import check_directory
from .journal import FileStore
from .instance_data import (
    PROJECT as PROJECT,
    FORMAT as FORMAT,
    FORMAT_SCHEMA as FORMAT_SCHEMA,
    SCHEMA as SCHEMA,
    catalog as catalog,
    current_format as current_format,
    mark_current as mark_current,
    open_clean,
)


def open_instance(
    directory: str | Path, *, create: bool = False, allow_legacy: bool = False
) -> FileStore:
    """功能名：打开正式库前处理未完成的恢复。适用条件：本机实例的正常打开或首次创建。
    子功能：先核对本机位置，在原锁内处理回退标记，再按原规则读写。不适用条件：不从外部路径恢复，不重置损坏资料。
    """
    root = Path(directory)
    check(
        root.is_absolute() and not root.anchor.startswith(("//", "\\\\")), "selection"
    )
    # 桌面核验只通过内部只读入口打开未登记副本，外部 MCP 和工作台必须等到持有人启用。
    resolved = root.resolve()
    for part in (resolved.parent, resolved.parent.parent):
        check(not os.path.lexists(part / ".lingshu-checking"), "backup_preview")
        if part.parent.name.casefold() == "transfers" and part.parent.parent.name.casefold() == "lingshu":
            from .backup_scratch import NAME
            check(not NAME.fullmatch(part.name.lower()), "backup_preview")
    if not create:
        check_directory(root)
        if os.path.lexists(root / ".lingshu-restore"):
            from .persona_recovery import recover

            recover(root)
    store = open_clean(root, create=create, allow_legacy=allow_legacy)
    from .persona_registry import bind
    return bind(store)
