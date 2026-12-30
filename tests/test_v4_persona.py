"""P3/P4/P6 只操作临时合成实例，用两次独立打开模拟工作台和 AI。"""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from lingshu.adapters.identities import correct_job
from lingshu.adapters.instance import catalog, open_instance
from lingshu.kernel import Change, Note, Rejected
from lingshu.persona import Persona


class PersonaTests(TestCase):
    def setUp(self):
        """功能名：准备跨窗口合成工作。适用条件：同一实例打开两次。
        子功能：安排开发与研究两个工作和三个窗口。不适用条件：不使用真实智能体。
        """
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.host = Persona(open_instance(self.root, create=True))
        self.desk = Persona(open_instance(self.root))
        self.a, self.b, self.c = [self.host.agent("identity", dict(task=k))["conversation"]
                                 for k in ("开发", "研究", "继续开发")]

    def write(self, conv, value, area="work", part="diary"):
        """功能名：提交同题内容。适用条件：已分配会话。
        子功能：按范围和部件调用记忆工具。不适用条件：不自动批准。
        """
        return self.host.agent("remember", dict(conversation=conv, title="同题", content=value,
                                                part=part, area=area))

    def read(self, conv, **extra):
        """功能名：核对同题命中。适用条件：已有合成会话。
        子功能：传递可选跨工作与预算参数并取回原件。不适用条件：不查待办。
        """
        return self.host.agent("recall", dict(conversation=conv, query="同题", **extra))["items"]

    def test_scoped_before_limit(self):
        """功能名：验证先隔离再限量。适用条件：两项工作有同名原件。
        子功能：核对本地命中、主动跨查及越权拒绝。不适用条件：不按返回顺序猜归属。
        """
        self.desk.switch("full", 0)
        self.write(self.a, "开发窗口", "session")
        self.write(self.a, "开发工作")
        self.write(self.a, "共同项目", "common", "library")
        self.write(self.b, "研究窗口", "session")
        for n in range(3):
            self.write(self.b, "研究成果" + str(n))
        self.assertEqual({r["content"] for r in self.read(self.c)}, {"开发工作", "共同项目"})
        self.assertEqual(len(self.read(self.a)), 3)
        self.assertEqual(len(self.read(self.c, limit=2)), 2)
        found = self.read(self.c, cross=True)
        self.assertEqual(len(found), 5)
        self.assertEqual({r["task"] for r in found if r["content"].startswith("研究")}, {"研究"})
        with self.assertRaises(Rejected):
            self.host.agent("forget", dict(conversation=self.c, target=next(
                r["id"] for r in found if r["task"] == "研究")))
        self.assertEqual(len(self.read(self.c)), 2)

    def test_approval_replay_and_permission_change(self):
        """功能名：核对切换语义。适用条件：人类批准下已积压提案。
        子功能：检查编辑、拒绝、重放与新请求。不适用条件：不允许开关替代审批。
        """
        first = self.write(self.a, "候选")
        self.assertEqual(first["status"], "pending")
        self.assertFalse(self.read(self.b, cross=True))
        self.desk.switch("full", 0)
        with self.assertRaises(Rejected):
            self.desk.switch("ask", 0)
        self.assertEqual(self.write(self.a, "自动写")["status"], "saved")
        self.assertEqual([x["content"] for x in self.read(self.a)], ["自动写"])
        t, = self.desk.dashboard()["pending"]
        self.desk.switch("ask", 1)
        self.assertEqual(self.write(self.a, "未同意")["status"], "pending")
        with self.assertRaises(Rejected):
            self.desk.decide(t["id"], "wrong", True)
        saved = self.desk.decide(t["id"], t["stamp"], True, {"content": "人类校对"})
        self.assertEqual(saved, self.desk.decide(t["id"], t["stamp"], True))
        self.assertEqual(self.desk.batch(self.desk.dashboard()["pending"], False)[0]["status"], "rejected")
        self.assertEqual({r["content"] for r in self.read(self.a)}, {"人类校对", "自动写"})
        self.assertEqual(len(self.host.store.read().commits), 2)
        for op in ("decide", "switch", "batch", "dashboard", "set_mode"):
            with self.assertRaises(Rejected):
                self.host.agent(op, {})
        with self.assertRaises(Rejected):
            self.host.agent("remember", dict(conversation=self.a, title="题", content="值", mode="full"))

    def test_rebinding_stops_late_approval(self):
        """功能名：阻断旧身份写入。适用条件：待批期间更换工作。
        子功能：对过时决定验证拒绝。不适用条件：不将历史工作转给新身份。
        """
        self.write(self.a, "原任务")
        info = self.desk.dashboard()
        who = info["conversations"][-1]
        correct_job(self.desk.store, who["sid"], "研究", who["job"])
        self.assertEqual(self.desk.batch(info["pending"], True)[0]["reason"], "stale_snapshot")
        self.assertFalse(self.read(self.b))

    def test_stale_update_in_batch_and_retract(self):
        """功能名：核对批量冲突。适用条件：两次订正指向同一旧版。
        子功能：一项生效另一项阻断再撤回。不适用条件：不承诺多提案一并回滚。
        """
        self.write(self.a, "初版")
        self.write(self.b, "另一份")
        self.assertEqual([r["status"] for r in self.desk.batch(self.desk.dashboard()["pending"], True)],
                         ["saved", "saved"])
        old = self.read(self.a)[0]["id"]
        for word in ("新版", "过时修改"):
            self.host.agent("update_memory", dict(conversation=self.a, target=old, title="同题", content=word))
        rows = self.desk.dashboard()["pending"]
        self.assertEqual(rows[0]["before"]["content"], "初版")
        outcome = self.desk.batch(rows, True)
        self.assertEqual([r["status"] for r in outcome], ["saved", "blocked"])
        self.assertEqual(self.read(self.a)[0]["content"], "新版")
        self.desk.switch("full", 0)
        self.host.agent("forget", dict(conversation=self.a, target=outcome[0]["id"]))
        self.assertFalse(self.read(self.a))
        self.assertEqual(len(self.read(self.b)), 1)

    def test_concurrent_and_interrupted_receipt(self):
        """功能名：核对唯一回执。适用条件：两端同时批准。
        子功能：对原件发布前后分别注入中断再重开。不适用条件：不模拟机器掉电。
        """
        self.write(self.a, "批准一次")
        t, = self.desk.dashboard()["pending"]
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda page: page.decide(t["id"], t["stamp"], True),
                                    (self.host, self.desk)))
        self.assertEqual(results[0], results[1])
        self.assertEqual(len(self.host.store.read().commits), 1)
        self.desk.switch("full", 0)
        with patch.object(self.host, "_reconcile", side_effect=[None, OSError("after publication")]):
            with self.assertRaises(OSError):
                self.write(self.a, "已发布待补")
        reopened = Persona(open_instance(self.root))
        self.assertEqual(len(reopened.dashboard()["records"]), 2)
        self.assertFalse(reopened.dashboard()["pending"])
        with patch.object(self.host.engine, "submit", side_effect=OSError("before publication")):
            with self.assertRaises(OSError):
                self.write(self.a, "未发布")
        self.assertEqual(len(reopened.dashboard()["pending"]), 1)
        self.assertEqual(len(self.read(self.a)), 2)

    def test_reflect_reference_and_change(self):
        """功能名：验证共同经验。适用条件：工作已有正式和私有内容。
        子功能：排除不适用来源并检查修订后失效。不适用条件：不把保存等同于核准。
        """
        self.desk.switch("full", 0)
        ref = self.write(self.a, "升级出错")["id"]
        private = self.write(self.a, "私有", "session")["id"]
        data = dict(title="同题", content="先备份", condition="数据库升级", conversation=self.a)
        for bad in (private, "missing"):
            with self.assertRaises(Rejected):
                self.host.agent("reflect", dict(data, basis=[bad]))
        self.desk.switch("ask", 1)
        self.host.agent("reflect", dict(data, basis=[ref]))
        t, = self.desk.dashboard()["pending"]
        self.assertEqual(t["sources"][0]["content"], "升级出错")
        self.assertFalse(self.read(self.b))
        self.desk.decide(t["id"], t["stamp"], True)
        result, = self.read(self.b)
        self.assertIn("数据库升级", result["content"])
        self.assertEqual(result["area"], "common")
        self.assertNotEqual(result["use"], "ready")
        self.assertEqual(self.read(self.b, cross=True)[0]["task"], "开发")
        self.desk.switch("full", 2)
        self.host.agent("update_memory", dict(conversation=self.a, target=ref, title="同题", content="已改正"))
        self.assertFalse(self.read(self.b))

    def test_final_checks_change_and_stale_approval(self):
        """功能名：拦截交付时变更。适用条件：检索期间会话改派。
        子功能：重验窗口并拦截迟到审批。不适用条件：不改变其他同工作会话。
        """
        self.desk.switch("full", 0)
        self.write(self.a, "待重验")
        self.desk.switch("ask", 1)
        self.write(self.a, "旧任务提案")
        who = self.desk.dashboard()["conversations"][-1]
        from lingshu.adapters.persona_read import routes
        count = 0

        def invalidate(store, log):
            """功能名：在交付前改派。适用条件：同一次查阅第二次核对路由。
            子功能：仅修改合成工作并返回实际原件归属。不适用条件：不绕过原校验。
            """
            nonlocal count
            count += 1
            if count == 2:
                correct_job(self.host.store, who["sid"], "新工作", who["job"])
            return routes(store, log)

        with patch("lingshu.adapters.persona_read.routes", side_effect=invalidate):
            with self.assertRaisesRegex(Rejected, "stale_snapshot"):
                self.read(self.a)
        self.assertFalse(self.read(self.a))
        self.assertEqual(self.desk.batch(self.desk.dashboard()["pending"], True)[0]["status"], "blocked")
        self.assertEqual(len(self.read(self.c)), 1)

    def test_reflect_withdraw_and_counterexample(self):
        """功能名：验证依据状态传播。适用条件：已有可复用经验。
        子功能：保留条件、补充反证并验证撤回。不适用条件：不把失效材料交付给其他工作。
        """
        self.desk.switch("full", 0)
        ref = self.write(self.a, "原始记录")["id"]
        shared = self.host.agent("reflect", dict(conversation=self.a, title="同题", content="通用方法",
                                                  basis=[ref], condition="仅限冬季"))["id"]
        edited = self.host.agent("update_memory", dict(conversation=self.a, target=shared,
                                                      title="同题", content="修订方法"))
        self.assertIn("仅限冬季", self.read(self.b)[0]["content"])
        now = datetime.now(UTC)
        objection = Note("opposed", "library", "claim", "反例", "不适用", "复核", now, "review", against=(ref,))
        self.desk.engine.submit((Change("add", note=objection),), expected=self.desk.store.read().head,
                                known=now, token="review")
        self.assertFalse(self.read(self.b))
        self.desk.engine.submit((Change("withdraw", "opposed"),), expected=self.desk.store.read().head,
                                known=datetime.now(UTC), token="retract")
        self.assertEqual(self.read(self.b)[0]["id"], edited["id"])
        self.host.agent("forget", dict(target=ref, conversation=self.a))
        self.assertFalse(self.read(self.b))
        self.assertEqual(len(self.host.store.read().commits), 6)

    def test_self_and_integrity(self):
        """功能名：核对自我资料及归属。适用条件：完全访问的合成实例。
        子功能：多部件保存后破坏归属再查询。不适用条件：不更改真实权限。
        """
        self.desk.switch("full", 0)
        for part in ("diary", "library", "contacts"):
            self.write(self.a, part, part=part)
        rid = self.write(self.a, "小灵", "common", "self")["id"]
        self.assertEqual(self.read(self.b)[0]["content"], "小灵")
        with catalog(self.desk.store, write=True) as db:
            db.execute("UPDATE requests SET area='session' WHERE id=?", (rid,))
        with self.assertRaisesRegex(Rejected, "integrity"):
            self.read(self.b)

    def test_merge_one_commit_and_approval(self):
        """功能名：核对受控合并。适用条件：同范围的多条笔记。
        子功能：检查合并与撤回同批、跨范围拒绝和待审原文。不适用条件：不合并证据链。
        """
        self.desk.switch("full", 0)
        root, duplicate, extra = [self.write(self.a, word)["id"] for word in ("甲", "乙", "丙")]
        private = self.write(self.a, "私有", "session")["id"]
        other = self.write(self.b, "外部")["id"]
        args = dict(conversation=self.a, title="同题", content="合并后", target=root)
        for invalid in ([root], [other], [private], [duplicate, duplicate]):
            with self.assertRaises(Rejected):
                self.host.agent("update_memory", dict(args, merge=invalid))
        receipt = self.host.agent("update_memory", dict(args, merge=[duplicate]))
        self.assertEqual(len(self.desk.store.read().commits[-1].changes), 2)
        self.assertEqual({x["content"] for x in self.read(self.c)}, {"合并后", "丙"})
        self.desk.switch("ask", 1)
        self.host.agent("update_memory", dict(args, target=receipt["id"], merge=[extra], content="完成"))
        pending = self.desk.dashboard()["pending"]
        self.assertEqual([v["content"] for v in pending[0]["sources"]], ["丙"])
        self.assertEqual(len(self.read(self.c)), 2)
        self.assertEqual(self.desk.batch(pending, True)[0]["status"], "saved")
        self.assertEqual([x["content"] for x in self.read(self.c)], ["完成"])
        self.assertEqual(len(self.desk.store.read().commits), 7)

    def test_pending_matter_preview_refresh(self):
        """功能名：核对待批新建事项的预览刷新。适用条件：单条 remember part=matter 待批。
        子功能：同名事项先被建好后，pending 版本变化并下发沿用预览。不适用条件：不代替 decide 时的重验。
        """
        receipt = self.host.agent(
            "remember", dict(conversation=self.a, part="matter", name="新事项")
        )
        self.assertEqual(receipt["status"], "pending")
        # 模拟无 _guard 的旧版遗留草稿：新草稿因 destination pin 带 _guard，本就走 linked。
        from lingshu.kernel.ledger import canonical, digest, loads

        with catalog(self.desk.store, write=True) as db:
            raw, = db.execute(
                "SELECT draft FROM requests WHERE id=?", (receipt["id"],)
            ).fetchone()
            legacy = loads(raw)
            legacy.pop("_guard", None)
            db.execute(
                "UPDATE requests SET stamp=?,draft=? WHERE id=?",
                (digest([receipt["id"], legacy]), canonical(legacy), receipt["id"]),
            )
        first = self.desk.pending(since="")
        self.assertEqual(first["count"], 1)
        self.assertEqual(first["pending"][0]["preview"], ["新增事项「新事项」。"])
        self.assertEqual(self.desk.pending(since=first["version"]), {
            "count": 1, "version": first["version"]})
        self.desk.switch("full", 0)
        saved = self.host.agent(
            "remember", dict(conversation=self.b, part="matter", name="新事项")
        )
        self.assertEqual(saved["status"], "saved")
        refreshed = self.desk.pending(since=first["version"])
        self.assertNotEqual(refreshed["version"], first["version"])
        self.assertEqual(
            refreshed["pending"][0]["preview"],
            ["沿用已有事项「新事项」，不再新建。"],
        )
