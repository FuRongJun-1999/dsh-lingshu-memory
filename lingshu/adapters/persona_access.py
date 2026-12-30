"""本机受管助手的连接观测。每个实例、每个助手入口单独保存，不写人格正文。"""

from __future__ import annotations

import os
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from ..kernel.model import check, Rejected
from . import assistant, transition
from .durability import ExclusiveFileLock
from .persona_sources import address, detect


@dataclass(frozen=True)
class Link:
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

    def read(self):
        """功能名：读取接入状态。适用条件：当前受管入口。
        子功能：验证文件归属，无记录表示未见助手调用。不适用条件：不读取其他入口信息。
        """
        target = self.marker
        assistant._directories(target.parent)
        if not os.path.lexists(target):
            return {}
        state = transition._read(target)
        check(state.get("key") == self.key, "integrity")
        return state

    @contextmanager
    def edit(self):
        """功能名：更新观测记录。适用条件：本机受管入口。
        子功能：按入口串行合并并避免相同记录重复写入。不适用条件：不更新人格和模式。
        """
        target = self.marker
        assistant._directories(target.parent, create=True)
        with ExclusiveFileLock(target.with_suffix(".lock")):
            old = self.read()
            updated = dict(old, key=self.key)
            yield updated
            if updated != old:
                transition._write(target, updated)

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

    def summary(self, version=None):
        """功能名：显示当前助手的核对情况。适用条件：持有人管理页。
        子功能：来源、版本、工具接入和正式交付分开显示。不适用条件：不宣称首答正确。
        """
        seen = self.read()
        scan = detect(self.host, self.path)
        granted = not scan.uncertain and seen.get("grant") == scan.token
        waiting = bool(granted and seen.get("waiting"))
        conflict = not waiting and (
            bool(seen.get("hold"))
            or bool((scan.sources or seen.get("grant")) and not granted)
        )
        return dict(
            host=self.host,
            label=self.label,
            private=self.label == "独立入口",
            switched=bool(seen.get("binding")),
            key=self.key,
            conflict=conflict,
            waiting=waiting,
            chosen=bool(granted and not waiting),
            sources=[s.label for s in scan.sources],
            uncertain=scan.uncertain,
            tools=bool(seen.get("tools")),
            called=bool(seen.get("called")),
            delivered=bool(version and version == seen.get("version") and not conflict),
            verified=False,
        )


def entries(root, host):
    """功能名：枚举指向实例的受管入口。适用条件：持有人本机的已安装助手。
    子功能：复查命令所指文件实体。不适用条件：不接管自建配置。
    """
    from .persona_choices import private_path

    paths = assistant._targets(host, root)
    extra = private_path(root, host)
    if os.path.lexists(extra):
        paths[extra] = "独立入口"
    for path, label in paths.items():
        doc = assistant.inspect(host, assistant._read(path))
        if doc.managed and assistant._same_instance(doc.entry, root):
            yield Link(root, host, path, label)


def find(root, key):
    """功能名：选择受管助手。适用条件：已登记的本机入口。
    子功能：将按钮标识重新匹配到实际位置。不适用条件：不接受路径或命令。
    """
    for host in ("dsh", "codex"):
        for link in entries(root, host):
            if link.key == key:
                return link
    check(False, "stale_snapshot")


class Gate:
    """只对本地实际连接执行隔离。未受管客户端仍走标准 MCP。"""

    def __init__(self, link):
        """功能名：隔离单个服务进程。适用条件：已核对受管入口或通用标准流。
        子功能：在当前连接内记录已验证的提示来源。不适用条件：不从旧窗口恢复授权状态。
        """
        self.link = link
        self.applied = None
        self.omit = []

    def permit(self, *, live=None, tool=False):
        """功能名：每次交付或调用前阻断冲突。适用条件：连接校验已经完成。
        子功能：比对已确认的来源及宿主实际段，未知或变更不能沿用旧选择。不适用条件：不靠工具参数解除暂停。
        """
        from .persona_sources import section_digest

        self.omit = []
        link = self.link
        if not link:
            return True
        scan = detect(link.host, link.path)
        state = link.read()
        accepted = state.get("grant") == scan.token and not scan.uncertain
        expected = sorted(section_digest(s) for s in scan.sources if s.kind == "soul")
        if live is not None:
            check(
                type(live) is list
                and len(live) <= 64
                and all(type(x) is str and len(x) == 64 for x in live),
                "arguments",
            )
            live = sorted(live)
        if not (scan.sources or live or state.get("hold") or state.get("grant")):
            return True
        if accepted and len(expected) == len(scan.sources):
            if live is not None and live == expected and link.host == "dsh":
                self.omit = expected
                self.applied = scan.token
                link.observed(hold=False, waiting=False)
                return True
            if not expected and not live:
                link.observed(hold=False, waiting=False)
                return True
            if live is None:
                return bool(
                    tool
                    and self.applied == scan.token
                    and not state.get("hold")
                    and not state.get("waiting")
                )
        self.applied = None
        with link.edit() as info:
            if info.get("grant") == state.get("grant"):
                info.update(hold=True, waiting=False, version=None, grant=None)
        return False


def pause(link):
    """功能名：持有人暂不处理。适用条件：当前有已知或已记录的冲突。
    子功能：保留暂停并撤销先前选择。不适用条件：不改变人格本身的权限模式。
    """
    link.observed(hold=True, grant=None, version=None, waiting=False)


def select(link, scan):
    """功能名：记录人类的本次选择。适用条件：已预览本次来源及目标。
    子功能：只接受完整可匹配的灵魂文件来源，其余须独立入口。不适用条件：不屏蔽宿主指令、项目要求或第三方插件。
    """
    check(
        not scan.uncertain and all(s.kind == "soul" for s in scan.sources),
        "independent_required",
    )
    check(detect(link.host, link.path).token == scan.token, "stale_snapshot")
    from .persona_binding import millis

    link.observed(
        hold=True, waiting=True, grant=scan.token, selected=millis(), version=None
    )
