"""1.0.10 单人格的可撤回切换。旧版只增加停写标志，所有新写入都在独立副本。"""

from __future__ import annotations

from contextlib import ExitStack
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from ..kernel.ledger import digest
from ..kernel.model import check
from . import (
    assistant_targets,
    quick_upgrade,
    renewal_data as data,
    renewal_links as links,
    transition,
)
from .durability import ExclusiveFileLock, check_directory, check_local_file, fsync_dir
from .journal import check_layout
from .transition import _read, _write


STOP = "v4-frozen.json"
KIND = "upgrade-110"


def _base(root):
    """功能名：确定旧库自己的升级位置。适用条件：绝对本机目录。
    子功能：不同人格分别保存，拒绝链接和跨目录。不适用条件：远程或混合工作区。
    """
    quick_upgrade._local(root)
    check_directory(root)
    check(root.parent != root, "selection")
    # 先拒绝目录重定向，再用实际目录名派生唯一升级位置，避免长短名称各开一个批次。
    original = root.resolve(strict=True)
    base = original.with_name(original.name + ".lingshu-1.1")
    quick_upgrade._local(base)
    return base


def _cycles(root):
    """功能名：找出已建立的升级批次。适用条件：同一个本机实例。
    子功能：以数字编号区分尝试，拒绝路径重定向。不适用条件：按时间猜测应保留的资料。
    """
    base = _base(root)
    if not base.exists():
        return []
    numbers = sorted(
        (
            int(p.name)
            for p in base.iterdir()
            if p.name.isascii() and p.name.isdecimal()
        ),
        reverse=True,
    )
    result = [base / str(i) for i in numbers]
    for path in result:
        check_directory(path)
    return result


def _receipt(root, dest):
    """功能名：核对本轮记录。适用条件：升级预览或恢复被打断的切换。
    子功能：绑定原库、升级位置、人格与接入清单。不适用条件：接收任意回执里的跳转路径。
    """
    check(dest.parent == _base(root), "selection")
    quick_upgrade._local(dest / "instance")
    check_directory(dest / "instance")
    plan = _read(dest / "upgrade.json")
    check(
        plan["kind"] == KIND
        and plan["origin"] == transition._origin(root)
        and plan["number"] == int(dest.name)
        and plan["folder"] == assistant_targets._identity(root)
        and assistant_targets.matches_directory(root, _read(dest / "selected.json")["path"])
        and assistant_targets.receipt(dest / "instance") == dest / "selected.json",
        "history_changed",
    )
    return plan


def _last(root):
    """功能名：定位上次已回退的完整副本。适用条件：旧版原库目前未停写。
    子功能：排除未启用就中断的预备批次，防止漏掉新资料。不适用条件：替用户选择新版或旧版。
    """
    for dest in _cycles(root):
        plan = _receipt(root, dest)
        returned = dest / "return"
        quick_upgrade._local(returned / "complete")
        if os.path.lexists(returned / "finished.json"):
            check_directory(returned / "complete")
            finished = _read(returned / "finished.json")
            check(
                finished["plan"] == digest(plan)
                and _read(dest / "instance" / STOP) == _read(returned / "result.json"),
                "integrity",
            )
            return dest
        check(
            _read(dest / "instance" / STOP)
            == dict(phase="activating", plan=digest(plan)),
            "history_changed",
        )
    return None


def _marker(plan):
    """功能名：生成旧版停写凭据。适用条件：备份和候选已核对。
    子功能：绑定批次和预览。不适用条件：冻结不属于这个人的目录。
    """
    return dict(kind=KIND, number=plan["number"], plan=digest(plan))


def status(root):
    """功能名：恢复入口。适用条件：打开旧版路径或已选择旧版派生的新实例。
    子功能：只跟随同一目录的已核验回执。不适用条件：将其他来源的停写冒充本轮升级。
    """
    if not os.path.lexists(root / STOP):
        return None
    quick_upgrade._local(root)
    stop = _read(root / STOP)
    if stop.get("kind") != KIND:
        return None
    check(type(stop.get("number")) is int and stop["number"] > 0, "integrity")
    dest = _base(root) / str(stop["number"])
    plan = _receipt(root, dest)
    check(stop == _marker(plan), "history_changed")
    active = dest / "instance"
    phase = "active"
    if os.path.lexists(active / STOP):
        frozen = _read(active / STOP)
        phase = frozen["phase"]
        check(
            phase in ("activating", "returning") and frozen["plan"] == stop["plan"],
            "integrity",
        )
    else:
        check(
            not os.path.lexists(dest / "return")
            and _read(dest / "connected.json")["plan"] == stop["plan"],
            "integrity",
        )
    return phase, dest


def origin(active):
    """功能名：反查新版副本的旧版位置。适用条件：手动点选已启用的新版副本。
    子功能：交叉核验两个方向的记录。不适用条件：使用未校验的路径自动打开资料。
    """
    if not os.path.lexists(active / "activated.json") or active.name != "instance":
        return None
    quick_upgrade._local(active)
    dest = active.resolve(strict=True).parent
    meta = _read(dest / "upgrade.json")
    if meta.get("kind") != KIND:
        return None
    root = Path(_read(dest / "selected.json")["path"])
    check(
        _base(root) == dest.parent and status(root) == ("active", dest),
        "history_changed",
    )
    return root


def _preview(root, previous):
    """功能名：建立待确认清单。适用条件：原版与上次保留版均在锁内。
    子功能：分别展示两份资料的变化、权限、待审和接入。不适用条件：自动丢弃或合并分支。
    """
    check_layout(root)
    old = data.snapshot(root, legacy=True)
    info = dict(
        old=old,
        latest=None,
        number=1,
        previous=None,
        old_changed=False,
        new_changed=False,
        after_return=False,
        links=links.inspect_links(root),
        folder=assistant_targets._identity(root),
    )
    cycles = _cycles(root)
    if cycles:
        info["number"] = int(cycles[0].name) + 1
    if previous:
        complete = previous / "return/complete"
        check_layout(complete)
        latest = data.snapshot(complete, legacy=False)
        plan = _receipt(root, previous)
        check(
            old["owner"] == latest["owner"] == plan["old"]["owner"], "history_changed"
        )
        info.update(
            latest=latest,
            previous=previous.name,
            old_changed=old["stamp"] != plan["old"]["stamp"],
            new_changed=latest["stamp"] != plan["initial"],
            after_return=latest["stamp"]
            != _read(previous / "return/result.json")["snapshot"],
        )
    return info


def _lock_sources(stack, root):
    """功能名：锁住两边可写的源。适用条件：迁入或再次升级前。
    子功能：按统一顺序取锁，避免预览和提交之间漏掉写入。不适用条件：强制终止旧进程。
    """
    _base(root)
    stack.enter_context(ExclusiveFileLock(root / "journal.lock"))
    check_layout(root)
    old = _last(root)
    if old:
        stack.enter_context(ExclusiveFileLock(old / "return/complete/journal.lock"))
    return old


def preview(root: Path):
    """功能名：核对升级前的资料。适用条件：本机旧实例已停止写入。
    子功能：仅读取快照和助手接入摘要。不适用条件：启动、迁入或改变原库。
    """
    with ExitStack() as stack:
        previous = _lock_sources(stack, root)
        return _preview(root, previous)


def retained(root: Path, reviewed: dict):
    """功能名：单独查看保留的完整副本。适用条件：旧版已恢复并完成本轮预览。
    子功能：按已核对过的批次重查两份资料。不适用条件：变更默认入口或回填旧版。
    """
    with ExitStack() as stack:
        previous = _lock_sources(stack, root)
        check(previous and _preview(root, previous) == reviewed, "history_changed")
        return previous / "return/complete"


def _release(path, expected):
    """功能名：恢复写入。适用条件：已有原始停写凭据且两份数据均已核对。
    子功能：二次确认并持久化目录。不适用条件：清除其他停写文件。
    """
    check_local_file(path)
    check(_read(path) == expected, "history_changed")
    path.unlink()
    fsync_dir(path.parent)


def activate(root: Path, reviewed: dict, *, source: str):
    """功能名：按持有人决定启用副本。适用条件：已核对迁入位置、授权模式和接入。
    子功能：先核对两份源，保留旧版备份，停写旧版后再释放新版。不适用条件：静默合并或覆盖任一份历史。
    """
    with ExitStack() as stack:
        previous = _lock_sources(stack, root)
        check(
            source == "old" or source == "complete" and previous is not None,
            "selection",
        )
        check(_preview(root, previous) == reviewed, "history_changed")
        base = _base(root)
        base.mkdir(mode=0o700, exist_ok=True)
        dest = base / str(reviewed["number"])
        old = reviewed["old"]
        with TemporaryDirectory(dir=base) as tmp:
            stage = Path(tmp) / "stage"
            stage.mkdir(mode=0o700)
            check(
                data.copy(root, stage / "original") == old["stamp"], "history_changed"
            )
            target = stage / "instance"
            src = (
                stage / "original" if source == "old" else previous / "return/complete"
            )
            chosen = old if source == "old" else reviewed["latest"]
            initial = data.prepare(src, target, chosen, legacy=source == "old")
            plan = dict(
                reviewed,
                source=source,
                kind=KIND,
                origin=transition._origin(root),
                initial=initial,
            )
            _write(stage / "upgrade.json", plan)
            _write(stage / "selected.json", dict(path=str(root), targets={}))
            _write(
                target / "activated.json",
                dict(plan=digest(plan), base=chosen["head"], owner=chosen["owner"]),
            )
            _write(target / STOP, dict(phase="activating", plan=digest(plan)))
            check(
                links.inspect_links(root) == reviewed["links"]
                and data.stamp(root) == old["stamp"],
                "history_changed",
            )
            if previous:
                check(
                    data.stamp(previous / "return/complete")
                    == reviewed["latest"]["stamp"],
                    "history_changed",
                )
            transition._publish(stage, dest)
            fsync_dir(base)
            check_layout(root)
            _write(root / STOP, _marker(plan))
    return resume(root)


def _verify(root, dest):
    """功能名：重核停写的旧版和独立备份。适用条件：启动最后一步或确认回退。
    子功能：任何变更都终止切换。不适用条件：从损坏的备份猜测恢复。
    """
    plan = _receipt(root, dest)
    check(
        _read(root / STOP) == _marker(plan)
        and data.stamp(root) == plan["old"]["stamp"],
        "history_changed",
    )
    check(data.stamp(dest / "original") == plan["old"]["stamp"], "backup_changed")
    return plan


def _locked(stack, root):
    """功能名：锁住一次切换。适用条件：旧库已冻结且回执齐备。
    子功能：锁后重查状态与连接登记。不适用条件：在其他人写入时绕过检查。
    """
    state = status(root)
    check(state is not None, "selection")
    phase, dest = state
    for name in (
        dest / "upgrade.lock",
        root / "journal.lock",
        dest / "instance/journal.lock",
    ):
        stack.enter_context(ExclusiveFileLock(name))
    check(state == status(root), "history_changed")
    return phase, dest, _verify(root, dest)


def resume(root: Path):
    """功能名：恢复最后一步接入。适用条件：升级原件、源备份和候选副本仍一致。
    子功能：切换已核验连接并只启用一个新版实例。不适用条件：未确认的迁移。
    """
    with ExitStack() as stack:
        phase, dest, plan = _locked(stack, root)
        active = dest / "instance"
        if phase == "active":
            return active, _read(dest / "connected.json")["report"]
        check(
            phase == "activating" and data.stamp(active) == plan["initial"],
            "history_changed",
        )
        report = links.move(root, active, plan["links"])
        _write(dest / "connected.json", dict(plan=digest(plan), report=report))
        _verify(root, dest)
        from .persona_registry import handoff
        retained = (dest.parent / plan["previous"] / "return/complete"
                    if plan.get("previous") else None)
        handoff(root, active, previous=retained)
        _release(active / STOP, dict(phase="activating", plan=digest(plan)))
        return active, report


def _return_review(dest, plan):
    """功能名：核对两份资料的去向。适用条件：当前新版已锁定。
    子功能：列出旧版原样恢复、只在新版保留的待办和工作身份。不适用条件：承诺旧版能使用新格式。
    """
    active = dest / "instance"
    latest = data.snapshot(active, legacy=False)
    check(latest["owner"] == plan["old"]["owner"], "history_changed")
    connected = _read(dest / "connected.json")
    check(connected["plan"] == digest(plan), "history_changed")
    return dict(
        plan=digest(plan),
        latest=latest,
        old=plan["old"],
        changed=latest["stamp"] != plan["initial"],
        registry=digest(_read(dest / "selected.json")),
        links=links.inspect_links(active)["stamp"],
        complete=str(dest / "return/complete"),
    )


def rollback_preview(root: Path):
    """功能名：预览退回 1.0.10。适用条件：已启用且旧原件仍停写。
    子功能：核对待批、配置与保留位置。不适用条件：预览即开始断开。
    """
    with ExitStack() as stack:
        phase, dest, plan = _locked(stack, root)
        check(phase == "active", "selection")
        return _return_review(dest, plan)


def rollback(root: Path, reviewed: dict):
    """功能名：停写已确认的新版。适用条件：原件、权限、助手和内容与预览一致。
    子功能：记录可恢复的返回点，保存完整副本后才准许旧版继续。不适用条件：静默降级、丢弃待批。
    """
    with ExitStack() as stack:
        phase, dest, plan = _locked(stack, root)
        check(
            phase == "active" and reviewed == _return_review(dest, plan),
            "history_changed",
        )
        _write(
            dest / "instance" / STOP,
            dict(
                phase="returning",
                plan=digest(plan),
                snapshot=reviewed["latest"]["stamp"],
            ),
        )
    return finish(root)


def finish(root: Path, *, confirmed_missing=()):
    """功能名：完成或续接退回。适用条件：已批准退回，旧原件和新实例均处于停写。
    子功能：独立保存完整新版、验证还原连接、复核旧版再解除停写。不适用条件：把新版变更灌入旧格式。
    """
    with ExitStack() as stack:
        phase, dest, plan = _locked(stack, root)
        check(phase == "returning", "selection")
        active, returned = dest / "instance", dest / "return"
        token = _read(active / STOP)
        check(token["snapshot"] == data.stamp(active), "history_changed")
        quick_upgrade._local(returned / "complete")
        if not os.path.lexists(returned):
            with TemporaryDirectory(dir=dest) as tmp:
                stage = Path(tmp) / "stage"
                stage.mkdir(mode=0o700)
                complete = stage / "complete"
                check(
                    data.copy(active, complete) == token["snapshot"], "history_changed"
                )
                check(
                    data.describe(complete, legacy=False)["owner"]
                    == plan["old"]["owner"],
                    "history_changed",
                )
                _write(stage / "result.json", token)
                transition._publish(stage, returned)
                fsync_dir(dest)
        complete = returned / "complete"
        check_directory(complete)
        stack.enter_context(ExclusiveFileLock(complete / "journal.lock"))
        check(
            token == _read(returned / "result.json")
            and data.stamp(complete) == token["snapshot"],
            "backup_changed",
        )
        report = links.move(root, active, plan["links"], undo=True)
        checked = quick_upgrade.detach(dest, confirmed_missing=confirmed_missing)
        _verify(root, dest)
        check(
            data.stamp(active) == data.stamp(complete) == token["snapshot"],
            "history_changed",
        )
        _write(
            returned / "finished.json",
            dict(plan=digest(plan), report=report, checked=checked),
        )
        from .persona_registry import handoff
        handoff(active, complete)
        _release(root / STOP, _marker(plan))
        return complete, report, checked
