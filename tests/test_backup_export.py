"""加密导出和文件边界。所有写入均落在新建的临时文件夹。"""

from io import BytesIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from lingshu.adapters import backup_access, backup_package as package, backup_seal as seal
from lingshu.adapters.instance import open_instance
from lingshu.kernel import Rejected


class BackupExport(TestCase):
    def setUp(self):
        """功能名：构造仅本测试可见的实例。适用条件：临时目录。
        子功能：隔离工作库、暂存与交付。不适用条件：不使用外部配置。
        """
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = root = Path(tmp.name).resolve()
        self.enterContext(patch.dict(os.environ, dict(HOME=str(root), LOCALAPPDATA=str(root))))
        self.store = open_instance(root / "only", create=True)
        self.box = root / "copy.lingshu"

    def test_provider_or_platform(self):
        """功能名：核验组件及系统边界。适用条件：完整 Python 安装。
        子功能：禁用组件时无文件，不支持账户保护的平台停止。不适用条件：不要求非 Windows 实现账户保护。
        """
        self.assertTrue(seal.provider().encrypt_io)
        away = self.root / "away"
        away.mkdir()
        recovery = away / "sample.lingshu-key"
        with patch.dict("sys.modules", pyrage=None):
            self.assertEqual(backup_access.capabilities(), dict(portable=False, account=False))
            # 配套文件模式不依赖 Windows，单独验证缺组件的失败路径。
            with self.assertRaisesRegex(Rejected, "backup_component"):
                package.export(self.store, self.box, recovery)
            reason = "backup_component" if os.name == "nt" else "backup_windows"
            with self.assertRaisesRegex(Rejected, reason):
                package.export(self.store, self.box)
        if os.name != "nt":
            self.assertEqual(backup_access.capabilities(), dict(portable=True, account=False))
            with self.assertRaisesRegex(Rejected, "backup_windows"):
                package.export(self.store, self.box)
        self.assertFalse(self.box.exists())
        self.assertFalse(recovery.exists())

    def test_locations(self):
        """功能名：核对拒绝位置。适用条件：临时工作库与已有文件。
        子功能：拒绝原目录、回跳、设备与已有目标。不适用条件：不接触外部共享。
        """
        self.box.write_bytes(b"keep")
        for target in [self.box, package.scratch() / "x", self.store.path.parent / "x",
                       self.root / "only" / ".." / "y", self.root / "file:stream", Path("relative")]:
            with self.subTest(target=target.name), self.assertRaises(Rejected):
                package.export(self.store, target)
        self.assertEqual(self.box.read_bytes(), b"keep")

    @skipUnless(os.name == "nt", "current user DPAPI requires Windows")
    def test_account_and_integrity(self):
        """功能名：独立导出的材料与完整性。适用条件：Windows 当前用户。
        子功能：两包材料独立，坏文件、截断和附加内容失败。不适用条件：另一账户由独立 Windows 验收。
        """
        package.export(self.store, self.box)
        other = self.root / "other"
        package.export(self.store, other)
        with seal.reader(self.box) as first, seal.reader(other) as second:
            self.assertNotEqual(seal.account(seal.header(first), unlock=True),
                                seal.account(seal.header(second), unlock=True))
        one = self.box.read_bytes()
        for data in [one[:4], one[:-1], one + b"extra", one[:-1] + bytes([one[-1] ^ 1])]:
            other.write_bytes(data)
            with self.assertRaises(Rejected):
                seal.unseal(other, BytesIO())
        self.assertEqual(self.box.read_bytes(), one)
        self.assertFalse(list(package.scratch().iterdir()))

    def test_separate_companion(self):
        """功能名：自动生成、分开放置、原件读回。适用条件：独立本地目录。
        子功能：重名与错误配套拒绝，失败后旧件仍完好。不适用条件：不推测外部同步状态。
        """
        folder = self.root / "away"
        folder.mkdir()
        key = folder / "recovery"
        with self.assertRaisesRegex(Rejected, "backup_separate"):
            package.export(self.store, self.box, self.root / "here")
        self.assertFalse(self.box.exists())
        created = []
        receipt = package.export(self.store, self.box, key, created)
        self.assertEqual(receipt["kind"], "portable")
        self.assertEqual(created, [key, self.box])
        raw = self.box.read_bytes()
        self.assertNotIn(seal.read_recovery(key), raw)
        with self.assertRaisesRegex(Rejected, "backup_missing"):
            seal.unseal(self.box, BytesIO())
        with self.assertRaisesRegex(Rejected, "backup_exists"):
            package.export(self.store, self.root / "other", key)
        plain = BytesIO()
        seal.unseal(self.box, plain, key)
        self.assertEqual(package.unpack(plain, "portable")["overview"]["owner"], self.store.scope.owner)
        self.assertEqual(raw, self.box.read_bytes())

    def test_interruption_after_key(self):
        """功能名：检查单独保留的恢复文件。适用条件：保存材料后交付失败。
        子功能：只报告新生成的文件，阻断临时材料丢失或被替换。不适用条件：不清理既有用户文件。
        """
        folder = self.root / "separate"
        folder.mkdir()
        key = folder / "recovery"
        created = []
        with patch.object(package, "deliver", side_effect=PermissionError()):
            with self.assertRaises(PermissionError):
                package.export(self.store, self.box, key, created)
        self.assertEqual(created, [key])
        self.assertTrue(key.exists())
        self.assertFalse(self.box.exists())
        self.assertFalse(list(package.scratch().iterdir()))
