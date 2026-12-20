"""在没有相邻命令和检索装配的解释器中验证旧图副本。"""

import hashlib
import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scripts.layer_guard import ROOT


class GraphBoundaryTests(unittest.TestCase):
    def setUp(self):
        """功能名：准备未授权导入的单行副本和空审计。
        适用条件：只在临时目录验证两种命令。
        子功能：记录清单、摘要和初始字节，副本含明确的行号和一个未定位的关系。
        不适用条件：没有授予正文迁移或日常库访问权。
        """
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        row = {"id": "one", "edges": [{"target": "two", "relation_type": "tension"}]}
        raw = b"\n" + json.dumps(row).encode()
        plan = {
            "format": "graph-trial/1",
            "batch": "example",
            "domain": "books",
            "captured": "2026-01-01T00:00:00Z",
            "reviewed": True,
            "approved": {},
            "catalog": {"file": "rows", "sha256": hashlib.sha256(raw).hexdigest()},
            "audits": [{"file": "audit", "sha256": hashlib.sha256(b"").hexdigest()}],
            "deletions": [],
            "snapshots": [],
        }
        self.inputs = {"rows": raw, "plan": json.dumps(plan).encode(), "audit": b""}
        for name, data in self.inputs.items():
            (self.root / name).write_bytes(data)

    def _isolated(self, unavailable, code):
        """功能名：执行隔离命令并读取唯一一份结果。
        适用条件：已指定不得加载的相邻模块，工作目录指向源码。
        子功能：在新解释器中禁用相邻模块及检索装配，核对返回码和来源文件。
        不适用条件：不替代发布包或真实宿主的验收。
        """
        preamble = """
import json, sys
from pathlib import Path
sys.path.insert(0, ".")
sys.modules[sys.argv[1]] = None
sys.modules["lingshu.plugins.search"] = None
root = Path(sys.argv[2])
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
                preamble + code,
                unavailable,
                str(self.root),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf8",
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            {p.name: p.read_bytes() for p in self.root.iterdir()}, self.inputs
        )
        return json.loads(result.stdout)

    def test_plan_without_review_command(self):
        """功能名：只安装试迁入口时仍能生成计划。
        适用条件：清单有索引和空审计，没有获准归档的节点。
        子功能：核对计划状态和归档数，允许审计为空。
        不适用条件：不能将核对计划当作一次发布。
        """
        result = self._isolated(
            "lingshu.graph_review",
            """
from lingshu.graph_stage import run
print(json.dumps(run(root / "plan")))
""",
        )
        self.assertEqual((result["state"], result["archived"]), ("plan", 0))

    def test_review_without_staging_or_search(self):
        """功能名：不装试迁命令也能只读核对导出。
        适用条件：没有发布库比较，只有显式副本。
        子功能：核对原始行号、未定位关系和迁移状态。
        不适用条件：不根据关系反查其他副本。
        """
        result = self._isolated(
            "lingshu.graph_stage",
            """
from lingshu.graph_review import inspect
print(json.dumps(inspect(root / "rows")))
""",
        )
        self.assertEqual(result["migration"], "blocked")
        (node,) = result["nodes"]
        self.assertEqual(node["line"], 2)
        self.assertIn("unresolved_target", node["review"])

    def test_empty_export_is_not_an_empty_audit(self):
        """功能名：在读取层复用后仍拒绝空的导出与总图。
        适用条件：同一空文件可合法表示没有记录的审计。
        子功能：比较空导出和空的可选总图，不能当作省略参数。
        不适用条件：不要求试迁的审计分片必须非空。
        """
        from lingshu.graph_review import inspect

        with self.assertRaises(ValueError):
            inspect(self.root / "audit")
        with self.assertRaises(ValueError):
            inspect(self.root / "rows", catalog=self.root / "audit")

    def test_size_limit_applies_to_review_and_plan(self):
        """功能名：两个命令共用同一副本大小限制。
        适用条件：在临时目录内降低限额，保留清单及导出原样。
        子功能：单个副本刚好达到上限时可核对，超过一个字节时停下，试迁仍单独检查总量。
        不适用条件：不测量真实大文件的吞吐量。
        """
        from lingshu import graph_review, graph_stage
        from lingshu.adapters import graph_copy

        with patch.object(graph_copy, "LIMIT", len(self.inputs["rows"])):
            review = graph_review.inspect(self.root / "rows")
            self.assertEqual(review["nodes"][0]["line"], 2)
            with self.assertRaisesRegex(ValueError, "size"):
                graph_stage.run(self.root / "plan")
        with patch.object(graph_copy, "LIMIT", len(self.inputs["rows"]) - 1):
            with self.assertRaisesRegex(ValueError, "size"):
                graph_review.inspect(self.root / "rows")
        with patch.object(graph_stage, "LIMIT", len(self.inputs["plan"])):
            with self.assertRaisesRegex(ValueError, "snapshot"):
                graph_stage.run(self.root / "plan")
