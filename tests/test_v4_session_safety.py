"""工作台和 AI 共用独立临时实例。永不装入在用的个人配置。"""
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from lingshu.adapters.instance import open_instance
from lingshu.kernel import Change, Note, Rejected
from lingshu.persona import Persona


class SessionSafetyTests(TestCase):
    def setUp(self):
        """功能名：建立两个合成会话。适用条件：隔离的新实例。
        子功能：分别打开工作台和服务。不适用条件：不同步日常助手。
        """
        folder = self.enterContext(TemporaryDirectory())
        self.path = Path(folder)
        self.host = Persona(open_instance(self.path, create=True))
        self.desk = Persona(open_instance(self.path))
        self.one = self.host.agent("identity", {"task": "花园"})["conversation"]
        self.two = self.host.agent("identity", {"task": "旅行"})["conversation"]

    def post(self, **extra):
        """功能名：建立样本。适用条件：已分配测试窗口。
        子功能：仅覆盖指定字段。不适用条件：不得传入真实内容。
        """
        return self.host.agent("remember", {"conversation": self.one, "title": "种植", "content": "兰花", **extra})

    def test_credentials_rejected_without_losing_checksums(self):
        """功能名：验证已签发的私密值不能入库。适用条件：两档权限及有效载荷。
        子功能：覆盖题文、条件、身份、编辑和订正，允许普通摘要。不适用条件：不测试真实账号。
        """
        ordinary = sha256(b"public synthetic file").hexdigest()
        first = self.post(content=ordinary)
        ticket, = self.desk.dashboard()["pending"]
        with self.assertRaisesRegex(Rejected, "private_value"):
            self.desk.decide(first["id"], ticket["stamp"], True, {"content": self.one})
        self.assertEqual(self.desk.batch([ticket], True)[0]["status"], "saved")
        title = "来自我自己的模拟样本"
        for mode in ("ask", "full"):
            if mode == "full":
                self.desk.switch("full", 0)
            for field in ("title", "content"):
                with self.subTest(mode=mode, field=field), self.assertRaisesRegex(Rejected, "private_value"):
                    self.post(area="common", **{field: "测试" + self.one + "尾"})
            with self.assertRaisesRegex(Rejected, "private_value"):
                self.host.agent("identity", {"task": self.one})
            with self.assertRaisesRegex(Rejected, "private_value"):
                self.host.agent("update_memory", dict(conversation=self.one, target=first["id"],
                                                      title=title, content=self.two.upper()))
            with self.assertRaisesRegex(Rejected, "private_value"):
                self.host.agent("reflect", dict(conversation=self.one, basis=[first["id"]],
                                                title=title, content="普通文本", condition=self.one))
        self.assertEqual(self.desk.dashboard()["pending"], [])
        item, = self.host.agent("recall", dict(conversation=self.one, query="种植"))["items"]
        self.assertEqual(item["content"], ordinary)

    def test_private_material_across_fields(self):
        """功能名：拒绝含本机私密值的草稿。适用条件：两份一次性合成身份。
        子功能：单项、交界、本人长片段、批准修改及旧件交付。普通摘要仍可用。
        不适用条件：不使用真实凭据，不对任意编码或分次片段做完整性承诺。
        """
        for label, title, body in [
                ("format", "核对", " ".join(self.two[i:i+8] for i in range(0, 64, 8))),
                ("joint", self.two[:32], self.two[32:]),
                ("piece", "核对", self.one[16:48]),
                ("joint-normalized", self.two[:31].upper(), "\u200b" + self.two[31:])]:
            with self.subTest(label=label), self.assertRaisesRegex(Rejected, "private_value"):
                self.post(title=title, content=body, area="common")
        self.assertFalse(self.desk.dashboard()["pending"])
        valid = self.post(title="公开", content=sha256(b"release").hexdigest())
        ticket, = self.desk.dashboard()["pending"]
        with self.assertRaisesRegex(Rejected, "private_value"):
            self.desk.decide(valid["id"], ticket["stamp"], True, {"title": self.two[:29], "content": self.two[29:]})
        self.assertEqual(self.desk.batch([ticket], True)[0]["status"], "saved")
        now = datetime.now(UTC)
        old = Note("before", "diary", "message", "历史材料", "-".join((self.two[:32], self.two[32:])),
                   "本机", now, "test")
        self.desk.engine.submit((Change("add", note=old),), expected=self.desk.store.read().head,
                                known=now, token="fixture")
        self.assertFalse(self.host.agent("recall", dict(conversation=self.one, query="历史材料"))["items"])
        self.assertEqual(self.desk.store.read().commits[-1].changes[0].note, old)

    def test_session_changes_require_the_writer_lock(self):
        """功能名：纠正与停用不得越过正在进行的提交。适用条件：同一目录的两个独立对象。
        子功能：串行持有写入锁模拟占用，确认操作未生效，释放后重试并核验旧申请。
        不适用条件：不并发压测，不模拟异常断电。
        """
        from lingshu.adapters.durability import LockBusyError
        from unittest.mock import patch
        self.post()
        for command in ("correct", "revoke"):
            before = self.desk.dashboard()
            row = next(i for i in before["conversations"] if i["name"] != "旅行")
            args = dict(sid=row["sid"], expected=row["job"])
            if command == "correct":
                args["task"] = "校对"
            with self.host.store.lock, patch.object(self.desk.store.lock, "_timeout_s", 0.01):
                with self.assertRaises(LockBusyError):
                    self.desk.local(command, args)
            self.assertEqual(self.desk.dashboard()["conversations"], before["conversations"])
            self.desk.local(command, args)
            self.assertEqual(self.desk.batch(before["pending"], True)[0]["status"], "blocked")
        self.assertFalse(self.desk.dashboard()["records"])

    def test_reflection_correction_checks_original_and_effective_text(self):
        """功能名：订正经验时原申请和最终正文都要核对。适用条件：经验已含不可替换的条件。
        子功能：核对两档权限、修改后批准、原始草稿、合法订正及条件沿用。不适用条件：不传真实会话内容。
        """
        self.desk.switch("full", 0)
        original = self.post()
        note = self.host.agent("reflect", dict(conversation=self.one, basis=[original["id"]],
                                                title="养护", content="室内", condition="冬季"))
        old = self.host.store.read().head
        args = dict(conversation=self.one, target=note["id"], title="养护")
        text = "移到暖房\n\n适用条件　"
        for mode in ("full", "ask"):
            if mode == "ask":
                self.desk.switch("ask", 1)
            with self.subTest(mode=mode), self.assertRaisesRegex(Rejected, "private_value"):
                self.host.agent("update_memory", dict(args, content=text + self.two))
            self.assertEqual(self.desk.dashboard()["pending"], [])
            self.assertEqual(self.host.store.read().head, old)
        row = self.host.agent("update_memory", dict(args, content=text + "临时"))
        pending, = self.desk.dashboard()["pending"]
        with self.assertRaisesRegex(Rejected, "private_value"):
            self.desk.decide(row["id"], pending["stamp"], True, {"content": text + self.one})
        self.assertEqual(self.desk.dashboard()["pending"], [pending])
        self.assertEqual(self.desk.batch([pending], True)[0]["status"], "saved")
        saved, = self.host.agent("recall", dict(conversation=self.one, query="养护"))["items"]
        self.assertEqual(saved["content"], text + "冬季")

    def test_chat_code_is_for_display_only(self):
        """功能名：同一工作中辨认聊天。适用条件：多个窗口在同一秒明确续接。
        子功能：核对工作台、待批、改归属、重开和停用，标记不能用来恢复或停用窗口。
        不适用条件：不以时间、工作名或标记确认人的身份。
        """
        sessions = [self.host.agent("identity", dict(task="花园", resume=True)) for _ in range(3)]
        self.assertEqual(len({item["chat_code"] for item in sessions}), 3)
        rows = self.desk.dashboard()["conversations"]
        for item in sessions:
            code = item["chat_code"]
            self.assertRegex(code, r"^[A-F0-9]{4}-[A-F0-9]{4}-[A-F0-9]{4}$")
            match, = (row for row in rows if row["chat_code"] == code)
            self.assertEqual(match["sid"], sha256(item["conversation"].encode("ascii")).hexdigest())
            with self.assertRaisesRegex(Rejected, "conversation"):
                self.host.agent("identity", {"conversation": code})
            with self.assertRaisesRegex(Rejected, "arguments"):
                self.desk.local("revoke", {"sid": code, "expected": match["job"]})
        who = sessions[-1]["conversation"]
        self.post(conversation=who)
        row, = self.desk.pending("")["pending"]
        self.assertEqual(row["chat_code"], code)
        self.assertNotIn(who, str(row))
        self.desk.local("correct", dict(sid=match["sid"], expected=match["job"], task="绿植"))
        reopened = Persona(open_instance(self.path))
        self.assertEqual(reopened.agent("identity", dict(conversation=who))["chat_code"], code)
        moved, = (item for item in self.desk.dashboard()["conversations"] if item["chat_code"] == code)
        self.assertEqual(moved["name"], "绿植")
        self.desk.local("revoke", dict(sid=moved["sid"], expected=moved["job"]))
        with self.assertRaisesRegex(Rejected, "conversation"):
            reopened.agent("identity", dict(conversation=who))
        original, = self.desk.dashboard()["pending"]
        self.assertTrue(original["inactive"])
        self.assertEqual((original["chat_code"], original["task"]), (code, "花园"))
        self.assertEqual(self.desk.batch([original], True)[0]["status"], "blocked")

    def test_stop_is_local_and_persistent(self):
        """功能名：停用后旧连接、重开和旧待批一并失效。适用条件：工作台确认旧归属。
        子功能：检查旧记录保留及新窗口独立。不适用条件：不能影响其他窗口和权限。
        """
        self.post(area="session")
        self.desk.batch(self.desk.dashboard()["pending"], True)
        self.post()
        info = self.desk.dashboard()
        old = next(c for c in info["conversations"] if c["name"] == "花园")
        args = dict(sid=old["sid"], expected=old["job"])
        with self.assertRaises(Rejected):
            self.host.agent("revoke", args)
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.desk.local("revoke", dict(args, expected="stale"))
        self.assertEqual(self.desk.local("revoke", args)["status"], "revoked")
        self.assertEqual(self.desk.dashboard()["records"], info["records"])
        self.assertNotEqual(self.desk.batch(info["pending"], True)[0]["status"], "saved")
        for app in (self.host, Persona(open_instance(self.path))):
            for op, body in [("identity", {}), ("recall", {"query": "种植"}),
                             ("remember", {"title": "条目", "content": "测试"})]:
                with self.assertRaisesRegex(Rejected, "conversation"):
                    app.agent(op, dict(conversation=self.one, **body))
            self.assertEqual(app.agent("identity", dict(conversation=self.two))["task"], "旅行")
        with self.assertRaises(Rejected):
            self.desk.local("correct", dict(args, task="重新分配"))
        fresh = self.host.agent("identity", {"task": "继续花园"})["conversation"]
        self.assertNotEqual(fresh, self.one)
        self.assertFalse(self.host.agent("recall", dict(conversation=fresh, query="种植"))["items"])
        with self.assertRaisesRegex(Rejected, "private_value"):
            self.post(conversation=fresh, content=self.one)

    def test_old_record_never_exports_a_credential(self):
        """功能名：验证历史材料的返回边界。适用条件：本机旧记录仍在。
        子功能：源记录不改，按已知凭据阻止交付。不适用条件：不读取其他实例。
        """
        now = datetime.now(UTC)
        note = Note("older", "diary", "message", "合成旧件", self.one, "合成", now, "test")
        self.desk.engine.submit((Change("add", note=note),), expected=self.desk.store.read().head,
                                known=now, token="fixture")
        result = self.host.agent("recall", dict(conversation=self.one, query="合成旧件"))
        self.assertEqual(len(result["items"]), 0)
        self.assertEqual(self.desk.store.read().commits[0].changes[0].note, note)
        self.post(title="合成旧件", content="可查证的说明")
        self.desk.batch(self.desk.dashboard()["pending"], True)
        for count in (1, 4):
            visible, = self.host.agent("recall", dict(conversation=self.one, query="合成旧件", limit=count))["items"]
            self.assertEqual(visible["content"], "可查证的说明")
            self.assertFalse(visible.get("needs_check"))

    def test_plain_name_is_not_proof_of_continuation(self):
        """功能名：同名隔离和明确续接。适用条件：旧工作存在已批准记录。
        子功能：新窗口隔离、重开、歧义与本机选择均按实际归属验证。不适用条件：不靠名称猜私有窗口。
        """
        self.post()
        self.desk.batch(self.desk.dashboard()["pending"], True)
        active = self.host.agent("identity", {"task": "花园", "resume": True})
        self.assertEqual(active["reason"], "resume")
        self.assertEqual(len(self.host.agent("recall", dict(conversation=active["conversation"], query="种植"))["items"]), 1)
        other = self.host.agent("identity", {"task": "花园"})
        self.assertEqual(other["reason"], "separate")
        self.assertNotEqual(other["task"], "花园")
        self.assertFalse(self.host.agent("recall", dict(conversation=other["conversation"], query="种植"))["items"])
        self.post(conversation=other["conversation"], content="水仙")
        self.desk.batch(self.desk.dashboard()["pending"], True)
        ambiguous = self.host.agent("identity", {"task": "继续花园"})
        self.assertEqual(ambiguous["reason"], "ambiguous")
        query = dict(conversation=ambiguous["conversation"], query="种植")
        self.assertFalse(self.host.agent("recall", query)["items"])
        state = self.desk.dashboard()
        row = next(c for c in state["conversations"] if c["reason"] == "ambiguous")
        target = next(c for c in state["conversations"] if c["reason"] == "separate")
        choice = dict(sid=row["sid"], expected=row["job"], target=target["job"])
        with self.assertRaises(Rejected):
            self.host.agent("correct", choice)
        self.desk.local("correct", choice)
        item, = Persona(open_instance(self.path)).agent("recall", query)["items"]
        self.assertEqual(item["content"], "水仙")
        self.assertFalse(item.get("needs_check"))
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.desk.local("correct", choice)

    def test_picking_a_job_leaves_no_empty_duplicate(self):
        """功能名：点选工作后忽略空的临时归属。适用条件：临时工作尚无记录或待办。
        子功能：以后明确续接可直达，已调整的临时名可重新使用。不适用条件：不能忽略已有申请的工作。
        """
        other = self.host.agent("identity", {"task": "花园"})
        rows = self.desk.dashboard()["conversations"]
        original = next(c for c in rows if c["name"] == "花园")
        spare = next(c for c in rows if c["name"] == other["task"])
        self.desk.local("correct", dict(sid=spare["sid"], expected=spare["job"], target=original["job"]))
        self.assertEqual(self.host.agent("identity", dict(task="花园", resume=True))["reason"], "resume")
        self.assertEqual(self.host.agent("identity", dict(task=other["task"]))["reason"], "new")
        self.assertEqual(self.host.agent("identity", dict(task="再调整"))["reason"], "new")
        row = next(c for c in self.desk.dashboard()["conversations"] if c["name"] == "再调整")
        self.desk.local("correct", dict(sid=row["sid"], expected=row["job"], target=original["job"]))
        self.assertEqual(self.host.agent("identity", dict(task="再调整"))["reason"], "new")

    def test_saved_approval_vs_pending_and_same_title(self):
        """功能名：区分保存和事实核实。适用条件：同题多条原件。
        子功能：只提示本会话同题待批，不暴露正文，隔离范围外的同题不产生警告。
        不适用条件：提示不同说法不等于判定真假。
        """
        self.post()
        query = dict(conversation=self.one, query="种植")
        self.assertEqual(self.host.agent("recall", query), dict(status="pending", items=[], truncated=False, scope="current"))
        self.assertEqual(self.host.agent("recall", dict(query, conversation=self.two, cross=True))["status"], "unknown")
        self.desk.batch(self.desk.dashboard()["pending"], True)
        item, = self.host.agent("recall", query)["items"]
        self.assertEqual((item["use"], item["saved_by"]), ("incomplete", "approved"))
        self.post(content="郁金香")
        early = self.host.agent("recall", query)
        self.assertTrue(early["pending"])
        self.assertNotIn("郁金香", str(early))
        self.assertFalse(early["items"][0].get("needs_check"))
        self.desk.batch(self.desk.dashboard()["pending"], True)
        both = self.host.agent("recall", query)
        self.assertEqual({r["content"] for r in both["items"]}, {"郁金香", "兰花"})
        self.assertTrue(all(r.get("needs_check") for r in both["items"]))
        limited = self.host.agent("recall", dict(query, limit=1))
        self.assertTrue(limited["items"][0]["needs_check"])
        self.assertIn("同题", limited["reading_policy"])
        self.desk.switch("full", 0)
        self.post(conversation=self.two, content="仙人掌")
        only, = self.host.agent("recall", dict(query, conversation=self.two))["items"]
        self.assertEqual(only["saved_by"], "automatic")
        self.assertFalse(only.get("needs_check"))
