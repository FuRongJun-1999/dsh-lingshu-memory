"""待批申请修订。仅合成数据。"""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from lingshu.adapters.instance import catalog

from lingshu.adapters.host_chat import session
from lingshu.adapters.instance import open_instance
from lingshu.kernel import Rejected
from lingshu.persona import Persona


class DraftTests(unittest.TestCase):
    def setUp(self):
        """功能名：准备待批申请修订的样本。适用条件：空白临时目录。
        子功能：建立本机合成实例和聊天来源。不适用条件：不读取日常配置与资料。
        """
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.owner = Persona(open_instance(self.root, create=True))
        self.chat = session({"lingshu/thread": "a"})
        self.one = self.send("remember", title="日程", content="初稿")
        self.id = self.one["id"]
        self.stamp = self.owner.pending("")["pending"][0]["stamp"]
        self.update = dict(
            target=self.id,
            operation="draft",
            version=self.stamp,
            changes={"content": "复核"},
        )

    def send(self, tool, **params):
        """功能名：合成调用。适用条件：当前隔离实例。
        子功能：经过正式权限与来源判断。不适用条件：不模拟模型决策。
        """
        return self.owner.agent(tool, params, source=self.chat)

    def test_stale(self):
        """功能名：重复修改和改回。适用条件：待批申请修订回归。
        子功能：内容相同也不复用先前授权。不适用条件：不访问日常实例。
        """
        two = self.send("update_memory", **self.update)
        three = self.send(
            "update_memory",
            **dict(self.update, version=two["version"], changes=dict(content="初稿")),
        )
        self.assertNotEqual(self.stamp, three["version"])
        self.assertEqual(three["number"], 3)
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.owner.decide(self.id, self.stamp, True)
        self.assertEqual(self.owner.pending()["count"], 1)
        self.assertEqual(
            self.owner.decide(self.id, three["version"], True)["status"], "saved"
        )
        self.assertEqual(
            self.owner.store.read().commits[-1].changes[0].note.body, "初稿"
        )

    def test_rollback(self):
        """功能名：提交中断。适用条件：待批申请修订回归。
        子功能：保存过程中故障须回滚记录和历史。不适用条件：不访问日常实例。
        """
        with patch("lingshu.persona._audit", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.send("update_memory", **self.update)
        reopened = Persona(open_instance(self.root))
        pending = reopened.dashboard()["pending"]
        self.assertEqual(pending[0]["stamp"], self.stamp)
        self.assertEqual(pending[0]["data"]["content"], "初稿")
        self.assertNotIn("history", pending[0])
        self.assertEqual(self.send("update_memory", **self.update)["number"], 2)

    def test_corrupted(self):
        """功能名：历史损坏。适用条件：待批申请修订回归。
        子功能：不展示错版或错批，允许持有人拒绝。不适用条件：不访问日常实例。
        """
        next_version = self.send("update_memory", **self.update)
        with catalog(self.owner.store, write=True) as db:
            db.execute("DELETE FROM draft_edits WHERE seq=1")
        for command in (
            lambda: self.owner.pending(""),
            lambda: self.owner.decide(self.id, next_version["version"], True),
            lambda: self.send("memory_status", receipt=self.id, include_draft=True),
        ):
            with self.assertRaisesRegex(Rejected, "integrity"):
                command()
        self.assertEqual(
            self.owner.decide(self.id, next_version["version"], False)["status"],
            "rejected",
        )
        self.assertFalse(self.owner.dashboard()["records"])

    def test_other(self):
        """功能名：他人不得读取。适用条件：待批申请修订回归。
        子功能：先核对归属再提示版本错误。不适用条件：不访问日常实例。
        """
        other = session({"lingshu/thread": "b"})
        edited = self.send("update_memory", **self.update)
        for old in (self.stamp, edited["version"]):
            with self.assertRaisesRegex(Rejected, "not_pending"):
                self.owner.agent(
                    "update_memory", dict(self.update, version=old), source=other
                )
        for key, value in [("receipt", self.id), ("request_id", "irrelevant")]:
            self.assertEqual(
                self.owner.agent(
                    "memory_status", {key: value, "include_draft": True}, source=other
                )["receipt"],
                {"status": "unknown"},
            )
        self.assertNotIn("初稿", str(self.send("memory_status")))
        self.assertNotIn("复核", str(self.send("memory_status")))

    def test_reclassified_receipt(self):
        """功能名：修订类别后的重试。适用条件：有原始请求号的申请。
        子功能：以最终申请类别核对回执，区分人物卡与普通原件。不适用条件：不执行二次写入。
        """
        params = dict(part="person", name="不创建", request_id="reclassify")
        draft = self.send("remember", **params)
        rid = draft["id"]
        version = self.send("memory_status", receipt=rid, include_draft=True)[
            "receipt"
        ]["version"]
        edit = self.send(
            "update_memory",
            target=rid,
            version=version,
            operation="draft",
            changes={
                "part": "plan",
                "name": None,
                "title": "计划",
                "content": "仅作计划",
            },
        )
        self.assertEqual(self.send("remember", **params)["part"], "plan")
        self.owner.decide(rid, edit["version"], True)
        repeated = self.send("remember", **params)
        self.assertEqual(repeated["part"], "plan")
        self.assertNotIn("person_id", repeated)
        self.assertEqual(len(self.send("recall", kind="plans")["items"]), 1)
        self.assertFalse(self.send("recall", kind="people")["items"])

    def test_bounds(self):
        """功能名：草稿边界。适用条件：待批申请修订回归。
        子功能：非法变更不能更换目标、扩大范围或直接修改人格。不适用条件：不访问日常实例。
        """
        for patch in (
            {"area": "common"},
            {"target": "new"},
            {"_guard": "edit"},
            {"operation": "rename"},
            {"_previous": "valid"},
            {"confirmed": True},
            {"title": None},
            {"part": "persona"},
            {"content": ""},
        ):
            with self.assertRaises(Rejected):
                self.send("update_memory", **dict(self.update, changes=patch))
        self.assertEqual(self.owner.pending("")["pending"][0]["stamp"], self.stamp)
        self.assertEqual(self.owner.pending()["count"], 1)

    def test_change_area_transaction(self):
        """功能名：范围变更的原子性。适用条件：已知原申请与版本，切换权限后纠正位置。
        子功能：中断、两次换号、旧号查询、历史原摘要与过期审批。不适用条件：不自动授予可见性。
        """
        self.owner.switch("full",0)
        patching = dict(self.update,changes={"area":"session","matter":"工作表"},request_id="narrow")
        with patch("lingshu.persona._audit",side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.send("update_memory",**patching)
        self.owner = Persona(open_instance(self.root))
        card, = self.owner.pending("")["pending"]
        self.assertEqual((card["id"],card["stamp"]),(self.id,self.stamp))
        self.assertNotIn("history",card)
        moved = self.send("update_memory",**patching)
        self.assertNotEqual(moved["id"],self.id)
        self.assertEqual(moved,self.send("update_memory",**patching))
        moved2 = self.send("update_memory",target=moved["id"],operation="draft",version=moved["version"],
                           changes={"area":"work","reason":"由持有人核对共享范围","matter":"读书会"})
        self.assertEqual(moved2["number"],3)
        for address in [self.id,moved["id"],moved2["id"]]:
            receipt = self.send("memory_status",receipt=address,include_draft=True)["receipt"]
            self.assertEqual(receipt["id"],moved2["id"])
            self.assertEqual(receipt["history"][0]["version"],self.stamp)
            self.assertEqual(receipt["history"][1]["version"],moved["version"])
            self.assertEqual(receipt["draft"]["area"],"work")
        self.assertEqual(self.owner.pending()["count"],1)
        with self.assertRaisesRegex(Rejected,"not_pending"):
            self.send("forget",target=self.id,pending_only=True)
        with self.assertRaisesRegex(Rejected,"stale_snapshot"):
            self.owner.decide(self.id,self.stamp,True)
        self.assertEqual(self.owner.decide(moved2["id"],moved2["version"],True)["status"],"saved")
        self.assertEqual(self.send("memory_status",receipt=self.id)["receipt"]["status"],"saved")
        record, = self.owner.dashboard()["records"]
        self.assertEqual(record["area"],"work")
        self.assertEqual(record["matter_name"],"读书会")

    def test_matter_recompute(self):
        """功能名：遗留事项申请的去向会重算。适用条件：原申请没有目标依赖标记。
        子功能：在另一会话新建同名后，旧按钮不能批准，重读后明确选定真实去向。不适用条件：不自动合并。
        """
        from lingshu.kernel.ledger import canonical, digest, loads
        rid=self.send("remember",part="matter",name="春游",cross=True,reason="可沿用筹备组同名活动")["id"]
        with catalog(self.owner.store,write=True) as db:
            raw,=db.execute("SELECT draft FROM requests WHERE id=?",(rid,)).fetchone()
            data=loads(raw)
            data.pop("_guard")
            db.execute("UPDATE requests SET draft=?,stamp=? WHERE id=?",(canonical(data),digest([rid,data]),rid))
        old=self.owner.pending("")
        before=old["pending"][-1]
        self.owner.switch("full",0)
        other=self.owner.agent("remember",dict(part="matter",name="春游"),source=session({"lingshu/thread":"b"}))
        now=self.owner.pending(old["version"])["pending"][-1]
        self.assertEqual(before["stamp"],now["stamp"])
        self.assertNotEqual(before["context"],now["context"])
        self.assertEqual([x["id"] for x in now["choices"]],[other["matter_id"],"separate"])
        for item in (before,now,dict(before,choice=other["matter_id"])):
            self.assertEqual(self.owner.batch([item],True)[0]["status"],"blocked")
        final=self.owner.batch([dict(now,choice=other["matter_id"])],True)[0]
        self.assertTrue(final["reused"])
        self.assertEqual(final["matter_id"],other["matter_id"])

    def test_independent_matter_after_collision(self):
        """功能名：新出现同名的独立申请。适用条件：提交时还没有别人的同名事项。
        子功能：不补造协作授权，仍允许持有人另建。不适用条件：不自动放行另一事项。
        """
        self.send("remember", part="matter", name="春游")
        self.owner.switch("full", 0)
        other = self.owner.agent("remember", dict(part="matter", name="春游"), source=session({"lingshu/thread": "b"}))
        item = self.owner.pending("")["pending"][-1]
        self.assertEqual([r["id"] for r in item["choices"]], ["separate"])
        blocked = self.owner.batch([dict(item, choice=other["matter_id"])], True)[0]
        self.assertEqual(blocked["status"], "blocked")
        result = self.owner.batch([dict(item, choice="separate")], True)[0]
        self.assertEqual(result["status"], "saved")
        self.assertNotEqual(result["matter_id"], other["matter_id"])

    def test_human_history(self):
        """功能名：持有人修改后批准的修改历史。适用条件：普通待批申请。
        子功能：模拟发布中断、重开与重新批准。只计真正落盘的版本。不适用条件：不向助手提供人工修改正文。
        """
        with patch.object(self.owner,"_publish",side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.owner.decide(self.id,self.stamp,True,dict(content="未保存"))
        self.owner=Persona(open_instance(self.root))
        self.assertEqual(len(self.owner.local("draft_history",dict(id=self.id))["history"]),1)
        self.owner.decide(self.id,self.stamp,True,dict(content="终稿"))
        self.owner.decide(self.id,self.stamp,True,dict(content="额外修改"))
        versions=self.owner.local("draft_history",dict(id=self.id))["history"]
        self.assertEqual([x["data"]["content"] for x in versions],["初稿","终稿"])
        self.assertNotIn("终稿",str(self.send("memory_status",receipt=self.id,include_draft=True)))
        with catalog(self.owner.store,write=True) as db:
            db.execute("UPDATE draft_approvals SET delta='{}' WHERE request=?",(self.id,))
        with self.assertRaisesRegex(Rejected,"integrity"):
            self.owner.local("draft_history",dict(id=self.id))
