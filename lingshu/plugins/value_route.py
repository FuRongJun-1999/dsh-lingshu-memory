"""在同一事项内衡量遗忘代价。等级、近期触达和读取资格分别取证。"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from itertools import combinations

from ..kernel.ledger import canonical
from ..kernel.proof import View
from ..kernel.turn_reads import ProjectionWindow
from .importance import Value, ValueCache


class Recent:
    """单个宿主连接内的调阅记录。仅记直接交付的编号与时刻。"""

    def __init__(self) -> None:
        """功能名：初始化短期热度。适用条件：单进程固定事项。
        子功能：最多保留二百五十六次触达。不适用条件：不读取其他会话的搜索记录。
        """
        self.items = deque(maxlen=256)
        self.window = ProjectionWindow()
        self.cache = ValueCache()
        self.binding = None
        self.range_key = None
        self.token = None

    def bind(
        self, store, event: str, enabled: frozenset, titles: bool, heat_dir=None
    ) -> None:
        """功能名：约束会话状态。适用条件：宿主固定了库、事项和读取范围。
        子功能：范围变化时丢弃使用记录、时间投影和评分。不适用条件：不作为持有人认证。
        """
        binding = (store, store.scope, event, enabled, titles, heat_dir)
        if self.binding is not None and self.binding != binding:
            self.__init__()
        self.binding = binding

    def restrict(self, view: View, event: str, titles: bool) -> None:
        """功能名：约束直接调用插件时的使用范围。
        适用条件：没有经过启动器，调用者在不同读取范围间复用了会话对象。
        子功能：当前主体、事项、部件或标题权限改变即清空旧热度。
        不适用条件：不能从热度推断可读范围。
        """
        key = (view.scope, view.horizon.subject, event, view.enabled, titles)
        if self.range_key is not None and self.range_key != key:
            self.items.clear()
        self.range_key = key

    def observe(self, packet: dict, now: datetime) -> None:
        """功能名：记录交付过的直接目标。适用条件：文件版本已复验。
        子功能：同包去重，忽略标题、间接依据和预算落选项。不适用条件：不把读取当成采纳。
        """
        for k in dict.fromkeys(
            r["id"] for r in packet.get("results", ()) if r["status"] == "found"
        ):
            self.items.append((k, now))

    def levels(self, now: datetime) -> dict[str, float]:
        """功能名：复用工作台热度函数。适用条件：调用时钟由宿主提供。
        子功能：忽略未来触达，按十分钟去重，再计算三种衰减。不适用条件：不写热库也不继承旧版编号。
        """
        from .heat import _buckets, _level

        rows = []
        for k, at in self.items:
            if at <= now:
                stamp = at.isoformat()
                rows.append({"at": stamp, "marks": {k: {"kind": "exact", "at": stamp}}})
        return {k: _level(v, now) for k, v in _buckets(rows, None).items()}


@dataclass(frozen=True)
class Route:
    view: View
    values: dict[str, Value]
    levels: dict[str, float]
    token: Callable[[str], str] | None = None

    def temperature(self, k: str) -> float:
        """功能名：查当前版本的调阅热度。
        适用条件：只对已有当前估值的版本查询。
        子功能：跨会话按分区摘要查询，默认按本次进程内编号查询。
        不适用条件：不能继承其他版本的热度或影响资格。
        """
        key = self.token(k) if self.token and self.levels else k
        return self.levels.get(key, 0)

    def order(self, k: str) -> tuple[int, float]:
        """功能名：比较可用标题。适用条件：已经按范围筛选。
        子功能：优先关键和高价值，同级按热度，未测与普通同序。不适用条件：不裁定同名冲突。
        """
        v = self.values.get(k)
        return (max(1, v.priority) if v else 0, self.temperature(k) if v else 0)

    def describe(self, k: str, hint: bool) -> dict:
        """功能名：解释优先级。适用条件：仅对已允许的标题或直接目标调用。
        子功能：分开标明可读资格、等级和热度，缺失时保留未知。不适用条件：不能代替独立复核。
        """
        v = self.values.get(k)
        if not v:
            return {"eligibility": "recheck"}
        info = {
            "grade": v.grade,
            "reason": v.reason,
            "heat": round(self.temperature(k), 5),
            "eligibility": "hint" if hint else "readable",
        }
        if not hint:
            info["belief"] = self.view.proofs[k].belief
        return info

    def choose(self, candidates: list, packet: dict, limit: int) -> list:
        """功能名：在六项内选择能交付的完整证据组合。
        适用条件：各项均已通过唯一命中与依据核对，包中先预留每题状态。
        子功能：共享原件计一次，按关键原件数、答复项数、高价值、热度和原序择优。
        不适用条件：不裁决多解，不把标题当证据，不优化单项内部证明路径。
        """
        if len(candidates) < 2:
            return candidates
        size = len(canonical(packet).encode())
        widths = {}
        # 单独计算状态与编号的字节变化，数组内非首项另计一个逗号。
        extra = []
        for item, k, rows in candidates:
            for ident, row in rows.items():
                if ident not in widths:
                    widths[ident] = len(canonical(row).encode()) + 1
            extra.append(
                len(canonical(dict(item, status="found", id=k)).encode())
                - len(canonical(item).encode())
            )
        best, picked = (), []
        for length in range(len(candidates), 0, -1):
            for indexes in combinations(range(len(candidates)), length):
                ids = set().union(*(candidates[i][2] for i in indexes))
                used = (
                    size
                    + sum(extra[i] for i in indexes)
                    + sum(widths[k] for k in ids)
                    - 1
                )
                if used > limit:
                    continue
                if length == len(candidates):
                    return candidates
                priorities = [
                    self.order(k)
                    for k in dict.fromkeys(candidates[i][1] for i in indexes)
                ]
                score = (
                    sum(p == 4 for p, _ in priorities),
                    length,
                    sum(p == 3 for p, _ in priorities),
                    sum(p == 2 for p, _ in priorities),
                    sum(h for _, h in priorities),
                )
                if score > best:
                    best = score
                    picked = [candidates[i] for i in indexes]
        return picked
