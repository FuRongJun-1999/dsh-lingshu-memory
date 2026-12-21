"""Bounded, ordered reads of host-supplied views. No storage or identity discovery."""

from dataclasses import dataclass

from framework.scalars import identifier, integer

UNITS = ("library", "diary", "contacts")


@dataclass(frozen=True)
class Node:
    key: str
    unit: str
    parent: str | None = None
    required: bool = True


@dataclass(frozen=True)
class Budget:
    reads: int
    work: int
    reserve_work: int
    depth: int

    def __post_init__(self):
        """功能名：核定一次阅读的资源上限。
        适用条件：用读取次数、工作量、保留量和最大深度建立预算。
        子功能：逐项检查非负整数范围，拒绝保留量超过总工作量的组合。
        不适用条件：不根据原文大小或机器速度推算实际时长。
        """
        if not all(map(integer, (self.reads, self.work, self.reserve_work, self.depth))):
            raise ValueError("INVALID_BUDGET")
        if self.reserve_work > self.work:
            raise ValueError("INVALID_RESERVE")

    @property
    def available(self):
        """功能名：计算可尝试读取的叶节点数量上限。
        适用条件：预算已经核定，每次尝试消耗一个工作量单位。
        子功能：从工作量扣去保留量，取余量与次数上限中较小的一项。
        不适用条件：不记录剩余进度，也不承诺每次尝试都能找到原件。
        """
        return min(self.reads, self.work - self.reserve_work)


@dataclass(frozen=True)
class Part:
    node: str
    state: str
    reads: int
    items: tuple = ()


def validate_plan(nodes, budget, *, units=UNITS):
    """功能名：读取前校验整棵计划树。
    适用条件：给定先序节点元组、预算和允许读取的部件名。
    子功能：从深度为零的必需根开始，核对键、父组、部件、非空分组和深度，返回直接子节点表。
    不适用条件：不重排越界节点，不调用读取器，也不判断来源是否可用。
    """
    if type(budget) is not Budget or type(nodes) is not tuple or not nodes:
        raise ValueError("INVALID_PLAN")
    if (type(units) is not tuple or not all(identifier(u) and u != "group" for u in units)
            or len(units) != len(set(units))):
        raise ValueError("INVALID_UNITS")
    children = {}
    ancestors = []
    for index, node in enumerate(nodes):
        if (
            type(node) is not Node
            or not identifier(node.key)
            or node.key in children
            or type(node.required) is not bool
            or node.unit not in (*units, "group")
        ):
            raise ValueError("INVALID_NODE")
        if index == 0:
            if node.parent is not None or not node.required:
                raise ValueError("INVALID_ROOT")
        else:
            while ancestors and ancestors[-1] != node.parent:
                ancestors.pop()
            if not ancestors or not identifier(node.parent):
                raise ValueError("INVALID_PARENT")
            children[node.parent].append(node)
        if len(ancestors) > budget.depth:
            raise ValueError("DEPTH_EXCEEDED")
        children[node.key] = []
        if node.unit == "group":
            ancestors.append(node.key)
    if any(n.unit == "group" and not children[n.key] for n in nodes):
        raise ValueError("EMPTY_GROUP")
    return children


def read_bundle(nodes, budget, read, *, units=UNITS):
    """功能名：在预算内按计划调阅并汇总各组结果。
    适用条件：宿主提供已限定范围的读取器，返回状态和条目元组。
    子功能：先验全树，再按序尝试叶节点，未找到也计一次。逆序汇总必需项阻断和部分结果，按原序交付。
    不适用条件：预算用尽后不再读取，回执状态与条目不一致时拒绝交付，不自行发现身份或资料库。
    """
    children = validate_plan(nodes, budget, units=units)
    left = budget.available
    parts = {}
    for node in nodes:
        if node.unit == "group":
            continue
        if not left:
            parts[node.key] = Part(node.key, "budget", 0)
            continue
        left -= 1
        state, items = read(node.unit)
        if (
            state not in ("found", "unknown", "invalid", "unavailable")
            or type(items) is not tuple
            or bool(items) != (state == "found")
        ):
            raise ValueError("INVALID_RECEIPT")
        parts[node.key] = Part(node.key, state, 1, items)

    for node in reversed(nodes):
        direct = children[node.key]
        if not direct:
            continue
        state = "found"
        for child in direct:
            result = parts[child.key].state
            if child.required and result not in ("found", "partial"):
                state = "blocked"
                break
            if result != "found":
                state = "partial"
        parts[node.key] = Part(node.key, state, sum(parts[c.key].reads for c in direct))
    return tuple(parts[n.key] for n in nodes)
