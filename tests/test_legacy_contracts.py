"""M1 不把旧源码、完整矩阵或任何用户数据库搬进测试仓库。"""

import ast
import hashlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.legacy_contracts import fixed_sources, inventory
from scripts.legacy_routes import (
    ALIASES,
    DESTINATIONS,
    GIT_PINS,
    PINS,
    destination,
    parameter_plan,
)
from scripts.legacy_syntax import MCP, actions, branches, facts, schema


class Contracts(unittest.TestCase):
    def test_pins_and_routes(self):
        """功能名：检查双版本来源。适用条件：无需下载。子功能：钉住有差异的文件。
        不适用条件：验证源码是否曾被装载。
        """
        self.assertEqual(PINS.keys(), GIT_PINS.keys())
        for manifest in (PINS, GIT_PINS):
            older, newer = manifest["0.11.4"], manifest["0.12.0"]
            self.assertEqual(len(older), 17)
            self.assertEqual(older.keys(), newer.keys())
            self.assertEqual(
                {k for k in older if older[k] != newer[k]},
                {"package.json", MCP, "md_cg/mdcos.py", "md_cg/security.py"},
            )
        for version, windows in PINS.items():
            self.assertEqual(windows.keys(), GIT_PINS[version].keys())
            self.assertNotEqual(windows, GIT_PINS[version])
        self.assertEqual((len(DESTINATIONS), len(ALIASES)), (40, 31))
        for name in ALIASES:
            self.assertTrue(all(destination("mdcg_" + name, "", "")))
        self.assertNotEqual(
            destination("cg", "forget", "restore"),
            destination("cg", "forget", "forget"),
        )
        self.assertEqual(parameter_plan("cg", "read", "session"), "host_only")
        self.assertEqual(parameter_plan("cg", "read", "unknown"), "unsupported")

    def test_wrong_bytes_block_before_parse(self):
        """功能名：拒绝错版源码。适用条件：本地独立夹具。
        子功能：错误不回显源码。不适用条件：替代真实源码盘点。
        """
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / next(iter(PINS["0.11.4"]))
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b"not-source")
            with self.assertRaisesRegex(ValueError, "^source_digest$"):
                fixed_sources(Path(root), "0.11.4")

    def test_snapshot_tracks_whole_tree_and_actual_bytes(self):
        """功能名：区分原始归档和原先登记的签出。
        适用条件：离线双文件夹具，只有换行方式不同。
        子功能：两套完整来源各自可用，报告实读摘要。混搭、单行变化和改字均拒绝。
        不适用条件：不证明旧工具运行或真实旧库可迁。
        """
        version = "0.11.4"
        archive = {
            "package.json": b'{"version":"0.11.4"}\n',
            "sample.py": b"a = 1\nb = 2\n",
        }
        checkout = {name: raw.replace(b"\n", b"\r\n") for name, raw in archive.items()}
        pins = [
            {name: hashlib.sha256(raw).hexdigest() for name, raw in files.items()}
            for files in (archive, checkout)
        ]
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.dict("scripts.legacy_contracts.GIT_PINS", {version: pins[0]}),
            patch.dict("scripts.legacy_contracts.PINS", {version: pins[1]}),
            patch("scripts.legacy_contracts.matrix", return_value={}),
        ):
            root = Path(folder)
            for files, hashes in zip((archive, checkout), pins):
                for name, raw in files.items():
                    (root / name).write_bytes(raw)
                report = inventory(root, version)
                self.assertEqual(report["source_sha256"], hashes)
                self.assertEqual(report["activation"], "BLOCK")
                self.assertEqual(report["runtime_equivalence"], "NOT_RUN")
                self.assertIsInstance(
                    fixed_sources(root, version)["sample.py"], ast.Module
                )
            for edited in (
                archive["sample.py"],
                b"a = 1\nb = 2\r\n",
                b"a = 1\r\nb = 3\r\n",
            ):
                (root / "sample.py").write_bytes(edited)
                with (
                    self.subTest(edited=edited),
                    patch("scripts.legacy_contracts.ast.parse") as parse,
                    self.assertRaisesRegex(ValueError, "^source_digest$"),
                ):
                    inventory(root, version)
                parse.assert_not_called()

    def test_conditional_reads_and_branch_only_actions(self):
        """功能名：检查动作分支。适用条件：同名多段、别名、未声明动作。
        子功能：校验参数、显式零、错误与权限位置。不适用条件：预测任意代码路径。
        """
        sample = ast.parse("""
if op == 'read':
    if act in ('go', 'list'):
        p.require_op('read')
        return cg.find(limit=a.get('k', 0))
    else:
        raise ValueError('mode')
if op == 'read':
    if (a.get('action') or 'go').strip() == 'restore':
        return {'error': a.get('why') or 'missing'}
""")
        parts = [(MCP, n) for n in branches(sample, "op")["read"]]
        self.assertEqual(set(actions(parts)), {"go", "list", "restore"})
        ok = facts(parts, "list")
        self.assertTrue(ok["guards"])
        self.assertIn("'k', 0", ok["parameter_reads"]["k"][0])
        self.assertEqual(ok["errors"], [])
        no = facts(parts, "restore")
        self.assertNotIn("k", no["parameter_reads"])
        self.assertEqual(len(no["errors"]), 2)
        self.assertIn("missing", " ".join(no["parameter_reads"]["why"]))

    def test_schema_required_and_aliases(self):
        """功能名：检查旧工具声明。适用条件：必填动作和额外约束。
        子功能：保留约束且不执行描述表达式。不适用条件：执行旧工具。
        """
        tool = ast.parse(
            "{'name':'mdcg_x','inputSchema': _s('', action=_p('string','one|two',True),"
            " k=_p('integer',desc(),minimum=0))}",
            mode="eval",
        ).body
        item = schema([tool])["mdcg_x"]
        self.assertTrue(item["params"]["action"]["required"])
        self.assertEqual(item["params"]["k"]["constraints"]["minimum"], "0")
        self.assertEqual(item["actions"], ["one", "two"])
        with self.assertRaises(ValueError):
            schema([tool, tool])

    def test_optional_fixed_trees(self):
        """功能名：对固定旧源码逐项验收。适用条件：显式指定离线源码根。
        子功能：核对分派、权限、默认值和恢复分支。不适用条件：常规 CI 的旧库运行证明。
        """
        root = os.environ.get("LINGSHU_M1_SOURCE")
        if not root:
            self.skipTest("set LINGSHU_M1_SOURCE to both pinned source trees")
        for ver, total, item in (("0.11.4", 1200, 250), ("0.12.0", 40000, 2000)):
            source = Path(root) / ver
            report = inventory(source, ver)
            self.assertEqual(
                report["source_sha256"],
                {
                    key: hashlib.sha256((source / key).read_bytes()).hexdigest()
                    for key in PINS[ver]
                },
            )
            rows = report["rows"]
            self.assertEqual(len(rows), 429)
            self.assertEqual(report["counts"]["cg"], 313)
            self.assertEqual(report["counts"]["stg"], 5)
            defaults = report["library"]["defaults"]
            self.assertEqual(defaults["DEFAULT_BUDGET"]["value"], total)
            self.assertEqual(defaults["DEFAULT_MAX_ITEM_TOKENS"]["value"], item)
            self.assertEqual(
                len(bytes.fromhex(report["action_sha256"])),
                hashlib.sha256().digest_size,
            )
            for row in rows:
                self.assertTrue(
                    row["source"]
                    and row["possible_effect"]
                    and row["target_review_only"]
                )
                self.assertEqual(row["decision"], "unsupported")
                self.assertFalse(row["unresolved_methods"])
                self.assertEqual(set(row["parameters"]), row["parameter_plan"].keys())
            lookup = {
                (row["op"], row["action"]): row for row in rows if row["tool"] == "cg"
            }
            self.assertFalse(lookup["forget", "restore"]["declared"])
            self.assertTrue(lookup["review", "decide"]["fallthrough"])
            self.assertEqual(lookup["state_view", None]["dispatch_permission"], "read")
            self.assertEqual(lookup["profiles", None]["dispatch_permission"], "write")
            self.assertEqual(len(lookup["write", None]["source"]), 2)
