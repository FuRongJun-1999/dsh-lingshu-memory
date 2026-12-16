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
    """Least fixed point, not a recursive walk. Each supported id is published at most once."""
    pending = defaultdict(list)
    missing = {}
    queue = deque(seeds)
    for id, n in notes.items():
        if id in blocked:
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
    """Connected sets of current, grounded counterclaims, in either direction."""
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
            if not n.complete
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
            elif votes or supported:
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
        groups = defaultdict(dict)
        for k, n in self._eligible.items():
            groups[n.event][k] = n
        return MappingProxyType(
            {k: MappingProxyType(group) for k, group in groups.items()}
        )

    @cached_property
    def _retrievable(self):
        if len(self._eligible) == len(self.ready):
            return self.ready
        return closure(self._eligible)

    def readable(self, event=None, *, witnesses=None):
        """Ground complete routes again using only retrievable originals.

        An archive does not refute a claim. The owner's full proof can still
        stand while a task has no route it may take into the next session.
        Retain global objections and ledger order even when narrowing the task.
        """
        if event is None and witnesses is None:
            return self._retrievable
        pool = self._eligible if event is None else self._events.get(event, {})
        return closure(pool, witnesses=witnesses)

    def direct_sources(self, ids):
        """Count distinct declared originals in this delivery, never extra votes from views."""
        readable = self.readable()
        return frozenset(
            self.live[k].source for k in ids if k in readable and self.live[k].root
        )

    def lost(self, removed: frozenset[str], *, require_readable=False):
        """Fixed policy, fixed objections. Removing evidence cannot restore a blocked assertion."""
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
