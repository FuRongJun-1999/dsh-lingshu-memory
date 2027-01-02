"""S1.06 一键恢复的本地提交与中断。"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from lingshu.adapters import assistant, repair
from lingshu.kernel.model import Rejected


class Recovery(unittest.TestCase):
    def sample(self):
        """功能名：生成两个隔离设置文件。适用条件：只验证路径切换事务。
        子功能：使用与正式环境相同的排他与原子保存。不适用条件：不连接用户真实助手。
        """
        root = Path(self.enterContext(TemporaryDirectory()))
        changes = []
        for index in (1, 2):
            path = root / f"assistant{index}.toml"
            path.write_bytes(b"# prior\r\n")
            changes.append((path, "codex", "# prior\r\n", "# next\r\n"))
        return changes

    def test_interruption_before_or_after_replacement(self):
        """功能名：防止只切换一个入口。适用条件：第二次保存前或替换后中断。
        子功能：核对原始内容和锁回收。不适用条件：不模拟物理断电或强行终止进程。
        """
        original = assistant._save
        for after in (False, True):
            items = self.sample()

            def saving(path, prior, text, host):
                """功能名：注入第二份保存的中断。适用条件：回滚前的目标写入。
                子功能：分别覆盖替换前后。不适用条件：不干预还原操作。
                """
                if path == items[1][0] and text == items[1][3]:
                    if after:
                        original(path, prior, text, host)
                    raise OSError("interrupted")
                original(path, prior, text, host)

            with patch.object(assistant, "_save", saving):
                self.assertEqual(repair._switch(items), 15)
            for path, _, raw, _ in items:
                self.assertEqual(path.read_bytes(), raw.encode())
                self.assertFalse(path.with_name(path.name + ".lock").exists())

    def test_concurrent_replacement_during_rollback(self):
        """功能名：另一个编辑者先于回退完成。适用条件：第二个连接保存失败。
        子功能：保留后来者的设置，明确报告回退不完整。不适用条件：不接触真实连接。
        """
        items = self.sample()
        original = assistant._save

        def saving(path, prior, text, host, **options):
            """功能名：模拟两次保存之间的改写。适用条件：测试目录内的两份设置。
            子功能：写入第三方内容后中断第二笔。不适用条件：不启动宿主。
            """
            if path == items[1][0]:
                items[0][0].write_bytes(b"# newer")
                raise OSError("interrupted")
            original(path, prior, text, host, **options)

        with patch.object(assistant, "_save", saving):
            self.assertEqual(repair._switch(items), 16)
        self.assertEqual(items[0][0].read_bytes(), b"# newer")
        self.assertEqual(items[1][0].read_bytes(), items[1][2].encode())

    def test_stale_semantics(self):
        """功能名：核对持有人撤回或更换入口。适用条件：计划生成后有其他修改。
        子功能：重读发现已断开时整组不动，保留外部变更。不适用条件：不尝试重连。
        """
        items = self.sample()
        items[1][0].write_bytes(b"# disconnected")
        with self.assertRaises(Rejected):
            repair._switch(items)
        self.assertEqual(items[0][0].read_bytes(), items[0][2].encode())
        self.assertEqual(items[1][0].read_bytes(), b"# disconnected")
