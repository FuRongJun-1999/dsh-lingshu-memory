"""Owner workbench regressions for issue #102. No model, personal history or real clock."""

import itertools
import json
import tempfile
import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

from lingshu.adapters.journal import FileStore, MemoryStore
from lingshu.kernel import (
    Change,
    Engine,
    Horizon,
    Ledger,
    Match,
    Note,
    Query,
    Rejected,
    Scope,
)
from lingshu.kernel.ledger import change_from
from lingshu.plugins.context import Request, prepare
from lingshu.plugins.search import builtins
from lingshu.studio.session import Session

T = datetime(2026, 12, 1, 8, tzinfo=timezone(timedelta(hours=8)))
DAY = timedelta(days=1)
START, END = T + DAY, T + 2 * DAY
SCOPE = Scope("demo", "owner")
H = Horizon(END, END)


def pref(id, body, **kw):
    return replace(
        Note(id, "contacts", "preference", "饮品", body, "点单", T, id), **kw
    )


def add(n):
    return Change("add", note=n)


def temporary(subject=None, *, id="today", target="default", **kw):
    note = pref(id, "今天加糖", occurred=START, until=END)
    return Change("override", target, replace(note, **kw), subject=subject)


def ids(hits):
    return tuple(h.document.id for h in hits)


class Owner(unittest.TestCase):
    def setUp(self):
        self.db = MemoryStore(SCOPE)
        self.e = Engine(self.db, SCOPE, builtins())

    def write(self, *ops, known=END, token=None):
        log = self.db.read()
        return self.e.submit(
            ops, expected=log.head, known=known, token=token or f"op{len(log.commits)}"
        )

    def find(
        self,
        q="",
        *,
        at=END,
        by=END,
        subject=None,
        limit=6,
        budget=4096,
        inspect=False,
        history=False,
    ):
        return self.e.search(
            "contacts",
            Query(q, limit, budget, inspect, history),
            Horizon(at, by, subject),
        )


class TemporaryPreference(Owner):
    def setUp(self):
        super().setUp()
        self.write(add(pref("default", "长期不加糖")), known=T)

    def test_half_open_interval_history_and_late_knowledge(self):
        self.write(temporary(), known=START + timedelta(hours=1))
        for instant, want in [
            (T, "default"),
            (START, "today"),
            (END - timedelta(microseconds=1), "today"),
            (END, "default"),
        ]:
            self.assertEqual(ids(self.find(at=instant).hits), (want,))
        self.assertEqual(ids(self.find(at=START, by=START).hits), ("default",))
        self.assertEqual(ids(self.find(at=START.astimezone(UTC)).hits), ("today",))
        self.assertEqual(
            set(ids(self.find(history=True, inspect=True).hits)), {"today", "default"}
        )
        with self.assertRaisesRegex(Rejected, "query"):
            self.find(history=True)
        v = self.e.snapshot(Horizon(START, END))
        self.assertEqual(v.editions["default"].state, "overridden")
        self.assertIsNone(v.editions["today"].predecessor)
        self.assertEqual(v.editions["today"].override_of, "default")
        self.assertEqual(self.e.snapshot(H).editions["today"].state, "expired")

    def test_condition_is_explicit_and_cannot_overrule_another_subject(self):
        self.write(temporary("拿铁"))
        for subject, want in [
            (None, "default"),
            ("拿铁", "today"),
            ("美式", "default"),
        ]:
            result = self.find(at=START, subject=subject)
            self.assertEqual(ids(result.hits), (want,))
        self.assertEqual(ids(self.find("拿铁", at=START).hits), ("today",))
        self.assertEqual(ids(self.find(at=END, subject="拿铁").hits), ("default",))
        self.assertFalse(self.find("拿铁", at=START, subject="美式").hits)
        self.assertNotIn("today", self.e.snapshot(Horizon(START, END)).readable())
        self.write(temporary("美式", id="second", body="美式半糖"))
        self.assertEqual(ids(self.find(at=START, subject="美式").hits), ("second",))
        both = self.find("拿铁与美式", at=START)
        self.assertEqual((both.status, both.hits), ("review", ()))

    def test_permanent_change_with_an_end_does_not_restore(self):
        self.write(
            Change(
                "change",
                "default",
                pref("permanent", "今天加糖", occurred=START, until=END),
            )
        )
        self.assertEqual(
            [ids(self.find(at=day).hits) for day in (T, START, END)],
            [("default",), ("permanent",), ()],
        )

    def test_withdraw_archive_no_floating_successors(self):
        self.write(temporary())
        self.write(Change("archive", "today"))
        self.assertFalse(self.find(at=START).hits)
        self.write(Change("restore", "today"))
        self.assertEqual(ids(self.find(at=START).hits), ("today",))
        self.write(Change("withdraw", "today"))
        self.assertEqual(ids(self.find(at=START).hits), ("default",))
        self.write(temporary(id="other"))
        self.write(
            Change(
                "change", "default", pref("replacement", "已改为半糖", occurred=START)
            )
        )
        self.assertEqual(ids(self.find(at=START).hits), ("replacement",))
        self.assertEqual(ids(self.find(at=END).hits), ("replacement",))

    def test_retract_base_hides_link_and_cannot_leave_an_active_exception(self):
        self.write(temporary())
        self.write(Change("withdraw", "default"))
        self.assertFalse(self.find(at=START).hits)
        row = self.e.snapshot(Horizon(START, END)).editions.get("today")
        self.assertTrue(row is None or not row.override_of)

    def test_proofs_need_exact_default_not_its_exception(self):
        self.write(
            add(
                pref(
                    "claim", "菜单", part="library", kind="claim", paths=(("default",),)
                )
            )
        )
        self.write(temporary())
        self.assertNotIn("claim", self.e.snapshot(Horizon(START, END)).readable())
        self.assertIn("claim", self.e.snapshot(H).readable())

    def test_bad_targets_missing_end_and_invalid_scope_leave_head_unchanged(self):
        self.write(add(pref("other", "饮品", kind="profile")))
        before = self.db.read().head
        for kw in (
            {"until": None},
            {"event": "别人的订单"},
            {"target": "other"},
            {"origin": "imagined"},
            {"complete": False},
            {"subject": " "},
            {"subject": True},
            {"subject": "x" * 49},
            {"paths": (("default",),)},
            {"against": ("other",)},
            {"occurred": T - DAY},
        ):
            with self.subTest(kw=kw), self.assertRaises(Rejected):
                self.write(temporary(**kw))
        self.assertEqual(self.db.read().head, before)
        with self.assertRaises(Rejected):
            Change("add", note=pref("n", "新增"), subject="拿铁")
        self.write(temporary("拿铁"))
        with self.assertRaisesRegex(Rejected, "overlap"):
            self.write(temporary("拿铁", id="also"))
        with self.assertRaises(Rejected):
            self.write(temporary(id="nested", target="today"))
        with self.assertRaises(Rejected):
            self.write(Change("change", "today", pref("forever", "长期", occurred=END)))
        self.write(temporary("拿铁", id="next", occurred=END, until=END + DAY))
        self.assertEqual(set(ids(self.find(subject="拿铁").hits)), {"next", "other"})

    def test_replay_keeps_legacy_bytes_and_scope_in_identity(self):
        old = self.db.read()
        self.assertNotIn('"subject"', old.dump())
        self.assertEqual(Ledger.load(old.dump(), SCOPE), old)
        op = temporary("拿铁")
        self.write(op, token="retry")
        receipt = self.write(op, token="retry")
        self.assertTrue(receipt.duplicate)
        with self.assertRaisesRegex(Rejected, "token_conflict"):
            self.write(temporary("美式"), token="retry")
        raw = self.db.read().dump()
        self.assertEqual(Ledger.load(raw, SCOPE), self.db.read())
        self.assertEqual(change_from(json.loads(raw)["commits"][-1]["changes"][0]), op)
        with self.assertRaises(Rejected):
            Ledger.load(raw.replace("拿铁", "美式"), SCOPE)


class Disputes(Owner):
    def test_one_sided_match_and_utf8_threshold(self):
        self.write(
            add(pref("a", "咖啡加糖")), add(pref("b", "相反意见", against=("a",)))
        )
        amount = len("咖啡加糖相反意见".encode())
        for term in ("咖啡", "相反", ""):
            for limit, budget, fit in [
                (1, amount, False),
                (2, amount - 1, False),
                (2, amount, True),
            ]:
                with self.subTest(term=term, limit=limit, budget=budget):
                    r = self.find(term, limit=limit, budget=budget)
                    self.assertEqual(
                        (r.status, r.disputes, r.hits, r.evidence_count),
                        ("review", 1, (), 0),
                    )
                    self.assertEqual(r.bytes_used, amount if fit else 0)
                    self.assertEqual(r.omitted, 0 if fit else 2)
                    self.assertEqual(len(r.reviews), int(fit))
                    if fit:
                        self.assertEqual(set(ids(r.reviews[0])), {"a", "b"})
                        self.assertTrue(all(h.use == "review" for h in r.reviews[0]))
                    else:
                        self.assertNotIn("相反意见", repr(r))
                        self.assertNotIn("咖啡加糖", repr(r))
                    owner = self.find(term, limit=limit, budget=budget, inspect=True)
                    self.assertEqual(set(ids(owner.hits)), {"a", "b"} if fit else set())
                    self.assertEqual(owner.disputes, 1)
                    self.assertFalse(owner.reviews)

    def test_components_do_not_consume_space_when_they_do_not_fit(self):
        self.write(
            add(pref("a", "甲")),
            add(pref("b", "乙", against=("a",))),
            add(pref("c", "丙", against=("b",))),
            add(pref("z", "丁")),
        )
        for limit in (1, 2):
            r = self.find(limit=limit)
            self.assertEqual(
                (ids(r.hits), r.disputes, r.reviews, r.bytes_used, r.omitted),
                (("z",), 1, (), 3, 3),
            )
        full = self.find(limit=4)
        self.assertEqual(set(ids(full.reviews[0])), {"a", "b", "c"})
        self.assertEqual(ids(full.hits), ("z",))
        self.assertEqual(self.find("月球地形").disputes, 0)
        self.assertEqual(self.find(limit=0).status, "budget")

    def test_connected_components_against_independent_oracle(self):
        # Independent exhaustive check, including cycles, forks and separate groups.
        names = "abcd"
        pairs = list(itertools.combinations(names, 2))
        for mask in range(1 << len(pairs)):
            self.setUp()
            edges = [edge for i, edge in enumerate(pairs) if (1 << i) & mask]
            links = [set(edge) for edge in edges]
            expected = set()
            for k in names:
                group = {k}
                for _ in range(len(names)):
                    for link in links:
                        if link & group:
                            group.update(link)
                if len(group) > 1:
                    expected.add(frozenset(group))
            self.write(
                *(
                    add(pref(k, k, against=tuple(b for a, b in edges if k == a)))
                    for k in names
                )
            )
            all_items = self.find()
            self.assertEqual({frozenset(ids(r)) for r in all_items.reviews}, expected)
            self.assertEqual(
                set(ids(all_items.hits)), set(names) - set().union(*expected)
            )
            for cap in range(1, 5):
                r = self.find(limit=cap, budget=cap)
                self.assertLessEqual(r.bytes_used, cap)
                self.assertEqual(r.disputes, len(expected))
                self.assertTrue(all(frozenset(ids(g)) in expected for g in r.reviews))

    def test_hidden_shelf_never_delivers_half_and_withdrawal_recomputes(self):
        self.write(
            add(pref("a", "共同说法")),
            add(pref("b", "另一部件", part="diary", kind="event", against=("a",))),
        )
        r = self.find("共同")
        self.assertEqual((r.disputes, r.hits, r.reviews, r.bytes_used), (1, (), (), 0))
        self.assertNotIn("另一部件", repr(r))
        self.write(Change("archive", "b"))
        self.assertFalse(self.find("共同").hits)
        self.write(Change("withdraw", "b"))
        self.assertEqual(ids(self.find("共同").hits), ("a",))

    def test_contesting_do_not_feed_tasks_or_goals(self):
        self.write(
            add(pref("a", "不同意")),
            add(pref("b", "同意", against=("a",))),
            add(pref("goal", "照着执行", kind="goal", part="library", paths=(("b",),))),
        )
        self.assertFalse(self.e.snapshot(H).readable())
        for k in ("a", "b", "goal"):
            p = prepare(self.e, Request(SCOPE, "点单", (k,)), now=END)
            self.assertEqual((p.status, p.append), ("blocked", ""))
        self.write(Change("withdraw", "b"))
        self.assertEqual(self.e.snapshot(H).readable(), {"a"})

    def test_unconfirmed_guess_is_not_a_verified_objection(self):
        self.write(
            add(pref("a", "长期偏好")),
            add(pref("guess", "不确定", origin="imagined", against=("a",))),
        )
        got = self.find()
        self.assertEqual(
            (got.status, ids(got.hits), got.disputes), ("found", ("a",), 0)
        )


class Sources(Owner):
    def test_retry_three_distinct_imports_then_a_second_original(self):
        imported = pref("a", "咖啡不加糖", source="message-17")
        self.write(add(imported), token="first")
        self.assertTrue(self.write(add(imported), token="first").duplicate)
        self.write(*(add(replace(imported, id=k)) for k in ("b", "c")))
        result = self.find()
        self.assertEqual(
            (
                len(result.hits),
                result.evidence_count,
                result.duplicates,
                result.omitted,
            ),
            (1, 1, 2, 0),
        )
        self.assertEqual(len(self.find(inspect=True).hits), 3)
        self.assertEqual(len(self.e.snapshot(H).editions), 3)
        self.write(add(pref("d", "咖啡不加糖", occurred=START, source="message-95")))
        result = self.find(limit=2)
        self.assertEqual((len(result.hits), result.evidence_count), (2, 2))
        self.assertEqual(self.find(limit=1).evidence_count, 1)
        self.write(Change("withdraw", "d"))
        self.assertEqual(self.find().evidence_count, 1)

    def test_distinct_views_and_different_kinds_do_not_add_votes(self):
        self.write(
            add(pref("a", "喜欢拿铁", source="message")),
            add(pref("b", "点单记录", kind="profile", source="message")),
            add(pref("c", "再次转述", paths=(("a",),))),
        )
        r = self.find()
        self.assertEqual(set(ids(r.hits)), {"a", "b", "c"})
        self.assertEqual((r.evidence_count, r.duplicates), (1, 0))
        self.assertEqual(self.find("再次转述").evidence_count, 0)


class ChineseBinding(Owner):
    def test_candidate_is_not_evidence(self):
        self.write(add(pref("coffee", "咖啡不加糖")), add(pref("cola", "无糖可乐")))
        result = self.find("无糖咖啡")
        self.assertEqual(
            (result.matched, result.weak, result.omitted, result.evidence_count),
            (2, 1, 0, 1),
        )
        self.assertEqual(ids(result.hits), ("coffee",))
        self.assertNotIn("无糖可乐", repr(result))
        candidate = self.find("无糖咖啡", inspect=True)
        self.assertEqual(
            {h.document.id: h.use for h in candidate.hits},
            {"coffee": "ready", "cola": "candidate"},
        )
        self.assertEqual(ids(self.find("美式不要放方糖").hits), ("coffee",))
        self.assertEqual(ids(self.find("无糖可乐").hits), ("cola",))
        self.assertFalse(self.find("加糖咖啡").hits)
        self.assertEqual(self.find("月球地形").status, "unknown")
        self.assertFalse(self.find("月球地形").hits)
        self.assertFalse(self.find("美式不要放方糖", budget=2).hits)
        self.assertEqual(self.find("美式不要放方糖", budget=2).status, "budget")

    def test_polarity_and_target_do_not_cross_fields_or_clauses(self):
        texts = {
            "plain": "我喝咖啡不加糖。",
            "different": "咖啡加糖，可乐无糖。",
            "other": "拿铁不加糖",
            "doubt": "咖啡不是不加糖",
            "compound": "咖啡与可乐无糖",
            "no": "我不喝无糖咖啡",
            "ice": "咖啡不要冰，可乐不要放糖",
            "maybe": "咖啡要不要加糖？",
            "ambiguous": "咖啡不加糖。咖啡加糖。",
            "except": "咖啡不加糖，拿铁除外。",
            "cross": "咖啡；不要放糖",
            "wrong": "可乐加糖",
        }
        self.write(
            *(
                add(pref(k, b, title="咖啡" if k == "wrong" else "饮品"))
                for k, b in texts.items()
            )
        )
        for q, wanted in [
            ("美式不要放方糖", {"plain"}),
            ("咖啡加糖", {"different"}),
            ("可乐无糖", {"different", "ice"}),
            ("无糖拿铁", {"other", "plain"}),
        ]:
            with self.subTest(q=q):
                self.assertEqual(set(ids(self.find(q, limit=30).hits)), wanted)
        for q in ("咖啡要不要加糖", "无糖咖啡还是可乐", "不要无糖咖啡"):
            self.assertFalse(self.find(q).hits)

    def test_query_qualifiers_do_not_promote_other_subjects_or_hide_alias(self):
        self.write(add(pref("base", "咖啡不加糖", title="咖啡")), known=T)
        self.write(temporary("拿铁", target="base"))
        self.assertEqual(ids(self.find("拿铁加糖", at=START).hits), ("today",))
        self.assertFalse(self.find("无糖拿铁", at=START).hits)
        self.assertEqual(ids(self.find("美式不要放方糖", at=START).hits), ("base",))
        self.assertEqual(ids(self.find("无糖拿铁", at=END).hits), ("base",))

    def test_literal_does_not_expand_and_broad_does_not_authorize(self):
        self.write(add(pref("doc", "拿铁咖啡不加糖")), add(pref("cola", "无糖可乐")))
        exact = Engine(self.db, SCOPE, builtins("exact"))
        self.assertFalse(exact.search("contacts", Query("无糖拿铁"), H).hits)
        wide = Engine(self.db, SCOPE, builtins("broad"))
        self.assertEqual(
            ids(wide.search("contacts", Query("无糖拿铁"), H).hits), ("doc",)
        )
        self.assertFalse(wide.search("contacts", Query("美式不放糖"), H).hits)

    def test_non_preference_records_and_opposite_titles(self):
        self.write(
            add(pref("a", "咖啡不加糖", part="diary", kind="message")),
            add(pref("b", "可乐无糖", title="无糖咖啡", part="diary", kind="message")),
        )
        result = self.e.search("diary", Query("无糖咖啡", limit=1), H)
        self.assertEqual(ids(result.hits), ("a",))
        self.assertEqual(result.weak, 1)

    def test_bad_ranker_cannot_sneak_non_boolean_status_through(self):
        self.write(add(pref("x", "咖啡不加糖")))
        reader = replace(
            builtins().readers["contacts"], scorer=lambda *args: (Match("x", 1, 1),)
        )
        result = Engine(self.db, SCOPE, builtins().replace(reader)).search(
            "contacts", Query("x"), H
        )
        self.assertEqual(result.status, "invalid")


class Composition(Owner):
    def test_late_challenge_covers_copies_but_not_a_different_view(self):
        note = pref("one", "票已送达", source="ext")
        self.write(
            add(note), add(replace(note, id="two")), add(replace(note, id="three"))
        )
        self.write(
            add(pref("four", "同源另一件事", source="ext", event="订单")),
            add(pref("challenge", "票被退回", against=("three",))),
            add(pref("claim", "无需再次邮寄", paths=(("two",),))),
        )
        v = self.e.snapshot(H)
        self.assertEqual(v.readable(), {"four"})
        self.assertFalse(v.proofs["two"].objections)
        self.assertEqual(v.proofs["two"].use, "review")
        self.assertEqual(v.proofs["three"].objections, ("challenge",))
        r = self.find(limit=3)
        self.assertEqual(
            (r.disputes, r.review_limited, r.omitted, ids(r.hits)),
            (1, True, 4, ("four",)),
        )
        self.assertEqual(
            set(ids(self.find().reviews[0])), {"one", "two", "three", "challenge"}
        )
        self.write(Change("withdraw", "challenge"))
        restored = self.find()
        self.assertEqual(
            (restored.duplicates, restored.disputes, restored.evidence_count), (2, 0, 1)
        )

    def test_normal_and_review_rankers_cannot_nominate_each_others_records(self):
        self.write(
            add(pref("one", "去")),
            add(pref("two", "不去", against=("one",))),
            add(pref("ok", "晴天")),
        )
        asked = []

        def clean(q, docs, at):
            asked.append(tuple(d.id for d in docs))
            return (Match("ok", 1),)

        reader = replace(builtins().readers["contacts"], scorer=clean)

        def find(reader):
            return Engine(self.db, SCOPE, builtins().replace(reader)).search(
                "contacts", Query(""), H
            )

        r = find(reader)
        self.assertEqual((asked, ids(r.hits), r.disputes), ([("ok",)], ("ok",), 1))
        self.assertEqual(find(replace(reader, review_rank=None)).disputes, 0)
        self.assertEqual(
            find(replace(reader, review_rank=lambda *_: (Match("ok", 5),))).status,
            "invalid",
        )
        self.assertEqual(
            find(replace(reader, scorer=lambda *_: (Match("two", 5),))).status,
            "invalid",
        )

    def test_subject_priority_is_independent_of_insertion_order(self):
        for first in (True, False):
            self.setUp()
            self.write(add(pref("default", "咖啡不加糖")), known=T)
            named = temporary("拿铁", id="latte", body="今天不加糖")
            general = temporary()
            for op in (named, general) if first else (general, named):
                self.write(op, known=START)
            self.assertEqual(ids(self.find(at=START, subject="拿铁").hits), ("latte",))
            self.assertEqual(ids(self.find(at=START, subject="美式").hits), ("today",))
            self.assertEqual(ids(self.find(at=END, subject="拿铁").hits), ("default",))
            self.write(Change("withdraw", "latte"))
            self.assertEqual(ids(self.find(at=START, subject="拿铁").hits), ("today",))

    def test_exact_reimports_do_not_reinstate_a_default_during_an_exception(self):
        n = pref("default", "咖啡不加糖", source="receipt")
        self.write(add(n), add(replace(n, id="copy")), known=T)
        self.write(temporary("拿铁"), known=START)
        self.write(add(replace(n, id="late")), known=START)
        self.assertFalse(self.find("无糖拿铁", at=START).hits)
        self.assertEqual(ids(self.find(at=START, subject="拿铁").hits), ("today",))
        self.assertEqual(self.find("美式不加糖", at=START).evidence_count, 1)
        self.assertEqual(self.find("无糖拿铁", at=END).duplicates, 2)
        with self.assertRaisesRegex(Rejected, "override_overlap"):
            self.write(temporary("拿铁", target="copy", id="clash"))
        self.write(Change("withdraw", "today"))
        self.assertEqual(self.find("无糖拿铁", at=START).duplicates, 2)
        with self.assertRaisesRegex(Rejected, "override_overlap"):
            self.write(
                temporary("拿铁", target="copy", id="c1"),
                temporary("拿铁", target="late", id="c2"),
            )
        self.write(temporary("拿铁", target="late", id="fresh"))
        self.assertEqual(ids(self.find("拿铁加糖", at=START).hits), ("fresh",))

    def test_attention_comparison_uses_the_same_object_as_the_reader(self):
        from lingshu.plugins.attention import compare

        self.write(add(pref("default", "咖啡不加糖")), known=T)
        self.write(temporary("拿铁"), known=START)
        view = self.e.snapshot(Horizon(START, START))
        ranked = compare(self.e, view, phrase="拿铁加糖")
        self.assertEqual([p["id"] for p in ranked["ranking"]], ["today"])
        self.assertEqual(ranked["subject"], "拿铁")
        self.assertNotIn("今天加糖", repr(ranked))
        self.write(temporary("美式", id="other"), known=START)
        both = compare(
            self.e, self.e.snapshot(Horizon(START, START)), phrase="拿铁和美式"
        )
        self.assertTrue(both["ambiguous"])
        self.assertEqual(both["ranking"], [])
        self.assertIsNone(both["subject"])
        self.assertEqual(both["bytes_used"], 0)

    def test_explicit_object_does_not_turn_a_different_drink_into_evidence(self):
        self.write(add(pref("default", "咖啡不加糖")), known=T)
        self.write(temporary("拿铁", body="美式加糖"))
        self.assertFalse(self.find("美式加糖", at=START, subject="拿铁").hits)
        self.assertFalse(self.find("拿铁加糖", at=START).hits)
        self.write(add(pref("break", "咖啡\n不加糖")))
        self.assertEqual(ids(self.find("无糖咖啡").hits), ("default",))

    def test_file_reopen_and_command_line_resolve_exact_scope(self):
        from lingshu.__main__ import parser, run

        with tempfile.TemporaryDirectory() as home:
            scope = Scope("demo", "owner")
            store = FileStore(Path(home), scope, create=True)
            e = Engine(store, scope, builtins())
            e.submit(
                (add(pref("default", "咖啡不加糖")),),
                expected=store.read().head,
                token="first",
                known=T,
            )
            head = store.read().head
            snapshot = FileStore(Path(home), scope, checkpoint=head)
            Engine(snapshot, scope, builtins()).submit(
                (temporary("拿铁"),), expected=head, known=START, token="second"
            )

            def cli(subject, at):
                args = parser().parse_args(
                    [
                        "find",
                        "",
                        "--workspace",
                        home,
                        "--project",
                        "demo",
                        "--part",
                        "contacts",
                        "--subject",
                        subject,
                        "--valid-at",
                        at.isoformat(),
                        "--known-by",
                        END.isoformat(),
                        "--checkpoint",
                        head,
                    ]
                )
                return [h["document"]["id"] for h in run(args)["hits"]]

            self.assertEqual(cli("拿铁", START), ["today"])
            self.assertEqual(cli("美式", START), ["default"])
            self.assertEqual(cli("拿铁", END), ["default"])


class OwnerSession(Owner):
    def lookup(self, q, order="verified", now=END, **options):
        s = Session(self.db, clock=lambda: now)
        return s.request(
            dict(
                op="find",
                config=s.config,
                head=self.db.read().head,
                order=order,
                phrase=q,
                history=False,
                **options,
            )
        )

    def test_cross_shelf_sources_and_weak_hits_do_not_inflate_evidence(self):
        n = pref("a", "咖啡不加糖", source="receipt")
        self.write(
            add(n),
            add(replace(n, id="d", part="diary", kind="message")),
            add(pref("b", "无糖可乐")),
        )
        for order in ("all", "verified", "attention"):
            result = self.lookup("无糖咖啡", order)
            self.assertEqual(
                (result["matched"], result["weak"], result["evidence_count"]), (3, 1, 1)
            )
            self.assertEqual(
                set(result["ids"]), {"a", "b", "d"} if order == "all" else {"a", "d"}
            )
            self.assertNotIn("咖啡不加糖", repr(result))
        result = self.lookup("无糖咖啡", "all")
        self.assertFalse(result["flags"]["b"]["readable"])
        self.assertEqual(result["flags"]["b"]["use"], "candidate")
        self.assertEqual(self.lookup("美式不要放方糖", limit=0)["ids"], [])

    def test_attention_never_delivers_an_objected_record(self):
        self.write(
            add(pref("left", "点单完成")),
            add(pref("right", "没有点单", against=("left",))),
        )
        for order in ("all", "verified", "attention"):
            limited = self.lookup("点单", order, limit=1)
            self.assertTrue(limited["review_limited"] and limited["disputed"])
            self.assertEqual(
                (limited["ids"], limited["flags"], limited["evidence_count"]),
                ([], {}, 0),
            )
            full = self.lookup("点单", order)
            self.assertTrue(full["disputed"])
            self.assertFalse(full["review_limited"])
            self.assertEqual(len(full["ids"]), 2 if order == "all" else 0)
            self.assertTrue(
                all(
                    h["use"] == "review" and not h["readable"]
                    for h in full["flags"].values()
                )
            )

    def test_indeterminate_object_does_not_fall_back_to_default(self):
        self.write(add(pref("default", "咖啡不加糖")), known=T)
        self.write(temporary("拿铁"), known=START)
        self.write(temporary("美式", id="extra"), known=START)
        result = self.lookup("拿铁和美式", now=START)
        self.assertTrue(result["ambiguous"])
        self.assertEqual((result["ids"], result["evidence_count"]), ([], 0))
        named = self.lookup("拿铁加糖", now=START)
        self.assertTrue(named["flags"]["today"]["readable"])
        self.assertEqual(named["subject"], "拿铁")
