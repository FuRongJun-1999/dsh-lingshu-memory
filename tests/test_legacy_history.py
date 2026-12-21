"""现场合成旧版日志，验证来源、撤回和跨批断档的统计口径。"""

import hashlib
from unittest.mock import patch

from test_frozen_plan import Copy, markdown
from lingshu.adapters import frozen
from lingshu.kernel.ledger import canonical
from lingshu.legacy_history import scan
from lingshu.plugins.legacy_fields import LOGS


def log(*rows):
    """功能名：构造事件行。适用条件：内存夹具。子功能：保留换行。不适用条件：修复来源。"""
    return b"".join((canonical(row) + "\r\n").encode() for row in rows)


class History(Copy):
    def fill(self, **groups):
        """功能名：生成所有源日志。适用条件：已准备样本。子功能：显式空表。不适用条件：补造真实旁证。"""
        for path, group in LOGS.items():
            self.put(path, groups.get(group, b""))
        self.seal()
        return frozen.inventory(*self.inputs)

    def shard(self, raw, sequence=1, **kwargs):
        """功能名：构造归档及索引。适用条件：单片样本。子功能：可制造记录差异。不适用条件：旧库。"""
        name = f"_audit.{sequence:06}.jsonl"
        self.put("_audit_archive/" + name, raw)
        index = {
            name: dict(
                {"bytes": len(raw), "events": len(raw.splitlines()), "exact": True},
                **kwargs,
            )
        }
        self.put("_audit_archive/_index.json", canonical(index).encode())

    def test_batch_order_and_restore(self):
        """功能名：保护跨批撤回。适用条件：写入、两次删除和恢复乱序。
        子功能：检查去重号、原行、原动作、原文件与载荷摘要。不适用条件：重授权限。
        """
        raw = log(dict(t=2, id="opaque", op="add", payload_hash="first"))
        self.shard(raw)
        files = self.fill(
            audit=log(dict(t=4, id="opaque", op="restore")),
            deletion=b"\n" + log(dict(t=3, id="opaque"), dict(t=3, id="opaque")),
        )
        history, a = scan(files, ["opaque"])
        _, b = scan(tuple(reversed(files)))
        self.assertEqual(a, b)
        self.assertEqual(a["actions"]["deletion"]["deletion"], 2)
        self.assertEqual(a["states"], {"withdrawn_with_restore": 1})
        self.assertEqual(a["activation"], "BLOCK")
        self.assertNotIn("opaque", canonical(a))
        refs = history.refs["opaque"]
        self.assertEqual(len(refs), 4)
        (original,) = [r for r in refs if r.action == "add"]
        self.assertEqual(original.line_sha256, hashlib.sha256(raw).hexdigest())
        self.assertEqual(original.path, "_audit_archive/_audit.000001.jsonl")
        self.assertEqual(original.file_sha256, original.line_sha256)
        self.assertEqual([r.line for r in refs if r.action == "deletion"], [2, 3])

    def test_gap_pruned_unavailable_and_estimate(self):
        """功能名：复核裁剪、漏片和估算。适用条件：留存分片带粗略事件数。
        子功能：不重算丢失原文，按实数统计。不适用条件：证明来源无遗漏。
        """
        self.shard(
            log(dict(t=3, op="add", id="a", payload_hash="foo")),
            3,
            events=999,
            exact=False,
        )
        name = "_audit.000001.jsonl"
        self.put(
            "_audit_archive/_prune_ledger.jsonl",
            log(dict(pruned=[name], lines={name: 17}, lines_total=17)),
        )
        _, d = scan(self.fill())
        self.assertEqual(d["files"]["audit"]["pruned_lines_declared"], 17)
        self.assertEqual(d["files"]["audit"]["index_estimates"], 1)
        self.assertEqual(d["gaps"], {"audit_missing_sequences": 1, "audit_pruned": 1})
        self.assertEqual(d["history"], "DEFER")

    def test_malformed_does_not_hide_later_withdrawal(self):
        """功能名：复核坏行处理。适用条件：超限、重复键、末行无换行。
        子功能：后续删除仍生效并有准确原行。不适用条件：挽救坏行。
        """
        raw = b"x" * (frozen.CHUNK + 7) + b'\n{"id":"a","id":"b"}\n'
        raw += log(dict(op="withdraw", id="a", t=4)).strip()
        history, d = scan(self.fill(audit=raw), ["a"])
        self.assertEqual(d["gaps"], {"audit_invalid_line": 1, "audit_oversize_line": 1})
        self.assertEqual(d["states"], {"withdrawn": 1})
        self.assertEqual(history.refs["a"][0].line, 3)

    def test_unknown_conflict_and_preimage(self):
        """功能名：验证原件分歧和历史前像。适用条件：同号多写、跨号引用和未知动作。
        子功能：未知标签只见计数，前像不得借用他人编号。不适用条件：依据歧义历史授权。
        """
        ref = "_protected_history/item/a.md"
        self.put(ref, markdown(id="item", layer="knowledge"))
        self.put("_protected_history/item/b.md", markdown(id="item"))
        self.put("other.jsonl", b"x")
        files = self.fill(
            audit=log(
                dict(op="add", id="x", t=1, payload_hash="first"),
                dict(op="add", id="x", t=1, payload_hash="second"),
                dict(op="extra_action", id="y", t=2),
            ),
            preimage_log=log(
                dict(action="preimage", node_id="item", t=4, snapshot=ref),
                dict(action="snapshot", node_id="item", t=5, snapshot=ref),
                dict(action="preimage", node_id="someone", t=6, snapshot=ref),
            ),
        )
        _, d = scan(files)
        self.assertEqual(d["states"]["payload_conflict"], 1)
        self.assertEqual(
            d["gaps"],
            dict(
                unknown_action=1,
                ambiguous_image=1,
                orphan_image=1,
                preimage_log_invalid_line=1,
                unclassified_logs=1,
            ),
        )
        self.assertNotIn("extra_action", canonical(d))

    def test_no_invented_live_audit_or_privacy_failure(self):
        """功能名：区分日志缺失和旧读取异常。适用条件：只有密级记录。
        子功能：只计旧事件，不解密。不适用条件：从失败记录推断正文损坏。
        """
        self.put("_crypto.jsonl", log(dict(op="open_failed", node_id="x", ts=7)))
        self.seal()
        _, d = scan(frozen.inventory(*self.inputs))
        self.assertEqual(d["states"], {"sealed_review": 1})
        self.assertEqual(d["gaps"]["audit_missing_current"], 1)
        self.assertEqual(d["actions"]["crypto"]["open_failed"], 1)

    def test_oversized_reference_set_never_looks_complete(self):
        """功能名：限制内存引用。适用条件：目标过多或重复。
        子功能：不截断后声称完整。不适用条件：调整生产配额。
        """
        files = self.fill(audit=log(dict(id="x", op="add", t=1)))
        with (
            patch("lingshu.plugins.legacy_events.MAX_REFS", 0),
            self.assertRaisesRegex(ValueError, "capacity"),
        ):
            scan(files, ["x"])

    def test_chunk_splitting_preserves_utf8(self):
        """功能名：保持物理行。适用条件：跨字节块中文与空行。
        子功能：核对首行签名、后续编号和摘要。不适用条件：按字符偏移替代原字节。
        """
        first = (
            b"\xef\xbb\xbf"
            + log(dict(op="add", id="x", t=3, payload_hash="a" * 64))
            + b"\n"
        )
        raw = log(dict(op="add", id="原件", t=5, payload_hash="a"))
        raw = b" " * (frozen.CHUNK - 1 - raw.index("原".encode()) - len(first)) + raw
        files = self.fill(audit=first + raw)
        history, d = scan(files, ["原件"])
        self.assertEqual(history.refs["原件"][0].line, 3)
        self.assertEqual(d["gaps"], {})
        self.assertEqual(
            history.refs["原件"][0].line_sha256, hashlib.sha256(raw).hexdigest()
        )
