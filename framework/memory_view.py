"""Pure, day-resolution judgments for one host-authorized synthetic view.

Eligibility, attention and permission to volunteer a memory are distinct.
No body is interpreted as an instruction, clock, identity or permission.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from unicodedata import normalize

from framework.review_bundle import identifier


def _day(value):
    if type(value) is not date or not 1900 <= value.year <= 2199:
        raise ValueError("INVALID_DAY")


def _labels(values):
    return (
        type(values) is tuple
        and all(identifier(v) for v in values)
        and len(set(values)) == len(values)
    )


def normalize_label(text):
    return normalize("NFKC", text).casefold().strip()


def _valid_value(text):
    return (
        type(text) is str
        and bool(text.strip())
        and not any(0xD800 <= ord(ch) <= 0xDFFF for ch in text)
    )


@dataclass(frozen=True)
class Scope:
    project: str
    subject: str

    def __post_init__(self):
        if not identifier(self.project) or not identifier(self.subject):
            raise ValueError("INVALID_SCOPE")


@dataclass(frozen=True)
class Horizon:
    scope: Scope
    valid_on: date
    known_by: date

    def __post_init__(self):
        if type(self.scope) is not Scope:
            raise ValueError("INVALID_SCOPE")
        _day(self.valid_on)
        _day(self.known_by)


@dataclass(frozen=True)
class Record:
    key: str
    scope: Scope
    source: str
    entity: str
    attribute: str
    value: str
    effective: date
    learned: date
    kind: str = "fact"
    origin: str = "stated"
    action: str = "state"
    until: date | None = None
    replaces: str | None = None
    excludes: tuple[str, ...] = ()
    withdrawn: bool = False

    def __post_init__(self):
        if (
            type(self.scope) is not Scope
            or type(self.withdrawn) is not bool
            or not all(
                identifier(x)
                for x in (self.key, self.source, self.entity, self.attribute)
            )
            or not _valid_value(self.value)
            or not _labels(self.excludes)
        ):
            raise ValueError("INVALID_RECORD")
        if self.kind not in ("fact", "emotion", "self", "promise", "episode"):
            raise ValueError("INVALID_KIND")
        if self.origin not in ("stated", "observed", "role", "joke", "guess", "retold"):
            raise ValueError("INVALID_ORIGIN")
        if self.action not in ("state", "change", "temporary", "correct", "close"):
            raise ValueError("INVALID_ACTION")
        _day(self.effective)
        _day(self.learned)
        if self.until is not None:
            _day(self.until)
            if self.until <= self.effective:
                raise ValueError("INVALID_END")
        if self.action == "temporary" and self.until is None:
            raise ValueError("MISSING_END")
        if self.kind == "emotion" and self.until != self.effective + timedelta(days=1):
            raise ValueError("ONE_DAY_REPORT_REQUIRED")
        if self.kind != "fact" and self.excludes:
            raise ValueError("INVALID_EXCLUSION")
        if self.action == "close" and (
            self.kind != "promise" or self.until is not None
        ):
            raise ValueError("INVALID_CLOSE")
        if self.action in ("correct", "close"):
            if (
                not identifier(self.replaces)
                or self.key == self.replaces
                or not self.authoritative
            ):
                raise ValueError("INVALID_TARGET")
        elif self.replaces is not None:
            raise ValueError("UNEXPECTED_TARGET")

    @property
    def authoritative(self):
        return self.origin == "stated" or (
            self.origin == "observed" and self.kind in ("fact", "episode")
        )

    @property
    def subject_key(self):
        return (self.kind, self.entity, self.attribute)


@dataclass(frozen=True)
class Judgment:
    status: str
    refs: tuple[str, ...] = ()
    value: str | None = None


class MemoryView:
    """An in-process projection for inspection, never an authorization capability."""

    def __init__(self, horizon, records):
        if type(horizon) is not Horizon:
            raise ValueError("INVALID_HORIZON")
        self.horizon = horizon
        self.records = {}
        groups = {}
        for row in records:
            if type(row) is not Record:
                raise ValueError("INVALID_RECORD")
            if row.scope != horizon.scope or row.learned > horizon.known_by:
                continue
            if row.key in self.records:
                raise ValueError("DUPLICATE_KEY")
            self.records[row.key] = row
        for row in self.records.values():
            if row.replaces is None:
                continue
            old = self.records.get(row.replaces)
            if (
                old is None
                or not old.authoritative
                or old.action == "close"
                or old.subject_key != row.subject_key
                or old.learned > row.learned
                or (row.action == "close" and row.effective < old.effective)
            ):
                raise ValueError("UNBOUND_REVISION")
        roots = _lineage_roots(self.records)
        self._modes = {}
        self._episodes = {}
        for row in self.records.values():
            root = self.records[roots[row.key]]
            mode = (
                root.action
                if row.action == "correct" or root.action == "change"
                else row.action
            )
            if mode == "temporary" and row.until is None:
                raise ValueError("MISSING_END")
            self._modes[row.key] = mode
            key = row.subject_key
            if row.kind == "episode":
                # Two independent episodes can describe the same thing differently.
                key = ("episode", roots[row.key])
                self._episodes[row.key] = key
            groups.setdefault(key, []).append(row)
        self._decisions = {
            key: _judge(group, horizon.valid_on, self._modes)
            for key, group in groups.items()
        }
        self.current = frozenset(
            key
            for result in self._decisions.values()
            if result.status == "answer"
            for key in result.refs
        )

    def episode(self, key):
        return self._decisions.get(self._episodes.get(key), Judgment("unknown"))

    def resolve(self, kind, entity, attribute, *, parent=None):
        """Parent (if supplied) comes from the host's taxonomy, never a similar word."""
        if kind not in ("fact", "emotion", "self", "promise") or not all(
            identifier(x) for x in (entity, attribute)
        ):
            raise ValueError("INVALID_QUESTION")
        direct = self._decisions.get((kind, entity, attribute), Judgment("unknown"))
        if parent is None:
            return direct
        if kind != "fact" or not identifier(parent) or parent == entity:
            raise ValueError("INVALID_PARENT")
        if direct.status in ("conflict", "withdrawn", "closed"):
            return direct
        general = self._decisions.get((kind, parent, attribute), Judgment("unknown"))
        exceptions = [
            self.records[k] for k in general.refs if entity in self.records[k].excludes
        ]
        if direct.status == "answer" and (
            not exceptions
            or any(
                self._modes[k] == "temporary"
                or self.records[k].effective >= max(e.effective for e in exceptions)
                for k in direct.refs
            )
        ):
            return direct
        if exceptions:
            return Judgment("exception", general.refs)
        return direct if general.status == "unknown" else general


def _lineage_roots(records):
    checked = {}
    for row in records.values():
        path = set()
        while row.replaces is not None and row.key not in checked:
            if row.key in path:
                raise ValueError("REVISION_CYCLE")
            path.add(row.key)
            row = records[row.replaces]
        root = checked.get(row.key, row.key)
        checked[row.key] = root
        for key in path:
            checked[key] = root
    return checked


def _judge(rows, at, modes):
    facts = [e for e in rows if e.authoritative and e.effective <= at]
    # Keep the correction barrier even if its content is later withdrawn.
    by_key = {e.key: e for e in rows}
    superseded = set()
    for e in facts:
        target = e.replaces
        while target is not None and target not in superseded:
            superseded.add(target)
            target = by_key[target].replaces
    latest = [e for e in facts if e.key not in superseded]
    # A correction inherits the original event's temporal role. Its effective
    # date replaces the old boundary, even when it moves back in time.
    boundary = max(
        (e.effective for e in latest if modes[e.key] == "change"), default=date.min
    )
    pool = [
        e
        for e in latest
        if not e.withdrawn
        and (e.until is None or at < e.until)
        and (e.effective >= boundary or modes[e.key] == "temporary")
    ]
    temporary = [e for e in pool if modes[e.key] == "temporary"]
    if temporary:
        pool = temporary
    if not pool:
        if any(e.withdrawn for e in facts):
            return Judgment("withdrawn")
        if not facts or facts[0].kind == "emotion":
            return Judgment("unknown")
        return Judgment("expired")
    refs = tuple(sorted(e.key for e in pool))
    if len({(e.value, e.action == "close", frozenset(e.excludes)) for e in pool}) != 1:
        return Judgment("conflict", refs)
    if pool[0].action == "close":
        return Judgment("closed", refs)
    return Judgment("answer", refs, pool[0].value)
