"""Synthetic contact practice data, exact edition links and atomic failure cases."""

import unittest
from datetime import UTC, datetime

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Engine, Horizon, Note, Rejected, Scope
from lingshu.plugins.contact_example import load_example
from lingshu.plugins.contact_records import Item, Person, Relation, annotate, records
from lingshu.plugins.search import builtins

NOW = datetime(2026, 6, 1, tzinfo=UTC)
SHOW = "星河展览"


class ContactExampleTests(unittest.TestCase):
    def setUp(self):
        self.scope = Scope("example", "local")
        self.store = MemoryStore(self.scope)
        self.engine = Engine(self.store, self.scope, builtins())

    def load(self, token="demo"):
        return load_example(
            self.engine, expected=self.store.read().head, token=token, now=NOW
        )

    def view(self):
        return self.engine.snapshot(Horizon(NOW, NOW))

    def test_single_batch_with_distinct_namesakes_and_exact_relationship_evidence(self):
        result = self.load()
        self.assertEqual((result.revision, result.duplicate), (1, False))
        self.assertEqual(len(self.store.read().commits), 1)
        self.assertEqual(len(result.ids), 27)
        view = self.view()
        rows = list(records(view))
        self.assertEqual(len(rows), 17)
        self.assertEqual(len(view.live), 10)
        people = {id: p for id, _, p, _ in rows if isinstance(p, Person)}
        self.assertEqual(
            [(p.name, p.caption) for p in people.values()],
            [
                ("林舟", "策展人"),
                ("季青", "摄影师"),
                ("周禾", "设计师"),
                ("夏遥", "印刷联络"),
                ("陈砚", "场地协调"),
                ("林舟", "志愿者"),
            ],
        )
        relations = [r for _, _, r, _ in rows if isinstance(r, Relation)]
        self.assertEqual(
            [
                (
                    people[r.left].caption,
                    r.label,
                    people[r.right].caption,
                    r.symmetric,
                    r.matter,
                )
                for r in relations
            ],
            [
                ("策展人", "邀请", "摄影师", False, SHOW),
                ("策展人", "合作", "设计师", True, SHOW),
                ("策展人", "审稿", "摄影师", False, SHOW),
                ("设计师", "委托", "印刷联络", False, SHOW),
                ("摄影师", "对接", "场地协调", True, SHOW),
                ("印刷联络", "送样", "场地协调", False, SHOW),
                ("志愿者", "推荐", "摄影师", False, "阅读小组"),
            ],
        )
        self.assertEqual(len({r.evidence for r in relations}), 7)
        for relation in relations:
            (edition,) = relation.evidence
            proof = view.live[edition]
            self.assertIn(edition, view.ready)
            self.assertEqual(
                (proof.event, proof.kind, proof.origin),
                (relation.matter, "event", "observed"),
            )
            self.assertIn(people[relation.left].name, proof.body)
            self.assertIn(people[relation.right].name, proof.body)

    def test_all_four_cards_belong_to_the_curator_and_only_the_inference_needs_review(
        self,
    ):
        self.load()
        view = self.view()
        rows = list(records(view))
        curator = next(
            id
            for id, _, p, _ in rows
            if isinstance(p, Person) and p.caption == "策展人"
        )
        cards = [item for _, _, item, _ in rows if isinstance(item, Item)]
        self.assertEqual(len(cards), 4)
        self.assertEqual({(c.person, c.matter) for c in cards}, {(curator, SHOW)})
        sources = {view.live[c.source].kind: view.live[c.source] for c in cards}
        self.assertEqual(
            {(n.kind, n.part, n.origin, n.role) for n in sources.values()},
            {
                ("profile", "contacts", "stated", "normal"),
                ("promise", "contacts", "stated", "duty"),
                ("event", "diary", "observed", "normal"),
                ("hypothesis", "library", "inferred", "normal"),
            },
        )
        self.assertEqual({n.event for n in sources.values()}, {SHOW})
        original = sources["event"].id
        inference = sources["hypothesis"]
        self.assertEqual(inference.paths, ((original,),))
        self.assertEqual(view.proofs[inference.id].use, "review")
        self.assertEqual(set(view.live) - view.ready, {inference.id})
        self.engine.submit(
            (Change("withdraw", original),),
            expected=view.head,
            token="withdraw",
            known=NOW,
        )
        self.assertEqual(self.view().proofs[inference.id].use, "missing")

    def test_same_name_and_matter_cannot_link_existing_records(self):
        note = Note(
            "other",
            "diary",
            "event",
            "林舟",
            "林舟与季青到场。",
            SHOW,
            NOW,
            "other",
            origin="observed",
        )
        existing = annotate(self.view(), "other-person", Person("林舟", "策展人", ()))
        self.engine.submit(
            (Change("add", note=note), existing),
            expected=self.store.read().head,
            token="previous",
            known=NOW,
        )
        new_ids = set(self.load().ids)
        self.assertNotIn(existing.note.id, new_ids)
        self.assertNotIn(note.id, new_ids)
        for _, _, data, _ in records(self.view()):
            if isinstance(data, Relation):
                self.assertTrue({data.left, data.right, *data.evidence} <= new_ids)
            elif isinstance(data, Item):
                self.assertTrue({data.person, data.source} <= new_ids)

    def test_duplicate_also_rejected_after_originals_withdrawn(self):
        self.load()
        before = self.store.read()
        for token in ("demo", "other"):
            with self.assertRaisesRegex(Rejected, "^example_loaded$"):
                self.load(token)
            self.assertIs(self.store.read(), before)
        self.engine.submit(
            tuple(Change("withdraw", k) for k in self.view().live),
            expected=before.head,
            token="remove",
            known=NOW,
        )
        before = self.store.read()
        with self.assertRaisesRegex(Rejected, "^example_loaded$"):
            self.load("again")
        self.assertIs(self.store.read(), before)

    def test_part_disabled_or_stale_snapshot_never_writes(self):
        before = self.store.read()
        registry = self.engine.registry
        for missing in ("library", "diary", "contacts"):
            others = tuple(name for name in registry.readers if name != missing)
            engine = Engine(self.store, self.scope, registry.subset(others))
            with self.assertRaisesRegex(Rejected, "^unavailable$"):
                load_example(engine, expected=before.head, token="demo", now=NOW)
            self.assertIs(self.store.read(), before)
        with self.assertRaisesRegex(Rejected, "^stale_snapshot$"):
            load_example(self.engine, expected="stale", token="demo", now=NOW)
        with self.assertRaisesRegex(Rejected, "^stamp$"):
            self.load("")
        self.assertIs(self.store.read(), before)
