"""受管查询以可读原版为准。只使用合成账户和临时 SQLite 账本。"""

from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
import sqlite3
import unittest
from unittest.mock import patch

from test_managed_import import Trial
from test_managed_records import Account, table

from lingshu.adapters import (
    issued_access,
    managed_batches,
    record_store,
    record_terms,
    records,
)
from lingshu.adapters.record_index import maintain
from lingshu.kernel.ledger import loads
from lingshu.kernel.model import Rejected
from lingshu.record_channel import RecordChannel


class StrictRows(unittest.TestCase):
    def test_decoder(self):
        """功能名：复核共享解析器。适用条件：多个线程反复核对受管行。
        子功能：交错读取正确、嵌套重复、无效数值与坏尾部，比较文本与原始字节。
        不适用条件：并发写同一账本或信任未校验的版本。
        """

        def verify(i):
            """功能名：核对独立输入。适用条件：测试线程。
            子功能：交替测试错误与成功。不适用条件：测吞吐。
            """
            for invalid in ('{"x":{"a":0,"a":1}}', "[NaN]", "[] extra", "\ufeff{}"):
                with self.assertRaisesRegex(Rejected, "json"):
                    loads(invalid)
            sample = '{"轮次":' + str(i) + "}"
            self.assertEqual(loads(sample), {"轮次": i})
            self.assertEqual(loads(sample.encode("utf-16")), {"轮次": i})

        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(verify, range(100)))


class Indexed(Account):
    def setUp(self):
        """功能名：构造跨区查询。适用条件：独立签发的临时库。
        子功能：缩小最近区间以覆盖新旧分界，区分维护、阅读和审核身份。不适用条件：性能读数。
        """
        self.enterContext(patch.object(record_terms, "_GROUP", 1))
        super().setUp()
        self.enterContext(patch.object(records, "_RECENT", 2))
        self.policy = issued_access.issue(
            self.home, table(revision=2, maintainers=["a"]), expected=self.policy.stamp
        )
        self.admin, self.reader, self.judge = (self.bind(k) for k in "abd")

    def add_note(self, number, **kwargs):
        """功能名：写入有序样本。适用条件：同一合成作者。
        子功能：允许变更部件和范围并返回提交回执。不适用条件：设置核准状态。
        """
        return self.admin.submit(
            "add", **dict(self.add, token=f"item-{number}", **kwargs)
        )

    def test_literal(self):
        """功能名：核对原文字面匹配。适用条件：命中在较早版本区。
        子功能：包含引号、跨字段、表情、大小写扩展、长串和片段顺序反例。不适用条件：语义检索。
        """
        payload = '苹果𠮷🙂Straße + *" OR "tag\n' + "明" * 128
        item = self.add_note(1, title="园区", content=payload)
        self.add_note(2, content="甲乙丙 和 乙丙丁")
        self.add_note(3)
        self.add_note(4)
        cases = ["果", "苹果", "𠮷🙂", "区\n苹", "STRASSE", '*" OR "', "明" * 128]
        seen = []
        original = record_terms.match

        def traced(*args):
            """功能名：确认旧区实际进入索引。适用条件：本轮测试。
            子功能：只记走哪条路径。不适用条件：记录用户内容。
            """
            expression = original(*args)
            seen.append(bool(expression))
            return expression

        with patch.object(record_terms, "match", traced):
            for q in cases:
                with self.subTest(q=q):
                    hits = self.reader.search(q)["hits"]
                    self.assertEqual([row["id"] for row in hits], [item["id"]])
                    self.assertEqual(hits[0]["content"], payload)
            self.assertFalse(self.reader.search("甲乙丙丁")["hits"])
        with closing(sqlite3.connect(self.home / record_store.FILE)) as db:
            expected = record_terms.supported(db)
        self.assertEqual(seen, [expected] * (len(cases) + 1))

    def test_current_and_rights(self):
        """功能名：防止历史或越权候选成为依据。适用条件：复核后改写、撤回与撤权。
        子功能：对比自动和人工读取，检查旧头、限制范围和作废会话。不适用条件：上游身份核验。
        """
        channel = RecordChannel(self.home, "b", "home", "peer", "project:P")
        reviewed = self.judge.submit("verify", **self.review)
        self.add_note(2, scope="session:a")
        self.add_note(3, scope="session:a")
        hit = channel.call("memory_recall", {"query": "开门"})["hits"]
        self.assertEqual([row["version"] for row in hit], [reviewed["version"]])
        edit = self.admin.submit(
            "edit",
            token="new",
            title="云雀",
            content="周四关闭",
            **dict(self.item, expected=reviewed["version"]),
        )
        self.add_note(4, scope="session:a")
        self.add_note(5, scope="session:a")
        self.assertFalse(self.reader.search("开门")["hits"])
        self.assertFalse(channel.call("memory_recall", {"query": "关闭"})["hits"])
        self.assertEqual(self.reader.search("关闭")["hits"][0]["use"], "reference_only")
        self.admin.submit(
            "withdraw", token="bye", **dict(self.item, expected=edit["version"])
        )
        self.assertFalse(self.reader.search("关闭")["hits"])
        issued_access.issue(self.home, table(revision=3), expected=self.policy.stamp)
        with self.assertRaisesRegex(Rejected, "stale_access"):
            self.reader.search("开门")

    def test_fallback_and_maintenance(self):
        """功能名：旧写入不能留下静默漏检。适用条件：新旧客户端轮换。
        子功能：模拟一次无目录写入、两次新写，核对回退、维护授权、重建、同版结果和幂等性。
        不适用条件：直接重写真实账户。
        """
        with patch.object(record_terms, "supported", return_value=False):
            old = self.add_note(1, content="回退路径")
        self.add_note(2)
        self.add_note(3)
        before = self.reader.search("回退")
        self.assertEqual([r["id"] for r in before["hits"]], [old["id"]])
        with closing(sqlite3.connect(self.home / record_store.FILE)) as db:
            enabled = record_terms.supported(db)
        self.assertEqual(
            maintain(self.admin)["terms_before"], "stale" if enabled else "unavailable"
        )
        with self.assertRaisesRegex(Rejected, "maintenance"):
            maintain(self.reader, rebuild=True)
        maintain(self.admin, rebuild=True)
        self.assertEqual(maintain(self.admin)["status"], "OK")
        self.assertEqual(self.reader.search("回退"), before)
        self.assertTrue(self.add_note(1, content="回退路径")["duplicate"])
        with patch.object(record_terms, "supported", return_value=False):
            self.assertEqual(self.reader.search("回退"), before)

    def test_missing_index(self):
        """功能名：复现未升级目录。适用条件：只有主表和原状态列。
        子功能：读取不建表，授权维护才补建并保持快照。不适用条件：替换已有原件。
        """
        with closing(sqlite3.connect(self.home / record_store.FILE)) as db:
            if not record_terms.supported(db):
                self.skipTest("SQLite without trigram")
            db.execute("DROP TABLE record_terms_v1")
        self.add_note(2)
        self.add_note(3)
        before = self.reader.search("云雀")
        self.assertEqual(len(before["hits"]), 3)
        self.assertEqual(maintain(self.admin)["terms_before"], "missing")
        maintain(self.admin, rebuild=True)
        self.assertEqual(maintain(self.admin)["terms_before"], "ready")
        self.assertEqual(self.reader.search("云雀"), before)

    def test_narrow_filter(self):
        """功能名：复验只筛部件或范围的旧记录。适用条件：联系人只出现在早期。
        子功能：对照全扫和倒排的空词浏览、空范围、带词查询和核验状态。
        不适用条件：用索引命中替代原部件和原权限。
        """
        contact = self.add_note(1, part="contacts")
        self.judge.submit(
            "verify", **dict(self.review, id=contact["id"], expected=contact["version"])
        )
        for i in range(2, 8):
            self.add_note(i, part="diary")
        for filters in (
            dict(part="contacts"),
            dict(part="contacts", query="云雀"),
            dict(part="contacts", verification="verified"),
            dict(scope="session:b"),
        ):
            with self.subTest(filters=filters):
                page = self.reader.search(**filters)
                self.assertEqual(
                    [r["id"] for r in page["hits"]],
                    [] if "scope" in filters else [contact["id"]],
                )
                with patch.object(record_terms, "supported", return_value=False):
                    self.assertEqual(self.reader.search(**filters), page)

    def test_gap_in_index(self):
        """功能名：查出候选目录中间的缺行。适用条件：末端仍在，原件完整。
        子功能：检查不能只核对最大序号，重建后所有原有查询结果恢复。不适用条件：防止本机程序改写整库。
        """
        for i in range(1, 5):
            self.add_note(i)
        page = self.reader.search("云雀")
        with closing(sqlite3.connect(self.home / record_store.FILE)) as db, db:
            if not record_terms.supported(db):
                self.skipTest("SQLite without trigram")
            db.execute(
                "INSERT INTO record_terms_v1(record_terms_v1) VALUES('delete-all')"
            )
            db.execute(
                "INSERT INTO record_terms_v1(rowid,terms) VALUES(1,'abc'),(5,'def')"
            )
        report = maintain(self.admin)
        self.assertEqual(report["status"], "REBUILD_REQUIRED")
        self.assertEqual(report["terms_before"], "stale")
        maintain(self.admin, rebuild=True)
        self.assertEqual(maintain(self.admin)["status"], "OK")
        self.assertEqual(self.reader.search("云雀"), page)

    def test_atomic(self):
        """功能名：核对索引与账本一起回滚。适用条件：追加或重建中断。
        子功能：故障后比对末端、回执、权限和候选。不适用条件：断电恢复。
        """
        original = self.reader.snapshot()
        with patch.object(
            record_terms, "extend", side_effect=sqlite3.DatabaseError("stop")
        ):
            with self.assertRaisesRegex(Rejected, "store_unavailable"):
                self.add_note(9)
        self.assertEqual(self.reader.snapshot(), original)
        self.assertFalse(self.add_note(9)["duplicate"])
        self.add_note(10)
        before = self.reader.search("云雀")
        with patch.object(record_terms, "coverage", side_effect=["ready", "stale"]):
            with closing(sqlite3.connect(self.home / record_store.FILE)) as db:
                if record_terms.supported(db):
                    with self.assertRaisesRegex(Rejected, "integrity"):
                        maintain(self.admin, rebuild=True)
        self.assertEqual(self.reader.search("云雀"), before)

    def test_resume(self):
        """功能名：续页只复用同一快照和筛选的行号。适用条件：多页并发查阅。
        子功能：核对最近区与索引分界、跨筛选、失效快照和检查次数。不适用条件：跨连接借游标。
        """
        ids = [self.r["id"]]
        for i in range(1, 10):
            ids.append(self.add_note(i, part="diary" if i % 2 else "library")["id"])
        opts = dict(query="云雀", limit=2)
        first = self.reader.search(**opts)
        self.assertEqual([x["id"] for x in first["hits"]], ids[::-1][:2])
        with patch.object(records, "checked", wraps=records.checked) as spy:
            page = self.reader.search(**opts, snapshot=first["snapshot"], offset=2)
            self.assertEqual(spy.call_count, 3)
        self.assertEqual([x["id"] for x in page["hits"]], ids[::-1][2:4])
        for filters in (
            {"part": "diary"},
            {"scope": "project:P"},
            {"verification": "verified"},
            {"query": "开门"},
        ):
            args = dict(opts, **filters, offset=2, snapshot=first["snapshot"])
            self.assertEqual(self.reader.search(**args), self.bind("b").search(**args))
        self.add_note(11)
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.reader.search(**opts, offset=2, snapshot=first["snapshot"])


class Groups(Account):
    def test_partial_group(self):
        """功能名：核对未编目尾段。适用条件：编目跨过整组边界，且最新一组尚未写满。
        子功能：逐笔核对可见性，比较有无倒排的所有页，检测权限变化后旧页失效。
        不适用条件：用缩小的测试阈值推断生产吞吐。
        """
        self.enterContext(patch.object(record_terms, "_GROUP", 4))
        self.enterContext(patch.object(records, "_RECENT", 5))
        ids = [self.r["id"]]
        for i in range(2, 12):
            receipt = self.a.submit("add", **dict(self.add, token=f"row-{i}"))
            ids.append(receipt["id"])
            result = self.b.search("云雀")
            self.assertEqual([r["id"] for r in result["hits"]], ids[::-1])
        with closing(sqlite3.connect(self.home / record_store.FILE)) as db:
            if record_terms.supported(db):
                self.assertEqual(record_terms.coverage(db), "ready")
                self.assertEqual(
                    db.execute("SELECT max(rowid) FROM record_terms_v1").fetchone()[0],
                    8,
                )
        for offset in range(0, len(ids), 3):
            opts = dict(
                query="云雀", limit=3, offset=offset, snapshot=result["snapshot"]
            )
            page = self.b.search(**opts)
            with patch.object(record_terms, "supported", return_value=False):
                self.assertEqual(page, self.bind("b").search(**opts))
        issued_access.issue(self.home, table(revision=2), expected=self.policy.stamp)
        with self.assertRaisesRegex(Rejected, "stale_access"):
            self.b.search("云雀", limit=3, offset=3, snapshot=result["snapshot"])

    def test_eviction(self):
        """功能名：核对分页位置丢弃。适用条件：同一读者频繁切换筛选。
        子功能：验证不同页长仍指向同一顺序，淘汰后重读结果相同。不适用条件：跨授权版接续。
        """
        self.enterContext(patch.object(records, "_POSITIONS", 2))
        for i in range(6):
            self.a.submit("add", **dict(self.add, token=f"example-{i}"))
        first = self.b.search("云雀", limit=2)
        opts = dict(query="云雀", limit=3, offset=2, snapshot=first["snapshot"])
        expected = self.bind("b").search(**opts)
        self.assertEqual(self.b.search(**opts), expected)
        self.b.search("开门", limit=1)
        self.b.search(limit=1)
        self.assertEqual(len(self.b._positions), 2)
        self.assertEqual(self.b.search(**opts), expected)


class Imported(Trial):
    def test_publish_and_rollback(self):
        """功能名：核对暂存和回退可见性。适用条件：同一单分批迁入。
        子功能：即使有派生词项，也只交付已发布原件，回退后拒绝旧分页。不适用条件：真实迁移。
        """
        self.enterContext(patch.object(records, "_RECENT", 1))
        self.enterContext(patch.object(record_terms, "_GROUP", 1))
        for ref in ("one", "two", "three", "four"):
            self.node(ref)
        plan, _ = self.plan(batch_size=2)
        plan.execute("apply", stop_after=1)
        self.assertFalse(self.peer.search("展览")["hits"])
        plan.execute("apply")
        page = self.peer.search("展览", limit=2)
        self.assertTrue(page["truncated"])
        self.assertEqual(len(self.peer.search("展览")["hits"]), 4)
        managed_batches.rollback(self.account, plan.ticket)
        self.assertFalse(self.peer.search("展览")["hits"])
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.peer.search("展览", offset=2, snapshot=page["snapshot"])
