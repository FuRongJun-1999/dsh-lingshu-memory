"""真实来源与已关闭、混用和伪造参数的反例。"""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from lingshu.adapters.host_chat import session, bound
from lingshu.adapters.identities import correct_job, revoke
from lingshu.adapters.instance import open_instance
from lingshu.kernel import Rejected
from lingshu.persona import Persona


class OriginTests(unittest.TestCase):
    def setUp(self):
        """功能名：建立两个临时来源。适用条件：空库。
        子功能：生成同一连接的独立聊天摘要。不适用条件：不读取真实账号。
        """
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.owner = Persona(open_instance(self.root, create=True))
        self.a = session(
            {"lingshu/session": {"key": "a" * 64, "anchor": "d" * 64}}, "dsh"
        )
        self.b = session({"threadId": str(uuid4())}, "codex")

    def test_session_metadata(self):
        """功能名：核对允许的字段。适用条件：合成宿主调用。
        子功能：验证错宿主、缺项、多来源与空线程。不适用条件：不以聊天标题、进程和目录作为有效来源。
        """
        self.assertIsNone(session({"sessionId": "abc"}))
        for item in (
            {},
            {"sessionId": "abc"},
            {"threadId": "zzz"},
            {"threadId": str(uuid4())},
            {"lingshu/session": {}},
            {"lingshu/session": dict(key="a" * 64, anchor="t" * 64)},
            {
                "lingshu/session": dict(key="a" * 64, anchor="f" * 64),
                "threadId": str(uuid4()),
            },
        ):
            with self.assertRaises(Rejected):
                session(item, "dsh")
        for thread in (
            None,
            "",
            "x",
            str(uuid4()).upper(),
            "00000000-0000-0000-0000-000000000000",
        ):
            with self.assertRaises(Rejected):
                session({"threadId": thread}, "codex")
        self.assertEqual(session({"lingshu/thread": "other"}).host, "mcp")

    def test_restart_conflict_revocation(self):
        """功能名：拒绝冲突和停用后重开。适用条件：本机重启与两个宿主。
        子功能：比较工作编号，修改会话头后停止绑定，恢复原头时允许继续，停用后拒绝。不适用条件：不替持有人恢复旧授权。
        """
        a, key, _ = bound(self.owner.store, self.a)
        other, _, _ = bound(self.owner.store, self.b)
        self.assertNotEqual(a.sid, other.sid)
        before = self.owner.dashboard()["conversations"]
        altered = session(
            {"lingshu/session": {"key": "a" * 64, "anchor": "1" * 64}}, "dsh"
        )
        with self.assertRaisesRegex(Rejected, "host_chat"):
            bound(self.owner.store, altered)
        with self.assertRaisesRegex(Rejected, "host_chat"):
            correct_job(self.owner.store, a.sid, "改绑", a.job)
        for source in (None, self.a, self.b):
            with self.assertRaisesRegex(Rejected, "host_chat"):
                self.owner.agent("memory_status", {"conversation": key}, source=source)
        self.assertEqual(self.owner.dashboard()["conversations"], before)
        reopened = Persona(open_instance(self.root))
        self.assertEqual(bound(reopened.store, self.a), (a, key, False))
        revoke(reopened.store, a.sid, a.job)
        with self.assertRaisesRegex(Rejected, "chat_disabled"):
            self.owner.agent("identity", {}, source=self.a)
        self.assertEqual(len(reopened.dashboard()["conversations"]), 1)

    def test_no_arguments_or_secret(self):
        """功能名：实际调用来源自动绑定。适用条件：两个宿主使用同一个人格。
        子功能：重复确认不增加身份，隔离待批和私有内容，显示标签不携带凭据。不适用条件：不信任任务名。
        """
        original = self.owner.agent("identity", {}, source=self.a)
        self.assertNotIn("conversation", original)
        with self.assertRaisesRegex(Rejected, "host_chat"):
            self.owner.agent("identity", {"task": "另一个话题"}, source=self.a)
        again = self.owner.agent("identity", {}, source=self.a)
        self.assertEqual(again["chat_code"], original["chat_code"])
        self.assertFalse(again["new_conversation"])
        pending = self.owner.agent(
            "remember",
            dict(title="校对", content="隐私", area="session"),
            source=self.a,
        )
        status = self.owner.agent(
            "memory_status", dict(receipt=pending["id"]), source=self.b
        )
        self.assertEqual(status["receipt"]["status"], "unknown")
        self.owner.batch(self.owner.dashboard()["pending"], True)
        self.assertFalse(
            self.owner.agent("recall", dict(query="隐私", cross=True), source=self.b)[
                "items"
            ]
        )
        self.assertEqual(len(self.owner.dashboard()["conversations"]), 2)
