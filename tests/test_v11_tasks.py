"""任务保护。仅合成数据。"""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from lingshu.adapters.host_chat import session
from lingshu.adapters.instance import open_instance
from lingshu.kernel import Rejected
from lingshu.persona import Persona


class TaskTests(unittest.TestCase):
    def setUp(self):
        """功能名：准备任务保护的样本。适用条件：空白临时目录。
        子功能：建立本机合成实例和聊天来源。不适用条件：不读取日常配置与资料。
        """
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.owner = Persona(open_instance(self.root, create=True))
        self.chat = session({"lingshu/thread": "a"})
        self.owner.switch("full", 0)
        self.data = dict(
            token="one", title="核查物料", plan={"day": "today", "time": "09:15"}
        )
        self.first = self.owner.local("task", self.data)
        self.ident = self.first["task_id"]

    def send(self, tool, **params):
        """功能名：合成调用。适用条件：当前隔离实例。
        子功能：经过正式权限与来源判断。不适用条件：不模拟模型决策。
        """
        return self.owner.agent(tool, params, source=self.chat)

    def test_recovery(self):
        """功能名：本机任务恢复。适用条件：任务保护回归。
        子功能：原生操作后断开，重启保持确认的任务、时间和回执。不适用条件：不访问日常实例。
        """
        with patch.object(
            self.owner, "_reconcile", side_effect=[None, RuntimeError("关窗")]
        ):
            with self.assertRaises(RuntimeError):
                self.owner.local("task", dict(self.data, token="two", title="另一项"))
        self.owner = Persona(open_instance(self.root))
        tasks = self.send("recall", kind="plans")["items"]
        self.assertEqual(2, len(tasks))
        self.assertEqual({r["time"] for r in tasks}, {"09:15"})
        self.assertEqual(self.first, self.owner.local("task", self.data))

    def test_failed(self):
        """功能名：原件保存失败。适用条件：任务保护回归。
        子功能：重开后可重试，防止重复标题和错误状态。不适用条件：不访问日常实例。
        """
        action = dict(self.data, token="two", title="另一个任务")
        with patch.object(self.owner, "_publish", side_effect=OSError("未写入")):
            with self.assertRaises(OSError):
                self.owner.local("task", action)
        self.owner = Persona(open_instance(self.root))
        self.assertEqual(1, len(self.send("recall", kind="plans")["items"]))
        self.owner.local("task", action)
        with self.assertRaisesRegex(Rejected, "request_conflict"):
            self.owner.local("task", dict(action, title="错误复用"))

    def test_stale(self):
        """功能名：并发修改防护。适用条件：任务保护回归。
        子功能：持有人在上次所见之后发生另一次实际修改时，拒绝过期提交。不适用条件：不访问日常实例。
        """
        previous = self.send("recall", kind="plans")["items"][0]
        self.send(
            "update_memory",
            operation="progress",
            target=self.ident,
            plan={"note": "助手进展"},
        )
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.owner.local(
                "task",
                dict(
                    token="change",
                    plan=dict(state="cancelled"),
                    reason="改变",
                    target=self.ident,
                    version=previous["task_version"],
                ),
            )
        self.assertEqual(
            "助手进展", self.send("recall", kind="plans")["items"][0]["note"]
        )

    def test_draft(self):
        """功能名：核对日期与身份。适用条件：任务保护回归。
        子功能：相对日期在接收时固定，审批不会再猜日期，部分数量不编造百分比。不适用条件：不访问日常实例。
        """
        self.owner.switch("ask", 1)
        result = self.send(
            "remember",
            part="plan",
            title="下次确认",
            plan={"day": "tomorrow", "done": 2},
        )
        row = self.owner.dashboard()["pending"][0]
        day = row["data"]["plan"]["day"]
        self.assertRegex(day, r"^\d{4}-\d\d-\d\d$")
        self.owner.decide(result["id"], row["stamp"], True)
        actual = self.send("recall", kind="plans", target=result["id"])["items"][0]
        self.assertEqual(day, actual["day"])
        self.assertIsNone(actual["progress"]["percent"])
