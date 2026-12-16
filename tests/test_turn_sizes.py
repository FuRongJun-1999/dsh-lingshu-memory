"""Check separately metered metadata lookups against actual UTF-8 payloads."""

import inspect
import io
import random
import unittest
from dataclasses import replace
from unittest.mock import patch

from framework import turn_window as tw
from framework.memory_view import Scope

SCOPE = Scope("local", "owner")
BASE = tw.Prefix(SCOPE, "notes", 4, (1, 2, 3, 4))


def row(n, text, **kwargs):
    return tw.Turn(SCOPE, "notes", n, text, **kwargs)


class SizeTests(unittest.TestCase):
    def test_exact_measurement_is_not_a_body_read(self):
        entries = {1: row(1, "甲"), 2: row(2, "乙丙"), 3: row(3, "子"), 4: row(4, "丁")}
        sizes = {i: tw.TurnSize.measure(r) for i, r in entries.items()}
        self.assertEqual(sizes[2], tw.TurnSize(SCOPE, "notes", 2, 6, 2))
        calls = []

        def fetch(n):
            calls.append(n)
            return entries[n]

        budget = tw.WindowBudget(max_bytes=9)
        w = tw.select(BASE, fetch, budget, size_of=sizes.get)
        self.assertEqual(w.text, "甲\n子")
        self.assertEqual(calls, [1, 3])
        self.assertEqual(
            (w.reads, w.size_checks, w.skipped_by_size, w.oversized, w.deferred),
            (2, 4, 2, 0, 0),
        )
        r = tw.select(BASE, entries.get, budget)
        self.assertEqual((r.text, r.reads, r.oversized), (w.text, 4, 2))
        self.assertEqual((r.size_checks, r.skipped_by_size), (0, 0))

    def test_character_limit_and_exact_separator_fit(self):
        entries = {1: row(1, "🧭"), 2: row(2, "AB"), 3: row(3, "桥"), 4: row(4, "界")}

        def length(n):
            return tw.TurnSize.measure(entries[n])

        for budget in (
            tw.WindowBudget(max_chars=3),
            tw.WindowBudget(max_chars=3, max_bytes=8),
        ):
            got = tw.select(BASE, entries.get, budget, size_of=length)
            self.assertEqual((got.text, got.size_checks, got.reads), ("🧭\n桥", 3, 2))
        almost = tw.select(
            BASE, entries.get, tw.WindowBudget(max_bytes=6), size_of=length
        )
        self.assertEqual(almost.text, "🧭")
        self.assertEqual(almost.skipped_by_size, 3)

    def test_read_and_measurement_have_separate_limits(self):
        entries = {
            1: row(1, "too long"),
            2: row(2, "too long"),
            3: row(3, "x"),
            4: row(4, "y"),
        }

        def length(n):
            return tw.TurnSize.measure(entries[n])

        b = tw.WindowBudget(reads=1, size_checks=2, max_bytes=1)
        got = tw.select(BASE, entries.get, b, size_of=length)
        self.assertEqual(
            (got.text, got.reads, got.size_checks, got.deferred), ("x", 1, 2, 1)
        )
        plain = tw.select(BASE, entries.get, b)
        self.assertEqual(plain.text, "")
        self.assertEqual(
            tw.select(BASE, entries.get, replace(b, size_checks=0), size_of=self.fail),
            plain,
        )
        empty = tw.select(BASE, self.fail, replace(b, reads=0), size_of=self.fail)
        self.assertEqual(empty.size_checks, 0)
        self.assertEqual(empty.deferred, 4)

    def test_metadata_never_admits_oversized_or_wrongly_bound_text(self):
        tiny = tw.TurnSize(SCOPE, "notes", 1, 1, 1)
        big = tw.TurnSize(SCOPE, "notes", 1, 40, 40)
        p = replace(BASE, ranked=(1,))
        b = tw.WindowBudget(max_bytes=1)
        result = tw.select(p, lambda n: row(n, "🧭"), b, size_of=lambda _: tiny)
        self.assertEqual((result.text, result.oversized, result.reads), ("", 1, 1))
        missing = tw.select(p, lambda _: None, b, size_of=lambda _: tiny)
        self.assertEqual((missing.text, missing.unavailable), ("", 1))
        wrong = tw.select(p, lambda _: row(2, "x"), b, size_of=lambda _: tiny)
        self.assertEqual((wrong.text, wrong.unavailable), ("", 1))
        stale = tw.select(p, self.fail, b, size_of=lambda _: big)
        self.assertEqual(
            (stale.text, stale.skipped_by_size, stale.unavailable), ("", 1, 0)
        )
        for invalid in (
            None,
            True,
            replace(big, scope=Scope("different", "owner")),
            replace(big, thread="other"),
            replace(big, number=4),
        ):
            r = tw.select(p, lambda n: row(n, "x"), b, size_of=lambda _, x=invalid: x)
            self.assertEqual((r.text, r.reads, r.size_checks), ("x", 1, 1))

    def test_one_probe_checks_at_most_one_size_and_respects_the_cutoff(self):
        data = {
            1: row(1, "A", pending=True),
            2: row(2, "answer", continues=True),
            3: row(3, "B"),
            4: row(4, "C", pending=True),
        }
        lookups = []

        def lookup(n):
            lookups.append(n)
            return tw.TurnSize.measure(data[n])

        p = replace(BASE, ranked=(1, 3, 4, 2))
        got = tw.select(p, data.get, tw.WindowBudget(max_chars=7), size_of=lookup)
        self.assertEqual(lookups, [1, 3, 4, 2])
        self.assertEqual(
            (got.text, got.probes, got.reads, got.skipped_by_size, got.pending),
            ("A\nB\nC", 1, 3, 1, 2),
        )

    def test_reject_bad_shapes(self):
        for change in (
            {"number": True},
            {"nbytes": 2, "nchars": 3},
            {"nbytes": 5, "nchars": 1},
            {"nbytes": 0},
            {"nbytes": 65537},
            {"nchars": False},
            {"thread": ""},
        ):
            with self.assertRaises(ValueError):
                replace(tw.TurnSize.measure(row(1, "text")), **change)
        with self.assertRaises(ValueError):
            tw.WindowBudget(size_checks=True)
        with self.assertRaises(ValueError):
            tw.select(BASE, self.fail, size_of={})

    def test_same_material_with_correct_sizes_and_unconstrained_reads(self):
        rng = random.Random(1512)
        for _ in range(500):
            population = list(range(1, rng.randrange(2, 42)))
            rng.shuffle(population)
            prefix = tw.Prefix(
                SCOPE,
                "notes",
                len(population),
                tuple(population[:25]),
                tuple(population[:3]),
                tuple(rng.sample(population, min(3, len(population)))),
            )
            data = {
                n: row(
                    n,
                    rng.choice(["字", "🧭", "a", "界b"]) * rng.randint(1, 8),
                    pending=n % 2 == 0,
                    continues=n % 4 != 1,
                )
                for n in population
            }
            sizes = {n: tw.TurnSize.measure(r) for n, r in data.items()}
            b = tw.WindowBudget(
                slots=rng.randrange(15),
                probes=rng.randrange(4),
                max_bytes=rng.randrange(120),
                max_chars=rng.randrange(55),
                size_checks=rng.randrange(30),
            )
            a = tw.select(prefix, data.get, b)
            z = tw.select(prefix, data.get, b, size_of=sizes.get)
            self.assertEqual(
                (a.text, a.selected, a.added, a.pending),
                (z.text, z.selected, z.added, z.pending),
            )
            self.assertEqual(z.reads + z.skipped_by_size, a.reads)
            self.assertLessEqual(z.size_checks, b.size_checks)


class SizeMutationTests(unittest.TestCase):
    def test_boundaries_have_observable_consequences(self):
        source = inspect.getsource(tw.select)
        for probe, substitute in (
            ("size.nbytes + sep", "size.nbytes"),
            ("size.nchars + sep", "size.nchars"),
            ("checks >= budget.size_checks", "False"),
            ("size.thread != prefix.thread", "False"),
        ):
            with self.subTest(probe=probe):
                self.assertEqual(source.count(probe), 1)
                local = vars(tw).copy()
                # Test-only literal substitutions in a repository function.
                exec(  # noqa: S102
                    compile(source.replace(probe, substitute), tw.__file__, "exec"),
                    local,
                )
                with patch.object(tw, "select", local["select"]):
                    suite = unittest.defaultTestLoader.loadTestsFromTestCase(SizeTests)
                    run = unittest.TextTestRunner(stream=io.StringIO()).run(suite)
                self.assertFalse(run.errors, run.errors)
                self.assertTrue(run.failures, "mutant survived")
