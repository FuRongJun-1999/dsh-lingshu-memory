"""仅在临时目录构造文件。真实副本、摘要清单和生成回执均不随仓库分发。"""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from lingshu import legacy_plan as plan
from lingshu.adapters import frozen
from lingshu.plugins.legacy_fields import FIELDS, GROUPS, inspect_header, parse_header


def markdown(**fields):
    """功能名：合成旧资料。适用条件：测试。子功能：逐行值。 不适用条件：实际来源。"""
    return (
        "---\n"
        + "".join(f"{k}: {json.dumps(v)}\n" for k, v in fields.items())
        + "---\nprivate-body-marker\n"
    ).encode()


class Copy(unittest.TestCase):
    def setUp(self):
        """功能名：隔离测试。适用条件：临时目录。子功能：外置清单。不适用条件：真实资料。"""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lab = Path(tmp.name).resolve()
        self.root = self.lab / "copy"
        self.root.mkdir()
        self.manifest = self.lab / "manifest"
        self.rows = []

    def put(self, name, raw):
        """功能名：写合成文件。适用条件：测试目录。子功能：独立计量。不适用条件：业务写。"""
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        self.rows.append(
            {"path": name, "size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
        )
        return path

    def seal(self):
        """功能名：固定清单。适用条件：独立样本。子功能：按原始字节计量。不适用条件：签名。"""
        raw = b"".join(json.dumps(row).encode() + b"\r\n" for row in self.rows)
        self.manifest.write_bytes(raw)
        self.inputs = self.root, self.manifest, hashlib.sha256(raw).hexdigest()


class Frozen(Copy):
    def test_resume_replays_every_byte(self):
        """功能名：分批复验。适用条件：多批次。子功能：拒绝漏批、重批、乱序和数字变型。
        不适用条件：信任中间件声明。
        """
        for i in range(5):
            self.put(f"knowledge/{i}.md", markdown(id=str(i), layer="knowledge"))
        self.seal()
        first = plan.run("dry-run", *self.inputs, batch=2, stop=1)
        rest = plan.run("resume", *self.inputs, batch=2, start=2)
        left, right = self.lab / "first", self.lab / "rest"
        left.write_bytes(plan.encoded(first))
        right.write_bytes(plan.encoded(rest))
        verify = lambda files: plan.run("verify", *self.inputs, batch=2, receipts=files)
        output = verify([left, right])
        self.assertEqual(output["counts"]["files"], 5)
        self.assertEqual(output["written"], 0)
        self.assertEqual(output["activation"], "BLOCK")
        for subset in ([], [left], [right], [left, left, right], [right, left]):
            with self.assertRaises(ValueError):
                verify(subset)
        first["reports"][0]["files"] = 2.0
        left.write_bytes(plan.encoded(first))
        with self.assertRaises(ValueError):
            verify([left, right])

    def test_bounded_digest_and_private_output(self):
        """功能名：超限单件。适用条件：前缀后仍有字节。子功能：尾部变化阻断且不披露字段。
        不适用条件：只核文件大小。
        """
        raw = markdown(
            id="private-id", layer="knowledge", hidden_marker="private-value"
        )
        path = self.put("knowledge/private-name.md", raw + b"z" * frozen.CHUNK)
        self.seal()
        d = plan.run("dry-run", *self.inputs, budget=32)
        self.assertEqual(d["counts"]["volume"]["stream_only"], 1)
        self.assertEqual(d["counts"]["volume"]["unknown_field_defer"], 1)
        self.assertNotIn(b"private-", plan.encoded(d))
        self.assertNotIn(b"hidden_marker", plan.encoded(d))
        with path.open("r+b") as out:
            out.seek(-1, 2)
            out.write(b"x")
        with self.assertRaises(ValueError):
            plan.run("dry-run", *self.inputs, budget=32)
        cmd = [
            sys.executable,
            "-B",
            "-m",
            "lingshu.legacy_plan",
            "dry-run",
            "--root",
            self.root,
            "--manifest",
            self.manifest,
            "--digest",
            self.inputs[-1],
        ]
        result = subprocess.run(cmd, capture_output=True)
        self.assertEqual(result.returncode, 1)
        self.assertFalse(result.stderr)
        self.assertEqual(
            json.loads(result.stdout),
            {"status": "BLOCK", "written": 0, "activation": "BLOCK"},
        )

    def test_dispositions_and_small_sample(self):
        """功能名：验证各层处置。适用条件：混合来源。子功能：抽样不查档案，每件恰归一类。
        不适用条件：将抽样当全量。
        """
        for key in (
            "knowledge",
            "structural",
            "contextual",
            "self",
            "anchor",
            "trash",
            "goals",
            "unresolved",
            "rejected",
            "self.bak.20000101-123456",
            "_protected_history",
            "other",
        ):
            self.put(key + "/one.md", markdown(layer=key, id="one"))
        self.put("_audit.jsonl", b"")
        self.put("copy.bin", b"x")
        self.seal()
        d = plan.run("dry-run", *self.inputs)
        self.assertEqual(
            d["counts"]["disposition"],
            {
                "candidate_defer": 3,
                "identity_defer": 2,
                "retain_history": 6,
                "unclassified_defer": 2,
                "retain_evidence": 1,
            },
        )
        small = plan.run("dry-run", *self.inputs, sample=2)
        self.assertEqual(small["coverage"], "sample")
        self.assertEqual(small["counts"]["disposition"], {"candidate_defer": 2})
        with self.assertRaises(ValueError):
            plan.run("dry-run", *self.inputs, sample=4)

    def test_headers_with_ambiguity_keep_only_separate_access_indicators(self):
        """功能名：分离头部损坏和保护标记。适用条件：独立字段可解析。
        子功能：拒绝非有限值、孤立代理、重复和未闭合头。不适用条件：代修旧条件。
        """
        self.assertEqual(len(FIELDS), len(" ".join(GROUPS.values()).split()))
        raw = markdown(
            id="a",
            layer="anchor",
            protected=True,
            sensitivity="private",
            condition_space={"nested": [float("inf")]},
        )
        counts, known, access = inspect_header(raw, "anchor")
        self.assertEqual(counts, {"header_defer": 1, "nonfinite_defer": 1})
        self.assertEqual(
            access, {"partial_protected_true": 1, "partial_sensitivity_private": 1}
        )
        self.assertFalse(known)
        for data in (
            raw,
            b"---\nid: 1\nid: 2\n---\n",
            b"---\nid: 1",
            b'---\nid: {"q":1,"q":2}\n---\n',
            b'---\nid: "\\ud800"\n---\n',
        ):
            with self.assertRaises(ValueError):
                parse_header(data)
            self.assertEqual(inspect_header(data, "knowledge")[0]["header_defer"], 1)
        for props, expected in (
            ({}, "missing"),
            ({"sensitivity": None}, "null"),
            ({"sensitivity": False}, "invalid"),
        ):
            self.assertEqual(
                inspect_header(markdown(id="a", **props), "self")[2][
                    "sensitivity_" + expected
                ],
                1,
            )

    def test_manifest_exact_closure(self):
        """功能名：核对目录边界。适用条件：独立清单。
        子功能：拒错摘要、缺项、多项、重复、非法路径与布尔尺寸。不适用条件：补齐文件。
        """
        self.put("x.md", b"r")
        self.seal()
        with self.assertRaises(ValueError):
            frozen.inventory(self.root, self.manifest, "0" * 64)
        with self.assertRaises(ValueError):
            plan.run("dry-run", *self.inputs, batch=True)
        (original,) = self.rows
        for name in (
            "../outside",
            "x/./y",
            "x\\a",
            "x.md",
            "X.MD",
            "C:/x",
            "/x",
            "x:alt",
        ):
            self.rows = [original, dict(original, path=name)]
            self.seal()
            with self.assertRaises(ValueError):
                frozen.inventory(*self.inputs)
        self.rows = [dict(original, size=True)]
        self.seal()
        with self.assertRaises(ValueError):
            frozen.inventory(*self.inputs)
        self.rows = [original]
        self.seal()
        self.put("extra", b"")
        with self.assertRaises(ValueError):
            frozen.inventory(*self.inputs)

    def test_reject_hardlinks(self):
        """功能名：拒绝共享文件。适用条件：支持硬链的测试目录。
        子功能：根外仍有同一原件时中止。不适用条件：隔离运行时写者。
        """
        path = self.put("a", b"value")
        self.seal()
        try:
            os.link(path, self.lab / "second")
        except OSError:
            self.skipTest("hardlinks unavailable")
        with self.assertRaises(ValueError):
            frozen.inventory(*self.inputs)
