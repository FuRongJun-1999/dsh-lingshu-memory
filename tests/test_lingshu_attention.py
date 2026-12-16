"""Affects attention only, after visibility, before a human decides. Synthetic examples."""

import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import (
    Change,
    Engine,
    Feeling,
    Horizon,
    Note,
    Query,
    Rejected,
    Scope,
)
from lingshu.plugins import attention
from lingshu.plugins.search import builtins
from lingshu.workflow import run

T = datetime(2026, 4, 1, tzinfo=UTC)
H = Horizon(T, T)


def message(k):
    return Note(
        k,
        "diary",
        "message",
        "行程消息",
        "乘车去看展",
        "周末",
        T,
        k,
        feeling=Feeling(None, 1),
    )


class AttentionTests(unittest.TestCase):
    def setUp(self):
        s = Scope("local", "owner")
        self.e = Engine(MemoryStore(s), s, builtins())
        self.write(
            *(
                Change("add", note=n)
                for n in (
                    message("a"),
                    message("b"),
                    replace(message("x"), event="日常", body="晚安"),
                    replace(message("d"), role="duty"),
                    replace(message("guess"), origin="retold"),
                )
            )
        )

    def write(self, *changes):
        log = self.e.store.read()
        self.e.submit(
            changes, expected=log.head, known=T, token=f"batch-{len(log.commits)}"
        )
        self.v = self.e.snapshot(H)

    def set(self, **kwargs):
        opts = {
            "target": "b",
            "preference": 1,
            "deviation": 1,
            "days": 28,
            "token": "prefer",
            "expected": self.v.head,
            "now": T,
        }
        receipt = attention.record(self.e, **(opts | kwargs))
        self.v = self.e.snapshot(H)
        return receipt.ids[0]

    def positions(self, phrase="看展"):
        return attention.compare(self.e, self.v, phrase=phrase)["ranking"]

    def test_exact_titles_and_duties_are_fixed_no_injection(self):
        given = self.positions()
        old = self.v
        self.set()
        after = self.positions()
        self.assertEqual(set(self.v.ready), set(old.ready))
        self.assertEqual(self.v.proofs, old.proofs)
        self.assertEqual({r["id"] for r in after}, {r["id"] for r in given})
        self.assertEqual([r["id"] for r in after], ["b", "a", "d"])
        self.assertEqual(after[0]["factor"], 1.18)
        self.assertEqual(after[-1]["before"], after[-1]["after"])
        self.assertTrue(all(r["fixed"] for r in self.positions("行程消息")))
        self.assertEqual([r["id"] for r in self.positions("晚安")], ["x"])
        self.assertEqual(
            [h.document.id for h in self.e.search("diary", Query("看展"), H).hits],
            ["a", "b", "d"],
        )
        # A verified memory setting is not itself retrievable by the fact channels.
        self.assertFalse(self.e.search("contacts", Query("", inspect=True), H).hits)

    def test_expression_is_not_deviation_decay_and_expiry(self):
        self.assertFalse(attention.active(self.v))
        self.set()

        def future(days):
            at = T + timedelta(days=days)
            return attention.active(self.e.snapshot(Horizon(at, at)))

        self.assertAlmostEqual(future(1)[0].factor, 1 + 0.12 * (2 ** (-1 / 14)) + 0.03)
        self.assertAlmostEqual(future(14)[0].factor, 1 + 0.06 + 0.06 / 16384)
        self.assertFalse(future(28))
        off = Engine(self.e.store, self.e.scope, builtins().subset(("diary",)))
        self.assertFalse(attention.active(off.snapshot(H)))

    def test_preferences_replace_not_stack_and_can_be_removed(self):
        first = self.set()
        with self.assertRaisesRegex(Rejected, "stale_target"):
            self.set(token="overwrite")
        second = self.set(preference=-1, deviation=None, previous=first, token="revise")
        self.assertEqual(len(attention.active(self.v)), 1)
        self.assertEqual(attention.active(self.v)[0].factor, 0.88)
        run(
            self.e,
            {"action": "clear_attention", "id": second, "token": "undo"},
            expected=self.v.head,
            now=T,
        )
        self.assertEqual(attention.active(self.e.snapshot(H)), ())
        with self.assertRaisesRegex(Rejected, "missing_target"):
            attention.clear(
                self.e, id="a", expected=self.e.store.read().head, token="never", now=T
            )

    def test_conflict_correction_and_withdrawal(self):
        self.set()
        self.write(
            Change(
                "add", note=replace(message("no"), against=("b",), body="时间仍待定")
            )
        )
        self.assertFalse(attention.active(self.v))
        self.assertNotIn("b", [r["id"] for r in self.positions()])
        self.assertEqual(self.v.proofs["b"].belief, "conflict")
        self.write(Change("withdraw", "no"))
        self.assertEqual(attention.active(self.v)[0].target, "b")
        self.write(Change("correct", "b", message("new")))
        self.assertFalse(attention.active(self.v))
        self.write(Change("withdraw", "new"))
        self.assertFalse(attention.active(self.v))

    def test_bounds_and_owner_authority(self):
        for change in (
            {"preference": True},
            {"deviation": 1.2},
            {"days": 0},
            {"preference": 0, "deviation": None},
            {"target": "guess"},
            {"target": "d"},
            {"target": "unknown"},
        ):
            with self.subTest(change=change), self.assertRaises(Rejected):
                self.set(**change)
        self.set()
        other = Engine(self.e.store, self.e.scope, builtins().subset(("contacts",)))
        self.assertFalse(attention.active(other.snapshot(H)))
        request = {"action": "compare_attention", "phrase": "看展"}
        with self.assertRaisesRegex(Rejected, "fields"):
            run(self.e, request | {"inspect": True}, expected=self.v.head, now=T)
        with self.assertRaisesRegex(Rejected, "paused"):
            run(
                Engine(self.e.store, self.e.scope, builtins(), paused=True),
                request,
                expected=self.v.head,
                now=T,
            )
