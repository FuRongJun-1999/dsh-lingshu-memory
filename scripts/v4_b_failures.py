"""单端故障验收，使用合成原件和临时连接，不读日常助手配置。"""

from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
import gc
from hashlib import sha256
from io import BytesIO
import os
from subprocess import run
import sys
from time import monotonic, sleep
import tkinter as tk
from unittest import TestCase
from unittest.mock import patch

from lingshu.adapters import backup_format
from lingshu.adapters import assistant, backup_package as package, backup_restore as restore
from lingshu.adapters import backup_places as places, backup_scratch as scratch, backup_seal as seal
from lingshu.adapters import renewal_data
from lingshu.adapters.durability import ExclusiveFileLock, LockBusyError
from lingshu.adapters.instance import open_instance
from lingshu.desktop import Launcher
from lingshu.kernel import Rejected
from lingshu.persona import Persona
from lingshu.studio.backup_window import message
from scripts.persona_directory import add, workspace
from scripts.v4_b_windows import button, children
from scripts.v4_feedback import tools

TEST = TestCase()


def bad_lists(home, box, key):
    """功能名：测试外部封装的错误内容。适用条件：来自本脚本临时实例的合法包。
    子功能：验证截断、损坏、错误版本、非法位置与过量，另做有效封装内业务归属和文件不一致。
    不适用条件：不打开来路不明的下载或用户文件。
    """
    raw = box.read_bytes()
    invalid = home / "bad.lingshu"
    for value in (raw[:8], raw[:-1], raw + b"x", raw[:-1] + bytes([raw[-1] ^ 1])):
        invalid.write_bytes(value)
        with TEST.assertRaises(Rejected):
            seal.unseal(invalid, BytesIO(), key)
    decoded = BytesIO()
    seal.unseal(box, decoded, key)
    data = package.unpack(decoded, "portable")
    plain = decoded.getvalue()
    payload = plain[4 + int.from_bytes(plain[:4], "big"):]
    header = package.canonical(data)
    wrong = dict(data, format=2)
    for raw in (b'{"format":1,' + header[1:], package.canonical(wrong),
                b'{"files":{},"extra":null}', b"{", header + b" "):
        with TEST.assertRaises(Rejected):
            package.unpack(BytesIO(len(raw).to_bytes(4, "big") + raw + payload), "portable", home / "unused")
    assert not (home / "unused").exists()
    for name in ("../unexpected", "//share/target", "C:/bad", "nul", "con.txt", "run.py", "journal.sqlite3:other",
                 "journal.JSON", "originals/diary/11/" + "1" * 64 + ".md/extra", "/users/key"):
        item = deepcopy(data)
        item["files"][name] = [15, "a" * 64]
        with TEST.assertRaises(Rejected):
            package.inspect(item, "portable")
    with patch.object(backup_format, "MAX_FILES", 1), TEST.assertRaises(Rejected):
        package.inspect(data, "portable")
    item = deepcopy(data)
    item["files"]["journal.json"][0] = seal.MAX_ARCHIVE + 1
    with TEST.assertRaises(Rejected):
        package.inspect(item, "portable")
    link = home / "linked"
    os.link(box, link)
    try:
        with TEST.assertRaises(OSError):
            seal.reader(link)
    finally:
        link.unlink()
    for i in range(2):
        item = deepcopy(data)
        if i == 0:
            item["overview"]["owner"] = "0" * 32
        else:
            item["files"]["journal.json"][1] = "0" * 64
        raw = package.canonical(item)
        bad = home / f"forged{i}.lingshu"
        other = key.with_name(str(i))
        seal.seal(BytesIO(len(raw).to_bytes(4, "big") + raw + payload), bad, other)
        preview = restore.Preview(bad, other, owner_for=Persona)
        try:
            with TEST.assertRaises(Rejected):
                preview.review()
            assert not preview.ready
        finally:
            preview.close()
    assert not places.restored() and not scratch.abandoned()
    print("PASS B5.1 paths, duplicates, extra, oversized, wrong format, hardlink, truncated, wrong owner and digest")


@contextmanager
def fresh(home, name):
    """功能名：在隔离用户区执行验证。适用条件：当前设备的临时目录。
    子功能：不继承来源登记目录或两端连接。不适用条件：不算跨机或异账户实测。
    """
    area = home / name
    area.mkdir()
    with patch.dict(os.environ, dict(HOME=str(area), USERPROFILE=str(area), LOCALAPPDATA=str(area),
                                     CODEX_HOME=str(area / "codex"), DSH_HOME=str(area / "dsh"))):
        yield area


def changed(home, box, key, store):
    """功能名：测试锁和单次确认。适用条件：一套已有资料、独立目标。
    子功能：模拟换包、过期和已占用位置，拒绝旧的工作库印记。不适用条件：不同时运行压力任务。
    """
    with patch.object(store.lock, "_timeout_s", 0.05), ExclusiveFileLock(store.lock._path):
        with TEST.assertRaises(LockBusyError):
            package.export(store, home / "locked")
    assert not (home / "locked").exists()
    with fresh(home, "second") as base:
        current = open_instance(base / "unrelated", create=True)
        for action in ("source", "target", "expired", "preview", "work", "extra", "before"):
            another = base / (action + ".lingshu")
            another.write_bytes(box.read_bytes())
            preview = restore.Preview(another, key, store=current, owner_for=Persona)
            try:
                if action == "before":
                    another.write_bytes(b"changed")
                    with TEST.assertRaisesRegex(Rejected, "history_changed"):
                        preview.review()
                    continue
                assert not preview.review().shared and preview.info["sampled"] > 0
                assert preview.info["people"] >= 2 and preview.info["relations"] == 1
                if action == "source":
                    another.write_bytes(b"changed")
                elif action == "expired":
                    preview.until = 0.0
                elif action == "target":
                    preview.target.mkdir(parents=True)
                elif action == "work":
                    user = Persona(current)
                    user.switch("full", user.dashboard()["revision"])
                    keep = renewal_data.stamp(current.path.parent)
                elif action == "extra":
                    extra = preview.copy / "keep-this"
                    extra.write_bytes(b"keep")
                else:
                    preview.info["mode"] = "unknown"
                with TEST.assertRaises(Rejected):
                    preview.activate()
                with TEST.assertRaisesRegex(Rejected, "stale_snapshot"):
                    preview.activate()
                if action == "target":
                    assert not list(preview.target.iterdir())
                    preview.target.rmdir()
                elif action == "work":
                    assert renewal_data.stamp(current.path.parent) == keep
                elif action == "extra":
                    assert extra.read_bytes() == b"keep"
                    extra.unlink()
            finally:
                preview.close()
        assert not places.restored() and not scratch.abandoned()
    print("PASS B5.2 contention and seven stale or changed choices, no unexpected activation")


def click_path(steps, choices=(), *, restart=False, sync_loss=False):
    """功能名：点验失败和后续操作按钮。适用条件：临时本机界面。
    子功能：仅代填系统文件选择，检查原生弹窗和实际清理动作。不适用条件：不控制用户窗口。
    """
    top = tk.Tk()
    top.withdraw()
    app = Launcher(top)
    limit = monotonic() + 25
    todo = list(steps)
    errors = []

    def advance():
        """功能名：核对文字后触发真实 Tk 回调。适用条件：当前启动窗口及其子窗口。
        子功能：核对提示、按钮、敏感内容和超时退出。不适用条件：不通过直接调用回调跳步。
        """
        windows = [w for w in children(top) if isinstance(w, tk.Toplevel) and w is not app.backup.progress]
        try:
            assert monotonic() < limit, ("timeout", todo[:1])
            if windows:
                view = windows[-1]
                title, expected = todo.pop(0)
                names = [str(w.cget("text")) for w in children(view) if isinstance(w, (tk.Label, tk.Button))]
                labels = "\n".join(names) + "".join(w.get("1.0", "end") for w in children(view) if isinstance(w, tk.Text))
                assert expected in labels and title in names, (title, expected, names[:1])
                assert "B5-PEND" not in labels and "AGE-SECRET" not in labels
                if "不能识别" in labels and "查看检查结果" in names:
                    assert "查看更新" in names
                if todo:
                    top.after(75, advance)
                button(view, title).invoke()
            else:
                top.after(75, advance)
        except Exception as exc:
            errors.append(exc)
            for view in reversed(windows):
                view.destroy()

    try:
        with patch("tkinter.filedialog.askopenfilename", side_effect=[str(p) for p in choices]), \
                patch("tkinter.messagebox.showwarning") as warning, patch("tkinter.messagebox.showinfo") as info:
            top.after(90, advance)
            if not restart:
                button(top, "从文件恢复").invoke()
            while todo or app.backup.guard.locked():
                if errors:
                    raise errors[0]
                assert monotonic() < limit, todo[:1]
                top.update()
                sleep(.02)
            assert not errors, errors
            assert not app.backup.guard.locked()
            if sync_loss:
                assert warning.called and "已启用" in warning.call_args.args[1]
                assert "未确认写盘完成" in warning.call_args.kwargs["detail"]
                current = places.restored()[0]["root"]
                button(top, "查看保存位置").invoke()
                assert info.called and str(current) in info.call_args.kwargs["detail"]
                assert Persona(open_instance(current)).dashboard()["mode"] == "ask"
            else:
                assert not warning.called and not info.called
    finally:
        app.service.stop()
        top.destroy()


def interruption(home, point):
    """功能名：在子进程实际中断。适用条件：临时导出、待确认和刚登记完成三个时刻。
    子功能：越过正常 finally 清理，父进程重新打开检查残留。不适用条件：不模拟设备断电或操作真实程序。
    """
    program = r"""
import os
from pathlib import Path
import sys
from unittest.mock import patch
from lingshu.adapters import backup_restore as restore, backup_package as package
from lingshu.adapters.instance import open_instance
from lingshu.persona import Persona
folder = Path(sys.argv[1])
if sys.argv[2] == "export":
    with patch.object(package, "scrub", side_effect=lambda *_, **__: os._exit(74)):
        package.export(open_instance(folder / "first"), folder / "not-saved")
    raise AssertionError("unexpected export completion")
v = restore.Preview(folder / "backup.lingshu", folder / "separate" / "companion", owner_for=Persona)
v.review()
assert not v.shared
if sys.argv[2] == "after":
    with patch.object(restore, "fsync_dir", side_effect=lambda *_: os._exit(74)):
        v.activate()
    raise AssertionError("unexpected completion")
os._exit(74)
"""
    child = run([sys.executable, "-B", "-X", "utf8", "-c", program, str(home), point], timeout=30)
    assert child.returncode == 74
    left, = scratch.abandoned()
    assert left.is_dir()
    return left


def interrupted(home):
    """功能名：检查遗留、占用和已启用实例。适用条件：每次独立模拟新的登录目录。
    子功能：退出后在原生入口重试，拒绝未确认开库和误删已启用的记忆。不适用条件：不操纵生产系统。
    """
    for point in ("export", "before", "after"):
        with fresh(home, "stop-" + point):
            left = interruption(home, point)
            if point == "after":
                path = places.restored()[0]["root"]
                keep = renewal_data.stamp(path)
                assert Persona(open_instance(path)).dashboard()["mode"] == "ask"
            else:
                assert not places.restored()
                marker, = left.rglob("journal.json")
                with TEST.assertRaisesRegex(Rejected, "backup_preview"):
                    open_instance(marker.parent)
            if point == "before":
                with patch.object(scratch, "clean", side_effect=PermissionError()):
                    click_path([("查看位置", "明文"), ("返回", str(left)),
                                ("重试清理", "临时资料"), ("稍后处理", "无法确认归属")], restart=True)
                assert left.exists()
                gc.collect()
            top = tk.Tk()
            top.withdraw()
            app = Launcher(top)
            try:
                top.after_cancel(app.backup.check_timer)
                with patch.object(app.backup, "cleanup_dialog", side_effect=AssertionError("avoidable prompt")):
                    app.backup.check_leftovers()
                assert not app.backup.guard.locked()
            finally:
                top.destroy()
            gc.collect()
            assert not left.exists() and not scratch.abandoned()
            if point == "after":
                assert renewal_data.stamp(path) == keep and places.restored()[0]["root"] == path
    print("PASS B5.3 interrupted at export, before and after activation, startup prompt, cleanup retry and kept activation")


def custom_location(home, box, key):
    """功能名：重开启动页识别自选位置。适用条件：此前没有导出登记的模拟新环境。
    子功能：真实打开一次自选实例后，关闭工作台再从文件核验。不适用条件：不遍历其他硬盘目录。
    """
    with fresh(home, "custom"):
        root = home / "first"
        top = tk.Tk()
        top.withdraw()
        app = Launcher(top)
        try:
            with patch("tkinter.filedialog.askdirectory", return_value=str(root)), patch("webbrowser.open", return_value=True):
                app.choose("open_instance")
                assert app.url and app.service.server
        finally:
            app.service.stop()
            top.destroy()
        preview = restore.Preview(box, key, owner_for=Persona)
        try:
            assert preview.review().shared
            with TEST.assertRaisesRegex(Rejected, "backup_duplicate"):
                preview.activate()
        finally:
            preview.close()
    gc.collect()


def feedback(home, box, key):
    """功能名：核对人能照着操作的提示。适用条件：仅本次合成备份和选择器。
    子功能：版本、账户、配套文件、空间、取消和重新选择。不适用条件：低空间与当前账户不可用由故障注入，不改变系统。
    """
    custom_location(home, box, key)
    with fresh(home, "late"), patch.object(restore, "fsync_dir", side_effect=OSError()):
        click_path([("在本机核验", "明文"), ("启用此人格", "联系人")], [box, key], sync_loss=True)
    gc.collect()
    bad = home / "unsupported"
    bad.write_bytes(b"wrong-file")
    click_path([("查看检查结果", "不能识别"), ("返回", "不能识别"), ("换一份备份", "查看更新"),
                ("取消", "明文")], [bad, box, key])
    gc.collect()
    with patch.object(scratch, "capacity", side_effect=scratch.LowSpace(1024**2 + 1)):
        click_path([("在本机核验", "明文"), ("重试", "2 MB"), ("取消", "明文")], [box, key, box, key])
    gc.collect()
    account = home / "windows-only"
    with seal.writer(account) as out:
        out.write(seal.MAGIC + (4).to_bytes(4, "big") + b"none")
    click_path([("在本机核验", "Windows"), ("返回", "原来的 Windows 账户")], [account])
    gc.collect()
    click_path([("在本机核验", "配套"), ("返回", "配套")], [box, bad])
    gc.collect()
    with patch.object(scratch, "clean", side_effect=PermissionError()):
        click_path([("取消", "明文"), ("稍后处理", "临时资料")], [box, key])
    gc.collect()
    assert scratch.abandoned()
    # 自动回收暂时不可用时，保留持有人重新核对的按钮。
    with patch.object(scratch, "automatic", return_value=False):
        click_path([("重试清理", "明文")], restart=True)
    gc.collect()
    assert not scratch.abandoned()
    assert "占用" in message(LockBusyError("LOCK_BUSY"))
    assert "空间" in message(scratch.LowSpace(10))
    print("PASS B5.4 native dialogs, version, file pair, original account, retry, cancel, space and cleanup")


def evidence(store, other, previous, box, key, configs):
    """功能名：固定受保护的五类试样。适用条件：已经生成同批导出。
    子功能：逐项读取工作库、旧快照、另一人格、两端连接和外部文件。不适用条件：不输出内容或恢复材料。
    """
    return (renewal_data.stamp(store.path.parent), renewal_data.stamp(other.path.parent),
            renewal_data.stamp(previous), *(sha256(item.read_bytes()).digest() for item in [box, key, *configs]))


def exercise(args):
    """功能名：在实际宿主中建立对照并逐组检查。适用条件：一次只选择一端。
    子功能：同名人物、关系和待批经 MCP 建立，故障前后复核所有受保护的原件和配置，再重开确认。不适用条件：不使用模型。
    """
    with workspace() as (home, group, store):
        other = add(group, store)
        root = store.path.parent
        configs = []
        for host in ("dsh", "codex"):
            path = assistant._location(host, root)
            assert path.is_relative_to(home)
            response = assistant.setup(root, dict(host=host, action="connect"))
            assert response["state"] == "ready", (host, response["state"])
            configs.append(path)
        owner = Persona(store)
        with tools(args, root) as ask:
            owner.switch("full", owner.dashboard()["revision"])
            ref = ask("remember", title="湖边整理", content="B5-ORIGINAL", area="common")["id"]
            ids = [ask("remember", part="person", name="叶晴", caption=caption)["person_id"] for caption in ("甲", "乙")]
            link = ask("remember", part="relation", left=ids[0], right=ids[1],
                       label="合成合作", origin="observed", basis=[ref])
            assert link["status"] == "saved"
            owner.switch("ask", owner.dashboard()["revision"])
            assert ask("remember", title="保留草稿", content="B5-PEND", area="common")["status"] == "pending"
        saved = group.request(store, dict(action="backup"))
        previous = group.folder / "archives" / store.scope.owner / saved["id"] / "data"
        box = home / "backup.lingshu"
        key = home / "separate" / "companion"
        key.parent.mkdir()
        package.export(store, box, key)
        protected = store, other, previous, box, key, configs
        fixed = evidence(*protected)
        for probe, arguments in ((bad_lists, (home, box, key)), (changed, (home, box, key, store)),
                                 (interrupted, (home,)), (feedback, (home, box, key))):
            probe(*arguments)
            assert fixed == evidence(*protected), probe.__name__
            assert not scratch.abandoned() and not places.restored()
        with tools(args, root) as ask:
            assert ask("memory_status", chat="reopen")["mode"] == "ask"
            assert "B5-ORIGINAL" in str(ask("recall", query="湖边整理", chat="reopen", cross=True))
            assert "B5-PEND" not in str(ask("recall", query="保留草稿", chat="reopen", cross=True))
        assert len(owner.dashboard()["pending"]) == 1
        print("PASS B5 original, other persona, old snapshot, both configs and external pair after each group")
