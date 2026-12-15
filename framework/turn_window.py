"""Select complete, authorized conversation turns under explicit resource caps.

A pending question licenses one bounded lookup, never a statement about what
its answer must be. The caller supplies the two independent rankings, the
trusted conversation boundary and an authorized, stable prefix reader.
"""

from dataclasses import dataclass

from framework.memory_view import Scope
from framework.review_bundle import identifier
from framework.security import integer


@dataclass(frozen=True)
class Turn:
    scope: Scope
    thread: str
    number: int
    text: str
    pending: bool = False
    # Host indicates only that this turn continues the preceding exchange.
    continues: bool = False

    def __post_init__(self):
        if (
            type(self.scope) is not Scope
            or not identifier(self.thread)
            or not integer(self.number)
            or self.number < 1
            or type(self.text) is not str
            or not self.text.strip()
            or len(self.text.encode()) > 65536
            or type(self.pending) is not bool
            or type(self.continues) is not bool
        ):
            raise ValueError("INVALID_TURN")


@dataclass(frozen=True)
class Prefix:
    scope: Scope
    thread: str
    cutoff: int
    ranked: tuple[int, ...]
    first: tuple[int, ...] = ()
    second: tuple[int, ...] = ()

    def __post_init__(self):
        if (
            type(self.scope) is not Scope
            or not identifier(self.thread)
            or not integer(self.cutoff)
        ):
            raise ValueError("INVALID_PREFIX")
        for order in (self.ranked, self.first, self.second):
            if (
                type(order) is not tuple
                or len(order) > 4096
                or not all(integer(n) and 0 < n <= self.cutoff for n in order)
                or len(set(order)) != len(order)
            ):
                raise ValueError("INVALID_RANKING")


@dataclass(frozen=True)
class WindowBudget:
    slots: int = 10
    max_bytes: int = 3600
    max_chars: int = 1600
    reads: int = 42
    probes: int = 2

    def __post_init__(self):
        for value, limit in (
            (self.slots, 128),
            (self.max_bytes, 1048576),
            (self.max_chars, 1048576),
            (self.reads, 4096),
            (self.probes, 3),
        ):
            if not integer(value) or value > limit:
                raise ValueError("INVALID_WINDOW_BUDGET")


@dataclass(frozen=True)
class Window:
    """Private selection order, chronological rendering and accounting."""

    selected: tuple[int, ...]
    text: str
    short: bool
    added: tuple[int, ...]
    reads: int
    probes: int
    unavailable: int
    oversized: int
    unrelated: int
    deferred: int
    pending: int


DEFAULT_BUDGET = WindowBudget()


def select(prefix, read, budget=DEFAULT_BUDGET):
    """Read at most once per number. Missing or mismatched evidence stays opaque."""
    if (
        type(prefix) is not Prefix
        or type(budget) is not WindowBudget
        or not callable(read)
    ):
        raise ValueError("INVALID_WINDOW")
    cache = {}
    chosen = {}
    added = []
    unavailable = oversized = unrelated = probes = 0
    remaining_bytes = budget.max_bytes
    remaining_chars = budget.max_chars

    def room():
        sep = int(bool(chosen))
        return (
            len(chosen) < budget.slots
            and remaining_bytes > sep
            and remaining_chars > sep
        )

    def fetch(number):
        nonlocal unavailable
        if number not in cache:
            row = read(number)
            if (
                type(row) is not Turn
                or row.scope != prefix.scope
                or row.thread != prefix.thread
                or row.number != number
            ):
                unavailable += 1
                row = None
            cache[number] = row
        return cache[number]

    def include(row):
        nonlocal remaining_bytes, remaining_chars, oversized
        sep = int(bool(chosen))
        size, width = len(row.text.encode()) + sep, len(row.text) + sep
        if size > remaining_bytes or width > remaining_chars:
            oversized += 1
            return False
        chosen[row.number] = row
        remaining_bytes -= size
        remaining_chars -= width
        return True

    ranked = iter(prefix.ranked)
    examined = set()

    def fill(limit):
        while room() and len(chosen) < limit:
            number = next(ranked, None)
            if number is None:
                break
            if number not in cache and len(cache) >= budget.reads:
                break
            if number in examined:
                continue
            examined.add(number)
            if (row := fetch(number)) is not None:
                include(row)

    fill(3)
    anchors = tuple(chosen.values())
    both = set(prefix.first[:3]) & set(prefix.second[:3]) & chosen.keys()
    short = len(both) >= 2
    # Freeze the anchors. Do not recursively expand a follow-up or cross the cutoff.
    for anchor in anchors:
        number = anchor.number + 1
        if not anchor.pending or number in chosen:
            continue
        if (
            number > prefix.cutoff
            or number in cache
            or not room()
            or probes >= budget.probes
            or len(cache) >= budget.reads
        ):
            continue
        probes += 1
        row = fetch(number)
        if row is not None and row.continues:
            examined.add(number)
            if include(row):
                added.append(number)
                continue
        elif row is not None:
            unrelated += 1

    if not short:
        fill(budget.slots)
    pending = sum(
        a.pending and (a.number + 1 not in chosen or not chosen[a.number + 1].continues)
        for a in anchors
    )
    text = "\n".join(chosen[n].text for n in sorted(chosen))
    return Window(
        tuple(chosen),
        text,
        short,
        tuple(added),
        len(cache),
        probes,
        unavailable,
        oversized,
        unrelated,
        len(set(prefix.ranked) - cache.keys()),
        pending,
    )
