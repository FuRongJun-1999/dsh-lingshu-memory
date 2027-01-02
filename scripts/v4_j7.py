"""J7 故障只注入临时本机目录。主线程运行 Tk，后台只执行文件操作。"""
from __future__ import annotations

from contextlib import contextmanager
import gc
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import time
from tkinter import Label, TclError, Tk, filedialog, messagebox
from types import SimpleNamespace
from unittest.mock import patch

from lingshu.adapters import backup_jobs, backup_package, backup_places, backup_restore, backup_scratch
from lingshu.adapters.connection import default_home
from lingshu.adapters.instance import open_instance
from lingshu.persona import Persona
from lingshu.studio.backup_window import BackupWindow
from scripts.v11_client import approve
from scripts.v4_qa import sandbox
from scripts.v4_s_repair import snapshot


@contextmanager
def temporary():
    """功能名：换到空白测试用户。适用条件：每次真实宿主已隔离启动。
    子功能：零真实数据，准备两个保存位置。不适用条件：不连接真实用户。
    """
    with TemporaryDirectory(prefix="j7-task-") as tmp, patch.dict(os.environ, sandbox(Path(tmp))):
        home = Path(tmp)
        (home / "key").mkdir()
        yield home / "manual.lingshu", home / "key/separate.lingshu-key"


def window():
    """功能名：打开实际桌面队列。适用条件：已指定空白主目录。
    子功能：只替代启动器外壳。不适用条件：不启动日常资料服务。
    """
    gc.collect()
    root = Tk()
    root.withdraw()
    app = SimpleNamespace(root=root, notice=Label(root), service=SimpleNamespace(server=None))
    obj = BackupWindow(app, Persona)
    app.service.backup_request = obj.request
    return obj


def wait(test, root=None):
    """功能名：等候实际完成。适用条件：隔离事件循环。
    子功能：超时仅报失败，不当作释放条件。不适用条件：不控制进程。
    """
    until = time.monotonic() + 22
    while not test():
        if root is not None:
            root.update()
        assert time.monotonic() < until, "task timeout"
        time.sleep(.025)


def snapshot_access(c):
    """功能名：快照前后操作及关闭进度窗。适用条件：实际助手仍使用源库。
    子功能：覆盖并发业务、重复排队、审核、后台继续和再次展示。不适用条件：不并行压测。
    """
    owner, store = c.owner, c.owner.store
    c.note("展板快照原件")
    owner.switch("ask", owner.dashboard()["revision"])
    pending = c.send("remember", title="截点草案", content="截点时未审")
    with temporary() as pair:
        ui = window()
        frozen, resume = Event(), Event()
        original = backup_package.scrub

        def hold(path, **kwargs):
            """功能名：停在复制之后。适用条件：已释放原件锁。
            子功能：等候一次业务操作。不适用条件：不拦截交付中的目标。
            """
            frozen.set()
            assert resume.wait(15)
            return original(path, **kwargs)

        args = ("export_portable", None, store, lambda: True)
        with patch.object(filedialog, "asksaveasfilename", side_effect=list(map(str, pair))), \
                patch.object(messagebox, "askyesno", return_value=True), patch.object(messagebox, "showinfo"), \
                patch.object(backup_package, "scrub", hold):
            try:
                first = ui.request(*args)
                wait(frozen.is_set, ui.root)
                task = ui.request(*args)
                assert task["existing"] and task["id"] == first["id"] and ui.requests.empty()
                assert task["phase"] == "pack" and ui.guard.locked()
                ui.progress.withdraw()
                ui.show_progress()
                ui.progress.withdraw()
                assert c.read(query="展板快照原件")["items"]
                approve(owner, pending)
                approve(owner, c.send("remember", title="截点新件", content="后续新资料"))
                assert c.read(query="截点新件")["items"]
            finally:
                resume.set()
                wait(lambda: not ui.guard.locked(), ui.root)
                ui.root.destroy()
        assert backup_jobs.previous(store.scope.owner)["phase"] == "finished"
        preview = backup_restore.Preview(*pair, owner_for=Persona)
        try:
            preview.review()
            assert preview.shared and preview.info["pending"] == 1 and "截点新件" not in str(preview.info)
            assert "展板快照原件" in str(preview.info["records"])
        finally:
            preview.close()
        assert not backup_scratch.abandoned()
        print("snapshot isolated, 2 approvals, responsive source, same task, real pair")


def retire(c):
    """功能名：窗口销毁和异常收尾。适用条件：合成库和真实临时目录。
    子功能：停止或异常销毁、预览未启用、提示失败及重试。不适用条件：不模拟真实断电。
    """
    c.note("窗口保留")
    with temporary() as pair:
        store = c.owner.store
        backup_package.export(store, *pair)
        for stop in (False, True):
            ui = window()
            running, resume = Event(), Event()
            ui.task = backup_jobs.Task(store.scope.owner, "restore_file")
            ui.guard.acquire()
            preview = ui.preview = backup_restore.Preview(*pair, owner_for=Persona)
            path = preview.area

            def slow():
                """功能名：暂时阻塞真实核验。适用条件：处于独立暂存区。
                子功能：停止时核对工作线程未退出。不适用条件：不推断目标机器验收。
                """
                value = preview.review()
                running.set()
                assert resume.wait(12)
                return value

            try:
                ui.work(slow, (), lambda _: (_ for _ in ()).throw(AssertionError("late callback")))
                wait(running.is_set, ui.root)
                if stop:
                    ui.request("backup_cancel", None, store, None, ui.task.key)
                else:
                    ui.root.destroy()
                assert ui.guard.locked() and path.is_dir()
            finally:
                resume.set()
            wait(lambda: not ui.guard.locked(), ui.root if stop else None)
            ui.worker.join(4)
            assert not ui.worker.is_alive() and not path.exists() and not backup_places.restored()
            if stop:
                ui.root.destroy()
        ui = window()
        ui.task = backup_jobs.Task(store.scope.owner, "restore_file")
        ui.guard.acquire()
        ui.preview = backup_restore.Preview(*pair, owner_for=Persona)
        with patch.object(ui, "dialog", side_effect=TclError("injected")):
            ui.failed(OSError("test"))
        assert not ui.guard.locked() and not backup_scratch.abandoned()
        with patch.object(filedialog, "askopenfilename", return_value=""):
            ui.start()
        assert not ui.guard.locked()
        ui.root.destroy()
        assert c.read(query="窗口保留")["items"]
        print("retired during live review, cancelled, dialog fault and retry")


def read_only(c):
    """功能名：核验不触碰原工作库。适用条件：原库无锁文件、状态不可判定及已启用副本。
    子功能：逐文件摘要比较和中断后的状态核实。不适用条件：不使用真实工作区。
    """
    c.note("核验只读")
    with temporary() as pair:
        backup_package.export(c.owner.store, *pair)
        remote = pair[0].parent / "remote"
        remote.mkdir()
        with patch.dict(os.environ, sandbox(remote)):
            origin = default_home()
            open_instance(origin, create=True)
            (origin / "journal.lock").unlink(missing_ok=True)
            for invalid in (False, True):
                if invalid:
                    (origin / "journal.json").write_bytes(b"{}")
                before = snapshot(origin)
                preview = backup_restore.Preview(*pair, owner_for=Persona)
                try:
                    preview.review()
                    assert preview.shared == invalid and snapshot(origin) == before
                finally:
                    preview.close()
                assert snapshot(origin) == before
            backup_jobs.Task(None, "restore_file").step("activate")
            assert backup_jobs.previous(None)["phase"] == "uncertain"
            assert not backup_places.restored() and not backup_scratch.abandoned()
            print("no lock created, no default changes, unknown source held read-only")
    assert c.read(query="核验只读")["items"]




def monitor(c):
    """功能名：从工作台切页再找回原任务。适用条件：真实浏览器与临时桌面。
    子功能：核对取消、重复点击和终态，未确认时不产生工作库。不适用条件：不驱动日常浏览器。
    """
    from scripts.v4_s_views import screen
    from playwright.sync_api import expect

    c.note("进度窗口只读核验")
    ui = window()
    try:
        with screen(c.owner, backup_request=ui.request) as page:
            page.locator("#rail [data-id=directory]").click()
            page.locator("[data-pm=history]").click()
            page.locator("[data-pm=restore_file]").click()
            live = page.locator("[data-backup-live]")
            expect(live).to_contain_text("等待你")
            key = ui.task.key
            expect(page.locator("[data-pm=restore_file]")).to_be_disabled()
            assert ui.request("restore_file", None, c.owner.store, lambda: True)["existing"]
            page.locator("#rail [data-id=connect]").click()
            page.locator("#rail [data-id=directory]").click()
            page.locator("[data-pm=history]").click()
            expect(live).to_contain_text("等待你")
            assert ui.task.key == key and ui.requests.qsize() == 1
            live.locator("[data-backup-cancel]").click()
            expect(live).to_contain_text("安全停止")
            wait(lambda: not ui.guard.locked(), ui.root)
            expect(live).to_contain_text("已取消")
            assert not backup_scratch.abandoned() and not backup_places.restored()
    finally:
        ui.root.destroy()
    assert c.read(query="进度窗口只读核验")["items"]


CASES = (snapshot_access, retire, read_only, monitor)
