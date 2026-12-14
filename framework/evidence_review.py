"""Pure assessment of a single authorized event, scope, version and pair of time points."""

import re
from dataclasses import dataclass

from framework.review_bundle import UNITS, identifier
from framework.security import integer


@dataclass(frozen=True)
class Claim:
    unit: str
    name: str

    def __post_init__(self):
        if self.unit not in UNITS or not identifier(self.name):
            raise ValueError("INVALID_CLAIM")


@dataclass(frozen=True)
class Rule:
    key: str
    requires: tuple[Claim, ...]

    def __post_init__(self):
        if (
            not identifier(self.key)
            or type(self.requires) is not tuple
            or not self.requires
            or any(type(c) is not Claim for c in self.requires)
            or len(set(self.requires)) != len(self.requires)
        ):
            raise ValueError("INVALID_RULE")


@dataclass(frozen=True)
class Ref:
    id: str
    revision: int
    content_sha: str

    def __post_init__(self):
        if (
            not identifier(self.id)
            or not integer(self.revision)
            or not self.revision
            or type(self.content_sha) is not str
            or not re.fullmatch("[a-f0-9]{64}", self.content_sha)
        ):
            raise ValueError("INVALID_REFERENCE")


@dataclass(frozen=True)
class Evidence:
    ref: Ref
    source: str
    claim: Claim
    positive: bool
    window: str

    def __post_init__(self):
        if (
            type(self.ref) is not Ref
            or type(self.claim) is not Claim
            or type(self.positive) is not bool
            or not identifier(self.window)
            or not identifier(self.source)
        ):
            raise ValueError("INVALID_EVIDENCE")


@dataclass(frozen=True)
class Path:
    rule: str
    requires: tuple[Claim, ...]
    missing: tuple[Claim, ...]
    challenged: tuple[Claim, ...]
    roots: tuple[str, ...]


@dataclass(frozen=True)
class Assessment:
    belief: str
    status: str
    paths: tuple[Path, ...]
    counter: tuple[Ref, ...]
    next_check: Claim | None


def validate_rules(goal, rules, complete):
    if (
        type(goal) is not Claim
        or type(rules) is not tuple
        or not rules
        or any(type(r) is not Rule or goal in r.requires for r in rules)
        or len({r.key for r in rules}) != len(rules)
        or type(complete) is not bool
    ):
        raise ValueError("INVALID_ASSESSMENT")


def assess(goal, rules, items, *, complete, remaining):
    """A challenged path can coexist with a clean alternative. A direct veto cannot."""
    validate_rules(goal, rules, complete)
    if not integer(remaining):
        raise ValueError("INVALID_BUDGET")
    support = {}
    objections = {}
    for item in items:
        if item.positive:
            support.setdefault(item.claim, set()).add(item.source)
        else:
            objections.setdefault(item.claim, []).append(item.ref)

    paths = []
    for rule in rules:
        needs = rule.requires
        missing = tuple(c for c in needs if c not in support)
        challenged = tuple(c for c in needs if c in objections)
        roots = {root for c in needs for root in support.get(c, ())}
        paths.append(Path(rule.key, needs, missing, challenged, tuple(sorted(roots))))

    counter = tuple(objections.get(goal, ()))
    supported = any(not path.missing for path in paths)
    clean = [path for path in paths if not path.challenged]
    if counter:
        belief = "conflict" if supported else "refuted"
    else:
        belief = "supported" if supported else "unknown"
    next_check = None
    if not complete:
        status = "coverage-unknown"
    elif counter or not clean:
        status = "review"
    elif any(not path.missing for path in clean):
        status = "ready"
    elif supported:
        status = "review"
    else:
        status = "ask" if remaining else "resume"
        next_check = min(clean, key=lambda path: len(path.missing)).missing[0]
    return Assessment(belief, status, tuple(paths), counter, next_check)


@dataclass(frozen=True)
class WorkingSet:
    status: str
    present: tuple[Ref, ...]
    added: tuple[Ref, ...]
    disputed: tuple[Claim, ...]
    hits: int
    excluded: int
    usage: str = "unknown"


def pack(items, relevant, *, present, limit):
    """Cover claim, polarity and time window first, then minimize new references."""
    if not integer(limit):
        raise ValueError("INVALID_LIMIT")
    existing = set(present)
    unique = {}
    signs = {}
    for row in items:
        if row.claim not in relevant:
            continue
        signs.setdefault(row.claim, set()).add(row.positive)
        key = (row.source, row.claim, row.positive, row.window)
        if key not in unique or row.ref in existing:
            unique[key] = row.ref

    mandatory = {}
    for (_, claim, positive, window), ref in unique.items():
        key = (claim, positive, window)
        if key not in mandatory or ref in existing:
            mandatory[key] = ref
    disputed = tuple(c for c, values in signs.items() if len(values) > 1)
    if len(mandatory) > limit:
        # Never turn two opposing observations into a one-sided excerpt.
        return WorkingSet("blocked", (), (), disputed, len(items), len(items))
    selected = dict.fromkeys(mandatory.values())
    # Only current candidates compete for spare slots, in source order within each tier.
    for reuse in (True, False):
        for ref in unique.values():
            if len(selected) == limit:
                break
            if (ref in existing) == reuse:
                selected[ref] = None
    kept = tuple(ref for ref in selected if ref in existing)
    added = tuple(ref for ref in selected if ref not in existing)
    status = "reused" if kept and not added else "packed"
    return WorkingSet(status, kept, added, disputed, len(items), len(items) - len(selected))
