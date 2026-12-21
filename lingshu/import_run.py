"""独立范围的原子写入。只从重新核验的批次生成，回退保留原始提交。"""

import re
from collections import Counter
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path

from .adapters import frozen, import_receipt as receipts
from .adapters.issued_access import load_policy
from .adapters.journal import LOCAL_SCOPE, MAX_BYTES, FileStore, local_store
from .kernel import Change, Engine
from .kernel.ledger import Ledger
from .kernel.model import check
from .plugins.search import builtins


def _undo(ids):
    """功能名：构造整批撤回。适用条件：首笔回执吻合。
    子功能：稳定排序并逐号撤回。不适用条件：删除文件或撤回后续新写入。
    """
    return tuple(Change("withdraw", target=i) for i in sorted(ids))


@dataclass(frozen=True, repr=False)
class Batch:
    """一次预演锁定的命令。正文只保留在可信进程内。"""

    home: Path
    scope: str
    plan: str
    stamp: str
    changes: tuple[Change, ...]

    @property
    def ticket(self):
        """功能名：重算预演标记。适用条件：批次已完整核对。
        子功能：绑定目标、授权和内容。不适用条件：凭标记批准来源。
        """
        return receipts.ticket(self.plan, self.scope, self.stamp, len(self.changes))

    def predict(self, known):
        """功能名：预演提交与回退。适用条件：独占空库。
        子功能：检查批量、时间、引用与撤回后的空间余量。不适用条件：预估全量库性能。
        """
        blank = Ledger(LOCAL_SCOPE)
        log, receipt = blank.append(
            self.changes, expected=blank.head, token="load-" + self.ticket, known=known
        )
        reverted, _ = log.append(
            _undo(c.note.id for c in self.changes),
            expected=log.head,
            token="undo-" + self.ticket,
            known=known,
        )
        size = len(log.dump().encode())
        check(size <= MAX_BYTES, "journal_capacity")
        check(len(reverted.dump().encode()) + 128 <= MAX_BYTES, "rollback_capacity")
        row = receipts.Record(
            self.plan,
            self.scope,
            self.stamp,
            len(self.changes),
            known,
            receipt.digest,
            "pending",
        )
        return row, size


def _check_uncommitted(path):
    """功能名：核对空账本初始化中断的现场。适用条件：回执已固定且目标尚无账本。
    子功能：核验锁、同目录临时文件名和完整空账字节，保留现场，以新文件重新初始化。
    不适用条件：读取半份正文、提升临时账本、删除现场或接管陌生目录。
    """
    blank = Ledger(LOCAL_SCOPE).dump().encode("utf-8")
    count = 0
    locked = False
    for item in path.iterdir():
        frozen.local(item)
        if item.name == "journal.lock":
            locked = True
            continue
        count += 1
        check(
            count <= 16
            and re.fullmatch(r"journal\.json\.[a-z0-9_]{8}\.tmp", item.name),
            "occupied",
        )
        with item.open("rb") as stream:
            check(stream.read(len(blank) + 1) == blank, "occupied")
    check(not count or locked, "occupied")
    return count


def _open(path):
    """功能名：只接续本次意图的专用库。适用条件：持锁且存在核准意图。
    子功能：拒绝陌生文件，核实空账创建中断后的现场。不适用条件：接管已有工作库。
    """
    if not path.exists():
        path.mkdir(mode=0o700)
    frozen.local(path, True)
    if (path / "journal.json").exists():
        return local_store(path)
    _check_uncommitted(path)
    return FileStore(path, LOCAL_SCOPE, create=True)


def _write(batch, row, path):
    """功能名：提交到全新范围账本。适用条件：绑定版本与意图一致。
    子功能：用同一时间和令牌恢复，复读落盘账本。不适用条件：替换已有工作记录。
    """
    store = _open(path)
    log = store.read()
    if log.commits:
        receipts.imported(row, log)
        check(log.head == row.head, "later_writes")
        return 0
    engine = Engine(store, store.scope, builtins())
    answer = engine.submit(
        batch.changes, expected=log.head, token="load-" + batch.ticket, known=row.known
    )
    check(answer.digest == row.head, "commit")
    return 0 if answer.duplicate else row.count


def _verify(row, path):
    """功能名：重开账本验收。适用条件：回执与原件刚刚重新计算。
    子功能：核对首批及末端、拒绝用首批验收覆盖后续写入。不适用条件：证明来源真伪。
    """
    log = local_store(frozen.local(path, True)).read()
    receipts.imported(row, log)
    check(log.head == row.head, "later_writes")


def transfer(batch, mode, expected):
    """功能名：执行或复验一项预演。适用条件：重新核对的同一授权与全部原件。
    子功能：锁内重读权限，先持久化意图，提交后复验原件再开放查证。
    不适用条件：用新请求继续旧批次、将旧授权视为永久许可。
    """
    check(mode in ("apply", "resume", "verify") and batch.ticket == expected, "ticket")
    home = frozen.local(batch.home, True)
    with receipts.lock(home):
        check(load_policy(home, require_issued=True).stamp == batch.stamp, "access")
        path = home / ("scope-" + batch.scope)
        row = receipts.read(home, batch.scope)
        if row is None:
            check(
                mode == "apply" and not path.exists() and not path.is_symlink(),
                "occupied",
            )
            row, _ = batch.predict(datetime.now(timezone.utc))
            receipts.save(home, row)
        check(row.ticket == expected and row.state in ("pending", "ready"), "ticket")
        predicted, _ = batch.predict(row.known)
        check(predicted == replace(row, state="pending"), "receipt")
        written = 0
        if row.state == "pending":
            check(mode != "verify", "pending")
            written = _write(batch, row, path)
        _verify(row, path)
        check(load_policy(home, require_issued=True).stamp == batch.stamp, "access")
        if row.state == "pending":
            receipts.save(home, replace(row, state="ready"))
        return dict(
            status="VERIFIED",
            written=written,
            count=row.count,
            head=row.head,
            ticket=expected,
            scope=row.scope,
            activation="BLOCK",
        )


def _snapshot(path):
    """功能名：读取已存在的迁入现场。适用条件：持有人锁内核对。
    子功能：辨别未建库、空账和已提交，已建库必须有锁并重放完整账本。
    不适用条件：替丢失的库或锁创建新文件。
    """
    if not path.exists():
        check(not path.is_symlink(), "path")
        return None
    frozen.local(path, True)
    if not (path / "journal.json").exists():
        _check_uncommitted(path)
        return None
    frozen.local(path / "journal.lock")
    return local_store(path).read()


def _undone(log, ids, ticket):
    """功能名：核对首批撤回。适用条件：首笔已经复验。
    子功能：只认紧随首批、令牌与整组撤回动作都一致的提交。不适用条件：凭同名令牌豁免后续操作。
    """
    return (
        len(log.commits) >= 2
        and log.commits[1].token == "undo-" + ticket
        and log.commits[1].changes == _undo(ids)
    )


def _observe(home, scope, expected):
    """功能名：核验受管范围现场。适用条件：本机持有人有原预演令牌。
    子功能：在同一次读取中核对回执、首笔、撤回和后续提交，保留不可变账本供内部分页。
    不适用条件：将内部账本传出、认可来源或允许切换。
    """
    home = frozen.local(home, True)
    with receipts.lock(home):
        row = receipts.read(home, scope)
        check(row and row.ticket == expected, "ticket")
        log = _snapshot(home / ("scope-" + scope))
        later = ()
        undone = False
        committed = bool(log and log.commits)
        if not committed:
            check(row.state in ("pending", "cancelled"), "missing_batch")
            phase = "cancelled" if row.state == "cancelled" else "pending_write"
        else:
            ids = receipts.imported(row, log)
            check(row.state != "cancelled", "stale")
            undone = _undone(log, ids, expected)
            check(row.state != "rolled_back" or undone, "stale")
            later = log.commits[2 if undone else 1 :]
            if later:
                phase = "later_writes"
            elif undone:
                phase = (
                    "rolled_back"
                    if row.state == "rolled_back"
                    else "pending_rollback_receipt"
                )
            else:
                phase = "pending_import_receipt" if row.state == "pending" else "ready"
        summary = dict(
            status="OBSERVED",
            phase=phase,
            receipt=row.state,
            head=log.head if log else None,
            imported=row.count if committed else 0,
            undo_recorded=undone,
            later_commits=len(later),
            later_actions=Counter(c.op for entry in later for c in entry.changes),
            written=0,
            activation="BLOCK",
        )
        return summary, log


def status(home, scope, expected):
    """功能名：汇总迁移进度和后续写入。适用条件：持有人有原预演令牌和受管范围。
    子功能：重放首笔、辨别中断及撤回，按操作单列新增提交，只返回计数和摘要。
    不适用条件：授予读权、替代来源复验、自动合并写入或允许切换。
    """
    return _observe(home, scope, expected)[0]


def handoff(home, scope, expected, head, *, start=1, limit=64):
    """功能名：按提交逐笔交接。适用条件：已看到后续写入且持有当时的账本末端。
    子功能：复核同一末端，跳过首笔和已核整批撤回，分页列出连续版本、摘要和动作数。
    不适用条件：输出令牌或原件，自动回写、放行切换或证明账户仍有读权。
    """
    check(
        type(start) is int and start >= 1 and type(limit) is int and 1 <= limit <= 128,
        "range",
    )
    check(type(head) is str and receipts.HEX.fullmatch(head), "head")
    summary, log = _observe(home, scope, expected)
    check(summary["phase"] == "later_writes" and summary["head"] == head, "snapshot")
    count = summary["later_commits"]
    check(start <= count, "range")
    offset = len(log.commits) - count
    stop = min(start + limit - 1, count)
    entries = []
    for index in range(offset + start - 1, offset + stop):
        commit = log.commits[index]
        entries.append(
            dict(
                revision=index + 1,
                previous=log.commits[index - 1].digest,
                head=commit.digest,
                actions=Counter(change.op for change in commit.changes),
            )
        )
    return dict(
        summary,
        status="HANDOFF",
        base=log.commits[offset - 1].digest,
        entries=entries,
        start=start,
        next_start=stop + 1 if stop < count else None,
    )


def rollback(home, scope, expected):
    """功能名：撤回一笔独立导入。适用条件：持有旧回执的本机管理员。
    子功能：无需再次打开旧源，核对首笔后追加撤回，允许撤权后结清和中断续办。
    不适用条件：自动覆盖后续提交、物理擦除或替宿主停写。
    """
    home = frozen.local(home, True)
    with receipts.lock(home):
        row = receipts.read(home, scope)
        check(row and row.ticket == expected, "ticket")
        path = home / ("scope-" + scope)
        token = "undo-" + expected
        count = 0
        result = dict(
            written=0,
            ticket=expected,
            scope=scope,
            activation="BLOCK",
            status="ROLLED_BACK",
        )
        log = _snapshot(path)
        if log and log.commits:
            ids = receipts.imported(row, log)
            check(row.state != "cancelled", "stale")
            if log.head == row.head:
                check(row.state != "rolled_back", "stale")
                store = local_store(path)
                engine = Engine(store, store.scope, builtins())
                answer = engine.submit(
                    _undo(ids),
                    expected=row.head,
                    token=token,
                    known=datetime.now(timezone.utc),
                )
                count = 0 if answer.duplicate else row.count
            fresh = _snapshot(path)
            check(fresh is not None, "missing_batch")
            receipts.imported(row, fresh)
            check(
                len(fresh.commits) == 2 and _undone(fresh, ids, expected),
                "later_writes",
            )
            result["head"] = fresh.head
            final = "rolled_back"
        else:
            # 旧版 rolled_back 也曾表示提交前取消。缺少撤回记录时不能推断发生过哪一种。
            check(row.state in ("pending", "cancelled"), "missing_batch")
            result["status"] = "CANCELLED"
            final = "cancelled"
        if row.state != final:
            receipts.save(home, replace(row, state=final))
        return dict(result, written=count)
