"""Compare indexed selection to a linear scan of separate synthetic catalog cards."""

from __future__ import annotations

import random
import sys
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

if not sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Engine, Horizon, Note, Scope
from lingshu.plugins.catalog import Catalog
from lingshu.plugins.catalog_records import Filing, Heading, file_change
from lingshu.plugins.search import builtins

NOW = datetime(2026, 12, 16, 23, tzinfo=timezone(timedelta(hours=8)))
NAMES = {
    "tag": ["记录", "待检", "旧版", "已收"],
    "event": ["会议", "交付", "演练"],
    "purpose": ["取样", "讲解", "对照"],
    "session": ["session-a", "session-b", "session-c"],
    "object": ["book-1", "book-2", "book-3"],
    "collection": ["书", "书/古籍", "书/古籍/甲", "书/古籍/乙", "书目", "训练"],
    "part": ["diary", "library"],
}
MULTI = ("tag", "purpose", "object", "collection")


def example():
    rng = random.Random(8269)
    scope = Scope("example", "owner")
    e = Engine(MemoryStore(scope), scope, builtins())
    changes = []
    cards = {}
    for i in range(128):
        k = f"item-{i}"
        values = {
            field: rng.sample(options, rng.randrange(3) if field in MULTI else 1)
            for field, options in NAMES.items()
        }
        when = NOW - timedelta(minutes=rng.randrange(5 * 24 * 60))
        cards[k] = (str(when.date()), values)
        part = values["part"][0]
        n = Note(
            k,
            part,
            "event" if part == "diary" else "method",
            "编目",
            "所有正文都有记录、待检和旧版等词。",
            values["event"][0],
            when.astimezone(UTC),
            k,
            tags=tuple(values["tag"]),
        )
        slip = Filing(
            session=Heading(values["session"][0], "同名会话"),
            objects=tuple(Heading(x, "同名书") for x in values["object"]),
            purposes=tuple(values["purpose"]),
            collections=tuple(values["collection"]),
        )
        changes.extend((Change("add", note=n), file_change(scope, k, n, slip)))
    e.submit(tuple(changes), expected=e.store.read().head, token="sample", known=NOW)
    return cards, Catalog(e.snapshot(Horizon(NOW, NOW)))


def reference(card, spec):
    """No postings, production predicates, normalizers or hidden field expansion."""
    d, fields = card
    if "since" in spec and d < spec["since"]:
        return False
    if "through" in spec and d > spec["through"]:
        return False

    def found(field, value):
        if field == "collection":
            return any(x == value or x.startswith(value + "/") for x in fields[field])
        return value in fields[field]

    if any(found(k, v) for k, vs in spec["exclude"].items() for v in vs):
        return False
    for k, vs in spec["include"].items():
        predicate = all if k in spec["all"] else any
        if not predicate(found(k, v) for v in vs):
            return False
    return True


def conditions(seed):
    rng = random.Random(seed)
    spec = {"include": {}, "exclude": {}, "all": []}
    for field in rng.sample(list(NAMES), rng.randint(1, 4)):
        terms = rng.sample(NAMES[field], rng.randint(1, 2))
        j = rng.randint(0, len(terms))
        if j:
            spec["include"][field] = terms[:j]
            if j > 1 and field in MULTI and rng.getrandbits(1):
                spec["all"].append(field)
        if j != len(terms):
            spec["exclude"][field] = terms[j:]
    if rng.getrandbits(1):
        spec["since"] = "2026-12-13"
    if rng.getrandbits(1):
        spec["through"] = "2026-12-15"
    return spec


def main():
    cards, index = example()
    totals = checks = 0
    for seed in range(1000):
        spec = conditions(seed)
        expected = {k for k, card in cards.items() if reference(card, spec)}
        got = index.select(spec).ids
        if got != expected:
            raise AssertionError((seed, spec, got ^ expected))
        totals += len(got)
        if seed % 20:
            continue
        info = index.describe(spec)
        if info["total"] != len(cards) or info["selected"] != len(expected):
            raise AssertionError(("pool", seed))
        for field, choices in NAMES.items():
            base = {
                k: v
                for k, v in spec["include"].items()
                if k != field or k in spec["all"]
            }
            actual = {v["value"]: v["count"] for v in info["options"][field]}
            for value in choices:
                query = {
                    **spec,
                    "include": {**base, field: [*base.get(field, []), value]},
                    "all": [*spec["all"], field],
                }
                count = sum(reference(card, query) for card in cards.values())
                if count != actual.get(value):
                    raise AssertionError((seed, field, value, count, actual))
                checks += 1
    print(
        f"PASS: 1000 selections over {len(cards)} originals, {totals} matches, {checks} facet counts."
    )


if __name__ == "__main__":
    main()
