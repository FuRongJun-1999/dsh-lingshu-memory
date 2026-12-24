"""受管账户的读写、撤权与审阅，独立于旧操作。"""

import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from lingshu.adapters import issued_access
from lingshu.adapters import record_store
from lingshu.adapters.record_index import maintain
from lingshu.kernel.ledger import canonical, loads
from lingshu.adapters.records import Records
from lingshu.kernel.model import Rejected


def table(**changes):
    """功能名：生成分离的读写和审阅授权。适用条件：空白测试账户。
    子功能：两位作者、一位读者、一位审阅者和一个同主体会话。不适用条件：真实身份。
    """
    return dict(
        dict(
            account="home",
            revision=1,
            status="current",
            public=False,
            sessions={
                "a": "owner",
                "b": "peer",
                "c": "editor",
                "d": "judge",
                "e": "owner",
            },
            projects={"P": ["a", "b", "c", "d"]},
            shares={"Q": ["a", "c"]},
            identities=["owner"],
            withdrawn={},
            rights={
                "session:a": {"write": ["a"]},
                "self:owner": {"write": ["a"]},
                "project:P": {"write": ["a", "c"], "review": ["d"], "import": ["a"]},
                "shared:Q": {"write": ["c"]},
            },
        ),
        **changes,
    )


class Account(unittest.TestCase):
    def setUp(self):
        """功能名：初始化隔离账本。适用条件：合成测试。子功能：发布授权并绑定五个现场。不适用条件：正式导入。"""
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.home = Path(root.name).resolve()
        self.policy = issued_access.issue(self.home, table(), expected=None)
        record_store.initialize(self.home, expected=self.policy.stamp)
        self.a, self.b, self.c, self.d, self.e = (self.bind(s) for s in "abcde")
        self.add = dict(
            scope="project:P",
            token="first",
            part="library",
            title="云雀",
            content="明天开门",
        )
        self.r = self.a.submit("add", **self.add)
        self.item = dict(scope="project:P", id=self.r["id"], expected=self.r["version"])
        self.review = dict(
            **self.item, token="rev", evidence="通知单-7", basis="核对公告时间"
        )

    def bind(self, session):
        """功能名：取测试身份。适用条件：已发布。子功能：按初始关系重建连接。不适用条件：自动发证。"""
        return Records(self.home, "home", table()["sessions"][session], session)


class ManagedTests(Account):
    def test_reviewed_version_only(self):
        """功能名：检验逐版采信。适用条件：审阅完后再编辑。
        子功能：核身份、时间、依据、精确旧版和重新降级。不适用条件：代替人认定证据。
        """
        self.assertFalse(self.b.search(verification="verified")["hits"])
        hit = self.b.search("云雀")["hits"][0]
        self.assertEqual(
            (hit["verification"], hit["use"]), ("unverified", "reference_only")
        )
        self.assertTrue(self.a.submit("add", **self.add)["duplicate"])
        with self.assertRaisesRegex(Rejected, "token_conflict"):
            self.a.submit("add", **dict(self.add, content="别的"))
        for actor in (self.a, self.b):
            with self.assertRaisesRegex(Rejected, "access"):
                actor.submit("verify", **self.review)
        for value in ("", None, self.item["expected"]):
            with self.assertRaises(Rejected):
                self.d.submit("verify", **dict(self.review, evidence=value))
        accepted = self.d.submit("verify", **self.review)
        self.assertTrue(self.d.submit("verify", **self.review)["duplicate"])
        self.assertEqual(len(self.b.search(verification="verified")["hits"]), 1)
        v = self.b.get(hit["id"])
        self.assertEqual(v["verification"], "verified")
        self.assertEqual(
            v["review"],
            dict(
                reviewer="judge",
                basis="核对公告时间",
                evidence="通知单-7",
                at=accepted["at"],
                reviewed_version=hit["version"],
            ),
        )
        changed = self.c.submit(
            "edit",
            **dict(self.item, expected=v["version"]),
            token="update",
            content="今天开门",
            title="新云雀",
        )
        self.assertFalse(self.b.search("明天")["hits"])
        self.assertFalse(self.a.search(verification="verified")["hits"])
        snapshot = self.b.get(hit["id"], version=v["version"])
        self.assertFalse(snapshot["current"])
        self.assertEqual(snapshot["use"], "reference_only")
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.d.submit("verify", **dict(self.review, token="second"))
        latest = self.b.get(hit["id"])
        self.assertEqual(
            (latest["verification"], latest["review"]), ("unverified", None)
        )
        events = self.b.history(hit["id"])
        self.assertEqual(
            [event["action"] for event in events], ["edit", "verify", "add"]
        )
        self.assertEqual(events[1]["review"], v["review"])
        self.assertEqual(
            self.b.history(hit["id"], before=changed["version"]), events[1:]
        )

    def test_permissions_and_no_claimed_owner(self):
        """功能名：拒绝越权和冒充。适用条件：共享、项目、本人及私有并存。
        子功能：分别查搜索、直读、写入和核实字段伪声明。不适用条件：凭证登录。
        """
        for account, who, session in (
            ("other", "owner", "a"),
            ("home", "owner", "c"),
            ("home", "owner", "missing"),
        ):
            with self.assertRaises(Rejected):
                Records(self.home, account, who, session)
        for actor in (self.b, self.d, self.e):
            with self.assertRaisesRegex(Rejected, "access"):
                actor.submit("add", **self.add)
        for field in ("actor", "verification", "review", "session", "origin", "known"):
            with self.assertRaises(Rejected):
                self.a.submit("add", **self.add, **{field: "verified"})
        self.a.submit("add", **dict(self.add, scope="session:a", token="private"))
        self.a.submit("add", **dict(self.add, scope="self:owner", token="owner"))
        self.c.submit("add", **dict(self.add, scope="shared:Q", token="share"))
        for actor, expected in (
            (self.a, 4),
            (self.b, 1),
            (self.c, 2),
            (self.d, 1),
            (self.e, 1),
        ):
            self.assertEqual(len(actor.search()["hits"]), expected)
        self.assertEqual(self.e.search()["hits"][0]["scope"], "self:owner")
        with self.assertRaises(Rejected):
            self.e.get(self.r["id"])
        with self.assertRaises(Rejected):
            self.e.history(self.r["id"])
        with self.assertRaises(Rejected):
            self.a.submit(
                "edit",
                **dict(self.item, scope="session:a"),
                token="other",
                title="改名",
                content="无效",
            )

    def test_invalid_grants_and_issued_required(self):
        """功能名：限制签发。适用条件：有无读权及错误动作名。
        子功能：拒绝范围外写入者、未签发权限和多余字段。不适用条件：判断人是否可信。
        """
        for scope, ops in (
            ("session:a", {"write": ["b"]}),
            ("project:P", {"write": ["e"]}),
            ("self:owner", {"read": ["a"]}),
            ("project:P", {"review": ["b", "b"]}),
            ("public", {"import": ["a"]}),
        ):
            with self.assertRaises(Rejected):
                issued_access.issue(
                    self.home,
                    table(revision=2, rights={scope: ops}),
                    expected=self.policy.stamp,
                )
        with self.assertRaises(Rejected):
            issued_access.policy(table(), "a", False)
        with self.assertRaises(Rejected):
            record_store.initialize(self.home, expected=self.policy.stamp)

    def test_malformed_entry_is_integrity_failure(self):
        """功能名：统一受管修订解码错误。适用条件：已授权的合成记录。
        子功能：损坏结构、缺字段和非 JSON 都不能由按号、搜索或历史交付。
        不适用条件：修补损坏记录。
        """
        for blob in ("[]", "{}", "null", "{", "1", b"bad"):
            with closing(sqlite3.connect(self.home / record_store.FILE)) as db:
                db.execute("UPDATE revisions SET entry=?", (blob,))
                db.commit()
            for method, arg in (
                (self.b.get, self.r["id"]),
                (self.b.history, self.r["id"]),
                (self.b.search, "云雀"),
            ):
                with self.subTest(blob=blob, method=method.__name__):
                    with self.assertRaisesRegex(Rejected, "^integrity$"):
                        method(arg)

    def test_malformed_identity_is_integrity_failure(self):
        """功能名：验证受管身份解码。适用条件：有读权和维护权的合成账户。
        子功能：按号、历史、搜索与索引核对及重建都应拒绝畸形身份，恢复原行后可读。
        不适用条件：从坏行推断合法归属。
        """
        issued_access.issue(
            self.home, table(revision=2, maintainers=["a"]), expected=self.policy.stamp
        )
        admin, reader = self.bind("a"), self.bind("b")
        with closing(sqlite3.connect(self.home / record_store.FILE)) as db:
            original = db.execute("SELECT identity FROM records").fetchone()[0]
            ident = loads(original)
            bad = ["[]", "{}", "null", "{", "1", b"bad"]
            bad.extend(
                canonical({k: v for k, v in ident.items() if k != field})
                for field in ident
            )
            for change in (
                {"account": []},
                {"audience": "b"},
                {"audience": [[]]},
                {"part": ""},
                {"origin": "legacy"},
                {"origin": "invalid"},
                {"id": "other"},
                {"scope": "session:b"},
                {"run": []},
            ):
                bad.append(canonical(dict(ident, **change)))
            for blob in bad:
                db.execute("UPDATE records SET identity=?", (blob,))
                db.commit()
                for method, arg, options in (
                    (reader.get, self.r["id"], {}),
                    (reader.history, self.r["id"], {}),
                    (reader.search, "云雀", {}),
                    (maintain, admin, {}),
                    (maintain, admin, {"rebuild": True}),
                ):
                    with self.subTest(blob=blob, method=method.__name__, **options):
                        with self.assertRaisesRegex(Rejected, "^integrity$"):
                            method(arg, **options)
            db.execute("UPDATE records SET identity=?", (original,))
            db.commit()
        self.assertEqual(maintain(admin)["status"], "OK")
        self.assertEqual(reader.get(self.r["id"])["title"], "云雀")

    def test_resume_empty_creation_only(self):
        """功能名：只续建受管初始化的空壳。适用条件：隔离账户有有效授权。
        子功能：跳过失效授权、伴随文件、原件与非空库，保留空文件身份。
        不适用条件：从其他目录或损坏的数据库恢复。
        """
        for blocker in ("", "originals", "nonempty", "-wal", "-shm", "-journal"):
            with self.subTest(blocker=blocker), tempfile.TemporaryDirectory() as folder:
                home = Path(folder).resolve()
                policy = issued_access.issue(home, table(), expected=None)
                path = home / record_store.FILE
                path.touch(mode=0o600)
                inode = path.stat().st_ino
                if blocker == "originals":
                    (home / blocker).mkdir()
                elif blocker == "nonempty":
                    path.write_bytes(b"preserve")
                elif blocker:
                    (home / (record_store.FILE + blocker)).touch(mode=0o600)
                before = path.read_bytes()
                with self.assertRaisesRegex(Rejected, "stale_access"):
                    record_store.initialize(home, expected="stale")
                if blocker:
                    with self.assertRaisesRegex(Rejected, "occupied"):
                        record_store.initialize(home, expected=policy.stamp)
                    self.assertEqual(path.read_bytes(), before)
                else:
                    record_store.initialize(home, expected=policy.stamp)
                    self.assertEqual(path.stat().st_ino, inode)
                    self.assertFalse(
                        Records(home, "home", "owner", "a").search("云雀")["hits"]
                    )
                    with self.assertRaisesRegex(Rejected, "occupied"):
                        record_store.initialize(home, expected=policy.stamp)

    def test_revoke_and_closed(self):
        """功能名：复核撤权及撤回。适用条件：令牌已有回执。
        子功能：旧身份失效，重连后也不能见已撤回原件和历史。不适用条件：追回已交付内容。
        """
        issued_access.issue(
            self.home,
            table(revision=2, rights={}, withdrawn={"project:P": [self.r["id"]]}),
            expected=self.policy.stamp,
        )
        with self.assertRaises(Rejected):
            self.a.submit("add", **self.add)
        with self.assertRaisesRegex(Rejected, "stale_access"):
            self.b.search()
        fresh = self.bind("a")
        self.assertEqual(fresh.scopes()["project:P"], [])
        self.assertEqual(fresh.search()["hits"], [])
        with self.assertRaises(Rejected):
            fresh.history(self.r["id"])
        with self.assertRaisesRegex(Rejected, "access"):
            fresh.submit("add", **self.add)

    def test_reopen_and_withdraw(self):
        """功能名：显式重审和撤回。适用条件：已核实。
        子功能：重审有理由，撤回后直读、历史和审阅不复活。不适用条件：物理抹除。
        """
        result = self.d.submit("verify", **self.review)
        reset = self.d.submit(
            "reopen",
            **dict(self.item, expected=result["version"]),
            token="back",
            basis="公告版本已过期",
        )
        self.assertEqual(self.a.get(self.r["id"])["reason"], "公告版本已过期")
        args = dict(self.item, expected=reset["version"], token="done")
        self.a.submit("withdraw", **args)
        self.assertTrue(self.a.submit("withdraw", **args)["duplicate"])
        self.assertFalse(self.a.search()["hits"])
        with self.assertRaises(Rejected):
            self.b.get(self.r["id"], version=self.r["version"])
        with self.assertRaises(Rejected):
            self.c.history(self.r["id"])
        with self.assertRaises(Rejected):
            self.d.submit("verify", **dict(self.review, token="after"))

    def test_parallel_and_snapshot(self):
        """功能名：并发和重放。适用条件：同号内容或竞争编辑。
        子功能：只接受一次写入，同一旧版只能提交一次，新提交后拒绝旧页。不适用条件：多机协调。
        """

        def add(_):
            """功能名：并发增写。适用条件：同一令牌。子功能：比较重复状态。不适用条件：其他会话。"""
            return self.a.submit("add", **dict(self.add, token="concurrent"))

        def edit(actor):
            """功能名：竞争编辑。适用条件：指定版本。子功能：报告结果。不适用条件：计时。"""
            try:
                actor.submit(
                    "edit", **self.item, title="变化", content="同时", token="compete"
                )
            except Rejected as exc:
                return str(exc)
            return "ok"

        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(
                sum(not r["duplicate"] for r in pool.map(add, range(8))), 1
            )
            first = self.b.search(limit=1)
            self.assertTrue(first["truncated"])
            self.assertCountEqual(
                pool.map(edit, [self.a, self.c]), ["ok", "stale_snapshot"]
            )
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.b.search(offset=1, snapshot=first["snapshot"])

    def test_atomic_and_rollback_of_unfinished_submit(self):
        """功能名：验收事务失败。适用条件：末次检查拒绝。
        子功能：在提交前中止，核实回执和正文同进退。不适用条件：掉电判断。
        """
        with patch.object(
            record_store, "load_policy", side_effect=[self.policy, Rejected("changed")]
        ):
            with self.assertRaisesRegex(Rejected, "changed"):
                self.a.submit("withdraw", **self.item, token="undo")
        self.assertEqual(self.b.get(self.r["id"])["content"], "明天开门")
        self.assertFalse(
            self.a.submit("withdraw", **self.item, token="undo")["duplicate"]
        )
        with closing(sqlite3.connect(self.home / record_store.FILE)) as db:
            db.execute("UPDATE records SET latest=?", (self.r["version"],))
            db.commit()
        self.assertEqual(self.a.search()["hits"], [])
        with self.assertRaises(Rejected):
            self.b.get(self.r["id"])
