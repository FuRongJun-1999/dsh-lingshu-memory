"""Exercise public owner workflows at both sides of historical boundaries."""

import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from itertools import count

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Engine, Horizon, Note, Rejected, Scope
from lingshu.plugins.search import builtins
from lingshu.workflow import run

MATTER = "纸样核对"


def at(tick):
    """Adjacent ticks straddle an exact boundary at the clock's resolution."""
    return datetime(2026, 6, 1, tzinfo=UTC) + timedelta(microseconds=tick)


class ContactHistoryTests(unittest.TestCase):
    def setUp(self):
        scope = Scope("example", "local")
        self.store = MemoryStore(scope)
        self.engine = Engine(self.store, scope, builtins())
        self.tokens = count()
        self.original = Note(
            "proof",
            "diary",
            "event",
            "交接单",
            "向晴把第一份纸样交给许池。",
            MATTER,
            at(0),
            "slip",
            origin="observed",
        )
        self.submit(0, Change("add", note=self.original))
        self.sender = self.write(0, "save_person", name="向晴", aliases=["晴姐"])
        self.receiver = self.write(0, "save_person", name="许池")
        self.pin = self.write(1, "pin_contact", person=self.sender, source="proof")
        self.relation = {
            "left": self.sender,
            "right": self.receiver,
            "matter": MATTER,
            "label": "交样",
            "symmetric": False,
            "evidence": ["proof"],
            "until": at(8).isoformat(),
        }
        self.edge = self.write(1, "save_relation", **self.relation)

    def submit(self, tick, change):
        self.engine.submit(
            (change,),
            expected=self.store.read().head,
            token=f"source-{next(self.tokens)}",
            known=at(tick),
        )

    def write(self, tick, action, **args):
        result = run(
            self.engine,
            {"action": action, "token": f"owner-{next(self.tokens)}", **args},
            expected=self.store.read().head,
            now=at(tick),
        )
        return result["ids"][0] if result["ids"] else None

    def read(self, action, valid, known, **args):
        before = self.store.read().head
        try:
            return run(
                self.engine,
                {
                    "action": action,
                    "valid_at": at(valid).isoformat(),
                    "known_by": at(known).isoformat(),
                    **args,
                },
                expected=before,
                now=at(10),
            )
        finally:
            self.assertEqual(self.store.read().head, before)

    def detail(self, valid, known):
        return self.read(
            "contact_view", valid, known, matter=MATTER, person=self.sender
        )

    def graph(self, valid, known):
        return self.read(
            "contact_network",
            valid,
            known,
            matter=MATTER,
            start=self.sender,
            target=self.receiver,
        )

    def assert_no_path(self, valid, known):
        graph = self.graph(valid, known)
        self.assertEqual(
            (graph["status"], graph["steps"], graph["edges"]), ("disconnected", 0, [])
        )
        self.assertEqual(self.detail(valid, known)["relations"], [])

    def assert_changed(self, valid, known):
        self.assert_no_path(valid, known)
        detail = self.detail(valid, known)
        self.assertEqual(detail["status"], "unknown")
        self.assertEqual(detail["items"], [])
        self.assertEqual(
            {(entry["edition"], entry["reason"]) for entry in detail["review"]},
            {(self.edge, "changed"), (self.pin, "changed")},
        )

    def test_planned_end_is_exclusive_and_withdrawable_after_expiry(self):
        self.assert_no_path(0, 2)
        self.assert_no_path(2, 0)
        self.assertEqual(self.graph(1, 1)["status"], "found")
        self.assertEqual(self.graph(7, 1)["status"], "found")
        self.assert_no_path(8, 1)
        self.assert_no_path(9, 9)
        self.assertEqual(self.detail(8, 1)["ended"][0]["edition"], self.edge)
        self.write(9, "remove_contact", edition=self.edge)
        self.assert_no_path(7, 1)
        self.assertEqual(self.detail(9, 9)["ended"], [])
        self.assertEqual(self.detail(7, 1)["items"][0]["id"], self.pin)

    def test_end_relation_changes_the_known_end_without_erasing_the_past(self):
        before = self.store.read().head
        with self.assertRaisesRegex(Rejected, "^time$"):
            self.write(1, "end_relation", edition=self.edge)
        self.assertEqual(self.store.read().head, before)
        end = self.write(4, "end_relation", edition=self.edge)
        self.assertEqual(self.graph(4, 3)["edges"][0]["until"], at(8).isoformat())
        previous = self.graph(3, 4)["edges"][0]
        self.assertEqual((previous["id"], previous["edition"]), (self.edge, end))
        self.assertEqual(previous["until"], at(4).isoformat())
        self.assert_no_path(4, 4)
        self.assertEqual(self.detail(4, 4)["ended"][0]["edition"], end)
        self.assertEqual(self.detail(4, 4)["items"][0]["source"], "proof")
        self.write(5, "remove_contact", edition=end)
        self.assert_no_path(3, 3)
        self.assert_no_path(3, 5)
        self.assertEqual(self.detail(4, 4)["ended"], [])
        self.assertIn("proof", self.engine.snapshot(Horizon(at(5), at(5))).live)

    def test_removing_a_pin_and_a_revised_link_are_independent(self):
        self.write(2, "remove_contact", edition=self.pin)
        self.assertEqual(self.detail(1, 1)["items"], [])
        self.assertEqual(self.graph(1, 1)["status"], "found")
        changed = {**self.relation, "previous": self.edge, "label": "送审"}
        latest = self.write(3, "save_relation", **changed)
        self.assertEqual(self.graph(3, 2)["edges"][0]["label"], "交样")
        self.assertEqual(self.graph(3, 3)["edges"][0]["label"], "送审")
        self.write(4, "remove_contact", edition=latest)
        self.assert_no_path(2, 2)
        self.assert_no_path(3, 3)
        self.assertIn("proof", self.engine.snapshot(Horizon(at(4), at(4))).live)

    def test_late_change_invalidates_only_from_effective_time_and_requires_relink(self):
        new = replace(
            self.original, id="later", occurred=at(3), body="第二份纸样也已送到。"
        )
        self.submit(4, Change("change", "proof", new))
        self.assertEqual(self.graph(3, 3)["status"], "found")
        self.assertEqual(self.graph(2, 4)["status"], "found")
        self.assert_changed(3, 4)
        changed = {**self.relation, "previous": self.edge, "evidence": ["later"]}
        edition = self.write(5, "save_relation", **changed)
        self.assert_changed(4, 5)
        self.assert_changed(5, 4)
        (edge,) = self.graph(5, 5)["edges"]
        self.assertEqual((edge["id"], edge["edition"]), (self.edge, edition))
        self.assertEqual(list(edge["evidence"]), ["later"])
        self.assertEqual(self.detail(5, 5)["items"], [])

    def test_correction_changes_the_past_only_after_it_is_known(self):
        corrected = replace(self.original, id="corrected", body="收件人登记有误。")
        self.submit(4, Change("correct", "proof", corrected))
        self.assertEqual(self.graph(2, 3)["status"], "found")
        self.assert_changed(2, 4)

    def test_evidence_withdrawal_also_masks_prior_views_without_review_hints(self):
        self.submit(4, Change("withdraw", "proof"))
        for valid, known in ((2, 2), (2, 4), (5, 5), (8, 2), (9, 9)):
            self.assert_no_path(valid, known)
            detail = self.detail(valid, known)
            self.assertEqual((detail["items"], detail["review"]), ([], []))
            self.assertEqual(detail["ended"], [])
            directory = self.read("contact_directory", valid, known)
            self.assertEqual(
                (directory["matters"], directory["review_matters"]), ([], [])
            )

    def test_person_renames_preserve_identity_and_removal_hides_every_edition(self):
        second = self.write(3, "save_person", previous=self.sender, name="向青")
        third = self.write(4, "save_person", previous=second, name="向岚")
        for valid, known, edition, name in (
            (2, 5, self.sender, "向晴"),
            (4, 3, second, "向青"),
            (4, 4, third, "向岚"),
        ):
            graph = self.graph(valid, known)
            person = graph["nodes"][0]
            self.assertEqual(
                (person["id"], person["edition"], person["name"]),
                (self.sender, edition, name),
            )
            self.assertEqual(graph["edges"][0]["left"], self.sender)
            self.assertEqual(self.detail(valid, known)["items"][0]["id"], self.pin)

        self.write(5, "remove_contact", edition=third)
        for tick in (2, 3, 4, 5):
            directory = self.read("contact_directory", tick, tick)
            self.assertEqual([p["id"] for p in directory["people"]], [self.receiver])
            self.assertEqual(
                (directory["matters"], directory["review_matters"]), ([], [])
            )
            with self.assertRaisesRegex(Rejected, "^missing_target$"):
                self.detail(tick, tick)
            other = self.read(
                "contact_view", tick, tick, person=self.receiver, matter=MATTER
            )
            self.assertEqual((other["relations"], other["review"]), ([], []))

        new = self.write(6, "save_person", name="向晴", aliases=["晴姐"])
        self.assertNotIn(new, (self.sender, second, third))
        person = self.read("contact_view", 6, 6, person=new, matter=MATTER)
        self.assertEqual(
            (person["items"], person["relations"], person["review"]), ([], [], [])
        )
        graph = self.read(
            "contact_network", 6, 6, matter=MATTER, start=new, target=self.receiver
        )
        self.assertEqual(graph["status"], "disconnected")
        self.assertIn("proof", self.engine.snapshot(Horizon(at(6), at(6))).live)
