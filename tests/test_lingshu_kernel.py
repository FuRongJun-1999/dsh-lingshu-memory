"""Independent owner-side acceptance cases. No copied algorithm output."""

import itertools
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from random import Random
from unittest.mock import patch

from framework.review_bundle import Budget, Node
from lingshu.adapters.journal import MemoryStore
from lingshu.demo import seed
from lingshu.kernel import (
    Change,
    Cost,
    Engine,
    Feeling,
    Horizon,
    Match,
    Note,
    Query,
    Registry,
    Rejected,
    Scope,
)
from lingshu.plugins.handover import handover
from lingshu.plugins.importance import Review
from lingshu.plugins.learning import learn
from lingshu.plugins.search import Shelf, builtins, hybrid

T = datetime(2026, 12, 15, 23, 0, tzinfo=timezone(timedelta(hours=8)))
D = timedelta(days=1)
SCOPE = Scope("garden", "a")
H = Horizon(T, T)


def fact(name, part="diary", kind="event", *, at=T, body="记录", **opts):
    return Note(
        name, part, kind, name, body, "交接", at, opts.pop("source", name), **opts
    )


def additions(*ns):
    return tuple(Change("add", note=n) for n in ns)


class Core(unittest.TestCase):
    def setUp(self):
        self.store = MemoryStore(SCOPE)
        self.engine = Engine(self.store, SCOPE, builtins())

    def write(self, *ops, at=T):
        return self.engine.submit(
            tuple(ops),
            expected=self.store.read().head,
            token=str(len(self.store.read().commits)),
            known=at,
        )

    def add(self, *ns):
        return self.write(*additions(*ns))

    def view(self):
        return self.engine.snapshot(H)

    def test_scope_and_time(self):
        with self.assertRaisesRegex(Rejected, "scope"):
            Engine(self.store, Scope("garden", "b"), builtins())
        with self.assertRaises(Rejected):
            Horizon(T.replace(tzinfo=None), T)
        with self.assertRaises(Rejected):
            fact("a", at=T.replace(tzinfo=None))
        with self.assertRaisesRegex(Rejected, "future_observation"):
            self.add(fact("e", at=T + D, origin="observed"))
        self.assertEqual(self.store.read().commits, ())

    def test_timeline_correction_then_policy_withdrawal(self):
        self.add(fact("a", body="三点"))
        v = self.view()
        self.write(Change("correct", "a", fact("b", body="四点")), at=T + D)
        self.assertEqual(self.view().ready, {"a"})
        self.assertEqual(self.engine.snapshot(Horizon(T, T + D)).ready, {"b"})
        self.write(Change("withdraw", "b"), at=T + 2 * D)
        today = self.engine.snapshot(Horizon(T, T + 2 * D))
        self.assertFalse(today.ready)
        self.assertEqual(set(today.editions), {"a"})
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.engine.in_view("diary", Query(""), v)
        self.write(Change("withdraw", "a"), at=T + 3 * D)
        self.assertFalse(self.view().history)

    def test_reschedule_does_not_release_duty_early(self):
        def promise(name, t):
            return fact(name, "contacts", "promise", at=t, role="duty", due=t + D)

        self.add(promise("a", T))
        self.write(Change("change", "a", promise("b", T + 2 * D)), at=T + D)
        with self.assertRaisesRegex(Rejected, "protected"):
            self.write(Change("archive", "a"), at=T + D)
        self.assertEqual(self.engine.snapshot(Horizon(T + D, T + D)).ready, {"a"})
        self.assertEqual(self.engine.snapshot(Horizon(T + 2 * D, T + D)).ready, {"b"})
        self.write(Change("close", "b"), at=T + 3 * D)
        self.assertFalse(self.engine.snapshot(Horizon(T + 3 * D, T + 3 * D)).ready)

    def test_objection_does_not_erase_a_proof(self):
        self.add(
            fact("a"),
            fact("b"),
            fact("c"),
            fact("d"),
            fact("e"),
            fact("g", "library", "claim", paths=(("a", "b"), ("c", "d"))),
        )
        self.add(fact("not_b", against=("b",)))
        v = self.view()
        self.assertEqual(v.proofs["b"].belief, "conflict")
        self.assertEqual(v.proofs["g"].belief, "supported")
        self.assertEqual(
            [r.state for r in v.proofs["g"].routes], ["challenged", "clear"]
        )
        self.assertIn("g", v.ready)
        self.write(Change("withdraw", "c"))
        self.assertNotIn("g", self.view().ready)
        self.assertEqual(self.view().proofs["g"].belief, "supported")
        self.write(Change("withdraw", "b"))
        self.assertEqual(self.view().proofs["g"].belief, "unknown")
        self.add(fact("not_g", against=("g",)))
        self.assertEqual(self.view().proofs["g"].belief, "refuted")

    def test_tentative_objections_and_corrections(self):
        self.add(
            fact("a"),
            fact("b"),
            fact("guess", origin="imagined", paths=(("b",),), against=("a",)),
            fact("h", "library", "hypothesis", paths=(("b",),), against=("a",)),
        )
        self.assertEqual(self.view().ready, {"a", "b"})
        self.add(fact("real", against=("a",)))
        with self.assertRaisesRegex(Rejected, "unconfirmed_revision"):
            self.write(Change("correct", "real", fact("x", origin="inferred")))
        self.assertEqual(self.view().proofs["a"].belief, "conflict")

    def test_removing_a_reader_cannot_dismiss_an_objection(self):
        self.add(fact("a"), fact("opp", "library", "claim", against=("a",)))
        off = Engine(self.store, SCOPE, builtins().subset(("diary",)))
        v = off.snapshot(H)
        self.assertEqual(v.proofs["a"].belief, "conflict")
        self.assertEqual(off.search("diary", Query(""), H).status, "unknown")
        self.assertEqual(
            off.search("diary", Query("", inspect=True), H).hits[0].use, "review"
        )
        self.assertEqual(off.search("library", Query(""), H).status, "unavailable")

    def test_unrooted_and_grounded_cycles(self):
        self.add(
            fact("a", paths=(("b",),)),
            fact("b", paths=(("a",),)),
            fact("r"),
            fact("c", paths=(("d",), ("r",))),
            fact("d", paths=(("c",),)),
            fact("e", paths=(("r",),), complete=False),
        )
        v = self.view()
        self.assertEqual(v.ready, {"r", "c", "d"})
        self.assertEqual(v.proofs["e"].use, "incomplete")
        self.assertEqual(v.lost(frozenset(["r"])), {"r", "c", "d"})

    def test_rows_removed_as_a_set(self):
        self.add(
            fact("a", cost=Cost(maintenance=0.4)),
            fact("b"),
            fact(
                "g",
                "library",
                "goal",
                paths=(("a",), ("b",)),
                cost=Cost(99, 20, 2, 0.8),
            ),
            fact("h", "library", "goal", paths=(("a", "b"),), role="duty"),
        )
        r = Review(self.view())
        self.assertEqual(r.segment(["a"]).impact.minutes, -0.4)
        self.assertEqual(r.segment(["b"]).impact.minutes, 0)
        both = r.segment(["a", "b"])
        self.assertEqual(both.impact.minutes, 14)
        self.assertEqual(both.impact.duties, ("h",))
        self.assertEqual(both.impact.unpriced, ("h",))

    def test_independent_fixed_point(self):
        rng = Random(1251)
        names = tuple("abcdefg")
        for _ in range(32):
            raw = {}
            for k in names:
                other = [x for x in names if x != k]
                paths = tuple(
                    dict.fromkeys(
                        tuple(sorted(rng.sample(other, rng.randint(1, 3))))
                        for _ in range(rng.randrange(4))
                    )
                )
                raw[k] = fact(k, paths=paths)

            def solve(drop, raw=raw):
                reached = set()
                for _ in names:
                    for k, r in raw.items():
                        if k not in drop and (
                            not r.paths or any(set(p) <= reached for p in r.paths)
                        ):
                            reached.add(k)
                return reached

            store = MemoryStore(SCOPE)
            e = Engine(store, SCOPE, builtins())
            e.submit(
                additions(*raw.values()),
                expected=store.read().head,
                token="write",
                known=T,
            )
            v = e.snapshot(H)
            self.assertEqual(v.ready, solve(set()))
            for bits in range(128):
                lost = frozenset(k for i, k in enumerate(names) if bits & (1 << i))
                self.assertEqual(v.lost(lost), v.ready - solve(lost))

    def test_reader_can_rank_not_supply_evidence(self):
        self.add(
            fact("ok"),
            fact("other", "contacts", "profile"),
            fact("g", origin="inferred"),
        )
        received = []

        def rank(query, docs, t):
            received.append(tuple(r.id for r in docs))
            return (Match("other", 9),)

        reader = replace(builtins().readers["diary"], scorer=rank)
        e = Engine(self.store, SCOPE, builtins().replace(reader))
        self.assertEqual(e.search("diary", Query(""), H).status, "invalid")
        self.assertEqual(received, [("ok",)])
        for results in (
            (Match("ok", 1), Match("ok", 2)),
            (Match("ok", float("nan")),),
            ["ok"],
        ):
            self.assertEqual(
                Engine(
                    self.store,
                    SCOPE,
                    Registry(
                        (
                            replace(
                                reader, scorer=lambda *args, results=results: results
                            ),
                        )
                    ),
                )
                .search("diary", Query(""), H)
                .status,
                "invalid",
            )
        with self.assertRaises(Rejected):
            Registry((replace(reader, api=True),))
        with self.assertRaises(Rejected):
            Registry((reader, reader))

    def test_change_during_ranking(self):
        self.add(fact("x"))

        def retract(*args):
            self.write(Change("withdraw", "x"))
            return (Match("x", 99),)

        e = Engine(
            self.store, SCOPE, Registry((Shelf("diary", "例", ("event",), retract),))
        )
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            e.search("diary", Query(""), H)

    def test_replacement_and_extension(self):
        self.add(fact("a"), fact("b"))
        d = replace(
            builtins().readers["diary"], scorer=hybrid(lambda phrase, docs: ("b", "a"))
        )
        e = Engine(self.store, SCOPE, Registry((d, Shelf("lab", "实验", ("run",)))))
        self.assertEqual(e.search("diary", Query(""), H).hits[0].document.id, "b")
        e.submit(
            additions(fact("x", "lab", "run")),
            expected=self.store.read().head,
            token="more",
            known=T,
        )
        got, _ = e.bundle((Node("new", "lab"),), Budget(1, 1, 0, 0), Query(""), H)
        self.assertEqual(got[0].items[0].document.id, "x")

    def test_no_io_zero_budget_and_pause(self):
        with patch.object(self.store, "read", side_effect=AssertionError):
            self.assertEqual(
                self.engine.search("diary", Query("", 0), H).status, "budget"
            )
            self.assertEqual(
                self.engine.bundle(handover(), Budget(0, 2, 1, 2), Query(""), H)[0][
                    0
                ].reads,
                0,
            )
            with self.assertRaises(ValueError):
                self.engine.bundle(handover(), Budget(3, 3, 0, 1), Query(""), H)
            e = Engine(self.store, SCOPE, builtins(), paused=True)
            self.assertEqual(e.search("diary", Query(""), H).status, "paused")
            with self.assertRaises(Rejected):
                e.submit((), expected="", token="x", known=T)

    def test_handover_and_singletons(self):
        seed(self.engine, T.date())
        for allowance, expected in enumerate(
            ("blocked", "blocked", "partial", "found")
        ):
            parts, r = self.engine.bundle(
                handover(), Budget(allowance, 4, 1, 2), Query("周报交接"), H
            )
            self.assertEqual(
                (parts[0].state, parts[0].reads, len(r)),
                (expected, allowance, allowance),
            )
        no_people = Engine(self.store, SCOPE, builtins().subset(("diary", "library")))
        for signed, state in ((True, "blocked"), (False, "partial")):
            p, _ = no_people.bundle(
                handover(signed=signed), Budget(3, 3, 0, 2), Query("周报交接"), H
            )
            self.assertEqual(p[0].state, state)
        for k in ("diary", "library", "contacts"):
            one = Engine(self.store, SCOPE, builtins().subset((k,)))
            independent = {
                "diary": "对方已读回周报",
                "library": "周报交接的核对方法",
                "contacts": "小满负责复核周报",
            }[k]
            q = Query(independent, 1)
            self.assertEqual(one.search(k, q, H).hits, self.engine.search(k, q, H).hits)
            self.assertTrue(one.search(k, q, H).hits)

    def test_archive_is_not_erasure(self):
        self.add(fact("b", body="茶"), fact("a", paths=(("b",),)))
        self.write(Change("archive", "b"))
        self.assertIn("a", self.view().ready)
        self.assertEqual(self.engine.search("diary", Query("茶"), H).status, "unknown")
        self.assertEqual(
            self.engine.search(
                "diary", Query("茶", inspect=True, history=True), H
            ).status,
            "found",
        )
        self.write(Change("restore", "b"))
        self.assertEqual(
            self.engine.search("diary", Query("茶", max_bytes=2), H).status, "budget"
        )
        self.assertEqual(
            self.engine.search("diary", Query("茶", max_bytes=3), H).bytes_used, 3
        )

    def test_demo_and_missing_deviation(self):
        seed(self.engine, T.date())
        r = Review(self.view())
        self.assertEqual(r.scores["club"].shared, 17)
        self.assertAlmostEqual(r.scores["club"].low, 8.868421)
        self.assertEqual(r.scores["home"].low, 0)
        self.assertEqual(r.scores["sky"].high, 97)
        self.assertIn("home-check", r.segment(["home"]).impact.duties)
        self.assertEqual(r.day(T.date()).peak, (97, 97))
        self.add(
            fact("x", "diary", "message", body="我到家了。", feeling=Feeling(None, 1))
        )
        self.assertEqual(Review(self.view()).segment(["x"]).peak, (0, 30))
        with self.assertRaises(Rejected):
            Feeling.predicted(forecast_at=T, seen_at=T, expected=1, observed=1)

    def test_verified_skill_cannot_outlive_check(self):
        seed(self.engine, T.date())
        v = self.view()
        skill = learn(v)[0]
        self.assertEqual(skill.conditions, ("能够读回", "内容一致"))
        self.assertEqual((skill.transfer_hits, skill.failures), (1, ("test-8",)))
        inputs = dict.fromkeys(skill.conditions, True)

        def inspect(values, version="v1"):
            return skill.inspect(
                values, version=version, view=v, engine=self.engine, now=T
            )[0]

        self.assertEqual(inspect(inputs), "conditions_met")
        self.assertEqual(
            skill.inspect(inputs, version="v1", view=v, engine=self.engine, now=T + D)[
                0
            ],
            "review",
        )
        self.assertEqual(inspect(inputs, "v2"), "review")
        self.assertEqual(inspect({}), "unknown")
        self.assertEqual(inspect({"内容一致": False}), "missing")
        self.write(Change("withdraw", "test-6"))
        self.assertEqual(learn(self.view())[0].status, "need_check")
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            inspect(inputs)

    def test_trial_lineage_cannot_switch_splits(self):
        seed(self.engine, T.date())
        old = self.view().live["test-4"]
        for x in (
            replace(old, id="x", trial=replace(old.trial, split="check")),
            replace(old, id="x", source="new"),
        ):
            with self.assertRaisesRegex(Rejected, "trial_lineage"):
                self.write(Change("correct", old.id, x))
        self.add(replace(old, id="ts", source="other", paths=(("rule",),)))
        self.assertEqual(learn(self.view())[0].status, "same_source")

    def test_cannot_release_challenge_through_incomplete_correction(self):
        self.add(fact("claim"), fact("opp", against=("claim",)))
        for n in (
            fact("replacement", against=("claim",), complete=False),
            fact("replacement", against=()),
            fact("replacement", against=("claim",), paths=(("claim",),)),
        ):
            with self.assertRaisesRegex(Rejected, "unconfirmed_revision"):
                self.write(Change("correct", "opp", n))
        self.assertNotIn("claim", self.view().ready)
        self.write(Change("withdraw", "opp"))
        self.assertIn("claim", self.view().ready)

    def test_close_only_the_current_obligation(self):
        def promise(k, t):
            return fact(k, "contacts", "promise", at=t, role="duty", due=t + D)

        self.add(promise("a", T))
        self.write(Change("change", "a", promise("b", T + 2 * D)), at=T + D)
        self.write(Change("change", "b", promise("c", T + 4 * D)), at=T + D)
        with self.assertRaisesRegex(Rejected, "not_active"):
            self.write(Change("close", "b"), at=T + D)
        self.write(Change("close", "a"), at=T + D)
        for days in (1, 2, 4):
            v = self.engine.snapshot(Horizon(T + days * D, T + days * D))
            self.assertFalse(v.ready)
        self.assertEqual(self.view().ready, {"a"})
        with self.assertRaisesRegex(Rejected, "stale_target"):
            self.write(Change("change", "c", promise("d", T + 5 * D)), at=T + 5 * D)

    def test_target_definition_is_held_constant_when_pricing_a_day(self):
        notice = fact("notice", cost=Cost(maintenance=0.4))
        goal = fact(
            "g", "library", "goal", paths=(("notice",),), cost=Cost(1, 20, 2, 0.8)
        )
        self.add(notice, goal)
        self.assertAlmostEqual(Review(self.view()).day(T.date()).impact.minutes, 14)
        self.write(
            Change("add", note=fact("office", at=T + D)),
            Change(
                "correct", "g", replace(goal, id="g2", paths=(("notice",), ("office",)))
            ),
            at=T + D,
        )
        r = Review(self.engine.snapshot(Horizon(T + D, T + D)))
        impact = r.day(T.date()).impact
        self.assertAlmostEqual(impact.minutes, -0.4)
        self.assertEqual(impact.goal_cards, ("g2",))
        self.assertNotIn("g2", impact.lost)
        self.assertEqual(r.event("交接").impact.minutes, 14)

    def test_transfer_failure_and_dispute_do_not_rewrite_the_original_method(self):
        seed(self.engine, T.date())
        self.add(fact("challenge", against=("test-8",)))
        skill = learn(self.view())[0]
        self.assertEqual(skill.status, "candidate")
        self.assertEqual(skill.transfer_unverified, ("test-8",))
        self.assertEqual((skill.transfer_hits, skill.failures), (1, ()))
        self.assertEqual(skill.conditions, ("能够读回", "内容一致"))
        self.add(fact("block", against=("test-5",)))
        self.assertEqual(learn(self.view())[0].status, "disputed")

    def test_withdrawn_train_source_cannot_return_as_holdout(self):
        seed(self.engine, T.date())
        n = self.view().live["test-3"]
        self.write(Change("withdraw", n.id))
        copy = replace(n, id="extra", trial=replace(n.trial, split="check"))
        with self.assertRaisesRegex(Rejected, "trial_lineage"):
            self.add(copy)
        with self.assertRaisesRegex(Rejected, "trial_lineage"):
            self.add(
                replace(copy, source="fresh"), replace(n, id="added", source="fresh")
            )

    def test_handover_checks_type_and_exact_event_before_ranking(self):
        seed(self.engine, T.date())
        self.write(Change("close", "owner"))
        self.add(
            replace(fact("preference", "contacts", "preference"), event="周报交接"),
            replace(
                fact("elsewhere", "contacts", "promise", role="duty"),
                event="周报交接会",
            ),
            replace(fact("run2"), event="周报交接", origin="stated"),
        )
        plan = handover(signed=True)
        parts, _ = self.engine.bundle(plan, Budget(3, 4, 1, 2), Query("周报交接"), H)
        self.assertEqual(parts[0].state, "blocked")
        self.assertEqual(parts[2].items[0].document.kind, "method")
        self.assertNotEqual(parts[3].items[0].document.id, "run2")
        self.assertEqual(parts[4].state, "unknown")
        for phrase in ("周报", ""):
            parts, _ = self.engine.bundle(plan, Budget(3, 4, 1, 2), Query(phrase), H)
            self.assertEqual(parts[0].state, "blocked")

    def test_handover_checks_support_before_offering_candidates_to_a_reader(self):
        self.add(
            replace(fact("other"), event="另一次交接"),
            fact("old"),
            fact("method", "library", "method"),
            fact("via", paths=(("other",), ("old",))),
            fact("out", origin="observed", paths=(("via",),)),
        )
        self.write(Change("archive", "old"))
        observed = []

        def inspect(phrase, candidates, now):
            observed.extend(d.id for d in candidates)
            return tuple(Match(d.id, 1) for d in candidates)

        reader = replace(builtins().readers["diary"], scorer=inspect)
        e = Engine(self.store, SCOPE, builtins().replace(reader))
        parts, _ = e.bundle(handover(), Budget(3, 4, 1, 2), Query("交接"), H)
        self.assertEqual(observed, [])
        self.assertEqual(parts[0].state, "blocked")
        self.write(Change("restore", "old"))
        parts, _ = e.bundle(handover(), Budget(3, 4, 1, 2), Query("交接"), H)
        self.assertEqual(observed, ["out"])
        self.assertEqual(parts[3].items[0].document.id, "out")

    def test_malformed_change_has_stable_rejection(self):
        with self.assertRaisesRegex(Rejected, "changes"):
            self.write(None)

    def test_suggestion_minimizes_worst_case_remaining_over_all_menus(self):
        from itertools import combinations, product

        from lingshu.plugins.learning import _probe

        fields = ("x", "y", "z")
        menus = [m for n in range(1, 4) for m in combinations(fields, n)]
        count = 0
        for subset in range(1, 1 << len(menus)):
            possible = [rule for i, rule in enumerate(menus) if subset & (1 << i)]
            if len(possible) < 2:
                continue
            guess = _probe(fields, possible)
            worst = []
            for pattern in product((False, True), repeat=3):
                row = tuple(zip(fields, pattern, strict=True))
                n = sum(all(dict(row)[k] for k in rule) for rule in possible)
                worst.append(max(n, len(possible) - n))
                if row == guess.conditions:
                    self.assertEqual(
                        (guess.predict_success, guess.predict_failure),
                        (n, len(possible) - n),
                    )
            self.assertEqual(
                max(guess.predict_success, guess.predict_failure), min(worst)
            )
            self.assertGreater(min(guess.predict_success, guess.predict_failure), 0)
            count += 1
        self.assertEqual(count, 120)

    def test_same_inputs_opposite_outcomes_cannot_become_a_rule(self):
        seed(self.engine, T.date())
        n = self.view().live["shelf-1"]
        self.add(
            replace(
                n,
                id="negative",
                source="different",
                trial=replace(n.trial, passed=True),
            )
        )
        skill = next(s for s in learn(self.view()) if s.name == "资料归档")
        self.assertEqual(skill.status, "counterexample")
        self.assertEqual(skill.split_results, ("shelf-1", "negative"))
        self.assertIsNone(skill.probe)
        self.assertIsNone(skill.reduction_bits)

    def test_plugin_uses_display_labels_without_changing_semantic_types(self):
        for kind_labels in ((("absent", "标签"),), (("run", "1"), ("run", "2"))):
            with self.assertRaisesRegex(Rejected, "plugin_labels"):
                Registry((Shelf("lab", "试验场", ("run",), kind_labels=kind_labels),))
        with self.assertRaisesRegex(Rejected, "plugin"):
            Registry((object(),))

    def test_overlap_matches_a_full_scan_and_latest_tie(self):
        from lingshu.plugins.importance import Deviation

        scorer = Deviation()
        generator = Random(81212)
        history = []
        for i in range(1113):
            body = generator.choice(
                (
                    "好",
                    "我到家了。",
                    "去 看 看",
                    "书店读书会",
                    "".join(
                        generator.choices(
                            "那天下着雨为你写诗？天晴了！", k=generator.randrange(1, 52)
                        )
                    ),
                )
            )
            s = "".join(c for c in body if not c.isspace())
            pairs = {a + b for a, b in itertools.pairwise(s)} or {s}
            best, latest = max(
                ((len(pairs & old), j) for j, old in enumerate(history)),
                default=(0, None),
            )
            score = scorer.next(str(i), body, Feeling())
            self.assertEqual((score.shared, score.total), (best, len(pairs)))
            self.assertEqual(score.previous, str(latest) if best else None)
            self.assertEqual(score.cold, not i)
            self.assertAlmostEqual(score.novelty, 1 - best / len(pairs))
            history.append(pairs)

    def test_rare_grains_and_dense_carries_across_three_blocks(self):
        from lingshu.plugins.importance import Deviation

        score = Deviation()
        body = "".join(chr(0x4E00 + n) for n in range(257))
        score.next("first", body, Feeling())
        for n in range(2048):
            score.next(str(n), "甲乙", Feeling())
        result = score.next("later", body, Feeling(0.2))
        self.assertEqual((result.shared, result.previous), (256, "first"))
        self.assertEqual((result.low, result.high), (6, 6))
        self.assertEqual(score.next("tie", "甲乙", Feeling()).previous, "2047")
