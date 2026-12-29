"""资料纠错和整理。仅合成数据。"""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from lingshu.adapters.host_chat import session
from lingshu.adapters.instance import open_instance
from lingshu.kernel import Rejected
from lingshu.persona import Persona


class RevisionTests(unittest.TestCase):
    def setUp(self):
        """功能名：准备资料纠错和整理的样本。适用条件：空白临时目录。
        子功能：建立本机合成实例和聊天来源。不适用条件：不读取日常配置与资料。
        """
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.owner = Persona(open_instance(self.root, create=True))
        self.chat = session({"lingshu/thread": "a"})
        self.owner.switch("full", 0)
        self.source = self.send(
            "remember", title="旧登记", content="甲馆", matter="展出"
        )["id"]
        self.fix = dict(
            operation="correct", target=self.source, content="乙馆", reason="核对原件"
        )
        self.other = session({"lingshu/thread": "b"})

    def send(self, tool, **params):
        """功能名：合成调用。适用条件：当前隔离实例。
        子功能：经过正式权限与来源判断。不适用条件：不模拟模型决策。
        """
        return self.owner.agent(tool, params, source=self.chat)

    def test_stale(self):
        """功能名：拒绝过期或改写的确认。适用条件：资料纠错和整理回归。
        子功能：逐一对比两次预览和其他入口的新写入。不适用条件：不访问日常实例。
        """
        form = {"change": self.fix}
        seen = self.owner.local("organize", form)
        submit = dict(form, review=seen["review"], confirmed=True)
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.owner.local(
                "organize", dict(submit, change=dict(self.fix, content="丙馆"))
            )
        self.send("remember", title="新材料", content="中途到达")
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.owner.local("organize", submit)
        result = self.send(
            "recall", kind="history", target=self.source, edition=self.source
        )
        self.assertEqual("甲馆", result["snapshot"]["content"])
        self.assertEqual(1, len(result["editions"]))

    def test_recovery(self):
        """功能名：保存后关窗可补回索引。适用条件：资料纠错和整理回归。
        子功能：重开并重放原确认，核对无额外版本。不适用条件：不访问日常实例。
        """
        seen = self.owner.local("organize", {"change": self.fix})
        args = dict(change=self.fix, review=seen["review"], confirmed=True)
        with patch.object(
            self.owner, "_reconcile", side_effect=[None, RuntimeError("关窗")]
        ):
            with self.assertRaises(RuntimeError):
                self.owner.local("organize", args)
        self.owner = Persona(open_instance(self.root))
        saved = self.owner.local("organize", args)
        self.assertEqual(saved, self.owner.local("organize", args))
        self.assertEqual(
            2, len(self.send("recall", kind="history", target=self.source)["editions"])
        )
        self.assertEqual(
            "乙馆",
            self.send(
                "recall", kind="history", target=self.source, edition=saved["edition"]
            )["snapshot"]["content"],
        )

    def test_atomic(self):
        """功能名：分拆后半无效时没有半份新资料。适用条件：资料纠错和整理回归。
        子功能：比较原生账本和可见事项。不适用条件：不访问日常实例。
        """
        before = self.owner.store.read().head
        piece = dict(part="library", title="来源", content="资料")
        for second in [piece, dict(piece, part="bad"), dict(piece, title="")]:
            with self.assertRaises(Rejected):
                self.send(
                    "update_memory",
                    operation="split_record",
                    target=self.source,
                    reason="核对",
                    pieces=[piece, second],
                )
            self.assertEqual(before, self.owner.store.read().head)
            self.assertEqual(
                [self.source],
                [r["id"] for r in self.send("recall", kind="records")["items"]],
            )

    def test_scope(self):
        """功能名：两个私有会话均不扩大可见范围。适用条件：资料纠错和整理回归。
        子功能：拒绝持有人误把跨会话记录配成同组反证。不适用条件：不访问日常实例。
        """
        first = self.send("remember", area="session", title="私有", content="原记录")[
            "id"
        ]
        second = self.owner.agent(
            "remember",
            dict(title="私有", content="另一份", area="session"),
            source=self.other,
        )["id"]
        conflict = dict(
            operation="dispute", target=first, items=[second], reason="两份判断不同"
        )
        with self.assertRaisesRegex(Rejected, "scope"):
            self.owner.local("organize", {"change": conflict})
        with self.assertRaises(Rejected):
            self.send(
                "recall", kind="history", target=second, edition=second, cross=True
            )
        self.assertNotIn(second, str(self.send("recall", kind="review", target=first)))

    def test_origin(self):
        """功能名：预览跨身份不能代交或跳过审批。适用条件：资料纠错和整理回归。
        子功能：本聊天申请修改后旧审批失效。不适用条件：不访问日常实例。
        """
        self.owner.switch("ask", 1)
        preview = self.send("update_memory", **self.fix)
        args = dict(self.fix, review=preview["review"])
        with self.assertRaises(Rejected):
            self.owner.agent("update_memory", dict(args, cross=True), source=self.other)
        request = self.send("update_memory", **args)
        self.assertEqual("pending", request["status"])
        (card,) = self.owner.dashboard()["pending"]
        self.assertFalse(card["unavailable"])
        self.assertIn("乙馆", str(card["preview"]))
        self.send(
            "update_memory",
            operation="draft",
            target=request["id"],
            version=card["stamp"],
            changes={"content": "丙馆"},
        )
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.owner.decide(request["id"], card["stamp"], True)
        (fresh,) = self.owner.dashboard()["pending"]
        self.assertIn("丙馆", str(fresh["preview"]))
        self.owner.decide(request["id"], fresh["stamp"], True)
        self.assertEqual(
            2, len(self.send("recall", kind="history", target=self.source)["editions"])
        )

    def test_withdrawn(self):
        """功能名：撤回后指定原版也不可读。适用条件：资料纠错和整理回归。
        子功能：按版号查原文或查建议均不能恢复撤回记录。不适用条件：不访问日常实例。
        """
        self.send("forget", target=self.source)
        with self.assertRaises(Rejected):
            self.send(
                "recall",
                kind="history",
                target=self.source,
                edition=self.source,
                include_archived=True,
            )
        self.assertFalse(
            self.send("recall", kind="review", target=self.source)["items"]
        )

    def test_replay(self):
        """功能名：同一预览重复使用。适用条件：资料纠错和整理回归。
        子功能：请求编号变化也不能引发重复提交。不适用条件：不访问日常实例。
        """
        seen = self.send("update_memory", **self.fix)
        args = dict(self.fix, review=seen["review"], request_id="test")
        first = self.send("update_memory", **args)
        self.assertEqual(first, self.send("update_memory", **args))
        with self.assertRaises(Rejected):
            self.send("update_memory", **dict(args, request_id="test2"))
        self.assertEqual(
            2, len(self.send("recall", kind="history", target=self.source)["editions"])
        )
