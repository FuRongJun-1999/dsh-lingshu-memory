"""独立检查本地写入、锁的存续和已归档的替代依据。"""

import gc
import os
import unittest
import weakref
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from lingshu.adapters import durability
from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Engine, Horizon, Note, Scope
from lingshu.plugins.search import builtins
from shadow_runtime import durability as compatibility
from shadow_runtime.audit import PayloadFreeAuditLog, inspect_audit


class StorageContractTests(unittest.TestCase):
    def test_short_writes_and_retry_keep_a_single_complete_audit_line(self):
        """功能名：在系统只写入部分字节时仍能读回一条完整审计。
        适用条件：单一写入者、临时文件和固定交易编号。
        子功能：逐步写入含中文的审计行，核对重试去重、末端摘要和回读结果。
        不适用条件：不验证多写入者交错或掉电行为。
        """
        real_write = os.write
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "audit.jsonl"
            log = PayloadFreeAuditLog(path)
            fields = dict(
                writer_id="test",
                ts=1,
                tenant="test",
                principal="owner",
                op="write",
                node_id="记录",
                revision=1,
                payload_sha="a" * 64,
                transaction_id="b" * 64,
                durable=False,
            )
            with patch.object(
                durability.os,
                "write",
                side_effect=lambda fd, data: real_write(fd, data[:3]),
            ) as write:
                receipt = log.append(**fields)
            self.assertGreater(write.call_count, 1)
            self.assertEqual(log.append(**fields), receipt)
            status = inspect_audit(path)
            self.assertEqual(status["state"], "ok")
            self.assertEqual(status["count"], 1)
            self.assertEqual(status["last_sha"], receipt["entry_sha"])

    def test_audit_rejects_unreadable_rows_before_commit_or_replay(self):
        """功能名：保证审计写入与读回使用同一字段约定。
        适用条件：临时审计文件和单一写入者。
        子功能：无效事务号不能创建文件，错误类型或不完整的后续记录不能复用早先回执。
        不适用条件：不检查外部签章或事实真伪。
        """
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "audit.jsonl"
            audit = PayloadFreeAuditLog(path)
            fields = dict(
                writer_id="test",
                ts=1,
                tenant="sample",
                principal="owner",
                op="write",
                node_id="sample",
                revision=1,
                payload_sha="a" * 64,
                transaction_id="b" * 64,
                durable=False,
            )
            with self.assertRaisesRegex(ValueError, "INVALID_AUDIT_ENTRY"):
                audit.append(**dict(fields, transaction_id="short"))
            self.assertFalse(path.exists())
            receipt = audit.append(**fields)
            before = path.read_bytes()
            for change in ({"revision": True}, {"ts": -1}, {"node_id": ""}):
                with (
                    self.subTest(change=change),
                    self.assertRaisesRegex(ValueError, "INVALID_AUDIT_ENTRY"),
                ):
                    audit.append(**(fields | change))
            self.assertEqual(audit.append(**fields), receipt)
            self.assertEqual(path.read_bytes(), before)
            partial = before + b'{"seq":2'
            path.write_bytes(partial)
            with self.assertRaisesRegex(ValueError, "AUDIT_CORRUPTED:degraded"):
                audit.append(**fields)
            self.assertEqual(path.read_bytes(), partial)
            self.assertEqual(inspect_audit(path)["reason"], "truncated_tail")

    def test_no_progress_is_not_a_receipt(self):
        """功能名：检查部分写入后无进展会报告失败。
        适用条件：临时文件只接收到开头部分，随后系统返回零。
        子功能：拒绝报告成功，不重复写前缀，也不继续请求同步部分内容。
        不适用条件：不保证已写入的前缀可以回滚。
        """
        real_write = os.write
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.log"
            with (
                patch.object(durability, "fsync_dir"),
                patch.object(durability.os, "fsync") as sync,
                patch.object(
                    durability.os,
                    "write",
                    side_effect=lambda fd, data: (
                        real_write(fd, data[:2]) if len(data) > 3 else 0
                    ),
                ) as write,
                self.assertRaises(OSError),
            ):
                durability.append_line_durable(path, "abcd\n", durable=True)
            self.assertEqual(write.call_count, 2)
            sync.assert_not_called()
            self.assertEqual(path.read_bytes(), b"ab")

    def test_same_path_shares_a_live_lock_only(self):
        """功能名：核对新旧入口只在有使用者期间共用进程锁。
        适用条件：同一路径的两个实例由两套导入名取得。
        子功能：确认实例共用锁，关闭一个后另一个仍可重入，释放最后一个后路径可回收。
        不适用条件：不删除或回收系统锁文件。
        """
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.lock"
            first = durability.ExclusiveFileLock(path)
            second = compatibility.ExclusiveFileLock(path)
            self.assertIs(first._tlock, second._tlock)
            reference = weakref.ref(first._tlock)
            del first
            gc.collect()
            with second, second:
                self.assertIs(reference(), second._tlock)
                self.assertIs(reference(), durability.ExclusiveFileLock(path)._tlock)
            del second
            gc.collect()
            self.assertIsNone(reference())
            self.assertNotIn(str(path.absolute()), durability._PROCESS_LOCKS)
            self.assertTrue(path.is_file())

    def test_readable_loss_distinguishes_archive_from_withdrawal(self):
        """功能名：分别核对可用结论与能取齐原件的结论。
        适用条件：两份独立依据共同支撑一条结论，随后归档一份、撤回另一份。
        子功能：按早期时间回看，逐项核对替代路径、可读性和当前撤回约束。
        不适用条件：不将归档当作反证，不依据结论回填原文。
        """
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        scope = Scope("case", "owner")
        store = MemoryStore(scope)
        engine = Engine(store, scope, builtins())
        rows = tuple(
            Change(
                "add",
                note=Note(
                    key,
                    "diary",
                    "message",
                    key,
                    key,
                    "合成",
                    now,
                    key,
                    paths=(("a",), ("b",)) if key == "result" else (),
                ),
            )
            for key in ("a", "b", "result")
        )
        engine.submit(rows, expected=store.read().head, token="seed", known=now)
        engine.submit(
            (Change("archive", "b"),),
            expected=store.read().head,
            token="file",
            known=now + timedelta(days=1),
        )
        at = Horizon(now, now)
        view = engine.snapshot(at)
        removed = frozenset({"a"})
        self.assertEqual(view.lost(removed), {"a"})
        self.assertEqual(view.lost(removed, require_readable=True), {"a", "result"})
        engine.submit(
            (Change("withdraw", "a"),),
            expected=store.read().head,
            token="withdraw",
            known=now + timedelta(days=2),
        )
        replay = engine.snapshot(at)
        self.assertNotIn("a", replay.editions)
        self.assertEqual(replay.ready, {"b", "result"})
        self.assertEqual(replay.readable(), frozenset())
