"""Independent expectations for filing, scoped retrieval and exact owner projections."""

from __future__ import annotations

from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from lingshu.adapters.journal import FileStore, MemoryStore
from lingshu.demo import ZONE
from lingshu.kernel import (
    Change,
    Engine,
    Horizon,
    Ledger,
    Note,
    Query,
    Rejected,
    Scope,
    Selection,
)
from lingshu.kernel.ledger import canonical, loads
from lingshu.plugins.catalog import Catalog, CatalogIndex, checked
from lingshu.plugins.catalog_records import Files, Filing, Heading, file_change
from lingshu.plugins.search import builtins
from lingshu.studio.session import Session

NOW = datetime(2026, 12, 16, 18, 30, tzinfo=ZONE)
YESTERDAY = NOW - timedelta(days=1)
H = Horizon(NOW, NOW)
SCOPE = Scope("workbench", "reader")
BOOK = {"id": "book-1", "name": "志怪集"}
FILM = {"id": "film-1", "name": "志怪集"}
MEETING = {"id": "room-1", "name": "初勘"}
OTHER = {"id": "room-2", "name": "初勘"}
SLIP = {
    "session": MEETING,
    "objects": [BOOK, FILM],
    "collections": ["研究/古籍", "研究/史料", "授课/拓印"],
    "purposes": ["验收", "教学"],
    "tags": ["蓝标"],
}


def diary(k, **overrides):
    return replace(
        Note(k, "diary", "event", "核对", "核对旧样", "交接", YESTERDAY, k), **overrides
    )


def recipe(filters, **overrides):
    return dict(
        {
            "filters": filters,
            "phrase": "",
            "mode": "exact",
            "order": "all",
            "history": False,
        },
        **overrides,
    )


class Owner(TestCase):
    def setUp(self):
        self.now = NOW
        self.store = MemoryStore(SCOPE)
        self.app = Session(self.store, clock=lambda: self.now)

    def read(self, op="catalog", **args):
        return self.app.request(
            {
                "config": self.app.config,
                "op": op,
                "head": self.store.read().head,
                **args,
            }
        )

    def write(self, n, slip=None, **args):
        return self.app.request(
            {
                "config": self.app.config,
                "op": "write",
                "expected": self.store.read().head,
                "token": "write-" + n.id,
                "change": {"op": "add", "note": loads(canonical(asdict(n)))},
                **({"filing": slip} if slip is not None else {}),
                **args,
            }
        )

    def edit(self, action, **data):
        return self.read(
            "catalog_edit",
            input={"action": action, **data},
            token=f"edit-{len(self.store.read().commits)}",
        )

    def batch(self, *changes):
        log = self.store.read()
        return self.app.engine().submit(
            changes,
            expected=log.head,
            known=self.now,
            token=f"batch-{len(log.commits)}",
        )

    def matches(self, **include):
        return set(self.read(filters={"include": include})["ids"])

    def config(self, *parts, paused=False):
        self.app.request(
            {
                "op": "configure",
                "config": self.app.config,
                "enabled": list(parts),
                "paused": paused,
            }
        )


class FilingContract(Owner):
    def test_same_names_separate_codes_multiple_folders_no_copies(self):
        self.write(diary("one", tags=("蓝标",)), SLIP)
        self.write(
            diary("two", body="初勘 志怪集 蓝标"),
            {"objects": [FILM], "session": OTHER, "collections": ["研究生/古籍"]},
        )
        self.write(diary("three"))
        view = self.app.engine().snapshot(H)
        self.assertEqual(len(view.history), 3)
        self.assertEqual(len(view.controls), 2)
        self.assertEqual(view.ready, {"one", "two", "three"})
        self.assertEqual(self.matches(session=["room-1"]), {"one"})
        self.assertEqual(self.matches(session=["room-2"]), {"two"})
        self.assertEqual(self.matches(object=["book-1"]), {"one"})
        self.assertEqual(self.matches(object=["film-1"]), {"one", "two"})
        self.assertEqual(self.matches(tag=["蓝标"]), {"one"})
        self.assertEqual(self.matches(tag=["蓝"]), set())
        self.assertEqual(self.matches(purpose=["验收"], tag=["蓝标"]), {"one"})
        self.assertEqual(self.matches(collection=["研究"]), {"one"})
        self.assertEqual(self.matches(collection=["授课/拓印"]), {"one"})
        self.assertEqual(self.matches(filed=["no"]), {"three"})
        self.assertEqual(self.matches(filed=["yes"]), {"one", "two"})
        self.assertEqual(self.matches(collection=["研究", "授课"]), {"one"})
        options = self.read()["catalog"]["options"]
        self.assertEqual(
            {v["value"]: v["count"] for v in options["collection"]}["研究"], 1
        )
        self.assertEqual(options["tag"][0]["count"], 1)
        self.assertNotIn("核对旧样", canonical(self.read()))
        self.assertNotIn(
            "filing", {k for p in self.read("state")["plugins"] for k in p["kinds"]}
        )

    def test_boolean_selection_and_contextual_counts(self):
        self.write(diary("a"), SLIP)
        self.write(diary("b"), {"objects": [BOOK], "purposes": ["验收"]})
        self.write(diary("c", event="义课"), {"objects": [FILM], "purposes": ["教学"]})
        ids = {"object": ["book-1", "film-1"]}
        self.assertEqual(self.matches(**ids), {"a", "b", "c"})
        self.assertEqual(
            self.read(filters={"include": ids, "all": ["object"]})["ids"], ["a"]
        )
        result = self.read(
            filters={"include": {"purpose": ["验收"], "object": ["film-1"]}}
        )
        self.assertEqual(result["ids"], ["a"])
        self.assertEqual(
            [v["count"] for v in result["catalog"]["options"]["object"]], [2, 1]
        )
        self.assertEqual(
            self.read(filters={"exclude": {"purpose": ["教学"]}})["ids"], ["b"]
        )
        self.assertEqual(
            self.read(
                filters={
                    "include": {"event": ["交接"]},
                    "exclude": {"object": ["book-1"]},
                }
            )["ids"],
            [],
        )
        self.assertEqual(self.matches(session=["unknown"]), set())
        self.assertEqual(
            self.matches(
                part=["diary"],
                source=["a"],
                kind=["event"],
                origin=["stated"],
                role=["normal"],
                status=["ready"],
            ),
            {"a"},
        )

    def test_calendar_uses_beijing_occurrence_not_knowledge_or_host_day(self):
        utc = datetime(2026, 12, 15, 16, tzinfo=UTC)
        self.write(diary("before", occurred=utc - timedelta(microseconds=1)))
        self.write(diary("after", occurred=utc))
        day = "2026-12-16"
        self.assertEqual(
            self.read(filters={"since": day, "through": day})["ids"], ["after"]
        )
        self.assertEqual(
            self.read(filters={"through": "2026-12-15"})["ids"], ["before"]
        )
        self.assertEqual(self.read(known="2026-12-15")["ids"], [])
        self.assertEqual(self.read(at="2026-12-15")["ids"], ["before"])
        self.assertEqual(
            self.read("find", phrase="旧样", filters={"since": day}, history=False)[
                "ids"
            ],
            ["after"],
        )

    def test_reclassify_does_not_change_evidence_or_transfer_to_successor(self):
        self.write(diary("original"), SLIP)
        self.write(diary("against", against=("original",)))
        before = self.app.engine().snapshot(H)
        self.now += timedelta(days=1)
        self.edit("refile", id="original", filing={"purposes": ["重看"]})
        after = self.app.engine().snapshot(Horizon(self.now, self.now))
        self.assertEqual(before.history, after.history)
        self.assertEqual(before.proofs, after.proofs)
        self.assertEqual(before.disputes, after.disputes)
        self.assertEqual(self.matches(purpose=["重看"]), {"original"})
        self.assertEqual(
            self.read(known="2026-12-16", filters={"include": {"session": ["room-1"]}})[
                "ids"
            ],
            ["original"],
        )
        self.batch(Change("correct", "original", diary("new", body="旧样有误")))
        self.assertEqual(self.matches(purpose=["重看"]), set())
        self.assertEqual(
            self.read(history=True, filters={"include": {"purpose": ["重看"]}})["ids"],
            ["original"],
        )
        self.assertEqual(self.read("detail", id="new")["filing"]["purposes"], ())
        self.batch(Change("withdraw", "original"))
        self.assertNotIn("重看", canonical(self.read(history=True)))
        self.assertNotIn(
            "志怪集", canonical(self.read(known="2026-12-16", history=True))
        )

    def test_atomic_validation_and_replay(self):
        original = self.store.read().head
        saved = self.write(diary("first"), SLIP)
        self.assertEqual(len(saved["ids"]), 2)
        retry = self.write(diary("first"), SLIP, expected=original)
        self.assertTrue(retry["duplicate"])
        self.assertEqual(retry["digest"], saved["digest"])
        with self.assertRaisesRegex(Rejected, "token_conflict"):
            self.write(diary("first"), {"session": OTHER}, expected=original)
        with self.assertRaisesRegex(Rejected, "heading_conflict"):
            self.write(diary("bad"), {"objects": [{"id": "book-1", "name": "新名称"}]})
        self.assertEqual(self.store.read().head, saved["digest"])
        self.assertNotIn("bad", self.read()["ids"])
        args = {
            "input": {"action": "refile", "id": "first", "filing": {}},
            "head": saved["digest"],
            "token": "remove-all",
        }
        result = self.read("catalog_edit", **args)
        self.assertFalse(result["duplicate"])
        self.now += timedelta(hours=1)
        self.assertTrue(self.read("catalog_edit", **args)["duplicate"])
        self.assertEqual(self.matches(filed=["no"]), {"first"})
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.read("catalog_edit", **{**args, "token": "new-token"})
        self.assertEqual(self.store.read().head, result["digest"])

    def test_headings_cannot_change_identity_on_a_disabled_shelf_or_after_withdrawal(
        self,
    ):
        self.write(diary("a"), SLIP)
        self.write(diary("claim", part="library", kind="claim"))
        self.config("library")
        conflict = {"objects": [{**BOOK, "name": "另一册"}]}
        original = self.store.read().head
        with self.assertRaisesRegex(Rejected, "^heading_conflict$"):
            self.edit("refile", id="claim", filing=conflict)
        with self.assertRaisesRegex(Rejected, "^heading_conflict$"):
            self.write(diary("b", part="library", kind="claim"), conflict)
        self.assertEqual(self.store.read().head, original)
        self.assertNotIn("志怪集", canonical(self.read(history=True)))
        self.config("diary", "contacts", "library")
        self.edit(
            "remember", name="旧书", recipe=recipe({"include": {"object": ["book-1"]}})
        )
        self.batch(Change("withdraw", "a"))
        with self.assertRaisesRegex(Rejected, "^heading_conflict$"):
            self.write(diary("b"), conflict)
        saved = self.read()["catalog"]["saved"][0]
        self.assertEqual(self.read(filters=saved["filters"])["ids"], [])
        # The same item can still be used by another shelf.
        self.edit("refile", id="claim", filing={"objects": [BOOK]})
        self.assertEqual(self.read(filters=saved["filters"])["ids"], ["claim"])

    def test_history_disabled_and_paused_never_publish_headings(self):
        self.write(diary("a"), SLIP)
        self.batch(Change("archive", "a"))
        self.assertNotIn("志怪集", canonical(self.read()))
        self.assertEqual(
            self.read(history=True, filters={"include": {"status": ["archived"]}})[
                "ids"
            ],
            ["a"],
        )
        with self.assertRaisesRegex(Rejected, "missing_target"):
            self.edit("refile", id="a", filing={})
        self.config("contacts", "library")
        self.assertNotIn("志怪集", canonical(self.read(history=True)))
        self.assertEqual(
            self.read("find", history=True, phrase="旧样", filters={})["ranked"], 0
        )
        self.config("diary", paused=True)
        with self.assertRaisesRegex(Rejected, "paused"):
            self.read()
        self.config("diary")
        self.assertFalse(self.read()["catalog"]["can_save"])
        self.batch(Change("restore", "a"))
        self.assertEqual(self.matches(object=["book-1"]), {"a"})
        self.assertEqual(self.read()["catalog"]["options"]["person"], [])

    def test_invalid_queries_and_malformed_filing_rejected(self):
        for spec in (
            None,
            [],
            {"term": ["x"]},
            {"include": {"typo": ["x"]}},
            {"include": {"tag": []}},
            {"include": {"tag": "蓝标"}},
            {"include": {"purpose": ["a", "a"]}},
            {"include": {"session": ["a b"]}},
            {"include": {"part": []}},
            {"all": ["tag"]},
            {"all": [{}]},
            {"include": {"part": ["diary"]}, "all": ["part"]},
            {"include": {"tag": ["A"]}, "exclude": {"tag": ["A"]}},
            {"include": {"status": ["likely"]}},
            {"since": "2026-12-15", "through": "2026-12-14"},
            {"since": "2026-W50-4"},
            {"through": False},
            {"since": "2026-02-29"},
            {"include": {"tag": [str(i) for i in range(33)]}},
        ):
            with self.subTest(spec=spec), self.assertRaises(Rejected):
                checked(spec)
            with self.assertRaises(Rejected):
                self.read("find", phrase="", history=False, filters=spec)
        before = self.store.read().head
        for slip in (
            {},
            {"object": [BOOK]},
            {"objects": [BOOK, BOOK]},
            {"session": {"id": 3, "name": "x"}},
            {"collections": ["/a"]},
            {"collections": ["a//b"]},
            {"collections": ["a /b"]},
            {"collections": ["a/b/c/d/e/f/g"]},
            {"purposes": [" "]},
            {"tags": ["\n"]},
        ):
            with self.subTest(slip=slip), self.assertRaises(Rejected):
                self.write(diary("invalid"), slip)
        self.assertEqual(self.store.read().head, before)


class Ranking(Owner):
    def test_one_of_a_hundred_is_the_only_document_given_to_the_ranker(self):
        self.batch(
            *(
                Change(
                    "add",
                    note=diary(
                        f"n{i}",
                        body="标签蓝标" if i == 1 else "旧样",
                        tags=("蓝标",) if i == 0 else (),
                    ),
                )
                for i in range(100)
            )
        )
        e = self.app.engine()
        view = e.snapshot(H)
        catalog = Catalog(view)
        ids = catalog.select({"include": {"tag": ["蓝标"]}})
        self.assertEqual(ids.ids, {"n0"})
        for mode in ("exact", "related", "broad"):
            registry = builtins(mode)
            part = registry.readers["diary"]
            sent = []

            def spy(phrase, docs, at, sent=sent, part=part):
                sent.append([d.id for d in docs])
                return part.rank(phrase, docs, at)

            r = registry.replace(replace(part, scorer=spy))
            instrumented = Engine(self.store, SCOPE, r)
            for limit in (1, 100):
                result = instrumented.in_view(
                    "diary", Query("蓝标", limit), view, within=ids
                )
                self.assertEqual(sent[-1], ["n0"])
                self.assertEqual((result.ranked, result.matched), (1, 1))
                self.assertEqual([x.document.id for x in result.hits], ["n0"])
            result = instrumented.in_view(
                "diary", Query("蓝标"), view, within=Selection(view, frozenset())
            )
            self.assertEqual(result.ranked, 0)
            self.assertEqual(len(sent), 2)
        self.assertEqual(e.search("diary", Query("蓝标"), H).ranked, 100)
        with self.assertRaisesRegex(Rejected, "selection"):
            e.in_view("diary", Query(""), e.snapshot(H), within=ids)
        with self.assertRaisesRegex(Rejected, "selection"):
            Selection(view, frozenset({"not-visible"}))
        with patch("lingshu.kernel.parts._propose", side_effect=AssertionError):
            self.assertEqual(len(self.read()["ids"]), 100)

    def test_omitting_a_counterclaim_never_promotes_its_target(self):
        self.write(diary("a"), SLIP)
        self.write(diary("b", against=("a",)), {"session": OTHER})
        self.write(diary("c", paths=(("a",),), tags=("依据",)))
        spec = {"exclude": {"session": ["room-2"]}}
        rows = self.read(filters=spec)
        self.assertTrue(rows["review_limited"] and rows["review_outside"])
        self.assertFalse(rows["flags"]["a"]["readable"])
        self.assertEqual(self.matches(status=["disputed"]), {"a", "b"})
        self.assertEqual(self.matches(status=["pending"]), {"c"})
        for order, ids in (
            ("all", {"a", "c"}),
            ("verified", set()),
            ("attention", set()),
        ):
            result = self.read(
                "find", phrase="核对", order=order, filters=spec, history=False
            )
            self.assertEqual(set(result["ids"]), ids)
            self.assertTrue(result["review_limited"] and result["disputed"])
            self.assertTrue(result["review_outside"])
            self.assertEqual(result["evidence_count"], 0)
            self.assertNotIn("b", result["flags"])
        self.assertEqual(
            self.read(
                "find",
                phrase="核对",
                history=False,
                order="verified",
                filters={"include": {"tag": ["依据"]}},
            )["ids"],
            [],
        )
        both = self.read(
            "find",
            phrase="",
            history=False,
            filters={"include": {"session": ["room-1", "room-2"]}},
            limit=1,
        )
        self.assertEqual(both["ids"], [])
        self.assertTrue(both["review_limited"])
        self.assertFalse(both["review_outside"])  # both selected, budget too small

    def test_separate_shelf_objection_survives_disable_without_metadata_leak(self):
        self.write(diary("a"), {"tags": ["甲"]})
        self.write(diary("b", part="library", kind="claim", against=("a",)), SLIP)
        self.config("diary")
        result = self.read(
            "find", phrase="", history=False, filters={"include": {"tag": ["甲"]}}
        )
        self.assertTrue(result["disputed"])
        self.assertEqual(result["flags"]["a"]["use"], "review")
        self.assertNotIn("志怪集", canonical(result))
        self.assertEqual(result["evidence_count"], 0)

    def test_different_labels_cannot_release_a_copy_or_count_twice(self):
        self.write(diary("a"), SLIP)
        self.write(diary("clone", source="a"), {"session": OTHER})
        self.assertEqual(
            self.read("find", phrase="", history=False, filters={})["evidence_count"], 1
        )
        self.write(diary("b", against=("a",)))
        self.assertEqual(
            self.read(
                "find",
                phrase="",
                history=False,
                order="verified",
                filters={"include": {"session": ["room-2"]}},
            )["ids"],
            [],
        )

    def test_invalid_annotations_never_act_as_proof(self):
        n = diary("first")
        change = file_change(SCOPE, "x", n, Filing(session=Heading("id", "同名")))
        self.batch(
            Change("add", note=n), replace(change, note=replace(change.note, body="{}"))
        )
        view = self.app.engine().snapshot(H)
        self.assertEqual(view.ready, {"first"})
        with self.assertRaisesRegex(Rejected, "filing"):
            Catalog(view)
        self.assertEqual([r["id"] for r in self.read("state")["records"]], ["first"])


class Bookshop(Owner):
    def setUp(self):
        super().setUp()
        self.app = Session.practice(clock=lambda: self.now)
        self.store = self.app.store
        self.read("life_example", token="workshop")
        people = self.read()["catalog"]["options"]["person"]
        self.ids = {p["caption"]: p["value"] for p in people}

    def test_namesakes_and_topics_follow_the_same_person_on_the_same_page(self):
        a, b = self.ids["古籍修复师"], self.ids["摄影志愿者"]
        spec = {
            "since": str(NOW.date()),
            "through": str(NOW.date()),
            "include": {"person": [a], "topic": ["修复"], "event": ["旧书修复"]},
        }
        both = {"life-demo-check", "life-demo-scan"}
        result = self.read("find", phrase="旧书修复", history=False, filters=spec)
        self.assertEqual(set(result["ids"]), both)
        self.assertEqual(result["ranked"], 2)
        self.assertEqual(self.matches(person=[a], topic=["影像"]), set())
        self.assertEqual(
            self.matches(person=[b], topic=["影像"]),
            {"life-demo-negative", "life-demo-scan"},
        )
        self.assertEqual(self.matches(person=[b], topic=["修复"]), set())
        self.assertEqual(
            self.read(filters={"include": {"person": [a, b]}, "all": ["person"]})[
                "ids"
            ],
            ["life-demo-scan"],
        )
        self.assertEqual(self.matches(tag=["印章"]), {"life-demo-scan"})
        self.assertEqual(self.matches(session=["demo-day2"]), both)
        self.config("diary", "library")
        self.assertEqual(self.matches(person=[a]), set())
        self.assertNotIn("古籍修复师", canonical(self.read()))
        self.assertEqual(self.matches(session=["demo-day2"]), both)


class Reuse(Owner):
    def test_expiry_rebuilds_without_a_write_and_preserves_old_as_of(self):
        self.write(diary("soon", until=NOW + timedelta(minutes=1)), SLIP)
        head = self.store.read().head
        with patch("lingshu.plugins.catalog.Files", wraps=Files) as builds:
            self.assertEqual(self.matches(object=["book-1"]), {"soon"})
            self.now += timedelta(seconds=30)
            self.assertEqual(self.matches(session=["room-1"]), {"soon"})
            self.assertEqual(builds.call_count, 1)
            self.now += timedelta(seconds=30)
            self.assertEqual(self.matches(session=["room-1"]), set())
            self.assertEqual(builds.call_count, 2)
        self.assertEqual(self.store.read().head, head)
        self.assertNotIn("志怪集", canonical(self.read()))
        self.assertIn("志怪集", canonical(self.read(history=True)))
        self.assertNotIn("志怪集", canonical(self.read()))
        self.assertEqual(self.read(at=str(YESTERDAY.date()))["ids"], ["soon"])
        self.assertEqual(self.read(known=str(YESTERDAY.date()))["ids"], [])

    def test_expiring_hidden_objection_updates_status_even_if_the_visible_id_set_is_fixed(
        self,
    ):
        self.write(diary("entry"), SLIP)
        self.write(
            diary(
                "objection",
                part="library",
                kind="claim",
                against=("entry",),
                until=NOW + timedelta(seconds=1),
            )
        )
        self.config("diary")
        self.assertEqual(self.matches(status=["disputed"]), {"entry"})
        self.assertEqual(self.matches(status=["ready"]), set())
        self.now += timedelta(seconds=1)
        self.assertEqual(self.matches(status=["ready"]), {"entry"})
        self.assertEqual(self.matches(status=["disputed"]), set())

    def test_external_write_and_other_owner_cannot_reuse_postings(self):
        self.write(diary("x"), SLIP)
        self.assertEqual(self.matches(session=["room-1"]), {"x"})
        Session(self.store, clock=lambda: self.now).engine().submit(
            (Change("withdraw", "x"),),
            expected=self.store.read().head,
            token="elsewhere",
            known=NOW,
        )
        self.assertNotIn("志怪集", canonical(self.read()))
        index = CatalogIndex()
        for owner, purpose in [("a", "练习"), ("b", "验收"), ("a", "练习")]:
            scope = Scope("shared", owner)
            e = Engine(MemoryStore(scope), scope, builtins())
            n = diary("same")
            e.submit(
                (
                    Change("add", note=n),
                    file_change(scope, "t", n, Filing(purposes=(purpose,))),
                ),
                expected=e.store.read().head,
                token="t",
                known=NOW,
            )
            catalog = Catalog(e.snapshot(H), cache=index)
            self.assertEqual(
                catalog.describe({})["options"]["purpose"],
                [{"value": purpose, "count": 1}],
            )

    def test_unknown_filter_name_must_not_be_an_unrestricted_search(self):
        self.write(diary("entry"), SLIP)
        for op in ("catalog", "find"):
            with self.assertRaisesRegex(Rejected, "request"):
                self.read(op, history=False, filter={"include": {"tag": ["missing"]}})


class SavedSearch(Owner):
    def test_persistent_dynamic_recipe_never_copies_an_original(self):
        with TemporaryDirectory() as tmp:
            directory = Path(tmp) / "example"
            self.store = FileStore(directory, SCOPE, create=True)
            self.app = Session(self.store, clock=lambda: self.now)
            self.write(diary("old"), SLIP)
            query = recipe({"include": {"purpose": ["教学"]}})
            result = self.edit("remember", name="备课", recipe=query)
            self.assertNotIn(
                "核对旧样", self.store.read().commits[-1].changes[0].note.body
            )
            self.assertEqual(self.read()["catalog"]["saved"][0]["name"], "备课")
            self.store = FileStore(directory, SCOPE)
            self.app = Session(self.store, clock=lambda: self.now)
            self.write(diary("new"), SLIP)
            saved = self.read()["catalog"]["saved"][0]
            self.assertEqual(
                set(self.read(filters=saved["filters"])["ids"]), {"old", "new"}
            )
            self.assertEqual(len(self.read("state")["records"]), 2)
            with self.assertRaisesRegex(Rejected, "search_name"):
                self.edit("remember", name="备课", recipe=query)
            self.config("diary", "library")
            self.assertEqual(self.read()["catalog"]["saved"], [])
            self.config("diary", "library", "contacts")
            self.edit("forget", id=result["ids"][0])
            self.assertEqual(self.read()["catalog"]["saved"], [])
            self.assertEqual(len(self.read()["ids"]), 2)
            log = self.store.read()
            self.assertEqual(Ledger.load(log.dump(), SCOPE), log)

    def test_no_privileged_control_writes_or_historical_filing(self):
        self.write(diary("a"), SLIP)
        control = self.store.read().commits[0].changes[1].note
        with self.assertRaisesRegex(Rejected, "control"):
            self.write(replace(control, id="clone"))
        with self.assertRaisesRegex(Rejected, "historical"):
            self.read(
                "catalog_edit",
                token="back",
                at=str(YESTERDAY.date()),
                input={"action": "refile", "id": "a", "filing": {}},
            )
        with self.assertRaisesRegex(Rejected, "empty_search"):
            self.edit("remember", name="空", recipe=recipe({}))
        with self.assertRaises(Rejected):
            self.edit("forget", id="a")
