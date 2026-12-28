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
