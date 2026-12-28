"""升级全程只用临时合成目录和旧夹具。"""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

import test_shared_journal
import test_v4_upgrade
from lingshu.adapters import transition as move
from lingshu.adapters.instance import catalog, open_instance
from lingshu.adapters.journal import local_store
from lingshu.adapters.records import Records
from lingshu.kernel import Change, Rejected
from lingshu.persona import Persona


class TransitionTests(TestCase):
    def setUp(self):
        """功能名：准备旧账本。适用条件：临时合成目录。
        子功能：复用真实本地文件端口。不适用条件：不接触日常数据。
        """
        self.t = t = test_v4_upgrade.UpgradeTests()
        self.addCleanup(t.doCleanups)
        t.setUp()
        self.origin, self.dest = t.source, t.dest

    def create(self, root, owner="owner", dest=None):
        """功能名：显式选中一个旧主体。适用条件：已有离线旧库。
        子功能：执行盘点、备份、恢复与切换。不适用条件：不批准任何提案。
        """
        dest = dest or self.dest
        move.prepare(root, dest, reviewed=move.plan(root), owner=owner)
        return open_instance(move.activate(root, dest)["path"])

    def shared(self):
        """功能名：准备旧共库。适用条件：临时签发。
        子功能：创建双主体、私有资料和当事人日记。不适用条件：不从旧配置导入。
        """
        case = test_shared_journal.Shared()
        self.addCleanup(case.doCleanups)
        case.setUp()
        t = case.t
        other = Records(t.home, "demo", "yu", "other")
        t.b = other.submit("add", scope="session:other", token="only", part="diary", title="排练", content="另一份")
        return case, other

    def test_subjects_revocation_and_restricted_rollback(self):
        """功能名：逐个受管主体迁入。适用条件：两名原读者。
        子功能：独立人格、拒绝越权、原权撤回与原件回退。不适用条件：不传播旧授权。
        """
        case, other = self.shared()
        t = case.t
        with self.assertRaises(Rejected):
            self.create(t.home, "ghost")
        self.assertFalse(self.dest.exists())
        store = self.create(t.home, "lin")
        separate = self.create(t.home, "yu", self.dest.parent/"other")
        self.assertNotEqual(store.scope.owner, separate.scope.owner)
        self.assertEqual(move.protected_current(store, t.m, t.a["id"])[1]["content"], t.note.body)
        self.assertEqual(move.protected_current(separate, other, t.b["id"])[1]["content"], "另一份")
        with self.assertRaises(Rejected):
            move.protected_current(store, other, t.b["id"])
        with catalog(store) as db:
            self.assertEqual(db.execute("SELECT id FROM restricted_history").fetchall(), [(t.a["id"],)])
        self.assertFalse((self.dest/"original/read-access.json").exists())
        self.assertEqual(move.rollback(t.home, self.dest)["preserved"], 0)
        self.assertEqual(move._fingerprint(self.dest/"return/previous"), move._fingerprint(t.home))
        recovered = open_instance(self.dest/"return/complete")
        t.revoke()
        with self.assertRaises(Rejected):
            move.protected_current(recovered, t.m, t.a["id"])

    def test_protected_handover_stays_restricted(self):
        """功能名：核对受限交接原文迁入。适用条件：同一旧账户中的两位持有人。
        子功能：查验迁前版本、迁后受众、跨工作隔离与旧授权撤回。不适用条件：不把受限交接公开成普通记忆。
        """
        case, outsider = self.shared()
        t = case.t
        row = t.m.submit("add", scope="self:lin", token="handover", part="diary",
                         title="会场交接单", content="检查入口并转交备用门卡")
        store = self.create(t.home, "lin")
        _, item, version = move.protected_current(store, t.m, row["id"])
        self.assertEqual((item["content"], version), ("检查入口并转交备用门卡", row["version"]))
        with self.assertRaises(Rejected):
            move.protected_current(store, outsider, row["id"])
        persona = Persona(store)
        persona.switch("full", 0)
        who = persona.agent("identity", dict(task="会场交接单"))["conversation"]
        result = persona.agent("recall", dict(conversation=who, query="备用门卡", cross=True))
        self.assertFalse(result["items"])
        t.revoke()
        with self.assertRaises(Rejected):
            move.protected_current(store, t.m, row["id"])

    def test_shared_versions_withdrawn_not_public(self):
        """功能名：核对共库受众和撤回。适用条件：受限原文与个人记录同题。
        子功能：逐笔对照隔离表、个人原话和原始撤回，完全访问也不得检索。不适用条件：不开放审批旁路。
        """
        case, _ = self.shared()
        t = case.t
        t.m.submit("withdraw", id=t.a["id"], token="stop", expected=t.a["version"], scope="self:lin")
        case.migrate()
        store = self.create(t.home, "lin")
        with catalog(store) as db:
            self.assertEqual(db.execute("SELECT history FROM restricted_source").fetchone()[0], t.p.read().dump())
            self.assertEqual(db.execute("SELECT count(*) FROM restricted_history").fetchone()[0], 2)
        with self.assertRaises(Rejected):
            move.protected_current(store, t.m, t.a["id"])
        person = Persona(store)
        person.switch("full", 0)
        who = person.agent("identity", dict(task="活动"))["conversation"]
        self.assertEqual(person.agent("recall", dict(conversation=who, query="排练", cross=True))["items"], [])
        self.assertNotIn(t.note.body, str(person.dashboard()))

    def test_old_writer_fork_and_broken_backup(self):
        """功能名：验证两边分叉。适用条件：旧写入者继续写入。
        子功能：盘点后拒绝切换，新旧都有提交时停止回退，不覆盖任何一端。不适用条件：不自动解冲突。
        """
        t = self.t
        move.prepare(t.source, t.dest, reviewed=move.plan(t.source), owner="owner")
        t.add(Change("add", note=replace(t.note, id="late", body="后来")))
        with self.assertRaisesRegex(Rejected, "history_changed"):
            move.activate(t.source, t.dest)
        self.assertFalse((t.dest/"instance").exists())
        another = t.dest.parent/"retry"
        store = self.create(t.source, dest=another)
        store.write((Change("withdraw", target="late"),), token="current", known=t.now, expected=store.read().head)
        old = t.old.read()
        t.add(Change("withdraw", target="one"))
        with self.assertRaisesRegex(Rejected, "history_changed"):
            move.rollback(t.source, another)
        self.assertTrue(t.old.read().includes(old.head))
        self.assertEqual(len(store.read().commits), 3)
        last = t.dest.parent/"broken"
        move.prepare(t.source, last, reviewed=move.plan(t.source), owner="owner")
        next((last/"original").rglob("*.md")).write_bytes(b"damaged")
        with self.assertRaisesRegex(Rejected, "backup_changed"):
            move.activate(t.source, last)

    def test_recovery_at_every_publication(self):
        """功能名：验证三个发布边界和带增量回退。适用条件：先后写入共同、私有、待审资料。
        子功能：模拟每次公布前断电，逐项检查旧程序和完整快照，冻结运行中连接。不适用条件：不模拟物理断盘。
        """
        t = self.t
        plan = move.plan(t.source)
        with patch.object(move, "_publish", side_effect=OSError), self.assertRaises(OSError):
            move.prepare(t.source, t.dest, reviewed=plan, owner="owner")
        self.assertFalse(t.dest.exists())
        move.prepare(t.source, t.dest, reviewed=plan, owner="owner")
        with patch.object(move, "_publish", side_effect=OSError), self.assertRaises(OSError):
            move.activate(t.source, t.dest)
        self.assertFalse((t.dest/"instance").exists())
        store = open_instance(move.activate(t.source, t.dest)["path"])
        store.write((Change("add", note=replace(t.note, id="new", body="新记录")),), token="next",
                    known=t.now, expected=store.read().head)
        person = Persona(store)
        person.switch("full", 0)
        who = person.agent("identity", dict(task="活动"))["conversation"]
        person.agent("remember", dict(conversation=who, area="session", title="私有", content="只在原会话"))
        person.switch("ask", 1)
        person.agent("remember", dict(conversation=who, title="等待", content="待审"))
        before = store.read().dump()
        with patch.object(move, "_publish", side_effect=OSError), self.assertRaises(OSError):
            move.rollback(t.source, t.dest)
        with self.assertRaisesRegex(Rejected, "upgrade_frozen"):
            person.agent("memory_status", {})
        with self.assertRaises(Rejected):
            store.read()
        self.assertFalse((t.dest/"return").exists())
        outcome = move.rollback(t.source, t.dest)
        self.assertEqual((outcome["replayed"], outcome["preserved"], outcome["pending"]), (1, 1, 1))
        self.assertEqual(move.plan(t.source), plan)
        old = local_store(t.dest/"return/previous").read()
        self.assertIn("新记录", old.dump())
        self.assertNotIn("只在原会话", old.dump())
        full = Persona(open_instance(t.dest/"return/complete"))
        self.assertEqual(before, full.store.read().dump())
        self.assertEqual(len(full.dashboard()["pending"]), 1)
        self.assertEqual(full.agent("recall", dict(conversation=who, query="私有"))["items"][0]["content"], "只在原会话")
        other = full.agent("identity", dict(task="活动", resume=True))["conversation"]
        self.assertFalse(full.agent("recall", dict(conversation=other, query="私有", cross=True))["items"])
        with self.assertRaises(Rejected):
            move.rollback(t.source, t.dest)
