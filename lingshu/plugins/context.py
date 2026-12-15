"""Owner-only context assembly from a named task and exact editions.

The host must supply the material actually present in this task's memory slot,
never a list of once-sent ids. No delivery, model call or external permission.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime

from ..kernel import Engine, Horizon, Scope
from ..kernel.ledger import canonical, digest
from ..kernel.model import check, keys, text


@dataclass(frozen=True)
class Request:
    scope: Scope
    event: str
    required: tuple[str, ...]
    optional: tuple[str, ...] = ()
    max_bytes: int = 4096
    max_tokens: int | None = None

    def __post_init__(self):
        check(type(self.scope) is Scope and text(self.event, 96), "scope")
        check(
            keys(self.required)
            and self.required
            and keys(self.optional)
            and set(self.required).isdisjoint(self.optional),
            "selection",
        )
        check(type(self.max_bytes) is int and 0 <= self.max_bytes <= 262144, "budget")
        check(
            self.max_tokens is None
            or type(self.max_tokens) is int
            and 0 <= self.max_tokens <= 262144,
            "budget",
        )


@dataclass(frozen=True)
class Packet:
    status: str
    head: str | None = None
    present: tuple[str, ...] = ()
    added: tuple[str, ...] = ()
    excluded: tuple[str, ...] = ()
    oversized: tuple[str, ...] = ()
    bytes_used: int = 0
    tokens_used: int | None = None
    append: str = ""
    # Seeing an item in the input cannot establish that a person or model used it.
    used: None = None
    request_digest: str | None = None


def _line(view, k):
    n = view.live.get(k)
    if n is None or k not in view.ready or view.editions[k].archived:
        return None
    row = view.editions[k]
    # Do not expose the other routes, hidden ids, personal scores or unrelated notes.
    basis = view.witnesses.get(k, ())
    return (
        canonical(
            {
                "scope": asdict(view.scope),
                "id": k,
                "revision": row.revision,
                "event": n.event,
                "origin": n.origin,
                "part": n.part,
                "kind": n.kind,
                "source": n.source,
                "occurred": n.occurred,
                "learned": row.known,
                "due": n.due,
                "until": n.until,
                "title": n.title,
                "body": n.body,
                "basis": basis,
            }
        )
        + "\n"
    )


def prepare(
    engine: Engine,
    request: Request,
    *,
    now: datetime,
    present: str = "",
    count_tokens: Callable[[str], int] | None = None,
    expected: str | None = None,
) -> Packet:
    """Meter the complete serialized memory slot. Include required cards or return no payload."""
    check(type(request) is Request and request.scope == engine.scope, "scope")
    check(type(present) is str and len(present.encode("utf8")) <= 262144, "present")
    if engine.paused:
        return Packet("paused")
    if not request.max_bytes or request.max_tokens == 0:
        return Packet("budget")
    if request.max_tokens is not None and count_tokens is None:
        return Packet("meter_unavailable")
    view = engine.snapshot(Horizon(now, now))
    check(expected is None or expected == view.head, "stale_snapshot")
    order = request.required + request.optional
    lines = {}
    for k in order:
        n = view.live.get(k)
        if n is None or n.event != request.event:
            continue
        reader = engine.registry.readers[n.part]
        if n.kind in reader.kinds and (line := _line(view, k)):
            lines[k] = line
    excluded = tuple(k for k in order if k not in lines)
    # A stale or foreign line cannot be undone by sending a fresh line underneath it.
    by_text = {line: k for k, line in lines.items()}
    prior = []
    if present:
        if not present.endswith("\n"):
            return Packet("rebuild")
        for chunk in present[:-1].split("\n"):
            k = by_text.get(chunk + "\n")
            if k is None or k in prior:
                return Packet("rebuild")
            prior.append(k)
    if any(k in excluded for k in request.required):
        return Packet("blocked", head=view.head, excluded=excluded)

    def measure(payload):
        size = len(payload.encode("utf8"))
        if size > request.max_bytes:
            return None
        tokens = None
        if count_tokens is not None:
            tokens = count_tokens(payload)
            check(type(tokens) is int and tokens >= 0, "meter")
            if request.max_tokens is not None and tokens > request.max_tokens:
                return None
        return size, tokens

    new = []
    skipped = []
    complete = present
    # Check the mandatory portion as a whole. Token counts need not be additive.
    for k in request.required:
        if k not in prior:
            complete += lines[k]
            new.append(k)
    cost = measure(complete)
    if cost is None:
        return Packet("budget", head=view.head)
    for k in request.optional:
        if k not in lines or k in prior:
            continue
        candidate = complete + lines[k]
        charge = measure(candidate)
        if charge is None:
            skipped.append(k)
            continue
        complete = candidate
        new.append(k)
        cost = charge
    engine.validate(view)
    return Packet(
        "partial" if skipped or excluded else "ready",
        view.head,
        tuple(prior),
        tuple(new),
        excluded,
        tuple(skipped),
        *cost,
        complete[len(present) :],
        request_digest=digest(asdict(request)),
    )


def confirm(engine, request, draft, *, now, present="", count_tokens=None):
    """Rebuild against current material and actual input before using an owner draft."""
    if type(draft) is not Packet or draft.status not in ("ready", "partial"):
        return None
    current = prepare(
        engine, request, now=now, present=present, count_tokens=count_tokens
    )
    return current.append if current == draft else None
