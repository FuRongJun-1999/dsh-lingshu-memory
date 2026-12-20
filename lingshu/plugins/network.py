"""A matter-specific, evidence-bound projection for a single local owner.

People are directory cards. Explicit links index originals. No identity,
permission, affinity or direct relationship is inferred from a path.
"""

from __future__ import annotations

from collections import defaultdict

from ..kernel.model import check, key, text
from .contact_records import Experience, Person, Relation, records
from .network_paths import Link, walk
from .matching import clean

SOURCE_KINDS = {
    ("contacts", "profile"),
    ("contacts", "agreement"),
    ("contacts", "preference"),
    ("contacts", "promise"),
    ("diary", "message"),
    ("diary", "event"),
    ("diary", "feedback"),
    ("library", "claim"),
}


def source_ok(view, id, matter):
    if id not in view.readable():
        return False
    n = view.live[id]
    return n.event == matter and n.root and (n.part, n.kind) in SOURCE_KINDS


def category(view, id, matter):
    """A hypothesis is a separately labelled pointer, never a route premise."""
    if source_ok(view, id, matter):
        n = view.live[id]
        if n.kind == "profile" and n.origin == "stated":
            return "profile"
        if n.kind == "promise":
            return "promise"
        return "interaction"
    n = view.live.get(id)
    if (
        n is not None
        and n.event == matter
        and not view.editions[id].archived
        and n.complete
        and not view.proofs[id].objections
        and n.origin == "inferred"
        and n.paths
        and all(source_ok(view, dep, matter) for dep in n.references)
    ):
        return "inference"
    return None


def _card(stable, row, value):
    n = row.note
    return {
        "id": stable,
        "edition": n.id,
        "since": n.occurred.isoformat(),
        "known": row.known.isoformat(),
        "until": n.until.isoformat() if n.until else None,
        # Flat frozen records have only scalars and tuples of strings.
        **vars(value),
    }


def _check_matter(matter):
    # None explicitly selects an empty canvas, never a union of matters.
    check(matter is None or text(matter, 96), "matter")


class ContactIndex:
    """Optional, session-owned single entry for immutable annotation decoding.

    Never cache a visible network, a body, or a trust decision. Even if no one
    wrote to the ledger, an original or objection can become effective or
    expire between calls. The fresh View still decides every association.
    """

    def __init__(self):
        self.clear()

    def clear(self):
        self._key = None
        self._rows = ()

    def rows(self, view):
        version = (
            view.scope,
            view.head,
            view.enabled,
            tuple((r.note.id, r.state, r.archived) for r in view.controls),
        )
        if self._key != version:
            self.clear()
            self._rows = tuple(records(view, include_expired=True))
            self._key = version
        return self._rows


class Network:
    """Build once per verified view. Filter before adjacency, counts and budgets."""

    def __init__(self, view, *, index=None):
        self.view = view
        self.people = {}
        self.editions = {}
        self.matters = {}
        self.review_matters = {}
        self.ended = defaultdict(list)
        self.relations = defaultdict(dict)
        self.adjacent = defaultdict(list)
        self.items = defaultdict(list)
        self.review = defaultdict(list)
        self.taken = {}
        self.pins = set()
        self.experiences = {}
        rows = (
            index.rows(view)
            if index is not None
            else tuple(records(view, include_expired=True))
        )
        # Removing a known annotation can still suppress its history after
        # its validity interval closes. It must never make it routable.
        self.removable = {row.note.id: chain for _, row, _, chain in rows}
        codes = defaultdict(list)
        for stable, row, data, chain in rows:
            if isinstance(data, Person):
                self.people[stable] = _card(stable, row, data)
                codes[stable[-6:]].append(stable)
                self.editions[row.note.id] = (row.note, data, chain)
        for code, ids in codes.items():
            for id in ids:
                self.people[id]["code"] = code if len(ids) == 1 else id
        for stable, row, data, chain in rows:
            if isinstance(data, Person):
                continue
            link = isinstance(data, Relation)
            parties = (data.left, data.right) if link else (data.person,)
            if any(p not in self.people for p in parties):
                continue
            matter = data.matter
            refs = data.evidence if link else (data.source,)
            # Don't reveal even the presence of withdrawn, disabled or archived material.
            if any(
                k not in view.editions
                or view.editions[k].archived
                or view.editions[k].revision > row.revision
                or view.editions[k].note.event != matter
                for k in refs
            ):
                continue
            if isinstance(data, Experience):
                # Personal annotations are candidates for the diary only.
                # They cannot add a relationship, grant access or prove a fact.
                self.experiences[row.note.id] = data
                self.editions[row.note.id] = (row.note, data, chain)
                continue
            valid = (
                all(source_ok(view, k, matter) for k in refs)
                if link
                else category(view, data.source, matter)
            )
            if row.state == "expired":
                # The owner may still withdraw visible history after a source
                # changes. This list never supplies paths or active backlinks.
                self.review_matters[matter] = None
                card = _card(stable, row, data)
                card["evidence_status"] = "available" if valid else "changed"
                for p in parties:
                    self.ended[p, matter].append(card)
                continue
            self.editions[row.note.id] = (row.note, data, chain)
            if not valid:
                self.review_matters[matter] = None
                disputed = any(
                    k in view.proofs and view.proofs[k].objections for k in refs
                )
                review = {
                    "edition": row.note.id,
                    "kind": row.note.kind,
                    "reason": "disputed" if disputed else "changed",
                }
                for p in parties:
                    self.review[p, matter].append(review)
                continue
            card = _card(stable, row, data)
            if link:
                if data.identity in self.taken:
                    continue
                self.taken[data.identity] = row.note.id
                self.relations[matter][stable] = card
                for p in parties:
                    self.adjacent[p, matter].append(card)
            else:
                if (data.person, data.source) in self.pins:
                    continue
                self.pins.add((data.person, data.source))
                self.items[data.person, matter].append({**card, "category": valid})
            self.matters[matter] = None

    def directory(self, query=""):
        check(query == "" or text(query, 96), "query")
        term = clean(query)
        return {
            "people": [
                p
                for p in self.people.values()
                if not term
                or any(
                    term in clean(s)
                    for s in (p["name"], p["caption"], p["code"], *p["aliases"])
                )
            ],
            "matters": list(self.matters),
            "review_matters": [m for m in self.review_matters if m not in self.matters],
        }

    def detail(self, *, person, matter, include_relations=True):
        check(type(include_relations) is bool, "fields")
        _check_matter(matter)
        check(key(person) and person in self.people, "missing_target")
        pair = person, matter
        items = self.items[pair]
        relations = self.adjacent[pair]
        review = self.review[pair]
        disputed = any(r["reason"] == "disputed" for r in review)
        known = relations or any(i["category"] != "inference" for i in items)
        return {
            "person": self.people[person],
            "matter": matter,
            "status": "disputed" if disputed else "known" if known else "unknown",
            "items": items,
            "relations": relations if include_relations else [],
            "review": review,
            "ended": self.ended[pair],
        }

    def inspect(self, *, person, matter, edition):
        """Separate, explicit owner read of an inactive annotation.

        Only non-archived editions still visible in owner history can reach
        this list. Never send objection identifiers from hidden readers.
        """
        check(key(person) and text(matter, 96) and key(edition), "selection")
        entry = next(
            (r for r in self.review[person, matter] if r["edition"] == edition), None
        )
        check(entry is not None, "missing_target")
        note, data, _ = self.editions[edition]
        return {
            **entry,
            "id": note.event,
            **vars(data),
            "until": note.until.isoformat() if note.until else None,
        }

    def references(self, *, source, offset=0, limit=16):
        """Reverse navigation uses explicit bindings, never a name search."""
        check(
            key(source)
            and source in self.view.editions
            and not self.view.editions[source].archived,
            "missing_reference",
        )
        check(
            type(offset) is int
            and 0 <= offset <= 1_000_000
            and type(limit) is int
            and 1 <= limit <= 64,
            "budget",
        )
        matter = self.view.editions[source].note.event
        links = []
        for (person, topic), items in self.items.items():
            if topic == matter and any(i["source"] == source for i in items):
                links.append({"kind": "person", "person": self.people[person]})
        for e in self.relations[matter].values():
            if source in e["evidence"]:
                links.append(
                    {
                        "kind": "relation",
                        "id": e["id"],
                        "label": e["label"],
                        "symmetric": e["symmetric"],
                        "left": self.people[e["left"]],
                        "right": self.people[e["right"]],
                    }
                )
        return {
            "matter": matter,
            "links": links[offset : offset + limit],
            "more": len(links) > offset + limit,
        }

    def sources(self, *, person=None):
        """Lazy picker. With a person, also allow separately labelled inferences."""
        if person is not None:
            check(key(person) and person in self.people, "missing_target")
        rows = []
        for k, n in self.view.live.items():
            kind = category(self.view, k, n.event)
            if (
                kind
                and (person is not None or kind != "inference")
                and (person, k) not in self.pins
            ):
                rows.append({"id": k, "matter": n.event, "category": kind})
        return {"sources": rows[::-1]}

    def scene(self, *, matter, start, selected=None, **options):
        """Choose both the diagram and its inspector at one checked horizon."""
        picked = {"kind": "person", "id": start}
        graph = self.graph(matter=matter, start=start, **options)
        if selected is not None:
            check(
                type(selected) is dict
                and set(selected) == {"kind", "id"}
                and selected["kind"] in ("person", "relation")
                and key(selected["id"]),
                "selection",
            )
            choices = graph["nodes" if selected["kind"] == "person" else "edges"]
            if any(row["id"] == selected["id"] for row in choices):
                picked = dict(selected)
        detail = None
        if picked["kind"] == "person":
            detail = self.detail(
                person=picked["id"], matter=matter, include_relations=False
            )
        at = self.view.horizon.valid_at
        refs = {k for e in graph["edges"] for k in e["evidence"]}
        if detail:
            for item in detail["items"]:
                k = item["source"]
                refs.add(k)
                if item["category"] == "inference":
                    refs.update(self.view.live[k].references)
        # Relation deadlines are carried by the visible edges themselves.
        visible = [self.view.live[k].until for k in refs if self.view.live[k].until]
        return {
            "graph": graph,
            "selected": picked,
            "detail": detail,
            "as_of": at.isoformat(),
            "next_expiry": min(visible).isoformat() if visible else None,
        }

    def graph(self, *, matter, start, **options):
        _check_matter(matter)
        edges = self.relations[matter]
        links = tuple(
            Link(k, e["left"], e["right"], e["symmetric"]) for k, e in edges.items()
        )
        path = walk(tuple(self.people), links, start=start, **options)
        return {
            "matter": matter,
            "status": path.status,
            "truncated": path.truncated,
            "steps": path.steps,
            "nodes": [
                {**self.people[k], "depth": d}
                for k, d in zip(path.nodes, path.depths, strict=True)
            ],
            "edges": [edges[k] for k in path.edges],
        }
