"""持有人选择冲突处理。核对全部来源，未知宿主仅提供独立入口。"""

from __future__ import annotations


from ..kernel.ledger import digest
from ..kernel.model import check
from . import assistant, persona_access
from .persona_access import Link
from .persona_sources import detect
from .personas import active_profile
from .profiles import CORE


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


def private_link(root, host):
    """功能名：为一个人格配置全新助手入口。适用条件：持有人已明确请求。
    子功能：沿用正常接入生成、锁定、读回与退出检查。不适用条件：不更换同名个人配置。
    """
    path = private_path(root, host)
    entry = assistant.host_entry(root, host)
    with assistant._locked(path):
        state = assistant._apply(path, host, "connect", None, root, entry)
        if state["state"] == "moved":
            state = assistant._apply(path, host, "switch", state["stamp"], root, entry)
    check(state["state"] == "ready", "connection_changed")
    return Link(root, host, path, "独立入口")


def overview(store):
    """功能名：展示受影响的助手。适用条件：本机持有人处于首页或管理页。
    子功能：仅返回摘要、待处理来源和交付状态。不适用条件：不自动展示灵魂文件正文。
    """
    from .personas import connections

    active = active_profile(store)
    links = connections(store.path.parent, active["version"])
    return dict(links=links, enabled=active["confirmed"])


def review(link, store):
    """功能名：建立可核对的两侧快照。适用条件：持有人打开冲突窗口。
    子功能：绑定完整来源、有效版本和助手设置，外部修改使旧确认无效。不适用条件：不从单纯的工具名推测身份。
    """
    scan = detect(link.host, link.path)
    active = active_profile(store)
    value = [
        link.key,
        store.scope.owner,
        active["version"],
        scan.token,
        digest(assistant._read(link.path) or ""),
    ]
    return scan, active, value


def request(directory, store, data):
    """功能名：处理持有人的冲突决定。适用条件：已核实工作台当前实例。
    子功能：比较、暂缓、单来源交付和继承入口。不适用条件：不允许外部参数隐式改变权限。
    """
    action = data["action"]
    if action == "connections" and len(data) == 1:
        return overview(store)
    if action == "private" and set(data) == {"action", "host"}:
        link = private_link(store.path.parent, data["host"])
        return dict(key=link.key)
    link = persona_access.find(store.path.parent, data.get("key"))
    if action == "defer" and set(data) == {"action", "key"}:
        persona_access.pause(link)
        return dict(status="paused")
    scan, active, value = review(link, store)
    if action == "conflict" and set(data) == {"action", "key"}:
        return dict(
            active=active,
            id=store.scope.owner,
            core=CORE,
            host=link.host,
            label=link.label,
            sources=[
                dict(label=s.label, body=s.body, kind=s.kind) for s in scan.sources
            ],
            supported=not scan.uncertain
            and all(s.kind == "soul" for s in scan.sources),
            stamp=directory.offer("use", value),
        )
    if action == "use" and set(data) == {"action", "key", "stamp", "confirmed"}:
        directory.accept("use", value, data)
        check(active["confirmed"], "profile_unconfirmed")
        persona_access.select(link, scan)
        return dict(status="waiting")
    if action in ("inherit_form", "inherit_preview", "inherit"):
        from . import persona_inherit

        return persona_inherit.handle(directory, store, link, scan, value, data)
    check(False, "arguments")
