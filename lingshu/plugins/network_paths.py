"""Bounded traversal of a caller's already authorized, current contact graph.

An edge ID points back to its original statement. Walking against its arrow
doesn't reverse that statement. A path asserts neither acquaintance nor trust.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from ..kernel.model import check, key, keys


@dataclass(frozen=True)
class Link:
    """One distinct relationship, left -> right unless symmetric."""

    id: str
    left: str
    right: str
    symmetric: bool = False

    def __post_init__(self):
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
    """Visit by hop count, breaking ties by the sequence of relationship IDs.

    max_nodes includes the start and explored side branches. max_edges caps the
    returned neighborhood edges or path length. Each distinct eligible edge
    examined costs one step, including cycle closures and depth checks. Input
    validation, indexing and sorting are outside this traversal budget.

    A neighborhood includes parallel edges and links between reached nodes even
    on the last layer. An actual omission sets truncated. A target search only
    reports disconnection after exhausting its reachable component. On a limit
    or a miss it returns the start alone, never an unverified partial path.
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
