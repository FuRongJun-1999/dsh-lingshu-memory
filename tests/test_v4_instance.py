"""P1 在临时目录验证双向读写、隔离、撤回、重试和拒绝条件。"""
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from lingshu.adapters.instance import catalog, open_instance
from lingshu.adapters.journal import local_store
from lingshu.kernel import Change, Horizon, Note, Rejected
from lingshu.kernel.ledger import _change_data, canonical, loads
from lingshu.desktop import session_for
from lingshu.persona import Persona
from lingshu.studio.session import Session


class InstanceTests(TestCase):
    def setUp(self):
        """功能名：建立测试实例。适用条件：临时空目录。
        子功能：创建固定子路径并安排回收。不适用条件：不打开当前用户资料。
        """
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name) / "一号"
        self.store = open_instance(self.folder, create=True)

    def test_exclusive(self):
        """功能名：核对人格唯一性。适用条件：两个新目录及一个旧目录。
        子功能：重开比对并验证旧库保持原样。不适用条件：不测试多机部署。
        """
        second = open_instance(self.folder.parent / "二号", create=True)
        self.assertNotEqual(self.store.scope, second.scope)
        self.assertEqual(self.store.scope, open_instance(self.folder).scope)
        with catalog(self.store) as db:
            self.assertEqual([("ask", 0)], db.execute("SELECT mode,revision FROM persona").fetchall())
        with self.assertRaises(Rejected):
            open_instance(self.folder, create=True)
        with self.assertRaises(Rejected):
            local_store(self.folder)
        old = self.folder.parent / "legacy"
        old.mkdir()
        earlier = local_store(old, create=True)
        before = earlier.path.read_bytes()
        with self.assertRaisesRegex(Rejected, "migration_required"):
            open_instance(old)
        self.assertEqual(before, earlier.path.read_bytes())

    def test_denied_directory_and_lock_are_not_busy(self):
        """功能名：区分拒绝写入和实际占锁。适用条件：独立默认实例和模拟拒绝。
        子功能：先拦截新建，再阻止打开原锁，核对提示及三份原件。不适用条件：不改目录授权或读取用户资料。
        """
        from lingshu.desktop import _message
        from lingshu.adapters.durability import LockBusyError

        root = self.folder.parent / "不可泄露的路径"
        denied = PermissionError(13, "私密错误", str(root))
        with patch.object(Path, "mkdir", side_effect=denied), self.assertRaises(PermissionError) as failed:
            session_for("instance", root)
        self.assertFalse(root.exists())
        text = _message(failed.exception)
        self.assertIn("读写", text)
        self.assertNotIn("端口", text)
        self.assertNotIn("私密", text)
        self.assertNotIn(root.name, text)
        before = {p.name: p.read_bytes() for p in self.folder.iterdir()}
        with (patch("lingshu.adapters.durability._open_local", side_effect=denied),
              self.assertRaisesRegex(LockBusyError, "LOCK_UNAVAILABLE") as failed):
            session_for("instance", self.folder)
        text = _message(failed.exception)
        self.assertIn("读写", text)
        self.assertNotIn("占用", text)
        self.assertNotIn(root.name, text)
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.folder.iterdir()})
        self.assertEqual(self.store.scope, session_for("instance", self.folder).store.scope)

    def test_windows_denial_has_the_same_safe_recovery_in_both_programs(self):
        """功能名：核对受限程序首次创建和重开的提示。适用条件：模拟系统拒绝写入及低完整性令牌。
        子功能：桌面和 MCP 都给出同一解压操作，保留原锁及账本。不适用条件：不调低真实文件权限。
        """
        from contextlib import redirect_stderr, redirect_stdout
        from io import StringIO
        from lingshu import persona_mcp
        from lingshu.adapters.durability import LockBusyError
        from lingshu.desktop import _message

        unavailable = self.folder.parent / "不应创建"
        denied = PermissionError(13, "私密错误", str(unavailable))
        before = {p.name: p.read_bytes() for p in self.folder.iterdir()}
        with patch("lingshu.adapters.startup._below_medium", return_value=True):
            expected = _message(denied)
            self.assertIn("Windows", expected)
            self.assertIn("重新解压", expected)
            self.assertIn("桌面", expected)
            self.assertNotIn("占用", expected)
            self.assertNotIn("端口", expected)
            self.assertNotIn("私密", expected)
            self.assertNotIn(unavailable.name, expected)
            with (patch("lingshu.adapters.durability._open_local", side_effect=denied),
                  self.assertRaises(LockBusyError) as failed):
                session_for("instance", self.folder)
            self.assertEqual(_message(failed.exception), expected)
            for flag, path, location in [
                (["--init"], unavailable, "pathlib.Path.mkdir"),
                (["--print-config", "mcpServers"], self.folder, "lingshu.adapters.durability._open_local"),
            ]:
                with (patch(location, side_effect=denied), redirect_stderr(StringIO()) as err,
                      redirect_stdout(StringIO()) as out):
                    self.assertEqual(persona_mcp.main(["--instance", str(path), *flag]), 1)
                    self.assertEqual(out.getvalue(), "")
                    self.assertEqual(err.getvalue().strip(), "灵枢未启动，" + expected)
            self.assertNotIn("解压", _message(Rejected("integrity")))
            self.assertNotIn("解压", _message(LockBusyError("LOCK_BUSY")))
        self.assertFalse(unavailable.exists())
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.folder.iterdir()})

    def test_real_lock_contention_and_unrelated_errors(self):
        """功能名：保留真正的锁等待与端口错误。适用条件：合成实例的独立锁句柄。
        子功能：持锁后尝试第二次加锁、释放后重开，单独核对其他运行时异常。不适用条件：不串改锁或模拟硬件故障。
        """
        from lingshu.adapters.durability import ExclusiveFileLock, LockBusyError
        from lingshu.desktop import _message

        second = ExclusiveFileLock(self.folder / "journal.lock", timeout_s=0.05)
        with self.store.lock, self.assertRaisesRegex(LockBusyError, "^LOCK_BUSY$") as failed:
            with second:
                self.fail("第二个独立句柄不能同时写入")
        self.assertIn("占用", _message(failed.exception))
        with second:
            self.assertTrue((self.folder / "journal.lock").is_file())
        self.assertNotIn("占用", _message(RuntimeError("不可显示")))
        self.assertIn("端口", _message(Rejected("listen")))

    def test_default_and_independent_launcher(self):
        """功能名：核对启动器路径。适用条件：替换默认家目录。
        子功能：首用、重开、另建及破损清单逐项断言。不适用条件：不实际写入应用数据目录。
        """
        home = self.folder.parent / "default"
        with patch("lingshu.desktop.default_home", return_value=home):
            first = session_for("instance")
            second = session_for("instance")
            self.assertEqual(first.store.scope, second.store.scope)
            self.assertEqual(first.persona.dashboard()["mode"], "ask")
            self.assertEqual(session_for("open_instance", home).store.scope, first.store.scope)
            other = session_for("new_instance", self.folder.parent / "other")
            self.assertNotEqual(other.store.scope, first.store.scope)
            with self.assertRaises(Rejected):
                session_for("new_instance", home)
            (home / "journal.json").write_bytes(b"\xff\xfe\xff")
            with self.assertRaises(Rejected):
                session_for("instance")

    def test_both_directions(self):
        """功能名：验证双向可见。适用条件：同一目录独立打开。
        子功能：助手写入、桌面纠正、核对最新唯一结果。不适用条件：不改变原事件的时点。
        """
        desk = session_for("open_instance", self.folder)
        host = Persona(open_instance(self.folder))
        handle = host.agent("identity", dict(task="天气"))["conversation"]
        desk.persona.switch("full", 0)
        rid = host.agent("remember", dict(conversation=handle, title="天气", content="小雨"))["id"]
        self.assertEqual(desk.persona.dashboard()["records"][0]["id"], rid)
        origin = desk.store.read().commits[0].changes[0].note
        note = Note("amend", "diary", "message", "天气", "阵雨", origin.event, origin.occurred, "weather")
        desk.request(dict(op="write", config=desk.config, expected=desk.store.read().head,
                          token="edit", change=loads(canonical(_change_data(Change("correct", rid, note))))))
        result, = host.agent("recall", dict(conversation=handle, query="天气"))["items"]
        self.assertEqual((result["content"], result["area"]), ("阵雨", "work"))
        self.assertEqual(desk.persona.dashboard()["records"][0]["actor"], "human")
        self.assertEqual(len(host.store.read().commits), 2)

    def test_one_journal_and_tamper(self):
        """功能名：检查唯一提交链。适用条件：临时 Markdown 账本。
        子功能：重放令牌、撤回、破坏原件并重开。不适用条件：不修复损坏数据。
        """
        desk = Session(self.store)
        agent = Session(open_instance(self.folder))
        now = datetime.now(UTC)
        note = Note("one", "diary", "message", "天气", "阵雨", "周末", now, "weather")
        changes = (Change("add", note=note),)
        stamp = dict(token="first", known=now, expected=self.store.read().head)
        first = agent.engine().submit(changes, **stamp)
        self.assertTrue(agent.engine().submit(changes, **stamp).duplicate)
        self.assertEqual(desk.engine().snapshot(Horizon(now, now)).live["one"], note)
        desk.request(dict(op="write", config=desk.config, expected=first.digest,
                          token="remove", change=_change_data(Change("withdraw", target="one"))))
        self.assertFalse(agent.engine().snapshot(Horizon(now, now)).history)
        self.assertEqual(len(agent.store.read().commits), 2)
        self.assertEqual(len(list(self.folder.glob("*.sqlite3"))), 1)
        self.assertFalse((self.folder / "managed.sqlite3").exists())
        md, = (self.folder / "originals").rglob("*.md")
        md.write_bytes(b"broken")
        with self.assertRaises(Rejected):
            open_instance(self.folder).read()
