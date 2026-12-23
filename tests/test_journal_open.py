"""个人库冷打开、局部复核和完整核验。所有资料只在独占临时目录内生成。"""

from contextlib import closing
from dataclasses import asdict, replace
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zlib

from test_heat import Desk, NOW, SCOPE, note
from test_markdown_migration import cli

from lingshu.adapters import journal, journal_text, originals
from lingshu.adapters.journal import FileStore
from lingshu.kernel import Change, Engine, Horizon, Ledger, Query, Rejected, Scope
from lingshu.kernel.ledger import canonical, digest, loads
from lingshu.kernel.model import Cost, text
from lingshu.kernel.turn_reads import ReadBudget
from lingshu.plugins.search import builtins
from lingshu.studio.session import Session

AT = Horizon(NOW, NOW)


def counted():
    """功能名：计数真实原件打开。
    适用条件：本地合成库。
    子功能：保留文件资格与摘要校验。
    不适用条件：代替物理读盘观测。
    """
    return patch.object(originals, "_read_bytes", wraps=originals._read_bytes)


def search(store, phrase):
    """功能名：按原句查阅日记。
    适用条件：持有人和时间固定。
    子功能：使用真实内置引擎。
    不适用条件：绕开交付复核。
    """
    return Engine(store, SCOPE, builtins("exact")).search("diary", Query(phrase), AT)


class ColdJournal(unittest.TestCase):
    def setUp(self):
        """功能名：建立两个独立来源。
        适用条件：隔离的空目录。
        子功能：保存跨行原话与一份无关原件。
        不适用条件：现存用户库。
        """
        tmp = self.enterContext(TemporaryDirectory())
        self.home = Path(tmp).resolve()
        self.path = self.home / "journal.sqlite3"
        self.owner = FileStore(self.home, SCOPE, create=True)
        self.head = self.owner.read().head
        self.commit(
            Change("add", note=note(1), utterance="手记\r\n原话 🙂  "),
            Change("add", note=note(2)),
        )
        self.first = self.head
        self.commit(Change("add", note=note(3, paths=(("m1",),))))

    def commit(self, *changes):
        """功能名：扩展同一历史。
        适用条件：提交前版号相同。
        子功能：保存用于后续重开的锚点。
        不适用条件：模拟并发写入。
        """
        self.head = self.owner.write(
            changes, expected=self.head, token=self.head, known=NOW
        ).digest

    def reopen(self, **options):
        """功能名：重开合成文件库。
        适用条件：已发布多批提交。
        子功能：默认要求在原历史上。
        不适用条件：共享上轮内存定位。
        """
        return FileStore(self.home, SCOPE, checkpoint=self.head, **options)

    def test_directory_then_delivery(self):
        """功能名：区分目录、内置查找和完整核验。
        适用条件：检索列完好。
        子功能：计数冷开、空命中、首次、热命中和完整核验。
        不适用条件：声称未查原件完好。
        """
        with counted() as reads:
            store = self.reopen()
            self.assertEqual(store.opening_directory(), (self.head, 3))
            self.assertEqual(store.cached_bytes, self.owner.cached_bytes)
            self.assertEqual(search(store, "缺失").status, "unknown")
            self.assertEqual(reads.call_count, 0)
            self.assertEqual(search(store, "原文2").hits[0].document.id, "m2")
            self.assertEqual(reads.call_count, 1)
            result = search(store, "原文3")
            self.assertEqual(reads.call_count, 4)
            self.assertEqual(search(store, "原文3"), result)
            self.assertEqual(reads.call_count, 7)
            self.assertEqual(store.opening_directory(), (self.head, 3))
            self.assertEqual(reads.call_count, 7)
            self.assertEqual(store.read().head, self.head)
            self.assertEqual(reads.call_count, 11)
        self.assertEqual(store.read().dump(), self.owner.read().dump())

    def test_unrelated_damage_and_full_checks(self):
        """功能名：拒绝同长同时间的原话损坏。
        适用条件：在冷打开前替换一字节。
        子功能：无关命中仍可查，依赖、全景、整库读取、写入和升级预检全部阻断。
        不适用条件：推断文件被改动的原因。
        """
        path = next((self.home / "originals/utterance").rglob("*.md"))
        info, raw = path.stat(), path.read_bytes()
        path.write_bytes(raw[:-1] + b"?")
        os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
        store = self.reopen()
        self.assertEqual(search(store, "原文2").hits[0].document.id, "m2")
        for run in (
            lambda: search(store, "原文3"),
            store.read,
            lambda: self.reopen().read(),
            lambda: self.reopen().migrate("plan"),
            lambda: Session(self.reopen(), clock=lambda: NOW).request({"op": "state"}),
            lambda: self.reopen().write(
                (Change("add", note=note(4)),),
                token="blocked",
                known=NOW,
                expected=self.head,
            ),
        ):
            with self.assertRaisesRegex(Rejected, "integrity"):
                run()
        path.write_bytes(raw)
        self.assertEqual(store.read().head, self.head)

    def test_missing_original_and_unsafe_link(self):
        """功能名：拒绝交付丢失或已被链接的原件。
        适用条件：派生列仍有全部文字。
        子功能：分别检查找不到原件和硬链接不合格。
        不适用条件：从索引恢复原文。
        """
        path = next((self.home / "originals/utterance").rglob("*.md"))
        spare = self.home / "spare"
        path.rename(spare)
        with self.assertRaisesRegex(Rejected, "original_unavailable"):
            search(self.reopen(), "原文3")
        path.hardlink_to(spare)
        with self.assertRaisesRegex(Rejected, "original_permissions"):
            search(self.reopen(), "原文3")

    def test_history_scope_and_budget(self):
        """功能名：核对跨进程范围、锚点及原有额度。
        适用条件：末版与中间版同时存在。
        子功能：限额和错误身份均不能借索引通过。
        不适用条件：验证操作系统登录。
        """
        logical = len(self.owner.read().dump().encode())
        size = self.owner.cached_bytes
        with counted() as reads:
            with self.assertRaisesRegex(Rejected, "scope"):
                FileStore(self.home, Scope("trial", "other"))
            with self.assertRaisesRegex(Rejected, "history_changed"):
                FileStore(self.home, SCOPE, checkpoint="a" * 64)
            self.assertEqual(
                FileStore(self.home, SCOPE, checkpoint=self.first).published_head,
                self.head,
            )
            with self.assertRaisesRegex(Rejected, "journal_limit"):
                self.reopen(logical_limit=logical - 1)
            self.assertTrue(self.reopen(logical_limit=logical).markdown)
            with self.assertRaisesRegex(Rejected, "input_budget"):
                self.reopen(opening_budget=ReadBudget(size - 1))
            store = self.reopen()
            with self.assertRaisesRegex(Rejected, "input_budget"):
                store.read_bounded(ReadBudget(size - 1))
            self.assertEqual(reads.call_count, 0)
            budget = ReadBudget(size, 3)
            self.assertEqual(store.read_bounded(budget).head, self.head)
            self.assertEqual((budget.input_bytes, reads.call_count), (size, 4))

    def test_revoked_between_open_and_query(self):
        """功能名：冷目录不延长旧资格。
        适用条件：另一句柄在首次查阅前撤回。
        子功能：重放最新历史，旧发布点回退时拒绝。
        不适用条件：自动跟随其他分支。
        """
        store = self.reopen()
        before = self.owner.path.read_bytes()
        self.commit(Change("withdraw", "m1", utterance="不再使用"))
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            store.opening_directory()
        self.assertFalse(search(store, "原文3").hits)
        self.assertFalse(search(store, "原文1").hits)
        self.assertEqual(store.published_head, self.head)
        self.owner.path.write_bytes(before)
        with self.assertRaisesRegex(Rejected, "history_changed"):
            search(store, "原文2")

    @unittest.skipUnless(os.name == "posix", "POSIX ownership and permission bits")
    def test_private_projection_and_original(self):
        """功能名：限制检索列及原件的可见账户。
        适用条件：仅在 POSIX 隔离目录模拟组读权限。
        子功能：打开前检查索引，命中时复核原件和索引，拒绝后不代改权限。
        不适用条件：判断 Windows 的访问控制列表。
        """
        store = self.reopen()
        self.assertTrue(search(store, "原文2").hits)
        target = next(
            p for p in self.home.rglob("*.md") if "校对原文2" in p.read_text("utf8")
        )
        for path in (target, self.path):
            path.chmod(0o640)
            try:
                with self.assertRaisesRegex(Rejected, "original_permissions"):
                    search(store, "原文2")
                if path == self.path:
                    with (
                        self.assertWarnsRegex(UserWarning, "明文"),
                        self.assertRaisesRegex(Rejected, "original_permissions"),
                    ):
                        self.reopen()
                self.assertEqual(path.stat().st_mode & 0o777, 0o640)
            finally:
                path.chmod(0o600)
        self.assertTrue(search(store, "原文2").hits)

    def test_primary_tamper_is_not_a_cache_miss(self):
        """功能名：核对真实 SQLite 目录。
        适用条件：索引回执不变，提交字节损坏。
        子功能：区分开库、首次使用和已热定位，均不允许派生列掩盖损坏。
        不适用条件：自动修复。
        """
        pending, warm = self.reopen(), self.reopen()
        self.assertTrue(search(warm, "原文3").hits)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE batches SET entry=zeroblob(length(entry))")
        for run in (
            self.reopen,
            lambda: search(pending, "原文3"),
            lambda: search(warm, "原文3"),
        ):
            with self.assertRaisesRegex(Rejected, "integrity"):
                run()

    def test_bad_projection_never_supplies_an_answer(self):
        """功能名：排除派生检索文字冒充原件。
        适用条件：检索列和回执一起变动。
        子功能：同长替换、超量展开、尾随压缩流与字段数异常必须回到真实历史。
        不适用条件：把校验和视作签名。
        """
        ref = self.owner._cached.refs[-1]
        event = loads(self.owner.read().dump())["commits"][-1]
        for packed in (
            journal_text.pack(["校对原文9"]),
            zlib.compress(b"x" * (ref[2] + 1)),
            journal_text.pack(["校对原文3"]) + zlib.compress(b""),
            journal_text.pack(["校对原文3", "多余"]),
        ):
            with closing(sqlite3.connect(self.path)) as db, db:
                info, _ = journal_text.prepare(event, ())
                journal_text.put(db, ref, self.first, (info, packed))
            with counted() as reads:
                store = self.reopen()
                self.assertEqual(reads.call_count, 0)
                self.assertFalse(search(store, "原文9").hits)
                self.assertEqual(reads.call_count, 4)
                self.assertEqual(search(store, "原文3").hits[0].document.id, "m3")

    def test_old_directory_read_only_then_rebuild(self):
        """功能名：已拆原件的早期版本可以重建加速列。
        适用条件：无派生表。
        子功能：读取不改库，错误票据不写。同票重复重建，原件和清单均不变。
        不适用条件：越过持有人或在后台升级。
        """
        before = self.owner.path.read_bytes()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DROP TABLE search_frames")
        options = ("--project", SCOPE.project, "--owner", SCOPE.owner)
        plan = cli(self.home, "personal", "plan", *options)
        self.assertEqual(
            cli(
                self.home, "personal", "index", "--expect", "a" * 64, *options, ok=False
            )["error"],
            "stale_snapshot",
        )
        with closing(sqlite3.connect(self.path)) as db:
            self.assertIsNone(
                db.execute(
                    "SELECT 1 FROM sqlite_master WHERE name='search_frames'"
                ).fetchone()
            )
        for _ in range(2):
            row = cli(
                self.home, "personal", "index", "--expect", plan["ticket"], *options
            )
            self.assertEqual(
                (row["status"], row["written"], row["head"]), ("INDEXED", 0, self.head)
            )
        with counted() as reads:
            self.assertEqual(self.reopen().opening_directory(), (self.head, 3))
            self.assertEqual(reads.call_count, 0)
        self.assertEqual(self.owner.path.read_bytes(), before)
        self.assertEqual(self.reopen().read().dump(), self.owner.read().dump())

    def test_old_writer_and_next_append(self):
        """功能名：缺表时完整回读并允许正常追加。
        适用条件：既有 Markdown 目录。
        子功能：新提交一并编目旧批次，重开保留撤回和更正。
        不适用条件：旧软件并行写入。
        """
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DROP TABLE search_frames")
        with counted() as reads:
            self.owner = self.reopen()
            self.assertEqual(reads.call_count, 4)
        self.commit(Change("archive", "m2"))
        self.commit(Change("correct", "m1", replace(note(1), id="m4", body="最新原文")))
        with counted() as reads:
            store = self.reopen()
            self.assertFalse(search(store, "原文2").hits)
            self.assertFalse(search(store, "原文1").hits)
            self.assertEqual(reads.call_count, 0)
            self.assertEqual(search(store, "最新原文").hits[0].document.id, "m4")
            self.assertEqual(reads.call_count, 3)

    def test_quick_preview_and_heat(self):
        """功能名：按使用范围核对工作台交付。
        适用条件：已记录一次搜索反馈。
        子功能：复用真实目录，仅查反馈、命中与依据，遇到原件损坏停止。
        不适用条件：个人画像推断。
        """
        desk = Desk(self.owner, entries=[])
        desk.run("enable")
        desk.search("seen")
        desk.mark("seen", target="m1")
        session = Session(self.reopen(), clock=lambda: NOW)
        base = dict(config=session.config, head=self.head)
        quick = dict(
            base,
            op="find",
            history=False,
            phrase="原文3",
            order="verified",
            mode="exact",
            limit=4,
            bytes=4000,
            preview=True,
        )
        hot = dict(base, op="heat", input=dict(action="inspect"))
        with counted() as reads:
            self.assertEqual(session.request(hot)["active"][0]["id"], "m1")
            self.assertEqual(reads.call_count, 2)
            self.assertEqual(session.request(quick)["previews"][0]["body"], "校对原文3")
            self.assertEqual(reads.call_count, 5)
        for bad in (
            dict(order="all"),
            dict(limit=7),
            dict(bytes=8193),
            dict(filters={}),
            dict(head=self.first),
            dict(config="wrong"),
        ):
            with self.assertRaises(Rejected):
                session.request({**quick, **bad})
        leaf = next((self.home / "originals/utterance").rglob("*.md"))
        leaf.write_bytes(leaf.read_bytes()[:-1])
        for req in (hot, quick):
            with self.assertRaisesRegex(Rejected, "integrity"):
                session.request(req)

    def test_cross_part_preview_budget(self):
        """功能名：跨部件共享预览额度。
        适用条件：图书馆和日记各有合格命中，单独都能放入。
        子功能：按预览数组 UTF-8 字节和合并后条数限制，超额时不拼凑半条。
        不适用条件：估算浏览器协议或模型令牌开销。
        """
        self.commit(
            Change("add", note=note(4, part="library", kind="claim", paths=(("m2",),)))
        )
        session = Session(self.reopen(), clock=lambda: NOW)
        args = dict(
            config=session.config,
            head=self.head,
            op="find",
            history=False,
            phrase="校对原文",
            order="verified",
            mode="exact",
            limit=6,
            preview=True,
        )

        def show(**kw):
            """功能名：取出预览列表。
            适用条件：固定同一时刻和查找内容。
            子功能：只改变本次预览的额度。
            不适用条件：查询历史版本。
            """
            return session.request({**args, **kw})["previews"]

        with self.assertRaises(Rejected):
            show(bytes=1)
        self.assertEqual(show(bytes=2), [])
        items = show(bytes=8192)
        self.assertEqual({x["part"] for x in items}, {"library", "diary"})
        for count in (1, 2, len(items)):
            size = len(canonical(items[:count]).encode("utf8"))
            self.assertEqual(show(bytes=size), items[:count])
            smaller = show(bytes=size - 1)
            self.assertLessEqual(len(canonical(smaller).encode("utf8")), size - 1)
            self.assertNotEqual(smaller, items[:count])
        self.assertEqual(show(bytes=8192, limit=1), items[:1])
        self.assertFalse(show(bytes=len(items[0]["body"].encode("utf8"))))

    def test_disputes_and_no_implicit_admission(self):
        """功能名：阻止争议、猜测和旧档案自动进入预览。
        适用条件：多角色原件混合。
        子功能：与完整视图核对相同裁定和实际交付。
        不适用条件：任意插件、主动提醒。
        """
        self.commit(
            Change("add", note=note(4, against=("m2",))),
            Change("add", note=note(5, origin="imagined")),
            Change("add", note=note(6, source="legacy-" + "a" * 64)),
        )
        session = Session(self.reopen(), clock=lambda: NOW)
        query = dict(
            config=session.config,
            head=self.head,
            op="find",
            history=False,
            order="verified",
            mode="exact",
            limit=6,
            bytes=8192,
            preview=True,
        )
        for index in (2, 4, 5, 6):
            phrase = "原文" + str(index)
            result = session.request(dict(query, phrase=phrase))
            self.assertEqual(result["previews"], [])
            self.assertEqual(search(session.store, phrase), search(self.owner, phrase))

    def test_directory_and_scope_switch(self):
        """功能名：工作台初次请求只给变更量。
        适用条件：模拟达到大库界限的回执。
        子功能：不展示未复核的标题和正文，旧配置、范围或陈旧目录不能交付。
        不适用条件：计时或完整界面检查。
        """
        store = self.reopen()
        session = Session(store, clock=lambda: NOW)
        with (
            patch.object(store, "opening_directory", return_value=(self.head, 4096)),
            counted() as reads,
        ):
            reply = session.request({"op": "state", "initial": True})
            self.assertEqual(reply["directory_changes"], 4096)
            self.assertNotIn("records", reply)
            self.assertNotIn("资料目录", canonical(reply))
            self.assertEqual(reads.call_count, 0)
        store.scope = Scope("trial", "other")
        with self.assertRaisesRegex(Rejected, "scope"):
            store.opening_directory()

    def test_refresh_on_external_change(self):
        """功能名：刷新首页不复用失效目录。
        适用条件：另一文件库实例完成追加或回退。
        子功能：追加重验后才取新状态，回退仍拒绝。
        不适用条件：跨设备同步。
        """
        session = Session(self.reopen(), clock=lambda: NOW)
        marker = self.home / "journal.json"
        previous = marker.read_bytes()
        self.commit(Change("archive", "m2"))
        with counted() as reads:
            fresh = session.request({"op": "state", "initial": True})
            self.assertEqual(fresh["head"], self.head)
            self.assertNotIn("directory_changes", fresh)
            self.assertGreaterEqual(reads.call_count, 4)
        marker.write_bytes(previous)
        with self.assertRaisesRegex(Rejected, "history_changed"):
            session.request({"op": "state", "initial": True})

    def test_canonical_wire_and_controls(self):
        """功能名：独立计算存档字节和接受的文本字符。
        适用条件：含成本、情绪、来源和跨行文字。
        子功能：核对旧序列化、数字类型及控制符约束。
        不适用条件：识别外部编码。
        """
        changes = (
            Change(
                "add",
                note=note(4, cost=Cost(maintenance=0.0)),
                utterance="甲\r\n乙\t🙂",
            ),
            Change("add", note=note(5, cost=Cost(acquisition=0.5))),
        )
        rows = [asdict(c) for c in changes]
        for row in rows:
            del row["subject"]
        del rows[1]["utterance"]
        expected = digest([self.head, self.head, NOW, rows])
        self.commit(*changes)
        self.assertEqual(self.head, expected)
        log = self.reopen().read()
        self.assertEqual(log.dump(), Ledger.load(log.dump(), SCOPE).dump())
        self.assertIs(type(log.commits[-1].changes[0].note.cost.maintenance), float)
        for cp in (*range(128), 0xD7FF, 0xD800, 0xDFFF, 0xE000, 0x10FFFF):
            self.assertEqual(
                text("A" + chr(cp)),
                cp in (9, 10, 13) or (cp >= 32 and not 0xD800 <= cp <= 0xDFFF),
            )

    def test_batch_wire_rejects_default_fields_omitted(self):
        """功能名：分批重放同样要求完整规范。
        适用条件：已通过核验的事件字典。
        子功能：缺省别名、日期写法、布尔值与字段缺损不能被自动补齐。
        不适用条件：外部迁移转换。
        """
        for change in ("tags", "cost", "known", "boolean"):
            events = loads(self.owner.read().dump())["commits"]
            n = events[0]["changes"][0]["note"]
            if change == "known":
                events[0]["known"] = events[0]["known"].replace("T", " ")
            elif change == "boolean":
                n["cost"]["maintenance"] = False
            else:
                del n[change]
            with self.assertRaises(Rejected):
                Ledger._replay(SCOPE, self.head, events, limit=100000)

    def test_filtered_cli_and_status(self):
        """功能名：区分命令行筛选和健康核验。
        适用条件：同一受损库。
        子功能：无关命中仍能交付，受影响查询及 status 都拒绝。
        不适用条件：判断整个系统可发布。
        """
        from lingshu import __main__ as cli_app

        args = [
            "--workspace",
            str(self.home),
            "--project",
            SCOPE.project,
            "--owner",
            SCOPE.owner,
        ]
        find = [
            "find",
            *args,
            "--match",
            "exact",
            "--part",
            "diary",
            "--filters-stdin",
            "--valid-at",
            NOW.isoformat(),
            "--known-by",
            NOW.isoformat(),
        ]
        leaf = next((self.home / "originals/utterance").rglob("*.md"))
        leaf.write_bytes(b"missing")
        with (
            counted() as reads,
            patch.object(cli_app, "_input", return_value={"since": str(NOW.date())}),
        ):
            result = cli_app.run(cli_app.parser().parse_args([*find, "原文2"]))
            self.assertEqual(result["hits"][0]["document"]["id"], "m2")
            self.assertEqual(reads.call_count, 1)
            for command in ([*find, "原文3"], ["status", *args]):
                with self.assertRaisesRegex(Rejected, "integrity"):
                    cli_app.run(cli_app.parser().parse_args(command))

    def test_local_preflight_and_all_originals(self):
        """功能名：桌面预读不产生第二轮全库校验。
        适用条件：默认个人目录。
        子功能：检查开库、第一次完整返回和错误归属。
        不适用条件：代管权限。
        """
        root = self.home / "inner"
        store = FileStore(root, journal.LOCAL_SCOPE, create=True)
        store.write(
            (Change("add", note=note(1)), Change("add", note=note(2))),
            expected=store.read().head,
            token="two",
            known=NOW,
        )
        with counted() as reads:
            opened = journal.local_store(root)
            self.assertEqual(reads.call_count, 0)
            response = Session(opened, clock=lambda: NOW).request({"op": "state"})
            self.assertEqual(len(response["records"]), 2)
            self.assertEqual(reads.call_count, 2)
            with self.assertRaisesRegex(Rejected, "scope"):
                journal.local_store(self.home)

    def test_failed_directory_publish_and_retry(self):
        """功能名：检索列不决定提交可见性。
        适用条件：索引提交后，清单发布前中断。
        子功能：旧句柄和新进程仅见旧版，重试一次成功，重复回执一致。
        不适用条件：模拟真实掉电。
        """
        changes = (Change("add", note=note(4)),)
        opts = dict(expected=self.head, token="batch4", known=NOW)
        with patch.object(journal, "atomic_write_text", side_effect=OSError):
            with self.assertRaises(OSError):
                self.reopen().write(changes, **opts)
        self.assertFalse(search(self.reopen(), "原文4").hits)
        self.assertFalse(search(self.owner, "原文4").hits)
        accepted = self.reopen().write(changes, **opts)
        self.assertFalse(accepted.duplicate)
        self.assertTrue(self.reopen().write(changes, **opts).duplicate)
        fresh = FileStore(self.home, SCOPE, checkpoint=accepted.digest)
        self.assertEqual(search(fresh, "原文4").hits[0].document.body, "校对原文4")
