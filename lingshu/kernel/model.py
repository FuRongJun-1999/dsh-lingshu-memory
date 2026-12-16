"""Values crossing the host/kernel boundary. No I/O, clock, model or plugin discovery."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from math import isfinite


# Controls have no evidentiary weight. Keep the owner-only kinds local to
# their shelf so that unrelated third-party readers can still use those names.
def control_kind(part, kind):
    if kind == "filing" and part in ("diary", "contacts", "library"):
        return True
    if part == "library" and kind in ("saved_search", "excerpt", "bookmark"):
        return True
    return kind in ("asset", "attention") or (
        part == "contacts"
        and kind in ("person", "relation", "contact_item", "experience")
    )


class Rejected(ValueError):
    """A stable reason code, never the caller's text."""


def check(ok, reason):
    if not ok:
        raise Rejected(reason)


def text(value, limit=128):
    return (
        type(value) is str
        and 0 < len(value) <= limit
        and bool(value.strip())
        and not any(
            ord(c) < 32 and c not in "\n\t\r" or 0xD800 <= ord(c) <= 0xDFFF
            for c in value
        )
    )


def key(value):
    return (
        type(value) is str
        and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}", value) is not None
    )


def number(value, limit=10_000_000):
    return type(value) in (float, int) and 0 <= value <= limit and isfinite(value)


def instant(value):
    return (
        type(value) is datetime
        and value.utcoffset() is not None
        and 1900 <= value.year <= 2199
    )


def parse_time(value):
    check(type(value) is str, "time")
    try:
        parsed = datetime.fromisoformat(value)
    except (ValueError, OverflowError):
        raise Rejected("time") from None
    check(instant(parsed), "time")
    return parsed


def keys(items, limit=32):
    return (
        type(items) is tuple
        and len(items) <= limit
        and all(map(key, items))
        and len(items) == len(set(items))
    )


@dataclass(frozen=True)
class Scope:
    project: str
    owner: str

    def __post_init__(self):
        check(key(self.project) and key(self.owner), "scope")


@dataclass(frozen=True)
class Feeling:
    """Already normalized personal deviation. Expression is never used as a substitute."""

    deviation: float | None = None
    expression: float | None = None

    def __post_init__(self):
        check(
            all(v is None or number(v, 1) for v in (self.deviation, self.expression)),
            "feeling",
        )

    @classmethod
    def predicted(
        cls, *, forecast_at, seen_at, expected, observed, scale=1, expression=None
    ):
        check(
            instant(forecast_at) and instant(seen_at) and forecast_at < seen_at,
            "late_forecast",
        )
        check(number(scale) and scale > 0, "scale")
        for v in (expected, observed):
            check(
                v is None or (type(v) in (int, float) and -1e6 <= v <= 1e6), "feeling"
            )
        diff = (
            None
            if observed is None or expected is None
            else min(1.0, abs(observed - expected) / scale)
        )
        return cls(diff, expression)


@dataclass(frozen=True)
class Cost:
    """Comparable minutes only. Acquisition is sunk. None means not measured."""

    acquisition: float | None = None
    rebuild: float | None = None
    verify: float | None = None
    chance: float | None = None
    maintenance: float = 0

    def __post_init__(self):
        check(
            all(
                x is None or number(x)
                for x in (self.acquisition, self.rebuild, self.verify)
            )
            and (self.chance is None or number(self.chance, 1))
            and number(self.maintenance),
            "cost",
        )


@dataclass(frozen=True)
class Trial:
    """A host-labelled outcome, with a preassigned split and an independent source root."""

    method: str
    version: str
    split: str
    inputs: tuple[tuple[str, bool], ...]
    passed: bool

    def __post_init__(self):
        check(
            text(self.method, 80)
            and key(self.version)
            and self.split in ("learn", "check", "transfer"),
            "trial",
        )
        check(
            type(self.passed) is bool
            and type(self.inputs) is tuple
            and 1 <= len(self.inputs) <= 8,
            "trial",
        )
        check(
            all(
                type(x) is tuple
                and len(x) == 2
                and text(x[0], 48)
                and type(x[1]) is bool
                for x in self.inputs
            ),
            "trial",
        )
        check(len({x[0] for x in self.inputs}) == len(self.inputs), "trial")


@dataclass(frozen=True)
class Note:
    """An immutable edition. References bind to exact ids and never float to later editions."""

    id: str
    part: str
    kind: str
    title: str
    body: str
    event: str
    occurred: datetime
    source: str
    origin: str = "stated"
    role: str = "normal"
    tags: tuple[str, ...] = ()
    until: datetime | None = None
    due: datetime | None = None
    paths: tuple[tuple[str, ...], ...] = ()
    against: tuple[str, ...] = ()
    complete: bool = True
    feeling: Feeling = Feeling()
    cost: Cost = Cost()
    trial: Trial | None = None

    def __post_init__(self):
        check(all(map(key, (self.id, self.part, self.kind, self.source))), "identifier")
        check(
            text(self.title, 96) and text(self.body, 16000) and text(self.event, 96),
            "content",
        )
        check(
            self.origin in ("stated", "observed", "inferred", "retold", "imagined"),
            "origin",
        )
        check(self.role in ("normal", "duty", "personal", "review", "control"), "role")
        check(
            instant(self.occurred)
            and (
                self.until is None or instant(self.until) and self.until > self.occurred
            ),
            "time",
        )
        check(
            self.due is None
            or instant(self.due)
            and self.due >= self.occurred
            and self.kind == "promise",
            "due",
        )
        check(
            type(self.tags) is tuple
            and len(self.tags) <= 20
            and all(text(s, 48) for s in self.tags)
            and len(set(self.tags)) == len(self.tags),
            "tags",
        )
        check(
            type(self.paths) is tuple
            and len(self.paths) <= 16
            and all(p and keys(p) for p in self.paths),
            "paths",
        )
        check(
            len({frozenset(p) for p in self.paths}) == len(self.paths), "duplicate_path"
        )
        check(keys(self.against) and self.id not in self.references, "reference")
        check(
            type(self.complete) is bool
            and type(self.feeling) is Feeling
            and type(self.cost) is Cost,
            "metadata",
        )
        check(
            (self.trial is None and self.kind != "trial")
            or (
                type(self.trial) is Trial
                and self.kind == "trial"
                and self.part == "diary"
                and self.origin == "observed"
            ),
            "trial",
        )
        # Owner controls live in the same journal but cannot assert, challenge,
        # fulfil, or become evidence for a fact. Plugins own the payload schemas.
        check(
            control_kind(self.part, self.kind) == (self.role == "control")
            and (
                self.role != "control"
                or (
                    self.origin == "stated"
                    and not self.complete
                    and not self.references
                    and not self.tags
                    and self.trial is None
                )
            ),
            "control",
        )
        check(self.kind != "feeling" or self.until is not None, "feeling_end")
        check(
            self.kind != "promise"
            or (self.role == "duty" and self.origin == "stated" and self.until is None),
            "promise",
        )

    @property
    def references(self):
        return frozenset(self.against).union(*self.paths)

    @property
    def root(self):
        # A possible explanation is not a verified observation.
        return (
            self.role != "control"
            and not self.paths
            and self.origin in ("observed", "stated")
            and self.kind != "hypothesis"
        )


@dataclass(frozen=True)
class Change:
    op: str
    target: str | None = None
    note: Note | None = None
    # Optional operator-supplied provenance. Never ranked as a second fact.
    utterance: str | None = None
    # A bounded exception may apply to exactly one named subject.
    subject: str | None = None

    def __post_init__(self):
        check(
            self.op
            in (
                "add",
                "correct",
                "change",
                "override",
                "withdraw",
                "close",
                "archive",
                "restore",
            ),
            "action",
        )
        check(
            self.utterance is None
            or (
                self.op in ("add", "correct", "change", "override", "withdraw", "close")
                and text(self.utterance, 4000)
            ),
            "utterance",
        )
        check((self.target is None if self.op == "add" else key(self.target)), "target")
        check(
            (
                type(self.note) is Note
                if self.op in ("add", "correct", "change", "override")
                else self.note is None
            ),
            "note",
        )
        check(
            self.subject is None
            or self.op == "override"
            and valid_subject(self.subject),
            "subject",
        )
        if self.op == "override":
            check(
                self.note.part == "contacts"
                and self.note.kind == "preference"
                and self.note.origin == "stated"
                and self.note.until is not None
                and self.note.complete
                and not self.note.references,
                "override",
            )


def valid_subject(value):
    return (
        text(value, 48)
        and value == value.strip()
        and not any(ord(c) < 32 for c in value)
    )


@dataclass(frozen=True)
class Commit:
    token: str
    known: datetime
    changes: tuple[Change, ...]
    digest: str


@dataclass(frozen=True)
class Receipt:
    revision: int
    digest: str
    duplicate: bool
    ids: tuple[str, ...]


@dataclass(frozen=True)
class Horizon:
    valid_at: datetime
    known_by: datetime
    subject: str | None = None

    def __post_init__(self):
        check(instant(self.valid_at) and instant(self.known_by), "time")
        check(self.subject is None or valid_subject(self.subject), "subject")
