"""Owner annotations, separated from evidence and from the authority to act.

An entity keeps the ID of its first edition. Only an explicit revision of that
card can rename it. References to evidence always address immutable editions.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from unicodedata import category

from ..kernel import Change, Note, Rejected
from ..kernel.ledger import canonical, digest, loads, sequence
from ..kernel.model import check, key, keys, text
from .matching import clean

NETWORK_KINDS = ("person", "relation", "contact_item")
KINDS = (*NETWORK_KINDS, "experience")


def short(value, limit):
    return (
        text(value, limit)
        and value == value.strip()
        and any(category(c)[0] in "LNPS" for c in value)
        and "\u200b" not in value
        and "\ufeff" not in value
        and all(
            category(c) not in ("Cc", "Zl", "Zp")
            and c not in "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"
            for c in value
        )
    )


@dataclass(frozen=True)
class Person:
    name: str
    caption: str
    aliases: tuple[str, ...]

    def __post_init__(self):
        check(
            short(self.name, 48) and (self.caption == "" or short(self.caption, 64)),
            "person",
        )
        check(
            type(self.aliases) is tuple
            and len(self.aliases) <= 12
            and all(short(a, 48) for a in self.aliases)
            and len({clean(s) for s in (self.name, *self.aliases)})
            == len(self.aliases) + 1,
            "aliases",
        )


@dataclass(frozen=True)
class Relation:
    left: str
    right: str
    label: str
    matter: str
    symmetric: bool
    evidence: tuple[str, ...]

    def __post_init__(self):
        check(key(self.left) and key(self.right) and self.left != self.right, "link")
        check(short(self.label, 32) and type(self.symmetric) is bool, "link")
        check(text(self.matter, 96), "matter")
        check(self.evidence and keys(self.evidence, 8), "missing_reference")

    @property
    def identity(self):
        pair = (self.left, self.right)
        if self.symmetric:
            pair = tuple(sorted(pair))
        return (
            *pair,
            self.symmetric,
            self.matter,
            clean(self.label),
            frozenset(self.evidence),
        )


@dataclass(frozen=True)
class Item:
    person: str
    source: str
    matter: str

    def __post_init__(self):
        check(key(self.person) and key(self.source) and text(self.matter, 96), "item")


@dataclass(frozen=True)
class Experience:
    """An owner's attribution for one person and one exact source edition."""

    person: str
    source: str
    matter: str
    role: str
    topic: str

    def __post_init__(self):
        check(key(self.person) and key(self.source) and text(self.matter, 96), "item")
        check(short(self.role, 24), "role")
        check(short(self.topic, 32) and clean(self.topic) != "待核推断", "topic")


def identifier(view, token, kind):
    check(key(token), "stamp")
    return kind + "-" + digest([view.head, token, kind])[:32]


def _seal(scope, note, previous):
    """Detect accidental cross-scope reuse or misbound editions. Not authentication."""
    return digest(
        [
            "contact/1",
            asdict(scope),
            note.id,
            note.event,
            previous,
            note.kind,
            note.title,
            note.body,
            note.occurred,
            note.until,
        ]
    )


def annotate(view, token, data, *, previous=None, until=None, correct=False):
    kind = {
        Person: "person",
        Relation: "relation",
        Item: "contact_item",
        Experience: "experience",
    }[type(data)]
    id = identifier(view, token, kind)
    prior = previous.id if previous else None
    note = Note(
        id,
        "contacts",
        kind,
        kind,
        canonical(asdict(data)),
        previous.event if previous else id,
        previous.occurred if correct else view.horizon.valid_at,
        "pending",
        role="control",
        complete=False,
        until=until,
    )
    note = replace(note, source=_seal(view.scope, note, prior))
    return Change("correct" if correct else "change" if prior else "add", prior, note)


def _decode(row, scope):
    n = row.note
    check(
        n.id.startswith(n.kind + "-") and key(n.event) and n.title == n.kind, "control"
    )
    check(n.source == _seal(scope, n, row.predecessor), "control")
    fields = loads(n.body)
    check(type(fields) is dict, "control")
    if n.kind == "relation":
        fields["evidence"] = sequence(fields["evidence"])
        return Relation(**fields)
    check(n.until is None, "control")
    if n.kind == "person":
        fields["aliases"] = sequence(fields["aliases"])
        return Person(**fields)
    if n.kind == "experience":
        return Experience(**fields)
    return Item(**fields)


def records(view, *, include_expired=False):
    """Recheck lineage and schema even for data from a lower-level host.

    An unrelated malformed record cannot make other cards disappear. A broken
    lineage never falls back to a superseded version. Withdrawals are already
    projected out of the view, including when reading an earlier horizon.
    """
    check(all(("contacts", k) in view.enabled for k in NETWORK_KINDS), "unavailable")
    versions = {}
    for row in view.controls:
        n = row.note
        if n.part != "contacts" or n.kind not in KINDS:
            continue
        try:
            data = _decode(row, view.scope)
            chain = versions.setdefault(n.event, [])
            if chain:
                old, before = chain[-1]
                check(
                    row.predecessor == old.note.id and type(data) is type(before),
                    "control",
                )
                if isinstance(data, Relation):
                    check(
                        (data.left, data.right, data.matter)
                        == (before.left, before.right, before.matter),
                        "control",
                    )
                if isinstance(data, (Item, Experience)):
                    check(
                        (data.person, data.matter) == (before.person, before.matter),
                        "control",
                    )
            else:
                check(n.event == n.id and row.predecessor is None, "control")
            chain.append((row, data))
        except (Rejected, KeyError, TypeError, ValueError, OverflowError, UnicodeError):
            continue
    for stable, chain in versions.items():
        if chain:
            row, data = chain[-1]
            if not row.archived and (
                row.state == "live" or (include_expired and row.state == "expired")
            ):
                yield stable, row, data, tuple(item.note.id for item, _ in chain)
