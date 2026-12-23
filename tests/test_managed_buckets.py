"""受管分桶只负责定位。用可辨认的合成版本检查权限和实际磁盘开销。"""

import os
import sqlite3
from pathlib import Path
from contextlib import closing
from datetime import datetime
from unittest.mock import patch

from test_managed_records import Account, table

from lingshu.adapters import (
    issued_access,
    originals,
    record_buckets,
    record_store,
    records,
)
from lingshu.adapters.record_index import maintain
from lingshu.kernel.model import Rejected
from lingshu.record_channel import RecordChannel

DAY = "2024-02-29"
FILTERS = dict(purpose="验收", since=DAY, through=DAY, date_by="occurred")


class ManagedRoutes(Account):
    def setUp(self):
        """功能名：准备带明确时间和用途的合成版本。
        适用条件：临时账户和单独审阅者。
        子功能：保留一条旧式未填条件的记录，再写一条跨日记录。
        不适用条件：真实授权。
        """
        super().setUp()
        self.data = dict(self.add, token="tagged", purpose="验收", occurred_on=DAY)
        with patch.object(records, "datetime") as clock:
            clock.now.return_value = datetime.fromisoformat("2025-06-02T23:59:59+00:00")
            self.tag = self.a.submit("add", **self.data)
        self.target = dict(
            id=self.tag["id"], expected=self.tag["version"], scope=self.add["scope"]
        )

    def test_days_inheritance_and_versioning(self):
        """功能名：核对发生日与记录日、继承与清除。
        适用条件：旧版未填字段，新版明确填写。
        子功能：检查幂等、跨日核准和重新订正，回看前版不使用新标签。
        不适用条件：用记录时间猜测发生日。
        """
        self.assertTrue(self.a.submit("add", **self.data)["duplicate"])
        with self.assertRaisesRegex(Rejected, "token_conflict"):
            self.a.submit("add", **dict(self.data, purpose="复核"))
        self.assertFalse(self.b.search(since=DAY, through=DAY)["hits"])
        out = self.b.search(since="2025-06-02", through="2025-06-02", purpose="验收")
        self.assertEqual(out["hits"][0]["version"], self.tag["version"])
        self.assertEqual(self.b.search(**FILTERS)["hits"][0]["use"], "reference_only")
        self.assertFalse(self.b.search(verification="verified", **FILTERS)["hits"])
        with patch.object(records, "datetime") as clock:
            clock.now.return_value = datetime.fromisoformat("2025-06-03T00:00:00+00:00")
            review = self.d.submit("verify", **dict(self.review, **self.target))
        self.assertFalse(self.b.search(through="2025-06-02", purpose="验收")["hits"])
        hit = self.b.search(verification="verified", **FILTERS)["hits"][0]
        self.assertEqual((hit["use"], hit["version"]), ("reviewed", review["version"]))
        updated = self.a.submit(
            "edit",
            **dict(
                self.target,
                token="new",
                expected=review["version"],
                title="新约定",
                content="等待确认",
                purpose=None,
            ),
        )
        self.assertFalse(self.b.search(**FILTERS)["hits"])
        current = self.b.get(updated["id"])
        self.assertNotIn("purpose", current)
        self.assertEqual(current["occurred_on"], DAY)
        self.assertEqual(current["use"], "reference_only")
        self.assertEqual(
            self.b.get(updated["id"], version=review["version"])["purpose"], "验收"
        )
        self.assertEqual(len(self.b.search(date_by="occurred", through=DAY)["hits"]), 1)

    def test_syntax_before_selection(self):
        """功能名：阻断非法条件。
        适用条件：调用方可能混淆查询标签和授权。
        子功能：拒绝非法日期、空白用途、反向区间、伪造主体和复核时改写标签。
        不适用条件：凭拒绝推断原件存在。
        """
        for fields in (
            {"since": "2024-02-30"},
            {"since": "2024-2-1"},
            {"through": True},
            {"since": "2025-01-01", "through": DAY},
            {"purpose": " "},
            {"purpose": "词" * 65},
            {"date_by": "local"},
        ):
            with self.subTest(fields=fields), self.assertRaises(Rejected):
                self.b.search(**fields)
        for fields in (
            {"occurred_on": "2023-02-29"},
            {"purpose": None},
            {"subject": "peer"},
        ):
            with self.assertRaises(Rejected):
                self.a.submit("add", **dict(self.data, **fields))
        with self.assertRaises(Rejected):
            self.d.submit("verify", **self.review, purpose="验收")

    def test_recent_is_scoped_and_deep_pages_remain_valid(self):
        """功能名：其他会话的写入不会挤掉本会话的近期候选。
        适用条件：范围内只有两件，库内另有较新的八件。
        子功能：热段可独立找全旧范围，深页可复用，跨会话写入后复用前必须重新定位。
        不适用条件：跨读者共享热页。
        """
        for i in range(8):
            self.a.submit(
                "add", **dict(self.data, token=f"other{i}", scope="session:a")
            )
        with (
            patch.object(records, "_RECENT", 2),
            patch.object(records.record_terms, "match", side_effect=AssertionError),
        ):
            first = self.b.search("云雀", scope="project:P")
            self.assertEqual(
                [h["id"] for h in first["hits"]], [self.tag["id"], self.r["id"]]
            )
        opts = dict(query="云雀", offset=5, limit=2, snapshot=self.a.snapshot())
        page = self.a.search(**opts)
        self.assertEqual(len(page["hits"]), 2)
        self.a._positions.clear()
        with patch.object(records, "_partition", side_effect=AssertionError):
            self.assertEqual(page, self.a.search(**opts))
        self.a.submit("add", **dict(self.data, token="later"))
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.a.search(**opts)

    def test_hot_page_io_and_revocation(self):
        """功能名：重查热地址时先核对权限。
        适用条件：可见记录、多余候选、另一主体或撤销的授权。
        子功能：多查一行只检查投影，权限变化时原件读取保持为零。
        不适用条件：真实用户长期负载。
        """
        for i in range(7):
            self.a.submit("add", **dict(self.data, token=f"heat{i}"))
        with patch.object(
            originals, "_read_bytes", wraps=originals._read_bytes
        ) as read:
            first = self.b.search("云雀", limit=3, **FILTERS)
            self.assertTrue(first["truncated"])
            self.assertEqual(read.call_count, 3)
            with patch.object(records, "_partition", side_effect=AssertionError):
                self.assertEqual(self.b.search("云雀", limit=3, **FILTERS), first)
            self.assertEqual(read.call_count, 6)
            self.assertFalse(self.e.search("云雀", **FILTERS)["hits"])
            self.assertFalse(
                self.b.search("云雀", verification="verified", **FILTERS)["hits"]
            )
            self.assertFalse(self.b.search("云雀", purpose="验")["hits"])
            with self.assertRaisesRegex(Rejected, "access"):
                self.b.search(scope="self:owner", **FILTERS)
            self.assertEqual(read.call_count, 6)
            issued_access.issue(
                self.home, table(revision=2), expected=self.policy.stamp
            )
            with self.assertRaisesRegex(Rejected, "stale_access"):
                self.b.search("云雀", limit=3, **FILTERS)
            self.assertEqual(read.call_count, 6)

    def test_hot_page_verifies_reviewed_original(self):
        """功能名：热页仍需逐字核对受管原件。
        适用条件：已核准内容同时进入显式和自动调阅。
        子功能：把原件等长改写并还原修改时间，核对两种入口都停止交付。
        不适用条件：真实资料库。
        """
        self.d.submit("verify", **dict(self.review, **self.target))
        channel = RecordChannel(self.home, "b", "home", "peer", "project:P")
        with patch.object(
            originals, "_read_bytes", wraps=originals._read_bytes
        ) as read:
            self.assertEqual(self.b.search(**FILTERS)["hits"][0]["use"], "reviewed")
            payload = dict(query="云雀", **FILTERS)
            self.assertEqual(
                channel.call("memory_recall", payload)["hits"][0]["id"], self.tag["id"]
            )
            self.assertEqual(read.call_count, 2)
            leaf = Path(read.call_args.args[0])
        stamp = leaf.stat()
        data = leaf.read_bytes()
        leaf.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
        os.utime(leaf, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        with self.assertRaisesRegex(Rejected, "integrity"):
            self.b.search(**FILTERS)
        with self.assertRaises(Rejected):
            channel.call("memory_recall", payload)

    def test_frozen_audience_and_claimed_identity(self):
        """功能名：身份桶不能扩大最初授权。
        适用条件：项目成员暂时离开后重新取得读权。
        子功能：旧件仍不可读，读者名单按每个版本的初始上限核对。
        不适用条件：以用途替代登录身份。
        """
        with self.assertRaisesRegex(Rejected, "audience"):
            issued_access.issue(
                self.home,
                table(revision=2, projects={"P": list("abcde")}),
                expected=self.policy.stamp,
            )
        policy = issued_access.issue(
            self.home,
            table(revision=2, projects={"P": list("acd")}),
            expected=self.policy.stamp,
        )
        self.bind("a").submit("add", **dict(self.data, token="during", purpose="临时"))
        issued_access.issue(self.home, table(revision=3), expected=policy.stamp)
        second = self.bind("b")
        with patch.object(
            originals, "_read_bytes", wraps=originals._read_bytes
        ) as read:
            self.assertFalse(second.search(scope="project:P", purpose="临时")["hits"])
            self.assertEqual(read.call_count, 0)
        fresh = self.bind("a").submit(
            "add", **dict(self.data, token="after", purpose="临时")
        )
        self.assertEqual(
            [h["id"] for h in second.search(purpose="临时")["hits"]], [fresh["id"]]
        )

    def test_projection_drift_and_rebuild(self):
        """功能名：分桶损坏只影响优化，不能改变读权与结果。
        适用条件：已出现同一投影被误改、索引缺失或旧客户端追加。
        子功能：确认走回退，不读非命中原文，整库修复前后核对不变的版号和回执。
        不适用条件：声称防御可重写整个资料库的程序。
        """
        before = self.b.search(**FILTERS)
        with closing(sqlite3.connect(self.home / record_store.FILE)) as db:
            db.execute(
                "UPDATE revisions SET route_scope='session:e',route_purpose='假' WHERE version=?",
                (self.tag["version"],),
            )
            self.assertFalse(record_buckets.ready(db))
            db.commit()
        self.assertEqual(self.bind("b").search(**FILTERS), before)
        self.assertFalse(self.e.search(purpose="假")["hits"])
        issued_access.issue(
            self.home, table(revision=2, maintainers=["a"]), expected=self.policy.stamp
        )
        admin = self.bind("a")
        self.assertEqual(maintain(admin)["buckets_before"], "stale")
        maintain(admin, rebuild=True)
        self.assertEqual(maintain(admin)["buckets_before"], "ready")
        self.assertTrue(admin.submit("add", **self.data)["duplicate"])
        self.assertEqual(self.bind("b").search(**FILTERS)["hits"], before["hits"])
        with closing(sqlite3.connect(self.home / record_store.FILE)) as db:
            db.execute("DROP INDEX route_by_event")
        self.assertEqual(self.bind("b").search(**FILTERS)["hits"], before["hits"])
        maintain(admin, rebuild=True)
        self.assertEqual(maintain(admin)["status"], "OK")
        with closing(sqlite3.connect(self.home / record_store.FILE)) as db:
            db.execute("DROP TRIGGER route_changed")
            db.execute("UPDATE revisions SET route_event='2000-12-03'")
            db.commit()
        self.assertEqual(self.bind("b").search(**FILTERS)["hits"], before["hits"])
        self.assertGreater(maintain(admin, rebuild=True)["stale_buckets"], 0)
        self.assertEqual(maintain(admin)["status"], "OK")

    def test_route_definition_and_witness(self):
        """功能名：分开检查同名替换与错值。适用条件：受管合成分桶。
        子功能：换回原触发器仍能定位不一致，读路径回退，维护重建后恢复。
        不适用条件：抵抗整库重写。
        """
        before = self.bind("b").search(**FILTERS)["hits"]
        with closing(sqlite3.connect(self.home / record_store.FILE)) as db:
            original = db.execute(
                "SELECT sql FROM sqlite_master WHERE name='route_changed'"
            ).fetchone()[0]
            db.execute("DROP TRIGGER route_changed")
            db.execute(
                "CREATE TRIGGER route_changed AFTER UPDATE ON revisions BEGIN SELECT 1; END"
            )
            self.assertFalse(record_buckets.ready(db))
            db.execute("UPDATE revisions SET route_event='2000-12-03'")
            db.execute("DROP TRIGGER route_changed")
            db.execute(original)
            self.assertFalse(record_buckets.ready(db))
            db.commit()
        self.assertEqual(self.bind("b").search(**FILTERS)["hits"], before)
        with closing(sqlite3.connect(self.home / record_store.FILE)) as db:
            db.execute("DROP INDEX route_identity")
            db.execute("CREATE INDEX route_identity ON revisions(seq)")
        issued_access.issue(
            self.home, table(revision=2, maintainers=["a"]), expected=self.policy.stamp
        )
        admin = self.bind("a")
        maintain(admin, rebuild=True)
        self.assertEqual(maintain(admin)["buckets_before"], "ready")
        self.assertEqual(self.bind("b").search(**FILTERS)["hits"], before)
        with closing(sqlite3.connect(self.home / record_store.FILE)) as db:
            db.execute("DROP INDEX route_by_event")
            db.execute("CREATE INDEX route_by_event ON revisions(seq)")
            self.assertFalse(record_buckets.ready(db))

    def test_old_projection_upgrade(self):
        """功能名：旧五列分桶回退。适用条件：无核对列的在用库。
        子功能：保留旧触发器，检查读写与显式重建。不适用条件：替代原件核验。
        """
        before = self.bind("b").search(**FILTERS)["hits"]
        with closing(sqlite3.connect(self.home / record_store.FILE)) as db:
            db.execute("DROP INDEX route_incomplete")
            db.execute("DROP TRIGGER route_changed")
            db.execute("ALTER TABLE revisions DROP COLUMN route_witness")
            db.execute(
                "CREATE TRIGGER route_changed AFTER UPDATE OF route_scope "
                "ON revisions WHEN OLD.route_scope IS NOT NULL BEGIN "
                "UPDATE revisions SET route_scope=NULL WHERE seq=NEW.seq; END"
            )
            self.assertFalse(record_buckets.ready(db))
        self.assertEqual(self.bind("b").search(**FILTERS)["hits"], before)
        self.a.submit("add", **dict(self.add, token="old-layout"))
        issued_access.issue(
            self.home, table(revision=2, maintainers=["a"]), expected=self.policy.stamp
        )
        admin = self.bind("a")
        maintain(admin, rebuild=True)
        self.assertEqual(maintain(admin)["buckets_before"], "ready")
        self.assertEqual(self.bind("b").search(**FILTERS)["hits"], before)

    def test_cold_hot_and_fallback_agree(self):
        """功能名：以真实投影过滤结果独立核对分桶和热页。
        适用条件：按范围、日期、用途、分类多路分页。
        子功能：对照无索引路径、重复热查和游标组合，检查没有错领其他会话位置。
        不适用条件：用候选数代替实际原件检查。
        """
        for i in range(20):
            self.a.submit(
                "add",
                **dict(
                    self.data,
                    token=f"entry{i}",
                    purpose="验收" if i % 2 else "复查",
                    part="diary" if i % 3 else "library",
                    scope="session:a" if i % 5 else "project:P",
                ),
            )
        expected = self.bind("a")
        for filters in (
            FILTERS,
            dict(purpose="验收"),
            dict(purpose="复查", part="diary"),
            dict(through="2025-01-01", date_by="occurred"),
            dict(since="2025-01-01"),
        ):
            with patch.object(record_buckets, "ready", return_value=False):
                gold = expected.search(limit=100, **filters)
            actual = []
            while True:
                kwargs = dict(
                    filters, offset=len(actual), limit=2, snapshot=gold["snapshot"]
                )
                page = self.a.search(**kwargs)
                self.assertEqual(page, self.a.search(**kwargs))
                actual.extend(page["hits"])
                if not page["truncated"]:
                    break
            self.assertEqual(actual, gold["hits"])

    def test_managed_cursor_and_review_boundary(self):
        """功能名：由宿主固定范围，跨页继承检索条件。
        适用条件：受管工具的合成读写会话。
        子功能：核对分页、独立核准、撤回、资格字段注入与主动读取。
        不适用条件：注册真实宿主或审批。
        """
        channel = RecordChannel(
            self.home, "a", "home", "owner", "project:P", writable=True
        )
        args = dict(query="云雀", part="library", **FILTERS)
        for i in range(6):
            data = dict(self.data, token=f"tool{i}")
            del data["scope"]
            channel.call("memory_write", data)
        page = channel.call("memory_read", args)
        self.assertEqual(len(page["hits"]), 5)
        more = channel.call("memory_next", dict(cursor=page["cursor"]))
        self.assertEqual(len(more["hits"]), 2)
        self.assertTrue(all(h["purpose"] == "验收" for h in more["hits"]))
        with self.assertRaises(Rejected):
            channel.call("memory_read", dict(args, scope="self:owner"))
        self.assertFalse(channel.call("memory_recall", args)["hits"])
        reviewed = self.d.submit("verify", **dict(self.review, **self.target))
        hot = channel.call("memory_recall", args)
        self.assertEqual([h["version"] for h in hot["hits"]], [reviewed["version"]])
        self.a.submit(
            "withdraw",
            **dict(self.target, token="cancel", expected=reviewed["version"]),
        )
        self.assertFalse(channel.call("memory_recall", args)["hits"])
