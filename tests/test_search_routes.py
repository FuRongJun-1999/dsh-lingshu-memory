"""只在独立临时目录中检查内置查找的实际原件读取与失效边界。"""

import os
import sqlite3
from contextlib import closing
import tempfile
import unittest
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from test_heat import NOW, Q, SCOPE, note

from lingshu.adapters import originals
from lingshu.adapters.journal import FileStore, MemoryStore
from lingshu.kernel import Change, Engine, Horizon, Query, Rejected, Scope
from lingshu.plugins.catalog_records import Filing, Heading, file_change
from lingshu.plugins.search import builtins
from lingshu.studio.session import Session

AT = Horizon(NOW, NOW)


class PersonalRoutes(unittest.TestCase):
    def setUp(self):
        """功能名：建立独占的个人练习库。
        适用条件：合成原件。
        子功能：所有测试重新打开同一持有人的专用目录。
        不适用条件：连接真实账户。
        """
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.store = FileStore(self.home, SCOPE, create=True)
        self.engine = Engine(self.store, SCOPE, builtins("exact"))
        self.session = Session(self.store, clock=lambda: NOW)

    def write(self, *changes, at=NOW):
        """功能名：原子提交一次合成变更。
        适用条件：本地可写。
        子功能：使用真实版本前提和递增令牌。
        不适用条件：直接写入索引。
        """
        log = self.store.read()
        self.engine.submit(
            changes, expected=log.head, token=f"t{len(log.commits)}", known=at
        )
        self.head = self.store.read().head

    def find(self, **fields):
        """功能名：用工作台执行一次筛选。
        适用条件：当前配置和明确的版本。
        子功能：返回实际对外显示的编号及状态。
        不适用条件：绕过所属资料库。
        """
        return self.session.request(
            dict(
                Q,
                op="find",
                config=self.session.config,
                head=self.head,
                history=False,
                **fields,
            )
        )

    def test_exact_and_hot_addresses(self):
        """功能名：确保重复查找复用定位并重验原件。
        适用条件：不同条件在同一投影交替出现。
        子功能：逐项统计磁盘访问、热命中与空命中，确认改写后不能复用。
        不适用条件：精确计时。
        """
        self.write(*(Change("add", note=note(i)) for i in range(10)))
        with patch.object(
            originals, "_read_bytes", wraps=originals._read_bytes
        ) as read:
            result = self.engine.search("diary", Query("原文2"), AT)
            self.assertEqual([h.document.id for h in result.hits], ["m2"])
            self.assertEqual(read.call_count, 1)
            with patch("lingshu.kernel.parts._propose", side_effect=AssertionError):
                self.assertEqual(
                    self.engine.search("diary", Query("原文2"), AT), result
                )
            self.assertEqual(read.call_count, 2)
            self.assertEqual(
                self.engine.search("diary", Query("从未出现"), AT).hits, ()
            )
            self.assertEqual(read.call_count, 2)
            leaf = Path(read.call_args.args[0])
            stamp = leaf.stat()
            raw = leaf.read_bytes()
            leaf.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
            os.utime(leaf, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            with self.assertRaisesRegex(Rejected, "integrity"):
                self.engine.search("diary", Query("原文2"), AT)
            self.assertTrue(self.engine.search("diary", Query("原文4"), AT).hits)
            with self.assertRaisesRegex(Rejected, "integrity"):
                self.store.read()
            with self.assertRaisesRegex(Rejected, "integrity"):
                self.store.write(
                    (Change("add", note=note(12, occurred=NOW)),),
                    expected=self.head,
                    token="no",
                    known=NOW,
                )

    def test_rerank_as_time_moves(self):
        """功能名：真实时间前移时复用完整候选并重算分值。
        适用条件：账本未变、范围内没有新生效事件。
        子功能：核对返回内容与冷查完全相同，检查只重新构建命中项。
        不适用条件：凭上一次的前几条命中猜测整组排名。
        """
        from lingshu.kernel import parts

        self.write(*(Change("add", note=note(i)) for i in range(10)))
        query = Query("原文2")
        before = self.engine.search("diary", query, AT)
        later = NOW + timedelta(seconds=3)
        horizon = Horizon(later, later)
        with patch.object(parts, "document", wraps=parts.document) as made:
            after = self.engine.search("diary", query, horizon)
            self.assertEqual(made.call_count, 1)
        self.assertNotEqual(before.hits[0].score, after.hits[0].score)
        cold = Engine(FileStore(self.home, SCOPE), SCOPE, builtins("exact"))
        self.assertEqual(after, cold.search("diary", query, horizon))

    def test_intersection_and_opposition(self):
        """功能名：日期、会话和用途只能缩小候选。
        适用条件：反证位于另一天且不属于指定编目。
        子功能：复核两件原文及编目卡，保留冲突，损坏任一侧均不交付。
        不适用条件：把会话分类当成读权。
        """
        first = note(1)
        other = note(2, occurred=NOW - timedelta(days=1), against=("m1",))
        self.write(
            Change("add", note=first),
            Change("add", note=other),
            Change("add", note=note(3)),
        )
        self.write(
            file_change(
                SCOPE,
                "label",
                first,
                Filing(purposes=("点验",), session=Heading("a", "第一会话")),
            )
        )
        filters = dict(
            since="2026-11-09",
            through="2026-11-09",
            include={"purpose": ["点验"], "session": ["a"]},
        )
        with patch.object(
            originals, "_read_bytes", wraps=originals._read_bytes
        ) as read:
            self.assertFalse(
                self.find(filters={"include": {"purpose": ["缺失"]}})["ids"]
            )
            self.assertEqual(read.call_count, 0)
            row = self.find(filters=filters)
            self.assertEqual(row["ids"], ["m1"])
            self.assertEqual(row["ranked"], 1)
            self.assertTrue(row["review_outside"])
            self.assertEqual(row["flags"]["m1"]["use"], "review")
            self.assertFalse(row["flags"]["m1"]["readable"])
            self.assertEqual(read.call_count, 3)
            paths = [Path(call.args[0]) for call in read.call_args_list]
            self.assertEqual(self.find(filters=filters), row)
            self.assertEqual(read.call_count, 6)
            for leaf in paths:
                raw = leaf.read_bytes()
                leaf.write_bytes(raw[:-1])
                with self.assertRaisesRegex(Rejected, "integrity"):
                    self.find(filters=filters)
                leaf.write_bytes(raw)

    def test_transitive_sources_include_utterances(self):
        """功能名：覆盖共享依据、原始话语与继承。
        适用条件：仅命中最后的一个结论。
        子功能：按编号去重两条论证，追溯依据和原话，拒绝错用被撤回材料。
        不适用条件：自动采信旧结论。
        """
        self.write(
            Change("add", note=note(1), utterance="来源原话"),
            Change("add", note=note(2, paths=(("m1",),))),
            Change(
                "add",
                note=note(3, part="library", kind="claim", paths=(("m1",), ("m2",))),
            ),
            Change("add", note=note(4)),
        )
        with patch.object(
            originals, "_read_bytes", wraps=originals._read_bytes
        ) as read:
            result = self.engine.search("library", Query("原文3"), AT)
            self.assertEqual(result.hits[0].use, "ready")
            self.assertEqual(read.call_count, 4)
            self.assertEqual(len({call.args[0] for call in read.call_args_list}), 4)
        self.write(Change("withdraw", "m1"), at=NOW + timedelta(minutes=1))
        with patch.object(
            originals, "_read_bytes", wraps=originals._read_bytes
        ) as read:
            self.assertFalse(self.engine.search("library", Query("原文3"), AT).hits)
            self.assertEqual(read.call_count, 0)

    def test_revision_boundary_and_permissions(self):
        """功能名：热位置不能跨时间边界、部件或资料库。
        适用条件：已固定一天内的查询。
        子功能：切换已知时点与失效时刻，重开引擎并模拟范围失配。
        不适用条件：替宿主识别真实持有人。
        """
        end = NOW + timedelta(seconds=1)
        self.write(Change("add", note=note(1, until=end)), Change("add", note=note(2)))
        query = Query("原文1")
        self.assertTrue(self.engine.search("diary", query, AT).hits)
        with patch.object(
            originals, "_read_bytes", wraps=originals._read_bytes
        ) as read:
            self.assertFalse(self.engine.search("diary", query, Horizon(end, end)).hits)
            self.assertFalse(
                self.engine.search(
                    "diary", query, Horizon(NOW, NOW - timedelta(seconds=1))
                ).hits
            )
            isolated = Engine(self.store, SCOPE, builtins().subset(("library",)))
            self.assertEqual(isolated.search("diary", query, AT).status, "unavailable")
            self.engine.scope = Scope("trial", "other")
            with self.assertRaisesRegex(Rejected, "scope"):
                self.engine.search("diary", query, AT)
            self.assertEqual(read.call_count, 0)
        other = FileStore(self.home, SCOPE)
        other.write(
            (Change("withdraw", "m2"),), expected=self.head, token="remove", known=NOW
        )
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.find()
        self.assertFalse(
            self.session.engine("exact").search("diary", Query("原文2"), AT).hits
        )

    def test_projection_is_not_evidence(self):
        """功能名：热检索仍核对提交元数据。
        适用条件：清单不变，独立文件未变，只破坏一批的索引内容。
        子功能：仅返回另一个已核对批次的资料，相关查询与整库核对均停止交付。
        不适用条件：声称未调阅部分已核验。
        """
        self.write(Change("add", note=note(1)))
        self.write(Change("add", note=note(2)))
        self.assertTrue(self.engine.search("diary", Query("原文1"), AT).hits)
        key = self.store._cached.refs[0][0]
        with closing(sqlite3.connect(self.home / "journal.sqlite3")) as db:
            db.execute(
                "UPDATE batches SET entry=zeroblob(length(entry)) WHERE key=?", (key,)
            )
            db.commit()
        self.assertTrue(self.engine.search("diary", Query("原文2"), AT).hits)
        with self.assertRaisesRegex(Rejected, "integrity"):
            self.engine.search("diary", Query("原文1"), AT)
        with self.assertRaisesRegex(Rejected, "integrity"):
            self.store.read()

    def test_fallback_and_capacity(self):
        """功能名：核对自定义排序、默认上限和扩大上限。
        适用条件：宿主替换排序器或明确选择实例大小。
        子功能：自定义排序前校验全库，拒绝错误限额，不改变其他实例。
        不适用条件：启用跨库共享。
        """
        self.write(Change("add", note=note(1)), Change("add", note=note(2)))
        registry = builtins()
        shelf = replace(registry.readers["diary"])
        engine = Engine(self.store, SCOPE, registry.replace(shelf))
        with patch.object(
            originals, "_read_bytes", wraps=originals._read_bytes
        ) as read:
            engine.search("diary", Query("原文1"), AT)
            self.assertEqual(read.call_count, 6)
        for limit in (True, -1, 0, 64 * 1024 * 1024 + 1, 64.0):
            with self.assertRaisesRegex(Rejected, "journal_limit"):
                FileStore(self.home, SCOPE, logical_limit=limit)
        with patch("lingshu.adapters.journal.MAX_BYTES", 1):
            with self.assertRaisesRegex(Rejected, "journal_limit"):
                FileStore(self.home, SCOPE)
            self.assertEqual(
                FileStore(self.home, SCOPE, logical_limit=65536).read().head, self.head
            )

    def test_plans_match_full_read(self):
        """功能名：对照逐次完整检索。
        适用条件：同一账本在内存与文件库中按不同模式、预算、时刻查询。
        子功能：比较完整命中、状态、分值和冲突组，核对热位置容量。
        不适用条件：用性能读数证明检索准确性。
        """
        changes = tuple(Change("add", note=note(i)) for i in range(10))
        self.write(*changes)
        memory = MemoryStore(SCOPE)
        memory.write(changes, expected=memory.read().head, token="t0", known=NOW)
        for mode in ("related", "exact", "broad"):
            disk = Engine(self.store, SCOPE, builtins(mode))
            reference = Engine(memory, SCOPE, builtins(mode))
            for pos in range(40):
                phrase = ("校对原文", "文", "资料目录3", "无关", "")[pos % 5]
                query = Query(
                    phrase, pos % 9 + 1, max_bytes=10 + pos * 4, inspect=bool(pos % 2)
                )
                for date in (NOW, NOW, NOW + timedelta(seconds=1)):
                    horizon = Horizon(date, date)
                    self.assertEqual(
                        disk.search("diary", query, horizon),
                        reference.search("diary", query, horizon),
                    )
        self.assertLessEqual(len(self.store._routes.plans), 32)
