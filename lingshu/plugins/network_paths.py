"""在当前已授权的关系图内有界遍历。逆向寻路保留原陈述的方向，间接路径不代表相识或信任。"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from ..kernel.model import check, key, keys


@dataclass(frozen=True)
class Link:
    """单条显式关系。除对称关系外，方向均从左端指向右端。"""

    id: str
    left: str
    right: str
    symmetric: bool = False

    def __post_init__(self):
        """功能名：校验单条可遍历的关系。
        适用条件：调用方已选定可用关系。
        子功能：核对边和两端编号，拒绝自连和非布尔对称标记。
        不适用条件：不负责核实来源或方向含义。
        """
        check(
            key(self.id)
            and key(self.left)
            and key(self.right)
            and self.left != self.right
            and type(self.symmetric) is bool,
            "link",
        )


@dataclass(frozen=True)
class Walk:
    status: str
    nodes: tuple[str, ...]
    edges: tuple[str, ...]
    steps: int
    truncated: bool
    depths: tuple[int, ...]


def _index(nodes, links, direction):
    """功能名：建立按方向可达的邻接表。
    适用条件：输入只含允许查询的节点和经过筛选的边，方向已检查。
    子功能：跳过端点不在集合中的边，检查编号唯一，按方向或对称性建表并排序。
    不适用条件：不计算路径，不在这里扣除遍历步数。
    """
    check(type(links) is tuple, "link")
    adjacent = {node: [] for node in nodes}
    ids = set()
    for link in links:
        check(type(link) is Link, "link")
        if link.left not in adjacent or link.right not in adjacent:
            continue
        check(link.id not in ids, "link")
        ids.add(link.id)
        if link.symmetric or direction != "in":
            adjacent[link.left].append((link.id, link.right))
        if link.symmetric or direction != "out":
            adjacent[link.right].append((link.id, link.left))
    for choices in adjacent.values():
        choices.sort()
    return adjacent


def _path(parents, target, steps):
    """功能名：从目标沿前驱还原原始关系编号。
    适用条件：已找到目标且每个前驱只对应一次首次访问。
    子功能：逆推到起点，再按正序返回节点、边、累计步数和深度。
    不适用条件：不把反向经过的原关系改成一条新的事实。
    """
    nodes = [target]
    edges = []
    while nodes[-1] in parents:
        previous, edge = parents[nodes[-1]]
        nodes.append(previous)
        edges.append(edge)
    return Walk(
        "found",
        tuple(reversed(nodes)),
        tuple(reversed(edges)),
        steps,
        False,
        tuple(range(len(nodes))),
    )


def walk(
    nodes: tuple[str, ...],
    links: tuple[Link, ...],
    *,
    start: str,
    target: str | None = None,
    direction: str = "both",
    max_depth: int = 2,
    max_nodes: int = 32,
    max_edges: int = 64,
    max_steps: int = 256,
) -> Walk:
    """功能名：在指定限额内查邻域或最短关系路径。
    适用条件：节点和连线已由上层核定可见性，起点和可选目标都在图中。
    子功能：按跳数和关系编号顺序遍历，每条不同的合格边检查一次，保留平行边和末层内部连线。目标查询区分找到、耗尽可达分量与遇限。
    不适用条件：建表和排序不计入步数。起点和旁支占节点额度，目标未命中时只返回起点，不把截断当成不连通。
    """
    check(type(nodes) is tuple and keys(nodes, len(nodes)), "selection")
    check(key(start) and (target is None or key(target)), "selection")
    check(type(direction) is str and direction in ("both", "in", "out"), "direction")
    for n, low, high in (
        (max_depth, 0, 6),
        (max_nodes, 1, 128),
        (max_edges, 0, 256),
        (max_steps, 0, 8192),
    ):
        check(type(n) is int and low <= n <= high, "budget")
    check(start in nodes and (target is None or target in nodes), "missing_target")
    adjacent = _index(nodes, links, direction)
    if start == target:
        return _path({}, start, 0)

    radius = max_depth if target is None else min(max_depth, max_edges)
    queue = deque([start])
    depths = {start: 0}
    parents = {}
    seen = set()
    edges = []
    truncated = False
    while queue:
        here = queue.popleft()
        for edge, other in adjacent[here]:
            if edge in seen:
                continue
            if len(seen) == max_steps or (target is None and len(edges) == max_edges):
                truncated = True
                queue.clear()
                break
            seen.add(edge)
            if other not in depths:
                if depths[here] == radius or len(depths) == max_nodes:
                    truncated = True
                    if target is not None:
                        queue.clear()
                        break
                    continue
                depths[other] = depths[here] + 1
                parents[other] = (here, edge)
                if other == target:
                    return _path(parents, other, len(seen))
                queue.append(other)
            if target is None:
                edges.append(edge)

    if target is not None:
        status = "limit" if truncated else "disconnected"
        return Walk(status, (start,), (), len(seen), truncated, (0,))
    return Walk(
        "neighborhood",
        tuple(depths),
        tuple(edges),
        len(seen),
        truncated,
        tuple(depths.values()),
    )
