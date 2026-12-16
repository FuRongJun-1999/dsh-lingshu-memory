"""Find a small, complete human reading list for explicit goals in one owner view.

The objective is UTF-8 body bytes, then the number of distinct editions. These
limits apply to the proposed reading, not the cost of opening the underlying
ledger or the on-screen titles. No automatic disclosure, page fetch or action.
"""

from __future__ import annotations

from dataclasses import dataclass
from heapq import heappop, heappush

from ..kernel import Engine, Horizon
from ..kernel.model import check, keys, text
from ..kernel.proof import closure


@dataclass(frozen=True)
class Request:
    targets: tuple[str, ...]
    max_items: int = 12
    max_bytes: int = 4096
    max_states: int = 2048
    event: str | None = None

    def __post_init__(self):
        check(self.event is None or text(self.event, 96), "event")
        check(keys(self.targets, 16) and self.targets, "selection")
        for n, maximum in (
            (self.max_items, 64),
            (self.max_bytes, 262144),
            (self.max_states, 8192),
        ):
            check(type(n) is int and 0 <= n <= maximum, "budget")


@dataclass(frozen=True)
class Step:
    id: str
    via: tuple[str, ...]
    body_bytes: int


@dataclass(frozen=True)
class Reading:
    status: str
    head: str | None = None
    steps: tuple[Step, ...] = ()
    body_bytes: int = 0
    examined: int = 0

    @property
    def ids(self):
        return tuple(row.id for row in self.steps)


@dataclass(frozen=True)
class Original:
    id: str
    body: str


def _extensions(current, proven, allowed):
    """Choose an obligation whose every route still requires at least one new node.

    If all remaining obligations have an internal route but form a cycle, any
    successful proof must enter that cycle from another node. Branch on all
    possible exits in that case. Deduplicate shared premises at the set level.
    """
    cycle_exits = set()
    smallest = None
    for k in sorted(current - proven):
        choices = {frozenset(path) - current for path in allowed[k]}
        if frozenset() in choices:
            cycle_exits.update(choices - {frozenset()})
        elif smallest is None or len(choices) < len(smallest):
            smallest = choices
    return smallest if smallest is not None else cycle_exits


def preflight(request: Request):
    """Resource vetoes require no workspace. No statement about available evidence."""
    check(type(request) is Request, "request")
    if not request.max_items or not request.max_bytes:
        return Reading("budget")
    if not request.max_states:
        return Reading("limit")
    return None


def _estimate(selected, allowed, cost):
    """A safe lower bound on the remaining cost.

    For an unsatisfied node, every proof must add at least one set of its
    missing premises. Sum minima only for pairwise disjoint sets of *possible*
    additions. Overlap is left uncharged rather than counting shared work twice.
    """
    reserved = set()
    amount = count = 0
    for k in sorted(selected):
        routes = allowed[k]
        if not routes or any(selected.issuperset(p) for p in routes):
            continue
        missing = [frozenset(p) - selected for p in routes]
        possible = frozenset().union(*missing)
        if reserved.isdisjoint(possible):
            amount += min(sum(map(cost, p)) for p in missing)
            count += min(map(len, missing))
            reserved.update(possible)
    return amount, count


def in_view(view, request):
    """Find one grounded route inside the requested event before optimizing cost."""
    return next(routes(view, request))


def routes(view, request):
    """Yield grounded sets in body-cost order, followed by one terminal status.

    A wire format can make the first route larger than later alternatives.
    Continuing this same search preserves the shared state and frontier limits.
    No proper superset of an already complete state is expanded on its behalf.
    """
    if early := preflight(request):
        yield early
        return
    targets = frozenset(request.targets)
    # Disabling a reader, objections, incomplete dependencies and archive state
    # are hard exclusions. Recompute after exclusion to avoid an archived bridge.
    eligible = view.readable(request.event)
    if not targets <= eligible:
        yield Reading("blocked", view.head)
        return
    allowed = {
        k: tuple(p for p in view.live[k].paths if eligible.issuperset(p))
        for k in eligible
    }
    sizes = {}

    def cost(k):
        if k not in sizes:
            sizes[k] = len(view.live[k].body.encode("utf8"))
        return sizes[k]

    first = sum(map(cost, targets))
    if len(targets) > request.max_items or first > request.max_bytes:
        yield Reading("budget", view.head)
        return

    # A* orders by both lower bounds. On ties advance the most complete state,
    # then use a stable edition order. Future choices depend only on the set.
    def entry(selected, total):
        more, extra = _estimate(selected, allowed, cost)
        return (
            total + more,
            len(selected) + extra,
            -len(selected),
            tuple(sorted(selected)),
            total,
        )

    frontier = [entry(targets, first)]
    seen = {targets}
    examined = 0
    while frontier:
        if examined >= request.max_states:
            yield Reading("limit", view.head, examined=examined)
            return
        least, fewest, _, ids, total = heappop(frontier)
        examined += 1
        count = len(ids)
        if least > request.max_bytes or fewest > request.max_items:
            continue
        witnesses = {}
        proven = closure({k: view.live[k] for k in ids}, witnesses=witnesses)
        if len(proven) == count:
            ordered = tuple(k for k in ids if k not in witnesses) + tuple(witnesses)
            steps = tuple(Step(k, witnesses.get(k, ()), cost(k)) for k in ordered)
            yield Reading("ready", view.head, steps, total, examined)
            continue
        current = frozenset(ids)
        if count == request.max_items:
            continue
        for extra in sorted(
            _extensions(current, proven, allowed), key=lambda s: tuple(sorted(s))
        ):
            if len(extra) + count > request.max_items:
                continue
            new = current | extra
            if new in seen:
                continue
            amount = total + sum(map(cost, extra))
            if amount > request.max_bytes:
                continue
            # Bound memory separately even on a graph with many overlapping cycles.
            if len(seen) >= 8192:
                yield Reading("limit", view.head, examined=examined)
                return
            seen.add(new)
            heappush(frontier, entry(new, amount))
    yield Reading("budget", view.head, examined=examined)


def _prepare(engine, request, horizon, expected):
    check(type(request) is Request and type(horizon) is Horizon, "request")
    if engine.paused:
        return Reading("paused"), None
    if early := preflight(request):
        return early, None
    view = engine.snapshot(horizon)
    check(expected is None or view.head == expected, "stale_snapshot")
    return in_view(view, request), view


def plan(engine: Engine, request: Request, horizon: Horizon, *, expected=None):
    """Return ids and costs only. A search cutoff never establishes infeasibility."""
    draft, view = _prepare(engine, request, horizon, expected)
    if view is not None:
        engine.validate(view)
    return draft


def read_selected(
    engine: Engine, request: Request, horizon: Horizon, *, expected, picked
):
    """Verify one proposed order against the indicated ledger before projecting any text."""
    check(type(expected) is str and keys(picked, 64) and picked, "selection")
    current, view = _prepare(engine, request, horizon, expected)
    check(
        current.status == "ready" and current.ids == picked and view is not None,
        "selection",
    )
    rows = tuple(Original(k, view.live[k].body) for k in current.ids)
    engine.validate(view)
    return current, rows


def read(engine: Engine, request: Request, draft: Reading, horizon: Horizon):
    """Replan at the requested horizon. Only replay the same verified editions."""
    check(type(draft) is Reading and draft.status == "ready", "selection")
    current, rows = read_selected(
        engine, request, horizon, expected=draft.head, picked=draft.ids
    )
    check(current == draft, "selection")
    return rows
