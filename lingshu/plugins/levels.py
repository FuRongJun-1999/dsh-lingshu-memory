"""Meter the exact payload for an address, original text or complete local evidence."""

from __future__ import annotations

from dataclasses import asdict, dataclass

from ..kernel import Horizon
from ..kernel.ledger import canonical, digest, loads
from ..kernel.model import check, keys, text
from . import context, reading

# A search can have many feasible alternatives. Bound serialization and meter calls
# independently of the count of search states. Exhaustion is not a negative proof.
MAX_PACKAGES = 64


@dataclass(frozen=True)
class Request:
    event: str
    targets: tuple[str, ...]
    level: str
    max_bytes: int = 8192
    max_items: int = 16
    max_states: int = 2048
    max_tokens: int | None = None
    optional: tuple[str, ...] = ()

    def __post_init__(self):
        check(
            text(self.event, 96) and self.level in ("address", "original", "evidence"),
            "level",
        )
        reading.Request(
            self.targets, self.max_items, self.max_bytes, self.max_states, self.event
        )
        check(
            keys(self.optional)
            and not set(self.targets).intersection(self.optional)
            and (not self.optional or self.level == "original"),
            "selection",
        )
        check(
            self.max_tokens is None
            or type(self.max_tokens) is int
            and 0 <= self.max_tokens <= 262144,
            "budget",
        )


@dataclass(frozen=True)
class Packet:
    status: str
    head: str
    request_digest: str
    reached: str = "none"
    ids: tuple[str, ...] = ()
    encoding: str = ""
    payload: str = ""
    bytes_used: int = 0
    tokens_used: int | None = None
    excluded: tuple[str, ...] = ()
    oversized: tuple[str, ...] = ()
    examined: int = 0
    packages_checked: int = 0


def _share(lines):
    """Factor exact duplicate metadata. No invented text, omitted conditions or new ids."""
    rows = [loads(line) for line in lines]
    shared = {
        k: v
        for k, v in rows[0].items()
        if k != "body" and all(r[k] == v for r in rows[1:])
    }
    data = [{k: v for k, v in row.items() if k not in shared} for row in rows]
    return canonical({"common": shared, "rows": data}) + "\n"


def expand(encoding, payload):
    """Normalize a local packet for display. This does not validate authority or proof."""
    check(type(payload) is str and len(payload.encode("utf8")) <= 262144, "packet")
    if encoding == "lines":
        return payload
    check(encoding == "shared", "encoding")
    obj = loads(payload)
    check(
        type(obj) is dict
        and set(obj) == {"common", "rows"}
        and type(obj["common"]) is dict
        and type(obj["rows"]) is list
        and 1 <= len(obj["rows"]) <= 64,
        "packet",
    )
    base = obj["common"]
    check(
        all(type(r) is dict and base.keys().isdisjoint(r) for r in obj["rows"]),
        "packet",
    )
    return "".join(canonical(base | row) + "\n" for row in obj["rows"])


def _best(lines, request, meter, *, share):
    plain = "".join(lines)
    options = [("lines", plain)]
    if share and len(lines) > 1:
        shorter = _share(lines)
        if len(shorter.encode("utf8")) <= request.max_bytes:
            check(expand("shared", shorter) == plain, "encoding")
            options.append(("shared", shorter))
    best = None
    for encoding, payload in options:
        size = len(payload.encode("utf8"))
        if size > request.max_bytes:
            continue
        count = None
        if meter is not None:
            count = meter(payload)
            check(type(count) is int and count >= 0, "meter")
            if request.max_tokens is not None and count > request.max_tokens:
                continue
        choice = (count, size, encoding, payload)
        if best is None or choice[:2] < best[:2]:
            best = choice
    return best


def collect(view, request, *, count_tokens=None):
    """Plan within one owner view. Final serialized costs include provenance and witnesses."""
    check(type(request) is Request, "request")
    q = request
    signature = digest([asdict(view.scope), sorted(view.enabled), asdict(q)])
    examined = packages_checked = 0

    def fail(reason):
        return Packet(
            reason,
            view.head,
            signature,
            examined=examined,
            packages_checked=packages_checked,
        )

    if not q.max_bytes or q.max_tokens == 0 or len(q.targets) > q.max_items:
        return fail("budget")
    if q.max_tokens is not None and count_tokens is None:
        return fail("meter_unavailable")
    ids = q.targets
    witnesses = {}
    excluded = oversized = ()
    if q.level == "address":
        if any(
            k not in view.live
            or view.editions[k].archived
            or view.live[k].event != q.event
            for k in ids
        ):
            return fail("blocked")
        # A visible but disputed item may be located for review. No body or proof.
        lines = [
            canonical(
                {
                    "scope": asdict(view.scope),
                    "id": k,
                    "revision": view.editions[k].revision,
                    "event": q.event,
                    "part": view.live[k].part,
                }
            )
            + "\n"
            for k in ids
        ]
        picked = _best(lines, q, count_tokens, share=False)
    elif q.level == "evidence":
        # Prefer least body bytes. If its exact wire representation is too
        # large, try the next grounded alternative without resetting the budget.
        plan = reading.Request(ids, q.max_items, q.max_bytes, q.max_states, q.event)
        picked = None
        for route in reading.routes(view, plan):
            examined = route.examined
            if route.status != "ready":
                return fail(route.status)
            if packages_checked == MAX_PACKAGES:
                return fail("limit")
            packages_checked += 1
            proved = set()
            lines = []
            for step in route.steps:
                note = view.live[step.id]
                basis = step.via
                check(
                    note.event == q.event
                    and step.id in view.ready
                    and not view.editions[step.id].archived
                    and (
                        (not basis and note.root)
                        or (basis in note.paths and proved.issuperset(basis))
                    ),
                    "witness",
                )
                proved.add(step.id)
                lines.append(context.line(view, step.id, basis))
            check(proved.issuperset(q.targets), "witness")
            picked = _best(lines, q, count_tokens, share=True)
            if picked is not None:
                ids = route.ids
                break
    else:
        eligible = view.readable(q.event, witnesses=witnesses)
        if not eligible.issuperset(ids):
            return fail("blocked")
        order = ids + q.optional
        excluded = tuple(k for k in q.optional if k not in eligible)
        lines = {
            k: context.line(view, k, witnesses.get(k, ()))
            for k in order
            if k in eligible
        }
        # Preserve the baseline subset before trying a lossless shared header.
        # A newly fitting large optional item must never displace earlier coverage.
        picked = None
        for share in (False, True):
            picked = _best([lines[k] for k in ids], q, count_tokens, share=share)
            if picked is None:
                continue
            for k in q.optional:
                if len(ids) == q.max_items:
                    break
                if k not in lines or k in ids:
                    continue
                trial = tuple(x for x in order if x in ids or x == k)
                fit = _best([lines[x] for x in trial], q, count_tokens, share=share)
                if fit is not None:
                    ids, picked = trial, fit
        oversized = tuple(k for k in q.optional if k in lines and k not in ids)
    if picked is None:
        return fail("budget")
    count, size, encoding, payload = picked
    return Packet(
        "partial" if excluded or oversized else "ready",
        view.head,
        signature,
        q.level,
        ids,
        encoding,
        payload,
        size,
        count,
        excluded,
        oversized,
        examined,
        packages_checked,
    )


def verify(engine, request, draft, *, present, now, count_tokens=None):
    """A prior receipt is not presence. A fresh proof is not external authorization."""
    if (
        type(draft) is not Packet
        or draft.status not in ("ready", "partial")
        or present != draft.payload
    ):
        return False
    view = engine.snapshot(Horizon(now, now))
    if view.head != draft.head:
        return False
    current = collect(view, request, count_tokens=count_tokens)
    engine.validate(view)
    return draft == current
