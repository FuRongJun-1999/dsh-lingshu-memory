"""恢复中断时仅在本机原写锁内操作已核对的副本。"""

import os
from pathlib import Path
from tempfile import TemporaryDirectory

from ..kernel.model import check
from . import renewal_data, transition
from .durability import check_directory, check_local_file, ExclusiveFileLock

FILES = ("originals", "journal.sqlite3", *renewal_data.SIDECARS, "journal.json")
BARRIER = ".lingshu-restore"


def replace_files(root, source, stamp):
    """功能名：在写锁内替换备份涉及的文件。适用条件：已保存回退副本。
    子功能：只处理白名单中的正式资料，最后发布清单。不适用条件：不移动锁、恢复标记、连接或其他文件。
    """
    with TemporaryDirectory(dir=root.parent) as folder:
        incoming = Path(folder) / "incoming"
        check(renewal_data.copy(source, incoming) == stamp, "history_changed")
        for key in FILES:
            old, new = root / key, incoming / key
            if os.path.lexists(old):
                if key == "originals":
                    check_directory(old)
                else:
                    check_local_file(old)
                old.rename(Path(folder) / key)
            if new.exists():
                new.rename(old)
        check(renewal_data.stamp(root) == stamp, "integrity")


def recover(root):
    """功能名：恢复中断前的状态。适用条件：开库发现完整的本机回退标记。
    子功能：取得原锁，验证本地副本再恢复，成功前保持阻断。不适用条件：不从用户指定路径恢复。
    """
    marker = root / BARRIER
    with ExclusiveFileLock(root / "journal.lock"):
        if not os.path.lexists(marker):
            return
        check_directory(marker)
        proof = transition._read(marker / "rollback.json")
        source = marker / "data"
        check_directory(source)
        check(
            renewal_data.stamp(source) == proof["stamp"]
            and renewal_data.describe(source, legacy=False)["owner"] == proof["owner"],
            "integrity",
        )
        replace_files(root, source, proof["stamp"])
        with TemporaryDirectory(dir=root.parent) as tmp:
            marker.rename(Path(tmp) / "complete")
