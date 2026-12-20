"""Trace missing premises and look for leads, never silently rebind a proof."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from ..kernel.model import check, key, keys, text
from .matching import clean


@dataclass(frozen=True)
class Condition:
    term: str
    part: str | None = None
    kind: str | None = None
    origin: str | None = None

    def __post_init__(self):
        """功能名：校验一项补证条件。适用条件：有查询文字和可选的部件、种类及出处。
        子功能：限制文字长度和标识格式。不适用条件：不验证标识是否存在或已经获准读取。
        """
        check(
            text(self.term, 96)
            and all(k is None or key(k) for k in (self.part, self.kind, self.origin)),
            "condition",
        )

    def matches(self, note):
        """功能名：判断一条可查原件是否符合条件。
        适用条件：调用方已选定允许检索的材料。
        子功能：先核对所有指定结构，再在标题、正文或单个标签内找完整短语。
        不适用条件：不跨字段拼接，也不以命中替代证据核实。
        """
        if any(
            hint is not None and hint != value
            for hint, value in (
                (self.part, note.part),
                (self.kind, note.kind),
                (self.origin, note.origin),
            )
        ):
            return False
        query = clean(self.term)
        return any(
            query in clean(field) for field in (note.title, note.body, *note.tags)
        )


@dataclass(frozen=True)
class Request:
    event: str
    targets: tuple[str, ...] = ()
    conditions: tuple[Condition, ...] = ()
    related: tuple[str, ...] = ()
    max_steps: int = 32
    max_depth: int = 2
    max_hits: int = 16

    def __post_init__(self):
        """功能名：核对补证的目标和开销上限。适用条件：已指定事项和至少一个目标或条件。
        子功能：检查条件、关联事项和数量，逐项限制步数、深度与命中额度。
        不适用条件：通过格式检查不意味着授权访问关联事项。
        """
        check(text(self.event, 96) and keys(self.targets, 16), "selection")
        check(
            type(self.conditions) is tuple
            and len(self.conditions) <= 16
            and all(type(c) is Condition for c in self.conditions)
            and len(set(self.conditions)) == len(self.conditions)
            and (self.targets or self.conditions),
            "condition",
        )
        check(
            type(self.related) is tuple
            and len(self.related) <= 16
            and all(text(s, 96) for s in self.related)
            and len({self.event, *self.related}) == len(self.related) + 1,
            "events",
        )
        for n, top in ((self.max_steps, 512), (self.max_depth, 6), (self.max_hits, 64)):
            check(type(n) is int and 0 <= n <= top, "budget")


@dataclass(frozen=True)
class Address:
    id: str
    via: tuple[str, ...]


@dataclass(frozen=True)
class Gap:
    parent: str | None
    route: int | None
    reason: str
    reference: str | None = None
    leads: tuple[str, ...] = ()


@dataclass(frozen=True)
class Search:
    condition: Condition
    event: str
    via: tuple[str, ...]
    leads: tuple[str, ...]
    omitted: int


@dataclass(frozen=True)
class Trail:
    status: str
    addresses: tuple[Address, ...]
    gaps: tuple[Gap, ...]
    searches: tuple[Search, ...]
    steps: int
    truncated: bool


def _links(view, allowed, readable):
    """功能名：寻找可继续查阅的事项。
    适用条件：上层限定了目标事项和作为起点的可读原件。
    子功能：依照明确标签或未归档的引用选每个事项的首个连接，按事项排序。
    不适用条件：不按相似度扩张范围，目标原件需另行检查可读性。
    """
    edges = {}
    for k in sorted(readable):
        n = view.live[k]
        for event in n.tags:
            if event in allowed:
                edges.setdefault(event, k)
        for ref in sorted(n.references):
            linked = view.live.get(ref)
            if linked and linked.event in allowed and not view.editions[ref].archived:
                edges.setdefault(linked.event, k)
    return tuple(sorted(edges.items()))


def trace(view, request, *, all_routes=False):
    """功能名：按事项查找缺口和线索。
    适用条件：宿主给定可访问事项，每步展开一条引用或检查一个事项上的条件。
    子功能：默认找到线索即满足查询，联想预览可继续查找其他可达事项以排除歧义。
    不适用条件：步数不计账本重放和处理时间，关联线索不能补足本事项的依据。
    """
    check(type(request) is Request and type(all_routes) is bool, "request")
    req = request
    addresses, gaps, searches = [], [], []
    steps = 0
    remaining = req.max_hits
    truncated = False
    witnesses = {}
    local = view.readable(req.event, witnesses=witnesses)
    headings = {
        r.note.id: r
        for r in view.history
        if r.note.event == req.event and not r.archived
    }
    # Projected lineage has already cut withdrawn/disabled predecessors. Do not
    # recover those links through the raw ledger or across an archived edition.
    replacements = {}
    for row in reversed(tuple(headings.values())):
        if row.predecessor in headings:
            k = row.note.id
            if k in local or k in replacements:
                replacements[row.predecessor] = replacements.get(k, k)

    counted = set()

    def leads(ids):
        """功能名：从本次查得的编号扣减命中额度。
        适用条件：编号已按本次查找要求排序。
        子功能：一般查找按次计数，多路径查找只在首次出现时计数，超额标记截断。
        不适用条件：不能以预算用尽推断其余路径没有结果。
        """
        nonlocal remaining, truncated
        if all_routes:
            # 多条路径仍各保留来源，只在首次遇到该编号时计入命中额度。
            selected = []
            for ident in ids:
                if ident not in counted:
                    if not remaining:
                        truncated = True
                        continue
                    counted.add(ident)
                    remaining -= 1
                selected.append(ident)
            return tuple(selected)
        selected = tuple(ids[:remaining])
        remaining -= len(selected)
        truncated |= len(selected) < len(ids)
        return selected

    todo = deque((None, None, k) for k in req.targets)
    expanded = set()
    while todo and steps < req.max_steps:
        parent, route, k = todo.popleft()
        steps += 1
        if k not in headings:
            # Do not reveal a missing edition, foreign event, archive or disabled part.
            gaps.append(Gap(parent, route, "unavailable"))
            continue
        row = headings[k]
        if row.state != "live":
            candidate = replacements.get(k)
            gaps.append(
                Gap(
                    parent, route, row.state, k, leads([candidate] if candidate else [])
                )
            )
            continue
        if k in expanded:
            continue
        expanded.add(k)
        if k in local:
            via = witnesses.get(k, ())
            addresses.append(Address(k, via))
            todo.extend((k, None, ref) for ref in via)
            continue
        proof = view.proofs[k]
        if proof.objections:
            # A grounded objection is a lead for owner review, never an
            # automatically usable premise. Keep event and archive boundaries.
            matched = [
                x
                for x in proof.objections
                if x in headings
                and x in view.live
                and (
                    view.live[x].root
                    or any(local.issuperset(path) for path in view.live[x].paths)
                )
            ]
            gaps.append(Gap(parent, route, "challenged", k, leads(matched)))
        elif k in view.blocked or not row.note.paths:
            gaps.append(Gap(parent, route, "unverified", k))
        else:
            # A cycle without roots can have no missing leaf at all.
            gaps.append(Gap(parent, route, "no_route", k))
            for i, path in enumerate(row.note.paths, 1):
                todo.extend((k, i, ref) for ref in path)
    truncated |= bool(todo)

    # Breadth first. A second event is opened only for an unresolved condition.
    pending = list(req.conditions)
    if not pending:
        # A superseded title is only a search hint. A hidden old edition supplies
        # no terms. A confirmed successor above is already the more precise lead.
        for gap in gaps:
            if gap.reason == "superseded" and not gap.leads and gap.reference:
                old = headings[gap.reference].note
                hint = Condition(old.title, old.part, old.kind)
                if hint not in pending and len(pending) < 16:
                    pending.append(hint)
    searched = bool(pending)
    permitted = set(req.related)
    queue = deque([(req.event, ())])
    seen = {req.event}
    while pending and queue and steps < req.max_steps:
        event, via = queue.popleft()
        eligible = local if not via else view.readable(event)
        for condition in tuple(pending):
            if steps == req.max_steps:
                truncated = True
                break
            steps += 1
            matches = [k for k in sorted(eligible) if condition.matches(view.live[k])]
            matches.sort(
                key=lambda k: (view.live[k].root, view.live[k].occurred), reverse=True
            )
            found = leads(matches)
            searches.append(
                Search(condition, event, via, found, len(matches) - len(found))
            )
            if found and not all_routes:
                pending.remove(condition)
        if pending and permitted - seen:
            bridges = eligible
            if not via:
                bridges |= expanded & view.readable()
            for other, bridge in _links(view, permitted - seen, bridges):
                if len(via) >= req.max_depth:
                    truncated = True
                    break
                seen.add(other)
                queue.append((other, (*via, bridge)))
    truncated |= bool(pending and queue)
    status = (
        "limit"
        if truncated
        else "gaps"
        if gaps or pending
        else "leads"
        if searched
        else "located"
    )
    return Trail(
        status, tuple(addresses), tuple(gaps), tuple(searches), steps, truncated
    )
