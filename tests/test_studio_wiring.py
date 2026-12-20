"""练习材料和文件资料按不同装配路径读取。"""

from datetime import UTC, datetime
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from lingshu.adapters.journal import FileStore, MemoryStore
from lingshu.kernel import Rejected, Scope
from lingshu.studio.session import Session
from scripts.layer_guard import ROOT


class StudioWiringTests(unittest.TestCase):
    def test_practice_cannot_seed_a_file_store(self):
        """功能名：阻止把练习会话绑定到保存文件的资料库。
        适用条件：空文件库使用与练习一致的事项和持有人。
        子功能：即便传入真值也应在写入前拒绝，确认原件字节和重新打开的账本未变。
        不适用条件：不更改显式操作引擎的研究脚本。
        """
        with TemporaryDirectory() as directory:
            scope = Scope("example", "local")
            store = FileStore(directory, scope, create=True)
            journal = Path(directory, "journal.json")
            before = journal.read_bytes()
            with self.assertRaisesRegex(Rejected, "practice_store"):
                Session(store, demo=True)
            self.assertEqual(journal.read_bytes(), before)
            self.assertFalse(FileStore(directory, scope).read().commits)

    def test_practice_requires_explicit_flag_and_scope(self):
        """功能名：核对练习开关与内存库范围。
        适用条件：宿主提供指定范围的内存库和固定时钟。
        子功能：拒绝看似真假的字符串、数字和日常事项，保留正常练习初始化。
        不适用条件：不根据事项名称推定使用者身份。
        """
        for value in ("false", "true", 0, 1, None):
            store = MemoryStore(Scope("example", "local"))
            with self.subTest(flag=value), self.assertRaisesRegex(Rejected, "configuration"):
                Session(store, demo=value)
            self.assertEqual(len(store.read().commits), 0)
        other = MemoryStore(Scope("owner", "local"))
        with self.assertRaisesRegex(Rejected, "practice_store"):
            Session(other, demo=True)
        self.assertEqual(len(other.read().commits), 0)
        store = MemoryStore(Scope("example", "local"))
        practice = Session(store, demo=True, clock=lambda: datetime(2026, 12, 1, 12, tzinfo=UTC))
        self.assertTrue(practice.summary()["demo"])
        self.assertTrue(store.read().commits)

    def test_ordinary_queries_without_examples_and_optional_tools(self):
        """功能名：在不装配练习、对话预览和交接时使用本机日记。
        适用条件：只启用普通工作台，子进程仅使用合成资料和标准库。
        子功能：导入桌面和会话、写入并检索日记，确认演示请求在装入示例代码前被拒绝。
        不适用条件：不声称缺失的工具本身仍可调用。
        """
        source = """
import sys
from datetime import UTC, datetime
sys.path.insert(0, ".")
for name in (
    "demo", "plugins.event_example", "plugins.life_example", "plugins.planner_example",
    "plugins.contact_example", "plugins.episode_example", "plugins.diary_recall",
    "plugins.handover", "plugins.context", "plugins.reading", "plugins.auto_filing",
):
    sys.modules["lingshu." + name] = None
from lingshu import desktop
from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Scope, Rejected
from lingshu.studio.session import Session
store = MemoryStore(Scope("garden", "owner"))
s = Session(store, clock=lambda: datetime(2026, 12, 1, 12, tzinfo=UTC))
state = s.request({"op": "state"})
assert not state["demo"] and not state["records"]
for op in ("event_example", "life_example", "planner_example", "contact_example", "episode_example"):
    try:
        s.request({"op":op,"config":s.config,"head":state["head"],"token":"demo"})
    except Rejected as e:
        assert str(e) == "request", e
    else:
        raise AssertionError(op)
original = {"id":"one","title":"外出","part":"diary","kind":"event","body":"记得带伞",
            "event":"冬雨","occurred":"2026-12-01T09:00:00+00:00","source":"local"}
s.request({"op":"write","config":s.config,"expected":state["head"],"token":"first",
           "change":{"op":"add","note":original}})
state = s.request({"op":"state"})
pick = s.request({"op":"find","head":state["head"],"config":s.config,"history":False,"phrase":"带伞"})
assert list(pick["ids"]) == ["one"], pick["ids"]
assert len(store.read().commits) == 1
"""
        result = subprocess.run(
            [sys.executable, "-I", "-S", "-B", "-X", "utf8", "-c", source],
            cwd=ROOT,
            capture_output=True,
            encoding="utf8",
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
