"""本机启动器的个人升级流程。旧资料只由持有人选择，备份与回退位置由程序管理。"""
from __future__ import annotations

from pathlib import Path

from ..kernel import Rejected
from ..kernel.model import check
from . import assistant, assistant_targets, transition
from .connection import default_home
from .durability import ExclusiveFileLock, check_directory
from .journal import LOCAL_SCOPE
from .upgrade import _fingerprint


def _local(path: Path) -> None:
    """功能名：校验本机位置。适用条件：备份、旧个人夹和回退目录。
    子功能：拒绝相对路径、网络共享及路径中的链接。不适用条件：不判定是否云同步。
    """
    check(path.is_absolute() and ".." not in path.parts and not path.anchor.startswith(("//", "\\\\")),
          "selection")
    for part in (*reversed(path.parents), path):
        check_directory(part, missing_ok=True)


def location() -> Path:
    """功能名：定位最近的个人升级。适用条件：本机默认应用数据目录。
    子功能：只查看升级专用位置，不在启动时创建文件。不适用条件：不扫描旧资料或助手配置。
    """
    base = default_home().parent / "upgrade-109"
    _local(base)
    last = base / "1"
    if base.exists():
        numbers = [int(p.name) for p in base.iterdir() if p.name.isascii() and p.name.isdecimal()]
        if numbers:
            last = base / str(max(numbers))
    _local(last)
    return last


def phase(dest: Path) -> str:
    """功能名：定位下次应显示的按钮。适用条件：快捷升级专用目录。
    子功能：区分已备份、已切换、冻结中断、待清理及已退回。不适用条件：不接管普通手工备份。
    """
    _local(dest)
    if not dest.exists():
        return "empty"
    check((dest / "selected.json").is_file() and (dest / "upgrade.json").is_file(), "integrity")
    active, result = dest / "instance", dest / "return"
    _local(active)
    _local(result)
    if result.exists():
        _local(result / "previous")
        _local(result / "complete")
        check((result / "complete/journal.json").is_file() and (result / "previous/journal.json").is_file(),
              "integrity")
        check(transition._read(result / "result.json") == transition._read(active / "v4-frozen.json"),
              "integrity")
        if (result / "disconnected.json").exists():
            check(transition._read(result / "disconnected.json") in ({"detached": True}, {"checked": "discovered"}),
                  "integrity")
            return "returned"
        return "cleanup"
    if (active / "v4-frozen.json").exists():
        return "frozen"
    return "active" if active.exists() else "prepared"


def review(root: Path) -> dict:
    """功能名：预览旧个人记录。适用条件：用户点选的已停写资料。
    子功能：核对副本及未处理事项，只接受原个人工作台的单一归属。不适用条件：不合并受管账户。
    """
    _local(root)
    check(not (root / "managed.sqlite3").exists(), "managed_workspace")
    report = transition.plan(root)
    check(report["kind"] == "personal" and report["eligible"], "review_required")
    return report


def prepare(root: Path, dest: Path, report: dict) -> None:
    """功能名：自动备份到独立位置。适用条件：持有人确认个人资料数量及可见范围。
    子功能：用同一份停写检查和备份协议，一并保存本机定位。不适用条件：不写回旧记忆或覆盖已有升级。
    """
    _local(root)
    _local(dest)
    check(not dest.is_relative_to(root) and not root.is_relative_to(dest) and report["kind"] == "personal",
          "selection")
    dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    _local(dest)
    transition.prepare(root, dest, reviewed=report, owner=LOCAL_SCOPE.owner, remember=True)


def selected(dest: Path) -> Path:
    """功能名：恢复用户曾点选的位置。适用条件：用户明确继续这次升级或回退。
    子功能：核对本机记录与原始目录摘要，后续切换仍逐件校验。不适用条件：不使用助手提供的路径。
    """
    _local(dest)
    original = transition._read(dest / "selected.json")
    receipt = transition._read(dest / "upgrade.json")
    check(isinstance(original.get("path"), str) and receipt["reviewed"]["kind"] == "personal", "selection")
    path = Path(original["path"])
    _local(path)
    check(transition._origin(path) == receipt["origin"], "history_changed")
    return path


def finish(dest: Path) -> bool:
    """功能名：完成回退。适用条件：已确认回退、完整快照与旧格式副本均已生成。
    子功能：逐端核实后记录结果，位置不全的旧升级返回假值并单独说明。占用或变化保留现场等待重试。
    不适用条件：不能在回退前执行，不修改助手的其他设置。
    """
    check(phase(dest) == "cleanup", "selection")
    with ExclusiveFileLock(dest / "upgrade.lock"):
        check(phase(dest) == "cleanup", "selection")
        report = transition._read(dest / "return/result.json")
        check(_fingerprint(dest / "return/complete") == report["snapshot"], "backup_changed")
        try:
            check(assistant_targets.receipt(dest / "instance") == dest / "selected.json", "integrity")
            registered = transition._read(dest / "selected.json")
            status = assistant.retire(dest / "instance")
        except (OSError, ValueError, RuntimeError, ImportError) as exc:
            raise Rejected("busy_assistant") from exc
        check(isinstance(status, dict) and status.keys() == {"dsh", "codex"} and all(status.values()),
              "busy_assistant")
        states = {state for results in status.values() for state in results}
        check("changed" not in states, "changed_assistant")
        check("unavailable" not in states, "unavailable_assistant")
        check(states <= {"removed", "absent", "other"}, "busy_assistant")
        complete = "targets" in registered and not registered.get("partial")
        saved = {"detached": True} if complete else {"checked": "discovered"}
        transition._write(dest / "return/disconnected.json", saved)
        return complete
