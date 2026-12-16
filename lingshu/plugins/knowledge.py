"""Live knowledge pages projected from the library. No floating citations or second store."""

from __future__ import annotations

from dataclasses import asdict, dataclass

from ..kernel import Change, Horizon, Note
from ..kernel.ledger import digest
from ..kernel.model import check, key, keys, text
from . import levels


@dataclass(frozen=True)
class Draft:
    event: str
    title: str
    body: str
    paths: tuple[tuple[str, ...], ...]
    previous: str | None = None
    max_bytes: int = 32768

    def __post_init__(self):
        check(
            text(self.event, 96) and text(self.title, 96) and text(self.body, 16000),
            "content",
        )
        check(self.previous is None or key(self.previous), "target")
        check(
            type(self.paths) is tuple
            and 1 <= len(self.paths) <= 16
            and all(p and keys(p, 16) for p in self.paths)
            and len({frozenset(p) for p in self.paths}) == len(self.paths)
            and len(self.ids) <= 16
            and self.previous not in self.ids,
            "paths",
        )
        check(type(self.max_bytes) is int and 0 <= self.max_bytes <= 262144, "budget")

    @property
    def ids(self):
        return tuple(dict.fromkeys(k for path in self.paths for k in path))


@dataclass(frozen=True)
class Preview:
    status: str
    packet: levels.Packet | None = None
    fingerprint: str | None = None


@dataclass(frozen=True)
class Route:
    state: str
    # A blank reference does not identify a withdrawn source, another event or an absent reader.
    refs: tuple[str | None, ...]
    roots: tuple[str, ...]
    distinct_sources: int


@dataclass(frozen=True)
class Entry:
    id: str
    revision: int
    previous: str | None
    category: str
    status: str
    routes: tuple[Route, ...]
    added: tuple[str, ...]
    removed: tuple[str, ...]


def _entry(n):
    return (
        n.part == "library"
        and n.kind == "claim"
        and n.role == "review"
        and bool(n.paths)
    )


def preview(view, draft):
    """Verify the union of *all* proposed alternatives, even if one alone would suffice."""
    check(type(draft) is Draft, "draft")
    if ("library", "claim") not in view.enabled:
        return Preview("unavailable")
    if draft.previous:
        old = view.live.get(draft.previous)
        if (
            not old
            or not _entry(old)
            or old.event != draft.event
            or view.editions[old.id].archived
        ):
            return Preview("stale_target")
    # New editions cite exact originals. Do not copy the witness of an intermediary
    # into a claim and thereby silently drop that intermediary's own assumptions.
    eligible = view.readable(draft.event)
    if any(k not in eligible or not view.live[k].root for k in draft.ids):
        return Preview("original_required")
    packet = levels.collect(
        view,
        levels.Request(draft.event, draft.ids, "evidence", max_bytes=draft.max_bytes),
    )
    if packet.status != "ready":
        return Preview(packet.status)
    return Preview("review", packet, digest([asdict(draft), asdict(packet)]))


def publish(engine, draft, *, expected, token, now, fingerprint):
    """A human confirms the wording. The code checks provenance, not semantic entailment."""
    check(key(token), "stamp")
    view = engine.snapshot(Horizon(now, now))
    check(view.head == expected, "stale_snapshot")
    proposal = preview(view, draft)
    check(
        proposal.status == "review" and proposal.fingerprint == fingerprint,
        "unreviewed",
    )
    k = "knowledge-" + digest([token, fingerprint])[:32]
    n = Note(
        k,
        "library",
        "claim",
        draft.title,
        draft.body,
        draft.event,
        now,
        k,
        role="review",
        paths=draft.paths,
    )
    change = Change("change" if draft.previous else "add", draft.previous, n)
    return engine.submit((change,), expected=expected, token=token, known=now)


def _status(n, readable):
    if n.id not in readable:
        return "review"
    if all(readable.issuperset(path) for path in n.paths):
        return "grounded"
    return "alternative"


@dataclass(frozen=True)
class Followup:
    id: str
    status: str
    usable: int
    total: int


def pending(view):
    """Active published knowledge only. No need to read bodies or expose stale ids."""
    scopes = {}
    result = []
    for row in reversed(view.history):
        n = row.note
        if row.archived or row.state != "live" or not _entry(n):
            continue
        if n.event not in scopes:
            scopes[n.event] = view.readable(n.event)
        available = scopes[n.event]
        status = _status(n, available)
        if status != "grounded":
            # Count intact sets of premises independently of objections to the entry itself.
            valid = sum(available.issuperset(path) for path in n.paths)
            result.append(Followup(n.id, status, valid, len(n.paths)))
    result.sort(key=lambda item: item.status != "review")
    return tuple(result)


def page(view, event):
    """One event, most recent first. Project again on each read, including expiry without writes."""
    check(text(event, 96), "event")
    witnesses = {}
    readable = view.readable(event, witnesses=witnesses)
    visible = {
        r.note.id: r for r in view.history if r.note.event == event and not r.archived
    }

    def path_info(path):
        refs = tuple(k if k in visible else None for k in path)
        if any(k not in readable for k in path):
            reason = (
                "challenged"
                if any(
                    k in visible and k in view.proofs and view.proofs[k].objections
                    for k in path
                )
                else "incomplete"
            )
            return Route(reason, refs, (), 0)
        seen = set()
        pending = list(path)
        roots = set()
        while pending:
            k = pending.pop()
            if k in seen:
                continue
            seen.add(k)
            if k in witnesses:
                pending.extend(witnesses[k])
            else:
                roots.add(k)
        return Route(
            "clear",
            refs,
            tuple(sorted(roots)),
            len({view.live[k].source for k in roots}),
        )

    result = []
    for row in reversed(tuple(visible.values())):
        n = row.note
        if (
            n.part != "library"
            or not n.paths
            or n.kind not in ("claim", "method", "goal")
        ):
            continue
        prior = visible.get(row.predecessor)
        before = prior.note.references & visible.keys() if prior else set()
        current = n.references & visible.keys()
        routes = ()
        status = row.state
        if row.state == "live":
            routes = tuple(path_info(path) for path in n.paths)
            status = _status(n, readable)
        result.append(
            Entry(
                n.id,
                row.revision,
                prior.note.id if prior else None,
                "entry" if _entry(n) else "candidate",
                status,
                routes,
                tuple(sorted(current - before)),
                tuple(sorted(before - current)),
            )
        )
    return tuple(result)
