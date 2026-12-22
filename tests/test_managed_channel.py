"""DSH 受管原件的查证、主动调阅、写入与历史交付。"""

from test_managed_records import Account, table
from test_managed_import import Trial

from lingshu.adapters import issued_access, dsh_wire
from lingshu.kernel.model import Rejected
from lingshu.record_channel import RecordChannel, CHARS


class Tools(Account):
    def setUp(self):
        """功能名：分配合成连接。适用条件：已有合成受管项目。子功能：分开读写身份。不适用条件：生产凭据。"""
        super().setUp()
        self.channel = RecordChannel(
            self.home, "a", "home", "owner", "project:P", writable=True
        )
        self.reader = RecordChannel(self.home, "b", "home", "peer", "project:P")
        self.query = {"query": "云雀"}

    def test_separate(self):
        """功能名：隔离显式和自动读取。适用条件：同一范围同一问题。
        子功能：未核原文可以查证，人工审阅后允许主动取回，改后重新受限。不适用条件：自动采信材料。
        """
        recall = "memory_recall"
        self.assertFalse(self.reader.call(recall, self.query)["hits"])
        original = self.reader.call("memory_read", self.query)
        self.assertEqual(original["format"], "lingshu-records/1")
        self.assertEqual(original["hits"][0]["verification"], "unverified")
        r = self.d.submit("verify", **self.review)
        self.assertEqual(
            self.reader.call(recall, self.query)["hits"][0]["verification"], "verified"
        )
        data = dict(
            token="edit",
            expected=r["version"],
            id=r["id"],
            title="云雀",
            content="更新",
        )
        for tool, args in (
            ("memory_edit", data),
            ("memory_verify", self.review),
            ("memory_read", dict(self.query, scope="project:P")),
            (
                "memory_withdraw",
                {"token": "undo", "id": r["id"], "expected": r["version"]},
            ),
        ):
            with self.assertRaises(Rejected):
                self.reader.call(tool, args)
        out = self.channel.call("memory_edit", data)["receipt"]
        self.assertEqual(out["committed_state"], "unverified")
        self.assertTrue(self.channel.call("memory_edit", data)["receipt"]["duplicate"])
        self.assertFalse(self.reader.call(recall, self.query)["hits"])
        self.assertEqual(
            self.reader.call("memory_get", dict(id=r["id"], version=r["version"]))[
                "item"
            ]["use"],
            "reference_only",
        )
        self.assertEqual(
            len(self.reader.call("memory_history", dict(id=r["id"]))["versions"]), 3
        )
        self.channel.call(
            "memory_withdraw", dict(token="undo", id=r["id"], expected=out["version"])
        )
        with self.assertRaises(Rejected):
            self.reader.call("memory_history", dict(id=r["id"]))

    def test_binding(self):
        """功能名：核对请求上下界。适用条件：有多个已授权范围。
        子功能：不接收越界、注入身份、审阅请求，旧连接失效。不适用条件：换号登录。
        """
        with self.assertRaises(Rejected):
            RecordChannel(self.home, "b", "home", "peer", "project:P", writable=True)
        session = RecordChannel(
            self.home, "a", "home", "owner", "session:a", writable=True
        )
        data = dict(token="one", part="diary", title="私库", content="云雀")
        for field in ("scope", "subject", "verification", "review"):
            with self.assertRaises(Rejected):
                session.call("memory_write", dict(data, **{field: "other"}))
        receipt = session.call("memory_write", data)["receipt"]
        self.assertEqual(len(self.channel.call("memory_read", self.query)["hits"]), 1)
        for name in ("memory_get", "memory_history"):
            with self.assertRaises(Rejected):
                self.channel.call(name, dict(id=receipt["id"]))
        issued_access.issue(
            self.home, table(revision=2, rights={}), expected=self.policy.stamp
        )
        with self.assertRaises(Rejected):
            session.call("memory_write", data)
        with self.assertRaises(Rejected):
            self.reader.call("memory_get", dict(id=self.r["id"]))

    def test_cursors(self):
        """功能名：按号续查与搜索续页。适用条件：长正文和多条命中。
        子功能：核对游标只用一次、版本改变后拒绝，限制泄漏到其他连接。不适用条件：跨连接恢复。
        """
        data = dict(part="library", title="云雀", content="x" * (CHARS + 5))
        for i in range(6):
            rid = self.channel.call("memory_write", dict(data, token=str(i)))[
                "receipt"
            ]["id"]
        page = self.reader.call("memory_read", self.query)
        self.assertTrue(page["hits"][0]["partial"])
        token = dict(cursor=page["cursor"])
        with self.assertRaises(Rejected):
            self.channel.call("memory_next", token)
        self.assertEqual(len(self.reader.call("memory_next", token)["hits"]), 2)
        with self.assertRaises(Rejected):
            self.reader.call("memory_next", token)
        start = self.reader.call("memory_get", dict(id=rid))
        end = self.reader.call("memory_next", dict(cursor=start["cursor"]))
        self.assertEqual(
            start["item"]["content"] + end["item"]["content"], data["content"]
        )
        token = self.reader.call("memory_get", dict(id=rid))["cursor"]
        self.channel.call(
            "memory_edit",
            dict(
                id=rid,
                expected=start["item"]["version"],
                token="new",
                title="云雀",
                content="标题更新",
            ),
        )
        with self.assertRaises(Rejected):
            self.reader.call("memory_next", dict(cursor=token))

    def test_wire(self):
        """功能名：检查独立工具表。适用条件：受管模式。
        子功能：拒绝复用旧配置，隐藏审阅和审批，错误不含正文。不适用条件：替代宿主验证。
        """
        flags = dict(
            indexed=False, managed=True, writable=False, review=False, records=True
        )
        names = set(dsh_wire.specifications(**flags))
        self.assertEqual(
            names,
            {
                "memory_read",
                "memory_next",
                "memory_history",
                "memory_recall",
                "memory_get",
            },
        )
        self.assertEqual(
            set(dsh_wire.specifications(**dict(flags, writable=True))) - names,
            {"memory_write", "memory_edit", "memory_withdraw"},
        )
        for opts in (
            {"indexed": True},
            {"review": True},
            {"legacy": True},
            {"managed": False},
            {"records": 1},
        ):
            with self.assertRaises(ValueError):
                dsh_wire.specifications(**dict(flags, **opts))
        message, error = dsh_wire.respond(
            self.reader.call, names, "memory_get", {"id": "not-found"}
        )
        self.assertTrue(error)
        self.assertEqual(message, '{"status": "unavailable"}')


class Imported(Trial):
    def test_import(self):
        """功能名：通过会话查迁入原文。适用条件：独立批准的合成原件。
        子功能：保留旧号和状态，自动检索无命中，显式查证不展开原始头部。不适用条件：日常切换。
        """
        self.node("past")
        plan, _ = self.plan()
        plan.execute("apply")
        session = RecordChannel(self.home, "a", "home", "owner", "project:P")
        query = dict(query="展览")
        hit = session.call("memory_read", query)["hits"][0]
        self.assertEqual((hit["old_id"], hit["verification"]), ("past", "unverified"))
        body = session.call("memory_get", dict(id=hit["id"]))["item"]
        self.assertNotIn("custom", str(body))
        self.assertIn("展览 past", body["content"])
        self.assertFalse(session.call("memory_recall", query)["hits"])
