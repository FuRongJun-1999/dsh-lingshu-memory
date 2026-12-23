"""按宿主逐轮输入测试联想、回退、静默、冷却、输入限额和当地日期。"""

import json
import os
import subprocess
import sys
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from test_activation import AT, DUE, EVENT, MON, OWNER, agree, ask, msg, owner, start
import test_reconstruction as multi

from lingshu.adapters.journal import FileStore, MemoryStore
from lingshu.kernel import Change, Engine, Horizon, Note, Rejected
from lingshu.kernel.turn_reads import ReadBudget
from lingshu.plugins import activation, appointment, planning_rules
from lingshu.plugins.search import builtins
from lingshu.turns import Cooldown, TurnSession
from lingshu.workflow import run

ALL = ("work", "calendar", "association")
LEAD = ("association",)
RAIN = Note("rain", "library", "claim", "雨天", "出门带伞", EVENT, MON, "weather")
BILL = Note("bill", "library", "method", "出差报销", "保留票据", EVENT, MON, "expense")
MIN = timedelta(minutes=1)
UTC = timezone.utc


def bind(engine, **options):
    """功能名：绑定合成持有人的三条读取路线。
    适用条件：每个测试单独建库，初始许可在本机模拟。
    子功能：固定事项并允许测试替换回调、额度、时区和冷却参数。
    不适用条件：不提供对真实数据的许可。
    """
    kwargs = dict(
        event=EVENT, channels=ALL, authorize=lambda *_: True, permit=lambda *_: True
    )
    return TurnSession(engine, **(kwargs | options))


def append(engine, change, token="next", known=AT):
    """功能名：插入一次有回执的版本变化。
    适用条件：测试引擎内已有起始记录。
    子功能：使用当前摘要提交，允许单独设置获知时间。
    不适用条件：不模拟并发写入者。
    """
    engine.submit(
        (change,), expected=engine.store.read().head, known=known, token=token
    )


class TurnTests(unittest.TestCase):
    def test_message_only(self):
        """功能名：从自然表达触发有限联想。
        适用条件：只有允许的通道和固定事项，没有手工登记话题。
        子功能：检查同义、分隔片段、标签、别称、否定和无关消息，原文保持不变。
        不适用条件：不假设能识别无限改写。
        """
        store = start(
            RAIN,
            BILL,
            Note(
                "ink",
                "library",
                "claim",
                "油墨保存",
                "密封",
                EVENT,
                MON,
                "ink-src",
                tags=("防潮",),
            ),
        )
        original = store.store.read().head
        s = bind(
            store,
            aliases=(("垫付款", "出差报销"),),
            cooldown=Cooldown(shown=timedelta()),
        )
        for phrase, expected in (
            ("今天要下雨,怎么办", RAIN),
            ("好像要下起雨，怎么办", RAIN),
            ("预报有降雨", RAIN),
            ("出差费用怎么报销", BILL),
            ("怎么处理垫付款", BILL),
            ("怎么避免受潮", None),
        ):
            with self.subTest(phrase=phrase):
                r = s.turn(phrase, now=AT)
                self.assertEqual((r.channel, r.status), ("association", "suggest"))
                data = json.loads(r.payload)
                self.assertTrue(data["detail"]["lead_only"])
                self.assertFalse(data["action_authorized"])
                self.assertEqual(
                    data["evidence"]["targets"], [expected.id if expected else "ink"]
                )
                self.assertEqual(
                    data["evidence"]["sources"][0]["body"],
                    expected.body if expected else "密封",
                )
        for phrase in (
            "今天没有下雨",
            "不会下雨",
            "下周买菜",
            "出差。报销",
            "报销出差",
            "吃饭",
        ):
            self.assertFalse(s.turn(phrase, now=AT).payload, phrase)
        self.assertEqual(s.turn("下雨，出差报销", now=AT).status, "ambiguous")
        self.assertEqual(store.store.read().head, original)

    def test_activation_choice(self):
        """功能名：检验通道空结果与拒绝的不同处置。
        适用条件：同句含日程、续接和天气线索。
        子功能：无工作和无计划可回退，有日程优先，拒绝、重复、缺证、预算不足不得绕道。
        不适用条件：不为原事项补造约定。
        """
        e = start(msg(), RAIN)
        phrase = "继续，出门要下雨怎么办"
        s = bind(e)
        self.assertEqual(s.turn(phrase, now=AT).channel, "association")
        agree(e)
        x = s.turn(phrase, now=AT)
        self.assertEqual((x.status, x.channel), ("suggest", "calendar"))
        self.assertEqual(s.turn(phrase, now=AT).status, "duplicate")
        self.assertEqual(bind(e, max_bytes=10).turn(phrase, now=AT).status, "budget")
        self.assertEqual(bind(e, max_candidates=0).turn(phrase, now=AT).status, "limit")
        self.assertEqual(
            bind(e, permit=lambda c, k, ids: k != "calendar")
            .turn(phrase, now=AT)
            .status,
            "denied",
        )
        self.assertEqual(
            bind(e).turn("今天要下雨，怎么办", now=AT).channel, "association"
        )
        with patch("lingshu.plugins.reconstruction.current", return_value=False):
            self.assertEqual(bind(e).turn(phrase, now=AT).status, "blocked")

    def test_intent_before_read(self):
        """功能名：对照拒绝、转题、肯定和继续的不同用法。
        适用条件：已确认当天约定，允许工作和联想。
        子功能：静默先于授权和存储，肯定提醒不被误抑制，天气持续不触发工作。
        不适用条件：不把停止某轮讨论写成长期取消。
        """
        e = start(msg(), RAIN)
        agree(e)
        s = bind(e)
        with (
            patch.object(e, "snapshot", side_effect=AssertionError),
            patch.object(e.store, "revision_hint", side_effect=AssertionError),
        ):
            for phrase in (
                "早安，换个话题",
                "换一个话题，继续吧",
                "我们聊点别的，雨天呢",
                "别 继 续",
                "早上好，先不提这事",
                "早安，今天不要再提醒我",
                "早安，今天别再给我任何消息了",
                "别再翻旧账了",
                "提醒取消",
                "今天不用提我",
            ):
                self.assertEqual(s.turn(phrase, now=AT).status, "quiet", phrase)
            self.assertEqual(s.turn("早上好", now=AT, silent=True).status, "quiet")
        for phrase in (
            "早上好",
            "今天要不要提醒我",
            "别忘了提醒我",
            "不要取消我的提醒",
            "特别提醒一下",
        ):
            self.assertEqual(bind(e).turn(phrase, now=AT).status, "suggest", phrase)
        self.assertEqual(s.turn("继续", now=AT).status, "unbound")
        self.assertEqual(s.turn("继续下雨怎么办", now=AT).channel, "association")
        self.assertEqual(s.turn("换个话题", now=AT).status, "quiet")

    def test_silent_corpus_and_explicit_alignment(self):
        """功能名：核对静默语料与显式话题对齐。
        适用条件：合成账本含一条日记原话和一条雨天线索，宿主允许三条通道。
        子功能：第三人称、疑问和提醒他人不误静默，明确拒绝听取则静默；显式同义话题先折叠，日记命中不否决合格线索。
        不适用条件：不把事件变更词的保守静默改成自动放行。
        """
        e = start(msg(body="雨天在东门见面"), RAIN)
        for phrase in ("不想听", "别烦我", "别再提醒雨天"):
            self.assertEqual(bind(e).turn(phrase, now=AT).status, "quiet", phrase)
        for phrase in ("别人说继续吧", "要不要继续", "不要忘了跟他说见面"):
            self.assertNotEqual(bind(e).turn(phrase, now=AT).status, "quiet", phrase)
        x = bind(e, topics=("雨天", "下雨")).turn("下雨怎么办", now=AT)
        self.assertEqual((x.status, x.channel), ("suggest", "association"))
        self.assertIn("出门带伞", x.payload)
        y = bind(e, topics=("雨天",)).turn("雨天怎么办", now=AT)
        self.assertEqual((y.status, y.channel), ("suggest", "association"))
        self.assertIn("出门带伞", y.payload)

    def test_many_aliases(self):
        """功能名：多原词去重。适用条件：同一话题九个名称。子功能：同一编号只占一个命中名额。不适用条件：不放宽查找步数。"""
        words = tuple("天气" + str(i) for i in range(9))
        row = replace(RAIN, body="出门带伞 " + " ".join(words))
        session = bind(
            start(row), topics=words, aliases=tuple((w, "雨天") for w in words)
        )
        self.assertEqual(session.turn("雨天怎么办", now=AT).status, "suggest")

    def test_alias_order_and_competing_entries(self):
        """功能名：核对原词次序与多解。
        适用条件：同一折叠话题由两种原词表达。
        子功能：单条可交付、同条去重、两条保留歧义、纯日记阻断。
        不适用条件：不扩大宿主许可范围。
        """
        second = replace(RAIN, id="coat", title="下雨", body="穿雨衣", source="gear")
        both = replace(RAIN, body="下雨出门带伞")
        for topics in (("下雨", "雨天"), ("雨天", "下雨")):
            for notes, status in (
                ((RAIN,), "suggest"),
                ((second,), "suggest"),
                ((both,), "suggest"),
                ((RAIN, second), "ambiguous"),
                ((msg(body="雨天在东门见面"),), "blocked"),
            ):
                result = bind(start(*notes), topics=topics).turn("下雨怎么办", now=AT)
                self.assertEqual(result.status, status, (topics, notes))

    def test_two_hops_and_permissions(self):
        """功能名：限制自动发现只能经过允许的可达连接。
        适用条件：题名相同、存在两跳连接及孤立的不可达事项。
        子功能：验证歧义、桥梁权限、隐去桥梁原文、停用和撤回后的失效。
        不适用条件：不把任意文本相似当作跨事项许可。
        """
        e = start(
            msg(body="私密路径甲", tags=("印刷",)),
            replace(msg("b", body="私密路径乙", tags=("包装",)), event="印刷"),
            replace(RAIN, event="包装"),
            replace(RAIN, id="unlinked", event="孤立"),
        )
        for related in ((), ("包装",), ("印刷",), ("孤立",)):
            self.assertFalse(bind(e, related=related).turn("要降雨", now=AT).payload)
        related = ("印刷", "包装", "孤立")
        s = bind(e, related=related)
        x = s.turn("要降雨", now=AT)
        self.assertEqual(json.loads(x.payload)["detail"]["via"], ["m", "b"])
        self.assertNotIn("私密路径", x.payload)
        self.assertNotIn("unlinked", x.payload)
        self.assertEqual(
            bind(e, related=related, permit=lambda c, k, ids: "b" not in ids)
            .turn("要降雨", now=AT)
            .status,
            "denied",
        )
        append(e, Change("withdraw", "b"))
        self.assertFalse(s.turn("下雨", now=AT + 20 * MIN).payload)
        self.assertFalse(s.last_cost.reused)
        partial = Engine(e.store, OWNER, builtins().subset(("contacts",)))
        self.assertFalse(bind(partial, related=related).turn("雨天", now=AT).payload)

    def test_scope_and_explicit_allowlist(self):
        """功能名：固定话题边界并核对无状态入口。
        适用条件：两条资料都可读，但宿主只授权一条话题。
        子功能：逐轮消息不能扩大授权，关闭发现时不搜索，显式工作流可绑定别称。
        不适用条件：不把预览入口作为多轮宿主。
        """
        e = start(RAIN, BILL)
        for s in (
            bind(e, topics=("出差报销",)),
            bind(e, channels=("calendar",)),
            bind(e, discover=False),
            bind(e, channels=()),
        ):
            self.assertFalse(s.turn("下雨怎么办", now=AT).payload)
        x = bind(e, topics=("雨天",)).turn("今天有降雨", now=AT)
        self.assertIn("出门带伞", x.payload)
        with self.assertRaisesRegex(Rejected, "aliases"):
            bind(e, aliases=(("降雨", "断网"),))
        with self.assertRaisesRegex(Rejected, "selection"):
            bind(e, related=(EVENT,))
        args = dict(
            action="preview_turn",
            event=EVENT,
            channels=["association"],
            message="差旅款呢",
            aliases=[["差旅款", "出差报销"]],
            discover=True,
        )
        r = run(e, args, expected=e.store.read().head, now=AT)
        self.assertIn("保留票据", r["payload"])
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            run(e, args | {"message": "无关"}, expected="wrong", now=AT)

    def test_display_feedback_and_expiry(self):
        """功能名：展示自动降频，采用和忽略均能过期。
        适用条件：同一事实经过不同说法命中且跨过当地午夜。
        子功能：检查短期、采用、暂缓、提前恢复、过期回执和会话隔离，回执不写账本。
        不适用条件：不把预览当作实际采用。
        """
        e = start(RAIN)
        head = e.store.read().head
        now = AT.replace(hour=23, minute=55)
        s = bind(e)
        x = s.turn("下雨", now=now)
        self.assertEqual(s.turn("雨天", now=now + 9 * MIN).status, "duplicate")
        second = s.turn("降雨", now=now + 10 * MIN)
        self.assertEqual(second.status, "suggest")
        self.assertNotEqual(second.marker, x.marker)
        self.assertFalse(s.feedback(x.marker, "adopted", now=now + 11 * MIN))
        self.assertTrue(s.feedback(second.marker, "adopted", now=now + 11 * MIN))
        self.assertTrue(s.feedback(second.marker, "adopted", now=now + 21 * MIN))
        self.assertEqual(s.turn("下雨", now=now + 1450 * MIN).status, "duplicate")
        third = s.turn("下雨", now=now + 1451 * MIN)
        self.assertEqual(third.status, "suggest")
        self.assertTrue(s.feedback(third.marker, "dismissed", now=now + 1451 * MIN))
        self.assertEqual(s.turn("雨天", now=now + 1470 * MIN).status, "duplicate")
        self.assertTrue(s.feedback(third.marker, "release", now=now + 1470 * MIN))
        self.assertEqual(s.turn("雨天", now=now + 1470 * MIN).status, "suggest")
        self.assertFalse(s.feedback(x.marker, "adopted", now=now + 1500 * MIN))
        self.assertFalse(bind(e).feedback(x.marker, "adopted", now=now))
        self.assertEqual(e.store.read().head, head)
        with self.assertRaisesRegex(Rejected, "clock_regression"):
            s.turn("雨天", now=now)
        s.close()
        with self.assertRaisesRegex(Rejected, "session"):
            s.turn("雨天", now=now)

    def test_calendar_and_work_feedback(self):
        """功能名：连续问候轮换不同日程，续接不重复打扰。
        适用条件：同一天有两个约定和一个固定工作目标。
        子功能：预览自动消耗短冷却，次条可独立出现，冷却期后按当前状态再次筛选。
        不适用条件：不会实际通知或执行工作。
        """
        e = start(
            msg(),
            msg("b", "约好这周日上午十点集合"),
            Note("g", "library", "goal", "送样", "打样", EVENT, MON, "task"),
        )
        agree(e)
        agree(e, "b")
        s = bind(e)
        a = s.turn("早上好", now=AT)
        b = s.turn("早安", now=AT)
        self.assertNotEqual(a.marker, b.marker)
        self.assertEqual(
            json.loads(b.payload)["detail"]["at"], DUE.replace(hour=10).isoformat()
        )
        self.assertEqual(s.turn("早安", now=AT).status, "duplicate")
        again = s.turn("早安", now=AT + 10 * MIN)
        self.assertNotEqual(again.marker, a.marker)
        self.assertEqual(
            json.loads(again.payload)["detail"], json.loads(a.payload)["detail"]
        )
        owner(
            e,
            "pin_work",
            event=EVENT,
            target="g",
            previous=None,
            brief={
                "purpose": "避免返工",
                "next": "核对颜色",
                "wait": None,
                "needs": [],
                "candidates": [],
            },
            token="pin",
        )
        self.assertEqual(s.turn("继续", now=AT + 11 * MIN).channel, "work")
        self.assertEqual(s.turn("接着做吧", now=AT + 12 * MIN).status, "duplicate")

    def test_rolling_seen(self):
        """功能名：处理长会话回执并检验有界淘汰。
        适用条件：调用方携带超过一百二十八项的旧标记，或会话积累更多不同目标。
        子功能：旧接口保留近期标记，隔天解除联想压制，新接口按容量淘汰且不误挡下一条。
        不适用条件：不接受近期无效格式或可伪造权限的字段。
        """
        e = start(RAIN)
        phrase = "雨天"
        first = ask(e, phrase, LEAD, topics=(phrase,))
        markers = tuple(f"mark-{i}" for i in range(260))
        seen = markers + (first.marker,)
        self.assertEqual(
            ask(e, phrase, LEAD, topics=(phrase,), seen=seen).status, "duplicate"
        )
        self.assertEqual(
            ask(
                e, phrase, LEAD, topics=(phrase,), seen=seen, now=AT + timedelta(days=1)
            ).status,
            "suggest",
        )
        self.assertEqual(
            ask(
                e, phrase, LEAD, topics=(phrase,), seen=(first.marker,) + markers
            ).status,
            "suggest",
        )
        with self.assertRaisesRegex(Rejected, "seen"):
            ask(e, seen=("invalid id",))
        e = start(
            *(
                replace(RAIN, id=f"item{i}", title=f"线索{i:03d}", source=f"s{i}")
                for i in range(135)
            )
        )
        s = bind(e, max_candidates=160)
        marks = [s.turn(f"线索{i:03d}", now=AT).marker for i in range(135)]
        self.assertEqual(len(set(marks)), 135)
        self.assertFalse(s.feedback(marks[0], "adopted", now=AT))
        self.assertEqual(s.turn("线索134", now=AT).status, "duplicate")
        self.assertEqual(s.turn("线索000", now=AT).status, "suggest")

    def test_input_and_candidate_limits(self):
        """功能名：区分取材输入、候选额和交付输出。
        适用条件：同一条天气知识旁有同双字的其他候选。
        子功能：分别截断变更、候选和字节，不能只交付碰巧排在前面的版本。
        不适用条件：不按输出长度估算输入代价。
        """
        e = start(RAIN, replace(BILL, title="雨天报销"))
        with patch("lingshu.kernel.turn_reads.View", side_effect=AssertionError):
            self.assertEqual(
                bind(e, max_changes=1).turn("下雨", now=AT).status, "input_budget"
            )
        self.assertEqual(bind(e, max_candidates=1).turn("下雨", now=AT).status, "limit")
        self.assertEqual(
            bind(e, max_candidates=2).turn("下雨", now=AT).status, "suggest"
        )
        self.assertEqual(bind(e, max_bytes=2).turn("下雨", now=AT).status, "budget")
        self.assertEqual(
            bind(e, max_tokens=2).turn("下雨", now=AT).status, "meter_unavailable"
        )
        self.assertEqual(
            bind(e, max_tokens=2, count_tokens=lambda _: 3).turn("下雨", now=AT).status,
            "budget",
        )
        with self.assertRaisesRegex(Rejected, "budget"):
            bind(e, max_input_bytes=False)
        e = start(msg(), msg("b", "约好这周日上午十点集合"))
        agree(e)
        agree(e, "b")
        self.assertEqual(bind(e, max_candidates=1).turn("早安", now=AT).status, "limit")

    def test_zero_read_and_reindex(self):
        """功能名：在多轮闲聊中跳过账本并监听库内新增记录。
        适用条件：会话已在固定版本建立题名索引，之后有一次追加。
        子功能：不相干消息不读账本，正向命中重验两次，版本改变后重建。
        不适用条件：不把一次目录命中直接作为证据。
        """
        e = start(RAIN)
        s = bind(e)
        self.assertEqual(s.turn("谈午餐", now=AT).status, "no_match")
        self.assertEqual(s.last_cost.projected, 1)
        with patch.object(e.store, "read", side_effect=AssertionError):
            for i in range(30):
                self.assertEqual(s.turn(f"吃面条{i}", now=AT).status, "no_match")
                self.assertEqual(s.last_cost.reads, 0)
            self.assertEqual(ask(e, "闲聊", ALL, topics=("雨天",)).status, "no_match")
        self.assertEqual(s.turn("下雨", now=AT).status, "suggest")
        self.assertTrue(s.last_cost.reused)
        self.assertEqual(s.last_cost.reads, 2)
        append(e, Change("add", note=BILL))
        self.assertEqual(s.turn("出差报账", now=AT + MIN).status, "suggest")
        self.assertFalse(s.last_cost.reused)
        self.assertEqual(s.last_cost.projected, 2)
        append(e, Change("withdraw", "bill"), token="stop", known=AT + MIN)
        self.assertEqual(s.turn("出差报账", now=AT + MIN).status, "no_match")
        self.assertFalse(s.last_cost.reused)

    def test_time_boundaries_without_writes(self):
        """功能名：热目录在同一账本的生效、获知、到期边界重算。
        适用条件：临时知识会到期，其他资料将来才获知或生效。
        子功能：核对每个边界前后并与逐轮全量重算对照，输出回执的时钟保持更新。
        不适用条件：不把末端摘要相同当作可见性相同。
        """
        e = start(replace(RAIN, until=AT + 2 * MIN))
        append(e, Change("add", note=BILL), known=AT + 3 * MIN)
        future = Note(
            "drink",
            "contacts",
            "preference",
            "拿铁",
            "不加糖",
            EVENT,
            AT + 4 * MIN,
            "coffee",
        )
        append(e, Change("add", note=future), token="future", known=AT + 3 * MIN)
        cooldown = Cooldown(shown=timedelta())
        s = bind(e, cooldown=cooldown)
        for i, phrase, status, reuse in (
            (0, "雨天", "suggest", False),
            (1, "有雨", "suggest", True),
            (2, "下雨", "no_match", False),
            (2, "出差报账", "no_match", False),
            (3, "出差报销", "suggest", False),
            (3, "拿铁", "no_match", False),
            (4, "拿铁", "suggest", False),
            (5, "拿铁", "suggest", True),
        ):
            with self.subTest(i=i, phrase=phrase):
                now = AT + i * MIN
                result = s.turn(phrase, now=now)
                self.assertEqual(result.status, status)
                self.assertEqual(s.last_cost.reused, reuse)
                self.assertEqual(
                    result, bind(e, cooldown=cooldown).turn(phrase, now=now)
                )
                if result.payload:
                    self.assertEqual(
                        json.loads(result.payload)["evidence"]["known_by"],
                        now.isoformat(),
                    )

    def test_warm_permission_and_change(self):
        """功能名：阻止从热索引复用已经撤销的许可或材料。
        适用条件：首次预览后修改提及许可、部件或账本。
        子功能：核对换版、暂停、跨部件停用、末轮授权拒绝和令牌计量期间的撤回。
        不适用条件：不模拟远程认证。
        """
        e = start(RAIN)
        allow = iter([True, True, True, False])
        s = bind(e, authorize=lambda *_: next(allow))
        self.assertEqual(s.turn("下雨", now=AT).status, "suggest")
        self.assertEqual(
            s.turn("下雨", now=AT + 11 * MIN), activation.Preview("denied")
        )
        s = bind(e)
        s.turn("晚饭", now=AT)
        e.paused = True
        with self.assertRaisesRegex(Rejected, "paused"):
            s.turn("晚饭", now=AT)
        e.paused = False
        e.registry = builtins().subset(("diary",))
        self.assertFalse(s.turn("雨天", now=AT).payload)
        e.registry = builtins()
        self.assertEqual(s.turn("雨天", now=AT).status, "suggest")

        def revoke(_):
            """功能名：令交付计量与撤回相遇。
            适用条件：合成条目成功进入计量回调。
            子功能：在返回前生成一个新版本。
            不适用条件：不操作真实持有人资料。
            """
            append(e, Change("withdraw", "rain"))
            return 1

        s = bind(e, count_tokens=revoke)
        s.turn("晚饭", now=AT)
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            s.turn("下雨", now=AT + MIN)
        self.assertEqual(s.turn("雨天", now=AT + MIN).status, "no_match")

    def test_file_budget_and_equal_length_change(self):
        """功能名：检查输入字节边界及等长文件变动。
        适用条件：临时文件库，另一持有人进程可以合规写入或意外损坏副本。
        子功能：首读、交付前复读共用限额，变更超限不重放，等长改动还原修改时间也不能带出旧材料。
        不适用条件：不保证本机恶意程序替换全套历史时可辨伪。
        """
        with TemporaryDirectory() as root:
            store = FileStore(root, OWNER, create=True)
            e = Engine(store, OWNER, builtins())
            append(e, Change("add", note=RAIN))
            marker = store.path.stat().st_size
            size = store.cached_bytes
            self.assertGreater(size, marker)
            for cap, status, charged in (
                (marker - 1, "input_budget", 0),
                (size - 1, "input_budget", marker),
                (2 * size - 1, "input_budget", size + marker),
                (2 * size, "suggest", 2 * size),
            ):
                s = bind(e, max_input_bytes=cap)
                r = s.turn("下雨", now=AT)
                self.assertEqual((r.status, s.last_cost.input_bytes), (status, charged))
                self.assertEqual(bool(r.payload), status == "suggest")
            with self.assertRaisesRegex(Rejected, "input_budget"):
                FileStore(root, OWNER, opening_budget=ReadBudget(size - 1))
            with patch("lingshu.kernel.ledger.change_from", side_effect=AssertionError):
                with self.assertRaisesRegex(Rejected, "input_budget"):
                    FileStore(root, OWNER, opening_budget=ReadBudget(size, 0))
            other = Engine(FileStore(root, OWNER), OWNER, builtins())
            s = bind(e)
            s.turn("无关", now=AT)
            append(other, Change("add", note=BILL), token="second")
            self.assertEqual(s.turn("出差报销", now=AT).status, "suggest")
            original = next(
                p
                for p in (store.path.parent / "originals").rglob("*.md")
                if "出门带伞".encode() in p.read_bytes()
            )
            store_stat = original.stat()
            raw = original.read_bytes()
            changed = raw.replace("出门带伞".encode(), "出门戴帽".encode())
            self.assertNotEqual(raw, changed)
            original.write_bytes(changed)
            os.utime(original, ns=(store_stat.st_atime_ns, store_stat.st_mtime_ns))
            with self.assertRaisesRegex(Rejected, "integrity"):
                s.turn("下雨", now=AT + MIN)

    def test_timezone_and_day_boundary(self):
        """功能名：验证使用者时区、计划时区和事件偏移分别生效。
        适用条件：同一到期瞬间，UTC 对应次日零点，西五区仍是当晚。
        子功能：本地日期和显示时刻正确，证据保留原始时间，带分钟偏移及非法时区边界受检。
        不适用条件：不将没有时区的日历日期默认当作 UTC。
        """
        e = start(msg())
        agree(e)
        self.assertEqual(ask(e, now=AT.astimezone(UTC)).status, "no_match")
        x = bind(e, zone=planning_rules.offset("-05:00")).turn("早上好", now=AT)
        body = json.loads(x.payload)
        self.assertEqual(body["detail"]["day"], "2026-10-10")
        self.assertEqual(body["detail"]["at"], "2026-10-10T19:00:00-05:00")
        self.assertEqual(body["evidence"]["sources"][0]["due"], DUE.isoformat())
        self.assertEqual(
            planning_rules.offset("+05:45").utcoffset(None), timedelta(minutes=345)
        )
        self.assertEqual(planning_rules.offset("UTC"), UTC)
        for bad in ("+14:01", "-15:00", "+01:60", None, True, "08:00", "local"):
            with self.assertRaisesRegex(Rejected, "timezone"):
                planning_rules.offset(bad)
        q = {
            "action": "preview_turn",
            "event": EVENT,
            "channels": ["calendar"],
            "message": "早安",
            "zone": "UTC",
        }
        self.assertEqual(
            run(e, q, expected=e.store.read().head, now=AT)["status"], "no_match"
        )
        e = start(Note("g", "library", "goal", "检查日程", "核对", EVENT, MON, "goal"))
        owner(
            e,
            "save_plan",
            target="g",
            previous=None,
            settings={"day": "2026-10-10", "time": "23:40"},
            token="plan",
        )
        self.assertEqual(bind(e, zone=UTC).turn("早安", now=AT).status, "no_match")
        x = bind(e, zone=UTC, plan_zone=UTC).turn("早安", now=AT)
        self.assertEqual(
            json.loads(x.payload)["detail"]["at"], "2026-10-10T23:40:00+00:00"
        )

    def test_rezone_is_not_reschedule(self):
        """功能名：区分改时区、真正改期和独立准备日。
        适用条件：同一约定用不同偏移显示，显示日也随之变化。
        子功能：新旧入口都抑制重复，真实改期可立即提示，过期后按新时区显示。
        不适用条件：不靠本地时钟字符串推断两个事项是否相同。
        """
        e = start(msg(), msg("res", "改到这周日上午九点见面"))
        original = agree(e)
        session = bind(e)
        east = AT.replace(hour=6)
        west = east.astimezone(timezone(timedelta(hours=-5)))
        self.assertNotEqual(east.date(), west.date())
        first = session.turn("早安", now=east)
        self.assertTrue(session.feedback(first.marker, "adopted", now=east))
        self.assertEqual(session.turn("早安", now=west).status, "duplicate")
        prior = ask(e, now=east)
        self.assertEqual(ask(e, now=west, seen=(prior.marker,)).status, "duplicate")
        replacement = agree(e, "res", replace_id=original)
        second = session.turn("早安", now=west)
        self.assertEqual(second.status, "suggest")
        value = json.loads(second.payload)
        self.assertEqual(value["evidence"]["targets"], [replacement])
        self.assertEqual(value["detail"]["at"], "2026-10-10T20:00:00-05:00")
        self.assertEqual(session.turn("早安", now=east).status, "duplicate")
        third = session.turn("早安", now=east + 10 * MIN)
        self.assertEqual(
            json.loads(third.payload)["detail"]["at"], "2026-10-11T09:00:00+08:00"
        )
        owner(
            e,
            "save_plan",
            target=replacement,
            previous=None,
            settings={"day": "2026-10-11", "time": "08:40"},
            token="prepare",
        )
        preparation = session.turn("早安", now=east + 11 * MIN)
        self.assertEqual(json.loads(preparation.payload)["detail"]["kind"], "plan")
        self.assertEqual(session.turn("早安", now=west + 11 * MIN).status, "duplicate")

    def test_calendar_date_index(self):
        """功能名：核对日历重复查询的候选读取范围。
        适用条件：相同版本含今天和明天两项任务，使用者可切换显示时区。
        子功能：重复查询只核对当地尚未经过的时段，换日及换区后重选，改期后重建。
        不适用条件：不把检索候选次数折算成底层文件字节数。
        """
        from lingshu.plugins.planner import Board

        tasks = [
            Note(
                f"day{i}",
                "library",
                "goal",
                f"计划{i}",
                "待复核",
                EVENT,
                MON,
                f"src{i}",
            )
            for i in range(2)
        ]
        e = start(*tasks)
        for i in range(2):
            owner(
                e,
                "save_plan",
                target=f"day{i}",
                previous=None,
                settings={"day": f"2026-10-{11 + i}", "time": "08:00"},
                token=f"day{i}",
            )
        session = bind(e, cooldown=Cooldown(shown=timedelta()))
        self.assertEqual(session.turn("早安", now=AT).status, "suggest")
        with patch.object(
            Board, "item", autospec=True, side_effect=Board.item
        ) as items:
            self.assertEqual(session.turn("早安", now=AT + MIN).status, "suggest")
            self.assertEqual(session.turn("早安", now=DUE).status, "suggest")
            self.assertEqual(session.turn("早安", now=DUE + MIN).status, "no_match")
            self.assertEqual(
                [c.args[1].id for c in items.call_args_list], ["day0", "day0"]
            )
            later = AT + timedelta(days=1)
            self.assertEqual(session.turn("早安", now=later).status, "suggest")
            self.assertEqual(
                [c.args[1].id for c in items.call_args_list], ["day0", "day0", "day1"]
            )
        self.assertEqual(
            session.turn("早安", now=later.astimezone(UTC)).status, "no_match"
        )
        self.assertEqual(session.turn("早安", now=later).status, "suggest")
        plan = e.snapshot(Horizon(later, later))
        old = Board(plan).item(tasks[1], later)[0]["version"]
        run(
            e,
            dict(
                action="save_plan",
                target="day1",
                previous=old,
                settings={"day": "2026-10-13", "time": "08:00"},
                token="replan",
            ),
            expected=plan.head,
            now=later,
        )
        self.assertEqual(session.turn("早安", now=later).status, "no_match")
        self.assertEqual(
            session.turn("早安", now=later + timedelta(days=1)).status, "suggest"
        )

    def test_offsets_in_originals(self):
        """功能名：从原始消息的当地日解释相对时间。
        适用条件：同一句话在当地和东八区落在不同公历日。
        子功能：单条及多条约定保留原偏移，不合并来源时区相冲突的日和钟点。
        不适用条件：单独一个偏移无法还原实际地理位置和未来夏令时。
        """
        at = datetime(2026, 11, 2, 23, 40, tzinfo=UTC)
        n = replace(msg(body="约好明天上午九点见面"), occurred=at)
        e = Engine(MemoryStore(OWNER), OWNER, builtins())
        append(e, Change("add", note=n), known=at)
        p = appointment.propose(
            e.snapshot(Horizon(at, at)), event=EVENT, message_id=n.id
        )
        self.assertEqual(p.due.isoformat(), "2026-11-03T09:00:00+00:00")
        for zone in (UTC, planning_rules.ZONE):
            e = multi.start(
                multi.line(1, "明天去书展", at=multi.BASE.astimezone(UTC)),
                multi.line(
                    2, "书展上午九点半集合", at=(multi.BASE + MIN).astimezone(zone)
                ),
            )
            r = multi.review(e)
            if zone is UTC:
                self.assertEqual(r["due"], "2026-11-03T09:30:00+00:00")
            else:
                self.assertEqual((r["status"], r["reason"]), ("ambiguous", "timezone"))

    def test_daylight_transitions(self):
        """功能名：拒绝夏令时跳过或重复的本地排期。
        适用条件：本机有命名时区数据库。
        子功能：对跳时、回拨和正常时刻分别作出核对。
        不适用条件：无时区库的平台标为跳过。
        """
        try:
            zone = ZoneInfo("America/New_York")
        except ZoneInfoNotFoundError:
            self.skipTest("IANA timezone database unavailable")
        for day, clock in (("2026-03-08", "02:30"), ("2026-11-01", "01:30")):
            with self.assertRaisesRegex(Rejected, "plan_time_zone"):
                planning_rules.moment(day, clock, zone=zone)
        self.assertEqual(
            planning_rules.moment("2026-03-08", "03:30", zone=zone).hour, 3
        )

    def test_practice_conversation(self):
        """功能名：以普通中文试用同一场虚构对话。
        适用条件：独立命令行进程和标准输入，没有本人资料库。
        子功能：核对真实工作等待、日历原话、跨事项联想、短冷却、提前恢复和一天到期。
        不适用条件：不检查外部宿主转述内容或联网服务。
        """
        lines = (
            "今天要下雨，怎么办",
            "外面有降雨",
            "/忽略",
            "/十分钟后",
            "雨天",
            "/恢复",
            "暴雨",
            "/采用",
            "换个话题，继续",
            "继续",
            "早安",
            "/明天",
            "出门碰上下雨",
            "/退出",
        )
        r = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", "-m", "lingshu.try_turns"],
            cwd=Path(__file__).resolve().parents[1],
            shell=False,
            input="\n".join(lines) + "\n",
            capture_output=True,
            encoding="utf8",
            timeout=25,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.count("给样品套上防水袋"), 3)
        self.assertEqual(r.stdout.count("最近已经提过"), 2)
        self.assertEqual(r.stdout.count("已调整本次提醒"), 3)
        self.assertIn("工作 · 等印厂清单", r.stdout)
        self.assertIn("日历 · 09:30，原话「约好明天上午九点半在东门见面」", r.stdout)
        self.assertIn("本轮不打扰。 〔账本读取 0 次〕", r.stdout)
        self.assertNotIn("交给印厂", r.stdout)

    def test_owner_stream(self):
        """功能名：由独立命令进程消费完整合成会话。
        适用条件：一次性固定本地库、通道和范围，按行发送消息。
        子功能：回绝另一会话的回执，检查短冷却、无关免读、禁止修改范围和文件字节保持。
        不适用条件：不与外部聊天客户端建立连接。
        """
        with TemporaryDirectory() as root:
            store = FileStore(root, OWNER, create=True)
            e = Engine(store, OWNER, builtins())
            at = datetime(2020, 1, 1, tzinfo=UTC)
            append(e, Change("add", note=replace(RAIN, occurred=at)), known=at)
            before = store.path.read_bytes()
            command = [
                sys.executable,
                "-B",
                "-X",
                "utf8",
                "-m",
                "lingshu",
                "turns",
                "--workspace",
                root,
                "--project",
                OWNER.project,
                "--owner",
                OWNER.owner,
                "--event",
                EVENT,
                "--channels",
                "calendar",
                "association",
                "--zone",
                "UTC",
            ]
            marker = bind(e).turn("下雨", now=AT).marker
            stream = (
                {"message": "今天要下雨,怎么办"},
                {"message": "有降雨"},
                {"feedback": "release", "marker": marker},
                {"message": "雨天怎么办"},
                {"message": "午饭吃什么"},
                {"message": "换个话题，聊雨天"},
            )
            p = subprocess.run(
                command,
                cwd=Path(__file__).resolve().parents[1],
                shell=False,
                input="".join(json.dumps(r, ensure_ascii=False) + "\n" for r in stream),
                capture_output=True,
                encoding="utf8",
                timeout=25,
            )
            self.assertEqual(p.returncode, 0, p.stderr)
            rows = list(map(json.loads, p.stdout.splitlines()))
            self.assertEqual(
                [r["status"] for r in rows],
                [
                    "suggest",
                    "duplicate",
                    "unknown_marker",
                    "duplicate",
                    "no_match",
                    "quiet",
                ],
            )
            self.assertEqual(rows[4]["cost"]["reads"], 0)
            self.assertEqual(rows[3]["cost"]["reused"], True)
            p = subprocess.run(
                command,
                cwd=Path(__file__).resolve().parents[1],
                shell=False,
                input='{"message":"下雨","event":"另一个"}\n',
                capture_output=True,
                encoding="utf8",
                timeout=25,
            )
            self.assertEqual(p.returncode, 2)
            self.assertNotIn("带伞", p.stdout + p.stderr)
            self.assertEqual(store.path.read_bytes(), before)

    def test_keywords_are_not_cross_word_or_cross_sentence(self):
        """功能名：约束别名与无间隔触发词。
        适用条件：混合中文和英文，给出显式颜色、天气和缩写线索。
        子功能：完整英文词可用，更长标识或分句拼接不命中，核对首轮状态及通道。
        不适用条件：不处理任意词形变化。
        """
        for phrase, status, channel in (
            ("我正在学怎么安排版面", "no_match", None),
            ("继续做饭", "no_match", None),
            ("这次出差不需要报销", "no_match", None),
            ("继续，换个话题", "quiet", None),
            ("上回做到哪里了？", "unbound", "work"),
            ("别忘了提醒我", "no_match", "calendar"),
        ):
            result = bind(start(RAIN, BILL)).turn(phrase, now=AT)
            self.assertEqual((result.status, result.channel), (status, channel), phrase)
            self.assertFalse(result.payload, phrase)
        e = start(RAIN, BILL, replace(RAIN, id="format", title="JSON", source="format"))
        for q in ("brain", "jsonl", "出差。报销", "报销出差", "没有下雨"):
            self.assertFalse(
                bind(e, aliases=(("rain", "雨天"),)).turn(q, now=AT).payload, q
            )
        for q in ("expect rain today", "格式 JSON 呢", "会不会下雨"):
            self.assertEqual(
                bind(e, aliases=(("rain", "雨天"),)).turn(q, now=AT).status,
                "suggest",
                q,
            )

    def test_weather_and_person_are_not_interchangeable(self):
        """功能名：防止天气和同名人物互相触发。
        适用条件：同一事项有雨天知识、名为小雨与李小雨的两份独立人物记录。
        子功能：验证称呼、联系动作、天气表达、完整人名及混合问题，分别断言原件和静默。
        不适用条件：不按人名推断现实身份，不假设所有同名词都可以自动消歧。
        """
        friend = Note(
            "friend", "contacts", "profile", "小雨", "负责美术", EVENT, MON, "person"
        )
        artist = replace(
            friend, id="artist", title="李小雨", body="负责排版", source="artist-src"
        )
        e = start(RAIN, friend, artist, BILL)
        s = bind(e, cooldown=Cooldown(shown=timedelta()))
        for target, queries in (
            (
                friend,
                (
                    "给小雨发个消息",
                    "小雨是我的同事",
                    "如果有小雨参加",
                    "小雨今天要来吗",
                ),
            ),
            (artist, ("联系李小雨", "李小雨")),
            (
                RAIN,
                (
                    "明天有小雨",
                    "今天下小雨",
                    "小雨转多云",
                    "窗外飘着小雨",
                    "会下小雨吗",
                ),
            ),
            (BILL, ("这次出差需不需要报销", "出差要不要报销")),
        ):
            for phrase in queries:
                with self.subTest(phrase=phrase):
                    result = s.turn(phrase, now=AT)
                    self.assertEqual(result.status, "suggest")
                    evidence = json.loads(result.payload)["evidence"]
                    self.assertEqual(evidence["targets"], [target.id])
                    self.assertEqual(
                        [row["body"] for row in evidence["sources"]], [target.body]
                    )
        for phrase in ("雨天联系小雨", "先问小雨会不会下雨"):
            self.assertEqual(s.turn(phrase, now=AT).status, "ambiguous")
        for phrase in ("小雨呢", "没有下小雨", "出差暂时不打算报销"):
            self.assertEqual(s.turn(phrase, now=AT).status, "no_match")
        explicit = bind(e, topics=("小雨",))
        self.assertFalse(explicit.turn("小雨转多云", now=AT).payload)

    def test_cached_vs_fresh(self):
        """功能名：在多条竞争记录与变更交错时复核全量和窗口结果。
        适用条件：同一账本交替出现生效、到期、归档、恢复、异区展示和追加。
        子功能：连续会话对照每轮新建的无冷却会话，逐字比较建议和证据。
        不适用条件：不是独立的语义正确性证明，预期另由表格和边界用例给出。
        """
        e = start(msg(), RAIN, replace(BILL, until=AT + 17 * MIN))
        agree(e)
        policy = dict(cooldown=Cooldown(shown=timedelta()))
        s = bind(e, **policy)
        for i in range(42):
            now = AT + i * MIN
            if i in (4, 11, 25, 37):
                op = "archive" if i in (4, 25) else "restore"
                append(e, Change(op, "rain"), token="move" + str(i), known=now)
            if i == 21:
                append(
                    e,
                    Change(
                        "add",
                        note=replace(
                            BILL, id="cloud", title="断网", source="modem", occurred=now
                        ),
                    ),
                    token="add",
                    known=now,
                )
            for phrase in (
                "早啊",
                "断了网",
                "下雨",
                "雨天，出门",
                "出差报销",
                "换个话题",
                "午饭",
            ):
                self.assertEqual(
                    s.turn(phrase, now=now),
                    bind(e, **policy).turn(phrase, now=now),
                    (i, phrase),
                )
        self.assertEqual(
            s.turn("早安", now=AT + timedelta(hours=10)).status, "no_match"
        )

    def test_late_objection_and_tag(self):
        """功能名：核对新到反证和可读标签失效。
        适用条件：先从标签取出知识，再由其他部件加入反证。
        子功能：本轮仅查图书馆，停用部件的反证仍会阻止重用旧建议。
        不适用条件：不以多数投票判定谁对。
        """
        e = start(replace(RAIN, title="雨具", tags=("雨天",)))
        reader = Engine(e.store, OWNER, builtins().subset(("library",)))
        s = bind(reader)
        self.assertEqual(s.turn("下雨", now=AT).status, "suggest")
        append(e, Change("add", note=msg("against", "已另有规定", against=("rain",))))
        self.assertFalse(s.turn("下雨", now=AT + 20 * MIN).payload)
        self.assertFalse(s.last_cost.reused)

    def test_denial_and_invalid_session(self):
        """功能名：在工作台入口强制检查宿主许可与输入。
        适用条件：未授权、无可用限额端口和计量期间撤权的情况。
        子功能：验证授权失败不读索引，禁止无界读取回退，调用中途撤权不交正文。
        不适用条件：不验证宿主账号真实性。
        """
        e = start(RAIN)
        with (
            patch.object(e.store, "revision_hint", side_effect=AssertionError),
            patch.object(e.store, "read", side_effect=AssertionError),
        ):
            self.assertEqual(
                bind(e, authorize=lambda *_: False).turn("雨天", now=AT).status,
                "denied",
            )
            self.assertEqual(bind(e, channels=()).turn("雨天", now=AT).status, "quiet")
        with (
            patch.object(e.store, "read_bounded", None),
            patch.object(e.store, "read", side_effect=AssertionError),
        ):
            self.assertEqual(bind(e).turn("雨天", now=AT).status, "input_unavailable")
        for callback in ("authorize", "permit"):
            answers = iter((True, False))
            s = bind(e, **{callback: lambda *_, seq=answers: next(seq)})
            r = s.turn("下雨", now=AT)
            self.assertEqual(r, activation.Preview("denied"))
        with self.assertRaisesRegex(Rejected, "budget"):
            bind(e, max_changes=-1)
        with self.assertRaisesRegex(Rejected, "cooldown"):
            Cooldown(capacity=0)
        with self.assertRaisesRegex(Rejected, "timezone"):
            bind(e, zone="Mars")
        with self.assertRaisesRegex(Rejected, "time"):
            bind(e).turn("雨天", now=AT.replace(tzinfo=None))

    def test_guards_detect_counterexamples(self):
        """功能名：验证关键守卫被移除时反例能够暴露。
        适用条件：只在单个合成测试内临时替换函数，退出自动恢复。
        子功能：刻意冻结生效窗口、禁用静默和取消展示冷却，检查独立预期会分离。
        不适用条件：不修改实际源码，不证明其余变异均可检出。
        """
        from lingshu.plugins.turn_signals import interpret

        e = start(replace(RAIN, until=AT + MIN))
        s = bind(e, cooldown=Cooldown(shown=timedelta()))
        self.assertEqual(s.turn("雨天", now=AT).status, "suggest")
        with patch(
            "lingshu.kernel.turn_reads.ProjectionWindow.covers", return_value=True
        ):
            self.assertEqual(s.turn("雨天", now=AT + MIN).status, "suggest")
        self.assertEqual(s.turn("雨天", now=AT + MIN).status, "no_match")
        with patch(
            "lingshu.plugins.activation.interpret", return_value=interpret("雨天")
        ):
            self.assertEqual(bind(e).turn("别再提醒雨天", now=AT).status, "suggest")
        self.assertEqual(bind(e).turn("别再提醒雨天", now=AT).status, "quiet")
        for duration, second in ((timedelta(), "suggest"), (MIN, "duplicate")):
            s = bind(e, cooldown=Cooldown(shown=duration))
            self.assertEqual(s.turn("雨天", now=AT).status, "suggest")
            self.assertEqual(s.turn("雨天", now=AT).status, second)
