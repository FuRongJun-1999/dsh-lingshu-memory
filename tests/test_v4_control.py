"""跨工作台、请求重放和字节预算对照。"""
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from lingshu.adapters.instance import catalog, open_instance
from lingshu.kernel import Change, Engine, Horizon, Note, Query, Rejected, parts
from lingshu.kernel.ledger import canonical
from lingshu.persona import Persona
from lingshu.studio.session import Session


class PersonalMcpConfigurationTests(TestCase):
    def test_print_config_failure_stage(self):
        """功能名：定位配置生成在哪一步停止。
        适用条件：合成个人库、确定范围与原锚点，模拟支持的 SDK 版本。
        子功能：核对三种配置、预算边界、错误范围及异库锚点，失败不输出配置或私有值。
        不适用条件：证明真实宿主加载、恢复历史或通过认证。
        """
        from contextlib import redirect_stderr, redirect_stdout
        from io import StringIO
        import json
        import tempfile
        import tomllib

        from lingshu import codex_mcp
        from lingshu.adapters.journal import FileStore
        from lingshu.kernel import Scope

        with tempfile.TemporaryDirectory() as lab:
            path = Path(lab) / "private-data"
            scope = Scope("project-one", "reader-one")
            head = FileStore(path, scope, create=True).read().head
            other = FileStore(Path(lab) / "other", Scope("b", "c"), create=True).read().head
            self.assertNotEqual(head, other)
            before = (path / "journal.json").read_bytes()
            for fmt, parse, key in (
                ("toml", tomllib.loads, "mcp_servers"),
                ("mcpServers", json.loads, "mcpServers"),
                ("vscode", json.loads, "servers"),
            ):
                for opts, message in (
                    ([], ""),
                    (["--bytes", "256"], ""),
                    (["--bytes", "65536"], ""),
                    (["--bytes", "255"], "--bytes"),
                    (["--bytes", "65537"], "--bytes"),
                    (["--event", " "], "--event"),
                    (["--evidence-pack", "--bytes", "1023"], "1024"),
                    (["--project", "wrong-project"], "--project"),
                    (["--owner", "someone"], "--owner"),
                    (["--checkpoint", other], "保留原 --checkpoint"),
                ):
                    argv = [
                        "config", "--print-config", "--format", fmt,
                        "--workspace", str(path), "--event", "private-event",
                        "--project", "project-one", "--owner", "reader-one",
                        "--checkpoint", head, *opts,
                    ]
                    out, err = StringIO(), StringIO()
                    with (
                        self.subTest(fmt=fmt, options=opts),
                        patch("sys.argv", argv),
                        patch.object(codex_mcp, "version", return_value="2.4.1"),
                        redirect_stdout(out),
                        redirect_stderr(err),
                    ):
                        if message:
                            with self.assertRaises(SystemExit) as raised:
                                codex_mcp.main()
                            self.assertEqual(raised.exception.code, 2)
                            self.assertFalse(out.getvalue())
                            self.assertIn(message, err.getvalue().splitlines()[-1])
                            for value in (head, other, "private-event", str(path),
                                          "wrong-project", "someone"):
                                self.assertNotIn(value, err.getvalue())
                        else:
                            self.assertEqual(codex_mcp.main(), 0)
                            server, = parse(out.getvalue())[key].values()
                            self.assertIn(head, server["args"])
                    self.assertEqual((path / "journal.json").read_bytes(), before)


class ControlTests(TestCase):
    def setUp(self):
        """功能名：准备两个独立端口。适用条件：临时新实例。
        子功能：打开一个桌面和一个服务连接。不适用条件：不访问个人工作台。
        """
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.host = Persona(open_instance(self.root, create=True))
        self.desk = self.session()
        self.who = self.host.agent("identity", dict(task="演示"))["conversation"]
        self.data = dict(conversation=self.who, title="雨雪约定", content="改到北门集合", request_id="post1")

    def session(self):
        """功能名：独立打开工作台。适用条件：已有实例。
        子功能：另建真实文件连接。不适用条件：不复用缓存。
        """
        store = open_instance(self.root)
        return Session(store, persona=Persona(store))

    def test_independent_sources_and_reading_limits(self):
        """功能名：核对原始记录与派生材料的独立排名。适用条件：同一部件内精确标题挤占正文。
        子功能：固定条数、字节、跨工作、会话隔离、撤回重查和主动查总结。不适用条件：不验证模型作答。
        """
        self.host.switch("full", 0)
        other = self.host.agent("identity", dict(task="别的工作"))["conversation"]
        peer = self.host.agent("identity", dict(task="演示", resume=True))["conversation"]
        data = dict(conversation=self.who, title="观察记录", part="library", content="封签在蓝箱里。")
        private = self.host.agent("remember", dict(data, area="session"))["id"]
        rid = self.host.agent("remember", data)["id"]
        query = dict(conversation=peer, query="蓝箱", limit=1)
        before = self.host.agent("recall", query)
        original, = before["items"]
        self.assertEqual((original["id"], original["channel"]), (rid, "raw"))
        self.assertFalse(before["coverage_certified"])
        self.assertIn("猜测", before["reading_policy"])
        cards = set()
        for n in range(4):
            item = self.host.agent("reflect", dict(conversation=peer, title="蓝箱", basis=[rid],
                                   content=f"蓝箱交接方式{n}", condition="核验封签"))
            cards.add(item["id"])
        after = self.host.agent("recall", query)
        self.assertEqual(after["items"], before["items"])
        self.assertIn("budget_truncated", after["coverage_gaps"])
        both = self.host.agent("recall", dict(query, limit=2))
        self.assertEqual([i["channel"] for i in both["items"]], ["raw", "derived"])
        self.assertIn(both["items"][1]["id"], cards)
        self.assertEqual(both["items"][1]["basis"], [rid])
        self.assertNotIn("raw_not_included", both["coverage_gaps"])
        for channel, expected in (("raw", {rid}), ("derived", cards)):
            found = self.host.agent("recall", dict(query, channel=channel, limit=8))
            self.assertEqual({i["id"] for i in found["items"]}, expected)
            self.assertFalse(found["truncated"])
        with self.assertRaises(Rejected):
            self.host.agent("recall", dict(query, channel="private"))
        hidden = self.host.agent("recall", dict(query, conversation=other))
        self.assertIn("raw_not_included", hidden["coverage_gaps"])
        self.assertEqual(hidden["items"][0]["basis"], [])
        self.assertNotIn(rid, canonical(hidden))
        self.assertNotIn(private, canonical(hidden))
        self.assertEqual(after["scope"], "current")
        self.assertEqual(self.host.agent("recall", dict(query, conversation=other, cross=True)),
                         dict(after, scope="cross"))
        size = len(canonical(both).encode())
        for budget in (256, 512, size - 1, size, 65536):
            result = self.host.agent("recall", dict(query, limit=2, budget=budget))
            self.assertLessEqual(len(canonical(result).encode()), budget)
            if budget == size:
                self.assertEqual(result, both)
            if budget == size - 1:
                self.assertEqual(result["items"], [original])
        self.host.agent("forget", dict(conversation=self.who, target=rid))
        self.assertEqual(self.host.agent("recall", query)["items"], [])
        self.assertEqual(self.host.agent("recall", dict(query, conversation=other))["items"], [])

    def test_current_reviewed_title_survives_raw_priority(self):
        """功能名：精确找回已核实的现行条目。适用条件：标题与来源正文部分重合，条目已有新版。
        子功能：核对精确题名、限取一条、只看原始材料以及历史原件。不适用条件：不提升待核总结。
        """
        from dataclasses import replace

        now = datetime.now(UTC)
        store = self.host.store
        original = Note("basis", "diary", "message", "展厅原件", "展厅交接清单", "交接", now, "receipt")
        claim = Note("v1", "library", "claim", "展厅登记规则", "先查封签。", "交接", now,
                     "handbook", paths=((original.id,),))
        updated = replace(claim, id="v2", body="由两人查封签。")
        for edit in (Change("add", note=original), Change("add", note=claim),
                     Change("correct", claim.id, updated)):
            store.write((edit,), expected=store.read().head, token=edit.note.id, known=now)
        ask = dict(conversation=self.who, query=claim.title)
        rows = self.host.agent("recall", ask)["items"]
        self.assertEqual([row["id"] for row in rows], ["v2", "basis"])
        self.assertEqual(rows[0]["use"], "ready")
        one = self.host.agent("recall", dict(ask, limit=1))
        self.assertEqual(one["items"], [rows[0]])
        self.assertIn("raw_not_included", one["coverage_gaps"])
        raw = self.host.agent("recall", dict(ask, channel="raw"))
        self.assertEqual(raw["items"], [rows[1]])

    def test_word_score_stays_inside_the_eligible_pool(self):
        """功能名：核对英文多词检索。适用条件：同一词组在原文与无关词片中的竞争。
        子功能：完整单词优先，题名精确匹配不变，中文和混合查询保持原关联分值。
        不适用条件：不据模拟材料推断真实问答准确率。
        """
        from lingshu.kernel.parts import Document
        from lingshu.plugins.term_search import anchored, word_anchored

        now = datetime.now(UTC)
        rows = tuple(Document(key, "message", title, body, "exhibit", (), now, None, "normal")
                     for key, title, body in (
                         ("whole", "Note", "I placed the cedar box in storage."),
                         ("partial", "Note", "Cedarwood boxes, cedarwood boxes."),
                         ("exact", "cedar box", "Different item.")))
        for q in ("单词检索", "cedar 蓝箱", "cedar"):
            self.assertEqual(anchored(q, rows, now), word_anchored(q, rows, now))
        scores = {m.id: m.score for m in word_anchored("cedar box", rows, now)}
        self.assertGreater(scores["exact"], scores["whole"])
        self.assertGreater(scores["whole"], scores["partial"])
        self.assertEqual(word_anchored("zzzz yyyy", rows, now), anchored("zzzz yyyy", rows, now))

    def test_unattributed_history_is_not_a_human_receipt(self):
        """功能名：区分旧原件和本机操作回执。适用条件：实例中同时存在两类记忆。
        子功能：核对重开后的工作台与检索来源，拒绝把未知回执标成人工。
        不适用条件：不依据历史文字或程序名推断当年的实际执行人。
        """
        now = datetime.now(UTC)
        store = self.host.store
        prior = Note("earlier", "diary", "message", "旧交接", "核对回单", "交接", now, "receipt")
        store.write((Change("add", note=prior),), expected=store.read().head, token="legacy", known=now)
        self.host.switch("full", 0)
        rid = self.host.agent("remember", self.data)["id"]
        reopened = Persona(open_instance(self.root))
        entries = reopened.dashboard()["records"]
        self.assertEqual({row["id"]: row["actor"] for row in entries},
                         {prior.id: "local", rid: "automatic"})
        entry, = reopened.agent("recall", dict(conversation=self.who, query="旧交接"))["items"]
        self.assertEqual((entry["id"], entry["task"]), (prior.id, "本机记录"))
        with catalog(store, write=True) as db:
            db.execute("UPDATE requests SET actor='human' WHERE id=?", (rid,))
        with self.assertRaisesRegex(Rejected, "integrity"):
            reopened.dashboard()

    def test_transcribed_date_and_authority(self):
        """功能名：核对来源日期与操作者。适用条件：用户审批前后、AI 重试与重开。
        子功能：拒绝自称人工、伪签章和错误日期，保留资料原日期，不影响记账时点。
        不适用条件：不以日期认证内容或替人批准。
        """
        data = dict(self.data, source_date="2000-02-29")
        for day in ("1999-02-29", "2020-W01-7", "2020-1-1", 1, None):
            with self.assertRaises(Rejected):
                self.host.agent("remember", dict(data, source_date=day))
        for field in ("actor", "approved", "reviewers", "reviewed_by", "grant", "mode", "signature"):
            with self.assertRaises(Rejected):
                self.host.agent("remember", dict(data, **{field: "human"}))
        for op in ("approve", "decide", "switch", "review_decide", "verify"):
            with self.assertRaises(Rejected):
                self.host.agent(op, {"conversation": self.who})
        self.assertEqual(self.host.dashboard()["pending"], [])
        req = self.host.agent("remember", data)
        pending, = self.host.dashboard()["pending"]
        self.assertEqual(pending["data"]["source_date"], "2000-02-29")
        self.host.switch("full", 0)
        self.assertEqual(self.host.agent("remember", data), req)
        self.assertFalse(self.host.dashboard()["records"])
        self.host.batch([pending], True)
        self.assertEqual(self.host.dashboard()["records"][0]["actor"], "approved")
        ask = dict(conversation=self.who, query="雨雪")
        original, = self.host.agent("recall", ask)["items"]
        self.assertEqual(original["source_date"], "2000-02-29")
        self.assertNotEqual(original["occurred"][:10], original["source_date"])
        self.host.agent("update_memory", dict(conversation=self.who, target=req["id"],
                        title="雨雪约定", content="改去西门"))
        reopened = Persona(open_instance(self.root))
        self.assertEqual(reopened.dashboard()["records"][0]["actor"], "automatic")
        latest, = reopened.agent("recall", ask)["items"]
        self.assertEqual(latest["source_date"], original["source_date"])
        self.assertEqual(latest["occurred"], original["occurred"])

    def test_pause_all_ports_disable_and_restart(self):
        """功能名：暂停覆盖现有和新开服务。适用条件：另一个窗口持有旧设置版次。
        子功能：阻断读写、禁用部件和发证，恢复后资料仍在。不适用条件：不声称终止外部进程。
        """
        second = self.session()
        active = list(self.desk.enabled)
        self.host.switch("full", 0)
        rid = self.host.agent("remember", self.data)["id"]
        self.desk.request(dict(op="configure", paused=True, enabled=active, config=self.desk.config))
        with self.assertRaisesRegex(Rejected, "stale_settings"):
            second.request(dict(op="configure", paused=False, enabled=active, config=second.config))
        self.assertTrue(self.session().request(dict(op="state"))["paused"])
        for host in (self.host, Persona(open_instance(self.root))):
            for tool, args in (("identity", dict(task="新工作")), ("remember", self.data),
                               ("recall", dict(conversation=self.who, query="北门"))):
                with self.assertRaisesRegex(Rejected, "paused"):
                    host.agent(tool, args)
        # 恢复不能夹带范围变更，须先恢复同一份设置，再进行单独更改。
        with self.assertRaisesRegex(Rejected, "paused"):
            self.desk.request(dict(op="configure", paused=False, enabled=["library"], config=self.desk.config))
        self.assertTrue(self.session().request(dict(op="state"))["paused"])
        self.desk.request(dict(op="configure", paused=False, enabled=active, config=self.desk.config))
        self.desk.request(dict(op="configure", paused=False, enabled=["library"], config=self.desk.config))
        lookup = dict(conversation=self.who, query="北门")
        self.assertFalse(self.host.agent("recall", lookup)["items"])
        with self.assertRaisesRegex(Rejected, "disabled"):
            self.host.agent("remember", dict(self.data, request_id="post2"))
        with self.assertRaisesRegex(Rejected, "stale_target"):
            self.host.agent("forget", dict(conversation=self.who, target=rid))
        with self.assertRaisesRegex(Rejected, "stale_basis"):
            self.host.agent("reflect", dict(conversation=self.who, title="北门经验", content="走北门",
                                            condition="雨雪", basis=[rid]))
        self.desk.request(dict(op="configure", paused=False, enabled=active, config=self.desk.config))
        self.assertEqual(self.host.agent("recall", lookup)["items"][0]["id"], rid)

    def test_chinese_terms_and_task_gaps(self):
        """功能名：对照新旧检索的中文分词和任务缺口。适用条件：同一账本，先单工作再添加其它工作。
        子功能：比较原排序、预算不足、完全无匹配及跨工作私有数据。不适用条件：不通过扩大范围填满结果。
        """
        self.host.switch("full", 0)
        for title, body in (("临时会场", "在Ｃ区北门等候，遇雨改到大厅"),
                            ("北门", "确认等候时间"), ("图书借阅", "周二归还")):
            self.host.agent("remember", dict(conversation=self.who, title=title, content=body))
        engine = Engine(self.host.store, self.host.store.scope, self.host.engine.registry)
        now = datetime.now(UTC)
        for phrase in ("北门", "北门等候", "Ｃ区", "c区", "遇雨", "图书借阅"):
            with self.subTest(phrase=phrase):
                old = engine.search("diary", Query(phrase, 8, 262144, inspect=True), Horizon(now, now))
                new = self.host.agent("recall", dict(conversation=self.who, query=phrase))
                self.assertTrue(old.hits)
                self.assertEqual([h.document.id for h in old.hits], [r["id"] for r in new["items"]])
        other = self.host.agent("identity", dict(task="独立项目"))["conversation"]
        self.host.agent("remember", dict(conversation=other, title="验收口令", content="隐含甲", area="session"))
        self.host.agent("remember", dict(conversation=other, title="验收口令", content="丁" * 600))
        ask = dict(conversation=self.who, query="验收口令")
        self.assertEqual(self.host.agent("recall", ask), dict(status="unknown", items=[], truncated=False, scope="current"))
        self.assertEqual(self.host.agent("recall", dict(ask, cross=True, budget=256)),
                         dict(status="budget", items=[], truncated=True, scope="cross"))
        returned = self.host.agent("recall", dict(ask, cross=True))
        self.assertEqual([r["content"] for r in returned["items"]], ["丁" * 600])

    def test_large_equal_sized_windows(self):
        """功能名：核对大集合的重复查阅与换窗。适用条件：两个等大的范围只差一条私有内容。
        子功能：检验同窗复用、交替查阅、跨查和变更后的重排。不适用条件：不以命中缓存代替原件检查。
        """
        self.host.switch("full", 0)
        a = self.who
        b = self.host.agent("identity", dict(task="演示", resume=True))["conversation"]
        for handle, value in ((a, "甲"), (b, "乙")):
            self.host.agent("remember", dict(conversation=handle, area="session", title="隔窗灯号", content=value))
        store = self.host.store
        now = datetime.now(UTC)
        changes = tuple(Change("add", note=Note(f"bg-{i}", "diary", "message", "底稿", f"普通记录{i}",
                                                 "背景", now, "sample")) for i in range(4096))
        store.write(changes, expected=store.read().head, token="background", known=now)
        with patch.object(parts, "_propose", wraps=parts._propose) as rank:
            for handle, value in ((a, "甲"), (b, "乙"), (a, "甲")):
                query = dict(conversation=handle, query="隔窗灯号")
                row, = self.host.agent("recall", query)["items"]
                self.assertEqual(row["content"], value)
                before = rank.call_count
                self.assertGreater(before, 0)
                self.assertEqual(self.host.agent("recall", dict(query, cross=True))["items"], [row])
                self.assertEqual(self.host.agent("recall", query)["items"], [row])
                self.assertEqual(before, rank.call_count)
            self.host.agent("forget", dict(conversation=a, target=row["id"]))
            self.assertFalse(self.host.agent("recall", query)["items"])
            self.assertEqual(self.host.agent("recall", dict(query, conversation=b))["items"][0]["content"], "乙")

    def test_cached_route_does_not_hide_changed_owner(self):
        """功能名：归属元数据改变后拒绝交付。适用条件：检索已有热定位但正文未改。
        子功能：只改合成登记表，不推进账本，核对私有记录不能提升为共同记忆。不适用条件：不修复损坏资料。
        """
        self.host.switch("full", 0)
        rid = self.host.agent("remember", dict(self.data, area="session"))["id"]
        query = dict(conversation=self.who, query="雨雪约定")
        for _ in range(2):
            self.assertEqual(self.host.agent("recall", query)["items"][0]["id"], rid)
        with catalog(self.desk.store, write=True) as db:
            db.execute("UPDATE requests SET area='common' WHERE id=?", (rid,))
        with self.assertRaisesRegex(Rejected, "integrity"):
            self.host.agent("recall", query)

    def test_expiry_invalidates_selection(self):
        """功能名：检验热查跨越到期边界。适用条件：同一账本同一会话，不发生新提交。
        子功能：在到期前反复查询，到期后立即不能交付。不适用条件：不改变物理时钟。
        """
        now = datetime.now(UTC)
        end = now + timedelta(days=1)
        store = self.host.store
        note = Note("short", "diary", "message", "限时展览", "仅今天", "展览", now, "sample", until=end)
        store.write((Change("add", note=note),), expected=store.read().head, token="short", known=now)
        query = dict(conversation=self.who, query="限时展览")
        with patch("lingshu.adapters.persona_read.datetime") as clock:
            clock.now.return_value = now
            for _ in range(2):
                self.assertEqual(self.host.agent("recall", query)["items"][0]["id"], note.id)
            clock.now.return_value = end
            self.assertFalse(self.host.agent("recall", query)["items"])

    def test_retry_and_final_envelope(self):
        """功能名：验证提交重连及最终字节开销。适用条件：待审、保存和重放。
        子功能：拒绝同号不同文、验证隔离以及中文字节边界。不适用条件：不按题名去重。
        """
        a = self.host.agent("remember", self.data)
        fresh = Persona(open_instance(self.root))
        self.assertEqual(fresh.agent("remember", self.data), a)
        self.assertEqual(len(fresh.dashboard()["pending"]), 1)
        with self.assertRaisesRegex(Rejected, "request_conflict"):
            fresh.agent("remember", dict(self.data, content="改为南门"))
        fresh.batch(fresh.dashboard()["pending"], True)
        self.assertEqual(self.host.agent("remember", self.data), dict(a, status="saved"))
        other = fresh.agent("identity", dict(task="演示", resume=True))["conversation"]
        self.assertNotEqual(fresh.agent("remember", dict(self.data, conversation=other))["id"], a["id"])
        lookup = dict(conversation=other, query="雨雪")
        result = fresh.agent("recall", lookup)
        size = len(canonical(result).encode())
        self.assertEqual(fresh.agent("recall", dict(lookup, budget=size)), result)
        small = fresh.agent("recall", dict(lookup, budget=size-1))
        self.assertTrue(small["truncated"])
        self.assertEqual(small["items"], [])
        self.assertLess(len(canonical(small).encode()), size)
