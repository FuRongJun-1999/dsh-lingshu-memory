"""以独立期待检查缺口、答复引用与周报，使用合成账户。"""

from datetime import timedelta, timezone
from unittest import TestCase

from test_experience import EVENT, NOW, browse, example, request, submit, write
from test_experience_governance import approved

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Horizon, Note, Rejected, Scope
from lingshu.kernel.ledger import canonical
from lingshu.studio.session import Session


def gap(kind="tool_error", evidence=None):
    """功能名：构造一项合成问题。
    适用条件：已选定缺口类型。
    子功能：可附一份发现依据。不适用条件：收集真实错误记录。
    """
    return dict(kind=kind, title="工具复查", detail="持续显示无响应", evidence=evidence)


def put(s, key, *, event=EVENT, body="合成回执", occurred=None):
    """功能名：登记一份版本明确的证据。
    适用条件：独立内存账本。
    子功能：记录来源和可替换的发生时间。不适用条件：宣称工具已执行。
    """
    n = Note(
        key,
        "diary",
        "event",
        "记录 " + key,
        body,
        event,
        occurred or s.now(),
        "source-" + key,
    )
    submit(s, Change("add", note=n))


def current(s, task, **args):
    """功能名：固定查看时版本。
    适用条件：发起只读操作。
    子功能：执行后核对账本未变。不适用条件：掩盖并发变动。
    """
    head = s.store.read().head
    response = request(s, task, head=head, **args)
    if head != s.store.read().head:
        raise AssertionError("读取时改写了记录")
    return response


class ReportCases(TestCase):
    def setUp(self):
        """功能名：重建独立测试时钟。
        适用条件：各读数互不干扰。
        子功能：固定一个星期一。不适用条件：推断用户的实际时区。
        """
        self.now = NOW
        self.s = Session(MemoryStore(Scope("studio", "owner")), clock=lambda: self.now)

    def test_gap_kinds(self):
        """功能名：验收六，三个问题分两类保留。
        适用条件：两项错误和一项功能请求。
        子功能：核对未知类型、伪造结果、令牌重放、跨事项引用与事实隔离。
        不适用条件：替用户开工单。
        """
        s = self.s
        put(s, "other", event="其他")
        for bad in (gap("bug"), gap(evidence="other"), dict(gap(), status="resolved")):
            with self.assertRaises(Rejected):
                write(s, "gap", bad)
        for n, kind in enumerate(
            ("tool_error", "outdated_knowledge", "missing_feature")
        ):
            options = dict(head=s.store.read().head, token=f"gap-{n}")
            write(s, "gap", gap(kind), **options)
            self.assertTrue(write(s, "gap", gap(kind), **options)["duplicate"])
        self.assertEqual(browse(s, "gaps", "errors")["total"], 2)
        self.assertEqual(browse(s, "gaps", "FEATURE_REQUESTS")["total"], 1)
        self.assertEqual(browse(s, "gaps", event="其他")["total"], 0)
        self.assertFalse(s.engine().snapshot(Horizon(NOW, NOW)).readable(EVENT))

    def test_resolve_and_reopen(self):
        """功能名：验收六，结案必须有后续依据，依据失效后回到待核。
        适用条件：持有人先登记问题，后看到实际复验结果。
        子功能：拒绝同件、补录旧凭证与重复结案，复查撤回和停用。
        不适用条件：自动判断任意结果语义。
        """
        s = self.s
        put(s, "issue")
        write(s, "gap", gap(evidence="issue"))
        (initial,) = browse(s, "gaps")["items"]
        data = dict(id=initial["id"], evidence="issue", result="已恢复")
        put(s, "past", occurred=NOW - timedelta(days=1))
        for key in ("issue", "past", "missing"):
            with self.assertRaises(Rejected):
                write(s, "resolve", dict(data, evidence=key))
        put(s, "later")
        write(s, "resolve", dict(data, evidence="later"))
        (closed,) = browse(s, "gaps")["items"]
        self.assertEqual(closed["status"], "resolved")
        put(s, "duplicate")
        with self.assertRaises(Rejected):
            write(s, "resolve", dict(data, id=closed["id"], evidence="duplicate"))
        self.assertEqual(closed["resolution"]["source"]["source"], "source-later")
        submit(s, Change("withdraw", "later"))
        (reopened,) = browse(s, "gaps")["items"]
        self.assertEqual(reopened["status"], "recheck")
        self.assertNotIn("已恢复", canonical(reopened))
        self.assertNotIn("source-later", canonical(reopened))
        put(s, "again")
        write(s, "resolve", dict(data, id=reopened["id"], evidence="again"))
        self.assertEqual(browse(s, "gaps")["items"][0]["status"], "resolved")
        s.enabled = ("library",)
        self.assertFalse(browse(s, "gaps")["items"])
        s.enabled = ("library", "diary")
        submit(s, Change("withdraw", "issue"))
        self.assertFalse(browse(s, "gaps")["items"])

    def test_explicit_reply(self):
        """功能名：验收七，只引回答者点选过的原件。
        适用条件：三个命中按逆序选两件。
        子功能：逐件核对原文和出处，不写答复，不接受重复、跨事项与过期清单。
        不适用条件：判断回答者是否读懂原文。
        """
        s = self.s
        for key in ("one", "two", "three"):
            put(s, key)
        self.assertEqual(browse(s, "sources")["total"], 3)
        ids = ["three", "one"]
        opened = current(s, "originals", ids=ids)
        self.assertEqual([r["id"] for r in opened["originals"]], ids)
        reply = current(s, "reply", ids=ids, response="我使用了这两条。")
        self.assertEqual([x["id"] for x in reply["references"]], ids)
        self.assertEqual(
            reply["rendered"],
            "我使用了这两条。\n\n本次引用\n[1] 记录 three · 日记 · three · 第 3 版 · 来源 source-three\n[2] 记录 one · 日记 · one · 第 1 版 · 来源 source-one",
        )
        self.assertNotIn("source-two", canonical(reply))
        put(s, "foreign", event="其他")
        with self.assertRaises(Rejected):
            request(s, "reply", head=reply["head"], ids=ids, response="重放")
        submit(s, Change("withdraw", "one"))
        for selected in (
            ids,
            [],
            ["two", "two"],
            ["two", "foreign"],
            "two",
            ["two", "missing"],
        ):
            with self.assertRaises(Rejected):
                current(s, "reply", ids=selected, response="不完整")
        s.enabled = ("library",)
        with self.assertRaises(Rejected):
            current(s, "originals", ids=["two"])

    def test_no_false_citations(self):
        """功能名：验收七，控制记录和超额材料不产生引用。
        适用条件：存在争议、规则、草稿与过长文本。
        子功能：拒绝不合格引用和截断交付。不适用条件：测模型输出。
        """
        s = self.s
        rule = approved(s)
        submit(
            s,
            Change(
                "add",
                note=Note(
                    "doubt",
                    "diary",
                    "event",
                    "检查",
                    "有疑问",
                    EVENT,
                    NOW,
                    "caller",
                    against=("after-0",),
                ),
            ),
        )
        for key in ("before-0", "after-0", "doubt", rule):
            with self.assertRaises(Rejected):
                current(s, "reply", ids=[key], response="待核")
        keys = [f"large-{i}" for i in range(3)]
        for key in keys:
            put(s, key, body="文" * 16000)
        with self.assertRaisesRegex(Rejected, "citation_budget"):
            current(s, "originals", ids=keys)

    def test_week_actions(self):
        """功能名：验收七，本周按获知时间统计事件，不把管理记录当成新增记忆。
        适用条件：两个星期边界、一条补录、反复归档和恢复。
        子功能：人工归档单列，撤回、停用和其他事项不显示。普通换版不计纠正。
        不适用条件：推断旧备份中已删除的总量。
        """
        s = self.s
        monday = NOW.replace(hour=0, tzinfo=timezone(timedelta(hours=9)))
        self.now = monday - timedelta(seconds=1)
        put(s, "past")
        submit(s, Change("archive", "past"))
        self.now = monday
        put(s, "late", occurred=monday - timedelta(days=20))
        example(s, 1)
        example(s, 2, op="change")
        put(s, "other", event="其他")
        write(s, "gap", gap())
        for op in ("archive", "restore", "archive"):
            submit(s, Change(op, "late"))
        week = current(s, "week")["week"]
        self.assertEqual(week["start"], monday.isoformat())
        self.assertEqual(
            [
                week[k]
                for k in (
                    "added",
                    "corrected",
                    "downgraded",
                    "archived",
                    "rule_archives",
                )
            ],
            [3, 1, 0, 2, 0],
        )
        submit(s, Change("withdraw", "before-1"))
        self.assertEqual(current(s, "week")["week"]["corrected"], 0)
        s.enabled = ("library",)
        self.assertEqual(current(s, "week")["week"]["added"], 0)
        s.enabled = ("library", "diary")
        self.now = monday + timedelta(days=7)
        self.assertEqual(current(s, "week")["week"]["archived"], 0)

    def test_week_crossings(self):
        """功能名：验收七，周报区分层级变化和已有库存。
        适用条件：引用、时钟推进，无计时后台。
        子功能：重复读不重复计，恢复使用保留本周的归档变动，早先分层不滚进下周。
        不适用条件：推测未登记的实际使用。
        """
        s = self.s
        rule = approved(s)
        self.now = NOW + timedelta(days=30)
        self.assertEqual(current(s, "week")["week"]["downgraded"], 1)
        self.now += timedelta(days=7)
        self.assertEqual(current(s, "week")["week"]["downgraded"], 0)
        self.now = NOW + timedelta(days=90)
        self.assertEqual(current(s, "week")["week"]["rule_archives"], 1)
        self.now += timedelta(seconds=1)
        write(s, "rule_use", dict(rule=rule, basis="本次盘点"))
        w = current(s, "week")["week"]
        self.assertEqual((w["archived"], w["rule_archives"], w["uses"]), (1, 1, 1))
        self.assertEqual(w, current(s, "week")["week"])
        self.now += timedelta(days=1)
        self.assertEqual(current(s, "week")["week"]["archived"], 0)
        self.now += timedelta(days=29)
        self.assertEqual(current(s, "week")["week"]["downgraded"], 1)
