"""通过隔离账户验证普通查询、转述和故障边界。"""

import os
import sqlite3
from dataclasses import replace
from datetime import datetime, timezone
from unittest.mock import patch

from test_legacy_import import SourceCopy
from test_migration_access import authority
from lingshu.adapters import import_receipt as receipts
from lingshu.adapters import issued_access as access
from lingshu.adapters.dsh_wire import respond
from lingshu.adapters.journal import local_store
from lingshu.dsh_mcp import ManagedChannel
from lingshu.import_run import transfer
from lingshu.kernel import Change, Engine, Note, Rejected
from lingshu.kernel.ledger import canonical, loads
from lingshu.plugins.legacy_requests import Bridge
from lingshu.plugins.search import builtins


class Isolation(SourceCopy):
    def populate(self):
        """功能名：同范围放入两类记录。适用条件：合成账户。子功能：建立首批和新写。不适用条件：旧库。"""
        self.b = self.batch(8)
        transfer(self.b, "apply", self.b.ticket)
        self.row = receipts.read(self.home, self.b.scope)
        self.receipt = self.home / ("transfer-" + self.b.scope + ".json")
        store = local_store(self.folder)
        engine = Engine(store, store.scope, builtins())
        moment = datetime.now(timezone.utc)
        note = Note(
            "later", "library", "claim", "后续", "独立晴空", "日常", moment, "later"
        )
        engine.submit(
            (Change("add", note=note),),
            expected=store.read().head,
            token="later",
            known=moment,
        )

    def reader(self, **kwargs):
        """功能名：绑定合成读者。适用条件：已签发。子功能：可选限定范围。不适用条件：冒充宿主认证。"""
        return ManagedChannel(
            self.home, "s", "site", "u", require_issued=True, **kwargs
        )

    def test_reuse_is_bounded_and_connection_local(self):
        """功能名：复用同一批次的账本解析。适用条件：已查证回执和索引连接。
        子功能：验证重复读取、不同连接、限额与未启用索引。不适用条件：预存结果页。
        """
        self.populate()
        method = "memory_read"
        query = dict(query="晴空")
        a, b = self.reader(indexed=True), self.reader(indexed=True)
        first = a.call(method, query)
        engine = a._publication.engine
        size = (self.folder / "journal.json").stat().st_size
        db = sqlite3.connect(self.folder / "journal.sqlite3")
        try:
            size += db.execute("SELECT sum(length(entry)) FROM batches").fetchone()[0]
        finally:
            db.close()
        size += sum(p.stat().st_size for p in (self.folder / "originals").rglob("*.md"))
        self.assertEqual(engine.store.cached_bytes, size)
        self.assertEqual(a.call(method, query), first)
        self.assertIs(a._publication.engine, engine)
        self.assertEqual(b.call(method, query), first)
        self.assertIsNot(b._publication.engine, engine)
        for channel in (self.reader(), self.reader(indexed=True)):
            if channel.indexed:
                channel.retained_bytes = 1
            self.assertEqual(channel.call(method, query)["hits"], first["hits"])
            self.assertIsNone(channel._publication)

    def test_warm_read_rechecks_bytes(self):
        """功能名：复核每一轮文件。适用条件：已查询同一批次。
        子功能：同尺寸和时间的损坏停止交付，修复后可重新读取。不适用条件：替代真实备份。
        """
        self.populate()
        reader = self.reader(indexed=True)
        query = dict(query="晴空")
        expected = reader.call("memory_read", query)
        path = next(
            p
            for p in (self.folder / "originals").rglob("*.md")
            if "独立晴空".encode() in p.read_bytes()
        )
        data = path.read_bytes()
        info = path.stat()
        changed = data.replace("晴空".encode(), "白云".encode())
        self.assertNotEqual(data, changed)
        self.assertEqual(len(data), len(changed))
        path.write_bytes(changed)
        os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
        with self.assertRaises(Rejected):
            reader.call("memory_read", query)
        self.assertIsNone(reader._publication)
        path.write_bytes(data)
        self.assertEqual(reader.call("memory_read", query), expected)

    def test_warm_receipt_loss_and_revocation(self):
        """功能名：撤销后不沿用旧解析。适用条件：已启用索引的受管账户。
        子功能：坏回执不交付转述，资格变化清除解析、页与旧编号直读。不适用条件：撤销已发材料。
        """
        self.populate()
        bridge = self.reader(indexed=True, bridge=Bridge(self.b.ticket, "tenant"))
        value = bridge.call("mdcg_get", dict(node_id="old-0"))
        self.assertTrue(value["hits"])
        self.assertIsNotNone(bridge._publication)
        self.receipt.write_bytes(b"{")
        with self.assertRaises(Rejected):
            bridge.call("mdcg_get", dict(node_id="old-0"))
        self.assertIsNone(bridge._publication)
        receipts.save(self.home, self.row)
        page = bridge.call("memory_read", dict(query="云雀"))
        self.assertIn("cursor", page)
        access.issue(
            self.home, authority(revision=2, projects={}), expected=self.policy.stamp
        )
        with self.assertRaises(Rejected):
            bridge.call("memory_next", dict(cursor=page["cursor"]))
        self.assertIsNone(bridge._publication)
        self.assertFalse(bridge.pages)
        with self.assertRaises(Rejected):
            bridge.call("mdcg_get", dict(node_id="old-0"))

    def test_warm_ledger_withdrawal_and_history(self):
        """功能名：追加撤回应立即生效。适用条件：已建立索引和分页句柄。
        子功能：外部写入后按编号、旧页和双时间复查。不适用条件：承诺跨进程原子交付。
        """
        self.populate()
        reader = self.reader(indexed=True)
        page = reader.call("memory_read", dict(query="云雀"))
        stamp = datetime.now(timezone.utc).isoformat()
        store = local_store(self.folder)
        log = store.read()
        store.write(
            tuple(Change("withdraw", target=c.note.id) for c in log.commits[0].changes),
            expected=log.head,
            token="closed",
            known=datetime.now(timezone.utc),
        )
        self.assertFalse(
            reader.call("memory_get", dict(id=page["hits"][0]["id"]))["hits"]
        )
        self.assertFalse(
            reader.call(
                "memory_history", dict(query="云雀", valid_at=stamp, known_by=stamp)
            )["hits"]
        )
        self.assertTrue(reader.call("memory_read", dict(query="晴空"))["hits"])
        with self.assertRaisesRegex(Rejected, "stale_cursor"):
            reader.call("memory_next", dict(cursor=page["cursor"]))

    def test_damage_blocks_only_transfers(self):
        """功能名：破损后按用途重读。适用条件：已有索引和游标。子功能：检查历史与原号。不适用条件：改权限。"""
        self.populate()
        for indexed in (False, True):
            reader = self.reader(indexed=indexed)
            ordinary = reader.call("memory_read", {"query": "晴空"})["hits"][0]["id"]
            original = reader.call("memory_read", {"query": "云雀"})
            prior = original["hits"][0]["id"]
            now = datetime.now(timezone.utc).isoformat()
            self.receipt.write_bytes(b'{"sensitive":')
            current = reader.call("memory_read", {"query": "晴空"})
            self.assertTrue(current["partial"])
            self.assertEqual(reader.transfer_notices, {"receipt_unreadable"})
            self.assertEqual(current["hits"][0]["id"], ordinary)
            self.assertNotIn("sensitive", canonical(current))
            self.assertEqual(
                len(reader.call("memory_get", dict(id=ordinary))["hits"]), 1
            )
            self.assertFalse(reader.call("memory_get", dict(id=prior))["hits"])
            self.assertFalse(
                reader.call(
                    "memory_history", dict(query="云雀", valid_at=now, known_by=now)
                )["hits"]
            )
            with self.assertRaisesRegex(Rejected, "stale_cursor"):
                reader.call("memory_next", dict(cursor=original["cursor"]))
            receipts.save(self.home, self.row)
            self.assertTrue(reader.call("memory_get", dict(id=prior))["hits"])
            self.assertFalse(reader.transfer_notices)

    def test_mismatch_and_bridge(self):
        """功能名：首批不符不放行。适用条件：正常账本。子功能：桥接连接不得借查新件。不适用条件：重建回执。"""
        self.populate()
        reader = self.reader()
        bridge = self.reader(bridge=Bridge(self.b.ticket, "tenant"))
        receipts.save(self.home, replace(self.row, head="0" * 64))
        payload, error = respond(
            reader.call, {"memory_read"}, "memory_read", dict(query="晴空")
        )
        self.assertFalse(error)
        self.assertTrue(loads(payload)["partial"])
        self.assertEqual(reader.transfer_notices, {"batch_mismatch"})
        self.assertFalse(reader.call("memory_read", dict(query="云雀"))["hits"])
        for name, args in (
            ("mdcg_get", dict(node_id="old-1")),
            ("memory_read", dict(query="晴空")),
        ):
            with self.assertRaisesRegex(Rejected, "unavailable"):
                bridge.call(name, args)
        self.assertNotIn(
            "partial", self.reader(selection={}).call("memory_read", dict(query="晴空"))
        )
        other = ManagedChannel(self.home, "t", "site", "v", require_issued=True)
        result = other.call("memory_read", dict(query="晴空"))
        self.assertFalse(result["hits"])
        self.assertNotIn("partial", result)

    def test_empty_scope_is_not_a_ready_batch(self):
        """功能名：空账本遇到旧回执。适用条件：空范围。子功能：报告未匹配。不适用条件：重造旧件。"""
        b = self.batch()
        self.folder.mkdir(mode=0o700)
        local_store(self.folder, create=True)
        row, _ = b.predict(datetime.now(timezone.utc))
        receipts.save(self.home, replace(row, state="ready"))
        reader = self.reader()
        result = reader.call("memory_read", dict(query="云雀"))
        self.assertTrue(result["partial"])
        self.assertEqual(reader.transfer_notices, {"batch_mismatch"})
        self.assertFalse(result["hits"])

    def test_change_before_delivery(self):
        """功能名：交付前再次核对。适用条件：查询期间回执变动。子功能：拒绝在途结果并清缓存。不适用条件：追溯撤回。"""
        self.populate()
        reader = self.reader(indexed=True)
        page = reader._reader.page

        def interrupt(*args, **kwargs):
            """功能名：制造交付时差。适用条件：合成测试。子功能：结果返回前改回执。不适用条件：实际账户。"""
            result = page(*args, **kwargs)
            receipts.save(self.home, replace(self.row, state="pending"))
            return result

        with (
            patch.object(reader._reader, "page", side_effect=interrupt),
            self.assertRaisesRegex(Rejected, "stale_transfer"),
        ):
            reader.call("memory_read", dict(query="云雀"))
        self.assertFalse(reader.pages)
        self.assertEqual(reader.transfer_notices, {"receipt_changed"})
        self.assertFalse(reader.call("memory_read", dict(query="云雀"))["hits"])
        self.assertTrue(reader.call("memory_read", dict(query="晴空"))["hits"])

    def test_real_authority_and_store_errors_still_stop(self):
        """功能名：隔离范围有限。适用条件：缺权限或账本受损。子功能：普通读取也停止。不适用条件：默认可见。"""
        self.populate()
        reader = self.reader()
        self.receipt.write_bytes(b"{")
        path = self.folder / "journal.json"
        original = path.read_bytes()
        path.write_bytes(b"bad")
        with self.assertRaises((OSError, ValueError)):
            reader.call("memory_read", dict(query="晴空"))
        path.write_bytes(original)
        (self.home / access.TABLE).write_bytes(b"bad")
        with self.assertRaises((OSError, ValueError)):
            reader.call("memory_read", dict(query="晴空"))

    def test_unavailable_receipt_handles_and_bad_encoding(self):
        """功能名：回执不可读取。适用条件：操作系统或格式异常。子功能：固定通知不转发异常。不适用条件：业务重试。"""
        self.populate()
        reader = self.reader()
        for bad in (b"", b"\xff", b"[" * 1900 + b"]" * 1900, b"x" * 4097):
            self.receipt.write_bytes(bad)
            result = reader.call("memory_read", dict(query="晴空"))
            self.assertTrue(result["partial"])
            self.assertTrue(result["hits"])
        with patch.object(receipts, "read", side_effect=OSError("marker")):
            result = reader.call("memory_read", dict(query="云雀"))
            self.assertTrue(result["partial"])
            self.assertFalse(result["hits"])
            self.assertNotIn("marker", canonical(result))
