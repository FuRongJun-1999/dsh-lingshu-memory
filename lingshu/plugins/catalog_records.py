"""Owner filing slips, addressed to exact editions. Never evidence or preferences."""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace

from ..kernel import Change, Note
from ..kernel.ledger import canonical, digest, loads, sequence
from ..kernel.model import check, key
from .contact_records import short


@dataclass(frozen=True)
class Heading:
    """Names are display text. A code distinguishes homonyms within a facet."""

    id: str
    name: str

    def __post_init__(self):
        check(key(self.id) and short(self.name, 64), "heading")

    @classmethod
    def from_data(cls, raw):
        check(type(raw) is dict and set(raw) == {"id", "name"}, "heading")
        return cls(**raw)


def _terms(values, size):
    return (
        type(values) is tuple
        and len(values) <= 16
        and all(short(s, size) for s in values)
        and len(values) == len(set(values))
    )


def path_ok(path):
    return (
        short(path, 144)
        and len(path.split("/")) <= 6
        and all(short(piece, 48) for piece in path.split("/"))
    )


@dataclass(frozen=True)
class Filing:
    session: Heading | None = None
    objects: tuple[Heading, ...] = ()
    purposes: tuple[str, ...] = ()
    collections: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()
    function_name: str = ""
    identity: str = ""
    aliases: tuple[str, ...] = ()

    def __post_init__(self):
        check(self.session is None or type(self.session) is Heading, "heading")
        check(
            type(self.objects) is tuple
            and len(self.objects) <= 16
            and all(type(x) is Heading for x in self.objects)
            and len({x.id for x in self.objects}) == len(self.objects),
            "heading",
        )
        check(
            _terms(self.purposes, 48)
            and (self.function_name == "" or short(self.function_name, 64))
            and (self.identity == "" or short(self.identity, 48))
            and _terms(self.aliases, 48)
            and all(len(s) >= 2 for s in self.aliases)
            and _terms(self.tags, 48)
            and _terms(self.collections, 144)
            and all(path_ok(p) for p in self.collections),
            "filing",
        )

    @classmethod
    def from_data(cls, raw):
        check(
            type(raw) is dict
            and set(raw)
            <= {
                "session",
                "objects",
                "purposes",
                "collections",
                "tags",
                "function_name",
                "identity",
                "aliases",
            },
            "filing",
        )
        return cls(
            Heading.from_data(raw["session"])
            if raw.get("session") is not None
            else None,
            tuple(Heading.from_data(h) for h in sequence(raw.get("objects", []))),
            sequence(raw.get("purposes", [])),
            sequence(raw.get("collections", [])),
            sequence(raw.get("tags", [])),
            raw.get("function_name", ""),
            raw.get("identity", ""),
            sequence(raw.get("aliases", [])),
        )

    def headings(self):
        if self.session:
            yield "session", self.session
        for item in self.objects:
            yield "object", item


def _seal(scope, note, prior):
    return digest(
        [
            "catalog/1",
            asdict(scope),
            note.id,
            note.part,
            note.kind,
            note.title,
            note.event,
            note.occurred,
            note.body,
            prior,
        ]
    )


def annotation(scope, token, part, kind, title, event, when, body, prior=None):
    check(key(token), "stamp")
    ident = kind + "-" + digest([asdict(scope), token, kind, event])[:32]
    n = Note(
        ident,
        part,
        kind,
        title,
        canonical(body),
        event,
        when,
        "pending",
        role="control",
        complete=False,
    )
    n = replace(n, source=_seal(scope, n, prior))
    return Change("correct" if prior else "add", prior, n)


def decode(scope, row):
    n = row.note
    check(
        n.id.startswith(n.kind + "-")
        and n.until is None
        and n.source == _seal(scope, n, row.predecessor),
        "filing",
    )
    return loads(n.body)


def file_change(scope, token, note, filing, *, prior=None):
    """功能名：编排原件的检索线索。适用条件：绑定明确版本。
    子功能：追加或更正编目，省略未用扩展字段以保持旧令牌重试一致。
    不适用条件：不改写原件、来源或可见范围。
    """
    check(type(filing) is Filing and note.role != "control", "filing")
    check(prior is not None or filing != Filing(), "filing")
    data = asdict(filing)
    # 不给未使用新字段的旧编目增加空值，保持同令牌重放的原始字节。
    for name in ("identity", "function_name", "aliases"):
        if not data[name]:
            del data[name]
    return annotation(
        scope,
        token,
        note.part,
        "filing",
        "filing",
        note.id,
        note.occurred,
        data,
        prior,
    )


def check_headings(ledger, *filings):
    """Reserve the meaning of a code for saved queries across the owner's ledger.

    An unavailable or withdrawn original must not reassign its codes to a
    different entity. Only check assignments on writes. Never return hidden
    headings, addresses or counts to the current catalog.
    """
    wanted = {}
    for filing in filings:
        for field, heading in filing.headings():
            name = wanted.setdefault((field, heading.id), heading.name)
            check(name == heading.name, "heading_conflict")
    if not wanted:
        return
    for commit in ledger.commits:
        for change in commit.changes:
            n = change.note
            if n and n.role == "control" and n.kind == "filing":
                prior = Filing.from_data(loads(n.body))
                for field, heading in prior.headings():
                    check(
                        wanted.get((field, heading.id), heading.name) == heading.name,
                        "heading_conflict",
                    )


class Files:
    """Join visible annotations to the same shelf, edition and instant only."""

    def __init__(self, view, *, only=None, allowed=None):
        """功能名：取本版编目。适用条件：已有读取视图。
        子功能：先限制目标，再验证版本和分类。不适用条件：不能用标签扩大读取范围。
        """
        self.items = {}
        self.previous = {}
        self.names = {}
        for row in view.controls:
            n = row.note
            if n.kind != "filing" or row.state != "live" or row.archived:
                continue
            if only is not None and n.event != only:
                continue
            if allowed is not None and n.event not in allowed:
                continue
            target = view.editions.get(n.event)
            if not target:
                continue  # withdrawn source, including during historical replay
            check(
                n.part == target.note.part
                and n.occurred == target.note.occurred
                and target.revision <= row.revision
                and n.event not in self.items,
                "filing",
            )
            filing = Filing.from_data(decode(view.scope, row))
            self.verify(filing)
            for field, heading in filing.headings():
                self.names[field, heading.id] = heading.name
            self.items[n.event] = filing
            self.previous[n.event] = n.id

    def verify(self, filing):
        for field, heading in filing.headings():
            check(
                self.names.get((field, heading.id), heading.name) == heading.name,
                "heading_conflict",
            )
