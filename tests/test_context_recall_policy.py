"""Behavioral tests for a bounded, host-authorized preview."""

import unittest
from dataclasses import replace
from datetime import date, timedelta
from itertools import permutations

from framework.context_recall_policy import (
    Confirmation,
    Cue,
    EpisodeRange,
    Permission,
    Policy,
    inspect,
    preview,
    salience,
)
from framework.memory_view import Horizon, Record, Scope

S = Scope("demo", "owner")
TODAY = date(2026, 12, 14)
DAY = timedelta(days=1)
H = Horizon(S, TODAY, TODAY)
Q = ("雨天",)


def episode(key, value, age=0, tags=Q, **options):
    at = TODAY - age * DAY
    row = Record(key, S, key, key, "回忆", value, at, at, kind="episode")
    return Cue(row, tags, **options)


def permit(*cues):
    return Permission(True, frozenset(cues))


_DEFAULT = Policy()


def say(*cues, topics=Q, policy=_DEFAULT, permission=None):
    return preview(cues, H, topics, policy, permission=permission or permit(*cues))


A = episode("a", "甲", links=("b",))
B = episode("b", "乙", tags=("交付",), links=("c",))
C = episode("c", "丙", tags=("回执",), links=("a",))


class AttentionTests(unittest.TestCase):
    def test_fixed_half_life_keeps_boundary_only(self):
        for days, active, score in [
            (0, True, 1),
            (14, True, 0.5),
            (28, True, 0.25),
            (42, False, 0.125),
        ]:
            cue = episode("a", "甲", age=days, rebuild_minutes=3000)
            scorecard = salience(cue, H, Policy(mode="fixed"))
            self.assertEqual((scorecard.active, scorecard.score), (active, score))
        old = episode("a", "甲", age=29)
        self.assertEqual(inspect((old,), H, Q).trace[0].reason, "faded")
        self.assertEqual(say(old, policy=Policy(mode="none")), "甲")
        self.assertEqual(say(old), "")

    def test_independent_confirmation_and_reconstruction_cost(self):
        cue = episode("source", "甲", age=70)
        revised = replace(
            cue,
            confirmations=tuple(
                Confirmation(k, TODAY - DAY * n)
                for k, n in (
                    ("source", 50),
                    ("proof", 20),
                    ("ＰＲＯＯＦ", 1),
                    ("later", -1),
                )
            ),
        )
        card = salience(revised, H, Policy())
        self.assertEqual(
            (card.age_days, card.half_life, card.confirmations), (20, 21, 1)
        )
        past = Horizon(S, TODAY, TODAY - 21 * DAY)
        self.assertEqual(salience(revised, past, Policy()).confirmations, 0)
        self.assertEqual(salience(revised, H, Policy(mode="fixed")).age_days, 70)
        costly = replace(cue, rebuild_minutes=1890)
        self.assertEqual(salience(costly, H, Policy()).half_life, 56)
        self.assertEqual((say(cue), say(revised), say(costly)), ("", "甲", "甲"))

    def test_protected_is_not_immortal(self):
        critical = episode("k", "必要", age=200, critical=True)
        self.assertEqual(say(critical, A, policy=Policy(slots=1)), "必要")
        for flags in (
            {"withdrawn": True},
            {"until": TODAY},
            {"origin": "retold"},
            {"learned": TODAY + DAY},
        ):
            self.assertEqual(
                say(replace(critical, record=replace(critical.record, **flags))), ""
            )
        p = replace(
            critical, critical=False, record=replace(critical.record, kind="promise")
        )
        closed = Cue(
            replace(p.record, key="d", effective=TODAY, action="close", replaces="k"), Q
        )
        self.assertEqual(say(p), "必要")
        self.assertEqual(say(p, closed, permission=permit(p)), "")

    def test_policy_inputs(self):
        for args in (
            {"slots": True},
            {"slots": -1},
            {"slots": 13},
            {"max_bytes": 65537},
            {"hops": 3},
            {"hops": 1.0},
            {"mode": "forever"},
        ):
            with self.assertRaises(ValueError):
                Policy(**args)
        for changes in (
            {"tags": ["雨天"]},
            {"critical": 1},
            {"rebuild_minutes": float("nan")},
            {"links": ("b", "b")},
            {"parent": "咖啡"},
            {"confirmations": (None,)},
        ):
            with self.assertRaises(ValueError):
                replace(A, **changes)
        with self.assertRaises(ValueError):
            Permission(enabled=1)
        with self.assertRaises(ValueError):
            salience(A, replace(H, known_by=TODAY - DAY), Policy())


class RouteTests(unittest.TestCase):
    def test_zero_budget_or_silence_consumes_no_items(self):
        def forbidden():
            raise AssertionError("must not touch the stream")
            yield

        self.assertEqual(preview(forbidden(), H, Q), "")
        self.assertEqual(inspect(forbidden(), H, ()).status, "unknown")
        for p in (Policy(slots=0), Policy(max_bytes=0)):
            self.assertEqual(inspect(forbidden(), H, Q, p).status, "budget")
            self.assertEqual(preview(forbidden(), H, Q, p, permission=permit(A)), "")

    def test_bounded_cycles_order_and_shortest_paths(self):
        for cues in permutations((A, B, C)):
            self.assertEqual(
                [say(*cues, policy=Policy(hops=n)) for n in (0, 1, 2)],
                ["甲", "甲\n乙", "甲\n乙\n丙"],
            )
            result = inspect(cues, H, Q)
            self.assertEqual(
                [t.path for t in result.trace], [("a",), ("a", "b"), ("a", "b", "c")]
            )
            self.assertEqual(result.used_bytes, 11)
            both = inspect(cues, H, ("雨天", "回执"))
            self.assertEqual([t.path for t in both.trace], [("a",), ("c",), ("a", "b")])
            self.assertEqual(say(*cues, topics=("雨天", "回执")), "甲\n丙\n乙")

    def test_no_unapproved_shortcut_through_private_notes(self):
        self.assertEqual(say(A, B, C, permission=permit(A, C)), "甲")
        self.assertEqual(say(A, B, C, permission=permit(B, C)), "")
        self.assertEqual(
            say(A, B, C, permission=permit(A, C), topics=("回执",)), "丙\n甲"
        )
        self.assertEqual(say(A, B, C, permission=Permission(True)), "")
        self.assertEqual(
            say(A, B, C, permission=Permission(False, frozenset((A, B, C)))), ""
        )

    def test_authorization_attaches_to_revision_and_edges(self):
        for replacement in (
            replace(A, links=("c",)),
            replace(A, record=replace(A.record, value="新内容")),
            replace(A, tags=("雨天", "夜间")),
        ):
            self.assertEqual(say(replacement, B, C, permission=permit(A, B, C)), "")
        corrected = Cue(
            replace(A.record, key="z", action="correct", replaces="a", value="更正"), Q
        )
        self.assertEqual(say(A, corrected, permission=permit(A)), "")

    def test_cannot_hop_through_unavailable_sources(self):
        old = episode("b", "旧", age=35, tags=(), links=("c",))
        for mid in (
            old,
            replace(B, muted=Q),
            replace(B, record=replace(B.record, withdrawn=True)),
            replace(B, record=replace(B.record, scope=Scope("demo", "other"))),
            replace(B, record=replace(B.record, scope=Scope("other", "owner"))),
            replace(B, record=replace(B.record, learned=TODAY + DAY)),
        ):
            with self.subTest(mid=mid):
                self.assertEqual(say(A, mid, C), "甲")
        self.assertEqual(say(A, replace(B, muted=Q), C, topics=("雨天", "交付")), "甲")

    def test_personal_signals_are_not_volunteered(self):
        for kind, until in [("self", None), ("emotion", TODAY + DAY)]:
            cue = replace(A, record=replace(A.record, kind=kind, until=until))
            self.assertEqual(inspect((cue,), H, Q).selected, ("a",))
            self.assertEqual(say(cue, B, C), "")

    def test_category_exceptions_and_unrelated_tags(self):
        coffee = Record(
            "f", S, "f", "咖啡", "甜度", "无糖", TODAY, TODAY, excludes=("拿铁",)
        )
        latte = replace(
            coffee,
            key="l",
            entity="拿铁",
            value="加糖",
            effective=TODAY - DAY,
            excludes=(),
        )
        a, b = Cue(coffee, ("咖啡",)), Cue(latte, ("拿铁", "咖啡"), parent="咖啡")
        self.assertEqual(say(a, b, topics=("咖啡",)), "")
        self.assertEqual(say(a, b, topics=("拿铁",)), "")
        self.assertEqual(say(b, topics=("拿铁",)), "加糖")
        self.assertEqual(say(replace(A, links=("l",)), b), "甲")

    def test_process_boundary_uses_event_date_not_refresh_or_confirmation(self):
        mode = Policy(episodes=EpisodeRange("since", TODAY - DAY))
        old = episode(
            "old", "旧方法", 90, confirmations=(Confirmation("refresh", TODAY),)
        )
        still_open = replace(old, record=replace(old.record, kind="promise"))
        exact = episode("new", "新方法", 1)
        self.assertEqual(say(old, exact, policy=mode), "新方法")
        self.assertEqual(say(still_open, exact, policy=mode), "旧方法\n新方法")
        late = replace(old, record=replace(old.record, learned=TODAY))
        self.assertEqual(say(late, policy=mode), "")
        self.assertEqual(
            say(
                A,
                replace(B, record=replace(B.record, effective=TODAY - 2 * DAY)),
                C,
                policy=mode,
            ),
            "甲",
        )

    def test_archive_is_owner_only_and_still_uses_current_judgments(self):
        history = Policy(
            episodes=EpisodeRange("archive", TODAY - 60 * DAY, TODAY - 30 * DAY)
        )
        a, b, c = (episode(k, k, age) for k, age in (("a", 30), ("b", 60), ("c", 61)))
        recent = episode("recent", "最近")
        self.assertEqual(inspect((a, b, c, recent), H, Q, history).selected, ("a", "b"))
        self.assertEqual(say(a, b, c, recent, policy=history), "")
        updated = Cue(
            replace(
                a.record,
                key="new",
                effective=TODAY,
                learned=TODAY,
                action="correct",
                replaces="a",
                value="新",
            ),
            Q,
        )
        self.assertEqual(inspect((a, updated), H, Q, history).selected, ())
        self.assertEqual(
            inspect(
                (replace(a, record=replace(a.record, withdrawn=True)),), H, Q, history
            ).selected,
            (),
        )
        self.assertEqual(
            inspect((a, b), H, Q, replace(history, slots=1)).selected, ("a",)
        )

    def test_invalid_periods_are_rejected(self):
        for mode, start, end in (
            ("archive", TODAY, None),
            ("archive", TODAY, TODAY - DAY),
            ("since", TODAY, TODAY),
            ("auto", TODAY, None),
            ("since", None, None),
        ):
            with self.assertRaisesRegex(ValueError, "INVALID_PERIOD"):
                EpisodeRange(mode, start, end)
        with self.assertRaisesRegex(ValueError, "INVALID_PERIOD"):
            Policy(episodes={})

    def test_utf8_exact_fit_and_duplicates(self):
        two = episode("b", "🌧", tags=())
        many = A, two, episode("d", "甲")
        for limit, text in ((2, ""), (3, "甲"), (7, "甲"), (8, "甲\n🌧")):
            with self.subTest(limit=limit):
                self.assertEqual(say(*many, policy=Policy(max_bytes=limit)), text)
        result = inspect(many, H, Q)
        self.assertEqual(result.used_bytes, 8)
        self.assertIn("repeat", [t.reason for t in result.trace])

    def test_protected_overflow_has_no_partial_output(self):
        needed = episode("p", "不能截断", critical=True)
        required = replace(A, critical=True)
        for p in (Policy(max_bytes=3), Policy(slots=1)):
            self.assertEqual(
                inspect((needed, required), H, Q, p).status, "insufficient"
            )
            self.assertEqual(say(needed, required, policy=p), "")
        self.assertEqual(say(needed, A, policy=Policy(max_bytes=4)), "")
        self.assertEqual(
            say(needed, A, policy=Policy(max_bytes=4), permission=permit(A)), "甲"
        )
