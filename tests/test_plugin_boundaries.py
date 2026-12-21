"""检查插件、工作流的独立装载与当前候选范围。"""

import subprocess
import sys
import unittest
from dataclasses import replace
from datetime import datetime, timezone

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Engine, Horizon, Match, Note, Query, Rejected, Scope
from lingshu.kernel.parts import Document
from lingshu.plugins import search
from scripts import layer_guard


class PluginBoundaryTests(unittest.TestCase):
    def _isolated(self, code: str) -> None:
        """功能名：在空的模块缓存中检查插件能否独立使用。
        适用条件：测试代码固定在本文件中，运行目录为源码根目录。
        子功能：隔离用户环境与已安装包，限定运行时间并报告失败输出。
        不适用条件：不执行工作台请求提交的文本，不用来运行外部脚本。
        """
        result = subprocess.run(
            [sys.executable, "-I", "-S", "-B", "-X", "utf8", "-c", code],
            cwd=layer_guard.ROOT,
            capture_output=True,
            text=True,
            encoding="utf8",
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_independent_readers_and_term_matching(self):
        """功能名：验证原件读取器和查词规则可以离开装配入口运行。
        适用条件：新解释器禁用检索器装配模块及工作台，只提供合成文档。
        子功能：检查三类登记、词面和词频入口、查缺及偏好和联想插件能独立导入与评分。
        不适用条件：不证明宿主能从任意范围调取文档。
        """
        code = """
import sys
from datetime import datetime, timezone
sys.path.insert(0, ".")
sys.modules['lingshu.plugins.search'] = None
sys.modules['lingshu.studio'] = None
from lingshu.kernel.parts import Document
from lingshu.plugins.contacts import CONTACTS
from lingshu.plugins.diary import DIARY
from lingshu.plugins.library import LIBRARY
from lingshu.plugins import inquiry, preference, recall_cues, term_search, turn_signals
now = datetime.now(timezone.utc)
for reader in (DIARY, LIBRARY, CONTACTS):
    doc = Document("a", reader.kinds[0], "青桥", "原文", "交接", (), now, None, "personal")
    for rank in (reader.rank, term_search.anchored, term_search.literal, term_search.distinctive):
        (match,) = rank("青桥", (doc,), now)
        if match.id != "a" or match.candidate_only:
            raise ValueError(reader.part)
"""
        self._isolated(code)

    def test_owner_import_and_notebook_without_other_tools(self):
        """功能名：验证工作流启动和笔记浏览按需装载。
        适用条件：在空账本的新解释器里停用日程、任务、技能和联系人等处理器。
        子功能：先确认导入入口不会装入插件，再浏览笔记，核对未动账本且旧版本仍被拒绝。
        不适用条件：不模拟整套工作台缺少其装配所需的基本读取器。
        """
        code = """
import sys
from datetime import datetime, timezone
sys.path.insert(0, ".")
from lingshu.workflow import run
if any(k.startswith("lingshu.plugins.") for k in sys.modules):
    raise ValueError("imported plugins during startup")
for name in ("planner", "working", "assets", "activation", "contact_actions", "checklist"):
    sys.modules["lingshu.plugins." + name] = None
from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Engine, Rejected, Scope
from lingshu.plugins.search import builtins
scope = Scope("sample", "owner")
store = MemoryStore(scope)
engine = Engine(store, scope, builtins())
head = store.read().head
now = datetime(2026, 1, 4, 9, tzinfo=timezone.utc)
request = {"action": "notebook"}
result = run(engine, request, expected=head, now=now)
if result["entries"] or result["count"] or store.read().head != head:
    raise ValueError("empty notebook")
try:
    run(engine, request, expected="outdated", now=now)
except Rejected as e:
    if str(e) != "stale_snapshot":
        raise
else:
    raise ValueError("accepted outdated view")
"""
        self._isolated(code)

    def test_owner_delegation_matches_plugin_actions(self):
        """功能名：核对持有人入口与各插件声明的动作。
        适用条件：七组插件共用带动作名和版本的调用方式。
        子功能：逐个比对入口与插件处理器并排除重复归属，不给未知名字选处理器。
        不适用条件：不执行具体读写，不改变每个插件自己的字段和版本检查。
        """
        from lingshu.plugins import (
            checklist,
            contact_actions,
            episodes,
            event_links,
            planner,
            reconstruction,
            working,
        )
        from lingshu.workflow import _owner_handler

        seen = set()
        for plugin in (
            checklist,
            contact_actions,
            episodes,
            event_links,
            planner,
            reconstruction,
            working,
        ):
            actions = (
                set(plugin.READ) | set(plugin.WRITE)
                if plugin is contact_actions
                else plugin.ACTIONS
            )
            for action in sorted(actions):
                with self.subTest(action=action):
                    self.assertNotIn(action, seen)
                    self.assertIs(_owner_handler(action), plugin.run)
                seen.add(action)
        self.assertIsNone(_owner_handler("unregistered"))
        self.assertIsNone(_owner_handler("notebook"))

    def test_import_cycle_including_delayed_edge(self):
        """功能名：拦截工作台模块相互导入。
        适用条件：合成三个同层插件，最后一条边位于函数体内。
        子功能：单向时通过，闭环时应列出涉及的三个模块。
        不适用条件：只核对语法树可见的导入，不能排除运行时回调。
        """
        files = {
            "lingshu/plugins/book.py": "from .terms import clean",
            "lingshu/plugins/terms.py": "from . import names",
            "lingshu/plugins/names.py": "",
        }
        self.assertEqual(layer_guard.scan(files, ())[2], [])
        files["lingshu/plugins/names.py"] = "def name():\n    from .book import row"
        errors = layer_guard.scan(files, ())[2]
        self.assertEqual(len(errors), 1, errors)
        (error,) = errors
        self.assertIn("import cycle", error)
        for module in ("book", "terms", "names"):
            self.assertIn("lingshu.plugins." + module, error)

    def test_hybrid_uses_only_current_pool(self):
        """功能名：验证混合排序的两路输入均不能扩大可用范围。
        适用条件：调用方只移交一份候选文档，使用本地固定排序结果。
        子功能：允许本池编号，拒绝未知、重复或格式错误的结果。
        不适用条件：不接外部向量服务，不评价语义排序的相关性。
        """
        now = datetime.now(timezone.utc)
        doc = Document(
            "one", "message", "青桥", "原文", "交接", (), now, None, "personal"
        )
        rank = search.hybrid(lambda phrase, pool: (pool[0].id,))
        (match,) = rank("青桥", (doc,), now)
        self.assertEqual(match.id, "one")
        for ids in (("two",), ("one", "one"), ["one"], (None,)):
            rank = search.hybrid(lambda phrase, pool, proposal=ids: proposal)
            with (
                self.subTest(result=ids),
                self.assertRaisesRegex(Rejected, "semantic_ids"),
            ):
                rank("青桥", (doc,), now)
        weak = Match("one", 1, candidate_only=True)
        for invalid in ((Match("two", 1),), (weak, Match("one", 2))):
            rank = search.hybrid(
                lambda *_: self.fail("基础提议无效时仍调用了外部排序"),
                base=lambda *_args, proposals=invalid: proposals,
            )
            with (
                self.subTest(base=invalid),
                self.assertRaisesRegex(Rejected, "proposal"),
            ):
                rank("青桥", (doc,), now)

    def test_hybrid_keeps_candidate_only_decisions(self):
        """功能名：核对混合排序后仍按原文方向交付。
        适用条件：同一部件有两条相反陈述，基础排序只肯定其中一条。
        子功能：外部排序留空、忽略弱候选或将其排首时，都只交付对应原文并统计一条弱候选。
        不适用条件：只验证基础排序已给出标记的材料，不推断未标注的偏好。
        """
        now = datetime.now(timezone.utc)
        scope = Scope("case", "owner")
        store = MemoryStore(scope)
        registry = search.builtins()
        reader = registry.readers["diary"]
        changes = tuple(
            Change(
                "add",
                note=Note(key, "diary", "message", "饮品", body, "偏好", now, key),
            )
            for key, body in (("one", "拿铁不加糖"), ("two", "拿铁加糖"))
        )
        Engine(store, scope, registry).submit(
            changes, expected=store.read().head, known=now, token="seed"
        )
        for order in ((), ("one",), ("two", "one")):
            with self.subTest(order=order):
                rank = search.hybrid(lambda *_args, ids=order: ids, base=reader.rank)
                replacement = registry.replace(replace(reader, scorer=rank))
                result = Engine(store, scope, replacement).search(
                    "diary", Query("拿铁不加糖"), Horizon(now, now)
                )
                self.assertEqual([h.document.id for h in result.hits], ["one"])
                self.assertEqual(result.weak, 1)
