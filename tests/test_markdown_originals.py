"""独立原文、受管读取顺序与失败后的可见范围。仅使用临时合成库。"""

from contextlib import closing
from hashlib import sha256
import json
import os
import sqlite3
import unittest
from unittest.mock import patch

from test_managed_import import Trial
from test_managed_records import Account, table
from lingshu.adapters import issued_access, managed_batches, originals, record_store
from lingshu.adapters.record_index import maintain
from lingshu.kernel.model import Rejected
from lingshu.record_channel import RecordChannel


def docs(home):
    """功能名：独立枚举实物。
    适用条件：合成账户。
    子功能：实际取回字节，不询问业务层。
    不适用条件：按目录判断授权。
    """
    return {p: p.read_bytes() for p in (home / "originals").rglob("*.md")}


class ManagedFiles(Account):
    def test_revision_bytes_and_authority(self):
        """功能名：核验原文、修订和资格。
        适用条件：日常写入后复核、修订和撤回。
        子功能：独立解析指针及实际字节，重试不增件，历史不冒充当前。
        不适用条件：实人授权。
        """
        rid = self.r["id"]
        first = docs(self.home)
        self.assertEqual(len(first), 1)
        path, raw = next(iter(first.items()))
        self.assertEqual(path.parent.parent.name, "library")
        self.assertEqual(path.name, sha256(raw).hexdigest() + ".md")
        self.assertIn(("# 云雀\n\n" + self.add["content"]).encode(), raw)
        self.assertNotIn(str(self.home).encode(), raw)
        channel = RecordChannel(self.home, "b", "home", "peer", "project:P")
        ask = dict(query="云雀")
        self.assertFalse(channel.call("memory_recall", ask)["hits"])
        accepted = self.d.submit("verify", **self.review)
        self.assertEqual(
            channel.call("memory_recall", ask)["hits"][0]["version"],
            accepted["version"],
        )
        reopened = self.d.submit(
            "reopen",
            **dict(
                self.item, token="undo", basis="重新核对", expected=accepted["version"]
            ),
        )
        self.assertEqual(first, docs(self.home))
        body = "  保留开头空格\r\n---\n# 新内容\r\n🙂 Straße ß 一二\n\n"
        edit = dict(
            self.item,
            token="edit",
            expected=reopened["version"],
            title="订正",
            content=body,
        )
        latest = self.c.submit("edit", **edit)
        self.assertTrue(self.c.submit("edit", **edit)["duplicate"])
        self.assertEqual(len(docs(self.home)), 2)
        self.assertEqual(path.read_bytes(), raw)
        with closing(sqlite3.connect(self.home / record_store.FILE)) as db:
            entries = [
                json.loads(x[0])
                for x in db.execute("SELECT entry FROM revisions ORDER BY seq")
            ]
            self.assertIsNone(db.execute("SELECT original FROM records").fetchone()[0])
        pointers = [entry["content"] for entry in entries]
        self.assertEqual(pointers[:3], [pointers[0]] * 3)
        self.assertNotEqual(pointers[0], pointers[3])
        self.assertNotIn(body, str(entries))
        self.assertIsInstance(pointers[3], dict)
        doc = next(p for p in docs(self.home) if p.stem == pointers[-1]["md"])
        self.assertEqual(doc.read_bytes()[pointers[-1]["start"] :], body.encode())
        self.assertEqual(self.b.get(rid)["content"], body)
        self.assertFalse(channel.call("memory_recall", dict(query="订正"))["hits"])
        then = self.b.get(rid, version=accepted["version"])
        self.assertEqual(
            (then["content"], then["use"], then["current"]),
            ("明天开门", "reference_only", False),
        )
        self.a.submit(
            "withdraw", **dict(self.item, token="retire", expected=latest["version"])
        )
        self.assertEqual(len(docs(self.home)), 2)
        with patch.object(originals, "read", side_effect=AssertionError):
            self.assertFalse(self.b.search()["hits"])
            with self.assertRaises(Rejected):
                self.b.get(rid, version=accepted["version"])

    def test_mismatched_or_missing_original(self):
        """功能名：阻断等长改动与缺件。
        适用条件：索引和审批依旧存在。
        子功能：显式查证、主动调阅、核验与重建同时受检，原样恢复才解锁。
        不适用条件：由索引推回原文。
        """
        self.d.submit("verify", **self.review)
        issued_access.issue(
            self.home, table(revision=2, maintainers=["a"]), expected=self.policy.stamp
        )
        account = self.bind("a")
        channel = RecordChannel(self.home, "b", "home", "peer", "project:P")
        path, raw = next(iter(docs(self.home).items()))
        saved = path.stat()
        bad = raw.replace("开门".encode(), "关门".encode())
        self.assertNotEqual(raw, bad)
        self.assertEqual(len(raw), len(bad))
        for replacement in (
            bad,
            raw.replace(b"lingshu: 1", b"lingshu: 2"),
            raw[:-1],
            None,
        ):
            if replacement is None:
                path.rename(path.with_suffix(".hold"))
            else:
                path.write_bytes(replacement)
                os.utime(path, ns=(saved.st_atime_ns, saved.st_mtime_ns))
            for method in (
                lambda: account.get(self.r["id"]),
                lambda: account.history(self.r["id"]),
                lambda: account.search("开门"),
                lambda: channel.call("memory_recall", dict(query="云雀")),
                lambda: maintain(account),
                lambda: maintain(account, rebuild=True),
            ):
                with self.assertRaises(Rejected):
                    method()
            if replacement is None:
                path.with_suffix(".hold").rename(path)
            path.write_bytes(raw)
            self.assertEqual(account.get(self.r["id"])["content"], "明天开门")

    def test_binding_before_io(self):
        """功能名：在读取原件之前应用范围上限。
        适用条件：同一账户有多个可读范围。
        子功能：连接范围、另一会话、撤权和编辑逐一拒绝。
        不适用条件：防止操作系统账户直接打开文件。
        """
        target = self.a.submit(
            "add",
            **dict(self.add, scope="session:a", token="private", content="仅在本会话"),
        )
        link = RecordChannel(
            self.home, "a", "home", "owner", "project:P", writable=True
        )
        self.assertEqual(self.a.get(target["id"])["content"], "仅在本会话")
        from lingshu.studio.managed import ManagedStudio

        studio = ManagedStudio(self.d, review_scope="project:P")
        with patch.object(originals, "read", side_effect=AssertionError):
            self.assertFalse(link.call("memory_read", dict(query="本会话"))["hits"])
            self.assertFalse(self.e.search("本会话")["hits"])
            for operation in ("get", "history", "original"):
                with self.assertRaisesRegex(Rejected, "unavailable"):
                    studio._invoke(
                        operation, dict(id=target["id"], snapshot=self.d.snapshot())
                    )
            for method in (
                lambda: link.call("memory_get", dict(id=target["id"])),
                lambda: link.call("memory_history", dict(id=target["id"])),
                lambda: link.call(
                    "memory_edit",
                    dict(
                        id=target["id"],
                        token="wrong",
                        expected=target["version"],
                        title="错",
                        content="改",
                    ),
                ),
                lambda: self.e.get(target["id"]),
                lambda: self.e.history(target["id"]),
            ):
                with self.assertRaisesRegex(Rejected, "unavailable"):
                    method()
            issued_access.issue(
                self.home,
                table(revision=2, withdrawn={"project:P": [self.r["id"]]}),
                expected=self.policy.stamp,
            )
            with self.assertRaises(Rejected):
                link.call("memory_get", dict(id=self.r["id"]))
            with self.assertRaisesRegex(Rejected, "unavailable"):
                self.bind("b").get(self.r["id"])

    def test_file_or_transaction_failure(self):
        """功能名：核对两种提交中止。
        适用条件：文件发布失败，或文件发布后数据库事务失败。
        子功能：中止不产生可用结果、版本或回执，重试只交付一次。
        不适用条件：确认断电持久性。
        """
        data = dict(self.add, token="interrupted", content="禁止拾取")
        stamp = self.a.snapshot()
        with patch.object(originals, "_publish", side_effect=OSError):
            with self.assertRaises((OSError, Rejected)):
                self.a.submit("add", **data)
        with patch.object(
            record_store, "load_policy", side_effect=[self.policy, Rejected("changed")]
        ):
            with self.assertRaisesRegex(Rejected, "changed"):
                self.a.submit("add", **data)
        self.assertEqual(len(docs(self.home)), 1)
        with patch.object(originals, "_publish", return_value=None):
            with self.assertRaisesRegex(Rejected, "original_unavailable"):
                self.a.submit("add", **data)
        self.assertEqual(self.a.snapshot(), stamp)
        self.assertFalse(self.b.search("禁止拾取")["hits"])
        self.assertFalse(self.a.submit("add", **data)["duplicate"])
        self.assertEqual(len(self.b.search("禁止拾取")["hits"]), 1)

    def test_reused_directory_changes(self):
        """功能名：复用目录也必须核对本次身份。
        适用条件：同一调用重复读取且在交付前替换目录。
        子功能：原位换入同名同内容文件，复核仍拒绝。
        不适用条件：检测能复原原目录对象的同机程序。
        """
        path, raw = next(iter(docs(self.home).items()))
        tree = originals.ReadTree(self.home)
        for _ in range(2):
            self.assertEqual(originals.read(tree, "library", path.stem), raw)
        folder = path.parent
        folder.rename(folder.with_name("earlier"))
        folder.mkdir(mode=0o700)
        path.write_bytes(raw)
        path.chmod(0o600)
        with self.assertRaisesRegex(Rejected, "integrity"):
            tree.finish()

    def test_no_link_or_unknown_name(self):
        """功能名：检查路径和文件对象。
        适用条件：本机普通目录。
        子功能：拒绝自选路径、额外硬链接和异常文件名。
        不适用条件：替代宿主文件访问控制。
        """
        path = next(iter(docs(self.home)))
        for bucket, key in (
            ("..", path.stem),
            ("library", "." * 64),
            ("legacy", "a" * 65),
            ("diary", None),
        ):
            with self.assertRaises(Rejected):
                originals.location(bucket, key)
        os.link(path, self.home / "second.md")
        with self.assertRaises(Rejected):
            self.a.get(self.r["id"])

    @unittest.skipUnless(os.name == "posix", "POSIX 硬链接发布")
    def test_publish_residual_heals_on_retry(self):
        """功能名：发布中断残留可由重试清理。
        适用条件：POSIX 上 link 后、unlink 前中断，目标与临时名同 inode。
        子功能：残留期间读取仍拒绝；同内容重试只删自有临时名并复读成功；
        另有目录外硬链接时重试仍拒绝，不因清理残留而放行。
        不适用条件：替外部链接或内容损坏的目标恢复资格。
        """
        path, raw = next(iter(docs(self.home).items()))
        residual = path.parent / ("." + "0" * 32 + ".tmp")
        os.link(path, residual)
        self.assertEqual(path.stat().st_nlink, 2)
        with self.assertRaises(Rejected):
            self.a.get(self.r["id"])
        pending = originals.Pending(self.home)
        self.assertEqual(pending.add("library", raw), path.stem)
        pending.flush()
        self.assertFalse(residual.exists())
        self.assertEqual(path.stat().st_nlink, 1)
        self.assertEqual(self.a.get(self.r["id"])["content"], self.add["content"])
        outside = self.home / "second.md"
        os.link(path, outside)
        os.link(path, residual)
        pending = originals.Pending(self.home)
        pending.add("library", raw)
        with self.assertRaises(Rejected):
            pending.flush()
        self.assertFalse(residual.exists())
        with self.assertRaises(Rejected):
            self.a.get(self.r["id"])
        outside.unlink()
        self.assertEqual(self.a.get(self.r["id"])["content"], self.add["content"])

    @unittest.skipUnless(os.name == "posix", "POSIX 文件模式与链接")
    def test_private_files_and_ancestors(self):
        """功能名：逐级限制目录和文件权限。
        适用条件：非共享 POSIX 目录。
        子功能：检验实际模式、软链接绕行和组读。
        不适用条件：推断 Windows 权限。
        """
        path = next(iter(docs(self.home)))
        for item in (path, path.parent, path.parent.parent, self.home / "originals"):
            mode = item.stat().st_mode & 0o777
            self.assertEqual(mode & 0o077, 0)
            item.chmod(mode | 0o040)
            with self.assertRaises(Rejected):
                self.a.get(self.r["id"])
            item.chmod(mode)
            moved = item.with_name("moved")
            item.rename(moved)
            try:
                item.symlink_to(moved)
                with self.assertRaises(Rejected):
                    self.a.get(self.r["id"])
            finally:
                item.unlink()
                moved.rename(item)

    @unittest.skipUnless(os.name == "posix", "POSIX 文件模式")
    def test_managed_database_must_stay_private(self):
        """功能名：受管数据库权限与个人库同等强制。
        适用条件：POSIX 上主文件或伴随文件被放宽到组可读。
        子功能：放宽后读取与检索拒绝，恢复独占后照常交付。
        不适用条件：推断 Windows 权限，或替所有者不同的文件放行。
        """
        database = self.home / record_store.FILE
        self.assertEqual(database.stat().st_mode & 0o077, 0)
        for suffix in ("", "-journal", "-shm", "-wal"):
            target = self.home / (record_store.FILE + suffix)
            created = not target.exists()
            if created:
                target.touch(mode=0o600)
            target.chmod(0o640)
            try:
                with self.assertRaises(Rejected):
                    self.a.get(self.r["id"])
                with self.assertRaises(Rejected):
                    self.b.search(self.add["content"])
            finally:
                if created:
                    target.unlink()
                else:
                    target.chmod(0o600)
        self.assertEqual(self.a.get(self.r["id"])["content"], self.add["content"])


class LegacyFiles(Trial):
    def test_original_exact_even_after_edit(self):
        """功能名：逐字检查迁入原件。
        适用条件：旧件有头部、混合换行和未知字段。
        子功能：复核、编辑与历史读取仍以原始字节为据，撤回禁止读取。
        不适用条件：还原密级授权。
        """
        self.node("prior")
        plan, _ = self.plan()
        plan.execute("apply")
        rid, original = next(iter(self.originals.items()))
        path = next(iter(docs(self.home)))
        self.assertEqual(path.parent.parent.name, "legacy")
        self.assertEqual(path.read_bytes(), original)
        with closing(sqlite3.connect(self.home / record_store.FILE)) as db:
            self.assertIsNone(db.execute("SELECT original FROM records").fetchone()[0])
        with patch.object(originals, "read", side_effect=AssertionError):
            with self.assertRaises(Rejected):
                self.foreign.original(rid)
        item = self.peer.get(rid)
        self.assertEqual(item["use"], "reference_only")
        info = dict(scope="project:P", id=rid)
        rev = self.judge.submit(
            "verify",
            token="v",
            expected=item["version"],
            basis="核对通知",
            evidence="notice",
            **info,
        )
        edit = self.account.submit(
            "edit",
            token="e",
            expected=rev["version"],
            title="变更",
            content="有修改",
            **info,
        )
        self.assertEqual(len(docs(self.home)), 2)
        self.assertEqual(self.peer.original(rid)["raw"], original)
        self.assertEqual(
            self.peer.get(rid, version=item["version"]), dict(item, current=False)
        )
        self.account.submit("withdraw", token="w", expected=edit["version"], **info)
        with self.assertRaises(Rejected):
            self.peer.original(rid)

    def test_archive_rollback_ignores_even_remaining_files(self):
        """功能名：验收撤销迁入。
        适用条件：无后续业务写入。
        子功能：保留原件后对普通通道不可见。
        不适用条件：物理擦除。
        """
        self.node("held")
        plan, _ = self.plan()
        plan.execute("apply")
        rid = next(iter(self.originals))
        managed_batches.rollback(self.account, plan.ticket)
        self.assertEqual(len(docs(self.home)), 1)
        with patch.object(originals, "read", side_effect=AssertionError):
            self.assertFalse(self.account.search()["hits"])
            with self.assertRaises(Rejected):
                self.peer.get(rid)
