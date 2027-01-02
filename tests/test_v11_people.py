"""人物卡整理和权限核查。仅合成数据。"""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from lingshu.adapters.host_chat import session
from lingshu.adapters.instance import open_instance
from lingshu.kernel import Rejected
from lingshu.persona import Persona


class PeopleTests(unittest.TestCase):
    def setUp(self):
        """功能名：准备人物卡整理和权限核查的样本。适用条件：空白临时目录。
        子功能：建立本机合成实例和聊天来源。不适用条件：不读取日常配置与资料。
        """
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.owner = Persona(open_instance(self.root, create=True))
        self.chat = session({"lingshu/thread": "a"})
        self.owner.switch("full", 0)
        self.a = self.send("remember", part="person", name="叶青", caption="作者")[
            "person_id"
        ]
        self.b = self.send("remember", part="person", name="叶青", caption="编辑")[
            "person_id"
        ]
        self.ref = self.send("remember", title="现场", content="原件")["id"]
        self.other = session({"lingshu/thread": "b"})
        self.action = dict(
            operation="merge_people",
            target=self.a,
            into=self.b,
            basis=[self.ref],
            reason="更正归属",
        )

    def send(self, tool, **params):
        """功能名：合成调用。适用条件：当前隔离实例。
        子功能：经过正式权限与来源判断。不适用条件：不模拟模型决策。
        """
        return self.owner.agent(tool, params, source=self.chat)

    def test_unchanged(self):
        """功能名：核对资料撤回。适用条件：人物卡整理和权限核查回归。
        子功能：原件撤回后不再将其依据写到新卡上。不适用条件：不访问日常实例。
        """
        record = self.send(
            "remember",
            part="person_info",
            person=self.a,
            basis=[self.ref],
            origin="observed",
        )
        self.assertEqual(
            self.a, self.send("recall", kind="people", target=self.a)["items"][0]["id"]
        )
        self.send("forget", target=self.ref)
        self.assertNotIn(
            record["entry_id"], str(self.send("recall", kind="people", target=self.a))
        )
        with self.assertRaisesRegex(Rejected, "person_basis"):
            self.send("update_memory", **self.action)

    def test_race(self):
        """功能名：核对变动期间的原始对象。适用条件：人物卡整理和权限核查回归。
        子功能：原卡被修改后旧的合并预览不能执行。不适用条件：不访问日常实例。
        """
        initial = self.send("update_memory", **self.action)
        self.send(
            "update_memory",
            operation="edit_person",
            target=self.a,
            name="青叶",
            reason="变更",
        )
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.send("update_memory", **self.action, review=initial["review"])
        self.assertEqual(len(self.send("recall", kind="people")["items"]), 2)

    def test_recovery(self):
        """功能名：核对发布中断。适用条件：人物卡整理和权限核查回归。
        子功能：人物原生记录提交但业务登记未完成可安全恢复。不适用条件：不访问日常实例。
        """
        params = dict(
            operation="edit_person",
            target=self.a,
            caption="校对",
            reason="轮岗",
            request_id="job",
        )
        with patch("lingshu.persona.finish", side_effect=RuntimeError("after native")):
            interrupted = self.send("update_memory", **params)
            self.assertEqual(interrupted["status"], "unknown")
        self.owner = Persona(open_instance(self.root))
        recovered = self.send("update_memory", **params)
        self.assertEqual((recovered["status"], recovered["id"], recovered["person_id"]),
                         ("saved", interrupted["id"], self.a))
        history = self.send("recall", kind="people", target=self.a)["items"][0][
            "cards"
        ][0]["editions"]
        self.assertEqual(["作者", "校对"], [e["caption"] for e in history])

    def test_legacy(self):
        """功能名：核对重复提交与旧卡映射。适用条件：人物卡整理和权限核查回归。
        子功能：重复请求只改一次，旧卡不能绕开编辑保护。不适用条件：不访问日常实例。
        """
        preview = self.send("update_memory", **self.action)
        params = dict(self.action, review=preview["review"])
        saved = self.send("update_memory", **params)
        self.assertEqual(saved, self.send("update_memory", **params))
        with self.assertRaisesRegex(Rejected, "person_target"):
            self.send(
                "update_memory", operation="rename", target=self.a, name="被并入卡"
            )
        self.assertEqual(
            self.b, self.send("recall", kind="people", target=self.a)["items"][0]["id"]
        )

    def test_privacy(self):
        """功能名：拦截越界依据和越界改名。适用条件：人物卡整理和权限核查回归。
        子功能：不能通过新附件打开私有资料，不能冒充别人改卡。不适用条件：不访问日常实例。
        """
        personal = self.send(
            "remember", title="仅限本聊天", content="未公开", area="session"
        )["id"]
        for caller in (self.chat, self.other):
            with self.assertRaisesRegex(Rejected, "person_basis"):
                self.owner.agent(
                    "remember",
                    dict(
                        part="experience",
                        person=self.a,
                        basis=[personal],
                        origin="observed",
                        topic="见闻",
                        role="参加者",
                    ),
                    source=caller,
                )
        with self.assertRaisesRegex(Rejected, "person_target"):
            self.owner.agent(
                "update_memory",
                dict(
                    operation="edit_person",
                    target=self.a,
                    caption="替人改任职",
                    reason="变更",
                ),
                source=self.other,
            )

    def test_independent(self):
        """功能名：双人同名持续分开。适用条件：人物卡整理和权限核查回归。
        子功能：先批一张卡不会修改另一张卡的资料。不适用条件：不访问日常实例。
        """
        self.owner.switch("ask", 1)
        for i in [self.a, self.b]:
            self.send(
                "update_memory",
                operation="edit_person",
                target=i,
                caption="合作者",
                reason="工作变更",
            )
        for item in self.owner.dashboard()["pending"]:
            self.owner.decide(item["id"], item["stamp"], True)
        rows = self.send("recall", kind="people", query="叶青")
        self.assertTrue(rows["ambiguous"])
        self.assertEqual({"合作者"}, {v["caption"] for v in rows["items"]})
