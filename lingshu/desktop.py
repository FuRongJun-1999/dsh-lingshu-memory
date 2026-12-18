"""Optional single-user launcher. Importing the command line never requires Tk."""

from __future__ import annotations

import os
import sys
import webbrowser
from pathlib import Path
from threading import Thread

from .adapters.journal import FileStore, check_directory, inspect_head
from .kernel import Rejected, Scope
from .kernel.model import check
from .studio.server import Studio
from .studio.session import Session

TITLE = "灵枢 1.0 试行版"
SCOPE = Scope("local", "owner")
FALLBACK = "未能启动图形窗口。可在终端运行 python -m lingshu studio --open 进入练习。"


def session_for(mode, folder=None):
    if mode == "practice" and folder is None:
        return Session.practice()
    check(mode in ("create", "open") and folder, "selection")
    directory = Path(folder)
    check(
        directory.is_absolute() and not directory.anchor.startswith(("//", "\\\\")),
        "selection",
    )
    check_directory(directory)
    if mode == "create":
        # Check only the selected directory for emptiness. Never recurse.
        with os.scandir(directory) as entries:
            check(next(entries, None) is None, "not_empty")
        return Session(FileStore(directory, SCOPE, create=True))
    return Session(FileStore(directory, SCOPE, checkpoint=inspect_head(directory, SCOPE)))


class LocalStudio:
    """Keep one server alive across browser tabs, independently from the GUI."""

    def __init__(self):
        self.server = None
        self.thread = None

    def start(self, mode, folder=None):
        check(self.server is None, "running")
        session = session_for(mode, folder)
        server = None
        try:
            server = Studio(session)
            thread = Thread(target=server.serve_forever, args=(0.05,), daemon=True)
            thread.start()
        except (OSError, RuntimeError) as exc:
            if server is not None:
                server.server_close()
            raise Rejected("created_offline" if mode == "create" else "listen") from exc
        self.server, self.thread = server, thread
        return server.origin + "/"

    def stop(self):
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.thread.join()
            self.server = self.thread = None


def _message(error):
    if isinstance(error, Rejected):
        return {
            "selection": "请选择本机上的文件夹。",
            "not_empty": "文件夹已有内容。请新建一个专用空文件夹，或选择打开已有资料库。",
            "already_initialized": "资料库已经存在。请选择打开已有资料库。",
            "missing_journal": "没有找到 journal.json。请直接选择这个文件所在的文件夹。",
            "scope": "范围不同。请用命令行指定 --project 和 --owner。",
            "integrity": "账本校验未通过。请确认文件格式与完整性，再重新打开。",
            "history_changed": "账本在核对时发生了变化。请检查原件后再打开。",
            "journal_limit": "账本超过 32 MiB，当前试行版无法打开。",
            "created_offline": "资料库已创建，但本机服务未启动。请稍后选择打开已有资料库。",
            "listen": "无法启动本机服务。请检查本机端口后再试。",
        }.get(str(error), "未能启动工作台，请检查资料库后重试。")
    if isinstance(error, RuntimeError):
        return "资料库可能正被占用。请稍后重试。"
    return "无法启动工作台。请检查本机文件夹、读写权限与本机端口。"


CANVAS = "#f7f8f5"
INK = "#1f3934"
MUTED = "#546d66"
GREEN = "#155d4e"
MINT = "#e0f1e8"
LINE = "#dfe7e1"
RED = "#a03537"


def _logo(tk, parent):
    """Use the same leaf and amber seed as the studio's navigation rail."""
    icon = tk.Canvas(parent, bg=CANVAS, width=44, height=44, highlightthickness=0)
    icon.create_polygon(
        0,
        0,
        22,
        0,
        44,
        0,
        44,
        22,
        44,
        44,
        22,
        44,
        0,
        44,
        0,
        22,
        fill=GREEN,
        smooth=True,
    )
    for stroke in (
        (9, 31, 16, 30, 20, 10, 32, 9, 30, 21, 17, 27),
        (10, 14, 17, 14, 20, 19),
        (17, 28, 23, 31, 33, 24, 28, 37, 16, 32),
    ):
        icon.create_line(
            *stroke, fill="#e9f4df", width=2, smooth=True, capstyle="round"
        )
    icon.create_oval(29, 13, 34, 18, fill="#ffdb91", outline="")
    return icon


class Launcher:
    def __init__(self, root):
        import tkinter as tk
        from tkinter import font

        self.tk = tk
        self.root = root
        self.service = LocalStudio()
        self.url = ""
        self.practice = False
        names = set(font.families(root))
        self.face = next(
            (
                n
                for n in ("Microsoft YaHei UI", "PingFang SC", "Noto Sans CJK SC")
                if n in names
            ),
            font.nametofont("TkDefaultFont").actual("family"),
        )
        root.title(TITLE)
        root.configure(bg=CANVAS, padx=26, pady=22)
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self.close)
        header = tk.Frame(root, bg=CANVAS)
        header.pack(fill="x", pady=(0, 14))
        _logo(tk, header).pack(side="left")
        self.label(header, "灵枢记忆工作台", 17, bold=True).pack(side="left", padx=12)
        self.label(
            header, "1.0 试行版", 10, color=GREEN, bg=MINT, padx=10, pady=4
        ).pack(side="right")

        self.area = tk.Frame(root, bg=CANVAS)
        self.area.pack(fill="both", expand=True)
        self.notice = self.label(root, "", 10, color=MUTED, justify="left", anchor="w")
        self.notice.pack(fill="x", pady=(12, 0))
        self.menu()
        root.update_idletasks()
        root.minsize(root.winfo_reqwidth(), root.winfo_reqheight())
        self.notice.configure(wraplength=self.area.winfo_reqwidth())

    def label(self, parent, text, size=11, *, bold=False, color=INK, **kw):
        bg = kw.pop("bg", parent["bg"])
        return self.tk.Label(
            parent,
            text=text,
            bg=bg,
            fg=color,
            font=(self.face, size, "bold" if bold else "normal"),
            **kw,
        )

    def button(self, parent, text, command, *, primary=False):
        button = self.tk.Button(
            parent,
            text=text,
            command=command,
            font=(self.face, 10, "bold"),
            bg=GREEN if primary else MINT,
            fg="white" if primary else GREEN,
            activebackground="#186b58",
            activeforeground="white",
            relief="flat",
            bd=0,
            padx=14,
            pady=8,
            cursor="hand2",
            highlightbackground=parent["bg"],
            highlightcolor=GREEN,
            highlightthickness=2,
        )
        button.bind("<Return>", lambda _event: button.invoke())
        return button

    def panel(self):
        box = self.tk.Frame(
            self.area,
            bg="white",
            padx=18,
            pady=14,
            highlightthickness=1,
            highlightbackground=LINE,
        )
        box.pack(fill="x", pady=4)
        return box

    def clear(self):
        for child in self.area.winfo_children():
            child.destroy()

    def menu(self):
        self.clear()
        for mode, name, hint, action in (
            (
                "practice",
                "先用示例练习",
                "合成资料只在内存中，结束服务时清空。",
                "进入练习",
            ),
            (
                "create",
                "新建资料库",
                "在本机专用空文件夹中明文保存记录。",
                "选择空文件夹",
            ),
            (
                "open",
                "打开已有资料库",
                "选择本机 journal.json 所在的文件夹。",
                "选择文件夹",
            ),
        ):
            box = self.panel()
            button = self.button(
                box, action, lambda m=mode: self.choose(m), primary=mode == "practice"
            )
            button.configure(width=13)
            button.pack(side="right", padx=(26, 0))
            self.label(box, name, 12, bold=True).pack(anchor="w")
            self.label(box, hint, 10, color=MUTED).pack(anchor="w", pady=(4, 0))
        self.notice.configure(
            text="默认范围为 local / owner。自定义项目或持有人请使用命令行。", fg=MUTED
        )

    def choose(self, mode):
        """功能名：选择练习或本机文件库。
        适用条件：在桌面启动窗口选择资料范围。
        子功能：确认明文存储、访问权限及同步风险，再委托工作台打开。
        不适用条件：不修改文件夹访问控制列表。
        """
        from tkinter import filedialog, messagebox

        folder = None
        if mode != "practice":
            create = mode == "create"
            folder = filedialog.askdirectory(
                parent=self.root,
                mustexist=True,
                title="选择或新建一个专用空文件夹"
                if create
                else "选择 journal.json 所在的文件夹",
            )
            if not folder:
                return
            if create and not messagebox.askokcancel(
                "新建资料库",
                "请先核对文件夹权限、共享账户和云同步范围。确定在此创建明文资料库？",
                detail=folder,
                parent=self.root,
            ):
                return
        self.notice.configure(text="正在准备本机工作台…", fg=MUTED)
        self.root.update_idletasks()
        try:
            self.url = self.service.start(mode, folder)
        except (OSError, RuntimeError, Rejected) as exc:
            self.notice.configure(text=_message(exc), fg=RED)
            return
        self.practice = mode == "practice"
        self.running(folder)
        self.browse()

    def running(self, folder):
        self.clear()
        box = self.panel()
        title = "练习已启动" if self.practice else "本机资料库已打开"
        self.label(box, "●  " + title, 13, bold=True, color=GREEN).pack(anchor="w")
        if folder:
            self.field(box, folder)
        hint = (
            "结束服务会清空本次练习。"
            if self.practice
            else "已提交的记录会明文保存在本机。"
        )
        self.label(box, hint + "关闭窗口也会结束服务。", 10, color=MUTED).pack(
            anchor="w", pady=(6, 0)
        )
        self.label(box, "本机地址", 10, color=MUTED).pack(anchor="w", pady=(16, 2))
        address = self.tk.Frame(box, bg="white")
        address.pack(fill="x")
        self.button(address, "复制地址", self.copy).pack(side="right", padx=(10, 0))
        self.field(address, self.url)
        actions = self.tk.Frame(self.area, bg=CANVAS)
        actions.pack(fill="x", pady=(12, 0))
        self.button(actions, "在浏览器中打开", self.browse, primary=True).pack(
            side="left"
        )
        self.button(actions, "结束服务", self.stop).pack(side="right")

    def field(self, box, value):
        field = self.tk.Entry(
            box,
            width=28,
            font=(self.face, 11),
            bd=0,
            readonlybackground="#f0f6f1",
            fg=INK,
        )
        field.insert(0, value)
        field.configure(state="readonly")
        field.pack(fill="x", expand=True, ipady=8, pady=(4, 0))
        field.xview_moveto(1)

    def browse(self):
        try:
            opened = webbrowser.open(self.url, new=2)
        except (OSError, webbrowser.Error):
            opened = False
        if opened:
            self.notice.configure(
                text="使用期间请保留这个窗口。关闭浏览器标签页不会结束服务。", fg=MUTED
            )
        else:
            self.notice.configure(
                text="未能自动打开浏览器。请复制本机地址，粘贴到浏览器地址栏。", fg=RED
            )

    def copy(self):
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.url)
            self.notice.configure(text="已复制本机地址。请保留这个窗口。", fg=GREEN)
        except self.tk.TclError:
            self.notice.configure(text="剪贴板不可用。可选中上方地址手动复制。", fg=RED)

    def stop(self):
        self.service.stop()
        self.url = ""
        self.menu()

    def close(self):
        self.service.stop()
        self.root.destroy()


def _no_display():
    if sys.stderr:
        print(FALLBACK, file=sys.stderr)
    elif os.name == "nt":
        # The installed Windows GUI entry point has no terminal for errors.
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, FALLBACK, TITLE, 0x30)
    return 1


def main():
    try:
        import tkinter as tk
    except ImportError:
        return _no_display()
    try:
        root = tk.Tk()
    except tk.TclError:
        return _no_display()
    launcher = Launcher(root)
    try:
        root.mainloop()
    finally:
        launcher.service.stop()
    return 0
