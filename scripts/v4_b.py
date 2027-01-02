"""对独立合成资料串行测试备份与恢复。只连接显式给定的单个真实宿主。"""

from argparse import ArgumentParser
import os
from pathlib import Path

from lingshu.adapters import renewal_data
from lingshu.adapters.instance import open_instance
from lingshu.persona import Persona
from scripts.persona_directory import add, workspace
from scripts.v4_feedback import tools
from scripts.v4_s_protection import mark


def mode(owner, name):
    """功能名：切换临时人格的测试权限。适用条件：临时实例。
    子功能：读取最新版本并复查。不适用条件：不访问日常配置。
    """
    view = owner.dashboard()
    if view["mode"] != name:
        owner.switch(name, view["revision"])
    assert owner.dashboard()["mode"] == name


def baseline(args):
    """功能名：核对现有快照边界。适用条件：新建合成双人格。
    子功能：保护、已忘、暂停、待批和原件对照。不适用条件：不作加密证明。
    """
    with workspace() as (_, group, first):
        second = add(group, first)
        owner = Persona(first)
        other = second.path.parent
        root = first.path.parent
        with tools(args, other) as ask:
            assert ask("memory_status")["mode"] == "ask"
            mode(Persona(second), "full")
            assert ask("remember", title="乙库", content="ETH-556-OTHER", area="common")["status"] == "saved"
        with tools(args, root) as ask:
            status = ask("memory_status")
            assert status["mode"] == "ask" and status["persona"] == first.scope.owner
            assert "ETH-556-OTHER" not in str(ask("recall", query="ETH-556-OTHER", cross=True))
            empty = group.request(first, dict(action="backup"))
            assert empty["pending"] == 0
            mode(owner, "full")
            kept = ask("remember", title="枫叶约定", content="我的大学同学周扬喜欢摄影。MAPLE-123", area="common")
            assert kept["status"] == "saved"
            mark(owner, kept["id"], "protected")
            assert "cannot_forget" in str(ask("forget", target=kept["id"]))
            forgotten = ask("remember", title="撤回一项", content="LOST-ABC", area="common")
            assert ask("forget", target=forgotten["id"])["status"] == "saved"
            assert "LOST-ABC" not in str(ask("recall", query="LOST-ABC"))
            assert ask("remember", title="个人样本", content="ME-735-private", area="session")["status"] == "saved"
            assert "ME-735-private" not in str(ask("recall", chat="b", query="ME-735-private", cross=True))
            assert "周扬" in str(ask("recall", kind="people"))
            mode(owner, "ask")
            assert ask("remember", title="等待确认", content="PENDING-987", area="common")["status"] == "pending"
            _, enabled, rev = owner.settings()
            history = group.request(first, dict(action="history"))["items"]
            owner.configure(True, enabled, rev)
            assert ask("memory_status")["paused"]
            assert "MAPLE-123" not in str(ask("recall", query="MAPLE-123"))
        from unittest import TestCase
        from lingshu.adapters.instance_data import open_clean
        from lingshu.kernel import Rejected
        keep = renewal_data.stamp(other)
        paused = renewal_data.stamp(root)
        with TestCase().assertRaisesRegex(Rejected, "paused"):
            group.request(first, dict(action="history"))
        with TestCase().assertRaisesRegex(Rejected, "paused"):
            group.request(first, dict(action="backup"))
        assert owner.settings()[0] and paused == renewal_data.stamp(root)
        _, enabled, rev = owner.settings()
        owner.configure(False, enabled, rev)
        assert group.request(first, dict(action="history"))["items"] == history
        with tools(args, root) as ask:
            assert not ask("memory_status")["paused"]
        saved = group.request(first, dict(action="backup"))
        copy = group.folder / "archives" / first.scope.owner / saved["id"] / "data"
        assert saved["stamp"] == renewal_data.stamp(copy) == renewal_data.stamp(root)
        assert saved["pending"] == 1 and group.request(second, dict(action="history"))["items"] == []
        files = [x for x in copy.rglob("*") if x.is_file()]
        assert all(b"ETH-556-OTHER" not in f.read_bytes() for f in files)
        assert not any(x.name in {"config.toml", "cordis.patch.yml"} for x in files)
        assert b"PENDING-987" in (copy / "journal.sqlite3").read_bytes()
        assert any(b"MAPLE-123" in x.read_bytes() for x in files if x.suffix == ".md")
        assert renewal_data.describe(copy, legacy=False) == renewal_data.describe(root, legacy=False)
        # 只核对快照。J10 禁止把同一人格的副本作为第二套工作库打开。
        with TestCase().assertRaisesRegex(Rejected, "backup_duplicate"):
            open_instance(copy)
        clone = Persona(open_clean(copy))
        assert clone.settings() == owner.settings() and not clone.settings()[0]
        assert clone.store.read().head == first.read().head
        assert renewal_data.stamp(copy) == saved["stamp"]
        assert keep == renewal_data.stamp(other)
        print("PASS B0 empty, two personas, two chats, protection, withdrawal, pause, pending, people and plaintext copy")


def migrated(args):
    """功能名：复查获准的旧版资料与备份。适用条件：仅使用经校验的 0.12.1 合成资料。
    子功能：独立核实旧原件不变，快照只含获准内容。不适用条件：不启用旧工具。
    """
    from scripts.v4_t_legacy import transfer
    from lingshu.adapters.persona_materials import notes
    with workspace() as (home, group, store):
        raw = transfer(home, args.legacy)
        notes(Persona(store), [("library", "展览", raw)], "独立合成样本")
        saved = group.request(store, dict(action="backup"))
        copy = group.folder / "archives" / store.scope.owner / saved["id"] / "data"
        assert copy != store.path.parent and renewal_data.stamp(copy) == saved["stamp"]
        with tools(args, store.path.parent) as ask:
            people = ask("recall", kind="people")["items"]
            assert [p["name"] for p in people] == ["周扬"]
        originals = [p.read_text(encoding="utf-8") for p in (copy / "originals").rglob("*.md")]
        assert any(raw in text for text in originals)
        assert all("沈青" not in text and "李明" not in text for text in originals)
        print("PASS B0.4 source and selected copy only, 2 held records absent from independent snapshot")


def guidance(args):
    """功能名：检查提示出现的时机。适用条件：新临时桌面和回环工作台。
    子功能：点选保存位置和备份，验证当前人格、恢复前明文和取消。不适用条件：不能代替真实用户理解测试。
    """
    from unittest.mock import patch
    from tkinter import Tk
    from playwright.sync_api import expect
    from lingshu.desktop import Launcher, _copy_notice, default_home
    from scripts.v4_s_views import screen

    with workspace() as (home, group, store):
        top = Tk()
        top.withdraw()
        try:
            app = Launcher(top)
            assert "明文" in app.notice.cget("text") and "待审批" in app.notice.cget("text")
            with patch("tkinter.messagebox.showinfo") as dialog:
                app.storage_details()
                assert str(default_home()) in dialog.call_args.kwargs["detail"]
            assert not default_home().exists()
            for planned in (True, False):
                notice = _copy_notice(home / "旧目录", home / "迁入", planned=planned)
                assert all(part in notice for part in ("明文", "其他人", "旧目录", "original", "instance"))
            with patch("tkinter.filedialog.askdirectory", return_value=""):
                app.continue_upgrade(home / "取消", "empty")
                assert not (home / "取消").exists()
        finally:
            top.destroy()
        root = store.path.parent
        owner = Persona(store)
        with tools(args, root) as ask:
            assert ask("memory_status")["mode"] == "ask"
            assert ask("remember", title="临时标题", content="WAIT-ONLY-B1", area="common")["status"] == "pending"
        before = renewal_data.stamp(root)
        with screen(owner) as page:
            page.locator("#rail [data-id=directory]").click()
            page.locator("[data-pm=history]").click()
            expect(page.locator("[data-pm=backup]")).to_have_text("本机备份（明文）")
            expect(page.locator("[data-pm-area]")).to_contain_text("待审批的题名和正文也会保存")
            page.locator(".pm-places > summary").click()
            block = page.locator(".pm-places")
            paths = block.locator(".pm-place")
            expect(paths).to_have_count(9)
            for row in paths.all():
                row.locator("summary").click()
                expect(row.locator("code")).to_be_visible()
            expect(block).to_contain_text(str(root))
            expected = [root / name for name in ("originals", "journal.sqlite3", "journal.json",
                                                  *renewal_data.SIDECARS)]
            for row, path in zip(paths.all()[1:7], expected, strict=True):
                expect(row.locator("code")).to_have_text(str(path))
                expect(row.locator("span")).to_contain_text("随备份保存" if path.exists() else "暂未发现")
            temp_path = default_home().parent / "transfers"
            expect(paths.last.locator("code")).to_have_text(str(temp_path))
            assert not temp_path.exists()
            expect(block).to_contain_text("同步情况未核实")
            assert "WAIT-ONLY-B1" not in block.inner_text()
            page.locator("[data-pm=backup]").click()
            expect(page.locator(".pm-snapshot")).to_have_count(1)
            counts = "已提交 0 批 · 待审批 1 项"
            expect(page.locator(".pm-snapshot")).to_contain_text(counts)
            page.locator(".pm-places > summary").click()
            for item in block.locator(".pm-place summary").all():
                item.click()
            expect(block).to_contain_text(str(group.folder / "archives" / store.scope.owner))
            page.set_viewport_size({"width": 390, "height": 810})
            assert block.evaluate("(e)=>e.scrollWidth<=e.clientWidth+1")
            assert page.locator(".pm-snapshot").evaluate("(e)=>e.scrollWidth<=e.clientWidth+1")
            page.locator("[data-pm=restore_preview]").click()
            expect(page.locator("[data-pm-area]")).to_contain_text("明文副本")
            expect(page.locator("[data-pm-area]")).to_contain_text(counts)
            expect(page.locator("[data-pm-area]")).to_contain_text("待审批的题名和正文也会保存")
            location = page.locator(".pm-restore-location")
            expect(location).to_have_text(str(group.folder / "archives" / store.scope.owner))
            assert location.evaluate("(e)=>e.scrollWidth<=e.clientWidth+1")
            assert "WAIT-ONLY-B1" not in page.locator("[data-pm-area]").inner_text()
            page.locator("[data-pm=cancel]").click()
        assert renewal_data.stamp(root) == before
        with tools(args, root) as ask:
            assert "WAIT-ONLY-B1" not in str(ask("recall", query="WAIT-ONLY-B1"))
        print("PASS B1 button, migration, cancellation, path disclosure, narrow view, backup and no pending leak")


def window_export(home, store, selections, action):
    """功能名：在主线程释放测试用桌面。适用条件：同一个进程反复打开不同 Tcl 解释器。
    子功能：窗口关闭后收回仍由界面对象交叉引用的控件。不适用条件：不在后台线程回收图形资源。
    """
    import gc
    try:
        drive_window(home, store, selections, action)
    finally:
        gc.collect()


def drive_window(home, store, selections, action):
    """功能名：点选工作台并走完原生对话流程。适用条件：已建立的临时人格。
    子功能：隔离网络、捕获浏览器请求，只替换系统选址和消息框。不适用条件：不代替真人理解或跨设备验收。
    """
    from time import monotonic
    from tkinter import Tk
    from unittest.mock import patch
    from playwright.sync_api import sync_playwright
    from lingshu.desktop import Launcher
    from scripts.v4_qa import CPU_BROWSER

    top = Tk()
    top.withdraw()
    app = Launcher(top)
    try:
        addr = app.service.start("open_instance", store.path.parent)
        with (sync_playwright() as engine,
              patch("tkinter.filedialog.asksaveasfilename", side_effect=list(map(str, selections))),
              patch("tkinter.messagebox.askyesno", return_value=True) as locations,
              patch("tkinter.messagebox.showwarning") as warning,
              patch("tkinter.messagebox.showinfo") as info,
              patch("tkinter.messagebox.showerror") as failed):
            browser = engine.chromium.launch(args=CPU_BROWSER)
            try:
                page = browser.new_page(viewport={"width": 1360, "height": 920})
                events = []
                page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(addr) else route.abort())
                page.on("request", lambda request: events.append([request.url, request.post_data]))
                page.set_default_timeout(8500)
                page.goto(addr)
                assert not Persona(store).settings()[0]
                page.locator("#rail [data-id=directory]").click()
                page.locator("[data-pm=history]").click()
                page.locator("[data-pm=export]").click()
                page.locator("[data-pm=" + action + "]").click()
                until = monotonic() + 22
                while monotonic() < until and not (info.called or failed.called):
                    top.update()
                    page.wait_for_timeout(50)
                assert not failed.called, failed.call_args
                assert info.called and "完整核验" in info.call_args.args[1]
                if len(selections) == 3:
                    assert not selections[1].exists() and warning.called
                    assert "同步到 OneDrive" in locations.call_args.kwargs["detail"]
                assert all(p.is_file() and p.name not in str(events) for p in [selections[0], selections[-1]])
                assert "AGE-SECRET" not in str(events) and not app.backup.guard.locked()
            finally:
                browser.close()
    finally:
        app.service.stop()
        top.destroy()


def protected_export(args):
    """功能名：验证当前账户保护。适用条件：Windows 临时实际账户和独立的助手环境。
    子功能：锁内取样、另起进程解密、收尾与异常对照。不适用条件：不假装更换了系统账户。
    """
    from subprocess import run
    import sys
    from unittest.mock import patch
    from lingshu.adapters import backup_package as archive
    from lingshu.adapters import backup_seal
    from lingshu.kernel import Rejected
    from lingshu.studio.session import Session

    with workspace() as (home, group, store):
        user = Persona(store)
        second = add(group, store)
        original = store.path.parent
        target = home / "候选文件.lingshu"
        fresh = home / "恢复核对"
        with tools(args, original) as ask:
            mode(user, "full")
            assert ask("remember", title="合成题名B二", content="CH-7-HIDDEN", area="common")["status"] == "saved"
            mode(user, "ask")
            assert ask("remember", title="合成待处理", content="WAIT-4-CHECK")["status"] == "pending"
            assert "CH-7-HIDDEN" in str(ask("recall", query="合成题名B二"))
        before = renewal_data.stamp(original)
        other = renewal_data.stamp(second.path.parent)
        session = Session(store, persona=user)
        inputs = dict(op="instance", config=session.config, command="personas")
        for extras in ({}, {"path": str(target)}):
            try:
                session.request(dict(inputs, input=dict(action="export_account", **extras)))
            except Rejected as exc:
                assert str(exc) in {"backup_desktop", "arguments"}
            else:
                raise AssertionError("unexpected export outside desktop")
        assert not target.exists()
        with patch.object(backup_seal, "provider", side_effect=Rejected("backup_component")):
            try:
                archive.export(store, target)
            except Rejected as exc:
                assert str(exc) == "backup_component" and not target.exists()
            else:
                raise AssertionError("missing provider must fail closed")
        window_export(home, store, [home / "界面测试.lingshu"], "export_account")
        receipt = archive.export(store, target)
        assert receipt["checked"] and receipt["count"] >= 3
        binary = target.read_bytes()
        for value in ("合成题名B二", "CH-7-HIDDEN", "WAIT-4-CHECK", "journal.sqlite3", "originals/", store.scope.owner):
            assert value.encode("utf8") not in binary
        try:
            archive.export(store, target)
        except Rejected as exc:
            assert str(exc) == "backup_exists" and binary == target.read_bytes()
        else:
            raise AssertionError("unexpected overwrite")
        code = """
from pathlib import Path
from tempfile import TemporaryFile
from lingshu.adapters import backup_package as b
import sys
p = Path(sys.argv[1])
with TemporaryFile(dir=p.parent) as stream:
    b.seal.unseal(p,stream)
    info=b.unpack(stream,'account',p.parent/'恢复核对')
    assert b.renewal_data.describe(p.parent/'恢复核对',legacy=False)==info['overview']
"""
        run([sys.executable, "-X", "utf8", "-B", "-c", code, str(target)], check=True, timeout=60)
        assert renewal_data.describe(fresh, legacy=False) == renewal_data.describe(original, legacy=False)
        from lingshu.adapters.instance_data import catalog
        with catalog(store) as db:
            salts = [item[0] for item in db.execute("SELECT salt FROM host_chats")]
        assert salts and all(len(value) == 32 and value not in (fresh / "journal.sqlite3").read_bytes() for value in salts)
        assert (fresh / "journal.json").read_bytes() == (original / "journal.json").read_bytes()
        assert renewal_data.stamp(original) == before and renewal_data.stamp(second.path.parent) == other
        assert not group.request(store, dict(action="history"))["items"]
        with tools(args, original) as ask:
            assert "CH-7-HIDDEN" in str(ask("recall", query="合成题名B二"))
        with tools(args, fresh) as ask:
            if args.dsh:
                assert "chat_disabled" in str(ask("memory_status"))
            assert ask("memory_status", chat="fresh")["mode"] == "ask"
            assert "CH-7-HIDDEN" in str(ask("recall", chat="fresh", query="合成题名B二"))
            assert "WAIT-4-CHECK" not in str(ask("recall", chat="fresh", query="WAIT-4-CHECK"))
        print("PASS B2 real account, second process, private inventory, no plaintext, no overwrite, other untouched")


def portable_export(args):
    """功能名：验证换机备份。适用条件：真实宿主写入独立合成记录。
    子功能：点选另存、同目录拒绝、同步提醒、缺件错件、截断和写出中止。不适用条件：本步骤不声称用过另一台电脑。
    """
    from tempfile import TemporaryFile
    from unittest import TestCase
    from unittest.mock import patch
    import errno
    from lingshu.adapters import backup_package as b, backup_seal as seal
    from lingshu.kernel import Rejected
    from lingshu.studio.backup_window import message

    check = TestCase()
    with workspace() as (home, group, store):
        root = store.path.parent
        other = add(group, store)
        owner = Persona(store)
        with tools(args, root) as ask:
            mode(owner, "full")
            assert ask("remember", title="换机核验", content="KITE-468", area="common")["status"] == "saved"
            mode(owner, "ask")
            assert ask("remember", title="等待确认", content="WAIT-479")["status"] == "pending"
        original = renewal_data.stamp(root), renewal_data.stamp(other.path.parent)
        from lingshu.studio.backup_window import recovery_folder
        with patch.object(Path, "home", return_value=home):
            expected_folder = home / "Documents"
            assert recovery_folder(home / "备份.lingshu") == home
            assert not expected_folder.exists()
            expected_folder.mkdir()
            assert recovery_folder(home / "备份.lingshu") == expected_folder
            with patch.dict(os.environ, OneDrive=str(expected_folder)):
                assert recovery_folder(home / "备份.lingshu") == home
        first = home / "OneDrive - Demo" / "甲"
        second = home / "OneDrive - Demo" / "乙"
        first.mkdir(parents=True)
        second.mkdir()
        box, key = first / "配套备份.lingshu", second / "单独保管.lingshu-key"
        window_export(home, store, [box, first / "same", key], "export_portable")
        raw, secret = box.read_bytes(), key.read_bytes()
        assert not any(value in raw for value in (b"KITE-468", b"WAIT-479", seal.read_recovery(key)))
        assert b"KITE-468" not in secret and seal.sync_label(home / "other") is None
        copy = home / "third"
        different = second / "another"
        result = b.export(store, copy, different)
        assert result["kind"] == "portable" and different.read_bytes() != secret
        with check.assertRaisesRegex(Rejected, "backup_separate"):
            b.export(store, home / "one", home / "two")
        with check.assertRaisesRegex(Rejected, "backup_exists"):
            b.export(store, home / "another", key)
        with TemporaryFile(dir=home) as stream:
            for missing in (None, home / "not-here", different):
                with check.assertRaisesRegex(Rejected, "backup_missing|backup_pair"):
                    seal.unseal(box, stream, missing)
            copy.write_bytes(raw[:-1])
            with check.assertRaises(Rejected):
                seal.unseal(copy, stream, key)
        created = []
        with patch.object(b, "deliver", side_effect=OSError(errno.ENOSPC, "full")):
            with check.assertRaises(OSError) as error:
                b.export(store, first / "failed", second / "kept", created)
            assert "空间" in message(error.exception)
        assert not (first / "failed").exists() and created == [second / "kept"] and created[0].is_file()
        assert box.read_bytes() == raw and key.read_bytes() == secret
        recovered = home / "checked"
        with TemporaryFile(dir=home) as stream:
            seal.unseal(box, stream, key)
            info = b.unpack(stream, "portable", recovered)
        assert info["overview"] == renewal_data.describe(recovered, legacy=False)
        assert b.inventory(recovered, "portable")["files"] == info["files"]
        assert original == (renewal_data.stamp(root), renewal_data.stamp(other.path.parent))
        with tools(args, recovered) as ask:
            assert "KITE-468" in str(ask("recall", query="换机核验", chat="new"))
            assert "WAIT-479" not in str(ask("recall", query="WAIT-479", chat="new"))
        _, enabled, rev = owner.settings()
        owner.configure(True, enabled, rev)
        with tools(args, root) as ask:
            assert ask("memory_status", chat="frozen")["paused"]
        # 先重新固定主机登记完成之后的工作库。
        paused = renewal_data.stamp(root)
        with TestCase().assertRaisesRegex(Rejected, "paused"):
            b.export(store, home / "paused.lingshu", second / "paused.lingshu-key")
        assert not (home / "paused.lingshu").exists() and not (second / "paused.lingshu-key").exists()
        assert renewal_data.stamp(root) == paused and owner.settings()[0]
        print("PASS B3 desktop, paired file, separation, warning, disk failure, wrong/missing/truncated, isolation, pause")


def samples(owner, amount):
    """功能名：制作逐条可判错的可见记录。适用条件：已确认的临时合成实例。
    子功能：按业务提交成批生成，保留独立题名、标记和原件号。不适用条件：不测并发或调整检索算法。
    """
    from hashlib import sha256
    from lingshu.adapters.persona_materials import notes
    records = []
    for i in range(1, amount + 1):
        token = sha256(f"b4-sample-{i}".encode()).hexdigest()[:16]
        title = f"观测活动 EVT-{i:05d}-{token[:8]}"
        records.append(("diary", title, title + "，叶片样本-" + token[8:]))
    with owner.store.lock:
        keys = notes(owner, records, "独立活动", labels=[("合成活动原件", "raw")] * amount)
    return {k: (title, content) for k, (_, title, content) in zip(keys, records, strict=True)}


def verify_originals(root, records):
    """功能名：逐件直接比对 Markdown。适用条件：带独立题名和标记的合成原件。
    子功能：与写入前的样本清单逐条核对，拒绝重号、缺失和拼接。不适用条件：不探查用户原件。
    """
    expected = dict(records.values())
    assert len(expected) == len(records)
    observed = {}
    for path in (root / "originals").rglob("*.md"):
        _, _, record = path.read_bytes().decode("utf8").partition("\n\n# ")
        title, _, body = record.partition("\n\n")
        if title.startswith("观测活动 EVT-"):
            assert title not in observed
            observed[title] = body
    assert observed == expected


def controls(ask, owner):
    """功能名：留下不同权限和版本的对照。适用条件：真实宿主与临时库。
    子功能：建立常用、私有、争议、撤回、保护、修改、人物及待批记录。不适用条件：不代替真实持有人审批。
    """
    from scripts.v11_revision import apply
    from scripts.v11_people import save
    mode(owner, "full")
    anchor = save(ask, title="冬季展览", content="我的朋友周扬喜欢摄影。KEEP-701", area="common")
    mark(owner, anchor["id"], "protected")
    save(ask, title="会话限定样本", content="ONLY-729", area="session")
    gone = save(ask, title="已撤记录", content="GONE-491", area="common")
    assert ask("forget", target=gone["id"])["status"] == "saved"
    old = save(ask, title="门牌校正", content="FORMER-913", area="common")["id"]
    apply(ask, "correct", old, content="CURRENT-915", version=old)
    left = save(ask, title="花卉原产地", content="DISPUTE-A-751", matter="花卉", area="common")
    right = save(ask, title="另一个原产地", content="DISPUTE-B-472", matter="花卉", area="common")
    apply(ask, "dispute", left["id"], items=[right["id"]])
    mode(owner, "ask")
    assert ask("remember", title="待确认", content="PEND-631", area="common")["status"] == "pending"
    mode(owner, "full")
    return anchor["id"]


def probe_samples(ask, records, anchor):
    """功能名：独立聊天从已启用副本取证。适用条件：刚恢复、默认人类批准的干净工作库。
    子功能：核对六个首位的原件编号和正文标记，错号无确证，私有与待批不泄露。不适用条件：不测试自然语言推理。
    """
    status = ask("memory_status", chat="restored")
    assert status["mode"] == "ask" and not status["paused"]
    keys = list(records)
    for pos in (0, 1, len(keys) // 4, len(keys) // 2, len(keys) - 2, len(keys) - 1):
        key = keys[pos]
        title, content = records[key]
        rows = ask("recall", query=title, chat="restored").get("items")
        assert rows and rows[0]["match"] == "literal" and content in str(rows[0]) and key in str(rows[0]), (
            pos, str(rows)[:320])
    assert not any(item["match"] == "literal" for item in
                   ask("recall", chat="restored", query="观测活动 EVT-98765-fff00000").get("items", []))
    for word in ("PEND-631", "ONLY-729", "GONE-491", "B4-OTHER", "FORMER-913", "DISPUTE-A-751"):
        result = ask("recall", chat="restored", query=word, cross=True)
        assert word not in str(result.get("items")), word
    assert "CURRENT-915" in str(ask("recall", query="门牌校正", chat="restored"))
    assert "周扬" in str(ask("recall", kind="people", chat="restored"))
    denied = ask("forget", target=anchor, chat="restored", reason="核对保护状态", cross=True)
    assert "cannot_forget" in str(denied), denied


def active_copy(args, home, box, key, records, anchor):
    """功能名：模拟新系统的独立应用目录。适用条件：已完成加密导出。
    子功能：拒绝正式入口读取未确认的内容，核对全量、旧权限和启用后行为。不适用条件：不替代双机验证。
    """
    from unittest import TestCase
    from unittest.mock import patch
    from lingshu.adapters import backup_restore, backup_places
    from lingshu.kernel import Rejected
    from lingshu.adapters.instance_data import catalog
    user = home / "new-machine"
    user.mkdir()
    with patch.dict(os.environ, dict(LOCALAPPDATA=str(user), HOME=str(user), USERPROFILE=str(user),
                                     DSH_HOME=str(user / "dsh"), CODEX_HOME=str(user / "codex"))):
        preview = backup_restore.Preview(box, key, owner_for=Persona)
        try:
            preview.review()
            assert not preview.shared and not preview.destination.exists()
            with TestCase().assertRaisesRegex(Rejected, "backup_preview"):
                open_instance(preview.copy)
            info = preview.info
            assert info["mode"] == "full" and info["people"] and info["pending"] == 1
            assert info["profile"]["confirmed"] and info["versions"] > info["active"]
            active = preview.activate()
            with TestCase().assertRaisesRegex(Rejected, "stale_snapshot"):
                preview.activate()
        finally:
            preview.close()
        assert active == backup_places.restored()[0]["root"] and not preview.area.exists()
        assert not (user / "codex").exists() and not (user / "dsh").exists()
        store = open_instance(active)
        with catalog(store) as db:
            assert db.execute("SELECT count(1) FROM requests WHERE state='pending'").fetchone() == (1,)
            assert not db.execute("SELECT 1 FROM conversations WHERE length(id)=64").fetchone()
        records_after = Persona(store).dashboard()["records"]
        assert next(r for r in records_after if r["id"] == anchor)["protection"]["protected"]
        actual = {note.id:(note.title, note.body) for batch in store.read().commits
                  for change in batch.changes if (note := change.note) and note.id in records}
        assert actual == records
        verify_originals(active, records)
        with tools(args, active) as ask:
            if args.dsh:
                assert "chat_disabled" in str(ask("memory_status"))
            probe_samples(ask, records, anchor)
        from lingshu.adapters import backup_package
        count = len(backup_package.inventory(active, "portable")["files"])
        print(f"PASS B4 checked {len(actual)}/{len(records)} + controls, files={count}, first 6/6, "
              "wrong ids, role, profile, approval, privacy and stale controls")


def restore_files(args):
    """功能名：同人格查看和全新恢复。适用条件：临时双人格及两套分离的宿主地址。
    子功能：写入对照并检查暂停、同人格不启用、全量和重开。不适用条件：不在日常实例运行。
    """
    from lingshu.adapters import backup_restore, backup_package as b
    from lingshu.kernel import Rejected
    from unittest import TestCase
    with workspace() as (home, group, store):
        other = add(group, store)
        root = store.path.parent
        with tools(args, other.path.parent) as ask:
            mode(Persona(other), "full")
            assert ask("remember", title="对照人格", content="B4-OTHER", area="common")["status"] == "saved"
        owner = Persona(store)
        with tools(args, root) as ask:
            anchor = controls(ask, owner)
        records = samples(owner, 4096 if args.full else 16)
        verify_originals(root, records)
        print("PASS B4 created", len(records), "synthetic activities", flush=True)
        with tools(args, root) as ask:
            keys = list(records)
            for pos in (0, 1, len(keys) // 4, len(keys) // 2, len(keys) - 2, len(keys) - 1):
                key = keys[pos]
                title, content = records[key]
                rows = ask("recall", query=title, chat="before").get("items")
                assert rows and rows[0]["match"] == "literal" and content in str(rows[0]) and key in str(rows[0]), (
                    "before", pos, str(rows)[:320])
        box = home / "portable.lingshu"
        folder = home / "away"
        folder.mkdir()
        key = folder / "other.lingshu-key"
        info = b.export(store, box, key)
        print("PASS private manifest", info["count"], "files, excluding locks and other instances", flush=True)
        original = renewal_data.stamp(root), renewal_data.stamp(other.path.parent)
        duplicate = backup_restore.Preview(box, key, group, store, owner_for=Persona)
        try:
            assert duplicate.review().shared
            assert duplicate.info["owner"] == store.scope.owner
            with TestCase().assertRaisesRegex(Rejected, "backup_duplicate"):
                duplicate.activate()
        finally:
            duplicate.close()
        print("PASS B4 same owner read-only, no live activation", flush=True)
        active_copy(args, home, box, key, records, anchor)
        assert original == (renewal_data.stamp(root), renewal_data.stamp(other.path.parent))


def main():
    """功能名：启动一端备份验收。适用条件：离线测试环境和真实宿主程序。
    子功能：检查设备屏蔽和单端参数。不适用条件：不启动模型或访问用户实例。
    """
    parser = ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--dsh", type=Path)
    group.add_argument("--codex", type=Path)
    parser.add_argument("--node", type=Path)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--legacy", type=Path)
    parser.add_argument("--stage", choices=["B0", "B1", "B2", "B3", "B4", "B5", "B6"], required=True)
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--desktop", action="store_true")
    args = parser.parse_args()
    if not __debug__ or os.environ.get("CUDA_VISIBLE_DEVICES") != "-1":
        parser.error("需要启用断言和继承的 GPU 屏蔽")
    if args.dsh and not args.node:
        parser.error("缺少 Node")
    if args.stage == "B0":
        baseline(args)
        if args.legacy:
            migrated(args)
    elif args.stage == "B1":
        guidance(args)
    elif args.stage == "B2":
        protected_export(args)
    elif args.stage == "B3":
        portable_export(args)
    elif args.stage == "B5":
        from scripts.v4_b_failures import exercise
        exercise(args)
    elif args.stage == "B6":
        from scripts.v4_b_handoff import exercise
        from scripts.v4_b_pending import exercise as feedback
        exercise(args)
        feedback(args)
    elif args.desktop:
        from scripts.v4_b_windows import exercise
        exercise(args)
    else:
        restore_files(args)


if __name__ == "__main__":
    main()
