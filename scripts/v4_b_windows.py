"""用真实 Tk 控件和回环页面检查外部恢复，不让系统弹出选址窗口。"""

from __future__ import annotations

from contextlib import ExitStack
import gc
import os
from time import monotonic, sleep
import tkinter as tk
from unittest.mock import patch

from lingshu.adapters import backup_package, backup_places, renewal_data
from lingshu.adapters.instance import open_instance
from lingshu.desktop import Launcher
from lingshu.persona import Persona
from scripts.persona_directory import workspace
from scripts.v4_feedback import tools
from scripts.v4_qa import CPU_BROWSER


def children(parent):
    """功能名：只在本测试的 Tk 树中定位控件。适用条件：隐藏的临时窗口。
    子功能：遍历子框和弹窗。不适用条件：不接触系统其他程序。
    """
    for child in parent.winfo_children():
        yield child
        yield from children(child)


def button(parent, title):
    """功能名：按可见按钮文字定位。适用条件：已核对本次控件。
    子功能：唯一按钮才能触发。不适用条件：不猜测屏幕位置。
    """
    found = [b for b in children(parent) if isinstance(b, tk.Button) and b.cget("text") == title]
    assert len(found) == 1, title
    return found[0]


def clicks(root, duplicate, paused):
    """功能名：按普通人的顺序点选恢复。适用条件：合成数据和实际核对窗口。
    子功能：看位置、权限、人格、只读副本并返回。不适用条件：不向生产窗口发指令。
    """
    queue = ["在本机核验", "查看副本", "返回核对", "移除本次副本" if duplicate else "启用此人格"]
    errors = []
    expiry = monotonic() + 85

    def advance():
        """功能名：选择已显示的正确按钮。适用条件：本次的四步对话。
        子功能：在步骤间等待实际数据，超时关闭测试窗口。不适用条件：不跳过内容检查。
        """
        if not queue:
            return
        try:
            assert monotonic() < expiry, ("timeout", queue[0])
            wins = [win for win in children(root) if isinstance(win, tk.Toplevel)]
            for window in reversed(wins):
                if not any(isinstance(w, tk.Button) and w.cget("text") == queue[0] for w in children(window)):
                    continue
                action = queue.pop(0)
                labels = [w.cget("text") for w in children(window) if isinstance(w, (tk.Label, tk.Button))]
                content = "".join(w.get("1.0", "end") for w in children(window) if isinstance(w, tk.Text))
                if action == "在本机核验":
                    assert "明文" in str(labels) and "transfers" in str(labels)
                elif action == "查看副本":
                    assert ("启用此人格" in labels) != duplicate
                    assert "合成甲" in content and "完全访问" in str(labels)
                    assert ("记忆已暂停" in str(labels)) == paused
                elif action == "返回核对":
                    assert "STUDIO-244" in content and "PRIVATE-WAIT" not in content
                    assert all(w.cget("state") == "disabled" for w in children(window) if isinstance(w, tk.Text))
                root.after(60, advance)
                button(window, action).invoke()
                return
            root.after(60, advance)
        except Exception as exc:
            errors.append(exc)
            for win in reversed([w for w in children(root) if isinstance(w, tk.Toplevel)]):
                win.destroy()

    root.after(65, advance)
    return queue, errors


def native(store, selections, duplicate, paused=False):
    """功能名：测试工作台或空机启动页的真实入口。适用条件：隔离桌面。
    子功能：只替换系统选择器、结果提示和外部浏览器启动。原生核验、确认和打开按钮均真实执行。
    不适用条件：不冒充真人或操作日常助手。
    """
    from playwright.sync_api import sync_playwright
    top = tk.Tk()
    top.withdraw()
    app = Launcher(top)
    try:
        with ExitStack() as stack:
            stack.enter_context(patch("tkinter.filedialog.askopenfilename", side_effect=list(map(str, selections))))
            failed = stack.enter_context(patch("tkinter.messagebox.showerror"))
            done = stack.enter_context(patch("tkinter.messagebox.showinfo"))
            stack.enter_context(patch("webbrowser.open", return_value=True))
            if duplicate:
                addr = app.service.start("open_instance", store.path.parent)
                browser = stack.enter_context(sync_playwright()).chromium.launch(args=CPU_BROWSER)
                stack.callback(browser.close)
                page = browser.new_page(viewport={"width": 1300, "height": 800})
                page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(addr) else r.abort())
                page.set_default_timeout(10000)
                page.goto(addr)
                page.locator("#rail [data-id=directory]").click()
                page.locator("[data-pm=history]").click()
                page.locator("[data-pm=restore_file]").click()
            todo, errors = clicks(top, duplicate, paused)
            if not duplicate:
                button(top, "从文件恢复").invoke()
            expiry = monotonic() + 95
            while (todo or app.backup.guard.locked()) and not (errors or failed.called):
                assert monotonic() < expiry, todo
                top.update()
                sleep(.015)
            assert not errors and not failed.called, (errors, failed.call_args)
            assert not todo and not app.backup.guard.locked()
            if not duplicate:
                assert done.called and "人类批准" in done.call_args.args[1]
                button(top, "已恢复的记忆").invoke()
                assert app.url and app.service.server
                assert not backup_places.default_home().exists()
            else:
                assert not done.called and "移除" in app.notice.cget("text")
    finally:
        app.service.stop()
        top.destroy()


def exercise(args):
    """功能名：串行对一端进行桌面验收。适用条件：脚本自己的工作区。
    子功能：当前实例查看两次、暂停时备份、另一环境从启动页启用及确认暂停状态。不适用条件：不执行真实库迁移。
    """
    with workspace() as (home, group, store):
        owner = Persona(store)
        owner.switch("full", owner.dashboard()["revision"])
        with tools(args, store.path.parent) as ask:
            assert ask("remember", title="本机核验", content="STUDIO-244", area="common")["status"] == "saved"
            owner.switch("ask", owner.dashboard()["revision"])
            assert ask("remember", title="一条待批", content="PRIVATE-WAIT", area="common")["status"] == "pending"
            owner.switch("full", owner.dashboard()["revision"])
        box = home / "local.lingshu"
        backup_package.export(store, box)
        before = renewal_data.stamp(store.path.parent)
        native(store, [box], True)
        gc.collect()
        assert renewal_data.stamp(store.path.parent) == before
        _, names, revision = owner.settings()
        owner.configure(True, names, revision)
        folder = home / "away"
        folder.mkdir()
        pair = [home / "move.lingshu", folder / "move.lingshu-key"]
        # 既有离线来件的暂停状态应在空白用户下保留。活动库暂停后，所有导出入口都必须拒绝。
        from tempfile import TemporaryFile
        from unittest import TestCase
        from lingshu.adapters import backup_seal
        from lingshu.adapters.instance_data import open_clean
        from lingshu.kernel import Rejected
        with TestCase().assertRaisesRegex(Rejected, "paused"):
            backup_package.export(store, *pair)
        assert not any(path.exists() for path in pair)
        fixture = home / "paused-fixture"
        with TemporaryFile(dir=home) as decoded:
            backup_seal.unseal(box, decoded)
            backup_package.unpack(decoded, "account", fixture)
        Persona(open_clean(fixture)).configure(True, names, revision)
        with TemporaryFile(dir=home) as plain:
            backup_package.pack(fixture, plain, "portable")
            backup_seal.seal(plain, *pair, key_target=folder.stat())
        user = home / "blank"
        user.mkdir()
        with patch.dict(os.environ, dict(USERPROFILE=str(user), LOCALAPPDATA=str(user), HOME=str(user),
                                         CODEX_HOME=str(user / "codex"), DSH_HOME=str(user / "dsh"))):
            native(store, pair, False, True)
            gc.collect()
            target = backup_places.restored()[0]["root"]
            copy = Persona(open_instance(target))
            assert copy.settings()[0] and len(copy.dashboard()["pending"]) == 1
            with tools(args, target) as ask:
                status = ask("memory_status", chat="new")
                assert status["paused"] and status["mode"] == "ask"
                assert status["persona"] == store.scope.owner and "chat_code" not in status
                assert copy.context()["version"] == owner.context()["version"]
                assert "STUDIO-244" not in str(ask("recall", query="本机核验", chat="new"))
        print("PASS native existing and clean launch, read-only comparison, active pointer, pause and pending preserved")
