"""只用手写的临时会话测试只读入口。"""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from lingshu.legacy import inspect


class Preview(unittest.TestCase):
    def setUp(self):
        """功能名：准备副本。适用条件：合成数据。子功能：构造同文异角色。不适用条件：不使用个人历史。"""
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "session.jsonl"
        self.file.write_text(
            "\n".join(
                json.dumps(row)
                for row in (
                    dict(type="session", id="example"),
                    dict(type="user/message", seq=1, data=dict(content="青桥")),
                    dict(
                        type="assistant/message",
                        seq=2,
                        data=dict(
                            message=dict(content=[dict(type="text", text="青桥")])
                        ),
                    ),
                    dict(type="tool/result", seq=3, data=dict(content="青桥")),
                    dict(type="user/message", seq=4, data=dict(content=["青桥", {}])),
                )
            ),
            encoding="utf8",
        )

    def test_read(self):
        """功能名：只读查词。适用条件：单会话。子功能：核对角色与省略量。不适用条件：不认证来源。"""
        before = self.file.read_bytes()
        self.assertEqual(
            inspect(self.file),
            dict(counts=dict(user=1, assistant=1, omitted=2), hits=[]),
        )
        out = inspect(self.file, "青桥")
        self.assertEqual(
            [(r["line"], r["role"]) for r in out["hits"]],
            [(2, "user"), (3, "assistant")],
        )
        self.assertEqual(self.file.read_bytes(), before)

    def test_reject(self):
        """功能名：整批拒绝。适用条件：坏尾部。子功能：检查重序、跨会话与重复键。不适用条件：不修复原件。"""
        before = self.file.read_bytes()
        for tail in (
            b"{",
            b'{"seq":1}',
            b'{"session":"other"}',
            b'{"type":"session"}',
            b'{"seq":5,"seq":6}',
        ):
            self.file.write_bytes(before + b"\n" + tail)
            with self.assertRaises(ValueError):
                inspect(self.file, "青桥")
