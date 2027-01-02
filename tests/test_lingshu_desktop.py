"""Synthetic local launcher checks. No real browser, user clipboard or home folder."""

import http.client
import io
import sys
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

from lingshu import desktop
from lingshu.kernel import Horizon, Ledger, Rejected, Scope


class DesktopTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.host = desktop.LocalStudio()
        self.addCleanup(self.host.stop)

    def test_practice_opens_only_the_studio_home_and_can_restart(self):
        url = self.host.start("practice")
        server = self.host.server
        thread = self.host.thread
        self.assertEqual(url, f"http://127.0.0.1:{server.server_port}/")
        self.assertEqual(server.server_address, ("127.0.0.1", server.server_port))
        self.assertTrue(server.session.demo)
        self.assertTrue(server.session.request({"op": "state"})["records"])
        now = server.session.now()
        view = server.session.engine().snapshot(Horizon(now, now))
        self.assertFalse(view.controls)
        client = http.client.HTTPConnection(*server.server_address, timeout=5)
        try:
            client.request("GET", "/")
            response = client.getresponse()
            self.assertEqual(response.status, 200)
            self.assertIn(b"lingshu-session", response.read())
        finally:
            client.close()
        with self.assertRaisesRegex(Rejected, "running"):
            self.host.start("create", self.folder)
        self.assertEqual(list(self.folder.iterdir()), [])
        self.host.stop()
        self.host.stop()
        self.assertFalse(thread.is_alive())
        self.assertEqual(server.socket.fileno(), -1)
        self.host.start("practice")
        self.assertIsNot(server.session, self.host.server.session)

    def test_create_reopen_and_no_overwrite(self):
        url = self.host.start("create", self.folder)
        session = self.host.server.session
        self.assertFalse(session.demo)
        self.assertEqual(session.store.scope, Scope("local", "owner"))
        self.assertEqual(session.request({"op": "state"})["records"], [])
        self.assertNotIn(self.folder.name, url)
        self.host.stop()
        journal = self.folder / "journal.json"
        original = journal.read_bytes()
        with self.assertRaisesRegex(Rejected, "not_empty"):
            self.host.start("create", self.folder)
        self.host.start("open", self.folder)
        self.assertEqual(
            self.host.server.session.store.read().head, session.store.read().head
        )
        self.assertEqual(journal.read_bytes(), original)

    def test_listener_failure_after_creation_preserves_an_openable_store(self):
        with (
            patch.object(desktop, "Studio", side_effect=OSError("occupied")),
            self.assertRaisesRegex(Rejected, "created_offline"),
        ):
            self.host.start("create", self.folder)
        self.assertIsNone(self.host.server)
        self.host.start("open", self.folder)
        self.assertFalse(self.host.server.session.demo)

    def test_oversize_file_rejected_before_any_lock_or_full_parse(self):
        journal = self.folder / "journal.json"
        journal.write_bytes(b"oversize")
        with (
            patch("lingshu.adapters.journal.MAX_BYTES", 2),
            patch.object(Ledger, "load") as load,
        ):
            with self.assertRaisesRegex(Rejected, "journal_limit"):
                self.host.start("open", self.folder)
            load.assert_not_called()
        self.assertEqual(list(self.folder.iterdir()), [journal])

    def test_no_lock_when_selected_folder_is_not_a_workspace(self):
        sentinel = self.folder / "unrelated.txt"
        sentinel.write_bytes(b"leave this alone")
        for mode, reason in (("create", "not_empty"), ("open", "missing_journal")):
            with self.assertRaisesRegex(Rejected, reason):
                self.host.start(mode, self.folder)
            self.assertIsNone(self.host.server)
            self.assertEqual(list(self.folder.iterdir()), [sentinel])
            self.assertEqual(sentinel.read_bytes(), b"leave this alone")

    def test_wrong_scope_or_unreadable_journal_never_touches_lock(self):
        other = Ledger(Scope("lab", "editor")).dump().encode()
        journal = self.folder / "journal.json"
        for payload, reason in (
            (b"{}", "integrity"),
            (b"\xff", "integrity"),
            (other, "scope"),
        ):
            journal.write_bytes(payload)
            with self.assertRaisesRegex(Rejected, reason):
                self.host.start("open", self.folder)
            self.assertEqual(list(self.folder.iterdir()), [journal])
            self.assertEqual(journal.read_bytes(), payload)

    def test_invalid_selections_never_open_an_implicit_working_directory(self):
        for mode, folder in (
            ("open", ""),
            ("create", "."),
            ("practice", self.folder),
            ("other", self.folder),
        ):
            with self.assertRaisesRegex(Rejected, "selection"):
                self.host.start(mode, folder)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_missing_tk_offers_a_cli_fallback(self):
        with (
            patch.dict(sys.modules, {"tkinter": None}),
            patch("sys.stderr", new_callable=io.StringIO) as error,
        ):
            self.assertEqual(desktop.main(), 1)
            self.assertIn("python -m lingshu studio --open", error.getvalue())


class BackupGuardTests(unittest.TestCase):
    """备份 guard 锁定时，菜单直达的升级/回退入口不得绕过 choose/stop/close 的拦截。"""

    def setUp(self):
        try:
            import tkinter  # noqa: F401
        except ImportError:
            self.skipTest("Tk not installed")

    def launcher(self, *, locked):
        app = desktop.Launcher.__new__(desktop.Launcher)
        app.backup = MagicMock()
        app.backup.guard = threading.Lock()
        if locked:
            app.backup.guard.acquire()
            self.addCleanup(app.backup.guard.release)
        app.notice = MagicMock()
        app.root = MagicMock()
        app.service = MagicMock()
        app.menu = MagicMock()
        app.url = "http://127.0.0.1:1/"
        app.upgrade_state = (Path("/dest"), "active")
        return app

    def review(self):
        stats = {"mode": "ask", "editions": 1, "conversations": 1, "jobs": 1, "pending": 0}
        return {"old": stats, "latest": stats, "complete": "完整副本位置"}

    def notice_text(self, app):
        return app.notice.configure.call_args.kwargs["text"]

    def test_locked_guard_blocks_personal_upgrade_and_upgrade_entries(self):
        app = self.launcher(locked=True)
        with (
            patch.object(desktop.quick_upgrade, "location") as location,
            patch.object(app, "continue_upgrade") as continue_upgrade,
            patch.object(app, "return_personal") as return_personal,
        ):
            app.personal_upgrade()
        location.assert_not_called()
        continue_upgrade.assert_not_called()
        return_personal.assert_not_called()
        self.assertIn("备份", self.notice_text(app))

        app = self.launcher(locked=True)
        with (
            patch("tkinter.messagebox.askyesnocancel") as ask,
            patch.object(desktop.transition, "plan") as plan,
            patch.object(desktop.transition, "rollback") as rollback,
        ):
            app.upgrade()
        ask.assert_not_called()
        plan.assert_not_called()
        rollback.assert_not_called()
        self.assertIn("备份", self.notice_text(app))

    def test_locked_guard_blocks_return_110_and_resume(self):
        app = self.launcher(locked=True)
        with (
            patch.object(desktop.renewal, "rollback_preview", return_value=self.review()) as preview,
            patch.object(desktop.renewal, "rollback") as rollback,
            patch("tkinter.messagebox.askokcancel", return_value=True) as confirm,
        ):
            app._return_110(Path("/root"))
        preview.assert_not_called()
        confirm.assert_not_called()
        rollback.assert_not_called()
        app.service.stop.assert_not_called()
        self.assertEqual(app.url, "http://127.0.0.1:1/")
        self.assertIn("备份", self.notice_text(app))

        app = self.launcher(locked=True)
        with (
            patch.object(desktop.renewal, "finish") as finish,
            patch("tkinter.messagebox.askokcancel", return_value=True) as confirm,
        ):
            app._return_110(Path("/root"), resume=True)
        confirm.assert_not_called()
        finish.assert_not_called()
        self.assertIn("备份", self.notice_text(app))

        # 确认窗口打开期间，工作台也能发起一次备份。
        for resume in (False, True):
            app = self.launcher(locked=False)
            with (
                self.subTest(resume=resume),
                patch.object(desktop.renewal, "rollback_preview", return_value=self.review()),
                patch.object(desktop.renewal, "rollback") as rollback,
                patch.object(desktop.renewal, "finish") as finish,
                patch("tkinter.messagebox.askokcancel", side_effect=lambda *a, **kw: app.backup.guard.acquire(False)),
            ):
                app._return_110(Path("/root"), resume=resume)
                app.service.stop.assert_not_called()
                rollback.assert_not_called()
                finish.assert_not_called()
                self.assertIn("备份", self.notice_text(app))

        # 涉及已移动的助手时，追加确认也必须重查备份状态。
        app = self.launcher(locked=False)
        missing = desktop.quick_upgrade.MissingAssistants((("DSH", Path("/gone"), "test"),))
        with (
            patch.object(desktop.renewal, "rollback_preview", return_value=self.review()),
            patch.object(desktop.renewal, "rollback", side_effect=missing),
            patch.object(desktop.renewal, "finish") as finish,
            patch("tkinter.messagebox.askokcancel", return_value=True),
            patch("tkinter.messagebox.askyesno", side_effect=lambda *a, **kw: app.backup.guard.acquire(False)),
        ):
            app._return_110(Path("/root"))
        finish.assert_not_called()
        self.assertIn("备份", self.notice_text(app))

    def test_return_110_stops_when_service_did_not_stop(self):
        app = self.launcher(locked=False)
        app.stop = MagicMock()  # stop() 未清 url，模拟服务仍在运行
        with (
            patch.object(desktop.renewal, "rollback_preview", return_value=self.review()),
            patch.object(desktop.renewal, "rollback") as rollback,
            patch("tkinter.messagebox.askokcancel", return_value=True),
        ):
            app._return_110(Path("/root"))
        app.stop.assert_called_once_with()
        rollback.assert_not_called()
        self.assertEqual(app.url, "http://127.0.0.1:1/")

    def test_unlocked_guard_keeps_original_paths(self):
        app = self.launcher(locked=False)
        with (
            patch.object(desktop.quick_upgrade, "location", return_value=Path("/dest")),
            patch.object(desktop.quick_upgrade, "phase", return_value="active"),
            patch.object(app, "return_personal") as return_personal,
        ):
            app.personal_upgrade()
        return_personal.assert_called_once_with(Path("/dest"), "active")

        app = self.launcher(locked=False)
        with patch("tkinter.messagebox.askyesnocancel", return_value=None) as ask:
            app.upgrade()
        ask.assert_called_once()

        app = self.launcher(locked=False)
        result = (Path("/complete"), {"left": []}, True)
        with (
            patch.object(desktop.renewal, "rollback_preview", return_value=self.review()),
            patch.object(desktop.renewal, "rollback", return_value=result) as rollback,
            patch("tkinter.messagebox.askokcancel", return_value=True),
            patch("tkinter.messagebox.showinfo") as showinfo,
        ):
            app._return_110(Path("/root"))
        app.service.stop.assert_called_once_with()
        self.assertEqual(app.url, "")
        rollback.assert_called_once()
        showinfo.assert_called_once()


class HiddenWindowTests(unittest.TestCase):
    def test_hidden_window_handles_cancel_restart_copy_and_close(self):
        try:
            import tkinter as tk
        except ImportError:
            self.skipTest("Tk not installed")
        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest("No graphical display")
        root.withdraw()
        launcher = desktop.Launcher(root)
        self.addCleanup(launcher.service.stop)
        browser = self.enterContext(patch("webbrowser.open", return_value=False))
        folder = self.enterContext(TemporaryDirectory())
        pick = self.enterContext(
            patch("tkinter.filedialog.askdirectory", return_value="")
        )
        self.enterContext(patch("tkinter.messagebox.askokcancel", return_value=False))
        launcher.choose("open")
        pick.return_value = folder
        launcher.choose("create")
        self.assertEqual(list(Path(folder).iterdir()), [])
        launcher.choose("open")
        self.assertIn("journal.json", launcher.notice["text"])
        browser.assert_not_called()
        launcher.choose("practice")
        url = launcher.url
        browser.assert_called_once_with(url, new=2)
        self.assertIn("复制", launcher.notice["text"])
        with (
            patch.object(root, "clipboard_clear"),
            patch.object(root, "clipboard_append") as put,
        ):
            launcher.copy()
            put.assert_called_once_with(url)
        browser.return_value = True
        launcher.browse()
        self.assertEqual(browser.call_count, 2)
        self.assertEqual(launcher.url, url)
        thread = launcher.service.thread
        launcher.close()
        self.assertFalse(thread.is_alive())
