"""按轮限制输入。仅复用双时间一起前行且所有生效条件仍相同的投影。"""

from __future__ import annotations

from copy import copy
from dataclasses import dataclass, field
from datetime import datetime, timezone

from .ledger import Ledger
from .model import Horizon, check
from .proof import View


@dataclass
class ReadBudget:
    max_input_bytes: int = 8 * 1024 * 1024
    max_changes: int = 8192
    input_bytes: int = field(default=0, init=False)
    reads: int = field(default=0, init=False)
    projected: int = field(default=0, init=False)
    reused: bool = field(default=False, init=False)

    def __post_init__(self) -> None:
        """功能名：分开限制单轮文件读取量和投影规模。
        适用条件：每轮新建，宿主指定总字节和最多处理多少条变更。
        子功能：拒绝布尔值、负数及上限外参数，内存端口不计磁盘字节。
        不适用条件：不计打开资料库、模型回答或进程自身的开销。
        """
        check(
            type(self.max_input_bytes) is int
            and 0 <= self.max_input_bytes <= 64 * 1024 * 1024,
            "budget",
        )
        check(
            type(self.max_changes) is int and 0 <= self.max_changes <= 1048576, "budget"
        )

    def reserve(self, size: int) -> None:
        """功能名：在文件读取前扣减额度。
        适用条件：已在文件锁内得到实际长度。
        子功能：首读和交付前重读共享额度，超支时不取正文。
        不适用条件：不接受截断文件作为完整账本。
        """
        check(0 <= size <= self.max_input_bytes - self.input_bytes, "input_budget")
        self.input_bytes += size


class ProjectionWindow:
    """仅由一个持有人会话串行使用。失效时整个替换，保留至多一个投影。"""

    view: View | None = None
    expires: datetime | None = None
    count: int = 0

    def covers(self, horizon: Horizon, enabled: frozenset) -> bool:
        """功能名：判断上次完整投影的时间窗口。
        适用条件：有效时间和获知时间相同，未换读者、部件和适用对象。
        子功能：排除倒退、到达下一条生效、获知或失效边界的查询。
        不适用条件：此处未确认账本版本，不能据此交付材料。
        """
        view = self.view
        now = horizon.valid_at.astimezone(timezone.utc)
        return (
            view is not None
            and now == horizon.known_by.astimezone(timezone.utc)
            and view.enabled == enabled
            and view.horizon.subject == horizon.subject
            and view.horizon.valid_at.astimezone(timezone.utc) <= now
            and (self.expires is None or now < self.expires)
        )

    def snapshot(
        self, log: Ledger, horizon: Horizon, enabled: frozenset, budget: ReadBudget
    ) -> View:
        """功能名：在有界历史上核验并复用当前投影。
        适用条件：已读取可信端口的完整账本，两个时间点均为本轮当前时刻。
        子功能：先判断版本及时间边界，重用时仅更新查询时钟，冷读时先限变更数再算证明。
        不适用条件：不缓存历史查询，不复用旧的许可、提醒或原文交付结果。
        """
        now = horizon.valid_at.astimezone(timezone.utc)
        check(now == horizon.known_by.astimezone(timezone.utc), "horizon")
        if (
            self.covers(horizon, enabled)
            and self.view.scope == log.scope
            and self.view.head == log.head
        ):
            check(self.count <= budget.max_changes, "input_budget")
            budget.reused = True
            view = copy(self.view)
            view.horizon = horizon
            return view

        check(len(log.commits) <= budget.max_changes, "input_budget")
        count = 0
        for commit in log.commits:
            count += len(commit.changes)
            check(count <= budget.max_changes, "input_budget")
        boundary = None
        for commit in log.commits:
            if commit.known > now:
                boundary = min(boundary, commit.known) if boundary else commit.known
                continue
            for change in commit.changes:
                if change.note:
                    for at in (change.note.occurred, change.note.until):
                        if at and at > now and (boundary is None or at < boundary):
                            boundary = at
        budget.projected = count
        view = View(log, horizon, enabled)
        self.count = count
        self.expires = boundary
        self.view = view
        return view
