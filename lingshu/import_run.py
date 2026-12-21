"""独立范围的原子写入。只从重新核验的批次生成，回退保留原始提交。"""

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
        check(len(reverted.dump().encode()) + 128 <= MAX_BYTES, "capacity")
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


def _open(path):
    """功能名：只接续本次意图的专用库。适用条件：持锁且存在核准意图。
    子功能：拒绝陌生文件，允许空账创建中断后的锁残留。不适用条件：接管已有工作库。
    """
    if not path.exists():
        path.mkdir(mode=0o700)
    frozen.local(path, True)
    entries = {p.name for p in path.iterdir()}
    if "journal.json" in entries:
        return local_store(path)
    check(entries <= {"journal.lock"}, "occupied")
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
        check(row.ticket == expected and row.state != "rolled_back", "ticket")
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
        if path.exists():
            frozen.local(path, True)
        if (path / "journal.json").exists():
            store = local_store(path)
            log = store.read()
            if log.commits:
                changes = _undo(receipts.imported(row, log))
                if log.head == row.head:
                    check(row.state != "rolled_back", "stale")
                    engine = Engine(store, store.scope, builtins())
                    answer = engine.submit(
                        changes,
                        expected=row.head,
                        token=token,
                        known=datetime.now(timezone.utc),
                    )
                    count = 0 if answer.duplicate else row.count
                fresh = local_store(path).read()
                receipts.imported(row, fresh)
                check(
                    len(fresh.commits) == 2
                    and fresh.commits[-1].token == token
                    and fresh.commits[-1].changes == changes,
                    "later_writes",
                )
                result["head"] = fresh.head
        if "head" not in result:
            check(row.state != "ready", "missing_batch")
            result["status"] = "CANCELLED"
        if row.state != "rolled_back":
            receipts.save(home, replace(row, state="rolled_back"))
        return dict(result, written=count)
