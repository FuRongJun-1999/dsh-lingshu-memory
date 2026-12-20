"""Optional owner feedback. Reorder a verified window without creating or promoting facts."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta

from ..kernel import Change, Feeling, Horizon, Note, Query
from ..kernel.ledger import digest
from ..kernel.model import check, key
from .matching import clean


@dataclass(frozen=True)
class Signal:
    id: str
    target: str
    preference: int
    deviation: float | None
    expires: datetime
    factor: float


def _binding(view, target):
    row = view.editions[target]
    return digest([asdict(view.scope), row.revision, asdict(row.note)])


def active(view):
    """The control's body contains an edition id, never text copied from its target."""
    if ("contacts", "attention") not in view.enabled:
        return ()
    available = view.readable()
    out = {}
    for row in view.controls:
        n = row.note
        k = n.body
        if (
            (n.part, n.kind) != ("contacts", "attention")
            or row.state != "live"
            or row.archived
            or k not in available
            or n.title not in ("-1", "0", "1")
            or n.until is None
            or view.live[k].event != n.event
            or view.live[k].role == "duty"
            or n.source != _binding(view, k)
        ):
            continue
        days = max(0, (view.horizon.valid_at - n.occurred).total_seconds() / 86400)
        preference = int(n.title)
        deviation = n.feeling.deviation
        # Two time scales. An expression on behalf of another person is never substituted.
        factor = (
            1
            + 0.12 * preference * 2 ** (-days / 14)
            + 0.06 * (deviation or 0) * 2 ** (-days)
        )
        out[k] = Signal(n.id, k, preference, deviation, n.until, round(factor, 8))
    return tuple(out.values())


def record(
    engine, *, target, preference, deviation, days, expected, token, now, previous=None
):
    check(
        type(preference) is int
        and preference in (-1, 0, 1)
        and type(days) is int
        and 1 <= days <= 365,
        "feedback",
    )
    feeling = Feeling(deviation)
    check(preference or deviation, "no_effect")
    view = engine.snapshot(Horizon(now, now))
    check(view.head == expected, "stale_snapshot")
    check(("contacts", "attention") in view.enabled, "unavailable")
    check(key(target) and target in view.readable(), "missing_target")
    note = view.live[target]
    check(note.role != "duty", "protected")
    old = next((s.id for s in active(view) if s.target == target), None)
    check(old == previous, "stale_target")
    check(key(token), "stamp")
    id = "attention-" + digest([view.head, target, token])[:32]
    setting = Note(
        id,
        "contacts",
        "attention",
        str(preference),
        target,
        note.event,
        now,
        _binding(view, target),
        role="control",
        complete=False,
        feeling=feeling,
        until=now + timedelta(days=days),
    )
    return engine.submit(
        (Change("change" if old else "add", old, setting),),
        expected=expected,
        token=token,
        known=now,
    )


def clear(engine, *, id, expected, token, now):
    view = engine.snapshot(Horizon(now, now))
    check(view.head == expected, "stale_snapshot")
    check(
        key(id)
        and any(
            r.note.id == id
            and r.note.part == "contacts"
            and r.note.kind == "attention"
            and r.state == "live"
            for r in view.controls
        ),
        "missing_target",
    )
    return engine.submit(
        (Change("withdraw", id),), expected=expected, token=token, known=now
    )


@dataclass(frozen=True)
class Position:
    id: str
    before: int
    after: int
    score: float
    factor: float
    fixed: bool


def order(view, phrase, hits):
    """Freeze exact titles and duties. No movement across those boundaries."""
    signals = {s.target: s.factor for s in active(view)}
    readable = view.readable()
    check(
        len({h.document.id for h in hits}) == len(hits)
        and all(h.document.id in readable for h in hits),
        "selection",
    )
    ordered = []
    group = []

    def flush():
        ordered.extend(sorted(group, key=lambda row: -(row.score * row.factor)))
        group.clear()

    for i, hit in enumerate(hits, 1):
        k = hit.document.id
        n = view.live[k]
        fixed = n.role == "duty" or clean(n.title) == clean(phrase)
        row = Position(k, i, 0, hit.score, 1.0 if fixed else signals.get(k, 1.0), fixed)
        if fixed:
            flush()
            ordered.append(row)
        else:
            group.append(row)
    flush()
    return tuple(
        Position(row.id, row.before, i, row.score, row.factor, row.fixed)
        for i, row in enumerate(ordered, 1)
    )


def compare(engine, view, *, phrase, limit=50, max_bytes=262144):
    """Compare the same per-reader window. Return addresses only. No history/inspection mode."""
    query = Query(phrase, limit, max_bytes)
    check(bool(phrase), "query")
    if limit and max_bytes and not engine.paused:
        engine.validate(view)
        view = engine.focus(view, phrase)
        if view is None:
            return {
                "ranking": [],
                "omitted": 0,
                "bytes_used": 0,
                "subject": None,
                "ambiguous": True,
                "disputed": False,
                "weak": 0,
            }
    results = [engine.in_view(part, query, view) for part in engine.registry.readers]
    check(all(r.status != "invalid" for r in results), "invalid")
    hits = [h for r in results for h in r.hits]
    hits.sort(key=lambda h: -h.score)
    ranking = order(view, phrase, hits)
    engine.validate(view)
    return {
        "ranking": [asdict(p) for p in ranking],
        "subject": view.horizon.subject,
        "ambiguous": False,
        "disputed": any(r.disputes for r in results),
        "weak": sum(r.weak for r in results),
        "omitted": sum(r.omitted for r in results),
        "bytes_used": sum(r.bytes_used for r in results),
    }
