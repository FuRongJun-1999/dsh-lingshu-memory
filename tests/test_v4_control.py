"""跨工作台、请求重放和字节预算对照。"""
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from lingshu.adapters.instance import open_instance
from lingshu.kernel import Engine, Horizon, Query, Rejected
from lingshu.kernel.ledger import canonical
from lingshu.persona import Persona
from lingshu.studio.session import Session


class ControlTests(TestCase):
    def setUp(self):
        """功能名：准备两个独立端口。适用条件：临时新实例。
        子功能：打开一个桌面和一个服务连接。不适用条件：不访问个人工作台。
        """
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.host = Persona(open_instance(self.root, create=True))
        self.desk = self.session()
        self.who = self.host.agent("identity", dict(task="演示"))["conversation"]
        self.data = dict(conversation=self.who, title="雨雪约定", content="改到北门集合", request_id="post1")

    def session(self):
        """功能名：独立打开工作台。适用条件：已有实例。
        子功能：另建真实文件连接。不适用条件：不复用缓存。
        """
        store = open_instance(self.root)
        return Session(store, persona=Persona(store))

    def test_pause_all_ports_disable_and_restart(self):
        """功能名：暂停覆盖现有和新开服务。适用条件：另一个窗口持有旧设置版次。
        子功能：阻断读写、禁用部件和发证，恢复后资料仍在。不适用条件：不声称终止外部进程。
        """
        second = self.session()
        active = list(self.desk.enabled)
        self.host.switch("full", 0)
        rid = self.host.agent("remember", self.data)["id"]
        self.desk.request(dict(op="configure", paused=True, enabled=active, config=self.desk.config))
        with self.assertRaisesRegex(Rejected, "stale_settings"):
            second.request(dict(op="configure", paused=False, enabled=active, config=second.config))
        self.assertTrue(self.session().request(dict(op="state"))["paused"])
        for host in (self.host, Persona(open_instance(self.root))):
            for tool, args in (("identity", dict(task="新工作")), ("remember", self.data),
                               ("recall", dict(conversation=self.who, query="北门"))):
                with self.assertRaisesRegex(Rejected, "paused"):
                    host.agent(tool, args)
        self.desk.request(dict(op="configure", paused=False, enabled=["library"], config=self.desk.config))
        lookup = dict(conversation=self.who, query="北门")
        self.assertFalse(self.host.agent("recall", lookup)["items"])
        with self.assertRaisesRegex(Rejected, "disabled"):
            self.host.agent("remember", dict(self.data, request_id="post2"))
        with self.assertRaisesRegex(Rejected, "stale_target"):
            self.host.agent("forget", dict(conversation=self.who, target=rid))
        with self.assertRaisesRegex(Rejected, "stale_basis"):
            self.host.agent("reflect", dict(conversation=self.who, title="北门经验", content="走北门",
                                            condition="雨雪", basis=[rid]))
        self.desk.request(dict(op="configure", paused=False, enabled=active, config=self.desk.config))
        self.assertEqual(self.host.agent("recall", lookup)["items"][0]["id"], rid)

    def test_chinese_terms_and_task_gaps(self):
        """功能名：对照新旧检索的中文分词和任务缺口。适用条件：同一账本，先单工作再添加其它工作。
        子功能：比较原排序、预算不足、完全无匹配及跨工作私有数据。不适用条件：不通过扩大范围填满结果。
        """
        self.host.switch("full", 0)
        for title, body in (("临时会场", "在Ｃ区北门等候，遇雨改到大厅"),
                            ("北门", "确认等候时间"), ("图书借阅", "周二归还")):
            self.host.agent("remember", dict(conversation=self.who, title=title, content=body))
        engine = Engine(self.host.store, self.host.store.scope, self.host.engine.registry)
        now = datetime.now(UTC)
        for phrase in ("北门", "北门等候", "Ｃ区", "c区", "遇雨", "图书借阅"):
            with self.subTest(phrase=phrase):
                old = engine.search("diary", Query(phrase, 8, 262144, inspect=True), Horizon(now, now))
                new = self.host.agent("recall", dict(conversation=self.who, query=phrase))
                self.assertTrue(old.hits)
                self.assertEqual([h.document.id for h in old.hits], [r["id"] for r in new["items"]])
        other = self.host.agent("identity", dict(task="独立项目"))["conversation"]
        self.host.agent("remember", dict(conversation=other, title="验收口令", content="隐含甲", area="session"))
        self.host.agent("remember", dict(conversation=other, title="验收口令", content="丁" * 600))
        ask = dict(conversation=self.who, query="验收口令")
        self.assertEqual(self.host.agent("recall", ask), dict(status="unknown", items=[], truncated=False))
        self.assertEqual(self.host.agent("recall", dict(ask, cross=True, budget=256)),
                         dict(status="budget", items=[], truncated=True))
        returned = self.host.agent("recall", dict(ask, cross=True))
        self.assertEqual([r["content"] for r in returned["items"]], ["丁" * 600])

    def test_retry_and_final_envelope(self):
        """功能名：验证提交重连及最终字节开销。适用条件：待审、保存和重放。
        子功能：拒绝同号不同文、验证隔离以及中文字节边界。不适用条件：不按题名去重。
        """
        a = self.host.agent("remember", self.data)
        fresh = Persona(open_instance(self.root))
        self.assertEqual(fresh.agent("remember", self.data), a)
        self.assertEqual(len(fresh.dashboard()["pending"]), 1)
        with self.assertRaisesRegex(Rejected, "request_conflict"):
            fresh.agent("remember", dict(self.data, content="改为南门"))
        fresh.batch(fresh.dashboard()["pending"], True)
        self.assertEqual(self.host.agent("remember", self.data), dict(a, status="saved"))
        other = fresh.agent("identity", dict(task="演示"))["conversation"]
        self.assertNotEqual(fresh.agent("remember", dict(self.data, conversation=other))["id"], a["id"])
        lookup = dict(conversation=other, query="雨雪")
        result = fresh.agent("recall", lookup)
        size = len(canonical(result).encode())
        self.assertEqual(fresh.agent("recall", dict(lookup, budget=size)), result)
        small = fresh.agent("recall", dict(lookup, budget=size-1))
        self.assertTrue(small["truncated"])
        self.assertEqual(small["items"], [])
        self.assertLess(len(canonical(small).encode()), size)
