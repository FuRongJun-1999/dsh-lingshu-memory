"""Synthetic expectations fixed independently of the implementation."""

import tempfile
import unittest
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from itertools import permutations, product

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

    def test_intervening_subject_does_not_cancel_quiet_intent(self):
        for text in (
            "别把交付的事说出来",
            "先不要给我展示回执",
            "请勿在交接时引用这份回执",
            "不要把雨天的事告诉别人",
            "请不要将旧版的内容提供给他人",
            "请先别给我讲下雨的事",
            "我不想被提醒这次交接",
            "我不想再看见这份回执",
            "我不希望再看到关于雨天的提示",
            "不要再向我推荐重试记录",
            "交付时请保持安静",
            "不要主动提及雨天",
            "回执这件事，我不希望你再对我提起",
            "不要对任何人透露交接记录",
            "下雨了，但这次别联想以前的事",
            "请停止给我推送新版内容",
            "我不想再聊下雨",
            "别 再 给 我 提 示 回 执",
            "关于重试，请不要再打扰我",
            "把这次交接的提醒关掉",
            "关闭回执提醒",
            "雨天的提醒先停一下",
            "回执就先别提了",
            "请不要把回执发给其他人",
            "禁止向别人展示版本号",
            "暂时不要给我任何交付提示",
            "交接的内容不能对外转述",
            "别跟我谈新版",
            "这里不需要任何关于下雨的提醒",
            "不要把下雨当成提醒我的理由",
        ):
            with self.subTest(text=text):
                self.assertEqual(topics_chinese(text), ())

    def test_not_every_substring_is_a_request_for_quiet(self):
        for text, expected in (
            ("下雨了，要不要重试", "雨天 重试"),
            ("我想看看回执", "回执"),
            ("请特别提醒我看回执", "回执"),
            ("请提醒我交付的日期", "交付"),
            ("请再说一遍旧版的事", "版本"),
            ("交接没有问题", "交付"),
            ("没有收到回执，查询版本", "回执 版本"),
            ("请特别说明交付步骤", "交付"),
            ("没收到确认，考虑重试", "回执 重试"),
            ("不要重复交付，我要看回执", "交付 回执"),
            ("不能交付，版本不一致", "交付 版本"),
            ("别忘了提醒我查看回执", "回执"),
            ("请帮我重新发送", "重试"),
            ("下起了雨才收到回执", "雨天 回执"),
            ("想看上次交接的记录", "交付"),
            ("发现新版了，请核对", "版本"),
            ("旧版还有没有回执", "回执 版本"),
            ("如果下雨就检查交接流程", "雨天 交付"),
            ("没有重试成功，回执未到", "重试 回执"),
            ("下雨了，但我不想去交付", "雨天 交付"),
        ):
            with self.subTest(text=text):
                self.assertEqual(set(topics_chinese(text)), set(expected.split()))

    def test_topic_negation_stays_local_but_quiet_applies_to_the_turn(self):
        for text, expected in (
            ("今天不下雨", ""),
            ("今天没在下雨", ""),
            ("白天没有下雨，晚上下雨了", "雨天"),
            ("雨天的事不讨论了，看看回执", ""),
            ("我说的不是回执，是重试", "重试"),
            ("并非版本，而是交付", "交付"),
            ("没有出现暴雨，但要交接", "交付"),
            ("现在不再下雨，回执到了", "回执"),
            ("我没有雨伞", ""),
            ("没下雨，也没收到确认", "回执"),
        ):
            with self.subTest(text=text):
                self.assertEqual(set(topics_chinese(text)), set(expected.split()))

    def test_negation_spans_fronted_objects_and_single_soft_pause(self):
        for parts in product(
            ("请勿", "请别", "请不要", "不能", "不要再", "不许"),
            ("把", "再把", "将", "主动将"),
            ("交付", "回执", "版本", "雨天", "重试"),
            ("的事说出去", "的内容告诉别人", "的细节，告诉其他人", "这件事作为提醒"),
        ):
            text = "".join(parts)
            with self.subTest(text=text):
                self.assertEqual(topics_chinese(text), ())

    def test_positive_compounds_with_bie_preserve_the_requested_cue(self):
        for prefix, topic, end in product(
            ("请特别提醒我", "请分别说说", "请帮我识别", "请分别列出"),
            ("交付", "回执", "版本", "雨天", "重试"),
            ("的情况", "的提示"),
        ):
            text = prefix + topic + end
            with self.subTest(text=text):
                self.assertEqual(topics_chinese(text), (topic,))
        self.assertEqual(topics_chinese("不能交付，请提醒我看版本"), ("交付", "版本"))
        self.assertEqual(
            topics_chinese("不要把交付搞错。请提醒我看版本"), ("交付", "版本")
        )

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
