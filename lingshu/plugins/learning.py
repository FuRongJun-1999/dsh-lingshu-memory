"""Conservative skill candidates from labelled trials. No execution or model calls."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import combinations
from math import log2

from ..kernel.model import Horizon, check


@dataclass(frozen=True)
class Probe:
    conditions: tuple[tuple[str, bool], ...]
    predict_success: int
    predict_failure: int


def _probe(fields, rules):
    """Minimize the worst remaining count. These are possible inputs, not observations."""
    # Count the surviving conjunctions contained in each input in d*2**d steps.
    bits = {field: 1 << i for i, field in enumerate(fields)}
    counts = [0] * (1 << len(fields))
    for rule in rules:
        counts[sum(bits[k] for k in rule)] = 1
    for bit in bits.values():
        for mask in range(len(counts)):
            if mask & bit:
                counts[mask] += counts[mask ^ bit]
    mask = min(
        range(len(counts)),
        key=lambda m: (abs(2 * counts[m] - len(rules)), m.bit_count(), m),
    )
    return Probe(
        tuple((k, bool(mask & bits[k])) for k in fields),
        counts[mask],
        len(rules) - counts[mask],
    )


@dataclass(frozen=True)
class Skill:
    name: str
    version: str
    status: str
    conditions: tuple[str, ...]
    training: tuple[str, ...]
    held: tuple[str, ...]
    transfer: tuple[str, ...]
    failures: tuple[str, ...]
    gaps: tuple[str, ...]
    transfer_hits: int
    transfer_unverified: tuple[str, ...]
    alternatives: tuple[int, ...]
    reduction_bits: float | None
    probe: Probe | None
    split_results: tuple[str, ...]

    def inspect(self, values, *, version, engine, view, now):
        """Re-check the exact sources and horizon against the current local view."""
        engine.validate(view)
        if view.horizon != Horizon(now, now) or self not in learn(view):
            return "review", ()
        result = self._compare(values, version)
        engine.validate(view)
        return result

    def _compare(self, values, version):
        """Current same-version checklist only. A passing precondition is not an outcome."""
        if self.status != "candidate" or self.version != version:
            return "review", ()
        check(
            type(values) is dict
            and values.keys() <= set(self.conditions)
            and all(type(v) is bool or v is None for v in values.values()),
            "inputs",
        )
        missing = tuple(k for k in self.conditions if values.get(k) is False)
        unclear = tuple(k for k in self.conditions if values.get(k) is None)
        if missing:
            return "missing", missing
        if unclear:
            return "unknown", unclear
        return "conditions_met", ()


def learn(view):
    """Small positive conjunctions only. The withheld split never selects a candidate."""
    groups = defaultdict(list)
    roots = defaultdict(set)
    for row in view.history:
        n = row.note
        if n.trial:
            # A revision cannot turn an old learning observation into independent holdout data.
            roots[n.source].add((n.trial.method, n.trial.version, n.trial.split))
            if row.state == "live":
                groups[n.trial.method, n.trial.version].append(n)
    readable = view.readable()
    return tuple(
        _assess(name, version, group, roots, readable)
        for (name, version), group in sorted(groups.items())
    )


def _assess(name, version, group, roots, ready):
    splits = {
        k: tuple(n for n in group if n.trial.split == k)
        for k in ("learn", "check", "transfer")
    }
    train, held, extra = splits.values()

    counts = []
    probe = None
    split_results = ()

    def result(status, *, conditions=(), errors=(), gaps=(), hits=0, unverified=()):
        ids = [tuple(n.id for n in rows) for rows in splits.values()]
        return Skill(
            name,
            version,
            status,
            tuple(conditions),
            *ids,
            tuple(errors),
            tuple(gaps),
            hits,
            tuple(unverified),
            tuple(counts),
            round(log2(counts[0] / counts[-1]), 6) if counts and counts[-1] else None,
            probe,
            split_results,
        )

    original = train + held
    if any(n.id not in ready for n in original):
        return result("disputed")
    if (
        any(n.paths for n in original)
        or len({n.source for n in original}) < len(original)
        or any(len(roots[n.source]) != 1 for n in original)
    ):
        return result("same_source")
    inputs = {n.id: dict(n.trial.inputs) for n in group}
    if not train:
        return result("need_examples")
    fields = tuple(inputs[train[0].id])
    if any(set(inputs[n.id]) != set(fields) for n in original):
        return result("schema")

    def predict(n, rule):
        return all(inputs[n.id][k] for k in rule)

    def errors(rows, rule):
        return tuple(n.id for n in rows if predict(n, rule) != n.trial.passed)

    # Measure reduction inside the declared, noiseless finite class only. Keep all
    # survivors for the count, even when the shortest rule has no short competitor.
    viable = [
        r for size in range(1, len(fields) + 1) for r in combinations(fields, size)
    ]
    counts.append(len(viable))
    for observation in train:
        viable = [
            r for r in viable if predict(observation, r) == observation.trial.passed
        ]
        counts.append(len(viable))
    if not viable:
        # Prefer a same-observation/different-outcome pair when one actually exists.
        by_input = {}
        for n in train:
            mask = tuple(inputs[n.id][k] for k in fields)
            twin = by_input.setdefault(mask, n)
            if n.trial.passed != twin.trial.passed:
                split_results = (twin.id, n.id)
                break
        return result("counterexample")
    if len(viable) > 1:
        probe = _probe(fields, viable)
    if len({n.trial.passed for n in train}) < 2:
        return result("need_examples")
    matches = [r for r in viable if len(r) == len(viable[0])]
    if len(matches) > 1:
        return result("ambiguous")
    rule = matches[0]
    bad = errors(held, rule)
    tested = tuple(
        k
        for k in rule
        if any(
            not n.trial.passed
            and not inputs[n.id][k]
            and all(inputs[n.id][x] for x in rule if x != k)
            for n in held
        )
    )
    gaps = [k for k in rule if k not in tested]
    if not any(n.trial.passed for n in held):
        gaps.append("全部条件具备的成功例")
    if bad:
        return result("failed_check", conditions=rule, errors=bad, gaps=gaps)
    if gaps:
        return result("need_check", conditions=rule, gaps=gaps)
    # Transfer evidence cannot select, disqualify or silently expand a same-task rule.
    sources = Counter(n.source for n in extra)
    unverified = tuple(
        n.id
        for n in extra
        if n.id not in ready
        or n.paths
        or sources[n.source] != 1
        or len(roots[n.source]) != 1
        or set(inputs[n.id]) != set(fields)
    )
    unusable = set(unverified)
    usable = tuple(n for n in extra if n.id not in unusable)
    mismatch = errors(usable, rule)
    return result(
        "candidate",
        conditions=rule,
        errors=mismatch,
        hits=len(usable) - len(mismatch),
        unverified=unverified,
    )
