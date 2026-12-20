"""在全新解释器核对未启用联系人的持有人工作流。"""

import subprocess
import sys
import unittest

from scripts.layer_guard import ROOT


class CatalogBoundaryTests(unittest.TestCase):
    def _run(self, disabled, operation):
        """功能名：在临时解释器里固定可用部件。
        适用条件：命令来自测试源码，使用合成内存库。
        子功能：屏蔽指定模块后装配日记和图书馆，核对实际操作结果。
        不适用条件：不改变开发机已安装的包，不执行用户提供的文本。
        """
        source = """
import sys
from datetime import UTC, datetime

sys.path.insert(0, ".")
for name in sys.argv[1:]:
    sys.modules["lingshu.plugins." + name] = None
from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Engine, Horizon, Note, Registry, Scope
from lingshu.plugins.diary import DIARY
from lingshu.plugins.library import LIBRARY
scope = Scope("task", "owner")
engine = Engine(MemoryStore(scope), scope, Registry((DIARY, LIBRARY)))
now = datetime(2026, 3, 6, tzinfo=UTC)
at = Horizon(now, now)
n = Note("one", "diary", "message", "交接", "送件已签收", "投递", now, "local")
receipt = engine.submit((Change("add", note=n),), expected=engine.store.read().head, token="seed", known=now)
"""
        result = subprocess.run(
            [
                sys.executable,
                "-I",
                "-S",
                "-B",
                "-X",
                "utf8",
                "-c",
                source + operation,
                *disabled,
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf8",
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_catalog_and_saved_search_without_contact_projections(self):
        """功能名：目录没有联系人时仍可按事项保存和取回搜索。
        适用条件：只装日记和图书馆，联系人记录、关系网和人物树均不可用。
        子功能：筛选一项日记并保存目录条件，核对人物选项为空。
        不适用条件：没有启用人物关联时不能自动补人。
        """
        self._run(
            ("contact_records", "biography", "network", "life_events"),
            """
from lingshu.plugins.catalog import Catalog
from lingshu.plugins.catalog_actions import edit, saved
filters = {"include": {"event": ["投递"]}}
catalog = Catalog(engine.snapshot(at))
assert catalog.browse(filters)["ids"] == ["one"]
assert catalog.describe(filters)["options"]["person"] == []
query = dict(phrase="", mode="related", order="verified", history=False, filters=filters)
edit(engine, token="save", data=dict(action="remember", name="交接", recipe=query),
     now=now, expected=receipt.digest)
assert saved(engine.snapshot(at))[0]["filters"]["include"] == filters["include"]
""",
        )

    def test_note_and_resume_without_people_or_search_assembly(self):
        """功能名：独立摘录并续接一次会话。
        适用条件：只提供两种读取器、正式原件和明确的会话编号。
        子功能：逐字摘录、编入会话、生成续接单并检查来源正文。
        不适用条件：不连接真实会话，不执行批注。
        """
        self._run(
            ("contact_records", "search", "network", "biography"),
            """
from lingshu.plugins.notebook import Notebook
from lingshu.plugins.notebook_actions import edit
from lingshu.plugins.resume import resume
edit(engine, token="clip", expected=receipt.digest, now=now,
     data=dict(action="clip", target="one", start=2, quote="已签收", session=dict(id="room", name="当日记录")))
book = Notebook(engine.snapshot(at))
result = resume(book, session="room")
assert result["status"] == "ready" and "已签收" in result["markdown"]
assert book.session("one") == "room"
""",
        )

    def test_heat_and_filing_without_search_assembly(self):
        """功能名：检索条件和自动编目不依赖排序器装配。
        适用条件：调用方只检查条件或提取线索，未安装内置检索器装配模块。
        子功能：独立核对精确模式和人工指定的功能名。
        不适用条件：不判断召回成绩和使用热度。
        """
        self._run(
            ("search",),
            """
from lingshu.plugins.auto_filing import complete_filing
from lingshu.plugins.catalog_records import Filing
from lingshu.plugins.heat import recipe
from lingshu.plugins.catalog import checked
q = recipe(dict(phrase="签收", filters={}, limit=5, bytes=512, mode="exact", order="verified"))
assert q["mode"] == "exact" and q["filters"] == checked({})
assert complete_filing(n, Filing(function_name="投递")).function_name == "投递"
""",
        )
