"""本地迁移意图和可查回执。只保存时间、状态、数量和摘要。"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from datetime import datetime

from ..kernel.ledger import canonical, digest, loads
from ..kernel.model import check, instant, parse_time
from .durability import check_local_file, atomic_write_text, ExclusiveFileLock
from .issued_access import LOCK

VERSION = "legacy-transfer/1"
HEX = re.compile("[0-9a-f]{64}")
STATES = ("pending", "ready", "rolled_back", "cancelled")


def lock(home):
    """功能名：串行更改范围回执和授权。适用条件：已签发的独立账户目录。
    子功能：复用签发锁，拒绝在陌生目录补建锁。不适用条件：跨主机互斥。
    """
    path = home / LOCK
    check_local_file(path)
    check(path.is_file(), "lock")
    return ExclusiveFileLock(path)


def ticket(plan, scope, stamp, count):
    """功能名：固定本次迁移。适用条件：预演已明确审批、目标及数量。
    子功能：绑定授权版本和范围。不适用条件：替代外部授权、充当密码。
    """
    return digest([VERSION, plan, scope, stamp, count])


@dataclass(frozen=True, repr=False)
class Record:
    """初次写入前固定时间和预期末端，恢复时继续核实同一笔。"""

    plan: str
    scope: str
    stamp: str
    count: int
    known: datetime
    head: str
    state: str

    def __post_init__(self):
        """功能名：限制回执格式。适用条件：初次准备或恢复。
        子功能：只接受固定状态和字段。不适用条件：凭格式确认写入。
        """
        check(
            all(
                type(v) is str and HEX.fullmatch(v)
                for v in (self.plan, self.scope, self.stamp, self.head)
            )
            and type(self.count) is int
            and 1 <= self.count <= 4096
            and instant(self.known)
            and self.state in STATES,
            "receipt",
        )

    @property
    def ticket(self):
        """功能名：还原预演摘要。适用条件：已复核字段。
        子功能：绑定写入和回退令牌。不适用条件：认证操作人。
        """
        return ticket(self.plan, self.scope, self.stamp, self.count)


def _path(home, scope):
    """功能名：定位范围回执。适用条件：当前账户目录。
    子功能：限制为摘要文件名。不适用条件：接受外来相对路径。
    """
    check(type(scope) is str and HEX.fullmatch(scope), "scope")
    return home / ("transfer-" + scope + ".json")


def read(home, scope):
    """功能名：验证回执。适用条件：只读取一个固定范围的短文件。
    子功能：缺失与损坏分开，核对格式、内容摘要及范围。
    不适用条件：证明受信目录未被整体替换。
    """
    path = _path(home, scope)
    check_local_file(path)
    try:
        with path.open("rb") as f:
            raw = f.read(4097)
    except FileNotFoundError:
        return None
    check(0 < len(raw) <= 4096, "receipt")
    obj = loads(raw)
    check(
        type(obj) is dict
        and set(obj) == {"format", "data", "digest"}
        and obj["format"] == VERSION
        and digest(obj["data"]) == obj["digest"],
        "receipt",
    )
    data = obj["data"]
    check(
        type(data) is dict
        and set(data) == set(Record.__dataclass_fields__)
        and data["scope"] == scope,
        "receipt",
    )
    return Record(**(data | {"known": parse_time(data["known"])}))


def save(home, row):
    """功能名：原子替换迁移意图。适用条件：持有账户写锁，调用方已核对前版。
    子功能：规范编码和落地复查。不适用条件：持久化明文身份、正文或承诺断电安全。
    """
    path = _path(home, row.scope)
    check_local_file(path)
    data = asdict(row)
    atomic_write_text(
        path,
        canonical(dict(format=VERSION, data=data, digest=digest(data))),
        durable=False,
    )
    check(read(home, row.scope) == row, "receipt")


def imported(row, log):
    """功能名：核对原始批次。适用条件：存储已验证完整账本。
    子功能：约束首批、时间、数量、操作和内容类别。不适用条件：授权读取或认可新写入。
    """
    check(log.commits, "missing_batch")
    first = log.commits[0]
    check(
        first.token == "load-" + row.ticket
        and first.known == row.known
        and first.digest == row.head
        and len(first.changes) == row.count,
        "batch",
    )
    ids = set()
    for change in first.changes:
        n = change.note
        check(
            change.op == "add"
            and n
            and n.origin == "retold"
            and n.role == "review"
            and not n.complete
            and not n.references
            and not n.archive_only
            and re.fullmatch(r"m-[0-9a-f]{64}", n.id)
            and re.fullmatch(r"import-[0-9a-f]{64}", n.source),
            "batch",
        )
        ids.add(n.id)
    check(len(ids) == row.count, "batch")
    return frozenset(ids)
