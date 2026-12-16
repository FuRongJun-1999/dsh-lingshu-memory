"""Behavioral and accounting checks for bounded next-turn reads."""

import random
import unittest
from dataclasses import replace

from framework import turn_window as tw
from framework.memory_view import Scope

SCOPE = Scope("book", "reader")
OTHER = Scope("book", "guest")
BASE = tw.Prefix(SCOPE, "one", 10, (5, 1, 8, 3, 9, 7), (1, 5, 8), (8, 1, 3))


def turn(number, text=None, **kwargs):
    return tw.Turn(SCOPE, "one", number, text or str(number), **kwargs)


def reader(n):
    return turn(n, pending=n in (5, 8, 6), continues=n not in (1, 5, 8))


class TurnTests(unittest.TestCase):
    def test_two_questions_can_both_need_the_next_turn(self):
        result = tw.select(BASE, reader)
        self.assertTrue(result.short)
        self.assertEqual(result.selected, (5, 1, 8, 6, 9))
        self.assertEqual(result.text, "1\n5\n6\n8\n9")
        self.assertEqual(result.added, (6, 9))
        self.assertEqual(
            (result.reads, result.probes, result.pending, result.deferred), (5, 2, 0, 2)
        )
        self.assertNotIn(7, result.selected)

    def test_disagreement_keeps_reading_without_recharging_an_added_turn(self):
        asks = []

        def get(n):
            asks.append(n)
            return reader(n)

        p = replace(BASE, first=(1, 3, 7))
        result = tw.select(p, get)
        self.assertFalse(result.short)
        self.assertEqual(result.selected, (5, 1, 8, 6, 9, 3, 7))
        self.assertEqual(asks, list(result.selected))
        self.assertEqual(result.reads, len(asks))
        self.assertEqual(result.deferred, 0)

    def test_agreement_outside_material_does_not_shorten(self):
        p = replace(BASE, first=(3, 7, 1), second=(3, 7, 1))
        self.assertEqual(tw.select(p, turn).selected, p.ranked)
        p = replace(BASE, first=(1, 7, 3, 8))
        self.assertFalse(tw.select(p, turn).short)
        self.assertEqual(tw.select(BASE, turn).selected, BASE.ranked[:3])

    def test_unauthorized_or_misbound_body_stays_out_even_on_probe(self):
        for bad in (
            None,
            replace(reader(6), thread="other"),
            replace(reader(6), scope=OTHER),
            reader(7),
            "plain text",
        ):
            res = tw.select(BASE, lambda n, bad=bad: bad if n == 6 else reader(n))
            self.assertEqual(res.text, "1\n5\n8\n9")
            self.assertEqual((res.unavailable, res.pending, res.reads), (1, 1, 5))

    def test_no_following_unrelated_turn_or_future_read(self):
        seen = []

        def read(n):
            seen.append(n)
            return turn(n, pending=n != 1)

        p = replace(BASE, cutoff=8, ranked=(5, 1, 8, 3))
        result = tw.select(p, read)
        self.assertEqual(seen, [5, 1, 8, 6])
        self.assertEqual(result.selected, (5, 1, 8))
        self.assertEqual((result.pending, result.unrelated, result.probes), (2, 1, 1))

    def test_declared_bounds_and_zero_work_do_not_touch_the_reader(self):
        for change in ({"slots": 0}, {"reads": 0}, {"max_bytes": 0}, {"max_chars": 0}):
            self.assertEqual(
                tw.select(BASE, self.fail, tw.WindowBudget(**change)).reads, 0
            )
        empty = tw.Prefix(SCOPE, "one", 0, ())
        self.assertEqual(tw.select(empty, self.fail).selected, ())
        for bad in (
            {"cutoff": True},
            {"first": (11,)},
            {"ranked": [1]},
            {"ranked": (1, 1)},
            {"second": (0,)},
            {"first": (True,)},
            {"thread": ""},
        ):
            with self.assertRaises(ValueError):
                replace(BASE, **bad)
        for bad in (
            {"probes": 4},
            {"slots": 0.5},
            {"reads": False},
            {"max_bytes": -1},
            {"max_chars": 2**32},
        ):
            with self.assertRaises(ValueError):
                tw.WindowBudget(**bad)

    def test_separate_slot_read_and_probe_budgets(self):
        for kw, selected, probes in (
            ({"probes": 0}, (5, 1, 8), 0),
            ({"reads": 2}, (5, 1), 0),
            ({"slots": 2}, (5, 1), 0),
            ({"probes": 1}, (5, 1, 8, 6), 1),
            ({"reads": 4}, (5, 1, 8, 6), 1),
            ({"slots": 4}, (5, 1, 8, 6), 1),
        ):
            r = tw.select(BASE, reader, tw.WindowBudget(**kw))
            self.assertEqual((r.selected, r.probes), (selected, probes))

    def test_count_separators_and_never_cut_a_negation(self):
        p = replace(BASE, ranked=(1, 2, 3))
        for kw in ({"max_bytes": 10}, {"max_chars": 4}):

            def get(n):
                return turn(n, ("甲", "并非", "乙")[n - 1])

            w = tw.select(p, get, tw.WindowBudget(**kw))
            self.assertEqual(w.text, "甲\n并非")
            self.assertEqual(w.reads, 2)
            w = tw.select(p, get, tw.WindowBudget(max_bytes=9))
            self.assertEqual(w.text, "甲\n乙")
            self.assertEqual((w.oversized, w.reads), (1, 3))

    def test_failed_probe_counted_once_when_also_ranked(self):
        p = replace(BASE, ranked=(5, 1, 3, 6, 7), first=())
        w = tw.select(
            p,
            lambda n: turn(n, "很大" * 20) if n == 6 else reader(n),
            tw.WindowBudget(max_bytes=10),
        )
        self.assertEqual(w.unrelated, 1)
        self.assertEqual(w.oversized, 1)
        self.assertEqual(w.selected, (5, 1, 3, 7))
        self.assertEqual(w.reads, 5)
        w = tw.select(
            p,
            lambda n: turn(n, "很大" * 20, continues=True) if n == 6 else reader(n),
            tw.WindowBudget(max_bytes=10),
        )
        self.assertEqual(w.oversized, 1)
        self.assertEqual(w.reads, 5)

    def test_randomized_limits_rechecked_from_raw_access_log(self):
        rng = random.Random(917)
        for _ in range(400):
            ids = list(range(1, rng.randint(2, 35)))
            rng.shuffle(ids)
            p = tw.Prefix(
                SCOPE,
                "one",
                len(ids),
                tuple(ids),
                tuple(ids[:3]),
                tuple(rng.sample(ids, min(3, len(ids)))),
            )
            b = tw.WindowBudget(
                rng.randrange(12),
                rng.randrange(80),
                rng.randrange(40),
                rng.randrange(14),
                rng.randrange(4),
            )
            fetched = {}

            def get(n, ids=ids, fetched=fetched):
                self.assertIn(n, ids)
                self.assertNotIn(n, fetched)
                row = turn(
                    n,
                    rng.choice(["中", "A", "𠮷", "🪴"]) * rng.randint(1, 5),
                    pending=n % 3 != 0,
                    continues=n % 4 != 0,
                )
                fetched[n] = None if rng.randrange(6) == 1 else row
                return fetched[n]

            w = tw.select(p, get, b)
            self.assertEqual(w.reads, len(fetched))
            self.assertLessEqual(w.reads, b.reads)
            self.assertEqual(w.deferred, len(set(ids) - fetched.keys()))
            self.assertLessEqual(w.probes, b.probes)
            self.assertEqual(len(set(w.selected)), len(w.selected))
            self.assertEqual(
                w.text, "\n".join(fetched[n].text for n in sorted(w.selected))
            )
            self.assertLessEqual(len(w.text.encode()), b.max_bytes)
            self.assertLessEqual(len(w.text), b.max_chars)
            self.assertLessEqual(len(w.selected), b.slots)
            for n in w.added:
                self.assertIn(n - 1, w.selected[:3])
                self.assertTrue(fetched[n - 1].pending and fetched[n].continues)
