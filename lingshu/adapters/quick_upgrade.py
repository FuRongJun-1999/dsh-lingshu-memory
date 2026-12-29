"""本机启动器的个人升级流程。旧资料只由持有人选择，备份与回退位置由程序管理。"""
from __future__ import annotations

from contextlib import contextmanager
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
            check(transition._read(result / "disconnected.json") in (
                {"detached": True}, {"checked": "discovered"}, {"checked": "holder_confirmed_missing"}), "integrity")
            return "returned"
        return "cleanup"
    if (active / "v4-frozen.json").exists():
        if transition._read(active / "v4-frozen.json").get("kind") == "upgrade-110":
            return "active"
        return "frozen"
    return "active" if active.exists() else "prepared"


def review(root: Path, *, codec=None) -> dict:
    """功能名：预览旧个人记录。适用条件：用户点选的已停写资料。
    子功能：核对副本及未处理事项，只接受原个人工作台的单一归属。不适用条件：不合并受管账户。
    """
    _local(root)
    check(not (root / "managed.sqlite3").exists(), "managed_workspace")
    report = transition.plan(root, codec=codec)
    check(report["kind"] == "personal" and report["eligible"], "review_required")
    return report


def _saved_path(root: Path, dest: Path) -> Path | None:
    """功能名：定位本轮快捷升级之前的新版完整副本。适用条件：连续编号的两次快捷升级。
    子功能：用上一次固定回退位置和旧版来源同时核对。不适用条件：不扫描其他目录或接受外来完整副本路径。
    """
    if not dest.name.isascii() or not dest.name.isdecimal() or int(dest.name) < 2:
        return None
    prior = dest.with_name(str(int(dest.name)-1))
    if root != prior / "return/previous":
        return None
    check(phase(prior) == "returned", "history_changed")
    return prior / "return/complete"


def saved_copy(dest: Path) -> Path | None:
    """功能名：在已备份或已升级后提供上次保留的副本。适用条件：用户查看快捷升级菜单。
    子功能：仅按已校验的备份定位来源。不适用条件：不把副本设为默认或连接助手。
    """
    if phase(dest) not in ("prepared", "active"):
        return None
    return _saved_path(selected(dest), dest)


@contextmanager
def _repeat_locked(root: Path, dest: Path):
    """功能名：在稳定的完整副本上核对再次升级的来源。适用条件：个人快捷升级。
    子功能：有前次回退时取得同一把写锁并比对已保存快照，保持到复制或切换结束。
    不适用条件：不在等待用户点击时持锁，不复制完整副本内容到旧版。
    """
    full = _saved_path(root, dest)
    if full is None:
        yield None
        return
    with ExclusiveFileLock(full / "journal.lock"):
        check(_saved_path(root, dest) == full, "history_changed")
        outcome = transition._read(full.parent / "result.json")
        stamp = _fingerprint(full)
        yield dict(complete=full, stamp=stamp, changed=stamp != outcome["snapshot"])


def repeat_review(root: Path, dest: Path) -> dict | None:
    """功能名：判断再次升级是否需要明确选择来源。适用条件：首次备份或中断后继续。
    子功能：返回完整副本的本次摘要，首次升级返回空。不适用条件：不替用户决定合并。
    """
    with _repeat_locked(root, dest) as review:
        return review


def activate(dest: Path, *, repeat: dict | None = None, codec=None) -> dict:
    """功能名：按已确认的旧版副本切换。适用条件：快捷备份已完成。
    子功能：在正式切换前重验精确快照，保留原有的旧版来源和备份复核。
    不适用条件：不沿用完整副本再次变化之前的选择。
    """
    root = selected(dest)
    with _repeat_locked(root, dest) as current:
        check(current == repeat, "repeat_changed")
        return transition.activate(root, dest, codec=codec)


def prepare(root: Path, dest: Path, report: dict, *, repeat: dict | None = None, codec=None) -> None:
    """功能名：自动备份到独立位置。适用条件：持有人确认个人资料数量及可见范围。
    子功能：复核上次完整副本的变化，按停写检查和备份协议保存本机定位。不适用条件：不写回旧记忆或覆盖已有升级。
    """
    _local(root)
    _local(dest)
    check(not dest.is_relative_to(root) and not root.is_relative_to(dest) and report["kind"] == "personal",
          "selection")
    dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    _local(dest)
    with _repeat_locked(root, dest) as current:
        check(current == repeat, "repeat_changed")
        transition.prepare(root, dest, reviewed=report, owner=LOCAL_SCOPE.owner, remember=True, codec=codec)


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


class MissingAssistants(Rejected):
    """功能名：请求确认已消失的位置。适用条件：可访问的助手均已核对。
    子功能：向本机启动器提供待核对位置。不适用条件：不通过错误文本泄露目录或自动替人确认。
    """

    def __init__(self, targets):
        """功能名：绑定本轮待确认目标。适用条件：持有升级锁并已做两遍核查。
        子功能：保存供本次界面确认的不可变快照。不适用条件：不写入资料或日志。
        """
        super().__init__("unavailable_assistant")
        self.targets = tuple(targets)


def detach(dest: Path, *, confirmed_missing: tuple = ()) -> bool:
    """功能名：核实已冻结的实例接入。适用条件：持有升级锁且新版完整副本已校验。
    子功能：兼容两种来源，保留无法访问和明确未核实的区别。不适用条件：凭程序名移除其他实例。
    """
    try:
        _local(dest / "instance")
        check(assistant_targets.receipt(dest / "instance") == dest.resolve(strict=True) / "selected.json",
              "integrity")
        registered = transition._read(dest / "selected.json")
        missing = []
        status = assistant.retire(dest / "instance", missing=missing)
    except (OSError, ValueError, RuntimeError, ImportError) as exc:
        raise Rejected("busy_assistant") from exc
    check(isinstance(status, dict) and status.keys() == {"dsh", "codex"} and all(status.values()),
          "busy_assistant")
    states = {state for results in status.values() for state in results}
    check("changed" not in states, "changed_assistant")
    check("unavailable" not in states, "unavailable_assistant")
    check(states <= {"removed", "absent", "other", "missing"} and
          ("missing" in states) == bool(missing), "busy_assistant")
    check(registered == transition._read(dest / "selected.json"), "history_changed")
    if missing and not confirmed_missing:
        raise MissingAssistants(missing)
    check(tuple(missing) == confirmed_missing, "history_changed")
    complete = not missing and "targets" in registered and not registered.get("partial")
    return complete


def finish(dest: Path, *, confirmed_missing: tuple = ()) -> bool:
    """功能名：完成回退。适用条件：已确认回退、完整快照与旧格式副本均已生成。
    子功能：逐端核实，原位置确已消失时要求确认且复核。未核实的位置返回假值。占用或变化保留现场。
    不适用条件：不能在回退前执行，不修改助手的其他设置。
    """
    check(phase(dest) == "cleanup", "selection")
    with ExclusiveFileLock(dest / "upgrade.lock"):
        check(phase(dest) == "cleanup", "selection")
        report = transition._read(dest / "return/result.json")
        check(_fingerprint(dest / "return/complete") == report["snapshot"], "backup_changed")
        complete = detach(dest, confirmed_missing=confirmed_missing)
        saved = {"detached": True} if complete else {
            "checked": "holder_confirmed_missing" if confirmed_missing else "discovered"}
        transition._write(dest / "return/disconnected.json", saved)
        return complete
