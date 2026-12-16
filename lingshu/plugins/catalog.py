"""Facet postings over a single owner projection. No tokenization or body reads."""

from __future__ import annotations

from collections import defaultdict
from datetime import date

from ..kernel import Rejected, Selection
from ..kernel.ledger import sequence
from ..kernel.model import check, key, text
from .biography import TOPICS
from .catalog_records import Files, Filing, path_ok
from .contact_records import KINDS
from .life_calendar import calendar_fields
from .life_events import life_kind
from .network import Network

FIELDS = (
    "collection",
    "part",
    "session",
    "person",
    "event",
    "object",
    "purpose",
    "tag",
    "topic",
    "kind",
    "origin",
    "status",
    "role",
    "source",
    "filed",
)
MULTI = ("person", "topic", "object", "collection", "tag", "purpose")


def _day(value):
    check(type(value) is str and len(value) == 10, "date")
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise Rejected("date") from None
    check(parsed.isoformat() == value and 1900 <= parsed.year <= 2199, "date")
    return value


def _value(field, value):
    if field in ("session", "person", "object", "source", "kind", "part"):
        return key(value)
    if field == "collection":
        return path_ok(value)
    if field == "filed":
        return value in ("yes", "no")
    if field == "status":
        return value in ("ready", "disputed", "pending", "archived", "historical")
    if field == "origin":
        return value in ("stated", "observed", "inferred", "retold", "imagined")
    if field == "role":
        return value in ("normal", "duty", "personal", "review")
    return text(value, 96 if field == "event" else 48)


def _group(raw):
    check(type(raw) is dict and set(raw) <= set(FIELDS), "filters")
    group = {}
    for field, values in raw.items():
        check(
            type(values) is list
            and 1 <= len(values) <= 32
            and all(type(s) is str and _value(field, s) for s in values)
            and len(set(values)) == len(values),
            "filters",
        )
        group[field] = list(values)
    return group


def checked(raw):
    """Unknown keys and contradictory predicates fail instead of silently broadening."""
    check(
        type(raw) is dict
        and set(raw) <= {"include", "exclude", "all", "since", "through"},
        "filters",
    )
    include, exclude = (_group(raw.get(k, {})) for k in ("include", "exclude"))
    every = sequence(raw.get("all", []))
    check(
        len(every) <= len(MULTI)
        and all(k in MULTI and k in include for k in every)
        and len(set(every)) == len(every)
        and all(
            not set(v).intersection(exclude.get(k, ())) for k, v in include.items()
        ),
        "filters",
    )
    dates = {k: _day(raw[k]) for k in ("since", "through") if k in raw}
    check(dates.get("since", "") <= dates.get("through", "9999"), "date")
    return {"include": include, "exclude": exclude, "all": list(every), **dates}


def _people(view, index):
    """The same joins as the biography, enumerating each binding once."""
    if not all(("contacts", kind) in view.enabled for kind in KINDS):
        return {}, {}
    net = Network(view, index=index)
    topics = {}
    for entry in net.experiences.values():
        if life_kind(view, entry.source) not in (None, "inference"):
            topics.setdefault((entry.person, entry.source), entry.topic)
    for p, k in net.pins:
        n = view.live[k]
        topics.setdefault(
            (p, k), "待核推断" if n.origin == "inferred" else TOPICS[n.kind]
        )
    for pairs in net.relations.values():
        for edge in pairs.values():
            for k in edge["evidence"]:
                for p in (edge["left"], edge["right"]):
                    topics.setdefault((p, k), TOPICS[view.live[k].kind])
    return net.people, topics


def _combine(sets, every):
    acc = None
    for ids in sets:
        if acc is None:
            acc = set(ids)
        elif every:
            acc.intersection_update(ids)
        else:
            acc.update(ids)
    return acc or set()


class _Postings:
    """Only headings and identifiers. No retained view, text or ranking decisions."""

    def __init__(self, view, history, index):
        files = Files(view)
        self.names = files.names
        empty = Filing()
        self.postings = {k: defaultdict(set) for k in FIELDS}
        self.by_pair = defaultdict(set)
        self.days = {}
        add = self.postings
        readable = view.readable()
        for row in view.history:
            if not history and (row.archived or row.state != "live"):
                continue
            n = row.note
            k = n.id
            self.days[k] = calendar_fields(n.occurred)["day"]
            for field in ("part", "kind", "event", "role", "origin", "source"):
                add[field][getattr(n, field)].add(k)
            status = (
                "archived"
                if row.archived
                else "historical"
                if row.state != "live"
                else "disputed"
                if k in view.disputes
                else "ready"
                if k in readable
                else "pending"
            )
            add["status"][status].add(k)
            filing = files.items.get(k, empty)
            for field, heading in filing.headings():
                add[field][heading.id].add(k)
            for value in (*n.tags, *filing.tags):
                add["tag"][value].add(k)
            for value in filing.purposes:
                add["purpose"][value].add(k)
            for path in filing.collections:
                parts = path.split("/")
                for count in range(1, len(parts) + 1):
                    add["collection"]["/".join(parts[:count])].add(k)
            add["filed"]["yes" if filing.collections else "no"].add(k)
        self.people, pairs = _people(view, index)
        for (person, k), topic in pairs.items():
            if k in self.days:
                add["person"][person].add(k)
                add["topic"][topic].add(k)
                self.by_pair[person, topic].add(k)


class CatalogIndex:
    """One session-local index. A ledger head alone cannot fence expiry or overrides."""

    def __init__(self):
        self.clear()

    def clear(self):
        self._key = self._postings = None

    def postings(self, view, history, index):
        # States and objections can change without an append. Rebuild on any
        # membership, applicability or association change, including a hidden
        # reader's challenge. No prior result is used to authorize a read.
        identity = (
            view.scope,
            view.enabled,
            view.head,
            history,
            view.horizon.subject,
            tuple((r.note.id, r.state, r.archived) for r in view.history),
            tuple((r.note.id, r.state, r.archived) for r in view.controls),
            view.readable(),
            frozenset(view.disputes),
            frozenset(k for k, proof in view.proofs.items() if proof.objections),
        )
        if identity != self._key:
            self.clear()
            self._postings = _Postings(view, history, index)
            self._key = identity
        return self._postings


class Catalog:
    """The owner may browse headings without sending originals to any ranker."""

    def __init__(self, view, *, history=False, index=None, cache=None):
        check(type(history) is bool, "filters")
        self.view = view
        data = (
            cache.postings(view, history, index)
            if cache is not None
            else _Postings(view, history, index)
        )
        self.postings = data.postings
        self.by_pair = data.by_pair
        self.days = data.days
        self.names = data.names
        self.people = data.people

    def _match(self, base, include, every):
        ids = set(base)
        people = include.get("person")
        topics = include.get("topic")
        for field, values in include.items():
            if topics and people and field in ("person", "topic"):
                continue
            ids.intersection_update(
                _combine(
                    (self.postings[field].get(v, ()) for v in values), field in every
                )
            )
        if people and topics:
            # Multiple names on one original may have completely different roles.
            ids.intersection_update(
                _combine(
                    (
                        _combine(
                            (self.by_pair.get((p, t), ()) for t in topics),
                            "topic" in every,
                        )
                        for p in people
                    ),
                    "person" in every,
                )
            )
        return ids

    def _base(self, spec):
        start = spec.get("since", "")
        end = spec.get("through", "9999")
        ids = {k for k, day in self.days.items() if start <= day <= end}
        for field, values in spec["exclude"].items():
            for value in values:
                ids.difference_update(self.postings[field].get(value, ()))
        return ids

    def select(self, filters):
        spec = checked(filters)
        ids = self._match(self._base(spec), spec["include"], spec["all"])
        return Selection(self.view, frozenset(ids))

    def browse(self, filters):
        """Return only addresses. Opening an original is a separate, checked read."""
        view = self.view
        selected = self.select(filters).ids
        ids = sorted(
            selected, key=lambda k: (view.editions[k].note.occurred, k), reverse=True
        )
        groups = {view.disputes[k] for k in ids if k in view.disputes}
        outside = any(not g <= selected for g in groups)
        return {
            "ids": ids,
            "flags": {
                k: {"use": "review", "readable": False}
                for k in ids
                if k in view.disputes
            },
            "disputed": bool(groups),
            "review_limited": outside,
            "review_outside": outside,
        }

    def _option(self, field, value, count):
        result = {"value": value, "count": count}
        if field == "person":
            entry = self.people[value]
            result.update(
                name=entry["name"],
                code=entry["code"],
                caption=entry["caption"],
                aliases=entry["aliases"],
            )
        if field in ("session", "object"):
            result["name"] = self.names[field, value]
        return result

    def describe(self, filters):
        """Counts use the other active facets and the full pool before text ranking.

        Excluded headings stay selectable with zero counts. Positive choices
        in an all-of facet also constrain the next possible addition.
        """
        spec = checked(filters)
        base = self._base(spec)
        include, every = spec["include"], spec["all"]
        matched = self._match(base, include, every)
        result = {}
        for field, postings in self.postings.items():
            other = {k: v for k, v in include.items() if k != field or k in every}
            candidates = (
                matched if other == include else self._match(base, other, every)
            )
            options = []
            for value, ids in postings.items():
                pool = candidates.intersection(ids)
                # Count the *same person's* experience, not a co-author's.
                if pool and (
                    field == "topic"
                    and "person" in other
                    or field == "person"
                    and "topic" in other
                ):
                    pair = {k: other[k] for k in ("person", "topic") if k in other}
                    pair[field] = [*pair.get(field, ()), value]
                    pool = self._match(pool, pair, every)
                options.append(self._option(field, value, len(pool)))
            result[field] = sorted(options, key=lambda o: (-o["count"], o["value"]))
        return {"total": len(self.days), "selected": len(matched), "options": result}
