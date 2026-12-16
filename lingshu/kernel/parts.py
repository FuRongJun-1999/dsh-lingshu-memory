"""Explicit, replaceable part readers. Plugins only propose rankings within their own view."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from types import MappingProxyType
from typing import Protocol

from framework.review_bundle import Budget, Node, read_bundle

from .ledger import Store, check_batch
from .model import Horizon, Scope, check, key, keys, number, text
from .proof import View


@dataclass(frozen=True)
class Document:
    id: str
    kind: str
    title: str
    body: str
    event: str
    tags: tuple[str, ...]
    occurred: datetime
    due: datetime | None
    role: str


@dataclass(frozen=True)
class Query:
    phrase: str
    limit: int = 6
    max_bytes: int = 4096
    inspect: bool = False
    history: bool = False

    def __post_init__(self):
        check(
            type(self.phrase) is str and (not self.phrase or text(self.phrase, 256)),
            "query",
        )
        check(
            type(self.limit) is int
            and 0 <= self.limit <= 100
            and type(self.max_bytes) is int
            and 0 <= self.max_bytes <= 262144,
            "budget",
        )
        check(
            type(self.inspect) is bool
            and type(self.history) is bool
            and (not self.history or self.inspect),
            "query",
        )


@dataclass(frozen=True)
class Slot:
    """A leaf may require a real observation or method, not just an adjacent title."""

    key: str
    part: str
    kinds: tuple[str, ...] = ()
    origins: tuple[str, ...] = ()
    same_event: bool = False

    def __post_init__(self):
        check(
            key(self.key)
            and self.key != "group"
            and key(self.part)
            and self.part != "group"
            and keys(self.kinds)
            and keys(self.origins)
            and type(self.same_event) is bool,
            "slot",
        )

    def accepts(self, n, phrase):
        return (
            (not self.kinds or n.kind in self.kinds)
            and (not self.origins or n.origin in self.origins)
            and (not self.same_event or n.event == phrase)
        )


@dataclass(frozen=True)
class Plan:
    nodes: tuple[Node, ...]
    slots: tuple[Slot, ...]

    def __post_init__(self):
        check(
            type(self.slots) is tuple
            and all(type(s) is Slot for s in self.slots)
            and keys(tuple(s.key for s in self.slots)),
            "slots",
        )


@dataclass(frozen=True)
class Match:
    id: str
    score: float


@dataclass(frozen=True)
class Hit:
    document: Document
    belief: str
    use: str
    score: float


class Reader(Protocol):
    api: int
    part: str
    label: str
    kinds: tuple[str, ...]

    def rank(
        self, phrase: str, candidates: tuple[Document, ...], at: datetime
    ) -> tuple[Match, ...]: ...


@dataclass(frozen=True)
class Result:
    status: str
    hits: tuple[Hit, ...] = ()
    matched: int = 0
    bytes_used: int = 0
    omitted: int = 0


class Registry:
    """Installed readers are trusted Python. Record content can never name code to import."""

    def __init__(self, readers: tuple[Reader, ...]):
        check(type(readers) is tuple and len(readers) <= 32, "plugin")
        slots = {}
        for r in readers:
            check(
                all(hasattr(r, k) for k in ("api", "part", "label", "kinds", "rank")),
                "plugin",
            )
            check(
                type(r.api) is int
                and r.api == 1
                and key(r.part)
                and r.part != "group"
                and text(r.label, 40)
                and keys(r.kinds)
                and r.kinds
                and callable(r.rank),
                "plugin",
            )
            names = getattr(r, "kind_labels", ())
            check(
                type(names) is tuple
                and all(
                    type(pair) is tuple
                    and len(pair) == 2
                    and pair[0] in r.kinds
                    and text(pair[1], 40)
                    for pair in names
                )
                and len(dict(names)) == len(names),
                "plugin_labels",
            )
            check(r.part not in slots, "duplicate_part")
            slots[r.part] = r
        self.readers = MappingProxyType(slots)
        self.enabled = frozenset((r.part, k) for r in readers for k in r.kinds)

    def replace(self, reader):
        check(reader.part in self.readers, "unknown_part")
        return Registry(
            tuple(reader if k == reader.part else r for k, r in self.readers.items())
        )

    def subset(self, names):
        check(
            type(names) is tuple and keys(names) and set(names) <= self.readers.keys(),
            "unknown_part",
        )
        return Registry(tuple(self.readers[k] for k in names))


def document(n):
    return Document(
        n.id, n.kind, n.title, n.body, n.event, n.tags, n.occurred, n.due, n.role
    )


class Engine:
    """Local owner operations. One already-bound scope per engine. No implicit output grants."""

    def __init__(self, store: Store, scope: Scope, registry: Registry, *, paused=False):
        check(type(scope) is Scope and store.scope == scope, "scope")
        check(type(registry) is Registry and type(paused) is bool, "configuration")
        self.scope = scope
        self.registry = registry
        self.store = store
        self.paused = paused

    def _load(self):
        check(not self.paused, "paused")
        log = self.store.read()
        check(log.scope == self.scope, "scope")
        return log

    def snapshot(self, horizon):
        check(type(horizon) is Horizon, "horizon")
        return View(self._load(), horizon, self.registry.enabled)

    def submit(self, changes, *, expected, token, known):
        check(not self.paused, "paused")
        check(self.store.scope == self.scope, "scope")
        check_batch(changes)
        targets = {c.target for c in changes if c.target}
        external = set()
        for ch in changes:
            if ch.note:
                external.update(ch.note.references)
                reader = self.registry.readers.get(ch.note.part)
                check(
                    reader is not None and ch.note.kind in reader.kinds,
                    "unsupported_kind",
                )
        external.difference_update(c.note.id for c in changes if c.note)
        if targets or external:
            log = self._load()
            # Unknown or disabled editions cannot be addressed indirectly. Ledger.append
            # checks the expected head again and handles duplicate retries atomically.
            allowed = {
                c.note.id
                for commit in log.commits
                for c in commit.changes
                if c.note and (c.note.part, c.note.kind) in self.registry.enabled
            }
            check(targets <= allowed, "missing_target")
            check(external <= allowed, "missing_reference")
        return self.store.write(changes, expected=expected, token=token, known=known)

    def search(self, part, query, horizon):
        check(key(part) and type(query) is Query and type(horizon) is Horizon, "query")
        if self.paused:
            return Result("paused")
        if not query.limit or not query.max_bytes:
            return Result("budget")
        if part not in self.registry.readers:
            return Result("unavailable")
        return self.in_view(part, query, self.snapshot(horizon))

    def validate(self, view):
        check(
            view.scope == self.scope and view.enabled == self.registry.enabled,
            "scope",
        )
        check(self._load().head == view.head, "stale_snapshot")

    def in_view(self, part, query, view, *, slot=None):
        check(key(part) and type(query) is Query and type(view) is View, "query")
        check(slot is None or type(slot) is Slot and slot.part == part, "slot")
        check(
            view.scope == self.scope and view.enabled == self.registry.enabled,
            "scope",
        )
        if self.paused:
            return Result("paused")
        if not query.limit or not query.max_bytes:
            return Result("budget")
        reader = self.registry.readers.get(part)
        if reader is None:
            return Result("unavailable")
        self.validate(view)
        # A same-event leaf can only cite evidence grounded within that
        # event. Apply this before any ranking or per-leaf limit.
        eligible = (
            view.readable(query.phrase)
            if slot is not None and slot.same_event
            else view.readable()
        )
        docs = {}
        for row in view.history:
            n = row.note
            if n.part != part or (
                not query.history and (row.archived or row.state != "live")
            ):
                continue
            if not query.inspect and n.id not in eligible:
                continue
            if slot and not slot.accepts(n, query.phrase):
                continue
            if n.kind not in reader.kinds:
                return Result("invalid")
            docs[n.id] = document(n)
        try:
            proposals = reader.rank(
                query.phrase, tuple(docs.values()), view.horizon.valid_at
            )
            check(type(proposals) is tuple and len(proposals) <= len(docs), "proposal")
            seen = set()
            for r in proposals:
                check(
                    type(r) is Match
                    and key(r.id)
                    and r.id in docs
                    and r.id not in seen
                    and number(r.score),
                    "proposal",
                )
                seen.add(r.id)
        except Exception:  # noqa: BLE001 - isolate failures at the trusted plugin boundary
            # Do not expose arbitrary code's error string or partial results.
            return Result("invalid")
        self.validate(view)
        matches = sorted(proposals, key=lambda r: r.id)
        matches.sort(key=lambda r: (r.score, docs[r.id].occurred), reverse=True)
        selected = []
        used = 0
        for hit in matches:
            doc = docs[hit.id]
            cost = len(doc.body.encode("utf8"))
            if len(selected) >= query.limit:
                break
            if used + cost > query.max_bytes:
                continue
            used += cost
            proof = view.proofs.get(doc.id)
            selected.append(
                Hit(
                    doc,
                    proof.belief if proof else "unknown",
                    proof.use if proof else view.editions[doc.id].state,
                    hit.score,
                )
            )
        skipped = len(matches) - len(selected)
        status = (
            "unknown"
            if not matches
            else "budget"
            if not selected
            else "partial"
            if skipped
            else "found"
        )
        return Result(status, tuple(selected), len(matches), used, skipped)

    def bundle(
        self,
        nodes: tuple[Node, ...] | Plan,
        budget: Budget,
        query: Query,
        horizon: Horizon,
        *,
        expected=None,
    ):
        check(type(query) is Query and not query.inspect, "owner_only")
        if type(nodes) is Plan:
            slots = {s.key: s for s in nodes.slots}
            nodes = nodes.nodes
        else:
            slots = {k: Slot(k, k) for k in self.registry.readers}
        view = None
        receipts = []
        left = query.max_bytes
        remaining = query.limit

        def visit(slot_id):
            nonlocal view, left, remaining
            slot = slots[slot_id]
            unit = slot.part
            if (
                self.paused
                or not left
                or not remaining
                or unit not in self.registry.readers
            ):
                reason = (
                    "paused"
                    if self.paused
                    else "unavailable"
                    if unit not in self.registry.readers
                    else "budget"
                )
                result = Result(reason)
            else:
                if view is None:
                    view = self.snapshot(horizon)
                    check(expected is None or view.head == expected, "stale_snapshot")
                result = self.in_view(
                    unit, Query(query.phrase, 1, left), view, slot=slot
                )
            receipts.append((unit, result))
            left -= result.bytes_used
            remaining -= len(result.hits)
            state = (
                "found"
                if result.hits
                else "unavailable"
                if result.status in ("paused", "budget")
                else result.status
            )
            return state, result.hits

        parts = read_bundle(nodes, budget, visit, units=tuple(slots))
        if view is not None:
            self.validate(view)
        return parts, tuple(receipts)
