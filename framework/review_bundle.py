"""Bounded, ordered reads of host-supplied views. No storage or identity discovery."""

from dataclasses import dataclass

from framework.security import integer

UNITS = ("library", "diary", "contacts")


def identifier(value):
    return type(value) is str and 0 < len(value) <= 128 and bool(value.strip())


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
        if not all(map(integer, (self.reads, self.work, self.reserve_work, self.depth))):
            raise ValueError("INVALID_BUDGET")
        if self.reserve_work > self.work:
            raise ValueError("INVALID_RESERVE")

    @property
    def available(self):
        # One unit of logical work per leaf attempt, not a wall clock estimate.
        return min(self.reads, self.work - self.reserve_work)


@dataclass(frozen=True)
class Part:
    node: str
    state: str
    reads: int
    items: tuple = ()


def validate_plan(nodes, budget, *, units=UNITS):
    """Validate the entire preorder tree before invoking a reader. Root depth is zero."""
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
    """Return parts in request order. Only leaves attempt I/O, including misses."""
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
