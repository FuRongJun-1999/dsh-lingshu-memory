"""本机备份交互。浏览器能请求打开选择器，不能传入文件名、导出目录或解锁材料。"""

from __future__ import annotations

from datetime import datetime
import errno
import os
from pathlib import Path
from queue import Empty, Queue
from threading import Lock, Thread

from ..adapters import backup_package, backup_places, backup_restore, backup_seal, backup_scratch
from ..adapters.startup import storage_hint
from ..kernel.model import check

ERRORS = {
    "backup_cleanup": "可能还有一份明文临时资料留在这台电脑上。请检查位置并重试清理。",
    "backup_busy": "正在备份或核验其他文件。请完成后再试。",
    "backup_preview": "这个目录只供核验。请先在恢复窗口核对人格。",
    "older_instance": "这份资料需要先用原来的程序完成升级，再重新导出。",
    "newer_instance": "本程序不支持这份资料的版本。请查看更新，保留原件。",
    "backup_duplicate": "这台电脑已有此人格，或暂时无法排除重名副本。只可隔离查看，不会合并。",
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
    "stale_settings": "工作台已经变化。请重新打开当前人格的备份页。",
}


def message(exc: Exception) -> str:
    """功能名：给出本机下一步。适用条件：备份窗口捕获失败。
    子功能：只显示可判断的原因和操作，不回显路径、秘密或内部错误。不适用条件：不宣称资料已清理。
    """
    if isinstance(exc, backup_scratch.LowSpace):
        return f"磁盘空间不足。预计还需至少 {exc.missing_mb} MB。请释放空间或换一个位置后重试。"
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
        self.created = []
        self.requests = Queue()
        self.results = Queue()
        self.response_timer = None
        self.poll_timer = self.root.after(150, self.poll)
        self.check_timer = self.root.after(280, self.check_leftovers)
        self.root.bind("<Destroy>", self.retire, add="+")

    def retire(self, event):
        """功能名：在主窗口销毁时停止定时回调。适用条件：关闭桌面或结束隔离界面测试。
        子功能：只取消本窗口的排队任务并断开回调引用。不适用条件：不取消文件写入线程。
        """
        if event.widget is not self.root:
            return
        for timer in (self.poll_timer, self.response_timer, self.check_timer):
            if timer is not None:
                self.root.after_cancel(timer)
        self.app.service.backup_request = None
        self.app = None

    def request(self, action, directory, store, valid) -> dict:
        """功能名：接收持有人选择。适用条件：工作台已验证人格和页面版本。
        子功能：只排入一次既定操作，复用进行中的状态。不适用条件：不从输入接受任何路径。
        """
        check(self.guard.acquire(blocking=False), "backup_busy")
        self.requests.put((action, directory, store, valid))
        return dict(queued=True)

    def poll(self):
        """功能名：在桌面线程选择文件。适用条件：本机窗口仍在。
        子功能：检查来源并把长操作交给后台，取消时清除排队状态。不适用条件：不自动再次提交。
        """
        self.poll_timer = None
        try:
            request = self.requests.get_nowait()
        except Empty:
            self.poll_timer = self.root.after(150, self.poll)
            return
        try:
            self.root.lift()
            self.choose(*request)
        except Exception as exc:
            self.failed(exc)
        finally:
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
                if not self.cleanup_dialog(area):
                    self.app.notice.configure(text="暂存资料尚未移除。下次启动时可以重试。")
                    return
                self.app.notice.configure(text="已移除确认属于本次的临时副本。")
        except (OSError, ValueError, RuntimeError):
            self.app.notice.configure(text="暂时无法核对临时资料，请保留原件并稍后重试。")
        finally:
            self.guard.release()

    def finish(self, text: str, *, leftover=None) -> bool:
        """功能名：回收当前操作。适用条件：已取消或收到最终结果。
        子功能：确认暂存移除结果，即使失败也允许重新点选。不适用条件：不更改原工作台地址。
        """
        try:
            if self.preview is not None:
                preview, self.preview = self.preview, None
                try:
                    preview.close()
                except backup_scratch.Residue as exc:
                    leftover = exc.area
            if leftover is not None and not self.cleanup_dialog(leftover):
                self.app.notice.configure(text="本次临时副本未能移除。下次启动时可以重试。")
                return False
            self.app.notice.configure(text=text)
            return True
        finally:
            self.created.clear()
            self.valid = self.operation = None
            self.guard.release()

    def failed(self, exc: Exception):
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
            self.finish(text, leftover=exc.area)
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
                    if not webbrowser.open("https://github.com/FuRongJun-1999/dsh-lingshu-memory/releases/latest", new=2):
                        raise OSError()
                except (OSError, webbrowser.Error):
                    messagebox.showwarning("查看更新", "无法打开更新页面。请稍后重试。", parent=self.root)
            else:
                break
        if self.finish(text) and answer is True and operation is not None:
            self.request(*operation)

    def choose(self, action, directory, store, valid):
        """功能名：用本机对话框确认目标。适用条件：管理页的加密导出请求。
        子功能：核对当前人格、目标新文件及选择期间的状态。不适用条件：不替用户覆盖同名文件。
        """
        from tkinter import filedialog, messagebox

        self.operation = (action, directory, store, valid)
        if action == "restore_file":
            self.restore(directory, store, valid)
            return
        check(valid() and action in ("export_account", "export_portable"), "stale_settings")
        portable = action == "export_portable"
        check(portable or os.name == "nt", "backup_windows")
        label = "换机备份" if portable else "当前账户保护"
        name = datetime.now().strftime("灵枢备份-%Y%m%d-%H%M%S")
        target = filedialog.asksaveasfilename(
            parent=self.root, title=f"导出当前人格 · {store.scope.owner[-6:]} · {label}",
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
        self.work(backup_package.export, (store, path, recovery, self.created), self.exported)

    def work(self, job, args, done):
        """功能名：不阻塞桌面的单次核验。适用条件：输入均已选定。
        子功能：在独立线程操作文件，结果由原窗口取回。不适用条件：不并行处理第二项。
        """
        def run():
            """功能名：调用隔离的文件操作。适用条件：已有确定参数。
            子功能：只向主线程传递结果。不适用条件：不访问图形控件。
            """
            try:
                result = job(*args)
            except Exception as exc:
                self.results.put((None, exc))
            else:
                self.results.put((done, result))

        self.app.notice.configure(text="正在核对资料和文件，请稍候…")
        Thread(target=run, daemon=False).start()
        self.response_timer = self.root.after(120, self.receive)

    def receive(self):
        """功能名：在原窗口交付结果。适用条件：有一个后台操作待完成。
        子功能：显示核对结果或失败原因。不适用条件：不读取其他请求。
        """
        self.response_timer = None
        try:
            done, result = self.results.get_nowait()
        except Empty:
            self.response_timer = self.root.after(120, self.receive)
            return
        try:
            if done is None:
                self.failed(result)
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
        extra = ("请分开保管备份和恢复文件。恢复文件丢失无法找回。\n"
                 if result["kind"] == "portable" else "")
        messagebox.showinfo("备份与恢复", text, parent=self.root, detail=(
            f"{extra}核对通过 {result['count']} 个资料文件。工作库和以前的本机备份仍是明文。"
            "可在「备份与恢复」查看位置。还没有试恢复或在另一台电脑验证。"))
        self.finish(text)

    def start(self):
        """功能名：从启动页开始。适用条件：尚未打开任何资料库。
        子功能：沿用工作台的原生入口。不适用条件：不先建立空库。
        """
        if self.guard.acquire(blocking=False):
            try:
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

    def dialog(self, title, text, *, action=None, cancel="取消", rows=(), prompt="", inspect_rows=None, options=()):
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
            selected = tk.Listbox(view, height=5, font=(self.app.face, 10), exportselection=False)
            selected.pack(fill="x", pady=(0, 8))
            selected.insert("end", *(item[0] for item in rows))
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
                value = rows[current[0]][1] if current else prompt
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
        target = ("本机已有此人格，或暂时无法排除已有实例。仅可查看和移除，不覆盖、不合并。"
                  if preview.shared else f"启用后默认人类批准，保留暂停状态，不连接助手。新目录为\n{preview.destination}")
        local = datetime.fromisoformat(preview.when).astimezone().strftime("%Y-%m-%d %H:%M:%S")
        summary = (
            f"{local} · {info['name']} · 编号尾号 {info['owner'][-6:]}\n"
            f"现行 {info['active']} 条 · 含可见历史共 {info['versions']} 版 · 待批 {info['pending']} 条 · "
            f"联系人 {info['people']} 位 · 关系 {info['relations']} 条\n原权限为{label} · {'记忆已暂停' if info['paused'] else '记忆未暂停'}\n"
            f"已核对可见来源 {info['checked']} 条，按编号和正文抽查 {info['sampled']} 条。"
            f"核对一致不能保证来源可信。\n\n{target}\n"
            "请核对下方人格原文。启用后，你下一次主动连接的助手会使用这份人格。"
        )
        action = None if preview.shared else "启用此人格"
        result = self.review_dialog(summary, profile, info["records"], action)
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
        return self.dialog("本机试恢复通过", text, action=action, cancel="移除本次副本", prompt=prompt,
                           inspect_rows=rows)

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
