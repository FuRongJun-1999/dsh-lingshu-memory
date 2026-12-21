"""DSH 私有会话与工作台交接。"""

import json
import unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from lingshu.dsh_mcp import Channel, ManagedChannel, directory, scope_directory
from lingshu.desktop import session_for
from lingshu.kernel import Change, Note, Rejected


class PrivateDiary(unittest.TestCase):
    def setUp(self):
        """功能名：建两本独立私账。
        适用条件：临时目录中使用大小写不同的会话名。
        子功能：在其中一个会话写入陈述并保留引用。
        不适用条件：不连接日常会话。
        """
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        for name in ("a", "A"):
            folder = directory(self.home, name)
            folder.mkdir(mode=0o700)
            session_for("create", folder)
        self.a = Channel(self.home, "A", writable=True)
        self.args = {"token": "t1", "content": "青桥续接"}
        self.first = self.a.call("memory_write", self.args)
        self.ref = {"id": self.first["id"]}

    def test_studio_and_retry(self):
        """功能名：核对工具写入和工作台回读。
        适用条件：私账已有一次工具回执。
        子功能：查原话和陈述标记，重开连接验证重试与冲突。
        不适用条件：写入成功不能证明陈述属实。
        """
        studio = session_for("open", directory(self.home, "A"))
        detail = studio.request(
            {
                "op": "detail",
                "head": studio.store.read().head,
                "config": studio.config,
                **self.ref,
            }
        )
        self.assertEqual(detail["body"], self.args["content"])
        self.assertEqual(detail["card"]["origin"], "stated")
        reopened = Channel(self.home, "A", writable=True)
        self.assertEqual(
            reopened.call("memory_write", self.args), dict(self.first, duplicate=True)
        )
        with self.assertRaises(Rejected):
            reopened.call("memory_write", dict(self.args, content="改写"))

    def test_bound(self):
        """功能名：检查私账归属。
        适用条件：两个会话只有字母大小写不同。
        子功能：逐一核对查词、回读、拒绝自选会话与只读限制。
        不适用条件：不把引用当作跨会话许可。
        """
        other = Channel(self.home, "a")
        for op, params in [
            ("memory_get", self.ref),
            ("memory_read", {"query": "青桥"}),
        ]:
            self.assertEqual(other.call(op, params)["hits"], [])
            self.assertEqual(len(self.a.call(op, params)["hits"]), 1)
            with self.assertRaises(Rejected):
                other.call(op, dict(params, session="A"))
        with self.assertRaises(Rejected):
            other.call("memory_write", self.args)

    def test_no_fallback(self):
        """功能名：核对开库失败的处理。
        适用条件：会话名为空、无效或未登记。
        子功能：要求绑定失败。
        不适用条件：不代选其他会话。
        """
        for bad in ("", "../A", "unknown"):
            with self.assertRaises((Rejected, OSError)):
                Channel(self.home, bad)

    def test_archive(self):
        """功能名：核对私账归档。
        适用条件：工作台已归档工具陈述。
        子功能：原连接按号和查词都不再返回。
        不适用条件：不检查物理删除。
        """
        studio = session_for("open", directory(self.home, "A"))
        studio.engine().submit(
            (Change("archive", target=self.first["id"]),),
            expected=studio.store.read().head,
            token="archive",
            known=datetime.now(timezone.utc),
        )
        self.assertEqual(self.a.call("memory_get", self.ref)["hits"], [])
        self.assertEqual(self.a.call("memory_read", {"query": "青桥"})["hits"], [])

    def test_limit(self):
        """功能名：核对静态首屏上限。
        适用条件：六次独立提交含相同关键词。
        子功能：核对只交五条且报告截断。
        不适用条件：不检查受管续页。
        """
        for i in range(5):
            self.a.call("memory_write", dict(self.args, token=f"extra{i}"))
        result = self.a.call("memory_read", {"query": "青桥"})
        self.assertTrue(result["truncated"])
        self.assertEqual(len(result["hits"]), 5)


class PublishedDiaries(unittest.TestCase):
    def setUp(self):
        """功能名：创建私账和四种发布库。
        适用条件：五个临时会话使用同一测试根目录。
        子功能：各库以相同编号登记不同部件的原件，另写一条私账消息。
        不适用条件：不使用实际成员或授权表。
        """
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        for session in "ABCDE":
            folder = directory(self.home, session)
            folder.mkdir(mode=0o700)
            session_for("create", folder)
        self.scopes = ("public", "project:p", "self:alice", "shared:pair")
        self.studios = {}
        for scope, part, kind in zip(
            self.scopes,
            ("library", "diary", "contacts", "diary"),
            ("claim", "message", "agreement", "message"),
        ):
            folder = scope_directory(self.home, "team", scope)
            folder.mkdir(mode=0o700)
            studio = session_for("create", folder)
            self.studios[scope] = studio
            now = datetime.now(timezone.utc)
            note = Note(
                "same", part, kind, "发布", "青桥" + scope, "试验", now, "owner"
            )
            studio.engine().submit(
                (Change("add", note=note),),
                expected=studio.store.read().head,
                token="seed",
                known=now,
            )
        self.a = self.open("A", *self.scopes)
        self.a.call("memory_write", {"token": "private", "content": "青桥session"})

    def open(self, session, *scopes):
        """功能名：装配静态范围。
        适用条件：指定已建的会话与发布范围。
        子功能：每次建立固定范围连接，允许写本会话。
        不适用条件：不授予发布库写入权。
        """
        return Channel(
            self.home,
            session,
            writable=True,
            scope_home=self.home,
            domain="team",
            scopes=scopes,
        )

    def search(self, reader):
        """功能名：查找同一关键词。
        适用条件：已取得待测连接。
        子功能：调用正式读取入口并返回整份响应。
        不适用条件：不替测试筛选范围。
        """
        return reader.call("memory_read", {"query": "青桥"})

    def test_read_get_matrix(self):
        """功能名：对照检索与回读许可。
        适用条件：发布库使用相同内部编号。
        子功能：核对五类顺序、对外编号唯一性和不同许可下每个引用的读数。
        不适用条件：不检查授权动态变更。
        """
        rows = self.search(self.a)["hits"]
        self.assertEqual(
            [h["scope"] for h in rows],
            ["session", "shared", "project", "public", "self"],
        )
        self.assertEqual(len({r["id"] for r in rows}), 5)
        self.assertEqual({h["part"] for h in rows}, {"diary", "library", "contacts"})
        for reader, expected in [
            (self.a, {"session", "shared", "project", "public", "self"}),
            (self.open("B", "public", "project:p"), {"project", "public"}),
            (self.open("C", "public", "shared:pair"), {"shared", "public"}),
            (self.open("D", "public"), {"public"}),
            (Channel(self.home, "E"), set()),
            (self.open("B", "public"), {"public"}),
            (self.open("C", "self:alice"), {"self"}),
        ]:
            self.assertEqual(
                {r["scope"] for r in self.search(reader)["hits"]}, expected
            )
            for row in rows:
                actual = reader.call("memory_get", {"id": row["id"]})["hits"]
                self.assertEqual(actual, [row] if row["scope"] in expected else [])
        self.assertFalse(self.a.call("memory_get", {"id": "same"})["hits"])

    def test_scopes_do_not_expand_writes_or_query_parameters(self):
        """功能名：确认发布范围不改变私库写入。
        适用条件：私账和四类发布库都有命中。
        子功能：拒绝工具选范围，核对私账新增后普通查询继续轮取且发布库未变。
        不适用条件：不要求按相关度排序时每类都有首屏名额。
        """
        for name, args in [
            ("memory_write", {"token": "bad", "content": "青桥"}),
            ("memory_read", {"query": "青桥"}),
            ("memory_get", {"id": "same"}),
        ]:
            with self.assertRaises(Rejected):
                self.a.call(name, dict(args, scope="public"))
        for i in range(7):
            self.a.call("memory_write", {"token": f"t{i}", "content": "青桥新增"})
        out = self.search(self.a)
        self.assertTrue(out["truncated"])
        self.assertEqual(len({h["scope"] for h in out["hits"]}), 5)
        self.assertEqual(len(self.search(self.open("D", "public"))["hits"]), 1)

    def test_cross_domain_and_invalid_bindings(self):
        """功能名：核对静态范围绑定。
        适用条件：两个域都有同名发布范围。
        子功能：检查分域读取和重复、无效、过多或缺库的范围声明。
        不适用条件：不处理真实账户认证。
        """
        p = scope_directory(self.home, "outside", "public")
        p.mkdir(mode=0o700)
        session_for("create", p)
        e = Channel(
            self.home, "E", scope_home=self.home, domain="outside", scopes=("public",)
        )
        self.assertFalse(self.search(e)["hits"])
        for scopes in [
            ("public", "public"),
            ("session:A",),
            ("shared:",),
            ("public:a",),
            ("self:../a",),
            ("public",) * 9,
        ]:
            with self.assertRaises(Rejected):
                self.open("A", *scopes)
        with self.assertRaises((Rejected, OSError)):
            self.open("A", "public", "project:missing")

    def test_publisher_archive_hides_prior_reference(self):
        """功能名：核对发布库归档。
        适用条件：读者已持有一份可回读引用。
        子功能：发布者归档后再查词及回读，均不得返回。
        不适用条件：不主动清除已收到的副本。
        """
        d = self.open("D", "public")
        row = self.search(d)["hits"][0]
        studio = self.studios["public"]
        studio.engine().submit(
            (Change("archive", target="same"),),
            expected=studio.store.read().head,
            token="hide",
            known=datetime.now(timezone.utc),
        )
        self.assertFalse(self.search(d)["hits"])
        self.assertFalse(d.call("memory_get", {"id": row["id"]})["hits"])


class ManagedReads(unittest.TestCase):
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    first = {"A": "apsgir", "B": "bpsgir", "C": "gir", "E": "v"}
    second = {"A": "apsgi", "B": "bgi", "C": "gi", "D": "pgi", "E": "v"}

    def setUp(self):
        """功能名：准备两个时点的授权试验。
        适用条件：隔离目录和可控时钟。
        子功能：分账户与会话建库并写入首版成员、撤回表和标记原件。
        不适用条件：不读取真实身份或历史材料。
        """
        self.clock = self.enterContext(patch("lingshu.dsh_mcp.datetime"))
        self.clock.now.return_value = self.t0
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        for account, sessions in (("U", "ABCD"), ("V", "E")):
            root = self.home / account
            root.mkdir(mode=0o700)
            for session in sessions:
                folder = directory(root, session)
                folder.mkdir(mode=0o700)
                studio = session_for("create", folder)
                if session in "ABE":
                    marker = {"A": "a", "B": "b", "E": "v"}[session]
                    self.seed(studio, marker, "dsh-" + folder.name)
        for scope, markers in (
            ("project:Q", ""),
            ("public", "grh"),
            ("project:P", "p"),
            ("shared:pair", "s"),
            ("self:one", "i"),
        ):
            folder = scope_directory(self.home / "U", "U", scope)
            folder.mkdir(mode=0o700)
            studio = session_for("create", folder)
            if markers:
                self.seed(studio, markers, "author")
        self.table = dict(
            account="U",
            revision=1,
            status="current",
            sessions=dict.fromkeys("ABC", "one"),
            public=True,
            identities=["one"],
            projects={"P": ["A", "B"], "Q": ["C"]},
            shares={"pair": ["A", "B"]},
            withdrawn={},
        )
        self.publish()
        v = dict(
            self.table,
            account="V",
            sessions={"E": "two"},
            public=False,
            identities=[],
            projects={},
            shares={},
        )
        (self.home / "V" / "read-access.json").write_bytes(json.dumps(v).encode())

    def seed(self, studio, markers, source):
        """功能名：合成矩阵原件。适用条件：独立临时目录。子功能：同关键词不同标记。不适用条件：不接真实会话。"""
        changes = []
        for k in markers:
            private = source.startswith("dsh-")
            note = Note(
                k,
                "diary" if private else "library",
                "message" if private else "claim",
                k,
                "样本" + k,
                "矩阵",
                self.t0,
                "legacy-" + "a" * 64 if k == "h" else source,
            )
            changes.append(Change("add", note=note))
        studio.engine().submit(
            tuple(changes),
            expected=studio.store.read().head,
            token="seed",
            known=self.t0,
        )

    def publish(self):
        """功能名：替换授权。适用条件：本机合成表。子功能：完整替换。不适用条件：不模拟身份认证。"""
        path = self.home / "U" / "read-access.json"
        temp = path.with_suffix(".new")
        temp.write_bytes(json.dumps(self.table).encode())
        temp.replace(path)

    def advance(self):
        """功能名：切到第二时点。适用条件：矩阵初态。子功能：新增 D、移除 B 的两项资格、撤回 r。不适用条件：不依赖离线归档。"""
        self.clock.now.return_value = self.t0 + timedelta(minutes=5)
        self.table["sessions"]["D"] = "one"
        self.table.update(
            revision=2,
            projects={"P": ["A", "D"], "Q": ["C"]},
            shares={"pair": ["A"]},
            withdrawn={"public": ["r"]},
        )
        self.publish()

    def reader(self, session):
        """功能名：开独立通道。适用条件：矩阵会话。子功能：映射账户和主体。不适用条件：不共享连接。"""
        account, subject = ("V", "two") if session == "E" else ("U", "one")
        return ManagedChannel(self.home / account, session, account, subject)

    def rows(self, reader, history=False):
        """功能名：完整调阅。适用条件：已绑定会话。子功能：逐页取完并核对标识。不适用条件：不判定知识真假。"""
        args = {"query": "样本"}
        if history:
            args.update(valid_at=self.t0.isoformat(), known_by=self.t0.isoformat())
        result = reader.call("memory_history" if history else "memory_read", args)
        self.assertEqual(result["use"], "reference_only")
        rows = result["hits"]
        if result["truncated"]:
            page = reader.call("memory_next", {"cursor": result["cursor"]})
            self.assertFalse(page["truncated"])
            rows += page["hits"]
        return rows

    def test_two_time_matrix_and_all_known_references(self):
        """功能名：逐项核对授权变更前后能读的原件。
        适用条件：两个时点使用各自预设的可见集合。
        子功能：对照普通、历史、重建连接和逐号回读，包含新增会话与撤回。
        不适用条件：不检验编目排序。
        """
        readers = {s: self.reader(s) for s in self.first}
        refs = {}
        for expected in (self.first, self.second):
            if expected is self.second:
                self.advance()
                readers["D"] = self.reader("D")
            for session, ids in expected.items():
                reader = readers[session]
                rows = self.rows(reader)
                self.assertCountEqual(
                    [r["content"] for r in rows], ["样本" + k for k in ids]
                )
                refs.update((r["content"][-1], r["id"]) for r in rows)
                self.assertEqual(rows, self.rows(reader, True))
                self.assertEqual(rows, self.rows(self.reader(session)))
            for session, ids in expected.items():
                for k, ref in refs.items():
                    rows = readers[session].call("memory_get", {"id": ref})["hits"]
                    self.assertEqual(
                        [r["content"] for r in rows], ["样本" + k] if k in ids else []
                    )

    def test_indexed_rank_across_scopes_rechecks_the_originals(self):
        """功能名：核对同一句在原文和多库别名中同时出现的交付顺序。
        适用条件：五个可读范围有六件合成原件，第一时点仅一件正文命中，其后给另外五件编目。
        子功能：比较正文和索引检索，复核翻页、历史时点、撤回与成员变更后的结果。
        不适用条件：不把别名当成原话，不用这次排序推断跨库事务或事实真伪。
        """
        from lingshu.plugins.catalog_records import Filing, file_change

        home = self.home / "U"
        filed = self.t0 + timedelta(seconds=2)
        self.clock.now.return_value = filed
        query = {"query": "样本r"}
        for scope, key in (
            ("session:A", "a"),
            ("shared:pair", "s"),
            ("project:P", "p"),
            ("public", "g"),
            ("self:one", "i"),
        ):
            folder = (
                directory(home, "A")
                if scope == "session:A"
                else scope_directory(home, "U", scope)
            )
            studio = session_for("open", folder)
            ledger = studio.store.read()
            note = next(c.note for c in ledger.commits[0].changes if c.note.id == key)
            alias = Filing(aliases=(query["query"],))
            change = file_change(studio.store.scope, "slip-" + key, note, alias)
            studio.engine().submit((change,), expected=ledger.head, token="file", known=filed)

        literal = self.reader("A").call("memory_read", query)["hits"]
        self.assertEqual([r["content"] for r in literal], ["样本r"])
        reader = ManagedChannel(home, "A", "U", "one", indexed=True)
        before = dict(query, valid_at=self.t0.isoformat(), known_by=self.t0.isoformat())
        self.assertEqual(reader.call("memory_history", before)["hits"], literal)
        page = reader.call("memory_read", query)
        self.assertTrue(page["truncated"])
        self.assertEqual(page["hits"][0], literal[0])
        tail = reader.call("memory_next", {"cursor": page["cursor"]})
        self.assertFalse(tail["truncated"])
        self.assertEqual(
            [r["content"] for r in page["hits"] + tail["hits"]],
            ["样本" + key for key in "raspig"],
        )
        cursor = reader.call("memory_read", query)["cursor"]
        self.advance()
        with self.assertRaises(Rejected):
            reader.call("memory_next", {"cursor": cursor})
        self.assertFalse(reader.call("memory_get", {"id": literal[0]["id"]})["hits"])
        self.assertFalse(reader.call("memory_history", before)["hits"])
        self.assertEqual(
            [r["content"] for r in reader.call("memory_read", query)["hits"]],
            ["样本" + key for key in "aspgi"],
        )
        other = ManagedChannel(home, "B", "U", "one", indexed=True)
        self.assertEqual(
            [r["content"] for r in other.call("memory_read", query)["hits"]],
            ["样本g", "样本i"],
        )

    def test_connection_cache_follows_current_grant(self):
        """功能名：核对授权变化和暂不可用时的续页与索引。
        适用条件：受管通道已在旧授权下查到多页资料并建立线索索引。
        子功能：授权版本变更、查权失败都释放旧查询，原授权恢复后须重新检索。
        不适用条件：只检查本次连接的引用与继续读取资格，不验证物理擦除。
        """
        import gc
        from weakref import WeakSet

        from lingshu.plugins.cue_index import CueIndex

        indexes = WeakSet()
        build = CueIndex.__init__

        def observe(index, records, **options):
            """功能名：跟踪本次建表。适用条件：本测试的索引正常初始化。
            子功能：使用原建表函数，仅保留弱引用。不适用条件：不读取或复制检索内容。
            """
            build(index, records, **options)
            indexes.add(index)

        for change in ("revision", "unavailable"):
            with self.subTest(change=change):
                reader = ManagedChannel(
                    self.home / "U", "A", "U", "one", indexed=True
                )
                with patch.object(CueIndex, "__init__", observe):
                    page = reader.call("memory_read", {"query": "样本"})
                cursor, hit = page["cursor"], page["hits"][0]
                self.assertIn(cursor, reader.pages)
                self.assertTrue(indexes)
                if change == "revision":
                    self.table["revision"] += 1
                    self.publish()
                    reader.call("memory_get", {"id": hit["id"]})
                else:
                    with (
                        patch("lingshu.dsh_mcp.current", side_effect=OSError),
                        self.assertRaises(OSError),
                    ):
                        reader.call("memory_get", {"id": hit["id"]})
                self.assertFalse(reader.pages)
                gc.collect()
                self.assertFalse(indexes)
                with self.assertRaises(Rejected):
                    reader.call("memory_next", {"cursor": cursor})
                self.assertCountEqual(self.rows(reader), self.rows(self.reader("A")))

    def test_expired_pages_are_dropped_on_the_next_access_check(self):
        """功能名：区分到期查询与仍有效的下一页。
        适用条件：同一连接相隔三十秒发出两次查询，授权表未变。
        子功能：六十秒处普通回读触发清理，第二个句柄还能继续且只能使用一次。
        不适用条件：没有后台计时器，不保证空闲连接在到期瞬间释放内存。
        """
        reader = self.reader("A")
        with patch("lingshu.dsh_mcp.monotonic") as clock:
            clock.return_value = 0
            first = reader.call("memory_read", {"query": "样本"})
            clock.return_value = 30
            second = reader.call("memory_read", {"query": "样本"})
            clock.return_value = 60
            reader.call("memory_get", {"id": first["hits"][0]["id"]})
            self.assertEqual(set(reader.pages), {second["cursor"]})
            more = {"cursor": second["cursor"]}
            self.assertEqual(len(reader.call("memory_next", more)["hits"]), 1)
            with self.assertRaises(Rejected):
                reader.call("memory_next", more)

    def test_managed_reads_are_independent_of_static_setup(self):
        """功能名：确认受管通道不经过静态通道的装配或写入分支。
        适用条件：当前授权表已生效，静态通道构造器和处理器均不可用。
        子功能：读完两页结果，核对受管通道保持只读且没有静态写入依赖。
        不适用条件：仍需本次授权和实际账本，不能在缺库时当作空查找。
        """
        with (
            patch.object(Channel, "__init__", side_effect=AssertionError),
            patch.object(Channel, "call", side_effect=AssertionError),
        ):
            reader = self.reader("A")
            self.assertIs(reader.writable, False)
            self.assertEqual(len(self.rows(reader)), 6)
            with self.assertRaises(Rejected):
                reader.call("memory_write", {"token": "test", "content": "样本"})

    def test_revocation_during_query_and_stale_cursor(self):
        """功能名：阻止交付过程中跨过授权变更。
        适用条件：已有上一页，在下一次复验快照时授权发生变化。
        子功能：暂缓本次交付，清空旧句柄和暂存索引，不为失败页面发下一页。
        不适用条件：不撤销此前已被允许交付的原件。
        """
        reader = self.reader("B")
        args = {"query": "样本"}
        page = reader.call("memory_read", args)
        cursor = {"cursor": page["cursor"]}
        with self.assertRaises(Rejected):
            self.reader("A").call("memory_next", cursor)
        validate = reader.engine.validate

        def revoke(view):
            """功能名：在检查时换版。适用条件：合成授权的第一时点。
            子功能：先复验原快照，再切到第二时点。不适用条件：不改变源日记。
            """
            validate(view)
            self.advance()

        with (
            patch.object(reader.engine, "validate", revoke),
            self.assertRaisesRegex(Rejected, "stale_access"),
        ):
            reader.call("memory_read", args)
        self.assertFalse(reader.pages)
        with self.assertRaises(Rejected):
            reader.call("memory_next", cursor)
        self.assertEqual(len(self.rows(reader)), 3)

    def test_unknown_and_rollback_do_not_inherit_authority(self):
        """功能名：核对受管连接见过的授权版本。
        适用条件：账户、主体或会话不符，或授权表后来失效。
        子功能：拒绝未绑定对象、版本倒退、同版改写和无效成员。
        不适用条件：不保证进程重启后仍识别旧版表。
        """
        reader = self.reader("A")
        original = json.loads(json.dumps(self.table))
        for account, subject, session in (
            ("V", "one", "A"),
            ("U", "two", "A"),
            ("U", "one", "D"),
        ):
            with self.assertRaises(Rejected):
                ManagedChannel(self.home / "U", session, account, subject)
        self.advance()
        self.assertEqual(len(self.rows(reader)), 5)
        for bad in (
            original,
            dict(self.table, status="pending"),
            dict(self.table, revision=2, withdrawn={}),
            dict(self.table, revision=3, shares={"pair": ["X"]}),
        ):
            self.table = bad
            self.publish()
            with self.assertRaises(Rejected):
                self.rows(reader)

    def test_managed_scope_is_not_a_tool_parameter(self):
        """功能名：检查受管模式的请求范围。
        适用条件：宿主已指定主体与会话。
        子功能：拒绝静态开库、自选账号、工具写入及未来历史查询。
        不适用条件：不认证账号凭据。
        """
        with self.assertRaisesRegex(Rejected, "managed_access_required"):
            Channel(self.home / "U", "B")
        reader = self.reader("B")
        for name, args in (
            ("memory_read", dict(query="样本", account="V")),
            ("memory_write", dict(token="t", content="x")),
            (
                "memory_history",
                dict(
                    query="样本",
                    valid_at="2090-01-01T00:00:00Z",
                    known_by=self.t0.isoformat(),
                ),
            ),
        ):
            with self.assertRaises(Rejected):
                reader.call(name, args)

    def test_decision_exclusions_and_dependent_claim(self):
        """功能名：核对撤回沿引用生效。
        适用条件：发布库含不全、到期、争议及依赖原件的说法。
        子功能：检查首轮过滤和撤回后的历史读数，保留只归档记录。
        不适用条件：不按文本相关度补回失去依据的结论。
        """
        self.clock.now.return_value = self.t0 + timedelta(seconds=3)
        studio = session_for("open", scope_directory(self.home / "U", "U", "public"))

        def claim(id, **kw):
            """功能名：构造一项发布库变更。
            适用条件：给出合成编号和待测属性。
            子功能：用相同时间和来源建立不同条件的主张。
            不适用条件：不自行提交。
            """
            return Change(
                "add",
                note=Note(
                    id,
                    "library",
                    "claim",
                    id,
                    "样本" + id,
                    "矩阵",
                    self.t0,
                    "author",
                    **kw,
                ),
            )

        studio.engine().submit(
            (
                claim("uncertain", complete=False),
                claim("expired", until=self.t0 + timedelta(seconds=2)),
                claim("disputed"),
                claim("objection", against=("disputed",)),
                claim("derived", paths=(("r",),)),
            ),
            expected=studio.store.read().head,
            token="quality",
            known=self.t0,
        )
        reader = self.reader("C")
        before = self.rows(reader)
        self.assertCountEqual(
            [r["content"] for r in before],
            ["样本" + k for k in ("g", "i", "r", "derived")],
        )
        self.advance()
        self.assertCountEqual(
            [r["content"] for r in self.rows(reader, True)], ["样本g", "样本i"]
        )
        self.assertTrue(studio.store.read().commits[0].changes[-1].note.archive_only)
