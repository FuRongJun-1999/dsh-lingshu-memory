"""Bounded associative suggestions over an already authorized, single-subject view."""

from collections import deque
from dataclasses import dataclass
from datetime import date
from math import isfinite, log2

from framework.memory_view import Horizon, MemoryView, Record, normalize_label
from framework.review_bundle import identifier
from framework.security import integer


@dataclass(frozen=True)
class Confirmation:
    source: str
    learned: date

    def __post_init__(self):
        if not identifier(self.source) or type(self.learned) is not date:
            raise ValueError("INVALID_CONFIRMATION")


@dataclass(frozen=True)
class Cue:
    """Labels, edges and confirmations are supplied by a trusted host, not extracted from text."""

    record: Record
    tags: tuple[str, ...] = ()
    links: tuple[str, ...] = ()
    confirmations: tuple[Confirmation, ...] = ()
    rebuild_minutes: float | None = None
    critical: bool = False
    muted: tuple[str, ...] = ()
    parent: str | None = None

    def __post_init__(self):
        if type(self.record) is not Record or type(self.critical) is not bool:
            raise ValueError("INVALID_CUE")
        if self.parent is not None and (
            self.record.kind != "fact"
            or not identifier(self.parent)
            or self.record.entity == self.parent
        ):
            raise ValueError("INVALID_PARENT")
        for labels in (self.tags, self.links, self.muted):
            if (
                type(labels) is not tuple
                or not all(identifier(x) for x in labels)
                or len(labels) != len(set(labels))
            ):
                raise ValueError("INVALID_LABELS")
        if type(self.confirmations) is not tuple or not all(
            type(c) is Confirmation and c.learned >= self.record.learned
            for c in self.confirmations
        ):
            raise ValueError("INVALID_CONFIRMATIONS")
        minutes = self.rebuild_minutes
        if minutes is not None and (
            type(minutes) not in (int, float)
            or not 0 <= minutes <= 10_000_000
            or not isfinite(minutes)
        ):
            raise ValueError("INVALID_COST")


@dataclass(frozen=True)
class EpisodeRange:
    """Explicit process boundary or owner-only historical lookup, inclusive dates."""

    purpose: str
    start: date
    through: date | None = None

    def __post_init__(self):
        if self.purpose not in ("since", "archive") or type(self.start) is not date:
            raise ValueError("INVALID_PERIOD")
        if self.purpose == "archive":
            if type(self.through) is not date or self.start > self.through:
                raise ValueError("INVALID_PERIOD")
        elif self.through is not None:
            raise ValueError("INVALID_PERIOD")

    def includes(self, record):
        if self.purpose == "archive":
            return (
                record.kind == "episode"
                and self.start <= record.effective <= self.through
            )
        return record.kind != "episode" or record.effective >= self.start


@dataclass(frozen=True)
class Policy:
    slots: int = 3
    max_bytes: int = 360
    hops: int = 2
    mode: str = "adaptive"
    episodes: EpisodeRange | None = None

    @property
    def archive(self):
        return self.episodes is not None and self.episodes.purpose == "archive"

    def __post_init__(self):
        if self.episodes is not None and type(self.episodes) is not EpisodeRange:
            raise ValueError("INVALID_PERIOD")
        if not all(
            integer(n) and n <= bound
            for n, bound in ((self.slots, 12), (self.max_bytes, 65536), (self.hops, 2))
        ) or self.mode not in ("none", "fixed", "adaptive"):
            raise ValueError("INVALID_POLICY")


@dataclass(frozen=True)
class Salience:
    age_days: int
    half_life: float | None
    confirmations: int
    score: float
    protected: bool

    @property
    def active(self):
        return self.protected or self.score >= 0.25


def salience(cue, horizon, policy):
    """Experimental activation only. This function never establishes truth or applicability."""
    if (
        type(cue) is not Cue
        or type(horizon) is not Horizon
        or type(policy) is not Policy
    ):
        raise ValueError("INVALID_INPUT")
    row = cue.record
    if row.scope != horizon.scope or row.learned > horizon.known_by:
        raise ValueError("OUTSIDE_VIEW")
    cutoff = min(horizon.valid_on, horizon.known_by)
    roots = {normalize_label(row.source)}
    latest = row.learned
    for event in sorted(cue.confirmations, key=lambda x: x.learned):
        root = normalize_label(event.source)
        if (
            root in roots
            or not row.authoritative
            or event.learned > cutoff
            or event.learned < row.effective
            or (row.until and event.learned >= row.until)
        ):
            continue
        roots.add(root)
        latest = event.learned
    n = len(roots) - 1
    age = max(0, (cutoff - (latest if policy.mode == "adaptive" else row.learned)).days)
    half = None
    if policy.mode == "fixed":
        half = 14.0
    elif policy.mode == "adaptive":
        cost = 1 + min(3, 0.5 * log2(1 + (cue.rebuild_minutes or 0) / 30))
        half = 14.0 * cost * (1 + 0.5 * min(n, 3))
    score = 1.0 if half is None else 2 ** (-age / half)
    return Salience(age, half, n, score, cue.critical or row.kind == "promise")


@dataclass(frozen=True)
class Trace:
    key: str
    path: tuple[str, ...]
    reason: str


@dataclass(frozen=True)
class Selection:
    status: str
    selected: tuple[str, ...] = ()
    trace: tuple[Trace, ...] = ()
    used_bytes: int = 0


@dataclass(frozen=True)
class Permission:
    """Explicit opt-in bound to exact cues, including their current content and relationships."""

    enabled: bool = False
    allowed: frozenset[Cue] = frozenset()

    def __post_init__(self):
        if (
            type(self.enabled) is not bool
            or type(self.allowed) is not frozenset
            or not all(type(c) is Cue for c in self.allowed)
        ):
            raise ValueError("INVALID_PERMISSION")


def _route(cues, horizon, topics, policy, permission):
    if type(policy) is not Policy or type(horizon) is not Horizon:
        raise ValueError("INVALID_REQUEST")
    if type(topics) is not tuple or not all(identifier(x) for x in topics):
        raise ValueError("INVALID_TOPICS")
    if not policy.slots or not policy.max_bytes:
        return Selection("budget"), {}
    if not topics:
        return Selection("unknown"), {}
    rows = []
    pool = {}
    # Filter scope before indexing. All current objections and replacement barriers
    # participate in judgment, even when their text may not be volunteered.
    for cue in cues:
        if type(cue) is not Cue:
            raise ValueError("INVALID_CUE")
        row = cue.record
        if row.scope != horizon.scope or row.learned > horizon.known_by:
            continue
        rows.append(row)
        # Apply the boundary before traversal, but after collecting revisions.
        if policy.episodes and not policy.episodes.includes(row):
            continue
        if permission is not None and (
            cue not in permission.allowed or row.kind in ("emotion", "self")
        ):
            continue
        pool[row.key] = cue
    view = MemoryView(horizon, rows)
    pool = {k: v for k, v in pool.items() if k in view.current}
    keys = frozenset(topics)
    queue = deque()
    seen = set()
    for k, cue in sorted(pool.items()):
        hit = keys.intersection(cue.tags)
        if not hit:
            continue
        if cue.record.kind == "fact" and (
            cue.record.excludes
            or cue.record.entity not in hit
            or view.resolve(*cue.record.subject_key, parent=cue.parent).status
            != "answer"
        ):
            continue
        seen.add(k)
        queue.append(((k,), hit))
    candidates, trace = [], []
    while queue:
        path, hit = queue.popleft()
        k = path[-1]
        cue = pool[k]
        strength = salience(cue, horizon, policy)
        if keys.intersection(cue.muted):
            trace.append(Trace(k, path, "muted"))
            continue
        if not strength.active and not policy.archive:
            trace.append(Trace(k, path, "faded"))
            continue
        rank = (
            not strength.protected,
            len(path),
            -len(hit),
            0 if policy.archive else -strength.score,
            -cue.record.learned.toordinal(),
            k,
        )
        candidates.append((rank, path, strength.protected))
        if len(path) > policy.hops:
            continue
        for child in sorted(cue.links):
            if (
                child in pool
                and child not in seen
                and pool[child].record.kind != "fact"
            ):
                seen.add(child)
                queue.append((path + (child,), hit))

    selected, identities = [], set()
    total, short = 0, False
    for _, path, protected in sorted(candidates):
        key = path[-1]
        row = pool[key].record
        identity = (
            row.kind if row.kind == "episode" else row.subject_key,
            row.value,
        )
        price = len(row.value.encode("utf-8")) + int(bool(selected))
        if identity in identities:
            reason = "repeat"
        elif len(selected) >= policy.slots:
            reason = "slots"
        elif total + price > policy.max_bytes:
            reason = "bytes"
        elif short and not protected:
            reason = "insufficient"
        else:
            reason = "kept"
            selected.append(key)
            total += price
            identities.add(identity)
        if protected and reason in ("slots", "bytes"):
            short = True
        trace.append(Trace(key, path, reason))
    status = (
        "insufficient"
        if short
        else "ready"
        if selected
        else "budget"
        if candidates
        else "unknown"
    )
    return Selection(status, tuple(selected), tuple(trace), total), pool


_DEFAULT_POLICY = Policy()
_SILENT = Permission()


def inspect(cues, horizon, topics, policy=_DEFAULT_POLICY):
    """Owner-only planning. A trace never grants permission to speak."""
    return _route(cues, horizon, topics, policy, None)[0]


def preview(cues, horizon, topics, policy=_DEFAULT_POLICY, *, permission=_SILENT):
    """Local text preview only. Recompute from a fresh authorized snapshot on every call."""
    if type(permission) is not Permission:
        raise ValueError("INVALID_PERMISSION")
    if type(policy) is not Policy:
        raise ValueError("INVALID_POLICY")
    if not permission.enabled or policy.archive:
        return ""
    plan, pool = _route(cues, horizon, topics, policy, permission)
    if plan.status != "ready":
        return ""
    return "\n".join(pool[k].record.value for k in plan.selected)
