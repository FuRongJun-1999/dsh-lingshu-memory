"""由已启用的 DSH 原生入口创建私有连接，复用工作台接入规则。"""
from __future__ import annotations

import os
from pathlib import Path

from .dsh_home import LOCAL, available


def activate(profile):
    """功能名：由宿主启用随包程序。适用条件：Windows 完整包的 DSH 用户启用操作。
    子功能：使用独立受管连接、防重复、核实上次选择和断开标记，在同一实例上切换已自检程序。
    不适用条件：不自动恢复被撤销的连接、不导入旧库、不采用任意命令或改写宿主设置。
    """
    import sys
    from . import assistant, persona_binding, renewal
    from .connection import default_home
    from .instance import open_instance
    from ..kernel.model import check

    check(getattr(sys, "frozen", False) and profile.is_absolute() and ".." not in profile.parts
          and not profile.anchor.startswith(("//", "\\\\")), "selection")
    assistant._directories(profile)
    path = profile / LOCAL / "cordis.patch.yml"
    if not available(profile, assistant._read):
        return {"skip": True}
    with assistant.locked_paths(path):
        if not available(profile, assistant._read):
            return {"skip": True}
        previous = assistant.inspect("dsh", assistant._read(path))
        if previous.entry is None and (path.exists() or os.path.lexists(path.parent / ".lingshu-dsh-binding.json")):
            return {"skip": True}
        if previous.entry is not None:
            check(previous.managed, "selection")
            root = Path(previous.entry["args"][-1])
            check(assistant._same_instance(previous.entry, root), "selection")
        else:
            root = default_home()
            selected = renewal.status(root)
            if selected:
                check(selected[0] == "active", "selection")
                root = selected[1] / "instance"
        assistant._directories(root)
        check(not os.path.lexists(root / "v4-frozen.json"), "selection")
        if previous.entry is not None:
            check(persona_binding.matches(path, "dsh", root), "selection")
        elif os.path.lexists(path.with_name(".lingshu-dsh-binding.json")):
            return {"skip": True}
        open_instance(root, create=previous.entry is None and (not root.exists() or not any(root.iterdir())))
        root = assistant._instance_location(root)
        item = assistant.host_entry(root, "dsh")
        wanted = assistant._linked(item, path)
        if not available(profile, assistant._read):
            return {"skip": True}
        from .repair import feedback
        if previous.entry and previous.entry != wanted:
            token = assistant._stamp(str(path), assistant._read(path), wanted)
            # 切换的是本实例的程序位置，旧资料及其工作身份不动。
            result = assistant._apply(path, "dsh", "switch", token, root, item, recheck=feedback)
        else:
            result = assistant._apply(path, "dsh", "connect", None, root, item, recheck=feedback)
        check(result["state"] == "ready" and available(profile, assistant._read), "selection")
        check(assistant.inspect("dsh", assistant._read(path)).entry == wanted, "selection")
        return wanted
