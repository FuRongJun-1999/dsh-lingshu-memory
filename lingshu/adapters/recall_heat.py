"""项目外的近期调阅记录。只供同一持有人在本机显式启用。"""

from dataclasses import asdict
from datetime import datetime, timedelta
from pathlib import Path
import re

from ..kernel.ledger import Ledger, canonical, digest, loads
from ..kernel.model import check, parse_time
from .durability import (
    ExclusiveFileLock,
    atomic_write_text,
    check_directory,
    check_local_file,
)
from .journal import FileStore


class HeatHistory:
    """每个读取范围独立加锁，摘要和时间不具备授予读取资格的效力。"""

    def __init__(
        self, directory: Path, store: FileStore, event: str, enabled, titles: bool
    ):
        """功能名：绑定近期命中目录。
        适用条件：宿主提供已建好的专用绝对路径和已绑定的个人文件库。
        子功能：拒绝库内目录，按库址、项目、持有人、事项、部件、标题权限和锚点分区。
        不适用条件：不验证上级目录所有权，不适合多用户共享目录。
        """
        check(directory.is_absolute(), "heat_dir")
        check_directory(directory)
        root = directory.resolve(strict=True)
        source = store.path.resolve(strict=True)
        check(not root.is_relative_to(source.parent), "heat_dir")
        self.binding = digest(
            [
                "heat/1",
                str(source),
                asdict(store.scope),
                event,
                sorted(enabled),
                titles,
                store._checkpoint,
            ]
        )
        self.path = root / f"heat-{self.binding}.json"

    def token(self, ident: str) -> str:
        """功能名：生成分区内版本标记。
        适用条件：账本保证一条历史中版本编号不可复用。
        子功能：不同读取范围产生不同摘要。
        不适用条件：摘要不能作为加密或身份认证。
        """
        return digest([self.binding, ident])

    def _read(self, log: Ledger) -> list:
        """功能名：检查热度记录。
        适用条件：已持锁并取得当前账本。
        子功能：限制字节和条数，核对范围、历史祖先、摘要及时间。
        不适用条件：损坏或换支时拒绝沿用，不静默覆盖。
        """
        check_local_file(self.path)
        try:
            with self.path.open("rb") as stream:
                raw = stream.read(65537)
        except FileNotFoundError:
            return []
        check(len(raw) <= 65536, "heat_size")
        data = loads(raw)
        check(
            type(data) is dict
            and set(data) == {"scope", "head", "marks", "digest"}
            and data["scope"] == self.binding
            and data["digest"] == digest({k: v for k, v in data.items() if k != "digest"})
            and type(data["marks"]) is list
            and len(data["marks"]) <= 256
            and (data["head"] == log.head or log.includes(data["head"])),
            "heat_data",
        )
        rows = []
        for row in data["marks"]:
            check(
                type(row) is list
                and len(row) == 2
                and type(row[0]) is str
                and re.fullmatch("[0-9a-f]{64}", row[0]),
                "heat_data",
            )
            rows.append((row[0], parse_time(row[1])))
        return rows

    def sync(self, log: Ledger, now: datetime, targets=()) -> list:
        """功能名：读取或合并跨会话热度。
        适用条件：交付前读取，完整核验通过后才传入直接命中的版本。
        子功能：锁内重读并合并，十分钟同桶留最近一次，写入时淘汰九十天前的记录。
        不适用条件：不保存查询、正文、标题和间接依据，不承诺异常断电后保留热度。
        """
        check_directory(self.path.parent)
        with ExclusiveFileLock(self.path.with_suffix(".lock")):
            rows = self._read(log)
            if not targets:
                return rows
            merged = {}
            for key, at in rows + [(self.token(k), now) for k in targets]:
                if now - at < timedelta(days=90):
                    bucket = (key, int(at.timestamp()) // 600)
                    merged[bucket] = max(at, merged.get(bucket, at))
            rows = sorted(
                ((k, at) for (k, _), at in merged.items()), key=lambda v: v[1]
            )[-256:]
            data = {
                "scope": self.binding,
                "head": log.head,
                "marks": [[k, at.isoformat()] for k, at in rows],
            }
            data["digest"] = digest(data)
            atomic_write_text(self.path, canonical(data), durable=False)
            return rows
