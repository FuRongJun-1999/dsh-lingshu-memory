"""助手入口的位置校验与非正文回执，不查询助手配置或人格。"""

from __future__ import annotations

import os
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from ..kernel.ledger import digest
from ..kernel.model import check, Rejected
from . import local_receipt
from .durability import ExclusiveFileLock, check_directory


def directories(folder, create=False):
    """功能名：逐级检查助手目录。适用条件：固定的本地设置路径。
    子功能：拒绝链接，写入时按需建立私有目录。不适用条件：不跟随重定向。
    """
    for part in (*reversed(folder.parents), folder):
        try:
            check_directory(part, missing_ok=not create)
        except FileNotFoundError:
            part.mkdir(mode=0o700, exist_ok=True)
            check_directory(part)


def address(host, path):
    """功能名：标记同一受管入口。适用条件：本机生成路径与宿主名。
    子功能：按系统路径规则编码后只传摘要。不适用条件：不接受页面提供目录或命令。
    """
    return digest([host, os.path.normcase(str(path))])


def recovery_report():
    """功能名：取得本次恢复记录的位置。适用条件：本机工作台与程序恢复。
    子功能：只取当前用户的固定位置。不适用条件：不作为写入连接的授权。
    """
    from .connection import default_home
    return default_home().parent / "last-recovery.json"


def reported(host, path):
    """功能名：判断这个助手是否列在当前副本的恢复记录中。适用条件：受管助手指向另一程序。
    子功能：只认本机派生的位置与入口摘要，返回是否需要实时复核。不适用条件：不采信旧的接入状态、目标路径或授权。
    """
    if not getattr(sys, "frozen", False):
        return False
    try:
        source = recovery_report()
        directories(source.parent)
        if not source.is_file():
            return False
        data = local_receipt._read(source)
        if Path(data["program"]) != Path(sys.executable).parent:
            return False
        key = address(host, path)
        return any(row.get("key") == key and row["host"] == host for row in data["assistants"])
    except (OSError, ValueError, RuntimeError, Rejected, KeyError, TypeError, AttributeError):
        return False


@dataclass(frozen=True)
class LinkState:
    root: Path
    host: str
    path: Path
    label: str = ""

    @property
    def key(self):
        """功能名：返回入口标识。适用条件：由已核实的本机目标生成。
        子功能：区分同一助手的多套配置。不适用条件：不作为授权凭据。
        """
        return address(self.host, self.path)

    @property
    def marker(self):
        """功能名：定位单入口观测。适用条件：固定宿主位置与活动实例。
        子功能：分离助手和资料。不适用条件：不把状态复制到其他库。
        """
        return self.root / ".assistant-status" / (self.key + ".json")

    def revision(self):
        """功能名：标识当前安装的设置副本。适用条件：运行中的助手和本机设置页。
        子功能：以文件实体和写入时间区分断开、重装与换版本。不适用条件：不把文件状态当作权限或工具调用。
        """
        from .dsh_home import LOCAL
        program = Path(sys.executable)
        if getattr(sys, "frozen", False):
            program = program.with_name("lingshu-mcp.exe")
        files = [self.path, program, self.path.with_name(f".lingshu-{self.host}-binding.json")]
        if self.host == "dsh":
            folder = self.path.parent
            profile = folder.parent if folder.name == LOCAL else folder
            if profile.parent.name == "profiles":
                files += [profile / "package.json", profile / self.path.name, profile.parent.parent / self.path.name]
        stamps = []
        for path in files:
            try:
                info = path.lstat()
            except FileNotFoundError:
                if path in (self.path, program):
                    raise
                stamps.append(None)
            else:
                stamps.append([info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns])
        return digest([self.key, os.path.normcase(str(self.root)), stamps])

    def status(self, version=None):
        """功能名：区分握手、调用与旧回执。适用条件：助手页和人格管理。
        子功能：复核入口、程序、绑定及已交付人格。不适用条件：客户端名称仅为协议观测，不是授权或持续在线证明。
        """
        try:
            state = self.read()
            revision = self.revision()
            if state.get("hold") or state.get("waiting"):
                return "conflict"
            if state.get("discovery") != revision:
                return None
            if state.get("assistant") != self.host:
                return "unknown"
            if not state.get("delivered_version") or version and version != state["delivered_version"]:
                return "restart"
            return "answered" if state.get("response") == revision else "listed"
        except (OSError, Rejected, RuntimeError, ValueError):
            return None

    def responded(self):
        """功能名：核对本次连接。适用条件：当前程序已列出工具且在同一进程成功回复状态。
        子功能：旧文件或未得到回执时显示待核对。不适用条件：不把过去一次成功当作持续在线。
        """
        return self.status() == "answered"

    def read(self):
        """功能名：读取接入状态。适用条件：当前受管入口。
        子功能：验证文件归属，无记录表示未见助手调用。不适用条件：不读取其他入口信息。
        """
        target = self.marker
        directories(target.parent)
        if not os.path.lexists(target):
            return {}
        state = local_receipt._read(target)
        check(state.get("key") == self.key, "integrity")
        return state

    @contextmanager
    def edit(self):
        """功能名：更新观测记录。适用条件：本机受管入口。
        子功能：按入口串行合并并避免相同记录重复写入。不适用条件：不更新人格和模式。
        """
        target = self.marker
        directories(target.parent, create=True)
        with ExclusiveFileLock(target.with_suffix(".lock")):
            old = self.read()
            updated = dict(old, key=self.key)
            yield updated
            if updated != old:
                local_receipt._write(target, updated)

    def observed(self, **values):
        """功能名：保存实际握手或读取情况。适用条件：受管助手已执行对应操作。
        子功能：仅接受服务端生成的事实。不适用条件：不把列表当作一次真实工具调用。
        """
        with self.edit() as state:
            state.update(values)

    def note(self, **values):
        """功能名：附加非关键观测。适用条件：交付、工具列表与实际调用的结果。
        子功能：单独处理状态记录失败，避免已完成的写入被误报失败。不适用条件：授权或暂停仍须可靠落盘。
        """
        try:
            self.observed(**values)
        except (OSError, Rejected, RuntimeError, ValueError):
            return
