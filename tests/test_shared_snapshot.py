"""共库个人区仅在相同绑定、发布点和有效资格下复用。所有变更都发生在临时合成库。"""

import os
import sqlite3
from contextlib import closing
from datetime import timedelta
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

import test_unified_read as fixture
from lingshu.adapters import originals, record_store, shared_journal as shared
from lingshu.adapters.layered_check import Coverage
from lingshu.adapters.records import Records
from lingshu.kernel import Change, Rejected, parts
from lingshu.plugins import importance, term_search
from lingshu.kernel.ledger import canonical
from lingshu.kernel.turn_reads import ReadBudget
from lingshu.plugins.catalog_records import Filing, file_change
from lingshu.plugins.search import builtins
from lingshu.studio import unified
from lingshu.studio.session import Session
from lingshu.studio.unified import UnifiedDesk


class SharedSnapshot(TestCase):
    def setUp(self):
        """功能名：固定个人和受管对照。适用条件：临时持有人。
        子功能：保留独立原库、个人原话和另一条未命中记录。不适用条件：真实记忆迁移。
        """
        self.t = t = fixture.Twins()
        self.addCleanup(t.doCleanups)
        t.setUp()
        other = replace(t.note, id="Z", title="书单", body="茶园")
        t.put(Change("add", note=other, utterance="另一本"))
        self.store = shared.SharedJournal(t.m, t.p.scope, t.key)

    def mount(self):
        """功能名：预演后迁入。适用条件：样本已写完。
        子功能：启用持有人统一页并取选择票。不适用条件：修改权限表。
        """
        t = self.t
        plan = self.store.transfer(t.folder)
        self.head = self.store.transfer(t.folder, expect=plan["expect"])["head"]
        self.session = Session(self.store)
        t.desk = UnifiedDesk(self.session, t.m, t.key, edit=True)
        t.select("personal")

    def find(self, session):
        """功能名：直接调用内置查找。适用条件：绑定相同版本。
        子功能：请求当日有效记录。不适用条件：跨范围查询。
        """
        return session.request(
            dict(
                op="find",
                config=session.config,
                head=self.head,
                phrase="鹭湾",
                history=False,
            )
        )

    def at_delivery(self, change, op="search", **params):
        """功能名：模拟交付时变化。适用条件：结果已编码，尚未交给窗口。
        子功能：要求从拒交路径清空结果和票据。不适用条件：已经发送的数据。
        """
        t = self.t
        called = []

        def encode(payload):
            """功能名：设置变更点。适用条件：统一页输出。
            子功能：先完成真实编码再改动合成库。不适用条件：伪造查询响应。
            """
            result = canonical(payload)
            change()
            called.append(True)
            return result

        with patch.object(unified, "canonical", encode):
            t.deny(t.request(op, **(params or dict(query="鹭湾"))))
        self.assertEqual(called, [True])
        self.assertIsNone(t.desk.ticket)
        self.assertIsNone(t.desk.snapshot)
        self.assertEqual(t.desk.refs, {})

    def test_one_replay_and_full_fallback_per_request(self):
        """功能名：核对多部件读取量。适用条件：两个正文和两份原话。
        子功能：逐次统计搜索、详情、历史和空命中，无连续日志则逐轮全核。不适用条件：物理磁盘计数。
        """
        self.mount()
        t = self.t
        with (
            patch.object(shared, "_restore", wraps=shared._restore) as restore,
            patch("lingshu.adapters.ntfs_version.journal", return_value=None),
            patch.object(originals, "verify_content", wraps=originals.verify_content) as read,
        ):
            ref = t.read("search", query="鹭湾")["hits"][0]["ref"]
            self.assertEqual(t.read("get", ref=ref)["item"]["content"], t.note.body)
            self.assertEqual(t.read("history", ref=ref)["versions"][0]["id"], "A")
            self.assertEqual(t.read("search", query="找不到")["hits"], [])
            self.assertEqual(self.find(self.session)["ids"], ["A"])
            self.assertEqual(restore.call_count, 1)
            self.assertEqual(read.call_count, (1 + 5) * 4)
            t.select("managed")
            t.read("search", query="鹭湾")
            self.assertEqual(restore.call_count, 1)

    def test_filing_and_horizon(self):
        """功能名：核对编目和历史截止点。适用条件：内置关联排序重新装配。
        子功能：三次请求共用底账，使用其自身双时间。不适用条件：跨日沿用命中。
        """
        t = self.t
        t.put(file_change(t.p.scope, "label", t.note, Filing(function_name="排练登记")))
        self.mount()
        with patch.object(shared, "_restore", wraps=shared._restore) as restore:
            for params in ({}, {"known": "2025-12-31"}, {"at": "2025-12-31"}):
                hits = t.read("search", query="鹭湾", **params)["hits"]
                self.assertEqual([x["id"] for x in hits], [] if params else ["A"])
            self.assertEqual(restore.call_count, 1)

    def test_changed_unrelated_original(self):
        """功能名：检查未命中原话。适用条件：已撤回、等长覆盖并还原时间。
        子功能：交付前与下一轮均要拒绝，受管数据仍可查。不适用条件：仅验证命中正文。
        """
        t = self.t
        t.put(Change("withdraw", "Z"))
        self.mount()
        path = next(
            p
            for p in (t.home / "originals" / "utterance").rglob("*.md")
            if p.read_bytes().endswith("另一本".encode())
        )
        old, info = path.read_bytes(), path.stat()

        def alter():
            """功能名：改动合成原话。适用条件：首次已通过。
            子功能：恢复原件时间戳。不适用条件：修改实际资料。
            """
            path.write_bytes(old[:-1] + b"x")
            os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))

        self.at_delivery(alter)
        t.select("personal")
        t.deny(t.request("search", query="鹭湾"))
        self.assertEqual(t.m.get(t.a["id"])["verification"], "unverified")
        path.write_bytes(old)
        t.select("personal")
        self.assertEqual(
            [x["id"] for x in t.read("search", query="鹭湾")["hits"]], ["A"]
        )

    def test_changed_batch(self):
        """功能名：核对原始元数据。适用条件：发布点和批次数未动。
        子功能：批次字节失配时不得交付详情。不适用条件：更换整个账户。
        """
        self.mount()
        ref = self.t.read("search", query="鹭湾")["hits"][0]["ref"]

        def change():
            """功能名：注入元数据故障。适用条件：已释放账户锁。
            子功能：等长改动正文地址所在批次。不适用条件：真实库。
            """
            path = record_store.path_for(self.t.home)
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("UPDATE personal_batches SET entry=zeroblob(length(entry))")

        self.at_delivery(change, "get", ref=ref)

    def test_revoke(self):
        """功能名：交付前撤权。适用条件：合法查询已排完序。
        子功能：结果和后续选择都被拒绝。不适用条件：回收已读副本。
        """
        self.mount()
        self.at_delivery(self.t.revoke)
        self.t.deny(dict(op="open", source="personal"))

    def test_new_binding_even_same_owner(self):
        """功能名：绑定会话。适用条件：同主体的两个有效持有人会话。
        子功能：不得在另一个已授权窗口下完成本请求。不适用条件：修改权限表。
        """
        self.mount()
        t = self.t
        second = Records(t.home, "demo", "lin", "second")
        self.at_delivery(lambda: setattr(t.m, "actor", second.actor))

    def test_holder_proof(self):
        """功能名：复查独立凭据。适用条件：有效票据仍在。
        子功能：丢失持有人资格后不交付历史。不适用条件：浏览器认证。
        """
        self.mount()
        ref = self.t.read("search", query="鹭湾")["hits"][0]["ref"]
        self.at_delivery(lambda: self.t.key.write_bytes(bytes(32)), "history", ref=ref)

    def test_withdrawal(self):
        """功能名：查询和撤回交错。适用条件：另一个连接能在排序后取得账户锁。
        子功能：拒绝旧结果，新查询确认撤回生效。不适用条件：阻止其他窗口写入。
        """
        self.mount()
        t = self.t
        writer = shared.SharedJournal(t.m, t.p.scope, t.key)
        self.at_delivery(
            lambda: writer.write(
                (Change("withdraw", "A"),),
                expected=self.head,
                token="drop",
                known=t.now,
            )
        )
        t.select("personal")
        self.assertEqual(t.read("search", query="鹭湾")["hits"], [])

    def test_roundtrip_same_head(self):
        """功能名：换代拒交。适用条件：同一连接回退再迁入。
        子功能：即便末端和绑定对象未变，也不能恢复旧请求。不适用条件：真实库切换。
        """
        self.mount()
        dest = self.t.home.parent / "back"

        def return_and_import():
            """功能名：原样回迁。适用条件：隔离副本。
            子功能：检查回迁后的版本确实一致。不适用条件：改写原件。
            """
            s = self.store
            s.rollback(dest, expect=s.verify()["expect"])
            s.transfer(dest, expect=s.transfer(dest)["expect"])
            self.assertEqual(s.check_access(), self.head)

        self.at_delivery(return_and_import)

    def test_port_expires_and_budget_stays_separate(self):
        """功能名：限定复用寿命。适用条件：正常退出和异常退出。
        子功能：限额读取不得借快照跳过扣费，关闭端口不可读。不适用条件：跨请求复用。
        """
        self.mount()
        with self.store._request_reader() as reader:
            self.assertIs(reader.read(), reader.read())
            with self.assertRaisesRegex(Rejected, "input_budget"):
                self.store.read_bounded(ReadBudget(max_input_bytes=1))
        with self.assertRaises(Rejected):
            reader.read()
        with self.assertRaisesRegex(ValueError, "cancel"):
            with self.store._request_reader() as other:
                raise ValueError("cancel")
        with self.assertRaises(Rejected):
            other.read()
        self.assertEqual(self.find(self.session)["ids"], ["A"])

    def test_custom_registry_not_opted_in(self):
        """功能名：限制调用方。适用条件：显式指定外部部件表。
        子功能：即使传入同类排序器也保留原有检查。不适用条件：外部部件直接复用快照。
        """
        self.mount()
        external = Session(self.store, registry=builtins())
        with patch.object(self.store, "_request_reader", side_effect=AssertionError):
            self.assertEqual(self.find(external)["ids"], ["A"])

    def test_one_time_cutoff(self):
        """功能名：冻结本轮取时。适用条件：一次查询跨过更正获知时刻。
        子功能：首轮排除未来更正，下一轮重新取时并看见新版。不适用条件：跨请求固定时钟。
        """
        t = self.t
        future = t.now + timedelta(hours=1)
        event = Change("correct", "A", replace(t.note, id="B", body="鹭湾周六"))
        t.p.write((event,), expected=t.p.read().head, token="next", known=future)
        self.mount()
        with patch.object(self.session, "clock", side_effect=[t.now, future]) as clock:
            first = t.read("search", query="鹭湾")
            self.assertEqual([x["id"] for x in first["hits"]], ["A"])
            self.assertEqual(clock.call_count, 1)
            second = t.read("search", query="鹭湾")
            self.assertEqual([x["id"] for x in second["hits"]], ["B"])
            self.assertEqual(clock.call_count, 2)

    def test_direct_read_rechecks_before_return(self):
        """功能名：个人会话单独拒交。适用条件：没有统一页末次检查。
        子功能：构造详情后改动原件，末次逐字复核仍然生效。不适用条件：伪造读取成功。
        """
        self.mount()
        inspect = self.session._inspect
        path = next((self.t.home / "originals" / "utterance").rglob("*.md"))

        def changed(*args):
            """功能名：模拟详情组装期间变化。适用条件：合成个人原话。
            子功能：先确认读到正文再改动字节。不适用条件：跳过原版组装。
            """
            reply = inspect(*args)
            self.assertEqual(reply["body"], self.t.note.body)
            path.write_bytes(b"x")
            return reply

        with patch.object(self.session, "_inspect", changed):
            with self.assertRaisesRegex(Rejected, "integrity"):
                self.session.request(
                    dict(
                        op="detail", config=self.session.config, head=self.head, id="A"
                    )
                )

    def test_late_loss_of_holder_key(self):
        """功能名：检查末次核验期间失权。适用条件：原件复读已经结束。
        子功能：撤去持有人凭据后不能交付本人数据。不适用条件：认证外部宿主。
        """
        self.mount()
        original = Coverage.recheck

        def loss(*args):
            """功能名：模拟查阅中失去资格。适用条件：合成凭据。
            子功能：完整执行原件校验后再修改凭据。不适用条件：撤销已发送数据。
            """
            original(*args)
            self.t.key.write_bytes(bytes(32))

        with patch.object(Coverage, "recheck", loss):
            with self.assertRaises(Rejected):
                self.find(self.session)

    def test_current_ranking_cannot_read_history(self):
        """功能名：保留排序前置条件。适用条件：直接按核验或注意力查找。
        子功能：历史模式、过去的获知或适用日期均须在重放前拒绝。不适用条件：普通历史查询。
        """
        self.mount()
        for order in ("verified", "attention"):
            for options in (
                dict(history=True),
                dict(at="2025-12-31"),
                dict(known="2025-12-31"),
            ):
                with self.subTest(order=order, options=options):
                    args = dict(
                        op="find",
                        config=self.session.config,
                        head=self.head,
                        phrase="鹭湾",
                        order=order,
                        history=False,
                    )
                    with patch.object(
                        shared, "_restore", wraps=shared._restore
                    ) as restore:
                        with self.assertRaisesRegex(Rejected, "historical"):
                            self.session.request({**args, **options})
                        restore.assert_not_called()

    def test_hot_route_and_exact_fallback(self):
        """功能名：实测双字桶和热定位。适用条件：同一投影。
        子功能：命中沿用定位，限额回退不丢结果。不适用条件：用答复缓存代替重验。
        """
        self.mount()
        with (
            patch.object(term_search, "_rank", wraps=term_search._rank) as rank,
            patch.object(parts, "_reopen", wraps=parts._reopen) as hot,
        ):
            cold = self.find(self.session)
            self.assertEqual(sum(len(c.args[1]) for c in rank.call_args_list), 1)
            rank.reset_mock()
            self.assertEqual(self.find(self.session), cold)
            self.assertTrue(hot.called)
            rank.assert_not_called()
            self.session._pairs.remaining = 1
            self.session._pairs.indexed.clear()
            self.session._shared_window.routes.plans.clear()
            self.assertEqual(self.find(self.session), cold)
            self.assertEqual(sum(len(c.args[1]) for c in rank.call_args_list), 2)

    def test_personal_catalog_only(self):
        """功能名：按目录缩小候选。适用条件：统一页个人来源。
        子功能：用途与日界相交，空桶不能借旧结果；受管区拒绝个人筛选。不适用条件：推测人物。
        """
        t = self.t
        t.put(file_change(t.p.scope, "f", t.note, Filing(purposes=("演出",))))
        self.mount()
        filters = dict(include=dict(purpose=["演出"]), through="2026-01-02")
        self.assertEqual(len(t.read("search", query="鹭湾", filters=filters)["hits"]), 1)
        for other in (dict(through="2025-12-31"), dict(include=dict(person=["other"]))):
            self.assertFalse(t.read("search", query="鹭湾", filters=other)["hits"])
        t.select("managed")
        t.deny(t.request("search", query="鹭湾", filters=filters))

    def test_five_dimensions_and_prefix(self):
        """功能名：核对增算与完整计算。适用条件：两条同事项日记。
        子功能：分开印象与五维评价，追加只算新增，撤回前缀后重算。不适用条件：曝光历史版本。
        """
        self.mount()
        t = self.t
        def show():
            """功能名：查看重要度。适用条件：合成工作台。
            子功能：用正常票据查回。不适用条件：预先知道新记录编号。
            """
            ref = t.read("search", query="鹭湾")["hits"][0]["ref"]
            return t.read("get", ref=ref, importance=True)

        calls = []
        original = importance.Deviation.next
        def counted(stream, ident, *args):
            """功能名：记录实际评分。适用条件：原算法运行。
            子功能：区分新增和重复。不适用条件：替代评分结果。
            """
            calls.append(ident)
            return original(stream, ident, *args)

        with patch.object(importance.Deviation, "next", counted):
            first = show()
            self.assertIn("priority", first["importance"])
            self.assertEqual(len(calls), 4)
            calls.clear()
            self.assertEqual(show(), first)
            self.assertEqual(calls, [])
            self.store.write((Change("add", note=replace(t.note, id="Y", body="另一场")),),
                             expected=self.head, token="append", known=t.now)
            show()
            self.assertEqual(calls, ["Y", "Y"])
            calls.clear()
            self.store.write((Change("withdraw", "Z"),), expected=self.store.check_access(),
                             token="hide", known=t.now)
            current = show()
            self.assertIn("A", calls)
        self.session = Session(self.store)
        t.desk = UnifiedDesk(self.session, t.m, t.key, edit=True)
        t.select("personal")
        self.assertEqual(current, show())

    def test_warm_unrelated_and_revoke(self):
        """功能名：复查热定位的可信边界。适用条件：确认已复用同一发布点。
        子功能：改写无关原话并还原时间、随后撤权，均拒绝。不适用条件：模拟凭据签发。
        """
        self.mount()
        self.find(self.session)
        self.find(self.session)
        path = next(p for p in (self.t.home / "originals" / "utterance").rglob("*.md")
                    if "另一本" in p.read_text("utf8"))
        stat, raw = path.stat(), path.read_bytes()
        path.write_bytes(b"x" * len(raw))
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        with self.assertRaisesRegex(Rejected, "integrity"):
            self.find(self.session)
        self.assertIsNone(self.session._shared_window.pair)
        path.write_bytes(raw)
        self.find(self.session)
        self.t.revoke()
        with self.assertRaises(Rejected):
            self.find(self.session)
