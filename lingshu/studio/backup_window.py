"""本机备份交互。浏览器能请求打开选择器，不能传入文件名、导出目录或解锁材料。"""

from __future__ import annotations

from datetime import datetime
import errno
import os
from pathlib import Path
from queue import Empty, Queue
from threading import Lock, Thread, RLock

from ..adapters import backup_jobs, backup_package, backup_places, backup_restore, backup_seal, backup_scratch
from ..adapters.startup import storage_hint
from ..adapters import persona_registry, persona_transfer, backup_access
from ..kernel.model import check

ERRORS = {
    "paused": "记忆已暂停，只能查看。请先点「恢复记忆」，再重新发起这项操作。",
    "stale_snapshot": "选择已过期，原有资料保留。请回到当前人格重新核对。",
    "LOCK_BUSY": "文件正在写入。请保留原件，等写入完成后点「重试」。",
    "LOCK_UNAVAILABLE": "无法打开资料文件。请确认设备和读写权限，再点「重试」。",
    "disconnect_first": "本机的助手仍有连接，或暂时无法检查。请到「人格」断开该人格的助手后重试。",
    "backup_frozen": "此人格已移交，原库保留并停止写入。要取消迁移，请从启动页选择「迁移中的原库」。",
    "history_unknown": "没有可核对的共同历史。请保留两份原件，单独核对。",
    "backup_duplicate": "同一人格已有主要工作库。请保留原库，或先核对两份历史再决定。",
    "backup_cleanup": "可能还有一份明文临时资料留在这台电脑上。请检查位置并重试清理。",
    "backup_busy": "正在备份或核验其他文件。请完成后再试。",
    "backup_preview": "这个目录只供核验。请先在恢复窗口核对人格。",
    "older_instance": "这份资料需要先用原来的程序完成升级，再重新导出。",
    "newer_instance": "本程序不支持这份资料的版本。请查看更新，保留原件。",
    "backup_entry": "暂时无法核对恢复目录。请保留本机文件和原备份，再试一次。",
    "stale_snapshot": "预览已经过期或用过。请重新选择文件核对。",
    "integrity": "内容、归属或记录历史未通过检查。请换一份完整的备份。",
    "profile_core": "人格版本与本机约定不符。请保留文件，核对程序版本。",
    "profile_conflict": "这份人格和通用价值观有冲突，已停止启用。请核对原来的人格。",
    "backup_component": "加密组件不可用。请用完整的灵枢安装包重试，未改用明文。",
    "backup_windows": "这台设备不支持 Windows 当前账户保护。请用换机备份。",
    "backup_account": "Windows 暂时无法保护这份文件。请核对当前账户后重试。",
    "backup_key": "无法解锁。请确认使用的是原来的 Windows 账户和原设备。",
    "backup_pair": "现在打不开。请选这份备份配套的恢复文件，并确认两份文件都完整。",
    "backup_missing": "找不到配套的恢复文件。请选择一起生成的那份。原库还在时，也可以重新导出。",
    "backup_separate": "请将恢复文件放在另一个文件夹，最好选择另一台离线设备。",
    "backup_location": "所选位置不可用或已变化。请重新选择独立的本机文件夹。",
    "backup_exists": "这里已经有同名文件，已保留原件。请换个位置或名称。",
    "backup_invalid": "备份内容未通过核对。请换一份完整的备份。",
    "backup_format": "不能识别这个备份版本。请核对文件，或用支持该版本的灵枢打开。",
    "backup_size": "文件大小或数量超出可处理范围。请确认选中的是完整的灵枢备份。",
    "backup_delivery": "写出后复查没有通过，请保留上一份可用备份，换位置重试。",
    "history_changed": "核对时资料有变化。请重新查看当前人格，再试一次。",
    "stop_writers": "资料正在使用。请等写入结束后重试。",
    "stale_settings": "人格或设置已变化。请重新打开当前人格的备份页，确认后再试。",
}


def message(exc: Exception) -> str:
    """功能名：给出本机下一步。适用条件：备份窗口捕获失败。
    子功能：只显示可判断的原因和操作，不回显路径、秘密或内部错误。不适用条件：不宣称资料已清理。
    """
    if isinstance(exc, backup_scratch.LowSpace):
        return f"磁盘空间不足。预计还需至少 {exc.missing_mb} MB。请释放空间或换一个位置后重试。"
    if isinstance(exc, PermissionError):
        if getattr(exc, "winerror", None) in (32, 33):
            return "文件正被其他程序占用。请先关闭使用它的窗口，再重试。已写出的文件会保留。"
        return "没有读写这个位置的权限。请保留原件，选择其他可用文件夹重试。"
    if isinstance(exc, FileNotFoundError):
        return "找不到选中的文件或位置。请确认设备已连接，再重新选择。"
    if isinstance(exc, FileExistsError):
        return ERRORS["backup_exists"]
    if hint := storage_hint(exc):
        return hint
    if isinstance(exc, OSError) and exc.errno == errno.ENOSPC:
        return "磁盘空间不足。请释放空间或换一个位置后重试。"
    return ERRORS.get(str(exc), "没有完成这次操作。请核对文件、保存位置和读写权限后重试。")


def recovery_folder(path: Path) -> Path:
    """功能名：建议配套文件选址起点。适用条件：本机持有人已选好备份位置。
    子功能：使用个人目录，必要时仅检查已有文档目录，仍由人选定离线位置。不适用条件：不默认进入上一级公共目录或替用户选盘。
    """
    home = Path.home()
    if home == path.parent:
        docs = home / "Documents"
        try:
            backup_seal.local(docs / "恢复文件.lingshu-key")
            if backup_seal.sync_label(docs) is None:
                return docs
        except (OSError, ValueError):
            pass
    return home


class BackupWindow:
    """界面线程处理文件选择，单个后台任务处理本机快照。"""

    def __init__(self, launcher, owner_for):
        """功能名：准备本机操作队列。适用条件：桌面程序已启动。
        子功能：只允许一个待办，按事件循环取回结果。不适用条件：不启动常驻服务。
        """
        self.app = launcher
        self.owner_for = owner_for
        self.preview = None
        self.operation = self.valid = None
        self.root = launcher.root
        self.guard = Lock()
        self.lifecycle = RLock()
        self.worker = self.task = self.progress = None
        self.running = self.retired = self.finishing = self.reopen = self.abandon = False
        self.created = []
        self.requests = Queue()
        self.results = Queue()
        self.response_timer = None
        self.poll_timer = self.root.after(150, self.poll)
        self.check_timer = self.root.after(280, self.check_leftovers)
        self.root.bind("<Destroy>", self.retire, add="+")

    def retire(self, event):
        """功能名：移交异常退出时的收尾。适用条件：主窗口已销毁。
        子功能：停止事件，未在工作的预览立即清理，运行中的由唯一工作线程结束后回收。不适用条件：不强杀文件操作。
        """
        if event.widget is not self.root or self.retired:
            return
        with self.lifecycle:
            self.retired = True
            self.app.service.backup_request = None
            if self.task:
                self.task.cancel()
            running = self.running
        for timer in (self.poll_timer, self.response_timer, self.check_timer):
            if timer is not None:
                try:
                    self.root.after_cancel(timer)
                except Exception:
                    pass
        if not running and self.guard.locked() and (self.task and self.task.view()['active'] or self.preview or self.operation):
            self.finish("窗口已关闭。请重新核对上次任务结果。", phase="uncertain")
        # Tk 控件留在销毁它们的主线程。后台只保留普通任务对象，不能最后释放解释器句柄。
        self.root = self.progress = self.status_label = self.cancel_button = None
        self.app = None

    def request(self, action, directory, store, valid, key=None) -> dict:
        """功能名：接收并去重桌面请求。适用条件：本机工作台已核对当前人格。
        子功能：重复点击只返回原任务，进度动作与当前编号绑定。不适用条件：不能通过此入口传入文件、目录或解锁材料。
        """
        owner = store.scope.owner if store else None
        if action not in ("backup_status", "backup_cancel", "backup_show"):
            backup_access.require(store)
            check(action != "export_account" or backup_access.windows(), "backup_windows")
        with self.lifecycle:
            check(not self.retired, "backup_desktop")
            task = self.task
            same = task and task.owner == owner
            if action == "backup_status":
                return task.view() if same else backup_jobs.previous(owner)
            if action in ("backup_cancel", "backup_show"):
                check(same and key == task.key and task.view()["active"], "stale_snapshot")
                if action == "backup_cancel":
                    task.cancel()
                else:
                    self.reopen = True
                return task.view()
            if not self.guard.acquire(blocking=False):
                check(same and task.action == action and task.view()["active"], "backup_busy")
                self.reopen = True
                return dict(queued=True, existing=True, **task.view())
            self.task = backup_jobs.Task(owner, action)
            self.requests.put((action, directory, store, valid))
            return dict(queued=True, **self.task.view())

    def show_progress(self):
        """功能名：独立的进度窗。适用条件：文件已选定、任务仍在运行。
        子功能：关闭仅隐藏窗口，另有明确的取消键。不适用条件：不在工作线程调用桌面。
        """
        import tkinter as tk
        if self.retired or not self.task:
            return
        if self.progress is not None and self.progress.winfo_exists():
            self.progress.deiconify()
            self.progress.lift()
            return
        self.progress = panel = tk.Toplevel(self.root)
        panel.title("备份与恢复进度")
        panel.protocol("WM_DELETE_WINDOW", panel.withdraw)
        self.status_label = tk.Label(panel, text=self.task.view()["text"], wraplength=405, padx=22, pady=18)
        self.status_label.pack()
        tk.Label(panel, text="关掉此窗口后任务仍会继续。可在备份与恢复页查看。").pack(padx=20)
        self.cancel_button = tk.Button(panel, text="取消任务", command=self.task.cancel)
        self.cancel_button.pack(side="right", padx=18, pady=16)
        tk.Button(panel, text="后台继续", command=panel.withdraw).pack(side="right", pady=16)

    def hide_progress(self):
        """功能名：关闭进度显示。适用条件：结束工作或需要持有人决策。
        子功能：保持任务直到最终回收。不适用条件：不把销毁进度显示当作终止。
        """
        panel, self.progress = self.progress, None
        if panel is not None and not self.retired and not self.abandon:
            try:
                panel.destroy()
            except Exception:
                pass

    def poll(self):
        """功能名：在桌面线程选择文件。适用条件：本机窗口仍在。
        子功能：更新正在进行的任务，不从操作系统窗口状态判断写入是否完成。不适用条件：不自动重复提交。
        """
        self.poll_timer = None
        try:
            if self.reopen:
                self.reopen = False
                if self.running:
                    self.show_progress()
                else:
                    self.root.lift()
            if self.running and self.task and self.progress and self.progress.winfo_exists():
                state = self.task.view()
                self.status_label.configure(text=state["text"])
                self.cancel_button.configure(state="normal" if state["can_cancel"] else "disabled")
            try:
                request = self.requests.get_nowait()
            except Empty:
                return
            check(not self.task.stopped, "backup_cancelled")
            self.root.lift()
            self.choose(*request)
        except Exception as exc:
            if not self.running:
                self.failed(exc)
        finally:
            if not self.retired:
                self.poll_timer = self.root.after(150, self.poll)

    def cleanup_dialog(self, area) -> bool:
        """功能名：报告未清理的临时副本。适用条件：异常中断或本次未能移除。
        子功能：给出准确位置，可点选再次清理或暂时保留。不适用条件：不删除无法确认归属的目录。
        """
        text = "这里可能还留有一份明文临时资料。只会尝试移除本次副本，已启用的资料、备份和恢复文件都会保留。"
        while True:
            answer = self.dialog("检查上次留下的临时资料", text, prompt=str(area), action="重试清理",
                                 cancel="稍后处理", options=("查看位置",))
            if answer == "查看位置":
                self.dialog("暂存位置", "这是本机核验用的临时目录。", prompt=str(area), cancel="返回")
            elif answer is True:
                try:
                    backup_scratch.retry(area)
                    return True
                except backup_scratch.Residue:
                    text = ("清理未完成。文件可能还在使用，或已经无法确认归属。请先关闭占用文件的窗口。"
                            "为保留你的资料，不会强制删除。")
            else:
                return False

    def check_leftovers(self):
        """功能名：在下次启动时核对暂存区。适用条件：本机窗口已构建。
        子功能：提示本机中断的副本，持有人决定是否重试。不适用条件：不自动删除、不干扰其他运行中的备份。
        """
        self.check_timer = None
        if not self.guard.acquire(blocking=False):
            self.check_timer = self.root.after(900, self.check_leftovers)
            return
        try:
            for area in backup_scratch.abandoned():
                if backup_scratch.automatic(area):
                    self.app.notice.configure(text='已核实并移除上次未用的临时副本。')
                    continue
                if not self.cleanup_dialog(area):
                    self.app.notice.configure(text="暂存资料尚未移除。下次启动时可以重试。")
                    return
                self.app.notice.configure(text="已移除确认属于本次的临时副本。")
        except (OSError, ValueError, RuntimeError):
            self.app.notice.configure(text="暂时无法核对临时资料，请保留原件并稍后重试。")
        finally:
            self.guard.release()

    def finish(self, text: str, *, leftover=None, phase=None) -> bool:
        """功能名：回收当前操作。适用条件：已取消或真实写入已完成。
        子功能：只有一个收尾者。即使窗口损坏、临时文件被占用也必须给出可复核状态并释放保护。
        不适用条件：不把回调超时当作完成。
        """
        with self.lifecycle:
            if self.running or self.finishing or not self.guard.locked():
                return False
            self.finishing = True
            task = self.task
        outcome = phase or ("cancelled" if "取消" in text else "finished")
        try:
            if task:
                task.step("cleanup")
            if self.preview is not None:
                preview, self.preview = self.preview, None
                try:
                    preview.close()
                except backup_scratch.Residue as exc:
                    leftover = exc.area
            if leftover is not None and (self.retired or self.abandon or not self.cleanup_dialog(leftover)):
                outcome = "residue"
                text = ("备份已核验可用。" if "备份可用" in text else "") + "临时副本未能移除。请保管好明文，下次启动时可以重试。"
            if not self.retired and not self.abandon:
                self.app.notice.configure(text=text)
            return outcome != "residue"
        except Exception:
            if leftover is not None:
                outcome = "residue"
                text = "明文临时资料仍需核对，请重新打开灵枢检查。"
            else:
                outcome = "uncertain"
                text = "窗口未能显示结果。请核对备份文件和已恢复的记忆。"
            return False
        finally:
            try:
                self.hide_progress()
                if task:
                    task.step(outcome, text)
            finally:
                with self.lifecycle:
                    self.created.clear()
                    self.valid = self.operation = None
                    self.finishing = False
                    if self.guard.locked():
                        self.guard.release()

    def failed(self, exc: Exception):
        """功能名：保护失败出口。适用条件：选择、核验、回调或提示窗口失败。
        子功能：窗口损坏时仍有一次可靠收尾，保留后续重试能力。不适用条件：不恢复已撤销的选择。
        """
        if self.running or not self.guard.locked():
            return
        if str(exc) == "paused":
            self.finish(ERRORS["paused"], phase="cancelled", leftover=getattr(exc, "area", None))
            return
        if str(exc) == "backup_cancelled":
            self.finish("已取消。工作库和已经写出的文件保留。", phase="cancelled")
            return
        try:
            self.report_error(exc)
        except Exception:
            self.finish(message(exc), phase="failed", leftover=getattr(exc, "area", None))

    def report_error(self, exc: Exception):
        """功能名：报告失败。适用条件：本机选择或处理失败。
        子功能：给出对应检查结果、换件或重试入口。不适用条件：不自动改写已选择的任何文件。
        """
        from tkinter import messagebox
        import webbrowser
        if not self.guard.locked():
            return
        text = message(exc)
        detail = "正在使用的资料没有被替换。"
        if self.created:
            detail += "\n本次已写入以下位置，尚未完成核验。请单独保管恢复文件，保留旧备份，换新文件名重试。\n"
            detail += "\n".join(map(str, self.created))
        operation = self.operation
        restoring = operation is not None and operation[0] == "restore_file"
        if isinstance(exc, backup_scratch.Residue):
            messagebox.showwarning("临时资料未清理", text, detail=detail, parent=self.root)
            self.finish(text, leftover=exc.area, phase="failed")
            return
        options = ["查看检查结果"]
        if str(exc) in ("backup_format", "newer_instance", "backup_component"):
            options.append("查看更新")
        retry = "换一份备份" if restoring else "换位置重试"
        if str(exc) in ("LOCK_BUSY", "LOCK_UNAVAILABLE", "history_changed", "backup_space", "stop_writers"):
            retry = "重试"
        while True:
            answer = self.dialog("恢复未完成" if restoring else "备份未完成", text + "\n" + detail,
                                 action=retry if operation else None, options=options, cancel="返回")
            if answer == "查看检查结果":
                self.dialog("检查结果", "已停止本次操作。", prompt=text + "\n" + detail, cancel="返回")
            elif answer == "查看更新":
                try:
                    if not webbrowser.open("https://github.com/FuRongJun-1999/dsh-memory/releases/latest", new=2):
                        raise OSError()
                except (OSError, webbrowser.Error):
                    messagebox.showwarning("查看更新", "无法打开更新页面。请稍后重试。", parent=self.root)
            else:
                break
        if self.finish(text, phase="failed") and answer is True and operation is not None:
            self.request(*operation)

    def choose(self, action, directory, store, valid):
        """功能名：用本机对话框确认目标。适用条件：管理页的加密导出请求。
        子功能：核对当前人格、目标新文件及选择期间的状态。不适用条件：不替用户覆盖同名文件。
        """
        from tkinter import filedialog, messagebox

        backup_access.require(store)
        if self.task is None or not self.task.view()["active"]:
            self.task = backup_jobs.Task(store.scope.owner if store else None, action)
        self.operation = (action, directory, store, valid)
        self.task.step("choose")
        if action == "restore_file":
            self.restore(directory, store, valid)
            return
        if action == "review_copy":
            self.folder_review(directory, store, valid)
            return
        check(valid() and action in ("export_account", "export_portable", "migrate"), "stale_settings")
        portable = action in ("export_portable", "migrate")
        if action == "migrate":
            persona_transfer.detached(store.path.parent)
            if not self.dialog("正式迁移", "核验成功后，这份工作库会停止写入并完整保留。请在新电脑选择「从文件恢复」并确认。"
                               "日常备份无需迁移。电脑离线时无法检查另一台是否还在写入。",
                               action="确认迁移", cancel="保留现状"):
                self.finish("未迁移，原库继续使用。", phase="cancelled")
                return
        check(portable or backup_access.windows(), "backup_windows")
        label = "换机备份" if portable else "当前账户保护"
        from uuid import uuid4
        from functools import partial
        batch = uuid4().hex
        current = backup_access.summary(store, directory)
        summary = backup_access.label(current)
        if action == "migrate":
            label = "正式迁移"
        name = datetime.now().strftime("灵枢备份-%Y%m%d-%H%M%S-") + batch[:8]
        target = filedialog.asksaveasfilename(
            parent=self.root, title=f"{summary} · {label} · 批次 {batch[:8]}",
            defaultextension=".lingshu", initialfile=name + ".lingshu",
            filetypes=[("灵枢加密备份", "*.lingshu")], confirmoverwrite=False)
        if not target:
            self.finish("已取消。没有写出备份。")
            return
        path = Path(target)
        recovery = None
        if portable:
            while True:
                suggestion = recovery_folder(path)
                other = filedialog.asksaveasfilename(
                    parent=self.root, title="另存配套恢复文件 · 推荐其他离线设备",
                    defaultextension=".lingshu-key", initialdir=str(suggestion),
                    initialfile=name.replace("备份", "恢复") + ".lingshu-key",
                    filetypes=[("灵枢恢复文件", "*.lingshu-key")], confirmoverwrite=False)
                if not other:
                    self.finish("已取消。没有写出备份和恢复文件。")
                    return
                recovery = Path(other)
                if path.parent.samefile(recovery.parent):
                    messagebox.showwarning("请分开保存", ERRORS["backup_separate"], parent=self.root)
                    continue
                backup_seal.separate(path, recovery)
                sync = backup_seal.sync_label(path)
                if sync and sync == backup_seal.sync_label(recovery):
                    risk = f"两个位置都可能同步到 {sync}。建议换一个离线位置。"
                else:
                    risk = "两份文件是否会同步到一起尚未核实。"
                if messagebox.askyesno("分开保管", "在这两个位置分别保存吗？", parent=self.root,
                                        detail=f"{risk}\n拿到两份文件的人就可以打开备份。选「否」可重新选择恢复文件位置。\n"
                                               f"备份　{path}\n恢复文件　{recovery}", default="no"):
                    break
        check(valid(), "stale_settings")
        backup_access.require(store)
        check(backup_access.summary(store, directory)["version"] == current["version"], "stale_settings")
        self.task.confirmation = current
        job = (partial(persona_transfer.migrate, batch=batch, owner_for=self.owner_for) if action == "migrate"
               else partial(backup_package.export, batch=batch, owner_for=self.owner_for))
        self.work(job, (store, path, recovery, self.created), self.exported)

    def work(self, job, args, done):
        """功能名：交给唯一后台线程。适用条件：已核对本机选择。
        子功能：结果回原窗口，窗口销毁时由后台安全收尾。不适用条件：工作线程不操作图形控件。
        """
        task = self.task
        check(task and not self.retired and not task.stopped, "backup_cancelled")

        def run():
            """功能名：运行文件任务。适用条件：独占任务仍有效。
            子功能：结束前不释放保护。无界面时不继续预览确认。不适用条件：不依赖窗口计时器释放文件锁。
            """
            try:
                with task.running():
                    result = (done, job(*args))
            except BaseException as exc:
                result = (None, exc)
            with self.lifecycle:
                self.running = False
                detached = self.retired or self.abandon
                if not detached:
                    self.results.put(result)
            if detached:
                self.finish("窗口已关闭，请检查上次任务。", phase="uncertain",
                            leftover=getattr(result[1], "area", None) if result[0] is None else None)

        self.app.notice.configure(text="正在核对资料和文件，请稍候…")
        self.show_progress()
        with self.lifecycle:
            self.running, self.abandon = True, False
            try:
                self.worker = Thread(target=run, daemon=False, name="lingshu-backup")
                self.worker.start()
            except BaseException:
                self.running = False
                raise
        self.await_result()

    def await_result(self):
        """功能名：继续等待安全步骤。适用条件：工作线程已启动。
        子功能：计时器失效时将收尾权交给工作线程。不适用条件：不假定文件工作已经完成。
        """
        try:
            self.response_timer = self.root.after(120, self.receive)
        except Exception:
            with self.lifecycle:
                self.hide_progress()
                self.abandon = True
                ready = not self.running
            if ready:
                if not self.results.empty():
                    self.results.get_nowait()
                self.finish("窗口未能显示结果，请检查备份和已恢复的记忆。", phase="uncertain")

    def receive(self):
        """功能名：在原窗口交付结果。适用条件：有一个后台操作待完成。
        子功能：显示核对结果或失败原因。不适用条件：不读取其他请求。
        """
        self.response_timer = None
        if self.retired:
            return
        try:
            done, result = self.results.get_nowait()
        except Empty:
            self.await_result()
            return
        self.hide_progress()
        try:
            if done is None:
                self.failed(result)
            elif self.task.stopped:
                self.finish("已取消。没有启用这份副本。", phase="cancelled")
            else:
                done(result)
        except Exception as exc:
            self.failed(exc)

    def exported(self, result):
        """功能名：说明加密范围。适用条件：已重新解密并核对目标。
        子功能：报告文件数并提醒原工作库及历史明文。不适用条件：不声称已完成换机恢复。
        """
        from tkinter import messagebox
        text = "加密备份已写出并完整核验。"
        confirmed = getattr(self.task, "confirmation", None)
        counts = result.get("summary")
        details = (f"现行 {counts['active']} 条 · 含历史 {counts['versions']} 版 · 待批 {counts['pending']} 条 · "
                   f"已拒绝 {counts['rejected']} 条。\n" if counts else "无法统计记忆数量。\n")
        extra = ("请分开保管备份和恢复文件。恢复文件丢失无法找回。\n"
                 if result["kind"] == "portable" else "")
        if confirmed:
            label = ("正式迁移" if result.get("migration") else "换机备份" if result["kind"] == "portable"
                     else "当前账户保护")
            extra = f"{confirmed['name']} · {confirmed['owner'][-6:]} · {label}\n{extra}"
            if counts and any(confirmed[k] != counts[k] for k in ("active", "pending", "versions")):
                extra += "选择位置期间记录数量有变化，以实际备份的下列数量为准。\n"
        if result.get("migration"):
            text = ("迁移已核验。本机原库只读保留。请在新电脑打开「从文件恢复」，再确认启用。"
                    if result["frozen"] else "备份已写出，移交前复核未通过。原库继续使用，先不要在另一台启用。")
            extra += "核验成功后才可在新机确认启用。离线设备不会自动同步。\n"
        if result.get("leftover") is not None:
            text += " 备份可用，本机明文暂存尚未清理。"
        try:
            messagebox.showinfo("备份与恢复", text, parent=self.root, detail=(
                f"{extra}{details}包含人格、私有资料和审批历史，请妥善保管。\n"
                f"批次 {result['id'][:8]} · 核对通过 {result['count']} 个资料文件。工作库和以前的本机备份仍是明文。"
                "可在「备份与恢复」查看位置。还没有在另一台电脑验证。"))
        finally:
            self.finish(text, leftover=result.get("leftover"), phase="failed" if result.get("freeze_error") else None)
            if result.get("frozen"):
                self.app.stop()

    def start(self):
        """功能名：从启动页开始。适用条件：尚未打开任何资料库。
        子功能：沿用工作台的原生入口。不适用条件：不先建立空库。
        """
        if self.guard.acquire(blocking=False):
            try:
                self.task = backup_jobs.Task(None, "restore_file")
                self.choose("restore_file", None, None, lambda: self.app.service.server is None)
            except Exception as exc:
                self.failed(exc)

    def available(self):
        """功能名：检查已有的独立恢复实例。适用条件：构建启动菜单。
        子功能：只检测本机已确认入口。不适用条件：登记不可读时不替用户挑选目录。
        """
        try:
            return bool(backup_places.restored())
        except (ValueError, TypeError, RuntimeError, OSError, KeyError):
            return True

    def pick(self):
        """功能名：点选已经启用的恢复实例。适用条件：本机用户主动进入。
        子功能：按确认时间、同名实例编号区分。不适用条件：不打开未确认副本或恢复助手权限。
        """
        from tkinter import messagebox
        try:
            items = backup_places.restored()
            check(items, "backup_entry")
            if len(items) == 1:
                return items[0]["root"]
            choice = self.dialog("已恢复的记忆", "请选择要打开的人格。每个实例单独保存记忆。",
                                 rows=[(f"{row['name']} · {row['owner'][-6:]} · {row['at']}", str(row["root"]))
                                       for row in items], action="打开所选人格", cancel="返回")
            return items[choice]["root"] if choice is not None else None
        except (ValueError, KeyError, TypeError, RuntimeError, OSError):
            messagebox.showerror("已恢复的记忆", ERRORS["backup_entry"], parent=self.root)
            return None

    def dialog(self, title, text, *, action=None, cancel="取消", rows=(), prompt="", inspect_rows=None, options=(), multiple=False):
        """功能名：原生只读核验或选择。适用条件：仅在本机显示路径、人格原文和用户主动查看的内容。
        子功能：支持滚动和键盘，只有明确按键才确认。关闭等同取消。不适用条件：不渲染富文本或执行外来指令。
        """
        from tkinter.scrolledtext import ScrolledText
        tk = self.app.tk
        view = tk.Toplevel(self.root, bg="white", padx=18, pady=14)
        view.title("灵枢 · " + title)
        if self.root.winfo_ismapped():
            view.transient(self.root)
        self.app.label(view, title, 14, bold=True).pack(anchor="w")
        self.app.label(view, text, 10, justify="left", wraplength=585).pack(anchor="w", pady=(7, 10))
        result = []
        selected = None
        if rows:
            selected = tk.Listbox(view, height=5, selectmode="multiple" if multiple else "browse", font=(self.app.face, 10), exportselection=False)
            selected.pack(fill="x", pady=(0, 8))
            selected.insert("end", *(item[0] for item in rows))
            if not multiple:
                selected.selection_set(0)
        if prompt or rows:
            details = ScrolledText(view, relief="flat", wrap="word", font=(self.app.face, 10),
                                   width=70, height=9, bg="#f0f6f4", padx=10, pady=8)
            details.pack(fill="both", expand=True)

            def display(_event=None):
                """功能名：显示指定原文。适用条件：预览记录或核对当前人格。
                子功能：切换时替换只读文本。不适用条件：不接受编辑或剪贴板写入。
                """
                current = selected.curselection() if selected else ()
                value = ("\n\n".join(rows[i][1] for i in current) if current else prompt)
                details.configure(state="normal")
                details.delete("1.0", "end")
                details.insert("1.0", value)
                details.configure(state="disabled")
            if selected:
                selected.bind("<<ListboxSelect>>", display)
            display()

        def accept():
            """功能名：只接受当前窗口的确认。适用条件：持有人主动点选。
            子功能：确认当前行或当前预览。不适用条件：不根据默认焦点提交。
            """
            if multiple:
                result.append(list(selected.curselection()) if selected else [])
                view.destroy()
                return
            if selected and not selected.curselection():
                return
            result.append(selected.curselection()[0] if selected else True)
            view.destroy()

        actions = tk.Frame(view, bg="white")
        actions.pack(fill="x", pady=(10, 0))
        def extra(choice):
            """功能名：记录非确认操作。适用条件：只读检查结果和下一步。
            子功能：关闭当前窗口后返回按钮名称。不适用条件：不触发确认启用。
            """
            result.append(choice)
            view.destroy()

        for option in options:
            self.app.button(actions, option, lambda title=option: extra(title)).pack(side="left", padx=3)
        if inspect_rows is not None:
            def inspect():
                """功能名：查看隔离副本的当前原件。适用条件：持有人主动点选查看。
                子功能：返回原核对单，不更换确认范围。不适用条件：不连接助手或打开常规工作台。
                """
                try:
                    self.dialog("查看副本", "仅供只读对照。" if inspect_rows else "暂无现行原件。",
                                rows=inspect_rows, cancel="返回核对")
                finally:
                    view.grab_set()
                    view.lift()
            self.app.button(actions, "查看副本", inspect).pack(side="left")
        if action:
            self.app.button(actions, action, accept, primary=True).pack(side="right")
        self.app.button(actions, cancel, view.destroy).pack(side="right", padx=6)
        view.bind("<Escape>", lambda event: view.destroy())
        view.grab_set()
        view.wait_window()
        return result[0] if result else None

    def restore(self, directory, store, valid):
        """功能名：选择备份并说明本机明文位置。适用条件：启动器或已核对的管理页。
        子功能：只读识别保护方式，按需选择配套文件，明确同意后核验。不适用条件：不读待恢复的人格指令。
        """
        from tkinter import filedialog
        check(valid(), "stale_settings")
        target = filedialog.askopenfilename(parent=self.root, title="选择灵枢加密备份",
                                           filetypes=[("灵枢加密备份", "*.lingshu"), ("所有文件", "*")])
        if not target:
            self.finish("已取消。原有资料没有变化。")
            return
        path = Path(target)
        with backup_seal.reader(path) as stream:
            account = bool(backup_seal.header(stream))
        recovery = None
        if account:
            check(os.name == "nt", "backup_windows")
        else:
            other = filedialog.askopenfilename(parent=self.root, title="选择一起生成的恢复文件",
                                              filetypes=[("灵枢恢复文件", "*.lingshu-key"), ("所有文件", "*")])
            if not other:
                self.finish("已取消。没有解开备份。")
                return
            recovery = Path(other)
        self.preview = backup_restore.Preview(path, recovery, directory, store, owner_for=self.owner_for)
        self.valid = valid
        if not self.dialog("从文件恢复", ("Windows 当前账户保护" if account else "换机备份 · 使用配套恢复文件") +
                           f"\n{path}\n\n将解开到本机新目录，核验时这里会有明文。"
                           f"原库和助手连接都不会改变。\n{self.preview.area}\n\n只打开可信来源的备份。",
                           action="在本机核验"):
            self.finish("核验已取消。没有解开备份。")
            return
        check(valid(), "stale_settings")
        self.work(self.preview.review, (), self.reviewed)

    def reviewed(self, preview):
        """功能名：展示恢复核对单。适用条件：整个文件、数据库、账本及原件通过核对。
        子功能：已存在时只读，其他情况核对原权限与启用后权限。不适用条件：不以文件完整性保证来源。
        """
        from datetime import datetime
        check(self.valid(), "stale_settings")
        info = preview.info
        profile = info["profile"]
        label = "完全访问" if info["mode"] == "full" else "人类批准"
        target = (comparison_text(preview.comparison)
                  if preview.shared else f"启用后默认人类批准，保留暂停状态，不连接助手。新目录为\n{preview.destination}")
        local = datetime.fromisoformat(preview.when).astimezone().strftime("%Y-%m-%d %H:%M:%S")
        purpose = ("正式迁移 · 请确认原机已停写。离线设备不会自动同步。" if info.get("migration") else
                   "仅核对本机已知位置。若从其他设备恢复，请先确认原机不再写入。")
        summary = (
            f"{purpose}\n{local} · {info['name']} · 编号尾号 {info['owner'][-6:]}\n"
            f"现行 {info['active']} 条 · 含可见历史共 {info['versions']} 版 · 待批 {info['pending']} 条 · "
            f"已拒绝 {info.get('rejected', '未统计')} 条 · 包含私有资料。\n"
            f"联系人 {info['people']} 位 · 关系 {info['relations']} 条\n原权限为{label} · {'记忆已暂停' if info['paused'] else '记忆未暂停'}\n"
            f"已核对可见来源 {info['checked']} 条，按编号和正文抽查 {info['sampled']} 条。"
            f"核对一致不能保证来源可信。\n\n{target}\n"
            "请核对下方人格原文。启用后，你下一次主动连接的助手会使用这份人格。"
        )
        action = None if preview.shared else "启用此人格"
        result = self.review_dialog(summary, profile, info["records"], action)
        if result == "选用副本":
            self.consider(preview)
            return
        if result == "独立继承":
            self.independent(preview)
            return
        if result == "继续原库":
            self.finish("继续使用原库。没有替换或合并。")
            return
        if not result:
            self.finish("本次核验副本已移除。工作库和备份文件保留。")
            return
        check(self.valid() and not preview.shared, "stale_settings")
        self.work(preview.activate, (), self.activated)

    def review_dialog(self, text, profile, records, action):
        """功能名：在核对单与原件之间切换。适用条件：副本尚未启用。
        子功能：保留同一预览，查看后可返回核对。不适用条件：不把只读查看当作同意启用。
        """
        prompt = f"人格版本　{profile['version']}\n" + (profile["prompt"] or "尚未确认自定义人格。")
        rows = [(title, ("仅供核对\n" if excluded else "") + body) for title, body, excluded in records]
        options = []
        report = self.preview.comparison
        if report:
            options.append("继续原库")
            if report["kind"] != "unknown" and not self.preview.info["paused"]:
                options.append("选用副本")
        if profile["confirmed"] and not self.preview.info["paused"]:
            options.append("独立继承")
        return self.dialog("本机试恢复通过", text, action=action, cancel="移除本次副本", prompt=prompt,
                           inspect_rows=rows, options=options)

    def activated(self, path):
        """功能名：指出独立明文库和下一步。适用条件：已完成原子登记。
        子功能：保留助手连接和现有工作台，告知如何点开新实例。不适用条件：不切换当前连接或权限。
        """
        from tkinter import messagebox
        warning = self.preview.sync_warning
        cleaned = self.finish("已启用独立副本。没有连接助手。")
        if self.app.service.server is None:
            self.app.menu()
        if warning or not cleaned:
            detail = ("系统未确认写盘完成。请保留备份，重开后点「已恢复的记忆」核对。\n" if warning else "")
            if not cleaned:
                detail += "暂存区还有资料，下次启动时可以重新清理。\n"
            messagebox.showwarning("请复核恢复结果", "已启用独立副本，人类批准。没有连接助手。", parent=self.root,
                                   detail=detail + f"明文工作库　{path}")
            return
        messagebox.showinfo("恢复完成", "已在独立目录启用，人类批准。", parent=self.root,
                            detail=f"明文工作库　{path}\n原加密备份仍在。旧会话和旧授权已失效。"
                                   "原有工作台与连接没有改变。\n在启动页点「已恢复的记忆」，需要时再点连接助手。")

    def folder_review(self, directory, store, valid, path=None):
        """功能名：核对持有人已明确选择的目录。适用条件：发现同人格或主动对照。
        子功能：只读取已选目录，单独制作核验副本。不适用条件：不激活外部文件夹。
        """
        from tkinter import filedialog
        check(valid(), "stale_settings")
        choice = path or filedialog.askdirectory(parent=self.root, title="选择已有灵枢工作库的文件夹", mustexist=True)
        if not choice or not self.dialog("查看已有副本", "只读取选中的文件夹。在本机生成临时明文副本，"
                                         "核对后由你决定下一步。\n" + str(choice), action="在本机核验"):
            self.finish("已取消核对。原库不变。", phase="cancelled")
            return
        self.preview = backup_restore.Preview(Path(choice), None, directory, store, owner_for=self.owner_for, local=True)
        self.valid = valid
        self.work(self.preview.review, (), self.reviewed)

    def duplicate(self, path):
        """功能名：启动页发现同人格时提供安全查看。适用条件：只有原主库可写。
        子功能：显示两个位置与区别，允许人选择。不适用条件：不跳过核验直接接管。
        """
        if self.guard.acquire(blocking=False):
            try:
                self.task = backup_jobs.Task(None, "review_copy")
                self.folder_review(None, None, lambda: self.app.service.server is None, path)
            except Exception as exc:
                self.failed(exc)

    def handoff_menu(self):
        """功能名： 查看迁移中的原件或取消。适用条件：当前机器保有停写登记。
        子功能：显示批次和实际路径，逐次核实原库。不适用条件：无法远程冻结其他电脑。
        """
        from tkinter import messagebox
        try:
            items = persona_registry.held()
            check(items, "backup_entry")
            index = self.dialog("迁移中的原库", "原库停写保留。没有确认新机已停写前，请勿在本机重新启用。",
                                rows=[(r["owner"][-6:] + " · 批次 " + r["hold"]["batch"][:8],
                                       r["main"]["path"]) for r in items], action="核对所选原库")
            if index is None:
                return
            row = items[index]
            answer = self.dialog("核对迁移", row["main"]["path"] + "\n继续迁移时，请在新电脑打开「从文件恢复」。"
                                 "若新机已启用，请先让它停止写入，否则会产生两套不同历史。",
                                 options=("只读查看",), cancel="保留停写", action="取消迁移")
            if answer == "只读查看":
                self.duplicate(Path(row["main"]["path"]))
            elif answer and messagebox.askyesno("确认取消迁移", "新机尚未启用或已经停写，现在恢复原库写入？",
                                                default="no", parent=self.root):
                persona_transfer.cancel(row["owner"], row["hold"], confirmed=True)
                self.app.menu()
                messagebox.showinfo("迁移已取消", "原库可以继续使用。请勿同时在另一台电脑启用。", parent=self.root)
        except Exception as exc:
            messagebox.showerror("未更改工作库", message(exc), parent=self.root)

    def consider(self, preview):
        """功能名：人决定分支。适用条件：核验通过且当前库未变化。
        子功能：自动原样留档后才切换，拒绝已连接或来源不明。不适用条件：不合并版本。
        """
        report = preview.comparison
        check(report and report["kind"] != "unknown", "history_unknown")
        if not self.dialog("选用这份历史", comparison_text(report) +
                           "\n请先断开本机助手。将完整保留现用资料并核验，再用已查看的副本替换工作库。"
                           "旧连接失效，重新打开后从人类批准开始。两边的内容不会自动合并。",
                           action="留档并使用副本", cancel="继续原库"):
            self.finish("继续使用原库，副本来源保留。", phase="cancelled")
            return
        check(self.valid(), "stale_settings")
        self.work(persona_transfer.rollback, (preview, True), self.replaced)

    def replaced(self, result):
        """功能名：报告已选主库。适用条件：完整核验及原子切换已经完成。
        子功能：回到启动页，明确留档位置和新权限。不适用条件：不让当前窗口继续沿用旧身份。
        """
        from tkinter import messagebox
        self.finish("主库已切换。原件另有留档，请重新打开。")
        self.app.stop()
        messagebox.showinfo("已选用这份历史", "请重新打开主库。旧连接失效，默认人类批准。",
                            detail=f"主要工作库　{result['path']}\n原有资料已完整保留　{result['archive']}", parent=self.root)

    def independent(self, preview):
        """功能名：人决定创建独立人格。适用条件：原人格已经确认。
        子功能：默认只选人格，逐件点选普通材料，最后看见全文后确认。不适用条件：不复制私有材料、权限和承诺。
        """
        from functools import partial
        rows = persona_transfer.choices(preview)
        selected = self.dialog("建立独立人格", "默认只继承人格。可点选最多 20 条普通材料作为有来源的转述。"
                               "不会继承私有资料、承诺、登录或权限。两边以后各自成长。",
                               rows=[(r["title"], r["content"]) for r in rows], multiple=True,
                               action="核对选择", cancel="取消")
        if selected is None:
            self.finish("已取消。没有创建新人格。", phase="cancelled")
            return
        keys = [rows[i]["id"] for i in selected]
        plan = persona_transfer.inheritance(preview, keys)
        prompt = plan["prompt"] + "".join("\n\n【转述】" + r["title"] + "\n" + r["content"] for r in plan["rows"])
        answer = self.dialog("确认独立人格和资料", f"来源　{plan['name']} · 编号尾号 {plan['source'][-6:]}\n"
                             f"以下人格全文和 {len(keys)} 条转述将进入新的私有资料库。默认人类批准，不连接助手。",
                             prompt=prompt, action="确认并新建")
        if not answer:
            self.finish("已取消。没有创建新人格。", phase="cancelled")
            return
        check(self.valid(), "stale_settings")
        self.work(partial(persona_transfer.inherit, confirmed=True), (preview, keys, plan["stamp"]), self.activated)


def comparison_text(report):
    """功能名：两边分别说明。适用条件：核对主库与副本的共同历史。
    子功能：仅报告可证实的独有批次和修改数。不适用条件：不按文件时间猜测新旧。
    """
    if not report:
        return "无法确认主要工作库或它已停写。只可查看，不能替换。"
    if report["kind"] == "unknown":
        return "没有可核对的共同历史。请保留两份原件，不会自动合并。"
    description = {"current_newer": "原库还有新记录", "copy_newer": "这份副本还有新记录",
                   "fork": "两边都有各自的改动", "same": "两边的记忆账本相同，审批和偏好可能不同"}[report["kind"]]
    return (f"{description}。共有 {report['shared']} 批历史。\n原库另有 {report['current']['count']} 批"
            f"（{report['current']['changes']} 处改动），待批 {report['pending']} 条。"
            f"副本另有 {report['incoming']['count']} 批（{report['incoming']['changes']} 处改动）。\n"
            f"主要工作库　{report['root']}")
