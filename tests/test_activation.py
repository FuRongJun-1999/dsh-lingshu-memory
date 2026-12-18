"""单轮想起与人工确认的合成验收。"""

import json
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Engine, Horizon, Note, Rejected, Scope
from lingshu.plugins import activation, appointment
from lingshu.plugins.planning_rules import ZONE
from lingshu.plugins.search import builtins
from lingshu.workflow import run

OWNER = Scope("sample", "owner")
EVENT = "校对"
MON = datetime(2026, 10, 5, 16, 48, tzinfo=ZONE)
AT = datetime(2026, 10, 11, 7, 23, tzinfo=ZONE)
DUE = AT.replace(hour=8, minute=0)
TEXT = "我们约好这周日早上八点见面"
CAL = ("calendar",)


def msg(i="m", body=TEXT, **kw):
    """功能名：编写日记原话。
    适用条件：合成单人发言。
    子功能：每条都有独立编号和来源。
    不适用条件：不读取真实对话。
    """
    return Note(i, "diary", "message", "原话", body, EVENT, MON, "src-" + i, **kw)


def start(*notes):
    """功能名：建立试验账本。
    适用条件：来源均在周一可见。
    子功能：一次写入起始状态。
    不适用条件：不复用上轮账本。
    """
    e = Engine(MemoryStore(OWNER), OWNER, builtins())
    e.submit(
        tuple(Change("add", note=n) for n in notes),
        expected=e.store.read().head,
        token="base",
        known=MON,
    )
    return e


def owner(e, action, **kw):
    """功能名：模拟持有人本地操作。
    适用条件：同一版本和登记时刻。
    子功能：经工作流验证请求格式。
    不适用条件：不提供第三方授权。
    """
    return run(e, dict(action=action, **kw), expected=e.store.read().head, now=MON)


def agree(e, i="m", **kw):
    """功能名：选择一条候选并确认。
    适用条件：模拟持有人已核对原话。
    子功能：以实际摘要和独立令牌登记。
    不适用条件：不替真实用户确认。
    """
    args = dict(event=EVENT, message_id=i, title="校对见面", **kw)
    preview = owner(e, "propose_appointment", **args)
    return owner(
        e,
        "confirm_appointment",
        **args,
        fingerprint=preview["fingerprint"],
        token="confirm-" + i,
    )["ids"][0]


def ask(
    e,
    message="早上好",
    channels=CAL,
    *,
    now=AT,
    authorize=lambda *_: True,
    permit=lambda *_: True,
    options=None,
    **kw,
):
    """功能名：发起单轮预览。
    适用条件：使用测试持有人的隔离内存账本。
    子功能：允许替换时钟、许可、预算和通道。
    不适用条件：不记录采用结果。
    """
    cue = activation.Cue(OWNER, EVENT, message, channels, **kw)
    return activation.route(
        e, cue, now=now, authorize=authorize, permit=permit, **(options or {})
    )


class ActivationTests(unittest.TestCase):
    def test_calendar(self):
        """功能名：核对日历生效范围和原文。
        适用条件：周一登记周日的约定。
        子功能：检查前一天、当天、过时、重复和不相关轮次。
        不适用条件：不评价生成回答。
        """
        e = start(msg())
        self.assertEqual(ask(e).status, "no_match")
        ident = agree(e)
        head = e.store.read().head
        for now in (AT - timedelta(days=1), DUE + timedelta(seconds=1)):
            self.assertFalse(ask(e, now=now).payload)
        self.assertFalse(ask(e, "午餐吃什么").payload)
        x = ask(e)
        data = json.loads(x.payload)
        self.assertFalse(data["action_authorized"])
        self.assertEqual(data["detail"]["at"], DUE.isoformat())
        self.assertEqual([s["id"] for s in data["evidence"]["sources"]], [ident, "m"])
        self.assertIn(TEXT, x.payload)
        self.assertEqual(ask(e), x)
        self.assertEqual(
            ask(e, now=AT + timedelta(minutes=2), seen=(x.marker,)).status, "duplicate"
        )
        self.assertEqual(e.store.read().head, head)

    def test_parser(self):
        """功能名：限定单条消息的时间语法。
        适用条件：相对日期使用发言日。
        子功能：拒绝转述、晚到、备选、含混、否定和拼接消息。
        不适用条件：不覆盖所有中文表达。
        """
        for body in (
            "今天八点见面",
            "明天八点见面",
            "明天上午八点或九点见面",
            "她说明天上午八点碰头",
            "明天上午八点见面吗",
            "明天上午八点见面，取消",
            "助手：明天上午八点见面",
            "约好明天14:60见面",
            "也许明天上午八点见面",
            "明天上午八点半左右见面",
            "别记录，明天上午八点见面",
        ):
            with self.subTest(body=body):
                e = start(msg(body=body))
                self.assertIsNone(
                    appointment.propose(
                        e.snapshot(Horizon(MON, MON)), event=EVENT, message_id="m"
                    )
                )
        for phrase, hour, minute in (
            ("明天上午九点半", 9, 30),
            ("明天14:05", 14, 5),
            ("明晚七点", 19, 0),
        ):
            e = start(msg(body=phrase + "集合"))
            p = appointment.propose(
                e.snapshot(Horizon(MON, MON)), event=EVENT, message_id="m"
            )
            self.assertEqual(p.due, datetime(2026, 10, 6, hour, minute, tzinfo=ZONE))
            self.assertIsNone(
                appointment.propose(
                    e.snapshot(Horizon(AT, AT)), event=EVENT, message_id="m"
                )
            )

    def test_review_binding(self):
        """功能名：核对复核范围。
        适用条件：本机持有人已选原话。
        子功能：阻断偷换题名、跨事项和过期账本。
        不适用条件：摘要不作凭据。
        """
        e = start(msg())
        args = {"event": EVENT, "message_id": "m", "title": "见面"}
        p = owner(e, "propose_appointment", **args)
        self.assertEqual(
            owner(e, "propose_appointment", **(args | {"event": "别处"}))["status"],
            "unknown",
        )
        for changes in ({"title": "吃饭"}, {"replace_id": "m"}):
            with self.assertRaisesRegex(Rejected, "proposal"):
                owner(
                    e,
                    "confirm_appointment",
                    **(args | changes),
                    fingerprint=p["fingerprint"],
                    token="try",
                )
        old = e.store.read().head
        agree(e)
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            ask(e, options={"expected": old})

    def test_reschedule(self):
        """功能名：核验改期和结案。
        适用条件：旧约定已经采用。
        子功能：显式指定替换对象，核对版本、原话与重复抑制。
        不适用条件：不凭同名改写。
        """
        e = start(msg(), msg("r", "改到这周日上午九点见面"))
        prior = agree(e)
        old = ask(e)
        with self.assertRaisesRegex(Rejected, "appointment"):
            agree(e, "r")
        new = agree(e, "r", replace_id=prior)
        x = ask(e, seen=(old.marker,))
        self.assertNotIn(TEXT, x.payload)
        self.assertEqual(
            json.loads(x.payload)["detail"]["at"], DUE.replace(hour=9).isoformat()
        )
        e.submit(
            (Change("close", new),),
            expected=e.store.read().head,
            token="done",
            known=AT,
        )
        self.assertFalse(ask(e).payload)

    def test_governance(self):
        """功能名：核验原件失效与停用。
        适用条件：承诺已登记。
        子功能：撤回、归档、取消、停用都不再建议。
        不适用条件：不测试物理擦除。
        """
        for op, target in (("withdraw", "m"), ("archive", "m"), ("withdraw", None)):
            e = start(msg())
            ident = agree(e)
            partial = Engine(e.store, OWNER, builtins().subset(("library", "contacts")))
            self.assertFalse(ask(partial).payload)
            e.submit(
                (Change(op, target or ident),),
                expected=e.store.read().head,
                token="stop",
                known=AT,
            )
            self.assertFalse(ask(e).payload)

    def test_quiet(self):
        """功能名：在读取前响应静默。
        适用条件：日程已登记。
        子功能：验证未启用、当轮否定、取消和宿主禁止。
        不适用条件：聊天中的取消字样不直接修改账本。
        """
        e = start(msg())
        agree(e)
        with patch.object(e, "snapshot", side_effect=AssertionError):
            for text in (
                "早啊，今天别再提醒我",
                "早安，取消见面",
                "今天不用提醒我",
                "今天不要再提那个安排",
            ):
                self.assertEqual(ask(e, text).status, "quiet")
            self.assertEqual(ask(e, silent=True).status, "quiet")
            self.assertEqual(ask(e, channels=()).status, "quiet")
            self.assertEqual(ask(e, authorize=lambda *_: 1).status, "denied")

    def test_permit(self):
        """功能名：逐组重验许可。
        适用条件：预览须连同来源一起交付。
        子功能：拒绝半组、交付前撤权和计量期间账本换版。
        不适用条件：不推断持有人的真实身份。
        """
        e = start(msg())
        ident = agree(e)
        self.assertEqual(
            ask(e, permit=lambda c, k, refs: "m" not in refs).status, "denied"
        )
        for name in ("permit", "authorize"):
            answers = iter([True, False])
            self.assertEqual(
                ask(e, **{name: lambda *_, values=answers: next(values)}),
                activation.Preview("denied"),
            )

        def replace(_):
            """功能名：模拟计量时换版。
            适用条件：当前承诺尚未结案。
            子功能：结案并返回合成令牌数。
            不适用条件：不测量实际分词。
            """
            e.submit(
                (Change("close", ident),),
                expected=e.store.read().head,
                token="closed",
                known=AT,
            )
            return 1

        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            ask(e, options={"count_tokens": replace})

    def test_budget(self):
        """功能名：整包计量。
        适用条件：已确定候选和必要来源。
        子功能：比较准确字节边界、令牌不足和缺计量器。
        不适用条件：合成计量不代表真实模型。
        """
        e = start(msg())
        agree(e)
        x = ask(e)
        self.assertEqual(x.bytes_used, len(x.payload.encode()))
        self.assertEqual(ask(e, options={"max_bytes": x.bytes_used}), x)
        for limit in (
            {"max_bytes": x.bytes_used - 1},
            {"max_tokens": 1, "count_tokens": lambda s: 2},
        ):
            self.assertEqual(ask(e, options=limit).status, "budget")
        self.assertEqual(ask(e, options={"max_tokens": 1}).status, "meter_unavailable")

    def test_work(self):
        """功能名：工作续接优先于问候。
        适用条件：工作有任务、说明和排期。
        子功能：检查等待与就绪，只在就绪时显示下一步。
        不适用条件：不派发任务。
        """
        for wait in (None, "等样张"):
            e = start(
                Note("g", "library", "goal", "印刷", "打样", EVENT, MON, "origin")
            )
            owner(
                e,
                "save_plan",
                target="g",
                previous=None,
                settings={"day": "2026-10-11", "owner": "甲"},
                token="plan",
            )
            owner(
                e,
                "pin_work",
                event=EVENT,
                target="g",
                previous=None,
                brief={
                    "purpose": "避免重印",
                    "next": "查色差",
                    "wait": wait,
                    "needs": [],
                    "candidates": [],
                },
                token="pin",
            )
            x = ask(e, "早啊，继续", ("work", "calendar"))
            self.assertEqual(x.channel, "work")
            row = json.loads(x.payload)["detail"]
            self.assertEqual(row["next"], None if wait else "查色差")
            self.assertEqual(row["wait"], wait)
            self.assertEqual(json.loads(ask(e).payload)["detail"]["kind"], "plan")

    def test_owner_preview(self):
        """功能名：检查本机接口的同日排序。
        适用条件：两个不同时间的约定同时有效。
        子功能：优先最早一项，采用后显示另一项，多个通道仍只返回一组。
        不适用条件：不评估打扰感。
        """
        e = start(msg(), msg("b", "约好这周日上午十点集合"))
        agree(e, "b")
        agree(e)
        data = {
            "action": "preview_turn",
            "event": EVENT,
            "channels": ["calendar", "work"],
            "message": "早安",
        }
        head = e.store.read().head
        first = run(e, data, expected=head, now=AT)
        second = run(e, data | {"seen": [first["marker"]]}, expected=head, now=AT)
        self.assertEqual(json.loads(first["payload"])["detail"]["at"], DUE.isoformat())
        self.assertEqual(
            json.loads(second["payload"])["detail"]["at"],
            DUE.replace(hour=10).isoformat(),
        )
        self.assertEqual(e.store.read().head, head)

    def test_associate(self):
        """功能名：沿允许的事项追查唯一线索。
        适用条件：话题和连接由持有人指定。
        子功能：排除未允许的连接、歧义及桥接正文泄漏。
        不适用条件：不把线索提升为本事项证明。
        """
        bridge = msg(body="不应发出", tags=("印刷", "制版"))
        target = Note("c", "library", "claim", "雨天", "注意防潮", "印刷", MON, "claim")
        other = Note("o", "library", "claim", "雨天", "另有要求", "制版", MON, "claim2")
        e = start(bridge, target, other)
        args = {
            "message": "雨天怎么办",
            "channels": ("association",),
            "topics": ("雨天",),
        }
        self.assertFalse(ask(e, **args).payload)
        x = ask(e, related=("印刷",), **args)
        self.assertIn("注意防潮", x.payload)
        self.assertNotIn("不应发出", x.payload)
        self.assertEqual(json.loads(x.payload)["detail"]["via"], ["m"])
        self.assertEqual(ask(e, related=("印刷", "制版"), **args).status, "ambiguous")
        self.assertFalse(
            ask(
                e, related=("印刷",), permit=lambda c, k, r: "m" not in r, **args
            ).payload
        )
