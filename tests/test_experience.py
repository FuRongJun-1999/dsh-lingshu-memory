"""本机复盘的三道独立验收。所有账户和材料均为合成。"""

from datetime import UTC, datetime, timedelta
from unittest import TestCase
from uuid import uuid4

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Horizon, Note, Rejected, Scope
from lingshu.kernel.ledger import canonical
from lingshu.studio.session import Session

EVENT = "整理书目"
NOW = datetime(2026, 1, 12, 9, tzinfo=UTC)


def request(s, task, event=EVENT, **params):
    """功能名：从工作台读一次经验。
    适用条件：当前合成会话。
    子功能：带上会话配置和事项。不适用条件：更换主体。
    """
    return s.request(
        dict(
            op="experience",
            event=event,
            config=s.config,
            params=dict(task=task, **params),
        )
    )


def browse(s, section, query="", **fields):
    """功能名：查询一页经验。
    适用条件：默认第一页或显式指定页码。
    子功能：复用工作台分页请求。不适用条件：绕过原件检查。
    """
    return request(
        s,
        "board",
        section=section,
        query=query,
        offset=fields.pop("offset", 0),
        **fields,
    )


def write(s, task, data, *, token=None, head=None, event=EVENT):
    """功能名：模拟用户明确提交。
    适用条件：内存或临时目录中的个人库。
    子功能：指定头和令牌，可重复提交。
    不适用条件：实际审批。
    """
    return s.request(
        dict(
            op="experience_edit",
            event=event,
            config=s.config,
            params=dict(
                head=head or s.store.read().head,
                token=token or uuid4().hex,
                task=task,
                data=data,
            ),
        )
    )


def submit(s, *edits):
    """功能名：提交原件版本。
    适用条件：同一测试项目。
    子功能：按当前时钟和头版本提交。不适用条件：直接造已核状态。
    """
    return s.engine().submit(
        edits, token=uuid4().hex, expected=s.store.read().head, known=s.now()
    )


def example(s, n, event=EVENT, op="correct"):
    """功能名：创建一次纠错或普通改版。
    适用条件：原件与更正同一事项，来源可定位。
    子功能：写入两个独立版本，返回新版号。不适用条件：猜测正文意图。
    """
    prior, ident = f"before-{n}", f"after-{n}"
    start = ("diary", "event", f"第 {n} 册")
    end = (event, s.now(), f"receipt-{n}")
    submit(s, Change("add", note=Note(prior, *start, "千克", *end)))
    submit(s, Change(op, prior, Note(ident, *start, "克", *end)))
    return ident


def review(target, **options):
    """功能名：填一份合成三段表单。
    适用条件：调用者提供版本编号。
    子功能：用可区分的关键词核查命中字段。不适用条件：将猜测当事实。
    """
    return (
        dict(
            target=target,
            topic="核对重量",
            when="新书入库",
            context="称重台",
            reflection="也许是眼花",
            lesson="登记前复核秤的单位",
        )
        | options
    )


def three(s):
    """功能名：创建一份真实触发的阈值候选。
    适用条件：空测试库。
    子功能：三次独立更正，初次取回待审清单。不适用条件：自行确认。
    """
    for n in range(3):
        write(s, "record", review(example(s, n)))
    return browse(s, "pending")["items"][0]


def decision(s, draft, state="promoted"):
    """功能名：核对即将裁定的原文。
    适用条件：待审记录可打开。
    子功能：指明是哪个候选、教训与预览摘要。不适用条件：发起真实审批。
    """
    ref = dict(id=draft["id"], selection=draft["selection"])
    packet = request(s, "preview", head=s.store.read().head, **ref)
    return dict(
        **ref, fingerprint=packet["fingerprint"], basis="逐本核对过记录", state=state
    )


class ReviewCases(TestCase):
    def setUp(self):
        """功能名：建立隔离合成库。
        适用条件：每个用例独占一个库。
        子功能：提供可推进的会话时钟。不适用条件：现役用户。
        """
        self.now = NOW
        self.s = Session(
            MemoryStore(Scope("demo-project", "user")), clock=lambda: self.now
        )

    def test_distinct_corrections(self):
        """功能名：验收一，按真实纠正、事项与场合累计。
        适用条件：混入改版、另一场合和同令牌重放。
        子功能：两次无候选，第三次仅提名一条，第四次不重提。
        不适用条件：统计查阅或偏好强度。
        """
        s = self.s
        for n in range(2):
            ident = example(s, n)
            packet = dict(head=s.store.read().head, token=f"record-{n}")
            self.assertFalse(write(s, "record", review(ident), **packet)["duplicate"])
            self.assertTrue(write(s, "record", review(ident), **packet)["duplicate"])
            with self.assertRaises(Rejected):
                write(s, "record", review(ident))
        write(s, "record", review(example(s, "next", op="change")))
        write(s, "record", review(example(s, "off"), when="馆外"))
        self.assertEqual(browse(s, "pending")["total"], 0)
        write(s, "record", review(example(s, 3)))
        (first,) = browse(s, "pending")["items"]
        self.assertEqual(first["reason"], "threshold")
        self.assertEqual(len(first["members"]), 3)
        self.assertEqual(first["entries"][0]["corrections"], 3)
        self.assertEqual(browse(s, "promoted")["total"], 0)
        write(s, "record", review(example(s, 4)))
        self.assertEqual(browse(s, "pending")["total"], 1)
        self.assertEqual(browse(s, "lessons")["items"][0]["corrections"], 4)

    def test_derived(self):
        """功能名：验收二，按教训搜索并回查原话。
        适用条件：已有一项复盘。
        子功能：反思和背景不作命中词，原件与前像分别呈现，派生记录不能作证。
        不适用条件：重建撤回的内容。
        """
        s = self.s
        current = example(s, 1)
        write(s, "record", review(current))
        for word in ("眼花", "称重台"):
            self.assertEqual(browse(s, "lessons", word)["total"], 0)
        (row,) = browse(s, "lessons", "复核秤")["items"]
        self.assertEqual(row["channel"], "derived")
        self.assertEqual([x["id"] for x in row["lineage"]], ["before-1", current])
        record = request(s, "source", head=s.store.read().head, id=current)
        self.assertEqual((record["before"]["body"], record["body"]), ("千克", "克"))
        v = s.engine().snapshot(Horizon(NOW, NOW))
        self.assertEqual(v.readable(EVENT), {current})
        self.assertNotIn(row["id"], v.editions)
        with self.assertRaises(Rejected):
            write(s, "record", review(row["id"]))
        with self.assertRaises(Rejected):
            write(s, "record", review(current, state="promoted"))

    def test_manual_and_rejected(self):
        """功能名：验收三，手工单条提名和驳回。
        适用条件：同一条教训在另一份资料中再次出现。
        子功能：拒绝重复提名，保留驳回依据，不产生规则。
        不适用条件：重写旧裁定。
        """
        s = self.s
        write(s, "record", review(example(s, 1)))
        one = browse(s, "lessons")["items"][0]
        write(s, "nominate", {"id": one["id"]})
        (pending,) = browse(s, "pending")["items"]
        info = decision(s, pending, "rejected")
        write(s, "decide", info)
        self.assertEqual(browse(s, "promoted")["total"], 0)
        (rejected,) = browse(s, "rejected")["items"]
        self.assertEqual(
            (rejected["predecessor"], rejected["destination"]), (pending["id"], None)
        )
        for i in (2, 3):
            write(s, "record", review(example(s, i)))
        self.assertEqual(browse(s, "pending")["total"], 0)
        other = browse(s, "lessons")["items"][0]
        with self.assertRaises(Rejected):
            write(s, "nominate", {"id": other["id"]})
        with self.assertRaises(Rejected):
            write(s, "decide", info)

    def test_promote_and_replay(self):
        """功能名：验收三，精确核对、晋升与重放。
        适用条件：两窗口检查同一草稿。
        子功能：错摘要、改去向和旧版本均拒绝，可回查人工决定，重读不扩权。
        不适用条件：自动发布或执行规则。
        """
        s = self.s
        pending = three(s)
        head = s.store.read().head
        info = decision(s, pending)
        with self.assertRaises(Rejected):
            write(s, "decide", dict(info, fingerprint="x"))
        with self.assertRaises(Rejected):
            write(s, "decide", dict(info, destination="system"))
        self.now += timedelta(seconds=20)
        settings = dict(token="decision", head=head)
        write(s, "decide", info, **settings)
        self.assertTrue(write(s, "decide", info, **settings)["duplicate"])
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            write(s, "decide", dict(info, state="rejected"), head=head)
        (rule,) = browse(s, "promoted")["items"]
        self.assertEqual(
            (rule["destination"], rule["basis"]), ("library/rules", info["basis"])
        )
        self.assertEqual(rule["proof"], info["fingerprint"])
        self.assertEqual(rule["predecessor"], pending["id"])
        self.assertNotIn(
            rule["id"], s.engine().snapshot(Horizon(self.now, self.now)).readable(EVENT)
        )
        self.assertEqual(browse(s, "pending")["total"], 0)

    def test_holds(self):
        """功能名：验收一至三，复盘不能跨事项或在证据撤回后交付。
        适用条件：已取得一份审批预览。
        子功能：撤回旧版后拒绝继续使用待审结果，其他事项不读到只言片语。
        不适用条件：抹去已交付的内容。
        """
        s = self.s
        draft = three(s)
        info = decision(s, draft)
        self.assertNotIn("眼花", canonical(browse(s, "lessons", event="其他")))
        with self.assertRaises(Rejected):
            write(s, "record", review("after-1"), event="其他")
        submit(s, Change("withdraw", "before-1"))
        self.assertEqual(browse(s, "pending")["total"], 0)
        self.assertEqual(browse(s, "lessons")["total"], 2)
        with self.assertRaises(Rejected):
            write(s, "decide", info)

    def test_offline(self):
        """功能名：检查停用、暂停和复盘撤下时的隔离。
        适用条件：完整预演后启用范围变小。
        子功能：核对仅留图书馆时不显示日记复盘，复盘本身可撤下。
        不适用条件：对资料目录提供用户认证。
        """
        s = self.s
        pending = three(s)
        write(s, "decide", decision(s, pending))
        s.enabled = ("library",)
        self.assertFalse(browse(s, "promoted")["items"])
        self.assertFalse(browse(s, "lessons")["items"])
        s.enabled = ("library", "diary")
        lesson = browse(s, "lessons")["items"][0]
        write(s, "withdraw", {"id": lesson["id"]})
        self.assertFalse(browse(s, "promoted")["items"])
        s.paused = True
        with self.assertRaisesRegex(Rejected, "paused"):
            browse(s, "lessons")

    def test_time_and_binding(self):
        """功能名：原件到期或换选教训必须重新核对。
        适用条件：用户已在一份预览上查看依据，头版本未变。
        子功能：无写入地重算资格，验证重放标记和错选拦截。
        不适用条件：用当前时间推断过去如何决策。
        """
        from lingshu.plugins.catalog_records import decode

        s = self.s
        cut = NOW + timedelta(minutes=1)
        submit(
            s,
            Change(
                "add",
                note=Note(
                    "brief",
                    "diary",
                    "event",
                    "临时盘点",
                    "单位为克",
                    EVENT,
                    NOW,
                    "note",
                    until=cut,
                ),
            ),
        )
        write(s, "record", review("brief"))
        (lesson,) = browse(s, "lessons")["items"]
        view = s.engine().snapshot(Horizon(NOW, NOW))
        data = decode(view.scope, view.controls[0])
        self.assertEqual((data["channel"], data["lineage"]), ("derived", ["brief"]))
        write(s, "nominate", dict(id=lesson["id"]))
        (candidate,) = browse(s, "pending")["items"]
        proof = decision(s, candidate)
        before = request(s, "stamp")
        self.now = cut
        after = request(s, "stamp")
        self.assertEqual(before["head"], after["head"])
        self.assertNotEqual(before["availability"], after["availability"])
        self.assertEqual(after["pending"], 0)
        with self.assertRaises(Rejected):
            write(s, "decide", proof)
        self.assertFalse(browse(s, "promoted")["items"])

    def test_alternative(self):
        """功能名：对同类纠正的不同解释逐条裁定。
        适用条件：三个教训措辞不完全相同。
        子功能：拒绝偷换选择，采纳后撤回原件立即停止展示。
        不适用条件：合并为自动执行规则。
        """
        s = self.s
        for n in range(3):
            write(s, "record", review(example(s, n), lesson=f"先看第 {n} 行"))
        (pending,) = browse(s, "pending")["items"]
        first = pending["members"][0]
        with self.assertRaises(Rejected):
            write(s, "decide", dict(decision(s, pending), selection=first))
        picked = dict(pending, selection=first)
        info = decision(s, picked)
        write(s, "decide", info)
        (rule,) = browse(s, "promoted", "第 0 行")["items"]
        self.assertEqual(rule["selection"], first)
        self.assertEqual(browse(s, "promoted", "第 2 行")["total"], 0)
        submit(s, Change("withdraw", "after-2"))
        self.assertEqual(browse(s, "promoted")["total"], 0)
