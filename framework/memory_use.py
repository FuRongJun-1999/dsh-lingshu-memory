"""Opt-in, whole-message review over a complete, host-authorized current view.

The host supplies the participants, clock, purpose, denials and exact reviewed
wording. Nothing in a retrieved passage or a proposed draft can grant access.
Only the return value of release() is intended for an external listener.
"""

from dataclasses import dataclass
from datetime import date

from framework.memory_view import Horizon, MemoryView, Record, Scope
from framework.review_bundle import identifier
from framework.security import integer


def _label(value):
    return identifier(value) and value.isprintable() and value.strip() == value


def _audience(values):
    return type(values) is frozenset and all(_label(v) for v in values)


def _day(day):
    return type(day) is date and 1900 <= day.year <= 2199


def _purpose(value):
    return type(value) is str and value in ("private", "ask", "report", "remind")


@dataclass(frozen=True)
class Field:
    """An explicit lookup. Parent is an optional host-supplied classification."""

    entity: str
    attribute: str
    kind: str = "fact"
    parent: str | None = None

    def __post_init__(self):
        if (
            not _label(self.entity)
            or not _label(self.attribute)
            or type(self.kind) is not str
            or self.kind not in ("fact", "promise")
            or (self.kind == "promise" and self.attribute != "due")
            or (
                self.parent is not None
                and (
                    self.kind != "fact"
                    or not _label(self.parent)
                    or self.parent == self.entity
                )
            )
        ):
            raise ValueError("INVALID_FIELD")

    @property
    def key(self):
        return self.kind, self.entity, self.attribute

    def resolve(self, view):
        return view.resolve(*self.key, parent=self.parent)


@dataclass(frozen=True)
class Support:
    """Pin every active source of one required field, including its actual content."""

    field: Field
    records: frozenset[Record]
    expected: str = "answer"

    def __post_init__(self):
        if (
            type(self.field) is not Field
            or type(self.records) is not frozenset
            or not self.records
            or type(self.expected) is not str
            or self.expected not in ("answer", "conflict")
            or (self.expected == "conflict" and self.field.kind != "fact")
            or any(
                type(r) is not Record
                or r.entity not in (self.field.entity, self.field.parent)
                or r.attribute != self.field.attribute
                or r.kind != self.field.kind
                for r in self.records
            )
        ):
            raise ValueError("INVALID_SUPPORT")


@dataclass(frozen=True)
class Permit:
    """One complete plain-text message for one task, purpose and exact audience."""

    task: str
    purpose: str
    audience: frozenset[str]
    text: str
    supports: tuple[Support, ...]
    start: date
    until: date

    def __post_init__(self):
        if (
            not _label(self.task)
            or not _purpose(self.purpose)
            or not _audience(self.audience)
            or not self.audience
            or type(self.text) is not str
            or not self.text.strip()
            or not self.text.isprintable()
            or len(self.text.encode()) > 65536
            or not _day(self.start)
            or not _day(self.until)
            or self.start >= self.until
            or type(self.supports) is not tuple
            or not self.supports
            or any(type(s) is not Support for s in self.supports)
            or (
                self.purpose != "private"
                and any(s.expected == "conflict" for s in self.supports)
            )
            or len({s.field.key for s in self.supports}) != len(self.supports)
            or len({r.scope for s in self.supports for r in s.records}) != 1
            or (
                self.purpose == "remind"
                and not any(s.field.kind == "promise" for s in self.supports)
            )
        ):
            raise ValueError("INVALID_PERMIT")


@dataclass(frozen=True)
class Request:
    scope: Scope
    today: date
    task: str
    purpose: str
    # None means even one listener is unknown. Never drop a bystander.
    audience: frozenset[str] | None
    max_bytes: int = 360

    def __post_init__(self):
        if (
            type(self.scope) is not Scope
            or not _label(self.scope.subject)
            or not _day(self.today)
            or not _label(self.task)
            or not _purpose(self.purpose)
            or (self.audience is not None and not _audience(self.audience))
            or not integer(self.max_bytes)
            or self.max_bytes > 65536
        ):
            raise ValueError("INVALID_USE_REQUEST")


@dataclass(frozen=True)
class Snapshot:
    """Private host inputs, never a response. Absence of coverage means abstain."""

    records: tuple[Record, ...]
    permits: tuple[Permit, ...] = ()
    blocked: frozenset[Field] = frozenset()
    complete: bool = False

    def __post_init__(self):
        if (
            type(self.records) is not tuple
            or any(type(r) is not Record for r in self.records)
            or type(self.permits) is not tuple
            or any(type(p) is not Permit for p in self.permits)
            or type(self.blocked) is not frozenset
            or any(type(f) is not Field for f in self.blocked)
            or type(self.complete) is not bool
        ):
            raise ValueError("INVALID_USE_SNAPSHOT")


@dataclass(frozen=True)
class Review:
    """Owner-only. Never relay status, references or a preview to a listener."""

    status: str
    refs: tuple[str, ...] = ()
    text: str | None = None


def agenda(view, event):
    """Day-level promise status. Event IDs, never dates, identify commitments."""
    if type(view) is not MemoryView:
        raise ValueError("INVALID_VIEW")
    result = Field(event, "due", "promise").resolve(view)
    if result.status == "closed":
        reason = view.records[result.refs[0]].value
        return Review(
            reason if reason in ("cancelled", "completed") else "closed", result.refs
        )
    if result.status != "answer":
        return Review(result.status, result.refs)
    try:
        due = date.fromisoformat(result.value)
    except ValueError:
        return Review("invalid_date", result.refs)
    if not _day(due) or due.isoformat() != result.value:
        return Review("invalid_date", result.refs)
    day = view.horizon.valid_on
    return Review(
        "today" if day == due else "upcoming" if day < due else "past", result.refs
    )


def revise_due(snapshot, expected, today, *, key, source, action, due=None):
    """Propose one host-confirmed event revision. The host must recheck before append.

    Only a single known open version may be targeted. Late replies cannot close
    a rescheduled event. 'move' supersedes it starting today, not retroactively.
    """
    if (
        type(snapshot) is not Snapshot
        or not snapshot.complete
        or type(expected) is not Record
        or expected.kind != "promise"
        or expected.attribute != "due"
        or expected.until is not None
        or not _day(today)
        or not _label(key)
        or not _label(source)
        or type(action) is not str
        or action not in ("move", "cancelled", "completed")
        or (action == "move" and (not _day(due) or due < today))
        or (action != "move" and due is not None)
    ):
        raise ValueError("INVALID_REVISION")
    horizon = Horizon(expected.scope, today, today)
    view = MemoryView(horizon, snapshot.records)
    current = agenda(view, expected.entity)
    if (
        current.status not in ("upcoming", "today", "past")
        or current.refs != (expected.key,)
        or view.records.get(expected.key) != expected
        or any(r.scope == expected.scope and r.key == key for r in snapshot.records)
        or any(
            r.subject_key == expected.subject_key
            and r.authoritative
            and r.effective > today
            for r in view.records.values()
        )
    ):
        raise ValueError("REVIEW_REQUIRED")
    result = Record(
        key,
        expected.scope,
        source,
        expected.entity,
        "due",
        due.isoformat() if action == "move" else action,
        today,
        today,
        kind="promise",
        action="correct" if action == "move" else "close",
        replaces=expected.key,
    )
    revised = MemoryView(horizon, (*snapshot.records, result))
    decision = agenda(revised, expected.entity)
    if decision.refs != (key,) or decision.status not in (
        ("today", "upcoming") if action == "move" else (action,)
    ):
        raise ValueError("REVIEW_REQUIRED")
    return result


def _check_inputs(request, snapshot):
    if type(request) is not Request or type(snapshot) is not Snapshot:
        raise ValueError("INVALID_USE_INPUT")
    if not snapshot.complete:
        return "incomplete"
    if not request.audience:
        return "unknown_audience"
    if request.purpose in ("private", "remind") and request.audience != frozenset(
        {request.scope.subject}
    ):
        return "private_only"
    return None


def _matches(permit, request):
    return (
        permit.task == request.task
        and permit.purpose == request.purpose
        and permit.audience == request.audience
        and permit.start <= request.today < permit.until
        and all(r.scope == request.scope for s in permit.supports for r in s.records)
    )


def _inspect_support(view, support, blocked):
    field = support.field
    if field.key in blocked or (field.kind, field.parent, field.attribute) in blocked:
        return Review("blocked")
    if field.kind == "promise":
        result = agenda(view, field.entity)
        if result.status != "today":
            return result
    else:
        result = field.resolve(view)
        if result.status != support.expected:
            return Review(
                "changed" if result.status == "answer" else result.status, result.refs
            )
    if frozenset(view.records[k] for k in result.refs) != support.records:
        return Review("changed", result.refs)
    return Review("ready", result.refs)


def review(request, snapshot):
    """Recompute from the full view before inspecting pins. No top-k projection."""
    reason = _check_inputs(request, snapshot)
    if reason:
        return Review(reason)
    matches = [p for p in snapshot.permits if _matches(p, request)]
    if len(matches) != 1:
        return Review("ambiguous" if matches else "not_permitted")
    permit = matches[0]
    try:
        view = MemoryView(
            Horizon(request.scope, request.today, request.today), snapshot.records
        )
    except ValueError:
        return Review("invalid_view")
    blocked = {f.key for f in snapshot.blocked}
    refs = []
    for support in permit.supports:
        check = _inspect_support(view, support, blocked)
        if check.status != "ready":
            return check
        refs.extend(check.refs)
    if len(permit.text.encode()) > request.max_bytes:
        return Review("budget")
    return Review("ready", tuple(dict.fromkeys(refs)), permit.text)


def release(request, snapshot, candidate):
    """Use a fresh host snapshot at the output boundary. Return plain text or None."""
    if type(candidate) is not str:
        return None
    result = review(request, snapshot)
    if result.status != "ready" or candidate != result.text:
        return None
    return result.text
