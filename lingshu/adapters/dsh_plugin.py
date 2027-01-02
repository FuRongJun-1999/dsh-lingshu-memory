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
        raw = assistant._read(path)
        previous = assistant.inspect("dsh", raw)
        _, initial = persona_binding.read(path, "dsh")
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
        action = "switch" if previous.entry and previous.entry != wanted else "connect"
        token = assistant._stamp(str(path), raw, wanted) if action == "switch" else None
        planned = assistant._verified(previous, wanted, "dsh") if previous.entry != wanted else raw
        check(assistant._read(path) == raw and persona_binding.read(path, "dsh")[1] == initial, "selection")
        result = assistant._apply(path, "dsh", action, token, root, item, recheck=feedback)
        check(result["state"] == "ready", "selection")
        try:
            check(available(profile, assistant._read) and assistant._read(path) == planned, "selection")
            check(persona_binding.matches(path, "dsh", root), "selection")
            check(assistant.inspect("dsh", planned).entry == wanted, "selection")
        except (ValueError, OSError, RuntimeError):
            if planned != raw and assistant._read(path) == planned:
                assistant.save_connection(path, planned, raw, "dsh", restoring=True)
                _, current = persona_binding.read(path, "dsh")
                if not initial and len(current) == 1 and current[0][0] == 0 and persona_binding.matches(path, "dsh", root):
                    persona_binding.update(path, "dsh", initial)
            raise
        return wanted
