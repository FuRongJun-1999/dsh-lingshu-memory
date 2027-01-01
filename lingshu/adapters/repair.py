"""仅限同一 Windows 构建在独立目录通过自检后，重新指向损坏程序的受管连接。"""
from __future__ import annotations

import json
from pathlib import Path
import os
import re
import sys

from ..kernel import Rejected
from ..kernel.model import check
from . import assistant, transition
from .connection import default_home
from .durability import check_directory, check_local_file
from .persona_access import private_path


ERRORS = (OSError, ValueError, RuntimeError, Rejected, KeyError, TypeError, IndexError, AttributeError)


def _personal(root: Path):
    """功能名：列举当前工作台管理的入口位置。适用条件：同一用户的默认库和登记的独立人格。
    子功能：只读目录与标识，不读写记忆或建立实例。不适用条件：不按程序目录扫描其他工作台。
    """
    yield root
    parent = root.with_name(root.name + ".personas")
    if os.path.lexists(parent):
        assistant._directories(parent)
        for group in parent.iterdir():
            members = group / "members"
            if not re.fullmatch("[0-9a-f]{32}", group.name) or not members.exists():
                continue
            assistant._directories(members)
            for child in members.iterdir():
                if re.fullmatch("[0-9a-f]{32}", child.name):
                    assistant._directories(child)
                    yield child / "instance"


def _locations():
    """功能名：枚举固定的受管连接位置。适用条件：恢复已校验的同构建程序。
    子功能：包含插件侧文件、失效清单所在目录、独立人格和已确认的升级记录。
    不适用条件：目录中有文件不表示可以修改，禁止根据程序路径寻找陌生实例。
    """
    from . import assistant_targets, dsh_home, renewal

    anchor = default_home()
    roots = set(_personal(anchor))
    active = renewal.status(anchor)
    if active and active[0] == "active":
        roots.add(active[1] / "instance")
    locations = {}
    issues = set()
    for host in ("codex", "dsh"):
        try:
            default = assistant._location(host, anchor)
            locations[default] = host
            if host == "dsh" and not os.environ.get("DSH_HOME", "").strip():
                for folder, _ in dsh_home.web_homes(anchor, assistant._read):
                    locations[folder / default.name] = host
        except ERRORS:
            issues.add(host)
        for root in roots:
            locations[private_path(root, host)] = host
            try:
                book = assistant_targets.receipt(root)
                if book is not None:
                    for path, identity in assistant_targets.registered(transition._read(book), host).items():
                        assistant_targets.verify(path, identity, root)
                        locations[path] = host
            except ERRORS:
                issues.add(host)
    found = {}
    for path, host in locations.items():
        try:
            assistant._directories(path.parent)
            for candidate in dsh_home.layers(path) if host == "dsh" else (path,):
                if os.path.lexists(candidate):
                    found[candidate] = host
        except ERRORS:
            issues.add(host)
    return roots, found, issues


def _same(left: Path, right: Path):
    """功能名：同一目录或程序的长短名称核对。适用条件：已经过本地位置检查。
    子功能：路径相同或系统文件标识相同时接受。不适用条件：不以文件名接近代替同一份程序。
    """
    try:
        return left == right or left.samefile(right)
    except FileNotFoundError:
        return False


def _profile(path):
    """功能名：核对原生、旧格式和插件连接。适用条件：已经发现 DSH 的受管段。
    子功能：坏清单可以报告但不提供授权，停用插件不重新启用。不适用条件：不看助手对话或用户令牌。
    """
    from . import dsh_home

    plugin = path.parent.name == dsh_home.LOCAL
    profile = path.parent.parent if plugin else path.parent
    if profile.parent.name != "profiles":
        return "unknown" if plugin else None
    if not dsh_home._modern(profile.parent.parent, profile.name, assistant._read):
        return "unknown"
    if plugin and not dsh_home.available(profile, assistant._read):
        return "inactive"
    raw = assistant._read(profile / "package.json")
    meta = json.loads(raw.lstrip("\ufeff"))
    if dsh_home.PLUGIN in meta["dsh"]["profile"]["bundles"] and not dsh_home.declared(meta):
        return "unknown"
    return None


def _candidate(old, path, host, roots):
    """功能名：识别可以自动接回的同人格助手。适用条件：程序 A 已通过来源核对，连接可能仍指向损坏副本 B。
    子功能：复核实例、有效绑定、目录别名、启动参数、程序状态及同组冲突。不适用条件：不运行旧程序或替换其他正常入口。
    """
    from . import dsh_home, persona_binding

    raw = assistant._read(path)
    doc = assistant.inspect(host, raw)
    if not doc.entry:
        return "none", None
    if not doc.managed:
        return "custom", None
    if host == "dsh":
        state = _profile(path)
        if state:
            return state, None
    args = doc.entry["args"]
    root = Path(args[-1])
    program = Path(doc.entry["command"])
    check(root.is_absolute() and program.is_absolute()
          and not any(".." in p.parts or p.anchor.startswith(("//", "\\\\")) for p in (root, program)),
          "selection")
    assistant._directories(root)
    assistant._directories(program.parent)
    if (program.name.lower() != "lingshu-mcp.exe"
            and not _same(program, program.with_name("lingshu-mcp.exe"))):
        return "custom", None
    known = next((r for r in roots if _same(root, r)), None)
    if not known or (not _same(root, default_home()) and not _same(path, private_path(known, host))
                     and not assistant.assistant_targets.receipt(known)):
        return "other", None
    if os.path.lexists(root / "v4-frozen.json") or not persona_binding.matches(path, host, root):
        return "inactive", None
    check(assistant._same_instance(doc.entry, root, tracked=True), "selection")
    if host == "dsh":
        assistant._profiles(path.parent)
        dsh_home.verify_target(path, assistant._read)
    new = Path(sys.executable).parent
    entry = assistant._linked(assistant.host_entry(root, host), path)
    updated = list(args)
    if host == "dsh":
        adapters = {folder / "_internal/lingshu/adapters/dsh_chat.mjs" for folder in
                    (program.parent, program.parent.resolve())}
        if _same(program.parent, old):
            adapters.add(old / "_internal/lingshu/adapters/dsh_chat.mjs")
        check(len(args) >= 4 and args[-3] in {p.as_uri() for p in adapters}, "selection")
        updated[-3] = entry["args"][-3]
    check(entry["args"] == (assistant._without_revision(updated) if host == "codex" else updated), "selection")
    if _same(program.parent, new):
        return "current", None
    same = _same(program.parent, old) or _same(program, old / program.name)
    if not same and program.is_file():
        # 可用副本不自动改写。仅同构建并已明确缺件的副本能自动接回。
        marker = program.with_name("恢复完整程序.cmd")
        if not _identical(marker, new / marker.name) or _intact(program.parent):
            return "choose", None
    text = assistant._verified(doc, dict(entry, args=updated), host)
    return "updated", (path, host, raw, text)


def _identical(path, other):
    """功能名：核对同构建的文件。适用条件：旧版启动器或还原脚本可用。
    子功能：验证本机普通文件、长度和逐字节内容。不适用条件：不执行未知命令。
    """
    if not path.is_file():
        return False
    check_local_file(path)
    return path.stat().st_size == other.stat().st_size and path.read_bytes() == other.read_bytes()


def _intact(folder):
    """功能名：辨认另一份仍完整的同构建程序。适用条件：安装副本有相同恢复脚本。
    子功能：核对当前构建的文件清单和内容，不启动未知二进制。不适用条件：不验证其他版本。
    """
    from hashlib import sha256

    new = Path(sys.executable).parent
    data = json.loads((new / "_internal/bundle.json").read_bytes())
    for name, expected in data["files"].items():
        path = folder / name
        assistant._directories(path.parent)
        if not path.is_file():
            return False
        check_local_file(path)
        if sha256(path.read_bytes()).hexdigest() != expected:
            return False
    return True


def _plan(old: Path):
    """功能名：逐个助手规划复原。适用条件：同构建核对完成。
    子功能：一个入口无法识别时保留其原状并单独报告其他入口。不适用条件：不把未找到的原件视为新授权。
    """
    from .persona_status import address

    roots, files, issues = _locations()
    changes, rows = [], []
    for host in sorted(issues):
        rows.append(dict(host=host, state="unknown"))
    for path, host in sorted(files.items()):
        try:
            state, change = _candidate(old, path, host, roots)
        except ERRORS:
            state, change = "unknown", None
        if change is not None:
            changes.append(change)
        if state != "none":
            rows.append(dict(host=host, key=address(host, path), state=state))
    return changes, rows


def _switch(changes, *, verify=None) -> int:
    """功能名：按统一顺序切换设置。适用条件：目标和原值均已确定。
    子功能：锁内重查资格，全部写完再回读，失败时只逆序撤回本次仍持有的内容。
    不适用条件：不能覆盖其他编辑者的改动，不保证强制断电时跨文件原子性。
    """
    applied = []
    with assistant.locked_paths(*(item[0] for item in changes)):
        for path, _, raw, _ in changes:
            check(assistant._read(path) == raw, "stale_snapshot")
        if verify:
            verify()
        try:
            for item in changes:
                path, host, raw, text = item
                applied.append(item)
                assistant.save_connection(path, raw, text, host)
            for path, host, _, text in changes:
                check(assistant._read(path) == text, "stale_snapshot")
                from .persona_binding import matches
                entry = assistant.inspect(host, text).entry
                if entry:
                    check(matches(path, host, Path(entry["args"][-1])), "stale_snapshot")
                if host == "dsh":
                    from .dsh_home import verify_target
                    verify_target(path, assistant._read)
        except ERRORS:
            code = 15
            for path, host, raw, text in reversed(applied):
                try:
                    current = assistant._read(path)
                    if current == text:
                        assistant._save(path, text, raw, host)
                    elif current != raw:
                        code = 16
                except ERRORS:
                    code = 16
            return code
    return 0


def _report():
    """功能名：取得本次程序恢复的反馈位置。适用条件：本机 Windows 用户。
    子功能：与实例、记忆、程序文件分开保存。不适用条件：不作为连接授权或可执行命令。
    """
    return default_home().parent / "last-recovery.json"


def feedback(host, path):
    """功能名：在恢复的工作台提示尚未接回的助手。适用条件：本程序产生过同构建复原记录。
    子功能：只取本入口受管状态，是否连通仍查实时回执。不适用条件：不接受历史记录中的路径或授权。
    """
    from .persona_status import address

    if not getattr(sys, "frozen", False):
        return None
    try:
        source = _report()
        assistant._directories(source.parent)
        if not source.is_file():
            return None
        data = transition._read(source)
        if Path(data["program"]) != Path(sys.executable).parent:
            return None
        key = address(host, path)
        for row in data["assistants"]:
            if row.get("key") == key and row["host"] == host:
                # 提示只决定是否重查。连接现已修正时，旧的异常不能永久锁住接回入口。
                try:
                    roots, files, issues = _locations()
                    if host in issues or files.get(path) != host:
                        return "unknown"
                    state, _ = _candidate(Path(data["program"]), path, host, roots)
                    return state
                except ERRORS:
                    return "unknown"
    except ERRORS:
        return None
    return None


def reconnect(old: Path) -> int:
    """功能名：恢复同构建程序的原有助手连接。适用条件：新程序已通过独立恢复脚本的同构建检查。
    子功能：报告已设置、原来未连接、保留原状、需要核对、失败和未完整回退。不适用条件：不替人授权或把设置当响应。
    """
    try:
        new = Path(sys.executable).parent
        check(old.is_absolute() and ".." not in old.parts and not old.anchor.startswith(("//", "\\\\")), "selection")
        assistant._directories(old)
        check_directory(old)
        check(not new.samefile(old), "selection")
        check(any(_identical(old / name, new / name) for name in ("恢复完整程序.cmd", "灵枢.exe")), "selection")
        changes, rows = _plan(old)

        def verify():
            """功能名：再次检查整个组合。适用条件：助手设置已经加锁。
            子功能：避免重用已变化的方案。不适用条件：不信任旧试算提供的资格。
            """
            check((changes, rows) == _plan(old), "stale_snapshot")

        result = _switch(changes, verify=verify) if changes else 0
        if result:
            for row in rows:
                if row["state"] == "updated":
                    row["state"] = "incomplete" if result == 16 else "failed"
        elif not rows:
            result = 17
        elif any(r["state"] in ("unknown", "choose") for r in rows):
            result = 18
        report = _report()
        assistant._directories(report.parent, create=True)
        if os.path.lexists(report):
            check_local_file(report)
        transition._write(report, dict(program=str(new), assistants=rows, result=result))
        return result
    except ERRORS:
        return 15
