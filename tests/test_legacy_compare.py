"""两套临时副本的只读对照。只使用合成文件。"""

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from lingshu import legacy_compare as diff
from lingshu.adapters import frozen


class SnapshotComparison(unittest.TestCase):
    def setUp(self):
        """功能名：准备合成目录。适用条件：本例独占。
        子功能：外置清单。不适用条件：业务目录。
        """
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()

    def copy(self, tag, files):
        """功能名：生成测试副本。适用条件：固定的路径和字节。
        子功能：自行生成清单，保留输入顺序。不适用条件：给真实资料签发依据。
        """
        root = self.base / tag
        manifest = self.base / (tag + ".jsonl")
        with manifest.open("xb") as out:
            for name, body in files:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(body)
                mark = hashlib.sha256(body).hexdigest()
                row = dict(path=name, size=len(body), sha256=mark)
                out.write((json.dumps(row) + "\n").encode())
        return diff.Copy(
            root, manifest, hashlib.sha256(manifest.read_bytes()).hexdigest()
        )

    def run_cli(self, a, b, code, *extra):
        """功能名：复核命令行输出。适用条件：两套测试输入。
        子功能：核验退出码、隐私和禁止切换声明。不适用条件：修改运行设置。
        """
        args = [sys.executable, "-X", "utf8", "-B", "-m", "lingshu.legacy_compare"]
        for side, src in (("before", a), ("after", b)):
            for name in ("root", "manifest", "digest"):
                args.extend([f"--{side}-{name}", getattr(src, name)])
        run = subprocess.run([*args, *extra], capture_output=True, timeout=30)
        self.assertEqual(run.returncode, code, run.stderr)
        raw = run.stdout + run.stderr
        self.assertNotIn(b"hidden", raw)
        self.assertNotIn(str(self.base).encode(), raw)
        result = json.loads(raw)
        self.assertEqual((result["activation"], result["written"]), ("BLOCK", 0))
        return result

    def test_manifest_change_is_not_an_edit(self):
        """功能名：区分清单与文件。适用条件：同两件合成原件。
        子功能：原序相同，倒序需重审，不报告文件修改。不适用条件：沿用审批。
        """
        files = [("self/hidden.md", b"hidden"), ("_audit.jsonl", b"row")]
        a = self.copy("a", files)
        b = self.copy("b", files)
        c = self.copy("c", reversed(files))
        self.assertEqual(self.run_cli(a, b, 0)["status"], "MATCH")
        moved = self.run_cli(a, c, 3)
        self.assertEqual(moved["status"], "MANIFEST_CHANGED")
        self.assertEqual(
            moved["paths"], dict(unchanged=2, modified=0, removed=0, added=0)
        )
        self.assertNotIn(hashlib.sha256(b"hidden").hexdigest(), json.dumps(moved))

    def test_two_sided_groups_and_equal_size_change(self):
        """功能名：按两边的类别核对。适用条件：等长替换、同内容跨层与空锁变化。
        子功能：核对件数和字节平衡，移动按两侧分别统计。不适用条件：从位置推断撤回。
        """
        a = self.copy(
            "a",
            [
                ("knowledge/hidden.md", b"hidden"),
                ("x.lock", b""),
                ("self/hidden.md", b"abc"),
                ("_audit.jsonl", b"v"),
            ],
        )
        b = self.copy(
            "b",
            [
                ("trash/hidden.md", b"hidden"),
                ("x.lock", b"x"),
                ("self/hidden.md", b"def"),
                ("_audit.jsonl", b"v"),
                ("anchor/hidden.md", b"more"),
            ],
        )
        report = self.run_cli(a, b, 3)
        self.assertEqual(report["status"], "DATA_CHANGED")
        self.assertEqual(
            report["paths"], dict(unchanged=1, modified=2, removed=1, added=2)
        )
        self.assertEqual(report["modified_same_size"], 1)
        old, new = report["before"], report["after"]
        self.assertEqual(
            (old["files"], old["bytes"], new["files"], new["bytes"]), (4, 10, 5, 15)
        )
        self.assertEqual(old["groups"]["knowledge"], {"only_here": 1})
        self.assertEqual(new["groups"]["trash"], {"only_here": 1})
        self.assertEqual(old["groups"]["empty_lock"], {"modified": 1})
        self.assertEqual(new["groups"]["other_file"], {"modified": 1})
        reverse = diff.compare(b, a)
        self.assertEqual((old, new), (reverse["after"], reverse["before"]))

    def test_checks_both_copies_and_reports_no_partial_results(self):
        """功能名：拒绝不可核验的输入。适用条件：清单摘要不符、晚到文件或内容变化。
        子功能：两边分别验证，阻断时不带局部统计和路径。不适用条件：将失败视为无差异。
        """
        files = [("hidden", b"abc")]
        a, b = self.copy("a", files), self.copy("b", files)
        self.assertEqual(self.run_cli(a, b, 2, "--hidden")["status"], "ARGUMENTS")
        bad = replace(a, digest="0" * 64)
        block = dict(status="BLOCK", written=0, activation="BLOCK")
        self.assertEqual(self.run_cli(bad, b, 1), block)
        (a.root / "hidden").write_bytes(b"xyz")
        self.assertEqual(self.run_cli(a, b, 1), block)
        (a.root / "hidden").write_bytes(b"abc")
        (b.root / "hidden").write_bytes(b"xyz")
        self.assertEqual(self.run_cli(a, b, 1), block)
        (b.root / "hidden").write_bytes(b"abc")
        (b.root / "late").write_bytes(b"")
        self.assertEqual(self.run_cli(a, b, 1), block)

    def test_root_boundaries(self):
        """功能名：区分独立副本。适用条件：同根、嵌套或清单位于另一副本内。
        子功能：开始扫描前拒绝。不适用条件：替持有人证明来源独立。
        """
        files = [("hidden", b"abc")]
        a, b = self.copy("a", files), self.copy("b", files)
        nested = a.root / "child"
        nested.mkdir()
        with patch.object(frozen, "inventory", side_effect=AssertionError):
            for other in (
                a,
                replace(b, root=nested),
                replace(b, manifest=a.root / "hidden"),
            ):
                for left, right in ((a, other), (other, a)):
                    with self.assertRaises(ValueError):
                        diff.compare(left, right)

    def test_interleaved_reread(self):
        """功能名：核对跨次漂移。适用条件：两次读取之间某侧出现等长替换。
        子功能：分别替换两侧，必须阻断。不适用条件：代替真正的停写快照。
        """
        files = [("hidden", b"abc")]
        a, b = self.copy("a", files), self.copy("b", files)
        checked = frozen.checked
        for target in (a, b):

            def change_after_read(member):
                """功能名：在第一次读取后修改测试文件。适用条件：单项。
                子功能：只改指定侧。不适用条件：真实副本。
                """
                checked(member)
                if member.path.parent == target.root:
                    member.path.write_bytes(b"def")

            with patch.object(frozen, "checked", change_after_read):
                with self.assertRaises(ValueError):
                    diff.compare(a, b)
            (target.root / "hidden").write_bytes(b"abc")
