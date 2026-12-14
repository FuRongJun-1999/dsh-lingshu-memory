"""Synthetic expectations fixed independently of the implementation."""

import tempfile
import unittest
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from itertools import permutations

from framework.chinese_memory import ask_chinese, topics_chinese
from framework.memory_view import Horizon, Judgment, MemoryView, Record, Scope
from scripts.context_memory_demo import AT, _read_cue, run
from shadow_runtime import surface
from shadow_runtime.store import ShadowMarkdownStore

OWNER = Scope("p", "person")
T = date(2026, 12, 14)
DAY = timedelta(days=1)
OLD = Record("a", OWNER, "report", "拿铁", "甜度", "加糖", T - 3 * DAY, T - 3 * DAY)
NEW = replace(OLD, key="b", value="不加糖", learned=T, action="correct", replaces="a")


def view(*rows, at=T, known=T):
    return MemoryView(Horizon(OWNER, at, known), rows)


def fact(*rows, **dates):
    return view(*rows, **dates).resolve("fact", "拿铁", "甜度", parent="咖啡")


class HistoryTests(unittest.TestCase):
    def test_retroactive_correction_has_two_answers(self):
        for pair in ((OLD, NEW), (NEW, OLD)):
            self.assertEqual(
                fact(*pair, at=T - DAY, known=T - DAY),
                Judgment("answer", ("a",), "加糖"),
            )
            self.assertEqual(
                fact(*pair, at=T - DAY), Judgment("answer", ("b",), "不加糖")
            )
            self.assertEqual(fact(*pair, at=T - 4 * DAY).status, "unknown")

    def test_correcting_a_correction_does_not_resurrect_old_content(self):
        final = replace(NEW, key="c", value="少糖", replaces="b")
        for rows in permutations((OLD, NEW, final)):
            self.assertEqual(fact(*rows), Judgment("answer", ("c",), "少糖"))
        self.assertEqual(
            fact(OLD, NEW, replace(final, withdrawn=True)), Judgment("withdrawn")
        )
        self.assertEqual(fact(OLD, replace(NEW, until=T)), Judgment("expired"))

    def test_change_is_forward_only_temporary_has_two_endpoints(self):
        change = replace(
            OLD,
            key="b",
            effective=T - DAY,
            learned=T - DAY,
            action="change",
            value="无糖",
        )
        special = replace(
            OLD,
            key="c",
            effective=T,
            learned=T,
            action="temporary",
            until=T + DAY,
            value="少糖",
        )
        rows = OLD, change, special
        self.assertEqual(
            [fact(*rows, at=T + i * DAY).value for i in (-2, -1, 0, 1)],
            ["加糖", "无糖", "少糖", "无糖"],
        )
        self.assertEqual(fact(OLD, replace(change, withdrawn=True)).status, "withdrawn")

    def test_correction_keeps_the_temporal_role_and_moves_the_boundary(self):
        changed = replace(
            OLD,
            key="b",
            action="change",
            effective=T - DAY,
            learned=T - DAY,
            value="先前更新",
        )
        fix = replace(NEW, key="c", replaces="b", effective=T - 2 * DAY, value="修订")
        rows = (OLD, changed, fix)
        self.assertEqual(
            [fact(*rows, at=T - i * DAY).value for i in (3, 2, 1, 0)],
            ["加糖", "修订", "修订", "修订"],
        )
        self.assertEqual(fact(*rows, at=T - DAY, known=T - DAY).value, "先前更新")
        self.assertEqual(
            fact(OLD, changed, replace(fix, withdrawn=True)).status, "withdrawn"
        )

    def test_corrected_temporary_event_reverts_and_requires_an_end(self):
        special = replace(
            OLD,
            key="b",
            action="temporary",
            effective=T - DAY,
            learned=T - DAY,
            until=T,
            value="先前例外",
        )
        fix = replace(
            NEW, key="c", replaces="b", effective=T - DAY, until=T, value="修订"
        )
        rows = (OLD, special, fix)
        self.assertEqual(
            [fact(*rows, at=T - i * DAY).value for i in (2, 1, 0)],
            ["加糖", "修订", "加糖"],
        )
        with self.assertRaisesRegex(ValueError, "MISSING_END"):
            view(OLD, special, replace(fix, until=None))

    def test_correction_chain_can_start_before_the_intermediate_revision(self):
        middle = replace(NEW, effective=T - DAY)
        final = replace(
            NEW, key="c", replaces="b", effective=T - 2 * DAY, value="已复查"
        )
        for rows in permutations((OLD, middle, final)):
            self.assertEqual(
                fact(*rows, at=T - 2 * DAY), Judgment("answer", ("c",), "已复查")
            )

    def test_objections_need_explicit_resolution(self):
        objection = replace(OLD, key="b", learned=T, value="不加糖")
        self.assertEqual(fact(OLD, objection), Judgment("conflict", ("a", "b")))
        self.assertEqual(fact(OLD, replace(objection, origin="guess")).value, "加糖")
        self.assertEqual(fact(OLD, replace(objection, value="加糖")).refs, ("a", "b"))

    def test_values_are_not_aliases_or_folded_identifiers(self):
        for left, right in (("Report.md", "report.md"), ("A B", "AB"), ("Ａ", "A")):
            a = replace(OLD, value=left)
            b = replace(OLD, key="b", value=right)
            self.assertEqual(fact(a, b), Judgment("conflict", ("a", "b")))

    def test_person_and_project_are_independent(self):
        others = [
            replace(OLD, scope=s, value="串入")
            for s in (Scope("q", "person"), Scope("p", "other"))
        ]
        self.assertEqual(fact(*others), Judgment("unknown"))
        self.assertEqual(fact(*others, OLD).value, "加糖")
        self.assertEqual(fact(OLD, replace(OLD, learned=T + DAY)).value, "加糖")
        with self.assertRaisesRegex(ValueError, "DUPLICATE_KEY"):
            view(OLD, OLD)

    def test_unbound_and_cyclic_corrections_are_invalid(self):
        for wrong in (
            replace(NEW, scope=Scope("q", "person")),
            replace(NEW, entity="可乐"),
            replace(NEW, attribute="温度"),
            replace(NEW, learned=T - 4 * DAY),
        ):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                MemoryView(Horizon(wrong.scope, T, T), (OLD, wrong))
        with self.assertRaisesRegex(ValueError, "REVISION_CYCLE"):
            view(NEW, replace(NEW, key="a", replaces="b"))
        with self.assertRaisesRegex(ValueError, "UNBOUND_REVISION"):
            view(replace(OLD, origin="joke"), NEW)

    def test_episodes_have_independent_revision_chains(self):
        a = replace(OLD, kind="episode")
        c = replace(a, key="c", value="别的经历")
        v = view(replace(NEW, kind="episode"), a, c)
        self.assertEqual(v.current, {"c", "b"})
        self.assertEqual(v.episode("a").value, "不加糖")
        self.assertEqual(v.episode("c").value, "别的经历")
        self.assertEqual(v.episode("z"), Judgment("unknown"))

    def test_mood_is_a_day_bound_self_report_only(self):
        yesterday = replace(
            OLD,
            kind="emotion",
            entity="当日",
            attribute="情绪",
            value="紧张",
            effective=T - DAY,
            learned=T - DAY,
            until=T,
        )
        for origin in ("guess", "observed", "joke", "retold", "role"):
            apparent = replace(
                yesterday,
                key="b",
                effective=T,
                until=T + DAY,
                origin=origin,
                value="高兴",
            )
            self.assertEqual(
                view(yesterday, apparent).resolve(*yesterday.subject_key),
                Judgment("unknown"),
            )
        self.assertEqual(
            view(yesterday, at=T - DAY).resolve(*yesterday.subject_key).value, "紧张"
        )

    def test_collaboration_style_and_commitment(self):
        style = replace(
            OLD, kind="self", entity="助手", attribute="表达顺序", value="先给结论"
        )
        actor = replace(
            style,
            key="b",
            action="change",
            origin="role",
            value="换掉原准则",
            effective=T,
        )
        self.assertEqual(
            view(style, actor).resolve(*style.subject_key).value, "先给结论"
        )
        p = replace(style, kind="promise", attribute="事项", value="复核报告")
        done = replace(
            p,
            key="d",
            learned=T,
            effective=T,
            replaces=p.key,
            action="close",
            value="已完成",
        )
        self.assertEqual(
            view(p, done, at=T - DAY).resolve(*p.subject_key).value, "复核报告"
        )
        self.assertEqual(
            view(p, done).resolve(*p.subject_key), Judgment("closed", ("d",))
        )

    def test_invalid_inputs(self):
        invalid = (
            {"value": "  "},
            {"value": "\ud800"},
            {"effective": datetime(2020, 1, 2, tzinfo=UTC)},
            {"learned": date.min},
            {"source": ""},
            {"excludes": ["拿铁"]},
            {"withdrawn": 1},
            {"action": "temporary"},
            {"kind": "emotion"},
            {"until": OLD.effective},
            {"origin": "model"},
            {"action": "close", "replaces": "c"},
            {"action": "correct", "replaces": "a"},
            {"replaces": "a"},
        )
        for changes in invalid:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(OLD, **changes)


class LanguageTests(unittest.TestCase):
    def test_complete_question_aliases_and_separate_attributes(self):
        hot = replace(OLD, key="t", attribute="温度", value="热的")
        v = view(OLD, hot, NEW)
        for alias in ("拿铁", "拿鐵", "拿铁咖啡", "ＬＡＴＴＥ", "Caffè Latte"):
            for field in ("甜度", "要不要加糖", "加不加糖", "要糖", "不加糖吗"):
                with self.subTest(alias=alias, field=field):
                    self.assertEqual(
                        ask_chinese(v, f"请问{alias}{field}？"),
                        Judgment("answer", ("b",), "不加糖"),
                    )
        self.assertEqual(ask_chinese(v, "拿铁的温度").value, "热的")
        self.assertEqual(ask_chinese(v, "拿铁用什么奶").status, "unknown")
        self.assertEqual(ask_chinese(v, "可乐要不要糖").status, "unknown")

    def test_unsupported_qualifiers_do_not_widen(self):
        for text in (
            "那个要糖吗",
            "他喝拿铁加糖吗",
            "明天拿铁呢",
            "美式和拿铁加糖",
            "拿铁不是不加糖吗",
            "拿铁更换配方后加糖吗",
            "拿铁加糖还是热的",
            "巧克力拿铁要糖吗",
            "xlatte加糖吗",
            "拿铁不一定要糖",
            "拿铁",
        ):
            with self.subTest(text=text):
                self.assertEqual(ask_chinese(view(OLD), text), Judgment("clarify"))

    def test_category_exception_requires_its_own_evidence(self):
        family = replace(
            OLD, key="family", entity="咖啡", effective=T, learned=T, excludes=("拿铁",)
        )
        v = view(family, OLD)
        self.assertEqual(ask_chinese(v, "拿铁甜度"), Judgment("exception", ("family",)))
        self.assertEqual(ask_chinese(v, "美式甜度").value, "加糖")
        given = replace(
            OLD, key="new", effective=T, learned=T, value="不加糖", action="change"
        )
        self.assertEqual(
            ask_chinese(view(family, OLD, given), "拿铁甜度").value, "不加糖"
        )

    def test_topic_is_never_a_statement(self):
        self.assertEqual(
            topics_chinese("又下雨了，没收到确认，要不要重新发送？"),
            ("雨天", "重试", "回执"),
        )
        for text in (
            "没下雨",
            "没有下雨",
            "不要主动提及雨天",
            "保持安静",
            "这次没有话题",
        ):
            self.assertEqual(topics_chinese(text), ())

    def test_quiet_request_beats_noun_match_and_negated_weather(self):
        for text in (
            "我不希望再提到雨天",
            "请勿主动提及交付",
            "我拒绝谈论下雨",
            "不想听到雨天",
            "别 再 说 回执",
            "今天并非雨天",
            "没在下雨",
            "并没有在下雨",
            "不会下雨",
            "并非回执",
        ):
            with self.subTest(text=text):
                self.assertEqual(topics_chinese(text), ())
        self.assertEqual(topics_chinese("没下雨，交付时没有收到回执"), ("回执", "交付"))
        self.assertEqual(topics_chinese("白天没下雨，晚上下雨了"), ("雨天",))

    def test_body_only_comes_from_the_authorized_pinned_revision(self):
        with tempfile.TemporaryDirectory() as root:
            store = ShadowMarkdownStore(root, synthetic=True)
            own = surface.context("owner", "demo", 1)
            other = surface.context("other", "demo", 1)
            write = surface.write_request("r", "例子", AT, ["owner"], 1, source_id="r")
            receipt = store.execute(write, own, 10)["historical_receipt"]
            locator = {
                "id": receipt["node_id"],
                "revision": receipt["revision"],
                "content_sha": receipt["content_sha"],
            }

            def read(actor, loc):
                return _read_cue(store, actor, loc, "r", ("交付",), ())

            self.assertEqual(read(own, locator).record.value, "例子")
            with self.assertRaisesRegex(RuntimeError, "UNAVAILABLE"):
                read(other, locator)
            for change in ({"revision": 2}, {"content_sha": "0" * 64}):
                with self.assertRaisesRegex(RuntimeError, "REVISION_CHANGED"):
                    read(own, locator | change)

    def test_synthetic_store_demo(self):
        out = run()
        self.assertEqual(
            out["as_known"], ["加糖", "exception", "加糖", "不加糖", "加糖", "不加糖"]
        )
        self.assertEqual(out["reassessed"], ["加糖"] + ["不加糖"] * 5)
        self.assertEqual((out["emotion_today"], out["style"]), ("unknown", "先给结论"))
        self.assertEqual(out["recall"]["silent"], "")
        self.assertEqual(
            out["recall"]["permitted"],
            "雨天改为线上交接。\n确认迟到时核对原操作。\n再比对报告版本。",
        )
        self.assertEqual(out["recall"]["revoked_bridge"], "雨天改为线上交接。")
        self.assertEqual(out["recall"]["one_slot"], "雨天改为线上交接。")
