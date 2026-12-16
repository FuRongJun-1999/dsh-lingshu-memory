"""Explicit, replaceable part readers. Plugins only propose rankings within their own view."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from types import MappingProxyType
from typing import Protocol

from framework.review_bundle import Budget, Node, read_bundle

from .ledger import Store, check_batch, original_key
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
    subject: str | None = None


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
    candidate_only: bool = False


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
    # Review material is never returned as ordinary usable evidence.
    disputes: int = 0
    reviews: tuple[tuple[Hit, ...], ...] = ()
    evidence_count: int = 0
    duplicates: int = 0
    weak: int = 0
    review_limited: bool = False
    ranked: int = 0
    review_outside: bool = False


@dataclass(frozen=True)
class Selection:
    """An owner-side narrowing of one projection. Never a grant to read."""

    view: View
    ids: frozenset[str]

    def __post_init__(self):
        check(
            type(self.view) is View
            and type(self.ids) is frozenset
            and self.ids <= self.view.editions.keys(),
            "selection",
        )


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
                and callable(r.rank)
                and (
                    getattr(r, "review_rank", None) is None or callable(r.review_rank)
                ),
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


def document(n, subject=None):
    return Document(
        n.id,
        n.kind,
        n.title,
        n.body,
        n.event,
        n.tags,
        n.occurred,
        n.due,
        n.role,
        subject,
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

    def focus(self, view, phrase):
        """Select a named exception only when the phrase identifies one scope."""
        if view.horizon.subject is not None or not phrase:
            return view
        names = {
            row.subject
            for row in view.history
            if row.subject and row.state == "conditional" and row.subject in phrase
        }
        if not names:
            return view
        if len(names) > 1:
            return None
        focused = self.snapshot(replace(view.horizon, subject=next(iter(names))))
        check(focused.head == view.head, "stale_snapshot")
        return focused

    def in_view(self, part, query, view, *, slot=None, within=None):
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
        if slot is None:
            view = self.focus(view, query.phrase)
            if view is None:
                return Result("review")
        # Bind the selection to the *focused* horizon, including objections
        # and disabled readers. A stale filter must never widen the search.
        if within is not None:
            check(type(within) is Selection and within.view is view, "selection")
        # A same-event leaf can only cite evidence grounded within that
        # event. Apply this before any ranking or per-leaf limit.
        eligible = (
            view.readable(query.phrase)
            if slot is not None and slot.same_event
            else view.readable()
        )
        docs, pending, enabled_groups = {}, {}, {}
        review_rank = getattr(reader, "review_rank", None)
        for row in view.history:
            n = row.note
            if within is not None and n.id not in within.ids:
                continue
            if n.part != part or (
                not query.history and (row.archived or row.state != "live")
            ):
                continue
            pool = docs
            if not query.inspect and n.id not in eligible:
                # Third party rankers keep their original, readable-only input.
                # Opt-in review is isolated from normal ranking and task slots.
                group = view.disputes.get(n.id)
                if slot or not group or review_rank is None:
                    continue
                if group not in enabled_groups:
                    enabled_groups[group] = group <= view.live.keys()
                if not enabled_groups[group]:
                    continue
                pool = pending
            if slot and not slot.accepts(n, query.phrase):
                continue
            if n.kind not in reader.kinds:
                return Result("invalid")
            pool[n.id] = document(n, row.subject)
        try:
            proposals = (
                _propose(reader.rank, query, docs, view.horizon)
                if docs or within is None
                else ()
            )
            if pending:
                proposals += _propose(review_rank, query, pending, view.horizon)
                docs.update(pending)
        except Exception:  # noqa: BLE001 - isolate failures at the trusted plugin boundary
            # Do not expose arbitrary code's error string or partial results.
            return Result("invalid")
        self.validate(view)
        return replace(_select(view, query, docs, proposals, within), ranked=len(docs))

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
                if result.status in ("paused", "budget", "review")
                else result.status
            )
            return state, result.hits

        parts = read_bundle(nodes, budget, visit, units=tuple(slots))
        if view is not None:
            self.validate(view)
        return parts, tuple(receipts)


def _propose(ranker, query, docs, horizon):
    proposals = ranker(query.phrase, tuple(docs.values()), horizon.valid_at)
    check(type(proposals) is tuple and len(proposals) <= len(docs), "proposal")
    seen = set()
    for r in proposals:
        check(
            type(r) is Match
            and key(r.id)
            and r.id in docs
            and r.id not in seen
            and number(r.score)
            and type(r.candidate_only) is bool,
            "proposal",
        )
        seen.add(r.id)
    return proposals


def _select(view, query, docs, proposals, within=None):
    """Classify candidates, then budget whole disputes and ordinary evidence."""
    ranked = sorted(proposals, key=lambda m: m.id)
    ranked.sort(
        key=lambda m: (not m.candidate_only, m.score, docs[m.id].occurred), reverse=True
    )
    scores = {m.id: m.score for m in ranked}
    candidates = {m.id for m in ranked if m.candidate_only}
    hits = []
    reviews = []
    selected = set()
    copies = set()
    groups = set()
    limited = outside = False
    charged = omitted = used = duplicates = 0
    for match in ranked:
        k = match.id
        group = view.disputes.get(k)
        if group:
            if group in groups:
                continue
            groups.add(group)
            # Do not export another shelf's content, identifiers or sizes.
            visible = group.intersection(docs)
            limited |= visible != group
            outside |= within is not None and not group <= within.ids
            if not query.inspect and visible != group:
                omitted += len(visible)
                continue
            keys_in_unit = [k, *sorted(visible - {k})]
        else:
            if not query.inspect:
                if k in candidates:
                    continue
                row = view.editions[k]
                n = row.note
                if n.root and not n.against:
                    # Collapse only interchangeable editions. A different view of
                    # this source still has its own address and reading cost.
                    signature = original_key(row)
                    if signature in copies:
                        duplicates += 1
                        continue
                    copies.add(signature)
            keys_in_unit = [k]
        size = len(keys_in_unit)
        if charged + size > query.limit:
            limited |= bool(group)
            omitted += size
            continue
        cost = sum(len(docs[ref].body.encode("utf8")) for ref in keys_in_unit)
        if used + cost > query.max_bytes:
            limited |= bool(group)
            omitted += size
            continue
        unit = []
        for ref in keys_in_unit:
            proof = view.proofs.get(ref)
            use = proof.use if proof else view.editions[ref].state
            if group:
                use = "review"
            elif ref in candidates:
                use = "candidate"
            elif use == "ready":
                selected.add(ref)
            unit.append(
                Hit(
                    docs[ref],
                    proof.belief if proof else "unknown",
                    use,
                    scores.get(ref, 0),
                )
            )
        if group and not query.inspect:
            reviews.append(tuple(unit))
        else:
            hits.extend(unit)
        charged += size
        used += cost
    weak = len(candidates - view.disputes.keys())
    if not ranked:
        status = "unknown"
    elif not hits and (groups or weak and not omitted):
        status = "review"
    elif not hits:
        status = "budget"
    elif omitted or groups and not query.inspect:
        status = "partial"
    else:
        status = "found"
    return Result(
        status,
        tuple(hits),
        charged + omitted + duplicates + (0 if query.inspect else weak),
        used,
        omitted,
        disputes=len(groups),
        reviews=tuple(reviews),
        evidence_count=len(view.direct_sources(selected)),
        duplicates=duplicates,
        weak=weak,
        review_limited=limited,
        review_outside=outside,
    )
