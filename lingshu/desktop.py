"""Optional single-user launcher. Importing the command line never requires Tk."""

from __future__ import annotations

import os
import sqlite3
import sys
import webbrowser
from pathlib import Path
from threading import Thread

from .adapters.release import VERSION, build_label
from .studio.backup_window import BackupWindow
from .adapters import backup_places, quick_upgrade, renewal, transition
from .adapters.connection import default_home
from .adapters.instance import open_instance
from .adapters.startup import storage_hint
from .adapters.journal import LOCAL_SCOPE, local_store
from .persona import Persona
from .plugins import personal_transfer
from .kernel import Rejected
from .kernel.model import check
from .studio.server import Studio
from .studio.session import Session

TITLE = f"灵枢 {VERSION} · 本机试用版"
SCOPE = LOCAL_SCOPE
FALLBACK = "未能启动图形窗口。可在终端运行 python -m lingshu studio --open 进入练习。"


def session_for(mode: str, folder: str | Path | None = None) -> Session:
    """功能名：为桌面选择练习会话或文件会话。
    适用条件：练习不带路径，单人格默认使用本机目录，也可选择独立目录。
    子功能：空目录建立实例，已有目录校验后打开，兼容入口保持独立。
    不适用条件：不启动浏览器或监听端口，不为宿主工具授予读取资格。
    """
    if mode == "practice" and folder is None:
        return Session.practice()
    if mode in ("instance", "new_instance", "open_instance"):
        check(folder is not None or mode == "instance", "selection")
        root = default_home() if folder is None else Path(folder)
        create = mode == "new_instance" or (
            mode == "instance" and (not root.exists() or root.is_dir() and not any(root.iterdir()))
        )
        store = open_instance(root, create=create)
        return Session(store, persona=Persona(store))
    check(mode in ("create", "open") and folder is not None, "selection")
    return Session(local_store(folder, create=mode == "create"))


class LocalStudio:
    """Keep one server alive across browser tabs, independently from the GUI."""

    def __init__(self):
        """功能名：准备独立服务槽位。适用条件：一个启动窗口。
        子功能：将服务和线程置空。不适用条件：不占用端口或打开资料库。
        """
        self.server = None
        self.thread = None
        self.backup_request = None

    def start(self, mode, folder=None):
        """功能名：启动一份本机工作台。适用条件：旧服务已结束，资料范围已选定。
        子功能：先开会话再监听，线程启动后返回首页地址，失败时关闭已分配的监听器。
        不适用条件：启动失败不回滚已创建的资料库，不能直接重试新建。
        """
        check(self.server is None, "running")
        session = session_for(mode, folder)
        session.backup_request = self.backup_request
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
        """功能名：停止后台服务。适用条件：从监听线程以外发起。
        子功能：停止接收、关闭端口并等待线程，重复调用无操作。不适用条件：不清除文件库。
        """
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.thread.join()
            self.server = self.thread = None


def _message(error):
    """功能名：给出可操作的开库提示。适用条件：桌面启动遇到预期失败。
    子功能：区分选择、校验、受限目录、真正的等待超时和端口问题。
    不适用条件：不直接展示内部异常、原件或系统路径。
    """
    if isinstance(error, Rejected):
        return {
            "selection": "请选择本机上的文件夹。",
            "not_empty": "文件夹已有内容。请新建一个专用空文件夹，或选择打开已有资料库。",
            "already_initialized": "资料库已经存在。请选择打开已有资料库。",
            "missing_journal": "没有找到 journal.json。请直接选择这个文件所在的文件夹。",
            "scope": "资料与当前实例不匹配。请检查所选目录或使用原版本打开旧资料。",
            "json": "清单损坏。请保留原件并核对备份。",
            "integrity": "账本校验未通过。请确认文件格式与完整性，再重新打开。",
            "journal_limit": "账本超过 32 MiB，当前工作台无法打开。",
            "original_unavailable": "找不到原件或无法读取。请核对 originals 目录并从完整备份恢复。",
            "original_permissions": "原件路径或权限不符合要求。请检查目录权限与文件链接。",
            "managed_workspace": "这里是受管账户。请使用受管工作台和已签发的会话打开。",
            "migration_required": "这是旧版资料。请保留原目录，用副本预演升级。",
            "return_newer_first": "请先打开升级后的记忆，点「退回 1.0.10」，再退回 1.0.9。",
            "older_instance": "请先在启动窗口确认用副本升级 1.0.10。原资料未改动。",
            "newer_instance": "这份记忆由其他版本创建，请使用创建它的版本打开。",
            "history_changed": "资料或连接在核对时发生了变化。请关闭其他窗口，重新打开并核对。",
            "stop_writers": "资料仍在写入。请先关闭旧版和助手后再试。",
            "backup_changed": "原备份与升级时不同。已停止切换，请保留两份资料并核对原备份。",
            "changed_assistant": "助手设置已变化。请先关闭助手，再从原入口打开并核对。",
            "unavailable_assistant": "暂时无法核对助手所在的文件夹。请确认原来的磁盘可用，再从原入口重新打开。",
            "busy_assistant": "助手设置正被使用。请关闭助手后，从原入口重新打开。",
            "upgrade_frozen": "此入口已冻结。请在旧版升级与回退中完成回退，使用已核对的完整副本。",
            "created_offline": "资料库已创建，但本机服务未启动。请稍后选择打开已有资料库。",
            "listen": "无法启动本机服务。请检查本机端口后再试。",
        }.get(str(error), "未能启动工作台，请检查资料库后重试。")
    return storage_hint(error) or "未能打开工作台。请保留原资料，重新打开灵枢后再试。"


CANVAS = "#f7f8f5"
INK = "#1f3934"
MUTED = "#546d66"
GREEN = "#155d4e"
MINT = "#e0f1e8"
LINE = "#dfe7e1"
RED = "#a03537"


def _return_details(review: dict) -> str:
    """功能名：解释每笔增量在两侧的去向。适用条件：已验证的离线回退预览。
    子功能：按批次列标题和动作，标明未生效的申请与旧版仍可见的历史差别。
    不适用条件：不按共同或工作字样推断兼容性，不向助手交付标题。
    """
    operations = {"add": "新增", "correct": "订正", "change": "换版", "override": "例外", "close": "结案",
                  "archive": "归档", "restore": "恢复", "withdraw": "撤回", "remember": "新增",
                  "reflect": "提炼", "update_memory": "订正", "forget": "撤回"}
    areas = {"work": "工作", "common": "共同", "session": "会话", "local": "本机"}
    destinations = {"replayed": "旧版和新版都有", "preserved": "只在新版完整副本",
                    "pending": "待批准，仅在新版，尚未生效"}
    lines = []
    for row in review["items"]:
        title = "".join(c if c.isprintable() else " " for c in row["title"])
        batch = f"第 {row['batch']} 批 · " if row["batch"] else ""
        lines.append(f"【{destinations[row['destination']]}】{batch}{areas.get(row['area'], '本机')} · "
                     f"{operations[row['action']]}《{title}》")
    if not lines:
        return "升级后没有新增变更或待批申请。\n"
    if review["pending"] > sum(item["destination"] == "pending" for item in review["items"]):
        lines.append("有已保存的申请待补回执。打开新版完整副本时会核对，无需再次批准。")
    if review["preserved"]:
        lines.append("旧版只能依次带回能保留原有权限的变更。即使已批准为共同记忆，也可能只留在新版。"
                     "仅在新版的订正和撤回不会改变旧版副本里的原文。")
    return "\n".join(lines) + "\n"


def _return_paths(dest: Path, *, quick: bool) -> str:
    """功能名：说明回退后使用哪份资料。适用条件：快捷回退或手选升级目录。
    子功能：列出两个路径和恢复入口。不适用条件：不自动合并两边后续写入。
    """
    guide = ("默认打开旧版副本。要查看新版，结束服务后点「打开新版完整副本」。" if quick else
             "本次不自动切换。查看新版时点「打开已有记忆」下的「打开文件夹」，选择新版完整副本。")
    return (f"{guide}\n旧版副本　{dest / 'return/previous'}\n新版完整副本　{dest / 'return/complete'}\n"
            "待批申请只在新版完整副本的「待我批准」里，仍需你决定。")


def _copy_notice(root: Path, dest: Path, *, planned: bool = False) -> str:
    """功能名：按迁移实际位置解释保护范围。适用条件：已选定原库和独立迁移目录。
    子功能：列出保留件、明文和多主体范围。不适用条件：不删除或移动副本。
    """
    when = "将保留" if planned else "本机保留"
    return (f"{when}以下明文资料。原件、标题和索引可能包含私人内容。\n"
            f"原目录　{root}\n备份　{dest / 'original'}\n新副本　{dest / 'instance'}\n"
            "旧库或完整备份可能含其他人的记录，不能当作单个人格的分享文件。")


def _logo(tk, parent):
    """功能名：画启动标志。适用条件：父容器已创建。
    子功能：用画布绘制叶片和种子并返回控件。不适用条件：不读取外部图片或指示服务状态。
    """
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


def _counts110(stats):
    """功能名：显示切换资料范围。适用条件：已完成独立快照核对。
    子功能：同时提示工作、历史、待批和实际权限档位。不适用条件：显示记忆正文、凭据或助手配置。
    """
    mode = "人类批准" if stats["mode"] == "ask" else "完全访问（普通更改无需逐条批准）"
    return (f"{stats['editions']} 版记录、{stats['conversations']} 个会话、{stats['jobs']} 个原工作，"
            f"待处理 {stats['pending']} 项。权限沿用{mode}。")


class Launcher:
    def __init__(self, root):
        """功能名：建立本机启动窗口。适用条件：主线程已初始化 Tk。
        子功能：选择可用字体，绑定关闭动作，构建菜单和提示栏。
        不适用条件：显示菜单不打开最近的库，也不启动后台监听。
        """
        import tkinter as tk
        from tkinter import font

        self.tk = tk
        self.root = root
        self.service = LocalStudio()
        self.backup = BackupWindow(self, Persona)
        self.service.backup_request = self.backup.request
        self.url = ""
        self.practice = False
        self.original_110 = None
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
            header, f"{VERSION} 试用 · {build_label()}", 10, color=GREEN, bg=MINT, padx=10, pady=4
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
        """功能名：生成启动器文字。适用条件：已有父控件和选定字体。
        子功能：合并背景、字号及样式，返回标签。不适用条件：由调用方决定摆放位置。
        """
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
        """功能名：构造操作按钮。适用条件：已绑定一个可调用动作。
        子功能：区分主次样式，将回车键交给同一动作。不适用条件：不在构造时执行动作。
        """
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
        """功能名：增加内容面板。适用条件：启动窗口有内容区。
        子功能：创建并排放白底容器。不适用条件：不替换已有面板。
        """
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
        """功能名：清空当前页面控件。适用条件：切换菜单和运行页。
        子功能：销毁内容区的子控件。不适用条件：不关闭服务或根窗口。
        """
        for child in self.area.winfo_children():
            child.destroy()

    def menu(self):
        """功能名：显示开始使用和按步骤恢复的入口。适用条件：未运行工作台。
        子功能：首选本机已切换的记忆，独立默认实例及其他旧版入口仍可点开。
        不适用条件：不扫描旧资料目录或改写助手。
        """
        self.clear()
        try:
            dest = quick_upgrade.location()
            stage = quick_upgrade.phase(dest)
        except (OSError, ValueError, Rejected, KeyError, RuntimeError, TypeError):
            dest, stage = None, "error"
        self.upgrade_state = dest, stage
        primary = ("instance", "我的灵枢", "打开后点选 DSH 或 Codex，记忆更改默认由你批准。", "开始使用")
        has_recovered = self.backup.available()
        if has_recovered and stage == "empty" and not os.path.lexists(default_home()):
            primary = ("recovered", "已恢复的记忆", "打开经你确认的独立人格。需要时再连接助手。", "开始使用")
        if stage == "active":
            primary = ("upgraded", "升级后的记忆", "继续打开这份记忆和已经连接的助手。", "开始使用")
        elif stage == "returned":
            primary = ("previous", "已退回 1.0.9 格式", "打开旧版工作台。新版完整记录仍在本机保留。", "打开旧版记忆")
        elif stage in ("prepared", "frozen", "cleanup", "error"):
            action = {"prepared": "继续升级", "frozen": "继续回退", "cleanup": "完成断开",
                      "error": "重新检查"}[stage]
            primary = ("continue", "上次的升级", "原资料已保留。请先核对上次操作的进度。", action)
        for mode, name, hint, action in (
            primary,
            ("open_instance", "打开已有记忆", "选择已有实例。旧版资料可沿用原工作台。", "打开文件夹"),
            ("new_instance", "另一个人格", "在空目录创建独立实例，记忆互不相通。", "新建实例"),
            ("practice", "先用示例练习", "合成资料只在内存中，结束服务时清空。", "进入练习"),
        ):
            box = self.panel()
            button = self.button(box, action, lambda m=mode: self.choose(m), primary=mode == primary[0])
            button.configure(width=13)
            button.pack(side="right", padx=(26, 0))
            self.label(box, name, 12, bold=True).pack(anchor="w")
            self.label(box, hint, 10, color=MUTED).pack(anchor="w", pady=(4, 0))
        self.notice.configure(
            text="正文、标题和待审批内容以明文保存在本机。有权读取文件的人也能看到。请避开共享和同步目录。", fg=MUTED
        )
        footer = self.tk.Frame(self.area, bg=CANVAS)
        footer.pack(fill="x", pady=(6, 0))
        action = {"empty": "从 1.0.9 升级", "active": "退回 1.0.9", "returned": "再次升级"}.get(stage)
        if action:
            self.button(footer, action, self.personal_upgrade).pack(side="left")
        if stage == "returned":
            self.button(footer, "打开新版完整副本", lambda: self.choose("complete")).pack(side="left", padx=6)
        if stage in ("prepared", "active") and dest.name != "1":
            self.button(footer, "上次的完整副本", lambda: self.choose("saved_copy")).pack(side="left", padx=6)
        if stage != "empty":
            self.button(footer, "独立默认实例", lambda: self.choose("instance")).pack(side="left", padx=6)
        self.button(footer, "其他升级选项", self.upgrade).pack(side="right")
        self.button(footer, "查看保存位置", self.storage_details).pack(side="right", padx=6)
        backup_row = self.tk.Frame(self.area, bg=CANVAS)
        backup_row.pack(fill="x", pady=(5, 0))
        self.button(backup_row, "从文件恢复", self.backup.start).pack(side="left")
        if has_recovered:
            self.button(backup_row, "已恢复的记忆", lambda: self.choose("recovered")).pack(side="left", padx=6)
        from .adapters import persona_registry
        try:
            held = persona_registry.held()
        except (OSError, ValueError, TypeError, RuntimeError, KeyError, Rejected):
            held = True
        if held:
            self.button(backup_row, "迁移中的原库", self.backup.handoff_menu).pack(side="left", padx=6)
        else:
            self.label(backup_row, "选择加密备份，另存到这台电脑。", 10, color=MUTED).pack(side="left", padx=8)

    def storage_details(self, folder=None):
        """功能名：核对启动器实际资料位置。适用条件：用户点击查看，目录可尚未创建。
        子功能：区分默认、升级和选中的工作位置，标出可读副本。不适用条件：不打开未知目录或判断云端同步。
        """
        from tkinter import messagebox

        dest, stage = self.upgrade_state
        try:
            if folder and self.original_110:
                detail = _copy_notice(self.original_110, Path(folder).parent)
            elif stage == "active" and (not folder or Path(folder) == dest / "instance"):
                detail = _copy_notice(quick_upgrade.selected(dest), dest)
            else:
                selected = getattr(getattr(self.service.server, "session", None), "_selected", None)
                target = selected.store.path.parent if selected else Path(folder) if folder else default_home()
                recovered = backup_places.restored() if not folder and not selected else []
                if recovered and not (target / "journal.json").is_file():
                    detail = "已恢复的工作库（明文）\n" + "\n".join(str(r["root"]) for r in recovered)
                    detail += "\n\n默认工作库尚未创建。"
                else:
                    label = ("当前工作库" if folder or selected else
                             "独立默认实例" if (target / "journal.json").is_file() else "默认位置（尚未创建）")
                    detail = f"{label}\n{target}"
                    if recovered:
                        detail += "\n\n已恢复的工作库（明文）\n" + "\n".join(str(r["root"]) for r in recovered)
            messagebox.showinfo(TITLE, "资料文件能直接读取", detail=detail +
                                "\n正文、标题、索引、待审批及恢复副本均可能包含私人内容。"
                                "切换人格后，请在「人格管理 → 备份与恢复」查看当前路径。外部同步情况未核实。",
                                parent=self.root)
        except (OSError, ValueError, Rejected, RuntimeError, KeyError):
            self.notice.configure(text="保存位置暂时无法核实。请重新检查本机目录。", fg=RED)

    def select_repeat(self, root: Path, complete: Path, *, notice=None) -> str:
        """功能名：回退后明确选用哪一份记忆。适用条件：已发现完整副本和回退时不同。
        子功能：分别说明两份去向，提供直接打开、只升级旧版与取消。关闭窗口也算取消。
        不适用条件：不合并、不自动同步、不用回车默认同意切换。
        """
        tk = self.tk
        dialog = tk.Toplevel(self.root)
        dialog.title("选择继续使用的记忆")
        dialog.transient(self.root)
        dialog.configure(bg=CANVAS, padx=20, pady=18)
        selected = "cancel"

        def choose(value: str) -> None:
            """功能名：记录点击的副本。适用条件：当前核对弹窗。
            子功能：关闭前记录一个选择。不适用条件：不在回调中操作资料。
            """
            nonlocal selected
            selected = value
            dialog.destroy()

        self.label(dialog, notice or "回退后，新版完整副本有变化", 14, bold=True).pack(anchor="w")
        self.label(dialog, "两份记忆不会自动合并。请选一份继续使用，另一份会保留。").pack(anchor="w", pady=(6, 14))
        for key, label, hint, folder in (
            ("complete", "继续使用新版完整副本" if notice else "打开新版完整副本", "可以看新版的记录和待批。不会带入回退后只写在旧版的内容。", complete),
            ("previous", "仅升级旧版副本", "只带入旧版里的记忆。新版独有的记录和待批仍在上面的完整副本里。", root),
        ):
            self.button(dialog, label, lambda value=key: choose(value), primary=key == "complete").pack(anchor="w")
            self.label(dialog, hint, wraplength=510, justify="left").pack(anchor="w", pady=(4, 0))
            self.label(dialog, str(folder), 10, color=MUTED, wraplength=510, justify="left").pack(anchor="w", pady=(2, 14))
        if notice:
            self.button(dialog, "单独查看新版完整副本", lambda: choose("view")).pack(anchor="w")
        cancel = self.button(dialog, "暂不选择", dialog.destroy)
        cancel.pack(anchor="e")
        dialog.bind("<Escape>", lambda _event: dialog.destroy())
        if self.root.winfo_viewable():
            dialog.grab_set()
            cancel.focus_set()
        self.root.wait_window(dialog)
        return selected

    def continue_upgrade(self, dest: Path, stage: str) -> None:
        """功能名：从选定旧版备份或继续上次升级。适用条件：启动器已复核当前进度。
        子功能：再次升级和中断恢复都先核对完整副本，变化时明确点选，提交时复查。
        不适用条件：不默选发生分歧的副本，不在确认期间占用两份记忆。
        """
        from tkinter import filedialog, messagebox

        title = "升级与回退"
        if stage == "empty":
            chosen = filedialog.askdirectory(parent=self.root, mustexist=True,
                                             title="选择旧版个人记忆文件夹（请先关闭旧版和助手）")
            if not chosen:
                return
            root = Path(chosen)
        elif stage == "returned":
            root = dest / "return/previous"
            dest = dest.with_name(str(int(dest.name) + 1))
        else:
            root = quick_upgrade.selected(dest)
        repeat = quick_upgrade.repeat_review(root, dest)
        scope = ""
        if repeat:
            if repeat["changed"]:
                choice = self.select_repeat(root, repeat["complete"])
                if choice == "complete":
                    self.choose("kept")
                    return
                if choice != "previous":
                    return
            scope = ("本次只升级旧版副本。仅在新版完整副本里的记录和待批不会带入。"
                     f"完整副本仍保留在这里\n{repeat['complete']}\n")
        if stage != "prepared":
            report = quick_upgrade.review(root, codec=personal_transfer)
            if report.get("annotations"):
                scope += f"其中包括 {report['annotations']} 版人物、关联、整理或任务记录，也会一起迁入。\n"
            if not messagebox.askokcancel(
                    title, f"备份这份旧记忆的 {report['versions']} 版记录？",
                    detail=scope + _copy_notice(root, dest, planned=True) + "\n请先关闭旧版和助手，只使用已停写的测试资料。",
                    parent=self.root):
                return
            quick_upgrade.prepare(root, dest, report, repeat=repeat, codec=personal_transfer)
        if messagebox.askokcancel(
                title, "备份已核对。升级并打开这份记忆？",
                detail=scope + _copy_notice(root, dest, planned=True) + "\n旧个人记录会成为这个人格的共同记忆，连接后助手也可查阅。默认由人批准更改。"
                               "取消后可点「继续升级」。", parent=self.root):
            quick_upgrade.activate(dest, repeat=repeat, codec=personal_transfer)
            self.menu()
            self.choose("upgraded")
        else:
            self.menu()

    def _backup_busy(self) -> bool:
        """功能名：在资料切换前检查备份窗口。适用条件：启动器按钮、停止及回退确认。
        子功能：提示持有人先完成或取消备份与恢复。不适用条件：不代替文件锁，也不取消已开始的任务。
        """
        if not self.backup.guard.locked():
            return False
        self.notice.configure(text="备份或恢复正在进行，请先完成或取消。", fg=MUTED)
        return True

    def personal_upgrade(self):
        """功能名：个人资料的按钮式升级和回退。适用条件：用户已关闭旧程序及助手。
        子功能：仅首次点选旧资料，自动安排独立位置、复核进度，异常时保留所有副本。
        不适用条件：不自动接管其他身份、第三方服务或启用完全访问。
        """
        from tkinter import messagebox

        title = "升级与回退"
        if self._backup_busy():
            return
        dest, stage = self.upgrade_state
        try:
            if dest is None or dest != quick_upgrade.location() or stage != quick_upgrade.phase(dest):
                raise Rejected("history_changed")
            if stage in ("empty", "returned", "prepared"):
                self.continue_upgrade(dest, stage)
                return
            self.return_personal(dest, stage)
        except (OSError, ValueError, RuntimeError, Rejected, sqlite3.Error, KeyError, TypeError) as exc:
            detail = {
                "return_newer_first": "请先打开升级后的记忆，点「退回 1.0.10」，再退回 1.0.9。",
                "managed_workspace": "这里是受管或共用资料，请使用「其他升级选项」核对原有权限。",
                "missing_journal": "没有找到旧版个人记忆。请选择旧版保存记忆的文件夹。",
                "review_required": "资料有待审、重复、归属不明或属于其他版本。请先用原程序核对。",
                "history_changed": "资料或操作进度已改变。请保留两侧文件，不要同时写入。",
                "repeat_changed": "新版完整副本又有变化。这次没有切换。请先结束两份记忆的写入，再点升级按钮重新核对。",
                "preview_changed": "预览后记忆或待批申请有变化。这次没有回退，请再点一次退回并核对最新清单。",
                "backup_changed": "备份校验未通过。已停止切换，请保留原件和备份。",
                "busy_assistant": "资料已回退，还有助手连接没有断开。请先退出 DSH 和 Codex，再点「完成断开」。",
                "changed_assistant": "资料已回退。助手位置变了，或另有连接可能仍在使用这份记忆。"
                                     "灵枢保留了无法核实的设置。请退出助手后再点「完成断开」。"
                                     "仍有提示时请保留文件并反馈，无需手改设置。",
                "unavailable_assistant": "资料已回退，暂时找不到原助手，或打不开它的设置。"
                                         "请确认原助手所在盘可用，退出助手后点「完成断开」。",
            }.get(str(exc), "请保留原件和备份，确认旧版及助手已关闭、原资料位置未改变后重试。")
            self.menu()
            messagebox.showerror(title, "本次操作已暂停", detail=detail, parent=self.root)

    def confirm_return(self, dest: Path, review: dict, *, quick: bool) -> bool:
        """功能名：逐笔预览回退去向。适用条件：已在临时目录核对两份副本。
        子功能：用可滚动清单列明去向、待批、恢复入口和实际打开位置，明确点击才提交。
        不适用条件：不显示正文、不把共同记忆当作必能带回的记录，关闭窗口不会执行回退。
        """
        tk = self.tk
        dialog = tk.Toplevel(self.root)
        dialog.title("回退前核对")
        dialog.transient(self.root)
        dialog.configure(bg=CANVAS, padx=20, pady=16)
        dialog.minsize(440, 320)
        dialog.geometry(f"{min(760, self.root.winfo_screenwidth()-48)}x{min(590, self.root.winfo_screenheight()-100)}")
        accepted = False

        def confirm():
            """功能名：记录明确的回退选择。适用条件：持有人点击确认。
            子功能：关闭此次核对窗口。不适用条件：不在按钮内冻结或复制记忆。
            """
            nonlocal accepted
            accepted = True
            dialog.destroy()

        actions = tk.Frame(dialog, bg=CANVAS)
        actions.pack(side="bottom", fill="x", pady=(12, 0))
        cancel = self.button(actions, "暂不回退", dialog.destroy)
        cancel.pack(side="left")
        self.button(actions, "确认退回", confirm, primary=True).pack(side="right")
        dialog.bind("<Escape>", lambda _event: dialog.destroy())
        self.label(dialog, "回退后，哪些记忆还在旧版？", 14, bold=True).pack(anchor="w")
        waiting = sum(item["destination"] == "pending" for item in review["items"])
        self.label(dialog, f"带回旧版 {review['replayed']} 批　仅新版 {review['preserved']} 批　待批准 {waiting} 项",
                   11, bold=True, color=GREEN).pack(anchor="w", pady=(6, 10))
        body = tk.Frame(dialog, bg="white")
        body.pack(fill="both", expand=True)
        scroll = tk.Scrollbar(body)
        scroll.pack(side="right", fill="y")
        listing = tk.Text(body, wrap="char", font=(self.face, 11), bg="white", fg=INK, padx=14, pady=10,
                          bd=0, spacing3=5, yscrollcommand=scroll.set, width=1, height=1)
        listing.pack(fill="both", expand=True)
        scroll.configure(command=listing.yview)
        listing.tag_configure("heading", font=(self.face, 11, "bold"), foreground=GREEN, spacing1=6)
        listing.tag_configure("warning", foreground=RED)
        if review["frozen"]:
            listing.insert("end", "上次回退中断，升级后的入口已冻结。取消后仍需点「继续回退」。\n", "warning")
        if quick:
            listing.insert("end", "确认后将打开旧版副本。请先退出助手，灵枢会断开本次升级管理的连接。\n")
        else:
            listing.insert("end", "确认后将生成两份副本，不自动打开或更换助手设置。受限资料仍须原授权。\n")
        listing.insert("end", "原目录不覆盖。升级后的入口会冻结，两份副本不会互相同步。请只在一份中继续记录。\n",
                       "warning")
        listing.insert("end", "升级后的变更清单\n", "heading")
        listing.insert("end", _return_details(review))
        listing.insert("end", "\n回退后从哪里打开\n", "heading")
        listing.insert("end", _return_paths(dest, quick=quick))
        listing.configure(state="disabled")
        if self.root.winfo_viewable():
            dialog.grab_set()
            cancel.focus_set()
        self.root.wait_window(dialog)
        return accepted

    def return_personal(self, dest: Path, stage: str):
        """功能名：退回已选的个人资料。适用条件：停写并明确确认，或上次确认后中断。
        子功能：预演实际去向，确认后保留完整快照，恢复可兼容增量，断开本实例的托管连接，打开旧版工作台。
        不适用条件：不启动外部程序，不把私有、待批或受限内容放进旧版。
        """
        from tkinter import messagebox

        if stage in ("active", "frozen"):
            source = quick_upgrade.selected(dest)
            review = transition.rollback_preview(source, dest, codec=personal_transfer)
            if not self.confirm_return(dest, review, quick=True):
                return
            transition.rollback(source, dest, expected=review["stamp"], codec=personal_transfer)
        try:
            complete = quick_upgrade.finish(dest)
        except quick_upgrade.MissingAssistants as notice:
            names = {"dsh": "DSH", "codex": "Codex"}
            locations = "\n".join(f"{names[host]} · {folder}" for host, folder, _ in notice.targets)
            if not messagebox.askyesno(
                    "完成断开", "确认原位置已删除？", default="no", parent=self.root,
                    detail=f"资料已回退，以下助手文件夹找不到了。\n{locations}\n\n"
                           "只有你确认已删除这些位置，才选「是」继续。灵枢不会删除文件，也无法核实这些连接。"
                           "如果只是改名、搬家或暂时离线，请选「否」，恢复原位置后再点「完成断开」。"):
                self.menu()
                return
            quick_upgrade.finish(dest, confirmed_missing=notice.targets)
            connections = "你已确认原位置已删除。灵枢只核对了能找到的助手，其他位置可能仍有连接。"
        else:
            connections = ("已核对本次升级管理的连接。" if complete else
                           "旧版没有记下全部连接位置。本次只核对了能找到的助手，其他位置的连接可能仍在。")
        result = transition._read(dest / "return/result.json")
        self.menu()
        messagebox.showinfo("退回 1.0.9", "回退完成，将打开旧版工作台", detail=(
            f"带回 {result['replayed']} 批。另有 {result['preserved']} 批仅在新版完整副本，"
            f"待处理 {result['pending']} 项。\n{connections}\n请只在一份副本中继续记录。\n"
            + _return_paths(dest, quick=True)), parent=self.root)
        self.choose("previous")

    def upgrade(self):
        """功能名：引导升级。适用条件：持有人已另备停写副本。
        子功能：高级入口保留盘点、归属、备份、切换和回退，所有正式步骤需要点选。
        不适用条件：不替换日常配置、不改原目录，不能代替旧受众授权。
        """
        from tkinter import filedialog, messagebox

        title = "其他升级选项"
        if self._backup_busy():
            return

        def select(hint):
            """功能名：选择现有目录。适用条件：本机图形向导。
            子功能：取消时退出本次操作。不适用条件：不自动查找文件夹。
            """
            chosen = filedialog.askdirectory(parent=self.root, mustexist=True, title=hint)
            return Path(chosen) if chosen else None

        new = messagebox.askyesnocancel(title, "是否从停写副本开始新升级？",
                    detail="选“否”继续上次升级或回退。请先关闭正在写入的旧程序和服务。"
                           "只用已备份的独享本机目录，资料以明文保存。", parent=self.root)
        if new is None:
            return
        root = select("选取停写的旧版副本（请勿选择日常目录）")
        if not root:
            return
        try:
            if new:
                report = transition.plan(root, codec=personal_transfer)
                owner = None
                for name, count in sorted(report["owners"].items()):
                    kind = "个人" if report["kind"] == "personal" else "受限"
                    detail = ("将原个人记录作为本人格共同记忆，其他工作也能查阅。" if kind == "个人"
                              else "每个旧主体单独成一个人格。受限历史只归档，普通 AI 检索不可读。"
                                   "完整备份含原账户所有主体，请妥善保管。")
                    choice = messagebox.askyesnocancel(
                        title, f"第 1 步 · {kind}资料，迁入 {name} 的 {count} 版记录？",
                        detail=detail + "\n选“否”查看下一位。选“取消”停止。", parent=self.root)
                    if choice is None:
                        return
                    if choice:
                        owner = name
                        break
                if not owner:
                    return
                parent = select("选择升级文件夹的存放位置（须在旧副本之外）")
                if not parent:
                    return
                dest = parent/"灵枢升级"
                if not messagebox.askokcancel(title, "第 2 步 · 确认在这里建立独立备份？",
                                             detail=_copy_notice(root, dest, planned=True), parent=self.root):
                    return
                transition.prepare(root, dest, reviewed=report, owner=owner, codec=personal_transfer)
            else:
                dest = select("选择原来的“灵枢升级”文件夹")
                if not dest:
                    return
            if (dest/"instance").exists():
                review = transition.rollback_preview(root, dest, codec=personal_transfer)
                if not self.confirm_return(dest, review, quick=False):
                    return
                result = transition.rollback(root, dest, expected=review["stamp"], codec=personal_transfer)
                detail = (f"带回旧版 {result['replayed']} 批，另有 {result['preserved']} 批只在新版完整副本，"
                          f"待处理 {result['pending']} 项。受限资料仍需原授权。只选一侧继续记录。\n"
                          + _return_paths(dest, quick=False))
                messagebox.showinfo(title, "回退核对通过，原新入口已冻结", detail=detail, parent=self.root)
                return
            if not messagebox.askokcancel(title, "第 3 步 · 备份已保存，复核后切换到新实例？",
                    detail=_copy_notice(root, dest, planned=True) + "\n取消可稍后继续。切换后从“打开已有记忆”进入，再点选要连接的助手。", parent=self.root):
                return
            active = transition.activate(root, dest, codec=personal_transfer)
            messagebox.showinfo(title, "迁入核对通过，默认由人类批准", detail=(
                _copy_notice(root, dest) + f"\n打开已有记忆时选择 {active['path']}\n请停止旧库写入，保留原副本以便回退。"), parent=self.root)
        except (OSError, ValueError, RuntimeError, sqlite3.Error, KeyError, TypeError) as exc:
            reasons = {"review_required": "发现待审、重复、限制或归属不明，请先在旧版核对。",
                       "history_changed": "两侧出现变化，已停止切换。请保留所有副本并重新核对。",
                       "preview_changed": "预览后记忆或待批申请有变化。请重新查看清单后再回退。",
                       "backup_changed": "备份校验失败，不能继续。请核对原始副本。",
                       "already_returned": "已经回退，请查看 return 下的完整副本。",
                       "selection": "请另选旧副本之外的空位置，勿覆盖已有升级文件夹。"}
            messagebox.showerror(title, "升级已暂停", detail=reasons.get(str(exc),
                "请检查副本完整性、位置及停写状态。保留所有目录，若在冻结后中断，选“否”继续回退。"),
                parent=self.root)

    def _choose_110(self, root):
        """功能名：人确认后启用 1.0.10 的独立副本。适用条件：检测到已核实的旧版工作区。
        子功能：预览权限、版本与连接，回退后显示两份去向。不适用条件：替人选择、在旧库直接使用新功能。
        """
        from tkinter import messagebox

        report = renewal.preview(root)
        chosen = "old"
        if report["latest"]:
            changes = ("旧版已改动" if report["old_changed"] else "旧版无改动") + "，" + (
                "新版完整副本回退后又有改动" if report["after_return"] else
                "新版有独立记录或设置" if report["new_changed"] else "新版无改动")
            complete = renewal.retained(root, report)
            answer = self.select_repeat(root, complete, notice=changes)
            if answer == "cancel":
                self.menu()
                return None
            if answer == "view":
                if not messagebox.askokcancel(
                        TITLE, "单独打开保留的新版完整副本？",
                        detail="只打开这份副本，可查看和写入。不会更换原入口，也不会同步到旧版。", parent=self.root):
                    self.menu()
                    return None
                return complete
            chosen = "complete" if answer == "complete" else "old"
        summary = report["latest" if chosen == "complete" else "old"]
        names = {"dsh": "DSH", "codex": "Codex"}
        keep = "、".join(names[x["host"]] for x in report["links"]["moves"])
        connections = ("将一起切换已连接的 " + keep + "，完成后请重开助手。" if keep else
                       "可在工作台点选连接助手。")
        if report["links"]["held"]:
            connections += "其他人格、自行设置或无法核对的连接保持原样。"
        prompt = "使用新版完整副本继续？" if chosen == "complete" else "保留 1.0.10 原件，用副本升级？"
        if not messagebox.askokcancel(TITLE, prompt, detail=(
                _counts110(summary) + "\n\n请先关闭旧版和助手。会在原目录旁保留旧版备份和新版副本。"
                "新版启用期间，旧版将暂停写入。可在启动窗口点「退回 1.0.10」。\n"
                + connections + "\n" + _copy_notice(root, renewal._base(root) / str(report["number"]), planned=True)), parent=self.root):
            self.menu()
            return None
        active, results = renewal.activate(root, report, source=chosen)
        self._switched_110(root, results)
        return active

    def _switched_110(self, root, results):
        """功能名：说明迁移后的接入边界。适用条件：工作区副本已独立启用。
        子功能：对无法核对的助手给出可见的接入入口。不适用条件：无依据报告接入成功。
        """
        from tkinter import messagebox

        self.original_110 = root
        if results["left"]:
            messagebox.showinfo(
                TITLE, "有些助手设置保持原样", parent=self.root,
                detail="其他人格、自行配置或暂时无法核对的连接没有替换。如需接入，"
                       "请在工作台打开「连接 AI」，核对助手名称后点选连接或修复。")

    def _open_110(self, root):
        """功能名：找到已启用的副本。适用条件：从默认入口或点选文件夹进入。
        子功能：重启自动恢复，切换中断时续办，保留回退按钮。不适用条件：跨实例自动迁入。
        """
        from tkinter import messagebox

        current = renewal.status(root)
        if not current:
            self.original_110 = renewal.origin(root)
            return root
        phase, dest = current
        if phase == "returning":
            self._return_110(root, resume=True)
            return None
        if phase == "activating":
            if not messagebox.askokcancel(TITLE, "继续上次已确认的升级？",
                    detail="旧版已停写。将核对备份、接续助手并打开新版副本。", parent=self.root):
                self.menu()
                return None
            active, result = renewal.resume(root)
            self._switched_110(root, result)
            return active
        self.original_110 = root
        return dest / "instance"

    def _return_110(self, root, *, resume=False):
        """功能名：从启动器退回 1.0.10。适用条件：本人选择当前已升级的实例。
        子功能：核对两份资料和连接，确认后停止新版并保留完整副本。不适用条件：把新功能降级写入旧库。
        """
        from tkinter import messagebox

        if self._backup_busy():
            return
        try:
            if resume:
                if not messagebox.askokcancel(TITLE, "继续完成已确认的回退？",
                        detail="将核对完整副本与连接，成功后旧版才能重新使用。", parent=self.root):
                    self.menu()
                    return
            else:
                review = renewal.rollback_preview(root)
                if not messagebox.askokcancel(TITLE, "退回 1.0.10，并保留新版完整副本？", parent=self.root,
                        detail="旧版将恢复到升级时，" + _counts110(review["old"]) +
                               "\n\n新版完整副本保留" + _counts110(review["latest"]) +
                               "\n所有新版改动、待批和设置只留在新版。请先关闭助手。"
                               "将尝试恢复原来的连接，断开只属于新版的连接。\n" + review["complete"]):
                    return
            if self._backup_busy():
                return
            if not resume:
                self.stop()
                if self.url or self._backup_busy():
                    # stop() 未真正停服（如备份 guard 拦截）时不继续回退，避免与服务/导出并发。
                    return
            try:
                result = renewal.finish(root) if resume else renewal.rollback(root, review)
            except quick_upgrade.MissingAssistants as notice:
                absent = "\n".join(f"{host} · {folder}" for host, folder, _ in notice.targets)
                if not messagebox.askyesno(TITLE, "确认这些助手位置已删除？", default="no", parent=self.root,
                        detail=absent + "\n无法核实这些位置的连接。如果只是临时离线或改名，请选「否」，"
                                        "恢复原位置后重新打开这份记忆继续。"):
                    self.menu()
                    return
                if self._backup_busy():
                    return
                result = renewal.finish(root, confirmed_missing=notice.targets)
            complete, links, checked = result
            info = "已核对本次管理的连接。" if checked else "只核对了能找到的助手，未找到的位置可能仍有连接。"
            if links["left"]:
                info += "部分旧版连接未恢复。可在原工作台核对后点选连接。"
            self.menu()
            messagebox.showinfo(TITLE, "已退回 1.0.10。请打开原来的 1.0.10 程序。", parent=self.root,
                detail=f"{info}请重开助手。再次打开新版时可以选择继续哪份记忆。\n旧版原件\n{root}\n新版完整副本\n{complete}")
        except (OSError, RuntimeError, Rejected, ValueError, KeyError, TypeError) as exc:
            if not self.url:
                self.menu()
            self.notice.configure(text=_message(exc), fg=RED)

    def choose(self, mode):
        """功能名：选择练习或本机文件库。
        适用条件：在桌面启动窗口选择资料范围。
        子功能：按已确认的升级状态打开旧版或新版完整副本，提醒两边不会同步，其他目录手选。
        不适用条件：不修改文件夹访问控制列表。
        """
        from tkinter import filedialog, messagebox

        if self._backup_busy():
            return
        folder = None
        manual_open = mode == "open_instance"
        if mode == "continue":
            self.personal_upgrade()
            return
        if mode in ("upgraded", "previous", "complete", "kept", "saved_copy"):
            dest, stage = self.upgrade_state
            expected = {"upgraded": ("active",), "previous": ("returned",), "complete": ("returned",),
                        "kept": ("returned", "prepared"), "saved_copy": ("prepared", "active")}
            try:
                check(stage in expected[mode] and dest == quick_upgrade.location()
                      and quick_upgrade.phase(dest) == stage, "history_changed")
                if mode in ("kept", "saved_copy") and stage != "returned":
                    saved = quick_upgrade.saved_copy(dest)
                    check(saved is not None, "history_changed")
                    folder = str(saved)
                else:
                    paths = {"upgraded": "instance", "previous": "return/previous",
                             "complete": "return/complete", "kept": "return/complete"}
                    folder = str(dest / paths[mode])
            except (ValueError, OSError, Rejected, KeyError, RuntimeError, TypeError):
                self.menu()
                self.notice.configure(text="操作进度有变化，请核对后再打开。", fg=RED)
                return
            if mode in ("complete", "saved_copy") and not messagebox.askokcancel(
                    "打开新版完整副本", "打开回退时保留的新版记忆？",
                    detail="这里可以查看新版记录和待批，仍可写入。另一份副本中的新增记录不会自动同步。"
                           "请只在一份副本中继续记录。本次打开不会更换默认入口。", parent=self.root):
                return
            mode = "open" if mode == "previous" else "open_instance"
        elif mode == "recovered":
            chosen = self.backup.pick()
            if not chosen:
                return
            folder, mode = str(chosen), "open_instance"
        elif mode == "instance":
            folder = str(default_home())
        elif mode != "practice":
            create = mode in ("create", "new_instance")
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
                detail=folder + "\n正文、标题和待审批内容可直接读取。",
                parent=self.root,
            ):
                return
        self.notice.configure(text="正在准备本机工作台…", fg=MUTED)
        self.root.update_idletasks()
        self.original_110 = None
        try:
            if folder and mode in ("instance", "open_instance") and Path(folder).is_dir():
                candidate = self._open_110(Path(folder))
                if candidate is None:
                    return
                folder = str(candidate)
            try:
                self.url = self.service.start(mode, folder)
            except Rejected as reason:
                if mode not in ("instance", "open_instance") or str(reason) != "older_instance":
                    raise
                candidate = self._choose_110(Path(folder))
                if candidate is None:
                    return
                folder = str(candidate)
                self.url = self.service.start("open_instance", folder)
        except (OSError, RuntimeError, Rejected, ValueError, KeyError, TypeError) as exc:
            if manual_open and str(exc) == "backup_duplicate":
                self.backup.duplicate(Path(folder))
                return
            if str(exc) == "backup_frozen":
                self.backup.handoff_menu()
                return
            if manual_open and str(exc) == "migration_required" and messagebox.askyesno(
                TITLE, "检测到旧版资料。沿用旧版工作台打开？不会转换资料或接入新 MCP。", parent=self.root
            ):
                try:
                    self.url = self.service.start("open", folder)
                except (OSError, RuntimeError, Rejected) as old_error:
                    self.notice.configure(text=_message(old_error), fg=RED)
                    return
            else:
                self.notice.configure(text=_message(exc), fg=RED)
                return
        self.practice = mode == "practice"
        registered = True
        if manual_open or mode == "new_instance":
            try:
                backup_places.remember(self.service.server.session.store)
            except (OSError, ValueError, RuntimeError, KeyError, TypeError):
                registered = False
        self.running(folder)
        self.browse()
        if not registered:
            self.notice.configure(text="这个自选位置未能登记。核对备份时请从当前工作台进入。", fg=RED)

    def running(self, folder):
        """功能名：显示当前服务和结束入口。适用条件：已取得本机首页地址。
        子功能：按练习或文件库说明留存方式，显示使用中的副本、目录、地址和操作按钮。
        不适用条件：不把浏览器打开结果当作服务状态。
        """
        self.clear()
        box = self.panel()
        title = "练习已启动" if self.practice else "本机资料库已打开"
        dest, stage = self.upgrade_state
        if (folder and stage in ("prepared", "active") and dest.name.isdecimal() and int(dest.name) >= 2
                and Path(folder) == dest.with_name(str(int(dest.name)-1)) / "return/complete"):
            title = "正在使用上次的新版完整副本"
        if folder and stage == "returned":
            if Path(folder) == dest / "return/previous":
                title = "正在使用旧版副本"
            elif Path(folder) == dest / "return/complete":
                title = "正在使用新版完整副本"
        self.label(box, "●  " + title, 13, bold=True, color=GREEN).pack(anchor="w")
        if folder:
            self.field(box, folder)
        hint = (
            "结束服务会清空本次练习。"
            if self.practice
            else "工作库、待审批和旧副本仍是明文。请保留回退资料。"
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
        if self.original_110:
            self.button(actions, "退回 1.0.10", lambda: self._return_110(self.original_110)).pack(side="left", padx=8)
        if folder:
            self.button(actions, "查看保存位置", lambda: self.storage_details(folder)).pack(side="left", padx=6)
        self.button(actions, "结束服务", self.stop).pack(side="right")

    def field(self, box, value):
        """功能名：显示可选中的路径或地址。适用条件：值来自当前启动结果。
        子功能：写入只读文本框并显示末尾。不适用条件：不接受编辑或切换目录。
        """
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
        """功能名：请求浏览器打开首页。适用条件：服务已启动且持有本机地址。
        子功能：尝试打开并提示失败时如何手动访问。不适用条件：不确认页面加载或停止服务。
        """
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
        """功能名：复制工作台地址。适用条件：用户在运行页选择复制。
        子功能：替换剪贴板文字，操作失败时提示手动复制。不适用条件：不复制目录或原文。
        """
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.url)
            self.notice.configure(text="已复制本机地址。请保留这个窗口。", fg=GREEN)
        except self.tk.TclError:
            self.notice.configure(text="剪贴板不可用。可选中上方地址手动复制。", fg=RED)

    def stop(self):
        """功能名：结束本次工作并返回菜单。适用条件：保留启动窗口。
        子功能：停服后清空地址并重画菜单。不适用条件：不销毁窗口或删除资料。
        """
        if self._backup_busy():
            return
        self.service.stop()
        self.url = ""
        self.menu()

    def close(self):
        """功能名：退出启动窗口。适用条件：收到关闭事件。
        子功能：先停止服务，再销毁主窗口。不适用条件：不控制已打开的浏览器标签。
        """
        if self._backup_busy():
            if getattr(self.backup, "running", False):
                self.backup.task.cancel()
                self.notice.configure(text="正在等待文件安全收尾，之后自动退出。", fg=MUTED)
                self.root.after(200, self.close)
            return
        self.service.stop()
        self.root.destroy()


def _no_display():
    """功能名：提示无图形环境的替代入口。适用条件：无法加载 Tk 或创建窗口。
    子功能：先选标准错误流，在无终端的 Windows 上使用提示框并返回失败码。
    不适用条件：不自动启动命令行或演示库。
    """
    if sys.stderr:
        print(FALLBACK, file=sys.stderr)
    elif os.name == "nt":
        # The installed Windows GUI entry point has no terminal for errors.
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, FALLBACK, TITLE, 0x30)
    return 1


def main():
    """功能名：运行图形启动器。适用条件：用户显式选择桌面入口。
    子功能：按需加载 Tk，运行窗口事件，退出循环时收尾，返回进程状态。
    不适用条件：缺少图形环境时只引导用户选择命令行。
    """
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
        # 界面被外部销毁时也等待真实文件工作结束，保留主线程的 Tk 引用直至收尾完成。
        worker = getattr(getattr(launcher, "backup", None), "worker", None)
        if worker is not None and worker.is_alive():
            worker.join()
        launcher.service.stop()
    return 0
