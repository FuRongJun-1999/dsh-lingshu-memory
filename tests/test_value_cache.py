"""只用合成账本核对增量分级和显式跨连接调阅。"""

from datetime import timedelta
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from test_project_recall import EVENT, NOW, ask, entry, fixture
from lingshu.adapters.journal import FileStore
from lingshu.adapters.recall_heat import HeatHistory
from lingshu.codex_mcp import _read_batch
from lingshu.kernel import Change, Horizon, Rejected, Scope
from lingshu.kernel.ledger import canonical, loads
from lingshu.plugins.importance import Deviation, assess
from lingshu.plugins.search import builtins
from lingshu.plugins.value_route import Recent


class IncrementTests(unittest.TestCase):
    def test_prefix_and_dependency(self):
        """功能名：核对评分增量和传递。
        适用条件：前缀不变、无关追加、关键依赖和前提撤回。
        子功能：计数实际计算次数，并逐步与全量重算对照。
        不适用条件：不使用时间阈值代替算法断言。
        """
        e = fixture(entry("a", "原料", "纸张"), entry("b", "新规", "交付"))
        recent = Recent()
        for i, (change, count) in enumerate(
            (
                (None, 2),
                (None, 0),
                (Change("add", note=entry("u", "参考", "外部", event="其他")), 0),
                (
                    Change(
                        "add",
                        note=entry(
                            "c", "计划", "预案", paths=(("a",),), tags=("生存关键",)
                        ),
                    ),
                    1,
                ),
                (Change("withdraw", "a"), 1),
            )
        ):
            if change:
                e.submit(
                    (change,),
                    expected=e.store.read().head,
                    known=NOW,
                    token=f"update-{i}",
                )
            with patch.object(
                Deviation, "next", autospec=True, side_effect=Deviation.next
            ) as score:
                ask(e, show_titles=True, recent=recent)
                self.assertEqual(score.call_count, count)
            self.assertEqual(
                recent.cache.values, assess(e.snapshot(Horizon(NOW, NOW)), EVENT)
            )
            if i == 3:
                self.assertEqual(recent.cache.values["a"].reason, "critical_dependency")
        self.assertEqual(set(recent.cache.values), {"b"})

    def test_time(self):
        """功能名：核对有效期边界。
        适用条件：同一账本，时钟前进和回拨。
        子功能：生效、过期和回查分别验收。
        不适用条件：不替代对真实时钟的核对。
        """
        end = NOW + timedelta(minutes=5)
        e = fixture(entry("one", "临时", "约定", until=end))
        recent = Recent()
        for at, status in ((NOW, "found"), (end, "unknown"), (NOW, "found")):
            packet = loads(
                _read_batch(
                    e.store,
                    e.registry,
                    event=EVENT,
                    queries=["临时"],
                    now=at,
                    show_titles=True,
                    recent=recent,
                )
            )
            self.assertEqual(packet["results"][0]["status"], status)
            self.assertEqual(bool(recent.cache.values), status == "found")


class HistoryTests(unittest.TestCase):
    def setUp(self):
        """功能名：建立隔离的文件库与调阅目录。
        适用条件：新建合成工作台。
        子功能：准备两份日记与另一事项。
        不适用条件：不读真实记忆。
        """
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "journal"
        self.directory = Path(temp.name) / "usage"
        self.directory.mkdir()
        self.scope = Scope("project", "owner")
        self.store = FileStore(self.folder, self.scope, create=True)
        self.registry = builtins("exact")
        self.store.write(
            tuple(
                Change("add", note=n)
                for n in (
                    entry("version-abc", "纸张", "查询词和正文"),
                    entry("version-def", "颜料", "旁证内容"),
                    entry("other", "外部", "无关", event="外地"),
                )
            ),
            expected=self.store.read().head,
            known=NOW,
            token="seed",
        )

    def call(self, *terms, **overrides):
        """功能名：模拟宿主重新连接。
        适用条件：每次用新端口，允许显式覆盖时刻和范围。
        子功能：逐次执行真实批量读取及交付核对。
        不适用条件：不模拟模型调用。
        """
        options = dict(
            store=FileStore(self.folder, self.scope),
            registry=self.registry,
            event=EVENT,
            queries=list(terms),
            now=NOW,
            show_titles=True,
            recent=Recent(),
            heat_dir=self.directory,
        )
        return loads(_read_batch(**(options | overrides)))

    def test_private_opt_in(self):
        """功能名：核对显式开启与最少留存。
        适用条件：首次调阅、重新连接、未来及过期记录。
        子功能：检查不留搜索词、标题、正文或明文编号，同桶只计一次。
        不适用条件：摘要不保证抵抗枚举。
        """
        self.call("查询词", heat_dir=None)
        self.assertFalse(list(self.directory.iterdir()))
        self.call()
        self.call("不存在")
        self.call("查询词", max_bytes=256)
        self.assertFalse(list(self.directory.glob("*.json")))
        for _ in range(2):
            self.call("查询词")
        data = next(self.directory.glob("*.json")).read_text(encoding="utf8")
        self.assertEqual(len(loads(data)["marks"]), 1)
        for label in ("查询词", "正文", "纸张", "version-abc", EVENT, "owner"):
            self.assertNotIn(label, data)
        packet = self.call()
        self.assertEqual(packet["title_hints"], ["颜料", "纸张"])
        self.assertEqual([r["heat"] for r in packet["routing"]], [0, 0.2])
        for at in (NOW - timedelta(seconds=1), NOW + timedelta(days=90)):
            self.assertFalse(
                any(x.get("heat") for x in self.call(now=at).get("routing", ()))
            )

    def test_partition_and_integrity(self):
        """功能名：验证范围隔离。
        适用条件：改变事项、标题开关、部件、项目或主体。
        子功能：检查不同分区不继承，错误身份、库内目录和损坏记录被拒。
        不适用条件：不替代身份认证。
        """
        self.call("纸张")
        for opt in (
            dict(event="外地"),
            dict(registry=self.registry.subset(("diary",))),
            dict(show_titles=False),
            dict(heat_dir=None),
        ):
            result = self.call("未知" if "event" in opt else "纸张", **opt)
            self.assertTrue(all(x["heat"] == 0 for x in result["routing"]))
        for scope in (Scope("elsewhere", "owner"), Scope("project", "visitor")):
            with self.assertRaises(Rejected):
                self.call(store=FileStore(self.folder, scope))
        with self.assertRaises(Rejected):
            self.call(heat_dir=self.folder)
        for path in self.directory.glob("*.json"):
            path.write_text("{}", encoding="utf8")
        with self.assertRaises(Rejected):
            self.call("纸张")

    def test_edit_dispute_withdraw(self):
        """功能名：核对旧版和新反证。
        适用条件：热项订正、其他事项反证、撤回。
        子功能：新版从零开始，争议或撤回不得交付。
        不适用条件：不把使用频次当作核验。
        """
        recent = Recent()
        for i, (change, status) in enumerate(
            (
                (None, "found"),
                (
                    Change("correct", "version-abc", entry("new", "纸张", "订正")),
                    "found",
                ),
                (
                    Change(
                        "add",
                        note=entry(
                            "against", "反证", "不同", against=("new",), event="外地"
                        ),
                    ),
                    "disputed",
                ),
                (Change("withdraw", "new"), "unknown"),
            )
        ):
            if change:
                self.store.write(
                    (change,),
                    expected=self.store.read().head,
                    token=f"next-{i}",
                    known=NOW,
                )
            packet = self.call("纸张", store=self.store, recent=recent)
            self.assertEqual(packet["results"][0]["status"], status)
            if i < 2:
                self.assertEqual(packet["routing"][0]["heat"], 0)
            else:
                self.assertFalse(packet["sources"])

    def test_merge(self):
        """功能名：交错写回。
        适用条件：两个连接在同一时点读取。
        子功能：第二次写回保留第一次写入，分支回退时拒绝沿用。
        不适用条件：不模拟断电。
        """
        log = self.store.read()
        a, b = (
            HeatHistory(self.directory, self.store, EVENT, self.registry.enabled, True)
            for _ in range(2)
        )
        for reader in (a, b):
            self.assertEqual(reader.sync(log, NOW), [])
        a.sync(log, NOW, ["version-abc"])
        b.sync(log, NOW, ["version-def"])
        self.assertEqual([x["heat"] for x in self.call()["routing"]], [0.2, 0.2])
        with self.assertRaises(Rejected):
            a.sync(type(log)(log.scope), NOW)

    def test_stale_final_delivery(self):
        """功能名：拦截交付前的撤回。
        适用条件：已有热度并命中旧索引。
        子功能：封包时从另一连接撤回，旧答复作废，热度文件不变。
        不适用条件：不回收已交付的材料。
        """
        recent = Recent()
        self.call("纸张", store=self.store, recent=recent)
        path = next(self.directory.glob("*.json"))
        before = path.read_bytes()

        def revoke(packet):
            """功能名：插入撤回事件。
            适用条件：当前查询已完成组包。
            子功能：另开端口更新账本。
            不适用条件：不模拟分布式并发。
            """
            FileStore(self.folder, self.scope).write(
                (Change("withdraw", "version-abc"),),
                expected=packet["head"],
                known=NOW,
                token="revoke",
            )
            return canonical(packet)

        with (
            patch("lingshu.codex_mcp.canonical", side_effect=revoke),
            self.assertRaisesRegex(Rejected, "stale_snapshot"),
        ):
            self.call(
                "纸张", store=self.store, recent=recent, now=NOW + timedelta(hours=1)
            )
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse(self.call("纸张", store=self.store, recent=recent)["sources"])

    def test_retention_limit(self):
        """功能名：验证条数和保留期上限。
        适用条件：大量不同版本的合成触达。
        子功能：验证淘汰最早的记录，时间到期后的写入清除旧桶。
        不适用条件：不表示用户已实际阅读内容。
        """
        history = HeatHistory(
            self.directory, self.store, EVENT, self.registry.enabled, True
        )
        log = self.store.read()
        history.sync(log, NOW, [f"v{i}" for i in range(300)])
        rows = history.sync(log, NOW)
        self.assertEqual(len(rows), 256)
        self.assertEqual(rows[0][0], history.token("v44"))
        later = NOW + timedelta(days=90)
        self.assertEqual(
            history.sync(log, later, ["v301"]), [(history.token("v301"), later)]
        )

    def test_unrelated_original(self):
        """功能名：检查无关原件损坏。
        适用条件：热缓存下，其他事项的原文被等长修改并恢复时间戳。
        子功能：拒绝交付且不记录新热度。
        不适用条件：不证明本机文件具备防伪能力。
        """
        recent = Recent()
        self.call(store=self.store, recent=recent)
        path = next(
            p for p in self.folder.rglob("*.md") if "无关".encode() in p.read_bytes()
        )
        stat = path.stat()
        path.write_bytes(path.read_bytes().replace("无关".encode(), "变更".encode()))
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        with self.assertRaises((Rejected, OSError)):
            self.call("纸张", store=self.store, recent=recent)
        self.assertFalse(list(self.directory.glob("*.json")))
