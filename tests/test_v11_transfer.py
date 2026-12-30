"""旧个人库业务注记只能在原始链可核对时移交。"""

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from lingshu.adapters import quick_upgrade, transition, upgrade
from lingshu.adapters.instance import open_instance
from lingshu.adapters.journal import local_store
from lingshu.kernel import Change, Horizon, Note, Rejected, View
from lingshu.plugins import personal_transfer
from lingshu.plugins.contact_records import Person, annotate
from lingshu.plugins.search import builtins


class PersonalTransferTests(TestCase):
    """功能名：个人版移交的证据边界。适用条件：新建的本地试验库。
    子功能：来源、改版、反向复核、原库未动。不适用条件：用户真实历史。
    """

    def setUp(self):
        """功能名：准备旧版工作区。适用条件：每个用例开始前。
        子功能：提供固定时间和独立路径。不适用条件：已有用户数据。
        """
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "old"
        self.root.mkdir(mode=0o700)
        self.dest = self.root.parent / "new"
        self.old = local_store(self.root, create=True)
        self.time = datetime(2026, 1, 1, tzinfo=UTC)

    def edit(self, token, previous=None):
        """功能名：生成人物资料改版。适用条件：旧库已建立。
        子功能：填入真实来源标志。不适用条件：改写业务版本。
        """
        view = View(self.old.read(), Horizon(self.time, self.time), builtins().enabled)
        return annotate(view, token, Person("甲", token, ()), previous=previous)

    def write(self, change, token):
        """功能名：写入测试版本。适用条件：已有试验库。
        子功能：保留正常内核检查。不适用条件：跨库传递。
        """
        self.old.write(
            (change,), expected=self.old.read().head, known=self.time, token=token
        )

    def test_only_verified_records_round_trip(self):
        """功能名：核对两版人物资料。适用条件：人物资料有改版。
        子功能：保留链和旧副本，缺少读取器时拒绝。不适用条件：更改本人认可。
        """
        one = self.edit("first")
        self.write(one, "first")
        self.write(self.edit("next", one.note), "next")
        prior = self.old.read()
        with self.assertRaises(Rejected):
            quick_upgrade.review(self.root)
        report = upgrade.inventory(self.root, codec=personal_transfer)
        self.assertEqual((report["annotations"], report["protected"]), (2, 0))
        upgrade.rehearse(self.root, self.dest, reviewed=report, codec=personal_transfer)
        migrated = open_instance(self.dest / "rehearsal").read()
        self.assertEqual(
            upgrade._replay(migrated, prior.scope, personal_transfer).dump(),
            prior.dump(),
        )
        self.assertEqual(self.old.read().dump(), prior.dump())

    def test_damaged_control_blocked_before_backup(self):
        """功能名：拒绝来源不明的控制资料。适用条件：旧账本格式正确但注记被换。
        子功能：即使旧版本已被替代也须核对。不适用条件：按标题修复。
        """
        one = self.edit("first")
        self.write(replace(one, note=replace(one.note, source="unbound")), "first")
        self.write(self.edit("next", one.note), "next")
        with self.assertRaises(Rejected):
            transition.plan(self.root, codec=personal_transfer)
        self.assertFalse(self.dest.exists())

    def test_private_and_changed_still_blocked(self):
        """功能名：拦截范围变化。适用条件：审阅后旧库又改动。
        子功能：私有记录不进入共同资料，拒绝先前确认。不适用条件：忽略旧归属。
        """
        self.write(self.edit("first"), "first")
        report = quick_upgrade.review(self.root, codec=personal_transfer)
        n = Note(
            "ai.private",
            "diary",
            "message",
            "旧资料",
            "保留",
            "原工作",
            self.time,
            "owner",
        )
        self.write(Change("add", note=n), "added")
        with self.assertRaises(Rejected):
            quick_upgrade.prepare(self.root, self.dest, report, codec=personal_transfer)
        self.assertEqual(
            upgrade.inventory(self.root, codec=personal_transfer)["protected"], 1
        )
        self.assertFalse(self.dest.exists())
