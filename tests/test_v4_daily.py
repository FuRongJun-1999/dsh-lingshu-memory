"""单人格待批修正、人物卡与状态的日常操作回归。"""
from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from lingshu.adapters.instance import catalog, open_instance
from lingshu.adapters.persona_read import routes
from lingshu.kernel import Horizon, Rejected
from lingshu.plugins.network import Network
from lingshu.persona import Persona


class DailyTests(TestCase):
    def setUp(self):
        """功能名：隔开助手和桌面。适用条件：独立临时实例。
        子功能：使用两个独立连接和合成工作。不适用条件：不连接个人资料库。
        """
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.api = Persona(open_instance(self.root, create=True))
        self.desk = Persona(open_instance(self.root))
        self.who = self.api.agent("identity", {"task": "装裱"})["conversation"]
        self.note = dict(conversation=self.who, title="集合点", content="古籍室北门", request_id="first")

    def test_cancel_and_resubmit(self):
        """功能名：取消放错位置的申请，批准正确的一条。适用条件：默认人类批准。
        子功能：重开、重复、回执冲突、旧按钮和审计逐项复核。不适用条件：不允许取消成为审批。
        """
        start = self.api.store.read().head
        old = dict(self.note, area="common")
        a = self.api.agent("remember", old)
        first, = self.desk.pending("")["pending"]
        cancel = dict(conversation=self.who, target=a["id"], pending_only=True, request_id="cancel")
        response = self.api.agent("forget", cancel)
        self.assertEqual(response, dict(status="cancelled", id=a["id"]))
        self.assertEqual(self.desk.decide(first["id"], first["stamp"], True), response)
        fresh = Persona(open_instance(self.root))
        self.assertEqual(fresh.agent("remember", old), response)
        self.assertEqual(fresh.agent("forget", cancel), response)
        self.assertEqual(fresh.agent("forget", dict(cancel, request_id="again")), response)
        with self.assertRaisesRegex(Rejected, "request_conflict"):
            fresh.agent("remember", dict(self.note, request_id="cancel"))
        self.assertEqual(fresh.pending("")["pending"], [])
        self.assertEqual(fresh.store.read().head, start)
        self.assertEqual(fresh.agent("recall", dict(conversation=self.who, query="集合点"))["status"], "unknown")
        with catalog(fresh.store) as db:
            self.assertEqual(db.execute("SELECT state,actor,draft FROM requests").fetchall(),
                             [("cancelled", "requester", None)])
            self.assertEqual(db.execute("SELECT ref FROM decisions WHERE action='cancel_request'").fetchall(),
                             [(a["id"],)])
        b = fresh.agent("remember", dict(self.note, area="work", request_id="correct"))
        item, = self.desk.pending("")["pending"]
        self.assertEqual((item["id"], item["area"]), (b["id"], "work"))
        self.assertEqual(self.desk.decide(item["id"], item["stamp"], True)["status"], "saved")
        self.assertEqual([r["id"] for r in self.desk.dashboard()["records"]], [b["id"]])

    def test_cancel_belongs_to_one_session_and_job(self):
        """功能名：核对待批取消的归属。适用条件：同工作新聊天、换工作或停用。
        子功能：未知编号和他人申请同样拒绝，暂停及无效凭据不能改变队列。不适用条件：不枚举他人申请。
        """
        row, = self.desk.dashboard()["conversations"]
        rid = self.api.agent("remember", self.note)["id"]
        cancel = dict(conversation=self.who, target=rid, pending_only=True)
        peer = self.api.agent("identity", dict(task="装裱", resume=True))["conversation"]
        for data, reason in ((dict(cancel, conversation=peer), "not_pending"), (dict(cancel, target="absent"), "not_pending"),
                             (dict(cancel, pending_only=1), "arguments"), (dict(cancel, pending_only="true"), "arguments"),
                             (dict(cancel, accept=True), "arguments")):
            with self.assertRaisesRegex(Rejected, reason):
                self.api.agent("forget", data)
        _, enabled, version = self.desk.settings()
        version = self.desk.configure(True, enabled, version)
        with self.assertRaisesRegex(Rejected, "paused"):
            self.api.agent("forget", cancel)
        self.desk.configure(False, enabled, version)
        self.desk.local("correct", dict(sid=row["sid"], expected=row["job"], task="古籍编目"))
        with self.assertRaisesRegex(Rejected, "not_pending"):
            self.api.agent("forget", cancel)
        current = next(c for c in self.desk.dashboard()["conversations"] if c["sid"] == row["sid"])
        self.desk.local("revoke", dict(sid=row["sid"], expected=current["job"]))
        with self.assertRaisesRegex(Rejected, "conversation"):
            self.api.agent("forget", cancel)
        self.assertEqual(self.desk.pending(), {"count": 1})

    def test_decision_wins_and_cancel_never_withdraws(self):
        """功能名：人工先裁决与中途改权限。适用条件：批准、拒绝或待批修改。
        子功能：取消只针对申请，原件的撤回依旧需要按当前权限处理。不适用条件：不能在完全访问下误删已批准记忆。
        """
        for approval in (False, True):
            a = self.api.agent("remember", dict(self.note, request_id=f"submit-{approval}"))
            row, = self.desk.dashboard()["pending"]
            self.desk.decide(a["id"], row["stamp"], approval)
            with self.assertRaisesRegex(Rejected, "not_pending"):
                self.api.agent("forget", dict(conversation=self.who, target=a["id"], pending_only=True))
        ordinary = dict(conversation=self.who, target=a["id"])
        for tool, args in (("update_memory", dict(ordinary, title="改期", content="周日")),
                           ("reflect", dict(conversation=self.who, basis=[a["id"]], title="经验", content="集合", condition="值班")),
                           ("forget", ordinary)):
            change = self.api.agent(tool, args)
            self.assertEqual(change["status"], "pending")
            self.assertEqual(self.api.agent("forget", dict(ordinary, target=change["id"], pending_only=True))["status"],
                             "cancelled")
        self.desk.switch("full", 0)
        with self.assertRaisesRegex(Rejected, "not_pending"):
            self.api.agent("forget", dict(ordinary, pending_only=True))
        self.assertEqual([r["id"] for r in self.desk.dashboard()["records"]], [a["id"]])
        self.assertEqual(self.desk.pending(), {"count": 0})
        self.assertEqual(self.api.agent("forget", ordinary)["status"], "saved")
        self.assertEqual(self.desk.dashboard()["records"], [])

    def people(self):
        """功能名：核对真实人物目录。适用条件：已打开本机工作台实例。
        子功能：解码人物页和普通记忆各自的实际索引。不适用条件：不从回执推断建卡成功。
        """
        now = datetime.now(UTC)
        return Network(Persona(open_instance(self.root)).engine.snapshot(Horizon(now, now))).people

    def test_person_distinct_from_contacts(self):
        """功能名：新建、修改后批准与重放同名卡。适用条件：默认审批，切换完全访问后提交第二张。
        子功能：校验原卡号、工作来源、姓名、备注、别名与普通联系人互不替代。不适用条件：不赋予模型人物页读取权限。
        """
        params = dict(conversation=self.who, part="person", name="沈青", caption="古籍修复师",
                      aliases=["青师傅"], request_id="person1")
        first = self.api.agent("remember", params)
        self.assertEqual((first["status"], first["part"]), ("pending", "person"))
        self.assertNotIn("person_id", first)
        self.assertEqual(self.people(), {})
        pending, = self.desk.dashboard()["pending"]
        self.assertEqual(pending["data"], dict(part="person", name="沈青", caption="古籍修复师", aliases=["青师傅"]))
        for edits in (dict(previous="other"), dict(part="contacts"), dict(content="替换"),
                      dict(aliases=["沈青"]), dict(caption=self.who)):
            with self.assertRaises(Rejected):
                self.desk.decide(first["id"], pending["stamp"], True, edits)
        self.assertFalse(self.people())
        self.desk.decide(first["id"], pending["stamp"], True, dict(caption="纸张修复", aliases=["小沈", "青师傅"]))
        saved = Persona(open_instance(self.root)).agent("remember", params)
        self.assertEqual((saved["status"], saved["id"]), ("saved", first["id"]))
        card = self.people()[saved["person_id"]]
        self.assertEqual((card["name"], card["caption"], card["aliases"]), ("沈青", "纸张修复", ("小沈", "青师傅")))
        assigned = routes(self.api.store, self.api.store.read())[saved["person_id"]]
        self.assertEqual((assigned.name, assigned.actor), ("装裱", "edited"))
        self.assertEqual(self.desk.dashboard()["records"], [])
        self.assertEqual(self.api.agent("recall", dict(conversation=self.who, query="沈青", cross=True))["items"], [])
        self.desk.switch("full", 0)
        other = dict(params, caption="装帧", request_id="person2")
        second = self.api.agent("remember", other)
        self.assertEqual(second, self.api.agent("remember", other))
        self.assertNotEqual(second["person_id"], saved["person_id"])
        self.assertEqual(set(self.people()), {saved["person_id"], second["person_id"]})
        with self.assertRaisesRegex(Rejected, "stale_target"):
            self.api.agent("forget", dict(conversation=self.who, target=second["person_id"]))
        contact = self.api.agent("remember", dict(self.note, part="contacts", title="沈青"))
        self.assertEqual(contact["part"], "contacts")
        self.assertNotIn("person_id", contact)
        self.assertEqual([r["id"] for r in self.desk.dashboard()["records"]], [contact["id"]])
        self.assertEqual(len(self.people()), 2)

    def test_person_fields_and_permissions(self):
        """功能名：核对人物卡申请限制。适用条件：字段错、会话无效、部件停用、中断和拒绝。
        子功能：验证错误不会降级成联系人记录，审批时重验权限，取消后没有人物卡。不适用条件：不支持关系或改卡。
        """
        base = dict(conversation=self.who, part="person", name="江澄")
        for patch in (dict(name=""), dict(name="张"*49), dict(aliases=["江澄"]), dict(caption=self.who),
                      dict(aliases=["ab", "AB"]), dict(aliases=[str(i) for i in range(13)]), dict(aliases=["张"*49]),
                      dict(aliases="其他"), dict(caption="修"*65), dict(previous="old"), dict(source_date="2018-04-01"),
                      dict(title="联系人", content="新建"), dict(area="common"), dict(part="contacts"),
                      dict(conversation="a"*64), dict(approve=True)):
            with self.subTest(fields=list(patch)), self.assertRaises(Rejected):
                self.api.agent("remember", dict(base, **patch))
        self.assertEqual(self.desk.pending(), dict(count=0))
        item = self.api.agent("remember", base)
        row, = self.desk.pending("")["pending"]
        _, enabled, version = self.desk.settings()
        version = self.desk.configure(False, ("diary",), version)
        with self.assertRaisesRegex(Rejected, "disabled"):
            self.api.agent("remember", base)
        with self.assertRaisesRegex(Rejected, "disabled"):
            self.desk.decide(item["id"], row["stamp"], True)
        self.desk.configure(False, enabled, version)
        self.desk.decide(item["id"], row["stamp"], False)
        pending = self.api.agent("remember", base)
        self.api.agent("forget", dict(conversation=self.who, target=pending["id"], pending_only=True))
        self.assertEqual(self.desk.pending(), dict(count=0))
        self.assertEqual(self.people(), {})
        self.assertEqual(self.desk.dashboard()["records"], [])
