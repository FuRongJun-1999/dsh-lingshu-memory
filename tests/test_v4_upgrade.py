"""只用合成资料。迁移预演绝不接触日常配置和目录。"""
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import test_shared_journal
from lingshu.adapters.instance import open_instance
from lingshu.adapters.journal import local_store
from lingshu.adapters.proposal_box import ProposalBox
from lingshu.adapters.records import Records
from lingshu.adapters.upgrade import inventory, rehearse
from lingshu.kernel import Change, Note, Rejected
from lingshu.persona import Persona


class UpgradeTests(TestCase):
    def setUp(self):
        """功能名：准备个人升级副本。适用条件：临时旧格式目录。
        子功能：写入一份有原话的日记。不适用条件：不访问日常旧库。
        """
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source = Path(tmp.name) / "source"
        self.dest = self.source.parent / "audit"
        self.source.mkdir(mode=0o700)
        self.old = local_store(self.source, create=True)
        self.now = datetime(2026, 1, 1, tzinfo=UTC)
        self.note = Note("one", "diary", "message", "旧约定", "周三", "安排", self.now, "source")
        self.add(Change("add", note=self.note, utterance="周三来"))

    def add(self, *changes):
        """功能名：补充旧版历史。适用条件：已建立单人账本。
        子功能：以上一版为前提写入一批合成事件。不适用条件：不替代预演核对。
        """
        log = self.old.read()
        self.old.write(changes, expected=log.head, token=f"old-{len(log.commits)}", known=self.now)

    def test_preview_and_compare(self):
        """功能名：验证独立预演。适用条件：旧库已有订正、反证和撤回。
        子功能：比对旧库与备份并验证原话和引用。不适用条件：不把凭据带入副本。
        """
        corrected = replace(self.note, id="two", body="周四")
        self.add(Change("correct", "one", corrected))
        self.add(Change("add", note=replace(self.note, id="three", body="反例", against=("two",))))
        self.add(Change("withdraw", "three"))
        before = self.old.read().dump()
        (self.source / "do-not-copy.key").write_text("fixture", encoding="utf8")
        report = inventory(self.source)
        self.assertEqual((report["versions"], report["withdrawn"]), (3, 1))
        self.assertTrue(report["eligible"])
        outcome = rehearse(self.source, self.dest, reviewed=report)
        self.assertFalse(outcome["switched"])
        self.assertFalse((self.dest / "original" / "do-not-copy.key").exists())
        self.assertEqual(self.old.read().dump(), before)
        self.assertEqual(local_store(self.dest / "original").read().dump(), before)
        person = Persona(open_instance(self.dest / "rehearsal"))
        self.assertEqual(person.dashboard()["mode"], "ask")
        with self.assertRaises(Rejected):
            rehearse(self.source, self.dest, reviewed=report)
        self.assertEqual(person.store.read().commits[0].changes[0].utterance, "周三来")
        self.assertEqual(person.store.read().commits[2].changes[0].note.against, ("two",))

    def test_pending_duplicate_wrong_owner_and_changed(self):
        """功能名：拦截不确定归属。适用条件：盘点后新增待审和重复项。
        子功能：复核旧摘要、待办和其他人格。不适用条件：不决定合并策略。
        """
        report = inventory(self.source)
        box = ProposalBox(self.old, "安排")
        box.propose(dict(head=self.old.read().head, title="等待", body="待审", source="合成",
                         when="测试", why="测试"))
        self.add(Change("add", note=replace(self.note, id="dup")))
        changed = inventory(self.source)
        self.assertEqual((changed["pending"], changed["duplicates"]), (1, 1))
        with self.assertRaisesRegex(Rejected, "history_changed"):
            rehearse(self.source, self.dest, reviewed=report)
        with self.assertRaisesRegex(Rejected, "review_required"):
            rehearse(self.source, self.dest, reviewed=changed)
        self.assertFalse(self.dest.exists())
        other = self.source.parent / "other"
        open_instance(other, create=True)
        self.assertEqual(inventory(other)["kind"], "unassigned")

    def test_no_hidden_switch_on_interruption(self):
        """功能名：验证中断保护。适用条件：备份后模拟创建失败。
        子功能：重读源和备份，检测写入伴随文件。不适用条件：不自动切换。
        """
        report = inventory(self.source)
        with patch("lingshu.adapters.upgrade.open_clean", side_effect=OSError("interruption")) as create:
            with self.assertRaisesRegex(OSError, "interruption"):
                rehearse(self.source, self.dest, reviewed=report)
        create.assert_called_once_with(self.dest / "rehearsal", create=True)
        self.assertFalse((self.dest / "rehearsal").exists())
        self.assertEqual(inventory(self.source), report)
        self.assertEqual(local_store(self.dest / "original").read().dump(), self.old.read().dump())
        (self.source / "journal.sqlite3-wal").write_bytes(b"writing")
        with self.assertRaisesRegex(Rejected, "stop_writers"):
            inventory(self.source)

    def test_managed_and_shared_separate(self):
        """功能名：验证受限资料只统计。适用条件：两个主体和一份共库。
        子功能：盘点前后比对类型并阻止直接预演。不适用条件：不返回原话。
        """
        case = test_shared_journal.Shared()
        self.addCleanup(case.doCleanups)
        case.setUp()
        other = Records(case.t.home, "demo", "yu", "other")
        other.submit("add", scope="session:other", token="other1", part="diary", title="私有", content="受限原话")
        report = inventory(case.t.home)
        self.assertEqual(report["kind"], "managed")
        self.assertGreaterEqual(report["subjects"], 2)
        self.assertNotIn("受限原话", str(report))
        with self.assertRaisesRegex(Rejected, "review_required"):
            rehearse(case.t.home, self.dest, reviewed=report)
        case.migrate()
        shared = inventory(case.t.home)
        self.assertEqual(shared["kind"], "shared")
        self.assertFalse(shared["eligible"])
        self.assertGreater(shared["personal_batches"], 0)
