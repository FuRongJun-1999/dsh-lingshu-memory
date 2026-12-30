"""用合成会话核对标准 MCP 与工作台的同一份计划。"""
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from lingshu.adapters.instance import open_instance
from lingshu.kernel import Rejected
from lingshu.persona import Persona
from lingshu.plugins import planner


class PlanTests(TestCase):
    def setUp(self):
        """功能名：分开模拟助手和持有人。适用条件：新建临时实例。
        子功能：生成一个独立聊天和待用任务。不适用条件：不接入日常配置。
        """
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.api = Persona(open_instance(self.root, create=True))
        self.owner = Persona(open_instance(self.root))
        self.chat = self.api.agent("identity", {"task": "排印样书"})["conversation"]
        self.plan = dict(conversation=self.chat, part="plan", title="样书校对", content="先确认页码", request_id="proof")

    def board(self, action="planner", **data):
        """功能名：从计划页的入口读写。适用条件：已创建临时实例。
        子功能：提交时沿用当前版本，读取时按编号对照。不适用条件：不从题名推断归属。
        """
        result = planner.run(self.owner.engine, action, data, expected=self.owner.store.read().head,
                             now=datetime.now(UTC))
        return {item["id"]: item for item in result["items"]} if action == "planner" else result

    def find(self, **kwargs):
        """功能名：核对实际召回。适用条件：默认查询合成题名。
        子功能：按需要切换会话或范围，保留完整结果。不适用条件：不直接读取数据库。
        """
        return self.api.agent("recall", {"conversation": self.chat, "query": self.plan["title"], **kwargs})

    def test_same_goal_survives_edit_retry_reopen_and_scheduling(self):
        """功能名：提交一次并由持有人排期。适用条件：默认人类批准。
        子功能：待批不可读，编辑后核对同一任务、重试和重开，保存安排后不能借订正或撤回丢掉排期。
        不适用条件：批准不代表事实核准或已安排提醒。
        """
        first = self.api.agent("remember", self.plan)
        rid = first["id"]
        self.assertEqual(first, dict(id=rid, status="pending", part="plan"))
        self.assertEqual(self.api.agent("remember", self.plan), first)
        self.assertEqual(self.board(), {})
        self.assertEqual(self.find(), {"status": "pending", "items": [], "truncated": False, "scope": "current"})
        draft, = self.owner.dashboard()["pending"]
        self.assertEqual((draft["id"], draft["data"]["part"], draft["area"]), (rid, "plan", "work"))
        for edits in ({"part": "library"}, {"title": "分\n行"}):
            with self.assertRaises(Rejected):
                self.owner.decide(rid, draft["stamp"], True, edits)
        saved = self.owner.decide(rid, draft["stamp"], True, {"content": "核对页码\n复查目录"})
        self.assertEqual(saved, dict(first, status="saved"))
        self.assertEqual(self.api.agent("remember", self.plan), saved)
        self.owner = Persona(open_instance(self.root))
        self.api = Persona(open_instance(self.root))
        row, = self.board().values()
        self.assertEqual((row["id"], row["kind"], row["status"]), (rid, "goal", "pending"))
        self.assertIsNone(row["settings"]["day"])
        item, = self.find()["items"]
        self.assertEqual((item["id"], item["part"], item["use"], item["saved_by"]), (rid, "plan", "incomplete", "edited"))
        self.assertEqual(item["content"], "核对页码\n复查目录")
        self.board("save_plan", token="schedule", target=rid, previous=None,
                   settings={"day": "2032-06-03", "owner": "甲"})
        for name, extra in (("update_memory", {"title": "偷换", "content": "说明"}), ("forget", {})):
            with self.assertRaisesRegex(Rejected, "protected"):
                self.api.agent(name, dict(conversation=self.chat, target=rid, **extra))
        current, = self.board().values()
        self.assertEqual(current["settings"]["day"], "2032-06-03")
        self.assertEqual(current["settings"]["owner"], "甲")
        self.assertEqual(self.find()["items"], [item])
        self.assertEqual(self.owner.pending()["count"], 0)

    def test_full_mode_respects_plan_scope_and_keeps_notes_distinct(self):
        """功能名：检查计划与普通知识的分类及可见性。适用条件：本机选择完全访问。
        子功能：分别存入会话、工作、共同及普通记录，核对原窗口、续接、另开与主动跨查。
        不适用条件：不能从题名猜计划、把工作当共同或跨工作读取私有记录。
        """
        self.owner.switch("full", 0)
        ids = {}
        for area in ("session", "work", "common"):
            answer = self.api.agent("remember", dict(self.plan, area=area, request_id=area))
            self.assertEqual((answer["part"], answer["status"]), ("plan", "saved"))
            ids[area] = answer["id"]
        note = self.api.agent("remember", dict(self.plan, part="library", request_id="ordinary"))
        self.assertEqual(set(self.board()), set(ids.values()))
        self.assertEqual({item["id"]: item["part"] for item in self.find()["items"]},
                         {**{k: "plan" for k in ids.values()}, note["id"]: "library"})
        other = self.api.agent("identity", {"task": "版面"})["conversation"]
        resume = self.api.agent("identity", {"task": "排印样书", "resume": True})["conversation"]
        for who, cross, visible in [(self.chat, False, set(ids.values())),
                                    (resume, False, {ids["work"], ids["common"]}),
                                    (other, False, {ids["common"]}),
                                    (other, True, {ids["work"], ids["common"]})]:
            actual = self.find(conversation=who, cross=cross)["items"]
            self.assertEqual({i["id"] for i in actual if i["part"] == "plan"}, visible)
        self.assertEqual(self.owner.pending()["count"], 0)

    def test_inactive_cancelled_disabled_and_invalid_plans_do_not_leak(self):
        """功能名：验证拒绝路径。适用条件：默认审批的临时实例。
        子功能：拒绝非法日期、题名与凭据，核对取消、拒绝、停用部件、恢复和会话停用的审批重验。
        不适用条件：未保存的计划不能进入日历、召回或旧申请的自动批准流程。
        """
        for fields in ({"title": "两\n行"}, {"title": " 空格"}, {"source_date": "2032-06-01"},
                       {"due": "2032-06-01"}, {"content": self.chat}, {"area": "agent"}):
            with self.assertRaises(Rejected):
                self.api.agent("remember", dict(self.plan, **fields))
        self.assertEqual(self.owner.pending()["count"], 0)
        first = self.api.agent("remember", self.plan)
        self.api.agent("forget", dict(conversation=self.chat, target=first["id"], pending_only=True))
        self.assertEqual(self.api.agent("remember", self.plan)["status"], "cancelled")
        second = self.api.agent("remember", dict(self.plan, request_id="reject"))
        self.owner.decide(second["id"], self.owner.dashboard()["pending"][0]["stamp"], False)
        pending = self.api.agent("remember", dict(self.plan, request_id="review"))
        row, = self.owner.dashboard()["pending"]
        _, enabled, version = self.owner.settings()
        subset = tuple(x for x in enabled if x != "library")
        version = self.owner.configure(False, subset, version)
        with self.assertRaisesRegex(Rejected, "disabled"):
            self.api.agent("remember", dict(self.plan, request_id="extra"))
        with self.assertRaisesRegex(Rejected, "disabled"):
            self.owner.decide(pending["id"], row["stamp"], True)
        self.owner.configure(False, enabled, version)
        only, = self.owner.dashboard()["conversations"]
        self.owner.local("revoke", dict(sid=only["sid"], expected=only["job"]))
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.owner.decide(pending["id"], row["stamp"], True)
        self.assertEqual(self.board(), {})
        self.assertEqual(self.owner.dashboard()["records"], [])
