"""Surprise and the consequences of forgetting are independent owner diagnostics."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from fractions import Fraction

from ..kernel.model import check, number
from ..kernel.proof import View


@dataclass(frozen=True)
class Impression:
    novelty: float
    deviation: float | None
    low: float
    high: float
    previous: str | None
    cold: bool
    shared: int
    total: int


@dataclass(frozen=True)
class Impact:
    lost: tuple[str, ...]
    goal_cards: tuple[str, ...]
    duties: tuple[str, ...]
    keepsakes: tuple[str, ...]
    checks: tuple[str, ...]
    unpriced: tuple[str, ...]
    minutes: float
    acquisition: float | None


@dataclass(frozen=True)
class Segment:
    keys: tuple[str, ...]
    strongest: tuple[str, ...]
    peak: tuple[float, float] | None
    impact: Impact


def grams(text):
    s = "".join(text.split())
    return {s[i : i + 2] for i in range(max(1, len(s) - 1))}


class Deviation:
    """The host gives one speaker's ordered, authorized message stream."""

    def __init__(self, word_weight=0.7):
        check(number(word_weight, 1), "weight")
        self.weight = word_weight
        self.index = defaultdict(list)
        self.sequence = []

    def next(self, id, body, feeling):
        tokens = grams(body)
        overlap = Counter()
        for token in tokens:
            overlap.update(self.index.get(token, ()))
        best = max(overlap.values(), default=0)
        tie = max((j for j, v in overlap.items() if v == best), default=None)
        n = (len(tokens) - best) / len(tokens)
        e = feeling.deviation
        start = n * self.weight
        rest = 1 - self.weight
        low, high = (start, start + rest) if e is None else (start + rest * e,) * 2
        out = Impression(
            n,
            e,
            round(100 * low, 6),
            round(100 * high, 6),
            None if tie is None else self.sequence[tie],
            not self.sequence,
            best,
            len(tokens),
        )
        for token in tokens:
            self.index[token].append(len(self.sequence))
        self.sequence.append(id)
        return out


def consequences(view: View, removed: frozenset[str]) -> Impact:
    """Hold controls and objections fixed. Explicit estimates live on distinct decision goals."""
    check(removed <= view.live.keys(), "outside_view")
    # Hold the question fixed. Losing the card that states a question is separate
    # from losing the last proof for the answer to that question.
    goals = frozenset(k for k in removed if view.live[k].kind == "goal")
    lost = view.lost(removed - goals)
    affected = sorted(lost)

    def roles(r):
        return tuple(k for k in sorted(lost | removed) if view.live[k].role == r)

    net = Fraction(0)
    unknown = []
    for k in affected:
        n = view.live[k]
        if n.kind != "goal":
            continue
        c = n.cost
        if None in (c.rebuild, c.verify, c.chance):
            unknown.append(k)
        else:
            net += Fraction(str(c.chance)) * (
                Fraction(str(c.rebuild)) - Fraction(str(c.verify))
            )
    net -= sum(Fraction(str(view.live[k].cost.maintenance)) for k in removed)
    first = [view.live[k].cost.acquisition for k in sorted(removed)]
    acquisition = round(sum(first), 6) if first and None not in first else None
    return Impact(
        tuple(affected),
        tuple(sorted(goals)),
        roles("duty"),
        roles("personal"),
        roles("review"),
        tuple(unknown),
        round(float(net), 6),
        acquisition,
    )


class Review:
    """One snapshot. No score grants eligibility, sets a mood or approves a disclosure."""

    def __init__(self, view: View, *, scorer=None):
        self.view = view
        self.scores = {}
        self.by_day = defaultdict(list)
        self.by_event = defaultdict(list)
        scorer = Deviation() if scorer is None else scorer
        seen = set()
        for entry in view.history:
            n = entry.note
            if n.part == "diary" and n.kind == "message" and n.origin == "stated":
                result = scorer.next(n.id, n.body, n.feeling)
                check(
                    type(result) is Impression
                    and number(result.novelty, 1)
                    and number(result.low, 100)
                    and number(result.high, 100)
                    and result.low <= result.high
                    and (result.previous is None or result.previous in seen),
                    "score",
                )
                seen.add(n.id)
                if entry.state == "live":
                    self.scores[n.id] = result
            if entry.state != "live":
                continue
            self.by_day[
                n.occurred.astimezone(view.horizon.valid_at.tzinfo).date()
            ].append(n.id)
            self.by_event[n.event].append(n.id)

    def segment(self, ids: Iterable[str]) -> Segment:
        ids = tuple(dict.fromkeys(ids))
        scores = {k: self.scores[k] for k in ids if k in self.scores}
        bounds = None
        strongest = ()
        if scores:
            bounds = (
                max(s.low for s in scores.values()),
                max(s.high for s in scores.values()),
            )
            strongest = tuple(k for k, s in scores.items() if s.high >= bounds[0])
        return Segment(ids, strongest, bounds, consequences(self.view, frozenset(ids)))

    def day(self, day: date):
        return self.segment(self.by_day.get(day, ()))

    def event(self, name: str, *, day: date | None = None):
        ids = self.by_event.get(name, ())
        if day is not None:
            valid = set(self.by_day.get(day, ()))
            ids = [k for k in ids if k in valid]
        return self.segment(ids)
