"""读前提审阅只接受完整复验，不接受样本、旧回执和外部口头批准。"""

import subprocess
import sys

from test_frozen_plan import markdown
from test_legacy_import import SourceCopy
from lingshu import legacy_plan
from lingshu.kernel import Rejected
from lingshu.kernel.ledger import canonical, loads
from lingshu.plugins.legacy_fields import FIELDS
from lingshu.plugins.legacy_intake import CONVERTIBLE


class Readiness(SourceCopy):
    def prepare_copy(self):
        """功能名：构造全量预演。适用条件：临时目录。子功能：固定一份回执。不适用条件：批准。"""
        self.finish()
        report = legacy_plan.run("dry-run", *self.inputs)
        self.receipt = self.lab / "check"
        self.receipt.write_bytes(legacy_plan.encoded(report))
        self.options = dict(receipts=[self.receipt])

    def run_review(self):
        """功能名：重算全部。适用条件：临时副本。子功能：检查两条路径一致。不适用条件：迁入。"""
        self.prepare_copy()
        report = legacy_plan.run("review", *self.inputs, **self.options)
        self.assertEqual(
            report["verification"],
            legacy_plan.run("verify", *self.inputs, **self.options),
        )
        self.assertEqual(report["activation"], "BLOCK")
        self.assertEqual(report["written"], 0)
        self.assertFalse(self.folder.exists())
        return report["screening"]

    def test_source_checks_cannot_issue(self):
        """功能名：可进入来源复核仍待批准。适用条件：独立单条。子功能：确认退出码。不适用条件：真实授权。"""
        self.item(1)
        screening = self.run_review()
        self.assertEqual(screening["source_screen_remaining"], 1)
        self.assertEqual(screening["identity_signoffs"], "NOT_CHECKED")
        p = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                "-B",
                "-m",
                "lingshu.legacy_plan",
                "review",
                "--root",
                str(self.root),
                "--manifest",
                str(self.manifest),
                "--digest",
                self.inputs[-1],
                "--receipt",
                str(self.receipt),
            ],
            capture_output=True,
            timeout=40,
        )
        self.assertEqual(p.returncode, 3, p.stderr)
        status = loads(p.stdout)
        self.assertEqual(status["screening"], loads(canonical(screening)))
        self.assertNotIn("old-1", canonical(status))
        self.assertNotIn("source-ref-marker", canonical(status))

    def test_each_key_has_a_route(self):
        """功能名：验证逐字段去向。适用条件：已知和未知键。子功能：未知名只计数。不适用条件：忽略附加字段。"""
        self.item(0, doc_ref={}, writer="source-ref-marker")
        self.item(1, **{"source-ref-marker": True})
        self.item(2, layer="structural")
        s = self.run_review()
        table = s["field_map"]
        self.assertEqual(table.keys(), FIELDS.keys())
        self.assertEqual(
            {k for k, v in table.items() if v["route"] != "defer"}, CONVERTIBLE
        )
        self.assertEqual(table["condition_space"]["route"], "retold_bounds")
        self.assertEqual(table["doc_ref"]["route"], "defer")
        self.assertEqual(
            table["writer"]["files"], {"knowledge": 1, "structural": 0, "contextual": 0}
        )
        self.assertNotIn("source-ref-marker", canonical(s))
        self.assertEqual(s["unknown_field_files"], {"knowledge": 1})
        self.assertEqual(s["candidates"]["knowledge"]["blocked_by"]["fields"], 2)
        self.assertEqual(s["source_screen_remaining"], 1)

    def test_identifiers_and_access(self):
        """功能名：身份原件逐件留存。适用条件：密级不一和同号。子功能：坏头留分母。不适用条件：密钥使用。"""
        self.item(0)
        self.item(1, sensitivity="private")
        self.item(2, protected=True)
        self.item(3, session=None)
        self.put("self/a.md", markdown(id="old-0", sensitivity="secret"))
        self.put("self/b.md", markdown(id="owner", sensitivity="private"))
        self.put("self/c.md", markdown(id="unknown"))
        self.put("anchor/a.md", b"bad")
        self.put("knowledge/z.md", b"bad")
        s = self.run_review()
        self.assertEqual(s["source_screen_remaining"], 0)
        self.assertEqual(s["identity_overlap_ids"], 1)
        self.assertEqual(
            s["identity"]["self"],
            {
                "files": 3,
                "sealed_hold": 1,
                "manual_reaffirmation": 1,
                "classification_hold": 1,
            },
        )
        self.assertEqual(s["identity"]["anchor"], {"files": 1, "header_hold": 1})
        counts = s["candidates"]["knowledge"]
        self.assertEqual(counts["files"], 5)
        self.assertEqual(
            counts["blocked_by"],
            {
                "identity_key": 1,
                "level": 1,
                "protection": 1,
                "session_and_origin": 1,
                "header": 1,
            },
        )
        self.assertEqual(
            [counts["remaining"][k] for k in s["step_order"]],
            [4, 3, 2, 1, 0, 0, 0, 0, 0],
        )

    def test_batch_boundaries_do_not_hide_challenges(self):
        """功能名：检查跨批反证和撤回。适用条件：多批回执。子功能：依赖两侧均需复核。不适用条件：推理真伪。"""
        self.item(1)
        self.item(2, edges=[{"type": "tension", "target": "old-1"}])
        self.item(3)
        self.item(4, condition_space={})
        self.item(5, merge_count=1)
        self.finish(deletion=[dict(id="old-3", t=1009)])
        ps = []
        for args in (("dry-run", dict(stop=1)), ("resume", dict(start=2))):
            path = self.lab / args[0]
            path.write_bytes(
                legacy_plan.encoded(
                    legacy_plan.run(args[0], *self.inputs, batch=2, **args[1])
                )
            )
            ps.append(path)
        report = legacy_plan.run("review", *self.inputs, batch=2, receipts=ps)
        c = report["screening"]["candidates"]["knowledge"]
        self.assertEqual(c["blocked_by"], {"standalone": 2, "one_add": 1, "shape": 2})
        self.assertEqual(c["remaining"]["one_add"], 0)
        for receipts in (ps[:1], ps[::-1]):
            with self.assertRaises(Rejected):
                legacy_plan.run("review", *self.inputs, batch=2, receipts=receipts)

    def test_mixed_failures_are_not_counted_as_alternatives(self):
        """功能名：区分独立计数和交集。适用条件：同件有多个问题。
        子功能：保留缺字段、状态和历史三项，独立计算需补外证。不适用条件：选择性忽略。
        """
        self.item(1, writer="x", lifecycle_state="invalid", owner=None)
        self.item(2, writer="x")
        self.events.clear()
        self.put("knowledge/no-name.md", markdown(id="blank", layer="knowledge"))
        s = self.run_review()
        group = s["candidates"]["knowledge"]
        self.assertEqual(group["blocked_by"]["fields"], 2)
        self.assertEqual(group["blocked_by"]["one_add"], 3)
        self.assertEqual(
            group["combinations"],
            {
                "session_and_origin+shape+fields+one_add": 1,
                "fields+one_add": 1,
                "level+session_and_origin+shape+one_add": 1,
            },
        )
        self.assertEqual(group["would_require"]["protection_basis"], 1)

    def test_require_whole_and_unchanged_input(self):
        """功能名：拒绝样本和事后改动。适用条件：名录可读。子功能：重核每个字节。不适用条件：抽样推广。"""
        self.item(0)
        row = self.put("stored/other", b"123")
        self.prepare_copy()
        for extra in ({"sample": 1}, {"stop": 1}, {"receipts": []}, {"start": 2}):
            with self.assertRaises(Rejected):
                legacy_plan.run("review", *self.inputs, **(self.options | extra))
        row.write_bytes(b"124")
        with self.assertRaises(Rejected):
            legacy_plan.run("review", *self.inputs, **self.options)
