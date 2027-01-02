"""单人格版本分开保存、断点恢复与分支重选。"""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from lingshu.adapters import quick_upgrade, renewal, renewal_data, transition
from lingshu.adapters.instance import catalog, open_instance
from lingshu.adapters.journal import local_store
from lingshu.kernel import Rejected
from lingshu.persona import Persona


class RenewalTests(TestCase):
    """功能名：可撤回的 1.0.10 升级。适用条件：只操作临时资料。
    子功能：权限与隔离、回执、损坏、停写及分歧。不适用条件：模拟真实宿主载入。
    """

    def setUp(self):
        """功能名：隔离复现无标记的实例。适用条件：每个测试单独开库。
        子功能：隔离两个助手设置。不适用条件：用新包代替公开包的端到端验收。
        """
        self.base = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(
            patch.dict(
                os.environ,
                dict(
                    DSH_HOME=str(self.base / ".dsh"),
                    CODEX_HOME=str(self.base / ".codex"),
                ),
            )
        )
        self.old = self.base / "legacy"
        # 模拟没有新版工作库登记功能的老程序，避免在建造旧格式样本时误登记正式主库。
        from lingshu.adapters.instance_data import open_clean
        store = open_clean(self.old, create=True)
        persona = Persona(store)
        self.handle = persona.agent("identity", dict(task="合成工作"))["conversation"]
        self.request = persona.agent(
            "remember",
            dict(
                conversation=self.handle,
                title="合成记忆",
                content="待确认",
                area="session",
            ),
        )
        with catalog(store, write=True) as db:
            db.execute("DROP TABLE lingshu_format")
        self.obsolete = store

    def activate(self):
        """功能名：从旧版开始。适用条件：未停写的旧版原件。
        子功能：真实预览和启用。不适用条件：选择完整副本。
        """
        return renewal.activate(self.old, renewal.preview(self.old), source="old")[0]

    def test_no_implicit_write_and_guarded_return(self):
        """功能名：未审阅不能升级。适用条件：原件有待批和界面附属记录。
        子功能：验证旧版、版本标记、原件停写和旧审核票据。不适用条件：转换不明目录。
        """
        for name in renewal_data.SIDECARS:
            (self.old / name).write_bytes(b"{}")
        (self.old / "unrelated.data").write_bytes(b"foreign")
        before = renewal_data.stamp(self.old)
        with self.assertRaisesRegex(Rejected, "older_instance"):
            open_instance(self.old)
        active = self.activate()
        self.assertFalse((active / "unrelated.data").exists())
        for name in renewal_data.SIDECARS:
            self.assertEqual((active / name).read_bytes(), b"{}")
        with self.assertRaisesRegex(Rejected, "upgrade_frozen"):
            self.obsolete.read()
        owner = Persona(open_instance(active))
        pending = owner.dashboard()["pending"]
        self.assertEqual([p["id"] for p in pending], [self.request["id"]])
        snapshot = renewal.rollback_preview(self.old)
        owner.switch("full", 0)
        with self.assertRaises(Rejected):
            renewal.rollback(self.old, snapshot)
        latest = renewal.rollback_preview(self.old)
        self.assertEqual(latest["latest"]["mode"], "full")
        full, _, _ = renewal.rollback(self.old, latest)
        self.assertEqual(renewal_data.stamp(self.old), before)
        self.assertEqual(Persona(open_instance(full)).dashboard()["mode"], "full")
        self.assertEqual(Persona(self.obsolete).dashboard()["mode"], "ask")
        with self.assertRaisesRegex(Rejected, "upgrade_frozen"):
            owner.dashboard()

    def test_resume_each_cut(self):
        """功能名：验证两个停写点中断。适用条件：已明确确认。
        子功能：接入时中断与断开时中断，重开不重复写。不适用条件：替代断电实测。
        """
        with patch.object(renewal.links, "move", side_effect=OSError("interruption")):
            with self.assertRaises(OSError):
                self.activate()
        state, dest = renewal.status(self.old)
        self.assertEqual(state, "activating")
        with self.assertRaises(Rejected):
            open_instance(dest / "instance")
        active, _ = renewal.resume(self.old)
        self.assertEqual(renewal.resume(self.old)[0], active)
        with patch.object(quick_upgrade, "detach", side_effect=OSError("interruption")):
            with self.assertRaises(OSError):
                renewal.rollback(self.old, renewal.rollback_preview(self.old))
        self.assertEqual(renewal.status(self.old)[0], "returning")
        with self.assertRaises(Rejected):
            open_instance(active)
        with self.assertRaises(Rejected):
            self.obsolete.read()
        result = renewal.finish(self.old)
        self.assertEqual(result[0], dest / "return/complete")
        self.assertIsNone(renewal.status(self.old))
        self.assertEqual(
            len(Persona(open_instance(result[0])).dashboard()["pending"]), 1
        )

    def test_corrupt_backup_and_foreign_owner(self):
        """功能名：备份变化时停下。适用条件：旧副本被替换。
        子功能：确认两份资料均未被改写。不适用条件：自动修补。
        """
        active = self.activate()
        before = renewal_data.stamp(active)
        (active.parent / "original/journal.json").write_bytes(b"{}")
        with self.assertRaisesRegex(Rejected, "backup_changed"):
            renewal.rollback_preview(self.old)
        self.assertEqual(before, renewal_data.stamp(active))
        self.assertEqual(renewal.status(self.old)[0], "active")

    def test_both_sides_checked_after_preview(self):
        """功能名：用户选择需要与两份资料一致。适用条件：已经回退一次。
        子功能：分别修改旧版或新版时，即使只选其中一份也要求重新核对。不适用条件：自动合并。
        """
        self.activate()
        kept, _, _ = renewal.rollback(self.old, renewal.rollback_preview(self.old))
        first = renewal.preview(self.old)
        owner = Persona(open_instance(kept))
        owner.switch("full", 0)
        with self.assertRaises(Rejected):
            renewal.activate(self.old, first, source="old")
        second = renewal.preview(self.old)
        self.assertTrue(second["after_return"])
        Persona(self.obsolete).switch("full", 0)
        with self.assertRaises(Rejected):
            renewal.activate(self.old, second, source="complete")
        final = renewal.preview(self.old)
        self.assertTrue(final["old_changed"] and final["new_changed"])
        self.assertEqual(renewal.retained(self.old, final), kept)

    def test_keep_other_assistant_without_recording_secrets(self):
        """功能名：非托管设置保持原样。适用条件：助手另有人工命令和私有字段。
        子功能：配置变化使旧预览失效，升级回执不含配置正文。不适用条件：执行设置的命令。
        """
        path = self.base / ".codex/config.toml"
        path.parent.mkdir(mode=0o700)
        old = '[mcp_servers.lingshu]\ncommand="other"\nargs=[]\n# private-marker\n'
        path.write_bytes(old.encode())
        first = renewal.preview(self.old)
        self.assertNotIn("private-marker", str(first))
        path.write_bytes((old + "# changed\n").encode())
        with self.assertRaises(Rejected):
            renewal.activate(self.old, first, source="old")
        active = self.activate()
        self.assertNotIn(
            b"private-marker", (active.parent / "upgrade.json").read_bytes()
        )
        self.assertEqual(path.read_bytes(), (old + "# changed\n").encode())

    def test_reopen_by_directory_identity(self):
        """功能名：从原目录的不同名称恢复升级。适用条件：旧资料的本机有效路径。
        子功能：Windows 支持时使用实际短名，复查中断、反查、退回与再升级。不适用条件：放宽对链接的限制。
        """
        original = self.old.resolve(strict=True)
        alias = self.old
        if os.name == "nt":
            import ctypes

            short = ctypes.WinDLL("kernel32", use_last_error=True).GetShortPathNameW
            short.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint]
            result = ctypes.create_unicode_buffer(32768)
            size = short(str(original), result, len(result))
            if 0 < size < len(result):
                alias = Path(result.value)
        self.assertTrue(original.samefile(alias))
        with patch.object(renewal.links, "move", side_effect=OSError("interruption")):
            with self.assertRaisesRegex(OSError, "interruption"):
                renewal.activate(alias, renewal.preview(alias), source="old")
        state, dest = renewal.status(original)
        self.assertEqual(state, "activating")
        self.assertEqual(renewal.status(alias), (state, dest))
        active, _ = renewal.resume(original)
        self.assertTrue(renewal.origin(active).samefile(original))
        self.assertEqual(renewal.resume(alias)[0], active)
        kept, _, _ = renewal.rollback(alias, renewal.rollback_preview(original))
        preview = renewal.preview(original)
        self.assertEqual(renewal.retained(alias, preview), kept)
        restored, _ = renewal.activate(original, preview, source="complete")
        self.assertEqual(renewal.status(alias), ("active", restored.parent))

    def test_selected_source_rejects_other_directories(self):
        """功能名：目录别名不能替换已确认的来源。适用条件：核对已激活副本。
        子功能：拒绝同名异处、父目录跳转、错误回执及身份不符。不适用条件：读取其他资料。
        """
        active = self.activate()
        selected = active.parent / "selected.json"
        record = transition._read(selected)
        foreign = self.base / "other" / self.old.name
        foreign.mkdir(parents=True, mode=0o700)
        before = renewal_data.stamp(active)
        for wrong in (foreign, self.old / ".." / self.old.name, Path("legacy")):
            with self.subTest(wrong=wrong):
                transition._write(selected, dict(record, path=str(wrong)))
                with self.assertRaisesRegex(Rejected, "history_changed"):
                    renewal.status(self.old)
        transition._write(selected, record)
        with patch.object(renewal.assistant_targets, "receipt", return_value=foreign / "selected.json"):
            with self.assertRaisesRegex(Rejected, "history_changed"):
                renewal.status(self.old)
        with patch.object(renewal.assistant_targets, "_identity", return_value=[0, 0]):
            with self.assertRaisesRegex(Rejected, "history_changed"):
                renewal.status(self.old)
        self.assertEqual(renewal_data.stamp(active), before)
        self.assertEqual(renewal.status(self.old)[0], "active")

    def test_legacy_109_source(self):
        """功能名：复用 1.0.9 升级后的旧版人格。适用条件：已在上代启动器完成过升级。
        子功能：双层回退按逆序恢复，不误判临时停写。不适用条件：跳过其中一次核对。
        """
        original = self.base / "109"
        original.mkdir(mode=0o700)
        local_store(original, create=True)
        dest = self.base / "earlier"
        quick_upgrade.prepare(original, dest, quick_upgrade.review(original))
        old = quick_upgrade.activate(dest)["path"]
        with catalog(open_instance(old), write=True) as db:
            db.execute("DROP TABLE lingshu_format")
        current, _ = renewal.activate(old, renewal.preview(old), source="old")
        self.assertEqual(quick_upgrade.phase(dest), "active")
        self.assertEqual(renewal.origin(current), old)
        with self.assertRaises(Rejected):
            transition.rollback_preview(original, dest)
        renewal.rollback(old, renewal.rollback_preview(old))
        report = transition.rollback_preview(original, dest)
        transition.rollback(original, dest, expected=report["stamp"])
        self.assertTrue(quick_upgrade.finish(dest))
        self.assertEqual(quick_upgrade.phase(dest), "returned")
