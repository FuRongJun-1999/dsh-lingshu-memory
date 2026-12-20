"""隔离比对桌面和 DSH 的本机开库约定。"""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from lingshu import desktop, dsh_mcp
from lingshu.adapters import journal
from lingshu.kernel import Rejected


class HeadlessBindingTests(unittest.TestCase):
    def test_dsh_reads_without_desktop_or_studio(self):
        """功能名：验证无界面进程可以独立创建、写入和重开会话库。
        适用条件：新解释器只看源码和标准库，宿主指定合成会话。
        子功能：禁用界面、自动编目、倒排、复核和标准流传输，交由命令行初始化，用只读连接核对原文，再由桌面回验。
        不适用条件：不启动图形服务，不使用个人目录或在线模型。
        """
        script = """
import json, sys
from pathlib import Path
sys.path.insert(0, ".")
for name in (
    "lingshu.desktop", "lingshu.studio", "webbrowser", "http.server",
    "lingshu.plugins.context_review", "lingshu.plugins.auto_filing",
    "lingshu.plugins.cue_index", "lingshu.plugins.recall_cues",
    "lingshu.adapters.dsh_wire",
):
    sys.modules[name] = None
from lingshu.dsh_mcp import Channel, main
home = Path(sys.argv[1])
sys.argv = ["dsh_mcp", "--init", "--home", str(home), "--session", "A"]
main()
ref = Channel(home, "A", writable=True).call(
    "memory_write", {"content": "青桥联络", "token": "first"}
)
read = Channel(home, "A").call("memory_get", {"id": ref["id"]})
print(json.dumps(read["hits"]))
"""
        with TemporaryDirectory() as tmp:
            result = subprocess.run(
                [sys.executable, "-I", "-S", "-B", "-X", "utf8", "-c", script, tmp],
                cwd=Path(__file__).resolve().parents[1],
                capture_output=True,
                text=True,
                encoding="utf8",
                timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            (hit,) = json.loads(result.stdout.splitlines()[-1])
            self.assertEqual(hit["content"], "青桥联络")
            studio = desktop.session_for("open", dsh_mcp.directory(Path(tmp), "A"))
            detail = studio.request(
                {
                    "op": "detail",
                    "id": hit["id"],
                    "head": studio.store.read().head,
                    "config": studio.config,
                }
            )
            self.assertEqual(detail["body"], hit["content"])

    def test_both_openers_require_the_inspected_history(self):
        """功能名：核对两个入口执行同一开库复查。
        适用条件：目录存在，预读给出的版本不在当前历史中。
        子功能：分别从桌面和 DSH 打开，均应拒绝并保留原账本。
        不适用条件：只检验版本连续性，不判断账号或事实真实性。
        """
        with TemporaryDirectory() as tmp:
            home = Path(tmp)
            folder = dsh_mcp.directory(home, "A")
            folder.mkdir(mode=0o700)
            desktop.session_for("create", folder)
            path = folder / "journal.json"
            before = path.read_bytes()
            with patch.object(journal, "inspect_head", return_value="a" * 64):
                with self.assertRaisesRegex(Rejected, "history_changed"):
                    desktop.session_for("open", folder)
                with self.assertRaisesRegex(Rejected, "history_changed"):
                    dsh_mcp.Channel(home, "A")
            self.assertEqual(path.read_bytes(), before)
