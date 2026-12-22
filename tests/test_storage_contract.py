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


class StorageContractTests(unittest.TestCase):
    def test_partial_write_is_completed(self):
        real_write = os.write
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "receipt.log"
            with patch.object(durability.os, "write", side_effect=lambda fd, data: real_write(fd, data[:2])):
                durability.append_line_durable(path, "合成回执\n", durable=True)
            self.assertEqual(path.read_bytes(), ("合成回执" + os.linesep).encode())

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
        """功能名：核对工作台入口只在有使用者期间共用进程锁。
        适用条件：同一路径的两个实例分别取得。
        子功能：确认实例共用锁，关闭一个后另一个仍可重入，释放最后一个后路径可回收。
        不适用条件：不删除或回收系统锁文件。
        """
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.lock"
            first = durability.ExclusiveFileLock(path)
            second = durability.ExclusiveFileLock(path)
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
