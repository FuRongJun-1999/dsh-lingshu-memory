"""从文件只读核验和单次启用。两个用户目录均为本次创建的合成沙盒。"""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from lingshu.adapters import backup_package, backup_places, backup_restore, renewal_data
from lingshu.adapters.instance import open_instance
from lingshu.adapters.persona_materials import notes
from lingshu.kernel import Rejected
from lingshu.persona import Persona


class Restore(TestCase):
    def setUp(self):
        """功能名：准备新库与两个独立位置。适用条件：临时用户地址。
        子功能：将已知合成原件导出为一套随机换机文件。不适用条件：不读配置或日常实例。
        """
        tmp = self.enterContext(TemporaryDirectory())
        root = Path(tmp).resolve()
        self.user(root)
        self.store = open_instance(root / "origin", create=True)
        self.owner = owner = Persona(self.store)
        notes(owner, [("library", "展柜", "样例-B471")], "公开合成资料")
        owner.switch("full", owner.dashboard()["revision"])
        secondary = root / "portable"
        secondary.mkdir()
        self.files = root / "a.lingshu", secondary / "a.lingshu-key"
        self.before = renewal_data.stamp(self.store.path.parent)
        backup_package.export(self.store, *self.files)
        self.remote = root / "new"
        self.remote.mkdir()

    def user(self, root):
        """功能名：切换临时用户。适用条件：本测试私有的两个目录。
        子功能：分别模拟有同人格和无同人格的本机。不适用条件：不作为跨账户或跨机证据。
        """
        self.enterContext(patch.dict(os.environ, dict(HOME=str(root), LOCALAPPDATA=str(root),
                                                      USERPROFILE=str(root), DSH_HOME=str(root / "dsh"),
                                                      CODEX_HOME=str(root / "codex"))))

    def view(self):
        """功能名：生成隔离预览。适用条件：样本已导出。
        子功能：禁止业务入口打开、复核来源及版本。不适用条件：不自动确认。
        """
        preview = backup_restore.Preview(*self.files, owner_for=Persona)
        self.addCleanup(preview.close)
        preview.review()
        self.assertEqual(preview.info["owner"], self.store.scope.owner)
        self.assertIn("样例-B471", str(preview.info["records"]))
        with self.assertRaisesRegex(Rejected, "backup_preview"):
            open_instance(preview.copy)
        return preview

    def test_old_persona(self):
        """功能名：同人格只读对照。适用条件：从自选位置导出后回到启动页。
        子功能：不能创建第二个可写入口，关闭不触碰原件。不适用条件：不推断未知目录中的姓名。
        """
        preview = self.view()
        self.assertTrue(preview.shared)
        with self.assertRaisesRegex(Rejected, "backup_duplicate"):
            preview.activate()
        preview.close()
        self.assertFalse(preview.area.exists())
        self.assertFalse(backup_places.restored())
        self.assertEqual(renewal_data.stamp(self.store.path.parent), self.before)

    def test_new_persona(self):
        """功能名：空白环境独立启用。适用条件：文件和确认仍有效。
        子功能：保留原件，按人类批准起步，不新建默认库或新连接。不适用条件：不恢复以往访问权。
        """
        self.user(self.remote)
        preview = self.view()
        self.assertEqual(preview.info["mode"], "full")
        root = preview.activate()
        preview.close()
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            preview.activate()
        copy = open_instance(root)
        self.assertEqual(self.store.read().head, copy.read().head)
        self.assertEqual(Persona(copy).dashboard()["mode"], "ask")
        self.assertEqual([row["root"] for row in backup_places.restored()], [root])
        self.assertFalse(backup_places.default_home().exists())
        self.assertTrue(self.view().shared)
        self.assertFalse(any((self.remote / name).exists() for name in ("codex", "dsh")))
        self.assertEqual(renewal_data.stamp(self.store.path.parent), self.before)

    def test_late_change(self):
        """功能名：拒绝旧预览。适用条件：确认时已经过期、换源或副本变化。
        子功能：一次性消费确认并核对工作库原件。不适用条件：不修补损坏材料。
        """
        self.user(self.remote)
        preview = self.view()
        with patch.object(backup_restore, "monotonic", return_value=preview.until + 1):
            with self.assertRaisesRegex(Rejected, "stale_snapshot"):
                preview.activate()
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            preview.activate()
        preview.close()
        preview = self.view()
        preview.info["owner"] = "f" * 32
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            preview.activate()
        preview.close()
        preview = self.view()
        self.files[0].write_bytes(b"changed")
        with self.assertRaisesRegex(Rejected, "history_changed"):
            preview.activate()
        self.assertFalse(backup_places.restored())
        self.assertEqual(renewal_data.stamp(self.store.path.parent), self.before)
