"""额外核对四个实测 DSH 版本与原生插件声明，保留冻结的双版本基线。"""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from lingshu import dsh_bridge
from lingshu.kernel.ledger import canonical
from lingshu.kernel.model import Rejected


class SupportedHosts(TestCase):
    """功能名：验证扩展支持列表。适用条件：与原版相同的临时宿主布局。
    子功能：核对 Python 和 npm 声明一致。不适用条件：代替各宿主实装。
    """

    def test_host_version(self):
        """功能名：从程序目录读取精确版本。
        适用条件：四个已适配版本和不完整宿主。
        子功能：接受四个固定版本，拒绝目录伪装、缺失、损坏及近似版本。
        不适用条件：真实原生运行另测。
        """
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "package.json").write_text(
                '{"version":"0.3.0-rc.5"}', encoding="utf8"
            )
            package = root / "node_modules/@deepseek-ai/dsh/package.json"
            package.parent.mkdir(parents=True)
            for invalid in (
                None,
                "{",
                "[]",
                "{}",
                '{"version":"0.3.0-rc.50"}',
                '{"version":"0.4.1-alpha.10"}',
                '{"version":"0.4.1"}',
            ):
                if invalid is not None:
                    package.write_text(invalid, encoding="utf8")
                with self.assertRaisesRegex(Rejected, "version"):
                    dsh_bridge.host_version(root)
            verified = ("0.2.2-rc.5", "0.3.0-rc.2", "0.3.0-rc.3", "0.3.0-rc.4", "0.3.0-rc.5", "0.4.0-rc.1", "0.4.0-rc.2", "0.4.1-alpha.1")
            self.assertEqual(dsh_bridge.HOST_VERSIONS, verified)
            project = Path(__file__).resolve().parents[1]
            manifest = (project / "scripts/dsh_npm/package.json").read_text("utf8")
            self.assertIn('"dsh": "' + " || ".join(verified) + '"', manifest)
            for tag in verified:
                package.write_text(canonical({"version": tag}), encoding="utf8")
                self.assertEqual(dsh_bridge.host_version(root), tag)
