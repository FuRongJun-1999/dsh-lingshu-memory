"""本机备份交互。浏览器能请求打开选择器，不能传入文件名、导出目录或解锁材料。"""

from __future__ import annotations

from datetime import datetime
import errno
import os
from pathlib import Path
from queue import Empty, Queue
from threading import Lock, Thread

from ..adapters import backup_package, backup_places, backup_restore, backup_seal
from ..adapters.startup import storage_hint
from ..kernel.model import check

ERRORS = {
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
    if isinstance(exc, FileExistsError):
        return ERRORS["backup_exists"]
    if hint := storage_hint(exc):
        return hint
    if isinstance(exc, OSError) and exc.errno == errno.ENOSPC:
        return "磁盘空间不足。请释放空间或换一个位置后重试。"
    return ERRORS.get(str(exc), "没有完成这次操作。请核对文件、保存位置和读写权限后重试。")


class BackupWindow:
    """界面线程处理文件选择，单个后台任务处理本机快照。"""

    def __init__(self, launcher, owner_for):
        """功能名：准备本机操作队列。适用条件：桌面程序已启动。
        子功能：只允许一个待办，按事件循环取回结果。不适用条件：不启动常驻服务。
        """
        self.app = launcher
        self.owner_for = owner_for
        self.preview = None
        self.root = launcher.root
        self.guard = Lock()
        self.created = []
        self.requests = Queue()
        self.results = Queue()
        self.response_timer = None
        self.poll_timer = self.root.after(150, self.poll)
        self.root.bind("<Destroy>", self.retire, add="+")

    def retire(self, event):
        """功能名：在主窗口销毁时停止定时回调。适用条件：关闭桌面或结束隔离界面测试。
        子功能：只取消本窗口的排队任务并断开回调引用。不适用条件：不取消文件写入线程。
        """
        if event.widget is not self.root:
            return
        for timer in (self.poll_timer, self.response_timer):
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

    def finish(self, text: str):
        """功能名：回收当前操作。适用条件：已取消或收到最终结果。
        子功能：解除关闭保护，保留可读状态。不适用条件：不更改原工作台地址。
        """
        if self.preview is not None:
            self.preview.close()
            self.preview = None
        self.app.notice.configure(text=text)
        self.created.clear()
        self.valid = None
        self.guard.release()

    def failed(self, exc: Exception):
        """功能名：报告失败。适用条件：本机选择或处理失败。
        子功能：保留旧库和旧备份，提示重新选择。不适用条件：不自动重试。
        """
        from tkinter import messagebox
        text = message(exc)
        detail = "正在使用的资料没有被替换。"
        if self.created:
            detail += "\n本次已写入以下位置，尚未完成核验。请单独保管恢复文件，保留旧备份，换新文件名重试。\n"
            detail += "\n".join(map(str, self.created))
        messagebox.showerror("备份与恢复", text, detail=detail, parent=self.root)
        self.finish(text)

    def choose(self, action, directory, store, valid):
        """功能名：用本机对话框确认目标。适用条件：管理页的加密导出请求。
        子功能：核对当前人格、目标新文件及选择期间的状态。不适用条件：不替用户覆盖同名文件。
        """
        from tkinter import filedialog, messagebox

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
                suggestion = Path.home() if Path.home() != path.parent else Path.home().parent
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
                self.restore(None, None, lambda: self.app.service.server is None)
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

    def dialog(self, title, text, *, action=None, cancel="取消", rows=(), prompt="", inspect_rows=None):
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
            f"联系人 {info['people']} 位\n原权限为{label} · {'记忆已暂停' if info['paused'] else '记忆未暂停'}\n"
            f"已核对可见目录中 {info['checked']} 条的原件来源。这里只验证内容一致，不能保证来源可信。\n\n{target}\n"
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
        self.finish("已启用独立副本。没有连接助手。")
        if self.app.service.server is None:
            self.app.menu()
        messagebox.showinfo("恢复完成", "已在独立目录启用，人类批准。", parent=self.root,
                            detail=f"明文工作库　{path}\n原加密备份仍在。旧会话和旧授权已失效。"
                                   "原有工作台与连接没有改变。\n在启动页点「已恢复的记忆」，需要时再点连接助手。")
