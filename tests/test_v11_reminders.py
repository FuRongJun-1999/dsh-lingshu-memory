"""时间与通知。仅合成数据。"""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import shutil
from datetime import datetime, timedelta
from lingshu.adapters import notifications, windows_notice
from lingshu.adapters.instance import catalog
from lingshu.kernel.ledger import canonical
from lingshu.plugins.planning_rules import ZONE
from lingshu.plugins.work_clock import schedule
from lingshu.reminder_worker import tick

from lingshu.adapters.host_chat import session
from lingshu.adapters.instance import open_instance
from lingshu.kernel import Rejected
from lingshu.persona import Persona


class NoticeTests(unittest.TestCase):
    def setUp(self):
        """功能名：准备时间与通知的样本。适用条件：空白临时目录。
        子功能：建立本机合成实例和聊天来源。不适用条件：不读取日常配置与资料。
        """
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.owner = Persona(open_instance(self.root, create=True))
        self.chat = session({"lingshu/thread": "a"})
        self.owner.switch("full", 0)
        self.start = datetime.now(ZONE).replace(
            hour=9, minute=0, second=0, microsecond=0
        ) + timedelta(days=1)
        self.gen = "a" * 32
        settings = dict(
            generation=self.gen,
            enabled=True,
            revision=1,
            location=notifications.location(self.owner.store),
        )
        with catalog(self.owner.store, write=True) as db:
            db.execute(
                "INSERT INTO decisions(action,ref,at) VALUES(?,?,?)",
                ("notifications", canonical(settings), self.start.isoformat()),
            )
        self.first = self.send(
            "remember",
            part="plan",
            title="私有进展",
            area="session",
            plan={"day": "tomorrow"},
        )["id"]

    def send(self, tool, **params):
        """功能名：合成调用。适用条件：当前隔离实例。
        子功能：经过正式权限与来源判断。不适用条件：不模拟模型决策。
        """
        return self.owner.agent(tool, params, source=self.chat)

    def test_sanitized(self):
        """功能名：隔离自动续接摘要。适用条件：同一实例有私有安排和公开安排。
        子功能：共享视图去掉私有卡、过滤泄密提示并重算计数。不适用条件：不替代普通人核对。
        """
        from lingshu.plugins.work_clock import index

        public = self.send(
            "remember", part="plan", title="可用提示", plan={"next": "公开下一步"}
        )["id"]
        with self.owner.store.lock:
            shared = self.owner.schedule_at(self.start, shared=True)
            self.assertNotIn(self.first, shared.cards)
            self.assertIn(public, shared.cards)
            data = index(shared, {self.first, public}, lambda r: not r["next"])
            self.assertFalse(data["items"])
            self.assertFalse(sum(data["counts"].values()))
        self.assertEqual(
            [public], [i["id"] for i in self.send("memory_status")["attention"]["items"]]
        )

    def test_copy(self):
        """功能名：副本不自动授权。适用条件：时间与通知回归。
        子功能：保持原位置启用，另一个路径不会接管后台。不适用条件：不访问日常实例。
        """
        with TemporaryDirectory() as tmp:
            copy = Path(tmp) / "copy"
            shutil.copytree(self.root, copy)
            # 复制品不能作为第二个正式库打开。核验副本仍要独立检查旧通知授权。
            with self.assertRaisesRegex(Rejected, "backup_duplicate"):
                open_instance(copy)
            from lingshu.adapters.instance_data import open_clean
            other = Persona(open_clean(copy))
            self.assertFalse(other.local("notifications", {})["enabled"])
            self.assertTrue(self.owner.local("notifications", {})["enabled"])
            with self.assertRaisesRegex(Rejected, "stale_settings"):
                other.local("notifications", dict(enabled=False, revision=1))

    def test_interrupted(self):
        """功能名：原生回执中断。适用条件：时间与通知回归。
        子功能：登记后突然断开不重复发送，也不能显示成功。不适用条件：不访问日常实例。
        """
        with self.owner.store.lock:
            due, missed, _ = schedule(self.owner.schedule_at(self.start))
            self.assertEqual(1, len(due))
            self.assertIsNotNone(
                notifications.claim(self.owner.store, self.gen, due, missed, self.start)
            )
        other = Persona(open_instance(self.root))
        tick(other, self.gen, self.start, self.fail)
        self.assertEqual(
            "pending", other.local("notifications", {})["recent"][0]["result"]
        )

    def test_race(self):
        """功能名：派发前复查改期。适用条件：时间与通知回归。
        子功能：模拟预留后改到下午，旧通知不弹出。不适用条件：不访问日常实例。
        """
        events = []

        def moved(accept, enabled):
            """功能名：隔离改期夹具。适用条件：投递已预留。
            子功能：触发重读，确认旧通知不再生效。不适用条件：不对系统发送提醒。
            """
            self.send(
                "update_memory",
                target=self.first,
                operation="progress",
                plan=dict(time="16:00"),
            )
            events.append(enabled())
            accept("stopped")

        tick(self.owner, self.gen, self.start, moved)
        self.assertEqual([False], events)
        with self.owner.store.lock:
            fresh, _, _ = schedule(self.owner.schedule_at(self.start.replace(hour=16)))
        self.assertEqual(1, len(fresh))

    def test_dedupe(self):
        """功能名：合并同一时刻多项。适用条件：时间与通知回归。
        子功能：同一时刻只发送一条通用提示，明确失败并分项去重。不适用条件：不访问日常实例。
        """
        self.send(
            "remember",
            part="plan",
            title="公开定稿",
            plan=dict(day="tomorrow", time="09:00"),
        )
        calls = []

        def failed(accept, enabled):
            """功能名：模拟系统拒绝。适用条件：两项同时到点。
            子功能：核实一次投递。不适用条件：不弹出真实通知。
            """
            calls.append(enabled())
            raise OSError("拒绝")

        tick(self.owner, self.gen, self.start, failed)
        tick(self.owner, self.gen, self.start + timedelta(seconds=1), failed)
        self.assertEqual([True], calls)
        value = self.owner.local("notifications", {})["recent"][0]
        self.assertEqual((2, "failed"), (value["count"], value["result"]))
        self.assertNotIn("私有进展", windows_notice.MESSAGE + str(value))

    def test_generation(self):
        """功能名：过期后台失效。适用条件：时间与通知回归。
        子功能：重新开启代次或其他位置无法复用前一代。不适用条件：不访问日常实例。
        """
        tick(self.owner, "b" * 32, self.start, self.fail)
        self.assertEqual([], self.owner.local("notifications", {})["recent"])
        self.owner.local("notifications", dict(enabled=False, revision=1))
        self.assertIsNone(tick(self.owner, self.gen, self.start, self.fail))
