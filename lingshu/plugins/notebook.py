"""Personal excerpts and reading positions over one current owner projection.

A saved range binds an immutable edition, not a title, a conversation name
or a string to look up again. Never store a second copy of the quoted text.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass

from ..kernel.ledger import Edition, digest
from ..kernel.model import check, key, text
from .catalog_records import Files, decode
from .contact_records import short

KINDS = ("excerpt", "bookmark")
CATEGORIES = ("key", "goal", "constraint", "progress", "question", "next")


@dataclass(frozen=True)
class Comment:
    category: str = "key"
    remark: str = ""
    locator: str = ""
    follow: str = ""
    done: bool = False

    def __post_init__(self):
        check(
            self.category in CATEGORIES
            and type(self.done) is bool
            and (self.locator == "" or short(self.locator, 512))
            and (self.remark == "" or text(self.remark, 2000))
            and (self.follow == "" or text(self.follow, 600)),
            "annotation",
        )

    @classmethod
    def parse(cls, data):
        check(
            type(data) is dict and data.keys() <= cls.__annotations__.keys(),
            "annotation",
        )
        return cls(**data)


@dataclass(frozen=True)
class Anchor:
    start: int
    end: int
    fingerprint: str

    @classmethod
    def select(cls, note, start, quote):
        check(
            type(start) is int
            and start >= 0
            and text(quote, 16000)
            and note.body[start : start + len(quote)] == quote,
            "quote",
        )
        return cls(start, start + len(quote), digest(asdict(note)))

    def resolve(self, note, fingerprint):
        check(
            type(self.start) is type(self.end) is int
            and 0 <= self.start < self.end <= len(note.body)
            and self.fingerprint == fingerprint,
            "quote",
        )
        quote = note.body[self.start : self.end]
        check(text(quote, 16000), "quote")
        return quote

    def lines(self, body):
        # Count CRLF as one break. A trailing line break belongs to its old line.
        breaks = [m.end() for m in re.finditer(r"\r\n?|\n", body)]
        return [1 + sum(p <= i for p in breaks) for i in (self.start, self.end - 1)]


@dataclass(frozen=True)
class Excerpt:
    anchor: Anchor
    comment: Comment
    session: str | None

    @classmethod
    def read(cls, data):
        check(
            type(data) is dict
            and set(data) == {"anchor", "comment", "session"}
            and (data["session"] is None or key(data["session"]))
            and type(data["anchor"]) is dict
            and set(data["anchor"]) == {"start", "end", "fingerprint"},
            "annotation",
        )
        return cls(
            Anchor(**data["anchor"]), Comment.parse(data["comment"]), data["session"]
        )


def _live(row):
    return row.state == "live" and not row.archived


def _status(view, target):
    n = target.note
    if target.archived:
        return "archived"
    if target.state != "live":
        return target.state
    if n.id in view.disputes:
        return "disputed"
    if n.id in view.readable():
        return "current"
    if (
        n.origin == "retold"
        and n.kind == "message"
        and n.part == "diary"
        and n.complete
        and not n.references
    ):
        return "retold"
    return "review"


@dataclass(frozen=True)
class Entry:
    row: Edition
    target: Edition
    excerpt: Excerpt
    status: str
    quote: str

    @property
    def bound(self):
        return self.excerpt.session if self.status != "moved" else None

    def card(self):
        note = self.target.note
        anchor = self.excerpt.anchor
        return {
            "id": self.row.note.id,
            "source": note.source,
            "target": note.id,
            "origin": note.origin,
            "title": note.title,
            "event": note.event,
            "revision": self.target.revision,
            "time": note.occurred,
            "saved": self.row.note.occurred,
            "updated": self.row.known,
            "session": self.bound,
            "status": self.status,
            "start": anchor.start,
            "end": anchor.end,
            "lines": anchor.lines(note.body),
            "quote": self.quote,
            "comment": asdict(self.excerpt.comment),
        }

    def matches(self, phrase):
        n = self.target.note
        c = self.excerpt.comment
        return not phrase or any(
            phrase in x.casefold()
            for x in (
                n.title,
                n.event,
                n.source,
                self.quote,
                c.remark,
                c.locator,
                c.follow,
            )
        )


class Notebook:
    """Current owner-only join. Hidden editions cannot contribute labels or counts."""

    def __init__(self, view):
        check(("library", "excerpt") in view.enabled, "unavailable")
        self.view = view
        self.files = Files(view)
        self.groups = defaultdict(list)
        self.positions = {}
        self.entries = {}
        self.latest = {}
        self.counts = Counter()
        self.spans = set()
        for row in view.history:
            sid = self.session(row.note.id)
            if sid and _live(row):
                self.groups[sid].append(row)
                self.latest[sid] = row.revision
        fingerprints = {}
        for row in view.controls:
            n = row.note
            if n.part != "library" or n.kind not in KINDS or not _live(row):
                continue
            payload = decode(view.scope, row)
            if n.kind == "bookmark":
                check(
                    type(payload) is dict
                    and set(payload) == {"target"}
                    and key(payload["target"])
                    and n.event not in self.positions,
                    "annotation",
                )
                self.positions[n.event] = (row, payload["target"])
                continue
            target = view.editions.get(n.event)
            if not target:
                continue
            ex = Excerpt.read(payload)
            check(target.revision <= row.revision, "quote")
            if n.event not in fingerprints:
                fingerprints[n.event] = digest(asdict(target.note))
            quote = ex.anchor.resolve(target.note, fingerprints[n.event])
            span = (n.event, ex.anchor)
            check(span not in self.spans, "duplicate_excerpt")
            self.spans.add(span)
            status = (
                "moved"
                if self.session(n.event) != ex.session
                else _status(view, target)
            )
            item = Entry(row, target, ex, status, quote)
            self.entries[n.id] = item
            if item.bound and item.bound in self.groups:
                self.counts[item.bound] += 1
                self.latest[item.bound] = max(self.latest[item.bound], row.revision)
        for sid in self.groups:
            if self.position(sid):
                self.latest[sid] = max(
                    self.latest[sid], self.positions[sid][0].revision
                )

    def session(self, target):
        filing = self.files.items.get(target)
        return filing.session.id if filing and filing.session else None

    def position(self, sid):
        if sid in self.positions:
            _, target = self.positions[sid]
            row = self.view.editions.get(target)
            if row and _live(row) and self.session(target) == sid:
                return target
        return None

    def name(self, sid):
        check(key(sid) and sid in self.groups, "session_missing")
        return self.files.names["session", sid]

    def timeline(self, sid, start, limit):
        rows = self.groups[sid]
        position = self.position(sid)
        index = next((i for i, r in enumerate(rows) if r.note.id == position), None)
        if start is None:
            start = index if index is not None else max(len(rows) - limit, 0)
        return {
            "position": position,
            "newer": len(rows) - index - 1 if position else None,
            "index": index,
            "total": len(rows),
            "start": start,
            "rows": [
                {
                    "target": r.note.id,
                    "title": r.note.title,
                    "time": r.note.occurred,
                    "revision": r.revision,
                }
                for r in rows[start : start + limit]
            ],
        }

    def browse(
        self,
        *,
        session=None,
        target=None,
        phrase="",
        category=None,
        state="all",
        offset=0,
        start=None,
        limit=16,
    ):
        check(
            (phrase == "" or text(phrase, 256))
            and (category is None or category in CATEGORIES)
            and state in ("all", "open", "done", "review")
            and type(limit) is int
            and 1 <= limit <= 50
            and type(offset) is int
            and offset >= 0
            and (
                start is None
                or (session is not None and type(start) is int and start >= 0)
            )
            and (target is None or key(target)),
            "filters",
        )
        if session is not None:
            self.name(session)
        term = phrase.strip().casefold()
        selected = []
        for item in reversed(self.entries.values()):
            c = item.excerpt.comment
            if (
                (session is None or item.bound == session)
                and (target is None or item.target.note.id == target)
                and (category is None or category == c.category)
                and (
                    state == "all"
                    or state == ("done" if c.done else "open")
                    or (state == "review" and item.status != "current")
                )
                and item.matches(term)
            ):
                selected.append(item)
        return {
            "sessions": [
                {
                    "id": k,
                    "name": self.name(k),
                    "count": len(self.groups[k]),
                    "notes": self.counts[k],
                    "position": self.position(k),
                }
                for k in sorted(self.groups, key=self.latest.get, reverse=True)
            ],
            "count": len(self.entries),
            "total": len(selected),
            "entries": [
                {**e.card(), "filed_session": self.session(e.target.note.id)}
                for e in selected[offset : offset + limit]
            ],
            "timeline": self.timeline(session, start, limit) if session else None,
        }
