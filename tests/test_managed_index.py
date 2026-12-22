"""核对受管目录的版本、状态和重建边界。"""

import sqlite3
from contextlib import closing

from test_managed_records import Account, table
from test_managed_import import Trial

from lingshu.adapters import issued_access, record_store
from lingshu.adapters.record_index import maintain
from lingshu.adapters.records import Records
from lingshu.kernel.model import Rejected


class Index(Account):
    def setUp(self):
        """功能名：生成两版授权。适用条件：独立合成账户。
        子功能：仅一位维护者，另外三种权限不变。不适用条件：生产发证。
        """
        super().setUp()
        issued_access.issue(
            self.home, table(revision=2, maintainers=["a"]), expected=self.policy.stamp
        )
        self.admin = self.bind("a")
        self.reader = self.bind("b")
        self.judge = self.bind("d")
        self.check = self.judge.submit("verify", **self.review)

    def corrupt(self, query, *values):
        """功能名：植入合成目录偏差。适用条件：受控临时库。子功能：单独提交。
        不适用条件：业务维护或真实凭据。
        """
        with closing(sqlite3.connect(self.home / record_store.FILE)) as db:
            db.execute(query, values)
            db.commit()

    def test_access(self):
        """功能名：验证维护权独立。适用条件：合成维护者。
        子功能：无权、失效、伪造名单均拒绝。不适用条件：上游认证。
        """
        self.assertEqual(maintain(self.admin)["status"], "OK")
        for principal in (self.reader, self.judge, self.a):
            with self.assertRaises(Rejected):
                maintain(principal, rebuild=True)
        with self.assertRaises(Rejected):
            issued_access.policy(table(maintainers=["unknown"]), "x", True)
        with self.assertRaises(Rejected):
            issued_access.policy(table(maintainers=["a"]), "x", False)

    def test_wrong_index_never_certifies(self):
        """功能名：复验错误状态列。适用条件：新版本未经验证。
        子功能：查询仍核原件，偏差可定位，重建不继承先前结论。不适用条件：改写正确版本。
        """
        new = self.admin.submit(
            "edit",
            id=self.r["id"],
            scope="project:P",
            token="edit",
            expected=self.check["version"],
            title="新公告",
            content="下周开门",
        )
        self.corrupt("UPDATE revisions SET state='verified'")
        self.assertFalse(self.reader.search(verification="verified")["hits"])
        self.assertEqual(maintain(self.admin)["stale_rows"], 2)
        self.corrupt(
            "UPDATE revisions SET folded='inconsistent' WHERE version=?", new["version"]
        )
        self.assertEqual(maintain(self.admin, rebuild=True)["status"], "REBUILT")
        hit = self.reader.search("下周", verification="unverified")["hits"][0]
        self.assertEqual(hit["version"], new["version"])
        self.assertFalse(self.reader.search(verification="verified")["hits"])
        self.assertEqual(maintain(self.admin)["status"], "OK")

    def test_withdrawn(self):
        """功能名：修复头指针。适用条件：终版撤回后指针指向较早的已验证版本。
        子功能：维修前后均不交付撤回条目，原撤回回执可重放。不适用条件：恢复读取权。
        """
        args = dict(
            scope="project:P",
            id=self.r["id"],
            expected=self.check["version"],
            token="remove",
        )
        self.admin.submit("withdraw", **args)
        self.corrupt("UPDATE records SET latest=?", self.check["version"])
        self.assertFalse(self.reader.search(verification="verified")["hits"])
        self.assertEqual(maintain(self.admin, rebuild=True)["stale_heads"], 1)
        self.assertFalse(self.reader.search()["hits"])
        self.assertTrue(self.admin.submit("withdraw", **args)["duplicate"])

    def test_old_format(self):
        """功能名：兼容无状态列的数据库。适用条件：合成早期结构。
        子功能：重建前按原件过滤，重建后按状态初筛，两路返回相同。不适用条件：迁入旧影子库。
        """
        self.corrupt("DROP INDEX by_state")
        # 不依赖 SQLite 新版 ALTER TABLE DROP COLUMN。
        with closing(sqlite3.connect(self.home / record_store.FILE)) as db:
            db.executescript("""
              CREATE TABLE older(seq INTEGER PRIMARY KEY,id TEXT NOT NULL,version TEXT UNIQUE,entry TEXT,folded TEXT);
              INSERT INTO older SELECT seq,id,version,entry,folded FROM revisions;
              DROP TABLE revisions;
              ALTER TABLE older RENAME TO revisions;
              CREATE INDEX by_record ON revisions(id,seq DESC);
            """)
        before = self.reader.search(verification="verified")
        self.assertEqual(len(before["hits"]), 1)
        self.assertTrue(maintain(self.admin)["missing_column"])
        self.assertEqual(maintain(self.admin, rebuild=True)["stale_rows"], 2)
        self.assertEqual(before, self.reader.search(verification="verified"))
        self.assertEqual(maintain(self.admin)["status"], "OK")


class LegacyIndex(Trial):
    def test_corrupt_original(self):
        """功能名：拒绝从损坏原件修复。适用条件：迁入后发现原始字节改变。
        子功能：重建整体回滚，汇总不打印正文。不适用条件：自动覆盖证据。
        """
        self.node("one")
        self.node("two")
        plan, _ = self.plan()
        plan.execute("apply")
        with closing(sqlite3.connect(self.home / record_store.FILE)) as db:
            db.execute("UPDATE revisions SET folded='old'")
            db.execute(
                "UPDATE records SET original=? WHERE id=(SELECT max(id) FROM records)",
                (b"bad",),
            )
            db.commit()
        issued_access.issue(
            self.home, table(revision=2, maintainers=["a"]), expected=self.policy.stamp
        )
        admin = Records(self.home, "home", "owner", "a")
        with self.assertRaisesRegex(Rejected, "source"):
            maintain(admin, rebuild=True)
        with closing(sqlite3.connect(self.home / record_store.FILE)) as db:
            self.assertEqual(
                db.execute(
                    "SELECT count(*) FROM revisions WHERE folded='old'"
                ).fetchone()[0],
                2,
            )
