"""本机受管助手的连接观测。每个实例、每个助手入口单独保存，不写人格正文。"""

from __future__ import annotations

import os
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from ..kernel.model import check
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

    def summary(self, version=None):
        """功能名：显示当前助手的核对情况。适用条件：持有人管理页。
        子功能：来源、版本、工具接入和正式交付分开显示。不适用条件：不宣称首答正确。
        """
        seen = self.read()
        scan = detect(self.host, self.path)
        conflict = bool(scan.sources)
        return dict(
            host=self.host,
            label=self.label,
            key=self.key,
            conflict=conflict,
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
    for path, label in assistant._targets(host, root).items():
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
