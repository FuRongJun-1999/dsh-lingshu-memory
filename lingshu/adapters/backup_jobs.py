"""备份操作进度。不在任务记录里保存输入、原文、密钥或用户路径。"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from secrets import token_hex
from threading import RLock

from ..kernel.model import check
from . import backup_places, transition
from .persona_catalog import safe_id
from .persona_status import directories


LABELS = {
    "choose": "等待你在灵枢窗口确认位置",
    "snapshot": "正在取得一致的备份副本",
    "pack": "已取得副本。可以继续使用记忆，之后的修改留给下一次备份",
    "seal": "正在保护这份副本",
    "verify": "正在核对备份与原件",
    "read": "正在隔离目录核验，不会启用",
    "confirm": "核验通过，等待你在灵枢窗口确认",
    "deliver": "正在保存并读回核对，请保留两处设备连接",
    "activate": "正在登记已确认的工作库",
    "cleanup": "正在检查本机临时资料",
    "stopping": "正在等待安全停止，已写出的文件会保留",
}
FINAL = {"finished", "cancelled", "failed", "uncertain", "residue"}
_CURRENT = ContextVar("backup_job", default=None)


def checkpoint(phase):
    """功能名：在安全边界接受取消。适用条件：当前线程有持有人发起的任务。
    子功能：更新进度，进入不可分割的提交前作最后一次检查。不适用条件：不在替换和清理中间杀掉线程。
    """
    task = _CURRENT.get()
    if task:
        task.step(phase)


def record(owner):
    """功能名：取本机任务记录位置。适用条件：已核对当前人格或启动器。
    子功能：只定位短状态。不适用条件：不按前端路径读写。
    """
    return backup_places.area() / "progress" / ((safe_id(owner) if owner else "launcher") + ".json")


def previous(owner):
    """功能名：重开时读取上次步骤。适用条件：本机没有正在展示的任务。
    子功能：未收尾的任务一律要求复查，不自动重做。不适用条件：不以进度批准恢复或判断文件可用。
    """
    try:
        path = record(owner)
        directories(path.parent)
        if not path.is_file():
            return {"active": False}
        item = transition._read(path)
        if item.get("phase") in FINAL and isinstance(item.get("text"), str):
            return dict(active=False, phase=item["phase"], text=item["text"][:220])
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError):
        pass
    return dict(active=False, phase="uncertain",
                text="上次任务还没有完成记录。请先核对已恢复的记忆、备份文件和暂存位置。")


class Task:
    """一个任务仅保存操作、归属和步骤。界面消失后仍能完成收尾。"""

    def __init__(self, owner, action):
        """功能名：开始一次操作。适用条件：已取得本机窗口的任务锁。
        子功能：生成无关正文的编号。不适用条件：不创建副本。
        """
        self.owner, self.action = owner, action
        self.key = token_hex(12)
        self.lock = RLock()
        self.stopped = self.committed = False
        self.phase, self.text = "choose", LABELS["choose"]

    @contextmanager
    def running(self):
        """功能名：绑定后台线程。适用条件：已确认文件选择。
        子功能：在退出时解除本次进度。不适用条件：不跨线程使用界面。
        """
        token = _CURRENT.set(self)
        try:
            yield
        finally:
            _CURRENT.reset(token)

    def step(self, phase, text=None):
        """功能名：报告当前步骤。适用条件：执行、交付与回收。
        子功能：提交后只做安全收尾，进度写入失败不得回退已完成操作。不适用条件：不保存异常对象和文件名。
        """
        with self.lock:
            if phase not in FINAL | {"cleanup"}:
                check(not self.stopped, "backup_cancelled")
            if phase in {"deliver", "activate", "cleanup"}:
                self.committed = True
            self.phase, self.text = phase, text or LABELS[phase]
            try:
                target = record(self.owner)
                directories(target.parent, create=True)
                transition._write(target, dict(id=self.key, phase=phase, text=self.text[:220]))
            except (OSError, ValueError, RuntimeError):
                pass

    def cancel(self):
        """功能名：请求安全停止。适用条件：操作仍可撤销。
        子功能：复用当前任务，不干预已经开始的交付。不适用条件：不抹除用户选择的文件。
        """
        with self.lock:
            if not self.committed and self.phase not in FINAL:
                self.stopped = True

    def view(self):
        """功能名：返回非敏感进度。适用条件：同一人格的本机工作台。
        子功能：明确可取消状态和完成结果。不适用条件：不返回文件或密钥。
        """
        with self.lock:
            active = self.phase not in FINAL
            phase = "stopping" if active and self.stopped and not self.committed else self.phase
            return dict(id=self.key, phase=phase, active=active, action=self.action,
                        can_cancel=active and not self.committed and not self.stopped,
                        text=LABELS.get(phase, self.text))
