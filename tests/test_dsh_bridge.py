"""只翻译明确的旧读请求，核对独立批次的查询与拒绝语义。"""

from datetime import datetime, timezone

from test_legacy_import import SourceCopy
from test_migration_access import authority

from lingshu.adapters import issued_access as access
from lingshu.adapters.dsh_wire import specifications, respond, _properties
from lingshu.adapters.journal import local_store
from lingshu.dsh_mcp import ManagedChannel, directory
from lingshu.import_run import transfer
from lingshu.kernel import Change, Note, Rejected
from lingshu.plugins.legacy_requests import Bridge, NAMES
from lingshu.plugins.legacy_authority import record_id


class ApprovedReads(SourceCopy):
    def reader(self, b, **options):
        """功能名：建立专用迁移连接。适用条件：试迁账户。子功能：单一回执。不适用条件：日常宿主。"""
        return ManagedChannel(
            self.home,
            "s",
            "site",
            "u",
            **(dict(bridge=Bridge(b.ticket, "tenant"), require_issued=True) | options),
        )

    def test_catalog_and_guards(self):
        """功能名：检查旧工具可见性。适用条件：受管服务。子功能：所有开关与旧写拒绝。不适用条件：完整兼容。"""
        config = dict(indexed=True, managed=True, writable=False, review=False)
        normal = specifications(**config)
        self.assertFalse(set(normal) & NAMES)
        self.assertEqual(
            specifications(**config, legacy=True).keys() - normal.keys(), NAMES
        )
        self.assertEqual(_properties("cg", ["op"])["op"]["enum"], ["read"])
        for opts in (
            {"managed": False},
            {"writable": True},
            {"review": True},
            {"legacy": 1},
        ):
            with self.assertRaises(ValueError):
                specifications(**(config | {"legacy": True} | opts))
        b = self.batch()
        for opts in ({"require_issued": False}, {"review_scope": "session"}):
            with self.assertRaises(Rejected):
                self.reader(b, **opts)
        with self.assertRaises(Rejected):
            Bridge(b.ticket, "not appropriate")
        with self.assertRaises(Rejected):
            self.reader(b, bridge=None).call("cg", dict(op="read", query="云雀"))

    def test_shapes_and_qualified_get(self):
        """功能名：校验请求和回查。适用条件：已复核首批。子功能：精确旧号换算，新引用不通用。不适用条件：宽松参数。"""
        b = self.batch(7)
        transfer(b, "apply", b.ticket)
        reader = self.reader(b, indexed=True)
        old = dict(node_id="old-2")
        hit = reader.call("mdcg_get", old)
        self.assertEqual(hit["format"], "lingshu-transfer-read/1")
        self.assertEqual(hit, reader.call("cg", dict(op="read", **old)))
        self.assertEqual(hit["use"], "reference_only")
        self.assertEqual(hit, reader.call("memory_get", {"id": hit["hits"][0]["id"]}))
        for op in ("memory_get", "mdcg_get"):
            key = "id" if op == "memory_get" else "node_id"
            self.assertFalse(reader.call(op, {key: "not-here"})["hits"])
        self.assertFalse(
            reader.call("memory_get", {"id": record_id("tenant", "old-2")})["hits"]
        )
        self.assertFalse(
            reader.call("mdcg_get", {"node_id": hit["hits"][0]["id"]})["hits"]
        )
        self.assertFalse(
            self.reader(b, bridge=Bridge(b.ticket, "another")).call("mdcg_get", old)[
                "hits"
            ]
        )
        for name, args in [
            ("cg", dict(op="write", query="x")),
            ("cg", dict(op="read", query="a", **old)),
            ("cg", dict(op="read", action="forget", **old)),
            ("cg", dict(query="a")),
            ("mdcg_get", dict(offset=1, **old)),
            ("mdcg_get", dict(query="a")),
            ("mdcg_search", dict(query="a", k=1)),
            ("mdcg_recall", dict(query="a", budget_tokens=2)),
            ("mdcg_search", dict(query="a", tenant="tenant")),
            ("stg", dict(op="timeline")),
        ]:
            result, error = respond(reader.call, NAMES, name, args)
            self.assertTrue(error)
            self.assertEqual(result, '{"status": "unavailable"}')

    def test_narrowed_cursor_and_new_work(self):
        """功能名：专线不读新工作。适用条件：同词出现在会话和发布库。
        子功能：验证分页、普通入口、单批交集和撤权。不适用条件：跨域自动选择。"""
        b = self.batch(7)
        transfer(b, "apply", b.ticket)
        for path in (self.folder, directory(self.home, "s")):
            store = local_store(path)
            now = datetime.now(timezone.utc)
            fresh = Note(
                "fresh",
                "diary",
                "message",
                "新件",
                "云雀本轮原话",
                "新件",
                now,
                "dsh-" + path.name,
            )
            store.write(
                (Change("add", note=fresh),),
                expected=store.read().head,
                token="later",
                known=now,
            )
        self.assertEqual(len(self.lookup("本轮原话")), 2)
        reader = self.reader(b)
        self.assertFalse(reader.call("memory_read", dict(query="本轮原话"))["hits"])
        page = reader.call("cg", dict(op="read", query="云雀"))
        self.assertEqual(len(page["hits"]), 5)
        for alias in ("mdcg_search", "mdcg_recall"):
            self.assertEqual(
                page["hits"], reader.call(alias, dict(query="云雀"))["hits"]
            )
        second = reader.call("memory_next", dict(cursor=page["cursor"]))
        self.assertEqual(len(second["hits"]), 2)
        pick = record_id("tenant", "old-0")
        one = self.reader(b, selection={self.scope: {pick, "fresh"}})
        self.assertEqual(len(one.call("mdcg_search", dict(query="云雀"))["hits"]), 1)
        self.assertFalse(one.call("mdcg_get", dict(node_id="old-1"))["hits"])
        wrong = self.reader(b, bridge=Bridge("0" * 64, "tenant"))
        with self.assertRaises(Rejected):
            wrong.call("mdcg_search", dict(query="云雀"))
        access.issue(self.home, authority(revision=2), expected=b.stamp)
        with self.assertRaises(Rejected):
            reader.call("mdcg_get", dict(node_id="old-0"))
        with self.assertRaises(Rejected):
            self.reader(b).call("memory_read", dict(query="云雀"))
