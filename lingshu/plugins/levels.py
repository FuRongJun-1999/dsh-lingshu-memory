"""Meter the exact payload for an address, original text or complete local evidence."""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace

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
    packing: str = "standard"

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
            type(self.packing) is str
            and self.packing in ("standard", "compact", "conserve")
            and (self.packing == "standard" or self.level == "original"),
            "encoding",
        )
        check(
            self.max_tokens is None
            or type(self.max_tokens) is int
            and 0 <= self.max_tokens <= 262144,
            "budget",
        )


@dataclass(frozen=True)
class Usage:
    """Plain-line selection at the same limits, before trying alternate wire formats."""

    items: int
    bytes_used: int
    tokens_used: int | None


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
    plain_bytes: int = 0
    baseline: Usage | None = None


def _share(rows, *, columns):
    """Factor exact duplicate metadata. No invented text, omitted conditions or new ids."""
    shared = {
        k: v
        for k, v in rows[0].items()
        if k != "body" and all(r[k] == v for r in rows[1:])
    }
    if not columns:
        data = [{k: v for k, v in row.items() if k not in shared} for row in rows]
        return canonical({"common": shared, "rows": data}) + "\n"

    fields = sorted(rows[0].keys() - shared.keys())
    table = {"common": shared, "columns": fields}
    # Only storage is shared. A single late observation requires both clocks.
    if (
        "learned" in fields
        and "occurred" in fields
        and all(r["learned"] == r["occurred"] for r in rows)
    ):
        fields.remove("learned")
        table["same_as"] = {"learned": "occurred"}
    table["rows"] = [[r[k] for k in fields] for r in rows]
    return canonical(table) + "\n"


_LINE_FIELDS = frozenset(
    (
        "scope",
        "id",
        "revision",
        "event",
        "origin",
        "part",
        "kind",
        "source",
        "occurred",
        "learned",
        "due",
        "until",
        "title",
        "body",
        "basis",
    )
)


def _unpack_table(obj):
    # The column order is canonical. Never accept collisions, guessed widths
    # or an instruction to synthesize a field such as provenance or body.
    check(
        {"common", "columns", "rows"}
        <= obj.keys()
        <= {"common", "columns", "rows", "same_as"}
        and 2 <= len(obj["rows"]) <= 64,
        "packet",
    )
    fields = obj["columns"]
    common = obj["common"]
    check(
        type(fields) is list
        and 2 <= len(fields) <= len(_LINE_FIELDS)
        and all(type(k) is str for k in fields)
        and fields == sorted(set(fields))
        and {"id", "body"} <= set(fields)
        and common.keys().isdisjoint(fields),
        "packet",
    )
    names = set(fields) | set(common)
    if "same_as" in obj:
        check(
            obj["same_as"] == {"learned": "occurred"}
            and "occurred" in fields
            and "learned" not in names,
            "packet",
        )
        names.add("learned")
    check(names == _LINE_FIELDS, "packet")
    lines = []
    for values in obj["rows"]:
        check(type(values) is list and len(values) == len(fields), "packet")
        row = common | dict(zip(fields, values, strict=True))
        if "same_as" in obj:
            row["learned"] = row["occurred"]
        lines.append(canonical(row) + "\n")
    return "".join(lines)


def expand(encoding, payload):
    """Normalize a local packet for display. This does not validate authority or proof."""
    check(type(payload) is str and len(payload.encode("utf8")) <= 262144, "packet")
    if encoding == "lines":
        return payload
    check(encoding in ("shared", "columns"), "encoding")
    obj = loads(payload)
    check(
        type(obj) is dict
        and {"common", "rows"} <= obj.keys()
        and type(obj["common"]) is dict
        and type(obj["rows"]) is list
        and 1 <= len(obj["rows"]) <= 64,
        "packet",
    )
    if encoding == "columns":
        return _unpack_table(obj)
    base = obj["common"]
    check(
        set(obj) == {"common", "rows"}
        and all(type(r) is dict and base.keys().isdisjoint(r) for r in obj["rows"]),
        "packet",
    )
    return "".join(canonical(base | row) + "\n" for row in obj["rows"])


def _best(lines, request, meter, encodings, decoded=None):
    plain = "".join(lines)
    best = None
    for encoding in encodings:
        if encoding == "lines":
            payload = plain
        else:
            if len(lines) < 2:
                continue
            if decoded is None:
                decoded = {}
            for line in lines:
                if line not in decoded:
                    decoded[line] = loads(line)
            payload = _share(
                [decoded[line] for line in lines], columns=encoding == "columns"
            )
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
    return (*best, plain) if best is not None else None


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
    baseline = None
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
        picked = _best(lines, q, count_tokens, ("lines",))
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
            picked = _best(lines, q, count_tokens, ("lines", "shared"))
            if picked is not None:
                ids = route.ids
                break
    else:
        eligible = view.readable(q.event, witnesses=witnesses)
        if not eligible.issuperset(ids):
            return fail("blocked")
        order = ids + q.optional
        excluded = tuple(k for k in q.optional if k not in eligible)
        # Every representation carries every body verbatim in JSON text.
        # Body bytes alone can reject an impossible fit but never certify one.
        # Only cache rows for this one owner view and this one request.
        body_bytes = {
            k: len(view.live[k].body.encode("utf8")) for k in order if k in eligible
        }
        serialized = {}
        decoded = {}

        def price(selected, formats):
            if sum(body_bytes[x] for x in selected) > q.max_bytes:
                return None
            for x in selected:
                if x not in serialized:
                    serialized[x] = context.line(view, x, witnesses.get(x, ()))
            return _best(
                [serialized[x] for x in selected], q, count_tokens, formats, decoded
            )

        # Preserve every earlier selection. Each next pass can reduce
        # the wire cost or add optional material, never evict an earlier item.
        passes = [("lines",), ("lines", "shared")]
        if q.packing != "standard":
            passes.append(("columns",))
        picked = None
        for stage, encodings in enumerate(passes):
            candidate = price(ids, encodings)
            if candidate is not None and (picked is None or candidate[:2] < picked[:2]):
                picked = candidate
            if picked is None:
                if stage == 0 and q.packing == "conserve":
                    # No feasible plain selection, hence no prior spend to reuse.
                    return fail("budget")
                continue
            for k in q.optional:
                if len(ids) == q.max_items:
                    break
                if k not in eligible or k in ids:
                    continue
                trial = tuple(x for x in order if x in ids or x == k)
                fit = price(trial, encodings)
                if fit is not None:
                    ids, picked = trial, fit
            if stage == 0:
                baseline = Usage(len(ids), picked[1], picked[0])
                if len(body_bytes) == 1:
                    break
                if q.packing == "conserve":
                    # Hold measured tokens if a meter was supplied, otherwise
                    # hold bytes. Both explicit outer limits still apply.
                    q = (
                        replace(q, max_tokens=baseline.tokens_used)
                        if count_tokens is not None
                        else replace(q, max_bytes=baseline.bytes_used)
                    )
        oversized = tuple(k for k in q.optional if k in eligible and k not in ids)
    if picked is None:
        return fail("budget")
    count, size, encoding, payload, plain = picked
    # Verify the selected delivery exactly once, including every clock and source.
    check(expand(encoding, payload) == plain, "encoding")
    plain_bytes = len(plain.encode("utf8"))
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
        plain_bytes,
        baseline,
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
