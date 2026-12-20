"""A person's chronology projected from current original editions and explicit labels.

An entry is keyed by (person, source edition), not by name, day or wording.
This projection never reads the text of an original to guess who participated.
"""

from __future__ import annotations

from collections import defaultdict

from ..kernel.model import check, key, text
from .life_calendar import calendar_fields, page
from .life_events import life_kind, require_life
from .matching import clean

TOPICS = {
    "message": "对话",
    "event": "事件",
    "feedback": "反馈",
    "feeling": "感受",
    "trial": "试验",
    "promise": "承诺",
    "preference": "偏好",
    "profile": "个人资料",
    "agreement": "约定",
    "claim": "知识",
}
PIN_ROLES = {
    "profile": "自述关联人",
    "promise": "承诺关联人",
    "interaction": "资料关联人",
    "inference": "推断涉及者",
}


def _listing(rows, offset, limit):
    check(
        type(offset) is int
        and 0 <= offset <= 1_000_000
        and type(limit) is int
        and 1 <= limit <= 100,
        "budget",
    )
    return {
        "rows": rows[offset : offset + limit],
        "offset": offset,
        "limit": limit,
        "total": len(rows),
        "more": offset + limit < len(rows),
    }


def _source(view, note, kind):
    return {
        "source": note.id,
        "title": note.title,
        "matter": note.event,
        "kind": note.kind,
        "part": note.part,
        "origin": note.origin,
        "category": kind,
        "topic": "待核推断" if kind == "inference" else TOPICS[note.kind],
        "known": view.editions[note.id].known.isoformat(),
        **calendar_fields(note.occurred),
    }


def sources(view, *, query="", matter=None, offset=0, limit=40):
    """Picker of eligible originals. The caller explicitly opens a body separately."""
    require_life(view)
    check(query == "" or text(query, 96), "query")
    check(matter is None or text(matter, 96), "matter")
    term = clean(query)
    rows = []
    for k, n in view.live.items():
        if matter is not None and n.event != matter:
            continue
        if term and term not in clean(n.title) and term not in clean(n.event):
            continue
        kind = life_kind(view, k)
        if kind not in (None, "inference"):
            rows.append((n, kind))
    rows.sort(key=lambda r: (r[0].occurred, r[0].id), reverse=True)
    result = _listing(rows, offset, limit)
    result["rows"] = [_source(view, n, kind) for n, kind in result["rows"]]
    return result


_PREVIEW = 16


def _role(link, p):
    side = "发起方" if link["left"] == p else "指向方"
    return link["label"] + " · " + ("双方" if link["symmetric"] else side)


def _credits(row, links, person):
    """An exact count with a bounded preview. The full link list pages by source."""
    roles = {}
    if row["role"]:
        roles[row["role"]] = None
    if row["pinned"]:
        roles[PIN_ROLES[row["category"]]] = None
    for link in links:
        roles[_role(link, person)] = None
    return {"roles": list(roles)[:_PREVIEW], "role_count": len(roles)}


class Biography:
    """Project only the selected person's dates. Join other people after paging."""

    def __init__(self, net):
        self.net = net
        self.view = net.view
        require_life(self.view)

    def _person(self, person):
        check(key(person) and person in self.net.people, "missing_target")
        return self.net.people[person]

    def _pending(self, edition, entry):
        k = entry.source
        disputed = k in self.view.proofs and self.view.proofs[k].objections
        return {
            "edition": edition,
            "source": k,
            "matter": entry.matter,
            "reason": "disputed" if disputed else "changed",
            "role": entry.role,
            "topic": entry.topic,
        }

    def review(self, *, person, offset=0, limit=40):
        self._person(person)
        return _listing(
            [
                self._pending(edition, e)
                for edition, e in self.net.experiences.items()
                if e.person == person
                and life_kind(self.view, e.source) in (None, "inference")
            ],
            offset,
            limit,
        )

    def _bindings(self, sources, *, person=None):
        """Only already checked sources reach this join. Keep insertion order in both directions."""
        people = defaultdict(dict)
        manual = {}
        links = defaultdict(list)
        if not sources:
            return people, manual, links
        for edition, entry in self.net.experiences.items():
            p, k = entry.person, entry.source
            if k not in sources or self.view.live[k].origin == "inferred":
                continue
            people[k][p] = None
            if person is None:
                manual.setdefault((p, k), (edition, entry))
        for (p, _), items in self.net.items.items():
            for item in items:
                k = item["source"]
                if k in sources:
                    people[k][p] = None
        for edges in self.net.relations.values():
            for edge in edges.values():
                for k in edge["evidence"]:
                    if k not in sources:
                        continue
                    for p in (edge["left"], edge["right"]):
                        people[k][p] = None
                        if person is None or p == person:
                            links[p, k].append(edge)
        return people, manual, links

    def people(self, *, source, offset=0, limit=40):
        check(key(source), "missing_reference")
        kind = life_kind(self.view, source)
        check(kind is not None, "missing_reference")
        people, manual, links = self._bindings({source})
        chunk = _listing(list(people[source]), offset, limit)
        result = []
        for p in chunk.pop("rows"):
            edition, entry = manual.get((p, source), (None, None))
            row = _source(self.view, self.view.live[source], kind)
            row.update(
                pinned=(p, source) in self.net.pins, role=entry.role if entry else None
            )
            result.append(
                {
                    "person": self._person(p),
                    "topic": entry.topic if entry else row["topic"],
                    "edition": edition,
                    "role": row["role"],
                    **_credits(row, links[p, source], p),
                }
            )
        return {**chunk, "people": result, "assignable": kind != "inference"}

    def _expiry(self, refs):
        # Every cited original is necessary. A peer can disappear when another
        # basis for their relationship ends, even if our own source survives.
        if not refs:
            return None
        times = [self.view.live[k].until for k in refs]
        for k in refs:
            note = self.view.live[k]
            if note.origin == "inferred":
                times.extend(self.view.live[r].until for r in note.references)
        for edges in self.net.relations.values():
            for edge in edges.values():
                if refs.isdisjoint(edge["evidence"]):
                    continue
                times.append(self.net.editions[edge["edition"]][0].until)
                times.extend(self.view.live[k].until for k in edge["evidence"])
        end = min(filter(None, times), default=None)
        return end.isoformat() if end else None

    def _calendar(self, person, include_inferences):
        rows = {}
        pending = count = 0

        def ensure(k, kind):
            if k not in rows:
                row = _source(self.view, self.view.live[k], kind)
                row.update(edition=None, role=None, pinned=False)
                rows[k] = row
            return rows[k]

        for edition, entry in self.net.experiences.items():
            if entry.person != person:
                continue
            kind = life_kind(self.view, entry.source)
            if kind in (None, "inference"):
                pending += 1
                continue
            row = ensure(entry.source, kind)
            if row["edition"] is None:
                row.update(edition=edition, topic=entry.topic, role=entry.role)
        for (p, _), items in self.net.items.items():
            if p != person:
                continue
            for item in items:
                kind = item["category"]
                if kind == "inference":
                    count += 1
                    if not include_inferences:
                        continue
                ensure(item["source"], kind)["pinned"] = True
        for (p, _), links in self.net.adjacent.items():
            if p != person:
                continue
            for link in links:
                for k in link["evidence"]:
                    if k not in rows:
                        ensure(k, life_kind(self.view, k))
        return rows, pending, count

    def life(self, *, person, include_inferences=False, **options):
        who = self._person(person)
        check(type(include_inferences) is bool, "fields")
        rows, pending, count = self._calendar(person, include_inferences)
        result = page(list(rows.values()), **options)
        selected = {r["source"] for r in result["rows"]}
        people, _, links = self._bindings(selected, person=person)
        for row in result["rows"]:
            k = row["source"]
            edges = links[person, k]
            row.update(_credits(row, edges, person))
            row["link_count"] = len(edges)
            row["links"] = [
                {f: link[f] for f in ("id", "label", "left", "right", "symmetric")}
                for link in edges[:_PREVIEW]
            ]
            peers = people[k]
            row["peer_count"] = len(peers) - 1
            row["peers"] = []
            for peer in peers:
                if peer != person:
                    p = self._person(peer)
                    row["peers"].append(
                        {f: p[f] for f in ("id", "name", "caption", "code")}
                    )
                    if len(row["peers"]) == _PREVIEW:
                        break
        return {
            **result,
            "person": who,
            "inferences": count,
            "pending": pending,
            "as_of": self.view.horizon.valid_at.isoformat(),
            "next_expiry": self._expiry(set(rows)),
        }
