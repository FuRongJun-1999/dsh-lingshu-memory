"""读前提审阅只接受完整复验，不接受样本、旧回执和外部口头批准。"""

import subprocess
import sys

from test_frozen_plan import markdown
from test_legacy_import import SourceCopy
from lingshu import legacy_plan
from lingshu.legacy_import import prepare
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

    def test_session_markers(self):
        """功能名：分清旧会话的六种状态。适用条件：全量复核。
        子功能：未归属不得标作外部可补，坏头单列。不适用条件：按人合并。
        """
        self.item(0, session="unattributed")
        self.item(1, session=None)
        self.item(2, session=" ")
        self.item(3, session="trial-old-session")
        self.item(4, session="unassigned")
        self.item(5, session="*")
        self.put("knowledge/missing.md", markdown(id="missing", layer="knowledge"))
        self.put("knowledge/bad.md", b"bad")
        s = self.run_review()
        k = s["candidates"]["knowledge"]
        self.assertEqual(
            k["sessions"],
            dict.fromkeys(
                (
                    "unattributed",
                    "unassigned",
                    "wildcard",
                    "missing",
                    "null",
                    "invalid",
                    "declared",
                    "unreadable",
                ),
                1,
            ),
        )
        self.assertEqual(k["blocked_by"]["session_and_origin"], 6)
        self.assertEqual(k["would_require"].get("external_origin", 0), 0)
        self.assertNotIn("trial-old-session", canonical(s))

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
            [4, 3, 3, 2, 1, 0, 0, 0, 0, 0],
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

    def test_archive_cannot_be_bypassed_by_empty_deletion_log(self):
        """功能名：拒绝历史同号。适用条件：当前原件只有一次增写且日志未记删除。
        子功能：跨批核对回收站、旧自我副本和未决项。不适用条件：由同号推断实际操作。
        """
        layers = (
            "trash",
            "self.bak.20261018-163851",
            "rejected",
            "unresolved",
            "goals",
            "hippocampus",
            "_protected_history",
        )
        for n, layer in enumerate(layers):
            self.item(n)
            self.put(layer + "/hidden.md", markdown(id=f"old-{n}", layer="knowledge"))
        self.finish()
        batch, report = prepare(*self.args)
        self.assertIsNone(batch)
        self.assertEqual(report["issues"]["archive_collision"], len(layers))
        self.assertFalse(self.folder.exists())
        receipts = []
        for action, options in (("dry-run", dict(stop=1)), ("resume", dict(start=2))):
            path = self.lab / action
            path.write_bytes(
                legacy_plan.encoded(
                    legacy_plan.run(action, *self.inputs, batch=2, **options)
                )
            )
            receipts.append(path)
        review = legacy_plan.run("review", *self.inputs, batch=2, receipts=receipts)
        self.assertEqual(review["format"], "frozen-readiness/4")
        s = review["screening"]
        self.assertEqual(s["source_screen_remaining"], 0)
        self.assertEqual(s["retained"]["overlapping_candidate_ids"], len(layers))
        self.assertEqual(
            s["candidates"]["knowledge"]["blocked_by"], {"archive_key": len(layers)}
        )
        self.assertNotIn("old-0", canonical(review))

    def test_no_keys_cannot_be_certified(self):
        """功能名：无法核实历史编号时停下。适用条件：缺号、空白或坏头。
        子功能：可辨认的同号和全库未知项分别计数。不适用条件：选择其他编号绕过。
        """
        self.item(0)
        self.put("trash/a.md", markdown(id="  "))
        self.put("trash/b.md", b"bad")
        self.put("self/c.md", markdown(id=None))
        s = self.run_review()
        self.assertEqual(s["unresolved_noncurrent_keys"], 3)
        self.assertEqual(
            s["retained"]["layers"]["trash"]["invalid"],
            {"missing_id": 1, "header_defer": 1},
        )
        batch, report = prepare(*self.args)
        self.assertIsNone(batch)
        self.assertEqual(
            report["issues"],
            {"archive_key_unknown": 2, "identity_collision_or_unknown": 1},
        )
        self.assertEqual(report["written"], 0)

    def test_equal_counts_can_hide_different_sources(self):
        """功能名：分别核对两个方向。适用条件：可辨编号数量相等但交集不全。
        子功能：保留重复件，避免误伤无关编号。不适用条件：用删除替代原始历史。
        """
        self.item(0)
        for i, k in enumerate(("a", "a", "b")):
            self.put(f"trash/{i}.md", markdown(id=k))
        self.finish(deletion=[dict(id="b", t=1000), dict(id="c", t=1000)])
        path = self.lab / "receipt"
        path.write_bytes(legacy_plan.encoded(legacy_plan.run("dry-run", *self.inputs)))
        ret = legacy_plan.run("review", *self.inputs, receipts=[path])["screening"][
            "retained"
        ]
        self.assertEqual(ret["trash_without_withdrawal"], 1)
        self.assertEqual(ret["withdrawal_without_trash"], 1)
        self.assertEqual(
            ret["layers"]["trash"],
            dict(
                files=3,
                ids=2,
                invalid={},
                repeated_ids=1,
                also_candidate=0,
                also_withdrawn=1,
                candidate_without_withdrawal=0,
            ),
        )
        self.assertEqual(prepare(*self.args)[1]["status"], "PLANNED")
        self.assertFalse(self.folder.exists())

    def test_repeat_mark_never_qualifies_as_one_write(self):
        """功能名：比较多次增写。适用条件：同号有多条日志。
        子功能：同一校验位、变化、缺失分别计量，三种都暂缓。不适用条件：推断多次形成相同事实。
        """
        for i in range(4):
            self.item(i)
        self.events.pop()
        self.events.extend(
            [
                dict(self.events[0], t=1006),
                dict(self.events[1], t=1006, payload_hash="different"),
                dict(self.events[2], t=1006, payload_hash=None),
            ]
        )
        s = self.run_review()
        for kind in ("repeated_mark", "different_marks", "incomplete"):
            self.assertEqual(
                s["additions"][kind],
                dict(ids=1, additions=2, only_additions=1, also_withdrawn=0),
            )
        self.assertEqual(s["additions"]["none"]["ids"], 1)
        self.assertEqual(s["source_screen_remaining"], 0)
        self.assertIsNone(prepare(*self.args)[0])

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
