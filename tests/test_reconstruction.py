"""以原话、当前字段和实际提醒分别验收多条消息的重建。"""

import json
import unittest
from datetime import datetime, timedelta

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Engine, Horizon, Note, Rejected, Scope
from lingshu.kernel.ledger import canonical
from lingshu.plugins import activation, reconstruction
from lingshu.plugins.planning_rules import ZONE
from lingshu.plugins.search import builtins
from lingshu.workflow import run

SCOPE = Scope("demo", "owner")
EVENT = "日常"
BASE = datetime(2026, 11, 2, 9, tzinfo=ZONE)
MON = BASE.replace(hour=15)
TUE = BASE.replace(day=3, hour=7)
WED = BASE.replace(day=4, hour=8)
LINE = "书展明天上午九点集合"
NEW = "书展改到后天上午十点集合"
ARGS = {"event": EVENT, "message_id": "m1"}


def line(i, body, *, event=EVENT, at=None, **attrs):
    """功能名：构造合成消息。
    适用条件：已知发言次序。
    子功能：支持另选事项、时刻与原件性质。
    不适用条件：不读取用户资料。
    """
    return Note(
        f"m{i}",
        "diary",
        "message",
        "原话",
        body,
        event,
        at or BASE + timedelta(minutes=i),
        f"source{i}",
        **attrs,
    )


def append(e, *items, known=MON):
    """功能名：按提交顺序追加原件或治理动作。
    适用条件：内存模拟中的当前时刻。
    子功能：允许迟到的原话，固定每批版本。
    不适用条件：不模拟并发写入。
    """
    log = e.store.read()
    e.submit(
        tuple(
            Change("add", note=item) if isinstance(item, Note) else item
            for item in items
        ),
        expected=log.head,
        known=known,
        token="batch" + str(len(log.commits)),
    )


def start(*items):
    """功能名：建立项目内存账本。
    适用条件：原件均已在周一获知。
    子功能：启用原有三个部件。
    不适用条件：不借用其他测试状态。
    """
    e = Engine(MemoryStore(SCOPE), SCOPE, builtins())
    append(e, *items)
    return e


def review(e, *, now=MON, **options):
    """功能名：用本机预览入口复原。
    适用条件：选定首条日期消息。
    子功能：核对只读性。
    不适用条件：不直接写入。
    """
    head = e.store.read().head
    result = run(
        e, ARGS | {"action": "reconstruct_event"} | options, expected=head, now=now
    )
    assert head == e.store.read().head
    return result


def agree(e, *, now=MON, **options):
    """功能名：确认一组复核通过的原件。
    适用条件：合成持有人已选择本次目标。
    子功能：保留变更回执。
    不适用条件：不允许越过复核摘要。
    """
    r = review(e, now=now, **options)
    log = e.store.read()
    return run(
        e,
        ARGS
        | options
        | {
            "action": "confirm_event",
            "token": "ack" + str(len(log.commits)),
            "fingerprint": r["fingerprint"],
        },
        expected=log.head,
        now=now,
    )


def wake(e, when=TUE, permit=lambda *_: True, **opts):
    """功能名：模拟宿主在问候时调阅日历。
    适用条件：已允许当前事项。
    子功能：使用正常的按组许可和预算。
    不适用条件：不生成对话。
    """
    return activation.route(
        e,
        activation.Cue(SCOPE, EVENT, "早上好", ("calendar",)),
        now=when,
        authorize=lambda *_: True,
        permit=permit,
        **opts,
    )


class ReconstructionTests(unittest.TestCase):
    def test_unnamed(self):
        """功能名：从时地相符的原话中找出未点名活动。
        适用条件：两条消息分属不同日期，第二条补齐人物与活动。
        子功能：复核逐项来源，排除旁支，确认前无提醒，确认后整组计量。
        不适用条件：不推断活动正式开始时刻。
        """
        e = start(
            line(1, "约好这周日早上八点在东门碰头"),
            line(2, "我跟阿林约了去画展，早上八点在南门碰头"),
        )
        self.assertEqual(review(e)["status"], "incomplete")
        append(
            e, line(3, "我跟小安约了去科普展，早上八点在东门碰头", at=TUE), known=TUE
        )
        r = review(e, now=TUE)
        self.assertEqual(
            (r["activity"], r["person"], r["place"]), ("科普展", "小安", "东门")
        )
        self.assertEqual(r["sources"]["day"], ["m1"])
        self.assertEqual(r["sources"]["person"], ["m3"])
        self.assertEqual(r["sources"]["clock"], ["m1", "m3"])
        self.assertNotIn("画展", str(r))
        sun = TUE.replace(day=8)
        self.assertFalse(wake(e, sun).payload)
        ident = agree(e, now=TUE)["ids"][0]
        payload = json.loads(wake(e, sun).payload)
        self.assertEqual(
            {s["id"] for s in payload["evidence"]["sources"]}, {ident, "m1", "m3"}
        )
        self.assertEqual(
            wake(e, sun, permit=lambda c, k, ids: "m3" not in ids).status, "denied"
        )
        self.assertEqual(wake(e, sun, max_bytes=32).status, "budget")

    def test_split(self):
        """功能名：按重复题名合并日期、钟点和地点。
        适用条件：用三条原话补齐一件事。
        子功能：验证相对日始终按发言日计算。
        不适用条件：不跨越不相关事项。
        """
        e = start(
            line(1, "明天去书展"),
            line(2, "书展上午九点半集合"),
            line(3, "书展集合地点是北门"),
        )
        r = review(e, now=TUE)
        self.assertEqual(r["due"], "2026-11-03T09:30:00+08:00")
        self.assertEqual(
            [r["sources"][k] for k in ("day", "clock", "place")],
            [["m1"], ["m2"], ["m3"]],
        )
        self.assertEqual(review(e, now=TUE.replace(hour=10))["status"], "unknown")

    def test_time_line(self):
        """功能名：验证不同阶段的提醒与证据。
        适用条件：先确认原计划，再获知改期与取消。
        子功能：新线索立即暂停旧提醒，明确换版后只按新时间提醒，取消后不恢复。
        不适用条件：未授权时不自动修改计划。
        """
        e = start(line(1, LINE))
        first = agree(e)["ids"][0]
        self.assertEqual(wake(e).status, "suggest")
        append(e, line(2, NEW))
        self.assertEqual(wake(e).status, "blocked")
        self.assertIsNone(review(e)["operation"])
        r = review(e, replace_id=first)
        self.assertEqual((r["state"], r["operation"]), ("rescheduled", "change"))
        self.assertEqual(r["sources"]["day"], ["m2"])
        self.assertEqual([t["id"] for t in r["timeline"]], ["m1", "m2"])
        second = agree(e, replace_id=first)["ids"][0]
        self.assertFalse(wake(e).payload)
        self.assertEqual(
            json.loads(wake(e, WED).payload)["detail"]["at"],
            "2026-11-04T10:00:00+08:00",
        )
        append(e, line(3, "书展活动取消"))
        self.assertFalse(wake(e, WED).payload)
        r = review(e, replace_id=second)
        self.assertEqual(
            (r["state"], r["operation"], r["due"]), ("cancelled", "close", None)
        )
        self.assertEqual(r["sources"]["state"], ["m3"])
        agree(e, replace_id=second)
        append(e, Change("withdraw", "m3"))
        self.assertIsNone(review(e)["operation"])
        self.assertFalse(wake(e, WED).payload)

    def test_not_cancelled(self):
        """功能名：区分取消活动、取消提醒和否定句。
        适用条件：已有一条明确安排。
        子功能：拒绝短名误匹配、取消附属对象、否定、疑问和转述。
        不适用条件：不代表覆盖全部中文语法。
        """
        for body in (
            "书展未取消",
            "书展没有取消，还是照常",
            "书展取消了吗",
            "书展不用取消",
            "书展不能取消",
            "书展别再取消",
            "取消书展的闹钟",
            "书展取消提醒",
            "书展取消报名",
            "书展的顺风车取消了",
            "旧书展取消了",
            "科普书展改到后天上午十点",
            "听说书展取消了",
        ):
            with self.subTest(body=body):
                e = start(line(1, LINE))
                agree(e)
                append(e, line(2, body))
                self.assertEqual(review(e, topics=["书展"])["state"], "planned")
                self.assertEqual(wake(e).status, "suggest")

    def test_ambiguity(self):
        """功能名：遇到不唯一的对应关系时停止。
        适用条件：同名分场、同地异事或互相矛盾的新证据。
        子功能：拒绝任意选一条，不能沿用旧的错时提醒。
        不适用条件：不猜省略主语的改期。
        """
        for second in (
            "书展后天上午十点集合",
            "书展取消，可以再约吗",
            "书展没有取消，改到后天上午十点",
            "书展推迟一天",
            "书展取消，改到后天上午十点",
        ):
            with self.subTest(text=second):
                e = start(line(1, LINE))
                agree(e)
                append(e, line(2, second))
                self.assertIn(review(e)["status"], ("ambiguous", "incomplete"))
                self.assertFalse(wake(e).payload)
        e = start(
            line(1, "明天上午九点北门集合"),
            line(2, "书展上午九点北门集合"),
            line(3, "画展上午九点北门集合"),
        )
        self.assertEqual(review(e)["status"], "ambiguous")
        e = start(
            line(1, LINE),
            line(2, NEW),
            line(3, "书展改到明天上午十点集合", at=BASE + timedelta(minutes=2)),
        )
        self.assertEqual(review(e)["reason"], "order")

    def test_late(self):
        """功能名：分别按发生和获知时刻回放。
        适用条件：取消原话迟到一天。
        子功能：同一适用时刻只调整已知截止。
        不适用条件：不按今天的知识覆盖当时视图。
        """
        e = start(line(1, LINE))
        append(e, line(2, "书展取消了"), known=TUE)
        for known, state in ((MON, "planned"), (TUE, "cancelled")):
            result = reconstruction.reconstruct(e.snapshot(Horizon(TUE, known)), **ARGS)
            self.assertEqual(result["state"], state)
        self.assertIsNone(review(e, now=TUE)["operation"])

    def test_visibility(self):
        """功能名：排除不合格的字段来源。
        适用条件：同一个词出现在多个事项或不同来源。
        子功能：检查转述、冲突、静默、跨事项、停用、归档和换版。
        不适用条件：不从语气判真实身份。
        """
        for action in (
            Change("archive", "m2"),
            Change("withdraw", "m2"),
            Change(
                "correct",
                "m2",
                line(6, "书展集合地点是南门", at=BASE + timedelta(minutes=2)),
            ),
            Change("add", note=line(6, "位置存疑", against=("m2",))),
        ):
            e = start(
                line(1, LINE),
                line(2, "书展集合地点是北门"),
                line(3, "书展集合地点是西门", event="他人"),
                line(4, "书展集合地点是南门", origin="retold"),
                line(5, "不要记录，书展集合地点是东门"),
            )
            self.assertEqual(review(e)["place"], "北门")
            agree(e)
            self.assertNotIn("西门", wake(e).payload)
            restricted = Engine(e.store, SCOPE, builtins().subset(("contacts",)))
            self.assertFalse(wake(restricted).payload)
            append(e, action)
            self.assertFalse(wake(e).payload)

    def test_binding(self):
        """功能名：检查摘要、目标和预算。
        适用条件：仅持有人端能确认。
        子功能：验证词表变化、旧摘要、错误目标、重复登记与字节边界。
        不适用条件：不验证生产身份。
        """
        e = start(line(1, LINE), line(2, "画展明天上午十点集合"))
        r = review(e)
        limit = len(canonical(r).encode())
        self.assertEqual(review(e, max_bytes=limit), r)
        self.assertEqual(review(e, max_bytes=limit - 1), {"status": "budget"})
        opts = {
            "action": "confirm_event",
            "fingerprint": r["fingerprint"],
            "token": "confirm",
        }
        head = e.store.read().head
        with self.assertRaisesRegex(Rejected, "proposal"):
            run(e, ARGS | opts | {"topics": ["书展"]}, expected=head, now=MON)
        other = agree(e, message_id="m2")["ids"][0]
        with self.assertRaisesRegex(Rejected, "event_target"):
            review(e, replace_id=other)
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            run(e, ARGS | opts, expected=head, now=MON)
        agree(e)
        with self.assertRaisesRegex(Rejected, "proposal"):
            agree(e)

    def test_limit(self):
        """功能名：禁止从截断的候选池中选优。
        适用条件：消息超长或约定需要超过单条路径容量。
        子功能：分别触发单条长度和整组来源上限。
        不适用条件：不测量系统吞吐上限。
        """
        e = start(line(1, LINE), line(2, "甲" * 4001))
        self.assertEqual(review(e), {"status": "limit"})
        e = start(*(line(i, LINE) for i in range(1, 34)))
        self.assertEqual(review(e), {"status": "limit"})
