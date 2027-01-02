"""J11 本机持有人、真实工作台和两端通用 MCP 权限对照。"""
from __future__ import annotations

from contextlib import closing
from tkinter import filedialog, messagebox
from unittest import TestCase
from unittest.mock import patch
from types import SimpleNamespace
import gc

from playwright.sync_api import expect

from lingshu.adapters import backup_access, backup_delivery, backup_package, backup_places, backup_restore
from lingshu.adapters import backup_scratch, persona_backups, persona_transfer, renewal_data
from lingshu.adapters.personas import Directory
from lingshu.desktop import Launcher
from lingshu.kernel import Rejected
from lingshu.persona import Persona
from lingshu.studio.backup_window import message
from lingshu.studio.session import Session
from scripts.v11_client import confirmed
from scripts.v4_j7 import temporary, wait, window
from scripts.v4_s import pause
from scripts.v4_s_views import screen

TEST = TestCase()


def existing(c):
    """功能名：在两档重跑暂停和恢复。适用条件：已接入合成的人格。
    子功能：新旧聊天、五种读写、自动联想、人格、待审批、只读与恢复。不适用条件：不验证模型对文本的理解。
    """
    pause(c)


def restrictions(c):
    """功能名：拦截暂停时的各个入口。适用条件：同一个已打开的合成工作库。
    子功能：覆盖工作台、启动页、目录与导出方法，保留已保存材料。不适用条件：不模拟用户批准。
    """
    owner, store = c.owner, c.owner.store
    confirmed(owner, "edit", prompt="我是青墨，收存这一批画稿。")
    c.note("暂停核对编号")
    owner.switch("ask", 1)
    item = c.send("remember", title="本次待批", content="J11-HOLD")
    card, = owner.dashboard()["pending"]
    directory = Directory(store, Persona)
    with temporary() as (box, key):
        result = backup_package.export(store, box, key)
        view = backup_restore.Preview(box, key, directory, store, owner_for=Persona)
        _, enabled, rev = owner.settings()
        owner.configure(True, enabled, rev)
        original = renewal_data.stamp(store.path.parent)
        with closing(view), TEST.assertRaisesRegex(Rejected, "paused"):
            view.review()
        with closing(backup_restore.Preview(box, key, owner_for=Persona)) as launch, TEST.assertRaisesRegex(Rejected, "paused"):
            launch.review()
        assert not backup_scratch.abandoned()
        target = box.with_name("unwanted")
        other = key.with_name("unwanted")
        calls = (
            (owner.decide, (item["id"], card["stamp"], True)),
            (owner.decide, (item["id"], card["stamp"], False)),
            (owner.switch, ("full", 2)),
            (backup_package.export, (store, target)),
            (backup_package.export, (store, target, other)),
            (backup_delivery.reconcile, (store, result["id"])),
            (persona_backups.archive, (target, store)),
            (persona_backups.restore, (store, target, target, {})),
        )
        for handler, args in calls:
            with TEST.assertRaisesRegex(Rejected, "paused"):
                handler(*args)
        with TEST.assertRaisesRegex(Rejected, "paused"):
            persona_transfer.migrate(store, target, other, owner_for=Persona)
        desk = Session(store, persona=owner)
        for action in ("backup", "restore", "restore_preview", "backup_recheck", "backup_discard",
                       "history", "review_copy", "migrate", "export_account", "export_portable", "restore_file"):
            with TEST.assertRaisesRegex(Rejected, "paused"):
                desk.request(dict(op="instance", config=desk.config, command="personas", input=dict(action=action)))
            if action in ("backup", "restore", "restore_preview", "backup_recheck", "backup_discard", "history"):
                with TEST.assertRaisesRegex(Rejected, "paused"):
                    directory.request(store, dict(action=action))
        with screen(owner) as page:
            expect(page.get_by_text("记忆已暂停", exact=True).first).to_be_visible()
            assert page.locator("[data-tab=export],[data-pm=restore_file],[data-pm=migrate]").count() == 0
            page.locator("[data-tab=records]").click()
            expect(page.locator("[data-paused-content]")).to_contain_text("暂停核对编号")
            page.locator("[data-tab=profile]").click()
            expect(page.locator("[data-paused-content]")).to_contain_text("青墨")
        assert c.send("memory_status", chat="paused")["paused"]
        assert not target.exists() and not other.exists() and renewal_data.stamp(store.path.parent) == original
        owner.configure(False, enabled, rev+1)
        assert not target.exists() and owner.pending()["count"] == 1
        assert backup_package.export(store, target, other)["checked"]
        print("paused desktop, launcher, services, CLI and direct management blocked, no replay after resume")


def at_boundary(c):
    """功能名：快照取得后再暂停。适用条件：本轮尚未进入交付。
    子功能：暂停、暂停后立即恢复均拦截旧任务并清理。不适用条件：跨过成套交付点后不拆散已写入文件。
    """
    c.note("暂停在核对前")
    owner = c.owner
    original = backup_package.scrub
    with temporary() as pair:
        for resumed in (False, True):
            def interrupt(folder, **kwargs):
                """功能名：在真实快照完成时切换。适用条件：可重入的合成库。
                子功能：在本线程触发控制，不并发压测。不适用条件：不强行结束进程。
                """
                _, enabled, rev = owner.settings()
                owner.configure(True, enabled, rev)
                if resumed:
                    owner.configure(False, enabled, rev+1)
                return original(folder, **kwargs)

            with patch.object(backup_package, "scrub", interrupt), \
                    TEST.assertRaisesRegex(Rejected, "stale_settings" if resumed else "paused"):
                backup_package.export(owner.store, *pair)
            assert not any(p.exists() for p in pair) and not backup_scratch.abandoned()
            if not resumed:
                _, enabled, rev = owner.settings()
                owner.configure(False, enabled, rev)
        assert backup_package.export(owner.store, *pair)["checked"]
        assert c.read(query="暂停在核对前")["items"]
        print("two interrupted snapshots, no automatic restart or exposed file, one deliberate success")


def windows(c):
    """功能名：跨窗口同步。适用条件：真实 Tk 线程和隔离的浏览器页面。
    子功能：取消、失败、重试、成功、断线和编辑内容，保存对话框仅替代系统选址。不适用条件：不操作日常窗口。
    """
    owner = c.owner
    confirmed(owner, "edit", prompt="我是清风，整理合成画稿。")
    c.note("画样")
    owner.switch("ask", 1)
    c.send("remember", title="等待审批", content="J11-PENDING-BODY")
    ui = window()
    offline = False

    def bridge(action, *args, **kwargs):
        """功能名：模拟浏览器状态连接中断。适用条件：仅拦截测试用户的读状态操作。
        子功能：实际任务不受影响。不适用条件：不重发操作。
        """
        if offline and action == "backup_status":
            raise Rejected("backup_desktop")
        return ui.request(action, *args, **kwargs)

    try:
        with temporary() as (box, _), screen(owner, backup_request=bridge) as page:
            page.locator("#rail [data-id=directory]").click()
            page.locator("[data-pm=history]").click()
            summary = page.locator("[data-current-summary]")
            expect(summary).to_contain_text("现行 1 条")
            expect(summary).to_contain_text("待批 1 条")
            expect(summary).to_contain_text(owner.store.scope.owner[-6:])
            page.locator("[data-pm=export]").click()
            live = page.locator("[data-backup-live]")
            save = page.locator("[data-pm=export_account]")
            invalid = box.with_name("already.lingshu")
            invalid.write_bytes(b"previous")
            for dest, state in (("", "cancelled"), (str(invalid), "failed"), (str(box), "finished")):
                with patch.object(filedialog, "asksaveasfilename", return_value=dest) as select, \
                        patch.object(ui, "dialog", return_value=None), patch.object(messagebox, "showinfo") as result:
                    save.click()
                    expect(save).to_be_disabled()
                    expect(live).to_contain_text("等待你")
                    if state == "finished":
                        offline = True
                        expect(live).to_contain_text("重新核对")
                        page.locator("[data-pm=new]").click()
                        page.locator("[data-pm-name]").fill("编辑未丢")
                        page.locator("[data-pm-prompt]").fill("我是临时编辑。")
                    wait(lambda: not ui.guard.locked(), ui.root)
                    offline = False
                    expect(live).to_have_attribute("data-phase", state)
                    assert "选择保存位置" not in page.locator("body").inner_text()
                    assert "J11-PENDING-BODY" not in page.locator("body").inner_text()
                    assert select.call_count == 1
                    title = select.call_args.kwargs["title"]
                    assert all(s in title for s in ("清风", "当前账户保护", owner.store.scope.owner[-6:],
                                                     "现行 1 条", "待批 1 条", "批次"))
                    if state == "finished":
                        assert result.called and box.is_file()
                        assert title[-8:] in result.call_args.kwargs["detail"]
                        expect(page.locator("[data-pm-name]")).to_have_value("编辑未丢")
                        expect(page.locator("[data-pm-prompt]")).to_have_value("我是临时编辑。")
                    else:
                        assert not result.called and not box.exists()
                        expect(save).to_be_enabled()
            assert invalid.read_bytes() == b"previous"
            print("desktop batch matched, cancelled/failed/finished, disconnected then rechecked; edits preserved")
    finally:
        ui.root.destroy()
        gc.collect()


def platforms(c):
    """功能名：选择可用入口和实际位置。适用条件：真实工作台加隔离能力替身。
    子功能：检查 Windows 能力缺失、恢复库优先、位置状态和不同失败提示。不适用条件：不声明用过另一操作系统。
    """
    c.note("位置对照")
    with patch.object(backup_access, "windows", return_value=False), screen(c.owner) as page:
        page.locator("#rail [data-id=directory]").click()
        page.locator("[data-pm=history]").click()
        page.locator("[data-pm=export]").click()
        assert not page.locator("[data-pm=export_account]").count()
        expect(page.locator("[data-pm=export_portable]")).to_be_visible()
        expect(page.locator("[data-pm=migrate]")).to_be_visible()
        expect(page.locator("[data-pm-area]")).to_contain_text("不支持 Windows")
        with TEST.assertRaisesRegex(Rejected, "backup_windows"):
            backup_package.export(c.owner.store, c.owner.store.path.parent.parent / "wrong")
    with temporary() as (box, key):
        backup_package.export(c.owner.store, box, key)
        with temporary(), closing(backup_restore.Preview(box, key, owner_for=Persona)) as preview:
            preview.review()
            active = preview.activate()
            app = SimpleNamespace(upgrade_state=(None, None), root=None, service=SimpleNamespace(server=None))
            with patch.object(messagebox, "showinfo") as popup:
                Launcher.storage_details(app)
                text = popup.call_args.kwargs["detail"]
                assert str(active) in text and str(backup_places.default_home()) not in text
            assert not backup_places.default_home().exists()
    messages = [message(x) for x in (PermissionError(), Rejected("paused"), Rejected("LOCK_BUSY"),
                                     Rejected("backup_pair"), Rejected("backup_cleanup"), OSError(28, "space"))]
    assert len(set(messages)) == 6 and all(len(item) >= 10 for item in messages)
    print("Windows capability off, no account fallback; restored path first, six distinct remedies")


# 真实 Codex 会话的自动联想须绑定启动前已确认的人格版本。
existing.initial_prompt = "我是云雀校稿员，核对纸样。"
CASES = (existing, restrictions, at_boundary, windows, platforms)
