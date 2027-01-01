"""本机备份交互。浏览器能请求打开选择器，不能传入文件名、导出目录或解锁材料。"""

from __future__ import annotations

from datetime import datetime
import errno
import os
from pathlib import Path
from queue import Empty, Queue
from threading import Lock, Thread

from ..adapters import backup_package
from ..adapters.startup import storage_hint
from ..kernel.model import check

ERRORS = {
    "backup_component": "加密组件不可用。请用完整的灵枢安装包重试，未改用明文。",
    "backup_windows": "这台设备不支持 Windows 当前账户保护。请用换机备份。",
    "backup_account": "Windows 暂时无法保护这份文件。请核对当前账户后重试。",
    "backup_key": "无法解锁。请确认使用的是原来的 Windows 账户和原设备。",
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

    def __init__(self, launcher):
        """功能名：准备本机操作队列。适用条件：桌面程序已启动。
        子功能：只允许一个待办，按事件循环取回结果。不适用条件：不启动常驻服务。
        """
        self.app = launcher
        self.root = launcher.root
        self.guard = Lock()
        self.requests = Queue()
        self.results = Queue()
        self.root.after(150, self.poll)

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
        try:
            request = self.requests.get_nowait()
        except Empty:
            self.root.after(150, self.poll)
            return
        try:
            self.root.lift()
            self.choose(*request)
        except Exception as exc:
            self.failed(exc)
        finally:
            self.root.after(150, self.poll)

    def finish(self, text: str):
        """功能名：回收当前操作。适用条件：已取消或收到最终结果。
        子功能：解除关闭保护，保留可读状态。不适用条件：不更改原工作台地址。
        """
        self.app.notice.configure(text=text)
        self.guard.release()

    def failed(self, exc: Exception):
        """功能名：报告失败。适用条件：本机选择或处理失败。
        子功能：保留旧库和旧备份，提示重新选择。不适用条件：不自动重试。
        """
        from tkinter import messagebox
        text = message(exc)
        messagebox.showerror("备份与恢复", text, detail="正在使用的资料没有被替换。", parent=self.root)
        self.finish(text)

    def choose(self, action, directory, store, valid):
        """功能名：用本机对话框确认目标。适用条件：管理页的加密导出请求。
        子功能：核对当前人格、目标新文件及选择期间的状态。不适用条件：不替用户覆盖同名文件。
        """
        from tkinter import filedialog

        check(valid() and action == "export_account", "stale_settings")
        check(os.name == "nt", "backup_windows")
        name = datetime.now().strftime("灵枢备份-%Y%m%d-%H%M%S")
        target = filedialog.asksaveasfilename(
            parent=self.root, title=f"导出当前人格 · {store.scope.owner[-6:]} · 当前账户保护",
            defaultextension=".lingshu", initialfile=name + ".lingshu",
            filetypes=[("灵枢加密备份", "*.lingshu")], confirmoverwrite=False)
        if not target:
            self.finish("已取消。没有写出备份。")
            return
        check(valid(), "stale_settings")
        self.work(backup_package.export, (store, Path(target)), self.exported)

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
        self.root.after(120, self.receive)

    def receive(self):
        """功能名：在原窗口交付结果。适用条件：有一个后台操作待完成。
        子功能：显示核对结果或失败原因。不适用条件：不读取其他请求。
        """
        try:
            done, result = self.results.get_nowait()
        except Empty:
            self.root.after(120, self.receive)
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
        messagebox.showinfo("备份与恢复", text, parent=self.root, detail=(
            f"核对通过 {result['count']} 个资料文件。工作库和以前的本机备份仍是明文。"
            "可在「备份与恢复」查看位置。此步骤没有在另一台电脑上恢复。"))
        self.finish(text)
