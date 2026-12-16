"""Pure append/verify logic. A commit is one indivisible, host-stamped batch."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, fields
from datetime import datetime
from itertools import chain
from typing import Protocol

from .model import (
    Change,
    Commit,
    Cost,
    Feeling,
    Horizon,
    Note,
    Receipt,
    Rejected,
    Scope,
    Trial,
    check,
    instant,
    key,
    parse_time,
)


def unique(items):
    check(len(dict(items)) == len(items), "duplicate_field")
    return dict(items)


def loads(blob):
    def reject_constant(_):
        raise Rejected("number")

    try:
        return json.loads(
            blob, object_pairs_hook=unique, parse_constant=reject_constant
        )
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise Rejected("json") from exc


def canonical(obj):
    def encode(o):
        if type(o) is datetime:
            return o.isoformat()
        raise Rejected("value")

    return json.dumps(
        obj,
        ensure_ascii=False,
        sort_keys=True,
        allow_nan=False,
        default=encode,
        separators=(",", ":"),
    )


def digest(obj):
    return hashlib.sha256(canonical(obj).encode("utf-8")).hexdigest()


def sequence(raw):
    check(type(raw) is list, "sequence")
    return tuple(raw)


def note_from(raw):
    check(type(raw) is dict, "note")
    values = dict(raw)
    for name in ("occurred", "until", "due"):
        if name in values and values[name] is not None:
            values[name] = parse_time(values[name])
    for name in ("tags", "against"):
        if name in values:
            values[name] = sequence(values[name])
    if "paths" in values:
        values["paths"] = tuple(sequence(p) for p in sequence(values["paths"]))
    try:
        for name, ctor in (("feeling", Feeling), ("cost", Cost)):
            if name in values:
                values[name] = ctor(**values[name])
        if values.get("trial") is not None:
            trial = dict(**values["trial"])
            trial["inputs"] = tuple(sequence(r) for r in sequence(trial["inputs"]))
            values["trial"] = Trial(**trial)
        return Note(**values)
    except (KeyError, TypeError) as exc:
        raise Rejected("note_fields") from exc


def change_from(data):
    check(
        type(data) is dict
        and "op" in data
        and set(data) <= {"op", "target", "note", "utterance", "subject"},
        "change_fields",
    )
    raw = data.get("note")
    return Change(
        data["op"],
        data.get("target"),
        None if raw is None else note_from(raw),
        data.get("utterance"),
        data.get("subject"),
    )


def check_batch(changes):
    check(
        type(changes) is tuple
        and 1 <= len(changes) <= 4096
        and all(type(c) is Change for c in changes),
        "changes",
    )


def _descendants(target, successor):
    # Edges point to new editions only. The graph is acyclic by construction.
    while target is not None:
        yield target
        target = successor.get(target)


# Only exact original imports are interchangeable. Preserve distinct views
# and avoid sharing an exception with a successor or a different source.
_VIEW_FIELDS = tuple(f.name for f in fields(Note) if f.name != "id")


def _original(note, prior, utterance):
    return prior, utterance, tuple(getattr(note, key) for key in _VIEW_FIELDS)


def original_key(row):
    return (
        row.override_of,
        row.subject,
        _original(row.note, row.predecessor, row.utterance),
    )


def _preference_key(note, prior, utterance):
    if note.part == "contacts" and note.kind == "preference" and prior is None:
        return _original(note, prior, utterance)
    return note.id


class _Index:
    """Rebuilt during verified replay. Never persisted or trusted separately."""

    def __init__(self):
        self.items = {}
        self.successor = {}
        self.temporary = set()
        self.windows = {}
        self.defaults = {}
        self.closed = set()
        self.archived = set()
        self.withdrawn = set()
        self.assignments = {}

    def apply(self, changes):
        for c in changes:
            if c.note:
                n = c.note
                self.items[n.id] = n
                if n.trial:
                    self.assignments[n.source] = (
                        n.trial.method,
                        n.trial.version,
                        n.trial.split,
                    )
                if c.op == "override":
                    self.temporary.add(n.id)
                    scope = (self.defaults[c.target], c.subject)
                    self.windows.setdefault(scope, []).append(c)
                else:
                    if n.part == "contacts" and n.kind == "preference":
                        self.defaults[n.id] = _preference_key(n, c.target, c.utterance)
                    if c.target:
                        self.successor[c.target] = n.id
            elif c.op == "close":
                self.closed.update(_descendants(c.target, self.successor))
            elif c.op == "withdraw":
                self.withdrawn.add(c.target)
            elif c.op == "archive":
                self.archived.add(c.target)
            elif c.op == "restore":
                self.archived.remove(c.target)

    def _ended(self, name, known):
        successor = self.successor.get(name)
        return name in self.closed or (
            successor is not None and self.items[successor].occurred <= known
        )

    def validate(self, changes, known):
        additions = {c.note.id for c in changes if c.note}
        check(
            len(additions) == sum(c.note is not None for c in changes)
            and all(k not in self.items for k in additions),
            "duplicate_id",
        )
        targets = {c.target for c in changes if c.target}
        check(
            len(targets) == sum(c.target is not None for c in changes),
            "duplicate_target",
        )
        withdrawn = {c.target for c in changes if c.op == "withdraw"}
        assignments = {}
        proposed = {}
        for c in changes:
            n = c.note
            if n:
                check(
                    all(
                        (k in self.items or k in additions)
                        and k not in self.withdrawn
                        and k not in withdrawn
                        for k in n.references
                    ),
                    "missing_reference",
                )
                check(
                    n.occurred <= known
                    or (
                        n.origin == "stated"
                        and n.kind in ("promise", "preference", "agreement")
                    ),
                    "future_observation",
                )
                if n.trial:
                    # A withdrawal suppresses content but cannot recycle its source into a new split.
                    identity = (n.trial.method, n.trial.version, n.trial.split)
                    previous = self.assignments.get(
                        n.source, assignments.setdefault(n.source, identity)
                    )
                    check(previous == identity, "trial_lineage")
            if c.target is None:
                continue
            k = c.target
            check(k in self.items and k not in self.withdrawn, "missing_target")
            old = self.items[k]
            if c.op == "override":
                # An exception is tied to one exact default, never to its successors.
                check(
                    (old.part, old.kind, old.event) == (n.part, n.kind, n.event)
                    and old.root
                    and old.complete
                    and not old.against
                    and k not in self.temporary
                    and k not in self.archived
                    and not self._ended(k, n.occurred)
                    and old.occurred <= n.occurred
                    and (old.until is None or n.until <= old.until),
                    "override",
                )
                scope = (self.defaults[k], c.subject)
                batch = proposed.setdefault(scope, [])
                for existing in chain(self.windows.get(scope, ()), batch):
                    check(
                        existing.note.id in self.withdrawn
                        or existing.note.id in withdrawn
                        or existing.target in self.withdrawn
                        or existing.target in withdrawn
                        or self._ended(existing.target, n.occurred)
                        or n.until <= existing.note.occurred
                        or n.occurred >= existing.note.until,
                        "override_overlap",
                    )
                batch.append(c)
            elif c.op in ("correct", "change"):
                check(k not in self.temporary, "override")
                check(k not in self.successor and k not in self.closed, "stale_target")
                check(
                    (n.part, n.kind, n.event) == (old.part, old.kind, old.event),
                    "wrong_lineage",
                )
                check(n.origin in ("observed", "stated"), "unconfirmed_revision")
                if old.against:
                    # Do not downgrade a challenge by silently rewriting it to an ungrounded
                    # objection. Changing its premise or target requires an explicit withdrawal.
                    check(
                        n.complete
                        and n.against == old.against
                        and n.paths == old.paths,
                        "unconfirmed_revision",
                    )
                if old.trial:
                    check(n.source == old.source, "trial_lineage")
                check(
                    n.occurred == old.occurred
                    if c.op == "correct"
                    else n.occurred >= old.occurred,
                    "effective_time",
                )
                check(k not in n.references, "self_replacement")
            elif c.op == "close":
                check(old.kind == "promise", "not_promise")
                check(old.occurred <= known and not self._ended(k, known), "not_active")
                # Closing an active duty also cancels all pre-entered future versions.
                pending = set(_descendants(k, self.successor)) - {k}
                check(not pending & targets, "duplicate_target")
            elif c.op == "archive":
                check(
                    k not in self.archived
                    and (old.role != "duty" or self._ended(k, known)),
                    "protected",
                )
            elif c.op == "restore":
                check(k in self.archived, "not_archived")


def _change_data(change):
    # Keep the canonical bytes of earlier entries, including their hash chain.
    raw = asdict(change)
    if change.utterance is None:
        del raw["utterance"]
    if change.subject is None:
        del raw["subject"]
    return raw


def _commit_data(commit):
    return {
        "token": commit.token,
        "known": commit.known,
        "changes": [_change_data(c) for c in commit.changes],
        "digest": commit.digest,
    }


def _stamp(head, token, known, changes):
    return digest([head, token, known, [_change_data(c) for c in changes]])


@dataclass(frozen=True)
class Ledger:
    scope: Scope
    commits: tuple[Commit, ...] = ()

    @property
    def head(self):
        return (
            self.commits[-1].digest
            if self.commits
            else digest(["lingshu/1", asdict(self.scope)])
        )

    def includes(self, checkpoint):
        return checkpoint == Ledger(self.scope).head or any(
            c.digest == checkpoint for c in self.commits
        )

    def lookup(self, token):
        """A prior storage acknowledgement never proves an action used the record."""
        check(key(token), "stamp")
        for i, c in enumerate(self.commits, 1):
            if token == c.token:
                return {"status": "committed", "revision": i, "head": c.digest}
        return {"status": "unknown"}

    def append(self, changes, *, expected, token, known):
        check(key(token) and instant(known), "stamp")
        check_batch(changes)
        for i, old in enumerate(self.commits, 1):
            if token == old.token:
                check(
                    canonical([_change_data(c) for c in changes])
                    == canonical([_change_data(c) for c in old.changes]),
                    "token_conflict",
                )
                return self, Receipt(
                    i, old.digest, True, tuple(c.note.id for c in old.changes if c.note)
                )
        check(expected == self.head, "stale_snapshot")
        check(not self.commits or self.commits[-1].known <= known, "clock_regression")
        index = _Index()
        for commit in self.commits:
            index.apply(commit.changes)
        index.validate(changes, known)
        stamp = _stamp(self.head, token, known, changes)
        event = Commit(token, known, changes, stamp)
        return Ledger(self.scope, (*self.commits, event)), Receipt(
            len(self.commits) + 1,
            stamp,
            False,
            tuple(c.note.id for c in changes if c.note),
        )

    def dump(self):
        return (
            canonical(
                {
                    "format": "lingshu/1",
                    "scope": asdict(self.scope),
                    "head": self.head,
                    "commits": [_commit_data(c) for c in self.commits],
                }
            )
            + "\n"
        )

    @classmethod
    def load(cls, blob, scope):
        data = loads(blob)
        check(
            type(scope) is Scope
            and type(data) is dict
            and set(data) == {"scope", "format", "head", "commits"}
            and data["format"] == "lingshu/1",
            "format",
        )
        check(data["scope"] == asdict(scope), "scope")
        head = cls(scope).head
        index = _Index()
        commits = []
        tokens = set()
        for event in sequence(data["commits"]):
            check(
                type(event) is dict
                and set(event) == {"token", "known", "changes", "digest"},
                "commit",
            )
            token = event["token"]
            known = parse_time(event["known"])
            check(
                key(token)
                and token not in tokens
                and (not commits or commits[-1].known <= known),
                "integrity",
            )
            changes = tuple(change_from(c) for c in sequence(event["changes"]))
            check_batch(changes)
            index.validate(changes, known)
            head = _stamp(head, token, known, changes)
            check(head == event["digest"], "integrity")
            tokens.add(token)
            commits.append(Commit(token, known, changes, head))
            index.apply(changes)
        out = cls(scope, tuple(commits))
        check(
            data["head"] == out.head and blob == out.dump(),
            "integrity",
        )
        return out


class Store(Protocol):
    scope: Scope

    def read(self) -> Ledger: ...
    def write(
        self, changes: tuple[Change, ...], *, expected: str, token: str, known: datetime
    ) -> Receipt: ...


@dataclass(frozen=True)
class Edition:
    note: Note
    known: datetime
    revision: int
    predecessor: str | None
    state: str
    archived: bool
    utterance: str | None = None
    override_of: str | None = None
    subject: str | None = None


def project(log: Ledger, horizon: Horizon):
    """Current withdrawal is retroactive. Archive affects navigation, not evidence."""
    hidden = set()
    archived = set()
    replaced = set()
    closed = set()
    successor = {}
    temporary = {}
    active = {}
    rows = []
    for rev, commit in enumerate(log.commits, 1):
        for c in commit.changes:
            if c.op == "withdraw":
                hidden.add(c.target)
            elif c.op == "archive":
                archived.add(c.target)
            elif c.op == "restore":
                archived.discard(c.target)
            if commit.known > horizon.known_by:
                continue
            if c.op == "override":
                if c.note.occurred <= horizon.valid_at:
                    temporary[c.note.id] = c
                    rows.append((c.note, commit.known, rev, None, c.utterance))
                continue
            if c.note and c.target:
                successor[c.target] = c.note.id
            if c.note is not None and c.note.occurred <= horizon.valid_at:
                if c.target:
                    replaced.add(c.target)
                rows.append((c.note, commit.known, rev, c.target, c.utterance))
            if c.op == "close" and commit.known <= horizon.valid_at:
                closed.update(_descendants(c.target, successor))
    # Withdrawal is retroactive. Only resolve windows after seeing the full
    # journal. A specific subject wins over the unqualified window, regardless
    # of arrival order. Overlap at the same specificity is rejected on write.
    defaults = (
        {
            n.id: _preference_key(n, prior, utterance)
            for n, _, _, prior, utterance in rows
            if n.part == "contacts" and n.kind == "preference" and n.id not in temporary
        }
        if temporary
        else {}
    )
    for k, c in temporary.items():
        target = defaults[c.target]
        if (
            k not in hidden
            and c.target not in hidden
            and c.target not in replaced
            and horizon.valid_at < c.note.until
            and (c.subject is None or c.subject == horizon.subject)
            and (target not in active or c.subject is not None)
        ):
            active[target] = k
    result = []
    for n, known, rev, prior, utterance in rows:
        exception = temporary.get(n.id)
        if n.id in hidden or (exception and exception.target in hidden):
            continue
        state = "live"
        if n.id in replaced:
            state = "superseded"
        elif n.id in closed:
            state = "closed"
        elif n.until and horizon.valid_at >= n.until:
            state = "expired"
        elif defaults.get(n.id) in active:
            state = "overridden"
        elif exception and exception.target in replaced:
            state = "superseded"
        elif exception and active.get(defaults[exception.target]) != n.id:
            state = "conditional"
        result.append(
            Edition(
                n,
                known,
                rev,
                prior if prior not in hidden else None,
                state,
                n.id in archived,
                utterance if prior not in hidden else None,
                exception.target if exception else None,
                exception.subject if exception else None,
            )
        )
    return tuple(result)


@dataclass(frozen=True)
class Comparison:
    relation: str
    common_revisions: int
    candidate_only: int
    current_only: int
    competing_tokens: int
    unmatched_withdrawals: int


def compare(current: Ledger, candidate: Ledger):
    """Read-only prefix and fork diagnostics. Never join histories by a timestamp."""
    check(
        type(current) is Ledger
        and type(candidate) is Ledger
        and current.scope == candidate.scope,
        "scope",
    )
    common = 0
    for a, b in zip(current.commits, candidate.commits, strict=False):
        if a.digest != b.digest:
            break
        common += 1
    local = current.commits[common:]
    incoming = candidate.commits[common:]
    if local and incoming:
        relation = "diverged"
    elif local:
        relation = "older"
    elif incoming:
        relation = "extends"
    else:
        relation = "same"

    def withdrawals(commits):
        return {
            c.target for entry in commits for c in entry.changes if c.op == "withdraw"
        }

    return Comparison(
        relation,
        common,
        len(incoming),
        len(local),
        len({c.token for c in local} & {c.token for c in incoming}),
        len(withdrawals(local) ^ withdrawals(incoming)),
    )
