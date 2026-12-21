"""Negative edges are independent examples, not generated from the policy table."""

import io
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from scripts import check_all
from scripts import layer_guard as guard


class LayerChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = guard.sources(guard.ROOT)
        cls.empty = dict.fromkeys(cls.files, "")

    def test_wired_command_and_real_exception_inventory(self):
        self.assertIn([sys.executable, "-B", "scripts/layer_guard.py"], check_all.COMMANDS)
        _, edges, errors = guard.scan(self.files)
        self.assertEqual(errors, [])
        for edge in guard.EXCEPTIONS:
            self.assertEqual(edges.count(edge), 1, edge)
        self.assertIn(("shadow_runtime.store", "framework.ranking", "wordset"), edges)
        self.assertNotIn(("shadow_runtime.store", "sandbox_runtime.store", "wordset"), edges)

    def test_calendar_mark_without_a_read_plan(self):
        """功能名：在没有阅读计划的情况下核对日历标记。
        适用条件：独立进程仅加载源码和标准库，显式停用阅读计划模块。
        子功能：核对带来源的跨月候选，并在正常环境对照标识检查的旧入口。
        不适用条件：不以此推断完整工作台能缺少阅读计划运行。
        """
        program = """
import sys
from datetime import date
sys.path.insert(0, ".")
sys.modules["framework.review_bundle"] = None
from framework.date_hint import CalendarMark, date_hint
mark = CalendarMark("交接日", date(2028, 3, 1), "memo")
hint = date_hint("交接日前第一天", date(2028, 2, 27), marks=(mark,))
assert hint.status == "candidate" and len(hint.options) == 1
assert hint.options[0].on == date(2028, 2, 29) and hint.options[0].basis is mark
"""
        result = subprocess.run(
            [sys.executable, "-I", "-S", "-B", "-X", "utf8", "-c", program],
            cwd=guard.ROOT,
            capture_output=True,
            encoding="utf8",
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        from framework import review_bundle, scalars

        self.assertIs(review_bundle.identifier, scalars.identifier)

    def test_isolated_engine_import_does_not_need_the_synthetic_package(self):
        result = subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                "-X",
                "utf8",
                "-c",
                (
                    "import sys; sys.path.insert(0, '.'); sys.modules['sandbox_runtime'] = None; "
                    "from shadow_runtime.store import ShadowMarkdownStore"
                ),
            ],
            cwd=guard.ROOT,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf8",
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_only_candidates_are_read_and_an_empty_source_tree_cannot_pass(self):
        paths = [guard.ROOT / name for name in self.files if not name.startswith("sandbox_runtime/")]
        with (
            patch.object(guard, "candidates", return_value=paths),
            self.assertRaisesRegex(ValueError, "missing Python sources.*sandbox_runtime"),
        ):
            guard.sources(guard.ROOT)

    def test_legacy_engine_edge_makes_the_gate_fail(self):
        path = "shadow_runtime/store.py"
        restored = self.files[path] + "\nfrom sandbox_runtime.store import wordset\n"
        stream = io.StringIO()
        with (
            patch.object(guard, "sources", return_value=self.files | {path: restored}),
            patch.object(sys, "argv", ["layer_guard.py"]),
            redirect_stdout(stream),
        ):
            self.assertEqual(guard.main(), 1)
        self.assertIn("sandbox_runtime.store.wordset forbidden engine -> sandbox", stream.getvalue())

    def test_layer_violations(self):
        """功能名：检验各层的禁止依赖。
        适用条件：将独立的导入与调用片段放入对应层。
        子功能：逐一检查错误原因，覆盖直接取存储对象和私有读账方法。
        不适用条件：不模拟运行时转交的动态对象。
        """
        bad = (
            ("lingshu/__init__.py", "from . import desktop", "namespace -> launcher"),
            ("framework/model.py", "import shadow_runtime.store as persist", "logic -> engine"),
            ("framework/govern.py", "root.read_text()", "direct file"),
            ("framework/govern.py", "from getpass import getuser", "policy library"),
            ("framework/govern.py", "from os import environ as context", "policy library"),
            ("framework/govern.py", "def f():\n    import sys", "policy library"),
            ("framework/review_bundle.py", "import framework.spec", "shared -> logic"),
            ("lingshu/kernel/__init__.py", "from ..plugins import search", "kernel -> plugin"),
            ("lingshu/kernel/model.py", "from ..adapters.journal import FileStore", "kernel -> journal"),
            ("lingshu/kernel/model.py", "open('private')", "direct file"),
            ("lingshu/kernel/model.py", "from pathlib import Path", "policy library"),
            ("lingshu/kernel/model.py", "from shadow_runtime import store", "kernel -> engine"),
            ("lingshu/plugins/search.py", "from ..adapters import journal", "plugin -> journal"),
            ("lingshu/plugins/search.py", "import lingshu.studio.session", "plugin -> session"),
            ("lingshu/plugins/search.py", "bound.store.read()", "direct engine storage"),
            ("lingshu/plugins/search.py", "load = item._load", "direct engine storage"),
            ("lingshu/workflow.py", "current.store", "direct engine storage"),
            ("lingshu/studio/session.py", "current._load()", "direct engine storage"),
            ("lingshu/workflow.py", "from .adapters import journal", "workflow -> journal"),
            ("lingshu/adapters/journal.py", "from ..plugins import library", "journal -> plugin"),
            ("lingshu/studio/server.py", "from ..adapters import journal", "http -> journal"),
            ("lingshu/studio/server.py", "from ..kernel.ledger import Store", "http -> kernel"),
            ("lingshu/studio/session.py", "from . import server", "session -> http"),
            ("lingshu/desktop.py", "import shadow_runtime.durability", "launcher -> disk"),
            ("打开灵枢.py", "import lingshu.adapters.journal", "shortcut -> journal"),
            ("scripts/lingshu_mcp.py", "from shadow_runtime import store as s", "wire -> engine"),
            ("scripts/lingshu_mcp.py", "root.read_bytes()", "direct file"),
            (
                "scripts/lingshu_cli.py",
                "from shadow_runtime.surface import ShadowMarkdownStore as DB",
                "transport store",
            ),
            (
                "scripts/lingshu_cli.py",
                "from shadow_runtime import surface as s; DB = s.ShadowMarkdownStore",
                "transport store",
            ),
            ("scripts/codex_config.py", "open('index')", "direct file"),
            (
                "scripts/codex_config.py",
                "from shadow_runtime.store import ShadowMarkdownStore",
                "config -> engine",
            ),
            ("shadow_runtime/host_session.py", "import shadow_runtime.store", "host -> engine"),
            ("shadow_runtime/surface.py", "from scripts import lingshu_cli", "surface -> wire"),
            ("shadow_runtime/recall_port.py", "import scripts.check_all", "port -> tool"),
            ("shadow_runtime/audit.py", "from . import surface", "index -> surface"),
            ("shadow_runtime/durability.py", "from .store import ShadowMarkdownStore", "disk -> engine"),
            ("sandbox_runtime/store.py", "from shadow_runtime import store", "sandbox -> engine"),
            ("sandbox_runtime/store.py", "from . import acceptance", "sandbox -> tool"),
            ("shadow_runtime/store.py", "import tests", "unresolved project import"),
            ("shadow_runtime/store.py", "from .missing import probe", "unresolved project import"),
            ("shadow_runtime/store.py", "from framework.ranking import *", "wildcard project import"),
            ("shadow_runtime/store.py", "from importlib import import_module as load", "dynamic loader"),
            ("shadow_runtime/store.py", "f = __import__", "forbidden builtin"),
        )
        for source, statement, reason in bad:
            with self.subTest(source=source, statement=statement):
                _, _, errors = guard.scan(self.empty | {source: statement}, exceptions=())
                self.assertEqual(len(errors), 1, errors)
                self.assertIn(reason, errors[0])

    def test_exception_is_single_use_exact_and_must_still_be_needed(self):
        source = "shadow_runtime/recall_port.py"
        single = "from sandbox_runtime.store import Probe as Observer\n"
        one = (("shadow_runtime.recall_port", "sandbox_runtime.store", "Probe"),)

        def check(text, registry=one):
            return guard.scan(self.empty | {source: text}, registry)[2]

        self.assertEqual(check(single), [])
        self.assertIn("stale layer exception", check("")[0])
        self.assertIn("forbidden port -> sandbox", check(single * 2)[0])
        self.assertIn("SyntheticStore", check(single + "from sandbox_runtime.store import SyntheticStore")[0])
        self.assertIn(
            "stale layer exception",
            check(
                single + "from framework.ranking import wordset",
                one + (("shadow_runtime.recall_port", "framework.ranking", "wordset"),),
            )[0],
        )
        with self.assertRaisesRegex(ValueError, "duplicate layer exception"):
            check(single, one * 2)

    def test_reviewed_calls_do_not_authorize_another_file_or_second_call(self):
        path = "framework.api"
        original = "p.read_text(encoding='utf-8')"
        registry = ((path, "<file>", original),)
        for call, count in (
            (original, 0),
            ("q.read_text(encoding='utf-8')", 2),  # Unregistered call and obsolete exception.
            (original + "\n" + original, 1),
        ):
            with self.subTest(call=call):
                _, _, errors = guard.scan({"framework/api.py": call}, registry)
                self.assertEqual(len(errors), count, errors)

    def test_unmapped_new_subpackage_and_broken_imports_are_not_skipped(self):
        with self.assertRaisesRegex(ValueError, "unmapped"):
            guard.scan({"lingshu/other/part.py": ""}, exceptions=())
        with self.assertRaises(SyntaxError):
            guard.scan({"lingshu/kernel/parts.py": "from ..."}, exceptions=())
        with self.assertRaises(ImportError):
            guard.scan({"framework/govern.py": "from ...x import y"}, exceptions=())
