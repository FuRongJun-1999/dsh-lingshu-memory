"""Grounded AND / OR proofs. Positive derivation, objections and use remain separate."""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from functools import cached_property
from types import MappingProxyType

from .ledger import Ledger, original_key, project
from .model import Horizon, check


@dataclass(frozen=True)
class Route:
    refs: tuple[str, ...]
    missing: tuple[str, ...]
    challenged: tuple[str, ...]

    @property
    def state(self):
        """功能名：说明一条论证路线的状态。
        适用条件：已算出缺失项与受质疑项。
        子功能：先报告缺项，再报告质疑，两者皆无才标明畅通。
        不适用条件：只描述这一路线，不能代替结论的可用性判断。
        """
        return (
            "missing" if self.missing else "challenged" if self.challenged else "clear"
        )


@dataclass(frozen=True)
class Proof:
    belief: str
    use: str
    routes: tuple[Route, ...]
    objections: tuple[str, ...]


def closure(notes, blocked=frozenset(), seeds=(), *, witnesses=None):
    """功能名：从有根的依据推导可达结论。
    适用条件：已知记录集合，可选禁用项、初始已知项和路径记录表。
    子功能：逐组累计已满足条件，任一组齐备即可继续推导，按首次完成次序保存一条有根路径。
    不适用条件：不会让无根循环自证，不保证找到开销最小的路径。
    """
    pending = defaultdict(list)
    missing = {}
    queue = deque(seeds)
    for id, n in notes.items():
        if id in blocked or n.archive_only:
            continue
        if n.root:
            queue.append(id)
        for i, path in enumerate(n.paths):
            ref = (id, i)
            missing[ref] = len(path)
            for dep in path:
                pending[dep].append(ref)
    known = set()
    while queue:
        k = queue.popleft()
        if k in known:
            continue
        known.add(k)
        for ref in pending.get(k, ()):
            missing[ref] -= 1
            if not missing[ref]:
                # The first completed path is grounded in *previously* proved ids.
                # Choosing the first listed clear route afterwards can produce A ↔ B.
                if witnesses is not None:
                    witnesses.setdefault(ref[0], notes[ref[0]].paths[ref[1]])
                queue.append(ref[0])
    return frozenset(known)


def _disputes(objections, live, rows):
    """功能名：把当前相互关联的反证分为复核组。
    适用条件：已筛出有根据的反证及其目标，并保留当前有效记录。
    子功能：连接双方，把完全等价的原件副本纳入同一组，再按连通范围建立映射。
    不适用条件：不将同一来源的不同解释当成同一票，不自动判谁为真。
    """
    links = defaultdict(set)
    for target, challengers in objections.items():
        if target in live:
            links[target].update(challengers)
            for k in challengers:
                links[k].add(target)
    if links:
        # A fresh import id must not free an identical original from review.
        # Link each copy to one representative, without inventing directed votes.
        by_origin = {
            original_key(row): row.note.id
            for row in rows
            if row.note.id in links and row.note.root
        }
        for row in rows:
            n = row.note
            if n.id in live and n.root:
                other = by_origin.get(original_key(row))
                if other is not None and other != n.id:
                    links[other].add(n.id)
                    links[n.id].add(other)
    groups = {}
    for start in links:
        if start in groups:
            continue
        seen = {start}
        pending = [start]
        while pending:
            for k in links[pending.pop()]:
                if k not in seen:
                    seen.add(k)
                    pending.append(k)
        members = frozenset(seen)
        for k in members:
            groups[k] = members
    return MappingProxyType(groups)


class View:
    """Owner-only view. Never return this whole object to a part or external listener."""

    def __init__(
        self, ledger: Ledger, horizon: Horizon, enabled: frozenset[tuple[str, str]]
    ):
        """功能名：建立区分支持、反证与可用性的查询视图。
        适用条件：给定已复核账本、双时间截点和允许的部件种类。
        子功能：拆出管理记录，计算正向支持与当前反证，再判定用途、候选路径和反向依赖。
        不适用条件：完整视图留在持有人侧，不把另一部件的反证内容直接交给排序器。
        """
        self.scope = ledger.scope
        self.horizon = horizon
        self.head = ledger.head
        self.enabled = enabled
        projected = project(ledger, horizon)
        self.controls = tuple(
            row
            for row in projected
            if row.note.role == "control" and (row.note.part, row.note.kind) in enabled
        )
        rows = tuple(row for row in projected if row.note.role != "control")
        self.history = tuple(
            row for row in rows if (row.note.part, row.note.kind) in enabled
        )
        self.editions = MappingProxyType({e.note.id: e for e in self.history})
        # Disabling an optional reader cannot erase a known objection or correction.
        all_live = {e.note.id: e.note for e in rows if e.state == "live"}
        live = {k: n for k, n in all_live.items() if (n.part, n.kind) in enabled}
        self.live = MappingProxyType(live)
        positive = closure(live)
        objections = defaultdict(list)
        facts = {
            k: n
            for k, n in all_live.items()
            if n.origin in ("observed", "stated")
            and n.kind != "hypothesis"
            and n.complete
        }
        for id in sorted(closure(facts)):
            for target in all_live[id].against:
                objections[target].append(id)
        # Proof remains directional. Use is suspended on *both* sides, even
        # when a second shelf is disabled or an objection has been archived.
        self.disputes = _disputes(objections, all_live, rows)
        self.blocked = frozenset(self.disputes) | frozenset(
            k
            for k, n in live.items()
            if n.archive_only
            or not n.complete
            or n.kind == "hypothesis"
            or n.origin in ("imagined", "retold", "inferred")
        )
        witnesses = {}
        ready = closure(live, self.blocked, witnesses=witnesses)
        self.witnesses = MappingProxyType(witnesses)
        proofs = {}
        for id, n in live.items():
            supported = id in positive
            votes = tuple(objections.get(id, ()))
            if votes:
                belief = "conflict" if supported else "refuted"
            else:
                belief = "supported" if supported else "unknown"
            routes = tuple(
                Route(
                    p,
                    tuple(x for x in p if x not in positive),
                    tuple(x for x in p if x in positive and x not in ready),
                )
                for p in n.paths
            )
            if not n.complete:
                use = "incomplete"
            elif id in ready:
                use = "ready"
            elif n.archive_only or votes or supported:
                use = "review"
            else:
                use = "missing"
            proofs[id] = Proof(belief, use, routes, votes)
        self.proofs = MappingProxyType(proofs)
        self.ready = ready
        self.positive = positive
        # Reverse incidence permits local re-evaluation, including mutually recursive routes.
        reverse = defaultdict(set)
        for id, n in live.items():
            for path in n.paths:
                for dep in path:
                    reverse[dep].add(id)
        self._reverse = {k: frozenset(v) for k, v in reverse.items()}

    @cached_property
    def _eligible(self):
        """功能名：选出未归档的可用原件和结论。
        适用条件：同一视图已算出可用集合与归档标记。
        子功能：只保留当前有效、具备依据且未归档的条目。
        不适用条件：单项合格仍不保证其全部前提能在任务内读到。
        """
        return MappingProxyType(
            {
                k: n
                for k, n in self.live.items()
                if k in self.ready and not self.editions[k].archived
            }
        )

    @cached_property
    def _events(self):
        # One owner view has a fixed horizon. Index it once so a review of
        # many unrelated events does not rescan the entire journal per event.
        """功能名：按事项组织可调阅记录。
        适用条件：视图时间、范围和可用集合已固定。
        子功能：第一次需要时按事项名分组，保存只读映射供本视图后续查询。
        不适用条件：同名标题不能把其他事项的记录带入当前组。
        """
        groups = defaultdict(dict)
        for k, n in self._eligible.items():
            groups[n.event][k] = n
        return MappingProxyType(
            {k: MappingProxyType(group) for k, group in groups.items()}
        )

    @cached_property
    def _retrievable(self):
        """功能名：求出在当前归档状态下仍能取齐依据的集合。
        适用条件：任务未指定单一事项，不需要逐条返回依据路径。
        子功能：全部可用项都能读到时直接复用，否则从未归档的集合重新推导。
        不适用条件：可证明的历史结论不一定能交给下一场会话。
        """
        if len(self._eligible) == len(self.ready):
            return self.ready
        return closure(self._eligible)

    def readable(self, event=None, *, witnesses=None):
        """功能名：在当前事项内重查依据是否齐备。
        适用条件：可选指定事项，可选要求记录一套有根依据。
        子功能：没有额外要求时复用可读集合，否则在所选记录中重新计算推导并保留全局争议限制。
        不适用条件：不得借用事项外的原件补足缺口，也不把归档当作反证。
        """
        if event is None and witnesses is None:
            return self._retrievable
        pool = self._eligible if event is None else self._events.get(event, {})
        return closure(pool, witnesses=witnesses)

    @cached_property
    def conditional_subjects(self):
        """功能名：定位可能改变当前视图的适用对象。
        适用条件：尚未指定对象的查询。
        子功能：只登记本版可见且有条件的对象，供歧义检查。
        不适用条件：将条件对象用作登录者身份。
        """
        return frozenset(
            row.subject
            for row in self.history
            if row.subject and row.state == "conditional"
        )

    @cached_property
    def _filings(self):
        """功能名：按原件编号定位活跃编目。
        适用条件：本版已按部件和双时间投影管理记录。
        子功能：只登记仍在使用的编目卡，不读取其中的身份或用途作为许可。
        不适用条件：决定编目字段是否合法或用于事实证明。
        """
        links = defaultdict(list)
        for row in self.controls:
            if row.note.kind == "filing" and row.state == "live" and not row.archived:
                links[row.note.event].append(row.note.id)
        return {k: tuple(v) for k, v in links.items()}

    def required_originals(self, ids):
        """功能名：求一次检索应复核的原件集合。
        适用条件：结果及待复核组已按当前视图选出。
        子功能：沿可见的原始依据、反证、争议、前版和例外追溯，编目跟随目标，去重复和循环。
        不适用条件：由过滤条件切断证据链，或借依赖读出已撤回、未获知或停用部件的内容。
        """
        pending = list(ids)
        check(all(k in self.editions for k in pending), "selection")
        required, groups = set(), set()
        while pending:
            k = pending.pop()
            if k in required or k not in self.editions:
                continue
            row = self.editions[k]
            required.add(k)
            required.update(self._filings.get(k, ()))
            pending.extend(row.note.references)
            group = self.disputes.get(k)
            if group and group not in groups:
                groups.add(group)
                pending.extend(group)
            if row.predecessor:
                pending.append(row.predecessor)
            if row.override_of:
                pending.append(row.override_of)
            if k in self.proofs:
                pending.extend(self.proofs[k].objections)
        return required

    def direct_sources(self, ids):
        """功能名：按来源去重计算直接原件数。
        适用条件：一批编号已经通过当前视图选择。
        子功能：只数可读且可作起点的记录，按所声明的来源编号去重。
        不适用条件：派生结论不增票，不用计数推断事实可靠程度。
        """
        readable = self.readable()
        return frozenset(
            self.live[k].source for k in ids if k in readable and self.live[k].root
        )

    def lost(self, removed: frozenset[str], *, require_readable=False):
        """功能名：估算移除一组原件会失去哪部分成果。
        适用条件：固定当前视图、反证和治理规则，移除集合只含当前有效编号。
        子功能：按要求选择具备使用资格或可调阅的集合，沿反向引用定位影响区，保留外部支撑后重算替代路线。
        不适用条件：不修改账本，不能用撤去反证来推测受阻的结论会自动恢复。
        """
        check(
            type(removed) is frozenset and removed <= self.live.keys(), "outside_view"
        )
        check(type(require_readable) is bool, "selection")
        # A filed-away alternative can sustain a claim but cannot supply an
        # original to the next task. Re-evaluate each of those pools separately.
        available = self.readable() if require_readable else self.ready
        affected = set(removed & available)
        todo = list(affected)
        while todo:
            for target in self._reverse.get(todo.pop(), ()):
                if target not in affected and target in available:
                    todo.append(target)
                    affected.add(target)
        # Only grounded premises outside this region survive unconditionally.
        remaining = affected - removed
        graph = {k: self.live[k] for k in remaining}
        external = {
            dep
            for n in graph.values()
            for path in n.paths
            for dep in path
            if dep in available and dep not in affected
        }
        return frozenset(affected - closure(graph, seeds=external))
