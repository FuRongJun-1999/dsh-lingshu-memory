"""Compare indexed selection to a linear scan of separate synthetic catalog cards."""

from __future__ import annotations

import json
import random
import subprocess
import sys
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

if not sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Engine, Horizon, Note, Rejected, Scope
from lingshu.plugins.catalog import Catalog
from lingshu.plugins.catalog_records import Filing, Heading, file_change
from lingshu.plugins.search import builtins
from lingshu.studio.session import Session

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


def verify_dispatch():
    """Count store calls for identical results with zero, one and several shelves."""

    class Meter(MemoryStore):
        calls = 0
        invalidate = False

        def read(self):
            self.calls += 1
            if self.invalidate and self.calls == 2:
                # Another local process changed the ledger after selection.
                self.write(
                    (Change("withdraw", "page"),),
                    expected=super().read().head,
                    token="elsewhere",
                    known=NOW,
                )
            return super().read()

    db = Meter(Scope("example", "operator"))
    app = Session(db, clock=lambda: NOW)
    changes = tuple(
        Change("add", note=Note(k, part, kind, "凭证", "原文", "书坊", NOW, k))
        for k, part, kind in (
            ("page", "diary", "event"),
            ("document", "library", "claim"),
            ("person", "contacts", "preference"),
        )
    )
    receipt = app.engine().submit(
        changes, expected=db.read().head, token="seed", known=NOW
    )

    def search(filters):
        db.calls = 0
        return app.request(
            {
                "op": "find",
                "config": app.config,
                "head": receipt.digest,
                "phrase": "凭证",
                "mode": "exact",
                "history": False,
                "filters": filters,
            }
        )

    costs = []
    absent = {"include": {"source": ["unknown"]}}
    for f, expected in (
        (absent, set()),
        ({"include": {"part": ["diary"]}}, {"page"}),
        ({}, {"page", "document", "person"}),
    ):
        found = search(f)
        if set(found["ids"]) != expected or found["ranked"] != len(expected):
            raise AssertionError("dispatch")
        costs.append(db.calls)
    if not 2 <= costs[0] < costs[1] < costs[2]:
        raise AssertionError(("unneeded ledger reads", costs))
    db.invalidate = True
    try:
        search(absent)
    except Rejected as error:
        if str(error) != "stale_snapshot":
            raise
    else:
        raise AssertionError(
            "empty selection was returned without a final version check"
        )
    print(
        "PASS: ledger reads for 0, 1 and 3 selected parts:",
        costs,
        "stale projection rejected.",
    )


def verify_cli(workspace):
    """Exercise the public bridge in fresh processes without importing its handler."""
    root = (
        workspace.parent if sys.flags.isolated else Path(__file__).resolve().parents[1]
    )
    base = [sys.executable] + (["-I"] if sys.flags.isolated else [])
    base.extend(["-B", "-X", "utf8", "-m", "lingshu"])
    count = 0

    def call(op, *args, data=None, error=None):
        nonlocal count
        count += 1
        payload = (
            data
            if isinstance(data, bytes)
            else json.dumps(data, ensure_ascii=False).encode()
        )
        step = subprocess.run(
            [*base, op, "--workspace", str(workspace), *args],
            input=payload,
            cwd=root,
            capture_output=True,
            check=False,
            timeout=30,
        )
        if error:
            if (
                step.returncode != 2
                or step.stdout
                or json.loads(step.stderr) != {"error": error}
            ):
                raise AssertionError((op, error, step.returncode, step.stderr))
            return None
        if step.returncode or step.stderr:
            raise AssertionError((op, step.returncode, step.stderr))
        return json.loads(step.stdout)

    head = call("init")["head"]
    batch = [
        {
            "op": "add",
            "note": {
                "id": key,
                "source": key,
                "part": "diary",
                "kind": "event",
                "event": "装订",
                "title": "清单",
                "body": "仅供阅读的正文" + key,
                "occurred": f"2020-04-0{day}T09:00:00+08:00",
            },
        }
        for day, key in enumerate(("first", "later"), 1)
    ]
    head = call("submit", "--expected", head, "--token", "add", data=batch)["digest"]
    slip = {"session": {"id": "room-1", "name": "例会"}, "collections": ["书坊/古籍"]}
    command = {
        "action": "catalog_edit",
        "token": "slip",
        "input": {"action": "refile", "id": "first", "filing": slip},
    }
    receipt = call("work", "--expected", head, data=command)
    if not call("work", "--expected", head, data=command)["duplicate"]:
        raise AssertionError("retry")
    head = receipt["digest"]
    rules = {"include": {"session": ["room-1"], "collection": ["书坊"]}}
    opts = ("--filters-stdin",)
    listing = call("catalog", *opts, data=rules)
    if (
        listing["head"] != head
        or listing["ids"] != ["first"]
        or "仅供阅读的正文" in str(listing)
        or "saved" in listing["catalog"]
    ):
        raise AssertionError("unexpected disclosure or scope")
    if call("catalog", "--parts", "library")["ids"]:
        raise AssertionError("disabled shelf")
    if call("catalog", "--known-by", "2020-04-07T09:00:00+08:00")["ids"]:
        raise AssertionError("future knowledge")
    args = ("清单", "--part", "diary", "--match", "exact", "--limit", "1", *opts)
    selected = call("find", *args, data=rules)
    if (
        selected["ranked"] != 1
        or len(selected["hits"]) != 1
        or selected["hits"][0]["document"]["id"] != "first"
    ):
        raise AssertionError("ranked before filtering")
    absent = call("find", *args, data={"include": {"session": ["missing"]}})
    if absent["ranked"] or absent["hits"]:
        raise AssertionError("empty set widened")
    if call("find", *args, "--bytes", "0", data=rules)["status"] != "budget":
        raise AssertionError("read cap")
    call("find", *args, data={"include": {"typo": ["x"]}}, error="filters")
    call("catalog", *opts, data=b'{"include":{},"include":{}}', error="json")
    call("catalog", *opts, data=b" " * 1048577, error="size")
    recipe = {
        "filters": rules,
        "phrase": "清单",
        "mode": "exact",
        "order": "all",
        "history": False,
    }
    record = {
        "action": "catalog_edit",
        "token": "query",
        "input": {"action": "remember", "name": "验收清单", "recipe": recipe},
    }
    query = call("work", "--expected", head, data=record)
    head = query["digest"]
    if call("catalog", "--saved")["catalog"]["saved"][0]["name"] != "验收清单":
        raise AssertionError("missing named query")
    call(
        "catalog",
        "--saved",
        "--valid-at",
        "2020-04-07T09:00:00+08:00",
        error="historical",
    )
    for entry in (receipt, query):
        call(
            "submit",
            "--expected",
            head,
            "--token",
            "raw",
            data=[{"op": "withdraw", "target": entry["ids"][0]}],
            error="control",
        )
    raw = {
        **batch[0]["note"],
        "id": "raw",
        "kind": "filing",
        "role": "control",
        "complete": False,
    }
    call(
        "submit",
        "--expected",
        head,
        "--token",
        "raw",
        data=[{"op": "add", "note": raw}],
        error="control",
    )
    if call("status")["head"] != head:
        raise AssertionError("denied request changed the ledger")
    print(
        f"PASS: {count} owner CLI processes, including scoped lookup, replay and control boundaries."
    )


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
    verify_dispatch()
    with TemporaryDirectory() as folder:
        verify_cli(Path(folder) / "synthetic")


if __name__ == "__main__":
    main()
