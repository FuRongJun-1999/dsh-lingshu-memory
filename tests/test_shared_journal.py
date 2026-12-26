"""共库迁移和回退只使用临时合成账户。"""

from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

import test_unified_read as fixture
from lingshu.adapters.journal import FileStore
from lingshu.adapters.records import Records
from lingshu.adapters.shared_journal import SharedJournal
from lingshu.kernel import Change, Rejected, Scope
from lingshu.kernel.turn_reads import ReadBudget
from lingshu.studio.session import Session
from lingshu.studio.unified import UnifiedDesk


class Shared(TestCase):
    def setUp(self):
        """功能名：准备个人和受管样本。适用条件：独立目录。子功能：复用双库夹具。不适用条件：外部资料。"""
        self.t = t = fixture.Twins()
        self.addCleanup(t.doCleanups)
        t.setUp()
        self.store = self.bind()
        self.dest = t.home.parent / "returned"

    def bind(self, sid="desk", subject="lin"):
        """功能名：重建实例。适用条件：已有合成签发。子功能：固定项目。不适用条件：设置新权。"""
        t = self.t
        return SharedJournal(Records(t.home, "demo", subject, sid), t.p.scope, t.key)

    def migrate(self):
        """功能名：预演并迁移。适用条件：临时源库。子功能：保存批准指纹。不适用条件：批量发证。"""
        self.plan = self.store.transfer(self.t.folder)["expect"]
        return self.store.transfer(self.t.folder, expect=self.plan)

    def test_roundtrip(self):
        """功能名：核对完整往返。适用条件：两侧都有新增。子功能：保存撤回、重放和历史。不适用条件：真实搬库。"""
        t = self.t
        t.put(Change("correct", "A", replace(t.note, id="B", body="个人限定")))
        source = t.p.read().dump()
        before = t.m.snapshot()
        receipt = self.migrate()
        self.assertEqual(self.store.read().dump(), source)
        self.assertEqual(t.m.snapshot(), before)
        self.assertEqual(t.m.search("个人限定")["hits"], [])
        self.assertFalse((t.home / "journal.sqlite3").exists())
        self.assertFalse((t.home / "journal.json").exists())
        with self.assertRaises(Rejected):
            FileStore(t.home, t.p.scope)
        args = dict(
            changes=(Change("withdraw", target="B"),),
            token="now",
            expected=receipt["head"],
            known=t.now,
        )
        self.assertFalse(self.store.write(**args).duplicate)
        self.assertTrue(self.bind().write(**args).duplicate)
        with self.assertRaises(Rejected):
            self.store.write(**dict(args, changes=(Change("withdraw", target="A"),)))
        self.assertEqual(
            self.store.transfer(t.folder, expect=self.plan)["status"], "already_active"
        )
        self.assertEqual(self.store.verify(t.folder)["added"], 1)
        change = t.m.submit(
            "withdraw",
            token="withdraw",
            id=t.a["id"],
            expected=t.a["version"],
            scope="self:lin",
        )
        with self.assertRaises(Rejected):
            self.store.rollback(self.dest, expect=receipt["expect"])
        self.assertFalse(self.dest.exists())
        latest = self.store.read()
        self.store.rollback(self.dest, expect=self.store.verify()["expect"])
        self.assertEqual(t.p.read().dump(), source)
        with self.assertRaises(Rejected):
            self.store.read()
        with self.assertRaises(Rejected):
            self.bind().transfer(t.folder)
        restored = FileStore(self.dest, t.p.scope)
        self.assertEqual(restored.read().dump(), latest.dump())
        self.assertTrue(restored.write(**args).duplicate)
        self.assertEqual(
            t.m.submit(
                "withdraw",
                token="withdraw",
                id=t.a["id"],
                expected=t.a["version"],
                scope="self:lin",
            )["version"],
            change["version"],
        )
        with self.assertRaises(Rejected):
            t.m.get(t.a["id"])

    def test_original_and_reapproval(self):
        """功能名：拒绝旧批准与旧连接。适用条件：无新增直接导回。子功能：防止同版票据复活。不适用条件：真实权限变更。"""
        self.migrate()
        old = self.bind()
        old.read()
        self.store.rollback(self.dest, expect=self.store.verify()["expect"])
        fresh = self.bind()
        with self.assertRaises(Rejected):
            fresh.transfer(self.dest, expect=self.plan)
        fresh.transfer(self.dest, expect=fresh.transfer(self.dest)["expect"])
        with self.assertRaises(Rejected):
            old.read()
        self.assertEqual(fresh.read(), self.t.p.read())

    def test_joint_reader(self):
        """功能名：工作台统一查证。适用条件：共库试读。子功能：双向不可混查与撤权清屏。不适用条件：真实页面操作。"""
        t = self.t
        t.put(Change("add", note=replace(t.note, id="B", body="仅个人可见")))
        self.migrate()
        s = SharedJournal(t.m, t.p.scope, t.key)
        t.desk = UnifiedDesk(Session(s), t.m, t.key)
        t.select("personal")
        ref = t.read("search", query="仅个人可见")["hits"][0]["ref"]
        self.assertEqual(t.read("get", ref=ref)["item"]["content"], "仅个人可见")
        self.assertTrue(t.read("watch")["active"])
        t.select("managed")
        self.assertEqual(t.read("search", query="仅个人可见")["hits"], [])
        t.revoke()
        t.deny(t.request("watch"))
        with self.assertRaises(Rejected):
            s.read()
        with self.assertRaises(Rejected):
            self.store.rollback(self.dest, expect="old")
        self.assertFalse(self.dest.exists())

    def test_policy(self):
        """功能名：复查持有人资格。适用条件：不同主体与执行人。子功能：只读不能导出。不适用条件：日常账户。"""
        t = self.t
        self.migrate()
        for invalid in (
            self.bind("agent"),
            self.bind("other", "yu"),
            SharedJournal(t.m, Scope("other", "lin"), t.key),
        ):
            with self.assertRaises(Rejected):
                invalid.read()
        limited = self.bind("second")
        self.assertEqual(limited.read(), t.p.read())
        with self.assertRaises(Rejected):
            limited.rollback(self.dest, expect=limited.verify()["expect"])
        with self.assertRaises(Rejected):
            limited.write(
                (Change("withdraw", target="A"),),
                expected=t.p.read().head,
                token="w",
                known=t.now,
            )
        t.key.write_bytes(bytes(32))
        with self.assertRaises(Rejected):
            self.store.read()

    def test_source_changes(self):
        """功能名：拒绝来源换版。适用条件：旧清单审批。子功能：迁入前后检测分叉。不适用条件：自动合并。"""
        t = self.t
        ticket = self.store.transfer(t.folder)
        t.put(Change("add", note=replace(t.note, id="B")))
        with self.assertRaises(Rejected):
            self.store.transfer(t.folder, expect=ticket["expect"])
        self.migrate()
        t.put(Change("withdraw", target="A"))
        with self.assertRaises(Rejected):
            self.store.verify(t.folder)
        with self.assertRaises(Rejected):
            self.store.rollback(t.folder, expect=self.store.verify()["expect"])

    def test_recovery(self):
        """功能名：中断恢复。适用条件：原件已写或导回清单待发布。子功能：无半批可读、重试同目录。不适用条件：模拟硬件掉电。"""
        t = self.t
        ticket = self.store.transfer(t.folder)["expect"]
        with patch(
            "lingshu.adapters.shared_journal._restore", side_effect=Rejected("stop")
        ):
            with self.assertRaises(Rejected):
                self.store.transfer(t.folder, expect=ticket)
        with self.assertRaises(Rejected):
            self.bind().read()
        self.store.transfer(t.folder, expect=ticket)
        token = self.store.verify()["expect"]
        with patch(
            "lingshu.adapters.shared_journal.atomic_write_text", side_effect=OSError
        ):
            with self.assertRaises(OSError):
                self.store.rollback(self.dest, expect=token)
        self.assertFalse((self.dest / "journal.json").exists())
        with self.assertRaises(Rejected):
            self.bind().read()
        with self.assertRaises(Rejected):
            self.bind().rollback(self.dest.with_name("elsewhere"), expect=token)
        fresh = self.bind()
        self.assertEqual(fresh.verify()["status"], "returning")
        for status, reason in (("returning", "return_pending"), ("returned", "returned")):
            self.assertEqual(fresh.verify()["status"], status)
            for check_state in (lambda: fresh.verify(t.folder), fresh.check_access, fresh.read):
                with self.subTest(state=status), self.assertRaisesRegex(Rejected, "^" + reason + "$"):
                    check_state()
            if status == "returning":
                fresh.rollback(self.dest, expect=token)
        self.assertEqual(
            FileStore(self.dest, t.p.scope).read().dump(), t.p.read().dump()
        )

    def test_budget_and_integrity(self):
        """功能名：受限读取。适用条件：原文有预算或损坏。子功能：核对字节限制和派生检索。不适用条件：线上负载。"""
        self.migrate()
        with self.assertRaises(Rejected):
            self.store.read_bounded(ReadBudget(max_input_bytes=1))
        self.assertEqual(self.store.read_bounded(ReadBudget()), self.t.p.read())
        self.assertEqual(self.store.read(), self.t.p.read())
        path = next((self.t.home / "originals" / "utterance").rglob("*.md"))
        raw = path.read_bytes()
        path.write_bytes(raw[:-1] + b"x")
        with self.assertRaises(Rejected):
            self.store.read()
        self.assertEqual(self.t.m.get(self.t.a["id"])["verification"], "unverified")
