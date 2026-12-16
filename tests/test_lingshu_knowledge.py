"""Grounded knowledge is projected on demand, not refreshed from similar words."""

import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Engine, Horizon, Ledger, Note, Query, Rejected, Scope
from lingshu.plugins import knowledge
from lingshu.plugins.search import builtins
from lingshu.workflow import run

T = datetime(2026, 1, 2, 12, tzinfo=UTC)
E = "书展"
DAY = timedelta(days=1)


def source(k, **kw):
    return Note(k, "diary", "message", "通知", "一号厅已经开放", E, T, "same", **kw)


class KnowledgeTests(unittest.TestCase):
    def setUp(self):
        s = Scope("local", "example")
        self.engine = Engine(MemoryStore(s), s, builtins())
        self.add(
            *(
                Change("add", note=n)
                for n in (
                    source("a"),
                    source("b", until=T + DAY),
                    replace(source("c"), source="else"),
                    source("inferred", paths=(("b",),)),
                    replace(source("hidden"), event="画展"),
                    replace(source("idea"), origin="imagined"),
                )
            )
        )
        self.draft = knowledge.Draft(E, "今日安排", "一号厅开放", (("a", "b"), ("c",)))

    def add(self, *changes):
        log = self.engine.store.read()
        self.engine.submit(
            changes, expected=log.head, token=f"event-{len(log.commits)}", known=T
        )
        self.v = self.engine.snapshot(Horizon(T, T))

    def publish(self, draft):
        first = knowledge.preview(self.v, draft)
        self.assertEqual(first.status, "review")
        res = knowledge.publish(
            self.engine,
            draft,
            expected=self.v.head,
            token=f"edition-{len(self.engine.store.read().commits)}",
            now=T,
            fingerprint=first.fingerprint,
        )
        self.v = self.engine.snapshot(Horizon(T, T))
        return res.ids[0]

    def test_source_groups_expiry_withdrawal_and_search(self):
        k = self.publish(self.draft)
        page = knowledge.page(self.v, E)
        self.assertEqual(page[0].status, "grounded")
        self.assertEqual([r.distinct_sources for r in page[0].routes], [1, 1])
        later = self.engine.snapshot(Horizon(T + DAY, T + DAY))
        self.assertEqual(knowledge.page(later, E)[0].status, "alternative")
        self.add(Change("withdraw", "a"))
        page = knowledge.page(self.v, E)
        self.assertEqual(page[0].routes[0].refs, (None, "b"))
        self.assertNotIn("a", page[0].added)
        self.assertIn(k, self.v.ready)
        self.add(Change("archive", "c"))
        self.assertIn(k, self.v.ready)
        self.assertEqual(knowledge.page(self.v, E)[0].status, "review")
        self.assertEqual(
            self.engine.search("library", Query("今日安排"), Horizon(T, T)).hits, ()
        )
        self.add(Change("restore", "c"))
        self.assertEqual(knowledge.page(self.v, E)[0].status, "alternative")
        self.add(Change("add", note=source("opp", against=(k,))))
        row = knowledge.page(self.v, E)[0]
        self.assertEqual(row.status, "review")
        self.assertEqual(row.routes[1].state, "clear")

    def test_no_chasing_replacements_version_diff_and_reopen(self):
        k = self.publish(self.draft)
        self.add(
            Change("change", "c", source("new")),
            Change("add", note=source("opp", against=("b",))),
        )
        row = knowledge.page(self.v, E)[0]
        self.assertEqual(
            (row.status, row.routes[0].state, row.routes[1].refs),
            ("review", "challenged", ("c",)),
        )
        new = self.publish(
            replace(self.draft, body="只开一号厅", previous=k, paths=(("new",),))
        )
        current, previous = knowledge.page(self.v, E)
        self.assertEqual(
            (current.id, current.previous, current.added, current.removed),
            (new, k, ("new",), ("a", "b", "c")),
        )
        self.assertEqual((current.status, previous.status), ("grounded", "superseded"))
        copy = Ledger.load(self.engine.store.read().dump(), self.engine.scope)
        self.assertEqual(len(copy.commits), 4)
        self.assertEqual(
            knowledge.preview(self.v, replace(self.draft, previous=k)).status,
            "stale_target",
        )

    def test_every_route_requires_current_same_event_originals(self):
        for k in ("hidden", "inferred", "unknown", "idea"):
            with self.subTest(k=k):
                draft = replace(self.draft, paths=(("a",), (k,)))
                self.assertEqual(
                    knowledge.preview(self.v, draft).status, "original_required"
                )
        self.assertEqual(
            knowledge.preview(self.v, replace(self.draft, max_bytes=1)).status, "budget"
        )
        for paths in (((),), (("a", "b"), ("b", "a"))):
            with self.assertRaises(Rejected):
                replace(self.draft, paths=paths)
        preview = knowledge.preview(self.v, self.draft)
        self.assertEqual(set(preview.packet.ids), {"a", "b", "c"})
        with self.assertRaisesRegex(Rejected, "unreviewed"):
            knowledge.publish(
                self.engine,
                replace(self.draft, body="换句话"),
                expected=self.v.head,
                token="word",
                now=T,
                fingerprint=preview.fingerprint,
            )
        self.add(Change("archive", "a"))
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            knowledge.publish(
                self.engine,
                self.draft,
                expected=preview.packet.head,
                token="race",
                now=T,
                fingerprint=preview.fingerprint,
            )

    def test_missing_reader_and_shared_adapter(self):
        off = Engine(
            self.engine.store, self.engine.scope, builtins().subset(("diary",))
        )
        self.assertEqual(
            knowledge.preview(off.snapshot(Horizon(T, T)), self.draft).status,
            "unavailable",
        )
        data = {
            "event": E,
            "title": "公告",
            "body": "已确认",
            "paths": [["a"], ["b", "c"]],
        }
        p = run(
            self.engine, data | {"action": "preview_entry"}, expected=self.v.head, now=T
        )
        actual = run(
            self.engine,
            data
            | {
                "action": "publish_entry",
                "fingerprint": p["fingerprint"],
                "token": "save",
            },
            expected=self.v.head,
            now=T,
        )
        result = run(
            self.engine,
            {"action": "page", "event": E},
            expected=actual["digest"],
            now=T,
        )
        self.assertEqual(result["entries"][0]["category"], "entry")
        self.assertFalse(knowledge.page(off.snapshot(Horizon(T, T)), E))

    def test_followups_separate_disputes_missing_roots_and_surviving_routes(self):
        k = self.publish(self.draft)

        def todo(v):
            return run(
                self.engine,
                {"action": "followups"},
                expected=v.head,
                now=v.horizon.valid_at,
            )

        self.assertEqual(todo(self.v), {"entries": [], "skills": []})
        later = self.engine.snapshot(Horizon(T + DAY, T + DAY))
        self.assertEqual(
            todo(later)["entries"],
            [{"id": k, "usable": 1, "total": 2, "status": "alternative"}],
        )
        # A direct objection to the conclusion leaves both sets of premises intact.
        self.add(Change("add", note=source("objection", against=(k,))))
        self.assertEqual(
            todo(self.v)["entries"],
            [{"id": k, "usable": 2, "total": 2, "status": "review"}],
        )
        self.add(
            Change("withdraw", "objection"),
            Change("archive", "b"),
            Change("withdraw", "c"),
        )
        self.assertEqual(
            todo(self.v)["entries"],
            [{"id": k, "usable": 0, "total": 2, "status": "review"}],
        )
        self.assertEqual(
            knowledge.pending(self.v)[0].status, knowledge.page(self.v, E)[0].status
        )
        self.publish(replace(self.draft, previous=k, paths=(("a",),)))
        self.assertFalse(todo(self.v)["entries"])
        other = Engine(
            self.engine.store, self.engine.scope, builtins().subset(("library",))
        )
        hidden = run(other, {"action": "followups"}, expected=self.v.head, now=T)
        self.assertEqual(hidden["entries"][0]["usable"], 0)
        self.assertEqual(hidden["entries"][0]["status"], "review")
        self.assertNotIn("一号厅", str(hidden))
        self.assertEqual(
            knowledge.pending(
                Engine(
                    self.engine.store, self.engine.scope, builtins().subset(("diary",))
                ).snapshot(Horizon(T, T))
            ),
            (),
        )
