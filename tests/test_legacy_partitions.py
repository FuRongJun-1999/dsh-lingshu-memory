"""同一旧编号的多条预览不代表多份原始对话。只用临时构造的字节。"""

import json
from unittest.mock import patch

from test_frozen_plan import Copy, markdown
from lingshu import legacy_plan, partition_scan
from lingshu.adapters import frozen
from lingshu.kernel import Rejected


def entry(ref="old-key", **extra):
    """功能名：合成预览。适用条件：临时目录。子功能：固定八字段。不适用条件：真实记录。"""
    row = dict(
        aliases=[],
        day="2025-01-02",
        id=ref,
        layer="knowledge",
        preview="hidden-preview",
        session="hidden-session",
        t=100,
        tags=[],
    )
    return json.dumps(row | extra).encode() + b"\n"


class PartitionReview(Copy):
    def review(self):
        """功能名：复核额外检查。适用条件：完整副本。
        子功能：确认不改默认报告或消除既有阻断。不适用条件：激活。
        """
        self.seal()
        receipt = self.lab / "receipt"
        receipt.write_bytes(
            legacy_plan.encoded(legacy_plan.run("dry-run", *self.inputs))
        )
        inputs = dict(receipts=[receipt])
        report = legacy_plan.run(
            "review", *self.inputs, compare_partitions=True, **inputs
        )
        info = report.pop("partitions")
        self.assertEqual(report, legacy_plan.run("review", *self.inputs, **inputs))
        self.assertEqual(report["activation"], "BLOCK")
        self.assertEqual(info["disposition"], "DEFER")
        self.assertNotIn(b"hidden-", legacy_plan.encoded(info))
        self.assertNotIn(b"old-key", legacy_plan.encoded(info))
        return info

    def test_two_orders_and_kept_duplicates(self):
        """功能名：验证内容同集。适用条件：文件边界和次序不同。
        子功能：分别核对重复、缺号、回收站同号、无来源与身份交集。不适用条件：判断可读。
        """
        a, b = entry(), entry("hidden-other")
        c = entry("hidden-id") + entry(None) + entry("hidden-past")
        self.put("hidden-parent/sessions/hidden-1.jsonl", a + a)
        self.put("hidden-parent/sessions/hidden-2.jsonl", b + c)
        self.put("hidden-parent/days/hidden-3.jsonl", b + a + c + a)
        self.put("hidden-parent/days/ignored.json", a)
        for layer, ref in (
            ("knowledge", "old-key"),
            ("self", "hidden-id"),
            ("trash", "old-key"),
            ("rejected", "hidden-past"),
        ):
            self.put(f"{layer}/hidden.md", markdown(id=ref, layer=layer))
        self.put("trash/bad.md", b"broken")
        p = self.review()
        self.assertEqual(p["line_comparison"], {"same_line_multiset": 1})
        self.assertEqual(p["references"]["archive_header_defer"], 1)
        for side in ("days", "sessions"):
            stats = p["sides"][side]
            self.assertEqual(
                (stats["lines"], stats["preview_rows"], stats["missing_id"]), (6, 6, 1)
            )
            self.assertEqual((stats["distinct_ids"], stats["repeated_ids"]), (4, 1))
            self.assertEqual(
                p["references"]["matched_ids"][side],
                dict(
                    candidate=1,
                    also_in_trash=1,
                    identity=1,
                    trash=1,
                    other_history=1,
                    unresolved=1,
                ),
            )

    def test_never_cancel_across_roots_and_count_copies(self):
        """功能名：按父目录核对。适用条件：两组相反缺失。
        子功能：发现重复次数不等，缺侧与空组单列。不适用条件：全局相抵。
        """
        a, b = entry(), entry("other")
        for parent, left, right in (
            ("a", a + a + b, a + b),
            ("b", a + b, a + a + b),
            ("c", b"", b""),
        ):
            self.put(f"{parent}/sessions/one.jsonl", left)
            self.put(f"{parent}/days/two.jsonl", right)
        self.put("d/sessions/only.jsonl", a)
        p = self.review()
        self.assertEqual(p["groups"], 4)
        self.assertEqual(p["line_comparison"], dict(different=2, empty=1, one_sided=1))
        self.assertEqual(p["sides"]["sessions"]["unmatched_lines"], 2)
        self.assertEqual(p["sides"]["days"]["unmatched_lines"], 1)

    def test_byte_identity_and_unsupported_shape_are_independent(self):
        """功能名：核对原行。适用条件：缺换行或两份同样损坏的记录。
        子功能：区分相同字节与可定位预览，拒绝未知键、重复键和布尔时间。不适用条件：猜测补行。
        """
        malformed = entry(extra="hidden-marker") + b'{"id":0,"id":1}\n' + entry(t=True)
        for side in ("sessions", "days"):
            self.put(f"pair/{side}/hidden-name.jsonl", malformed)
        self.put("sessions/hidden-1.jsonl", entry().rstrip())
        self.put("days/hidden-2.jsonl", entry())
        p = self.review()
        self.assertEqual(p["line_comparison"], dict(different=1, same_line_multiset=1))
        for stats in p["sides"].values():
            self.assertEqual(
                (stats["invalid"], stats["other_shape"], stats["preview_rows"]),
                (1, 2, 1),
            )
            self.assertEqual(stats["unmatched_lines"], 1)

    def test_limits_leave_uncertainty_visible(self):
        """功能名：限制内存。适用条件：行、差异项或旧编号过多。
        子功能：继续核对后续行，超限不宣称匹配。不适用条件：输出不完整的编号交集。
        """
        a = entry() + entry("other")
        for side in ("sessions", "days"):
            self.put(f"pair/{side}/one.jsonl", a)
            self.put(
                f"oversize/{side}/two.jsonl", b"x" * frozen.CHUNK + b"\n" + entry()
            )
        with (
            patch.object(partition_scan, "MAX_DIFFERENCES", 1),
            patch.object(partition_scan, "MAX_IDS", 1),
        ):
            p = self.review()
        self.assertEqual(p["line_comparison"], {"indeterminate": 2})
        self.assertEqual(p["references"], "INDETERMINATE")
        for stats in p["sides"].values():
            self.assertEqual(
                (stats["oversize"], stats["preview_rows"], stats["reference_limit"]),
                (1, 3, 1),
            )
            self.assertNotIn("distinct_ids", stats)

    def test_explicit_review_only(self):
        """功能名：检查调用边界。适用条件：没有预览。子功能：拒绝绕过完整审阅。不适用条件：抽样推广。"""
        self.put("nonsessions/a.jsonl", entry())
        self.put("sessions/unrelated/file.jsonl", entry())
        p = self.review()
        self.assertEqual(p["groups"], 0)
        for action in ("dry-run", "resume", "verify"):
            with self.assertRaises(Rejected):
                legacy_plan.run(action, *self.inputs, compare_partitions=True)
