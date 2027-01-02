"""本机受管助手的连接观测。每个实例、每个助手入口单独保存，不写人格正文。"""

from __future__ import annotations

import os

from ..kernel.model import check
from . import assistant
from .persona_sources import detect
from .persona_status import LinkState


class Link(LinkState):
    """连接观测和按需重查的来源状态。"""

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
        result = dict(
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
            responded=self.status(version) == "answered",
            delivered=bool(version and version == seen.get("version") and not conflict),
            verified=False,
        )
        if result["private"] and self.host == "codex" and not conflict and not waiting:
            entry = assistant.host_entry(self.root, self.host)
            status = assistant._apply(self.path, self.host, "status", None, self.root, entry)
            if status["state"] == "ready":
                result.update(association=bool(status.get("association")), approval_stamp=status["stamp"])
                if status.get("association_disabled"):
                    result["association_disabled"] = True
        return result


def private_path(root, host):
    """功能名：独立助手配置位置。适用条件：当前实例的专用助手。
    子功能：固定同级目录，不接收程序、账户或路径。不适用条件：不复制既有助手设置。
    """
    check(host in ("dsh", "codex"), "arguments")
    return (
        root.with_name(root.name + ".assistants")
        / host
        / assistant.assistant_targets.FILES[host]
    )


def entries(root, host):
    """功能名：枚举指向实例的受管入口。适用条件：持有人本机的已安装助手。
    子功能：复查命令所指文件实体。不适用条件：不接管自建配置。
    """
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
