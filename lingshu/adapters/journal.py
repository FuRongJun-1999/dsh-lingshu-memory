"""Text and in-memory ports for a single host-authorized, local owner."""

from __future__ import annotations

from hashlib import sha256
import os
import threading
import warnings
from pathlib import Path

from . import journal_documents, journal_text
from .durability import (
    ExclusiveFileLock,
    atomic_write_text,
    check_directory,
    check_local_file,
)

from ..kernel.ledger import Ledger
from ..kernel.model import Rejected, Scope, check
from ..kernel.turn_reads import ReadBudget


class MemoryStore:
    def __init__(self, scope):
        """功能名：建立临时账本。适用条件：上层已绑定单一范围。
        子功能：检查范围，建立空账和实例锁。不适用条件：不跨进程持久保存。
        """
        check(type(scope) is Scope, "scope")
        self.scope = scope
        self._log = Ledger(scope)
        self._lock = threading.RLock()

    def read(self):
        """功能名：取得当前内存版本。适用条件：需要一个完整读快照。
        子功能：持锁取出不可变账本。不适用条件：不保证离锁后的版本仍为最新。
        """
        with self._lock:
            return self._log

    def read_bounded(self, budget: ReadBudget) -> Ledger:
        """功能名：取内存端口的不可变版本。
        适用条件：即时查询规定了输入额度。
        子功能：常量时间返回账本，变更数由投影前置检查限制。
        不适用条件：无文件读取，不收取磁盘字节费用。
        """
        return self.read()

    def revision_hint(self) -> str:
        """功能名：读取内存账本末端提示。
        适用条件：会话准备判断能否跳过无关消息。
        子功能：在锁内读取摘要，变更后令旧话题索引失效。
        不适用条件：不代替交付前的正式版本复查。
        """
        with self._lock:
            return self._log.head

    def write(self, changes, *, expected, token, known):
        """功能名：在内存中提交一批变动。适用条件：具备预期版本、令牌和获知时间。
        子功能：持锁委托账本追加，成功后更换版本并返回回执。不适用条件：不写入磁盘。
        """
        with self._lock:
            self._log, receipt = self._log.append(
                changes, expected=expected, token=token, known=known
            )
            return receipt


MAX_BYTES = 32 * 1024 * 1024


def workspace_notice(directory: Path) -> str:
    """功能名：提示明文资料库的共享风险。
    适用条件：新建或打开本机文件库，目录已经通过类型检查。
    子功能：检查实际目录与已有明文文件的所有者、组及其他权限，Windows 说明明文与共享风险。
    不适用条件：不替用户改权限，不推断父目录、备份、同步或完整访问控制列表。
    """
    if os.name != "posix":
        return "记忆以明文保存在本机。能访问这个文件夹、共享或云同步副本的人也能看到内容。"
    try:
        for path in (
            directory,
            directory / "journal.json",
            directory / journal_documents.FILE,
            directory / "originals",
            directory / "search-activity.json",
        ):
            try:
                info = path.lstat()
            except FileNotFoundError:
                if path == directory:
                    raise
                continue
            if info.st_uid != os.geteuid() or info.st_mode & 0o077:
                return "明文资料库的目录或文件所有者不同，或组及其他账户有权限。请核对权限和同步范围，建议使用个人专用目录。"
    except OSError:
        return "无法核对明文资料库权限。请先检查目录、文件和同步范围。"
    return ""


def _marker(path, budget, limit):
    """功能名：读取当前清单。
    适用条件：工作台检查文件类型与限额，或查询期间重验发布点。
    子功能：每次重读全部清单字节，按需扣减额度。
    不适用条件：凭清单相同证明任意原件仍然完整。
    """
    check_layout(path.parent)
    check_local_file(path)
    check(path.is_file(), "missing_journal")
    with path.open("rb") as f:
        size = os.fstat(f.fileno()).st_size
        check(size <= limit, "journal_limit")
        if budget is not None:
            budget.reserve(size)
        blob = f.read(size)
        check(len(blob) == size == os.fstat(f.fileno()).st_size, "integrity")
    check(len(blob) <= limit, "journal_limit")
    return blob


def _decode(
    path,
    scope,
    cached=None,
    *,
    budget: ReadBudget | None = None,
    limit=None,
    mode="full",
):
    """功能名：读取并核对本机账本文件。
    适用条件：给定当前范围、文件位置及可选的上次原始字节。
    子功能：区分预读、打开目录、内置查找与完整读取。检索列不能复用时退回原件，有输入预算时始终按原件计量。
    不适用条件：不凭文件长度或修改时间跳过核验，不能自动修复损坏数据。
    """
    limit = MAX_BYTES if limit is None else limit
    blob = _marker(path, budget, limit)
    try:
        if mode == "inspect":
            return journal_documents.inspect(blob, scope, limit)
        if mode in ("search", "open") and budget is None and cached is None:
            try:
                return journal_documents.restore(
                    path.parent, blob, scope, None, None, limit, mode=mode
                )
            except journal_text.Missing:
                pass
        return journal_documents.restore(
            path.parent, blob, scope, cached, budget, limit
        )
    except (
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        OverflowError,
        RecursionError,
    ) as exc:
        if isinstance(exc, Rejected) and str(exc) in (
            "scope",
            "input_budget",
            "journal_limit",
            "original_permissions",
            "original_unavailable",
        ):
            raise
        raise Rejected("integrity") from exc


def check_layout(directory):
    """功能名：识别独占目录。
    适用条件：创建、打开与再次读账。
    子功能：拒绝旧标记、旧清单或混合目录。
    不适用条件：不猜测身份或自动迁移。
    """
    check(not os.path.lexists(directory / ".lingshu-restore"), "restore_pending")
    check(not os.path.lexists(directory / "managed.sqlite3"), "managed_workspace")
    check(not os.path.lexists(directory / "v4-frozen.json"), "upgrade_frozen")
    for marker in ("manifest.json", "store.json", "nodes", "locks"):
        try:
            (directory / marker).lstat()
        except FileNotFoundError:
            continue
        raise Rejected("shadow_workspace")


def inspect_head(directory, scope):
    """功能名：预读候选账本的末端版本。
    适用条件：宿主已选定目录和范围，需要在创建锁文件前检查内容。
    子功能：核对清单格式与范围，返回待锁内复查的发布点，避免在加锁前读取全部原件。
    不适用条件：不持锁，不能仅凭这次读数交付资料。
    """
    return _decode(Path(directory) / "journal.json", scope, mode="inspect")


LOCAL_SCOPE = Scope("local", "owner")


def local_store(folder: str | Path, *, create: bool = False) -> FileStore:
    """功能名：按本机单人约定新建或打开工作台账本。
    适用条件：可信宿主已指定本机绝对目录，新建时目录须已存在且为空。
    子功能：核对目录和模式，新建只看首层，打开时先预读再在锁内复查历史。
    不适用条件：不负责宿主身份、会话和共享范围授权，不选择默认路径或练习库。
    """
    check(type(create) is bool and folder, "selection")
    directory = Path(folder)
    check(
        directory.is_absolute() and not directory.anchor.startswith(("//", "\\\\")),
        "selection",
    )
    check_directory(directory)
    if create:
        with os.scandir(directory) as entries:
            check(next(entries, None) is None, "not_empty")
        return FileStore(directory, LOCAL_SCOPE, create=True)
    head = inspect_head(directory, LOCAL_SCOPE)
    return FileStore(directory, LOCAL_SCOPE, checkpoint=head)


class FileStore:
    """Small trusted local directories only. No server authentication or power-loss promise."""

    def __init__(
        self,
        directory,
        scope,
        *,
        create=False,
        checkpoint=None,
        opening_budget: ReadBudget | None = None,
        logical_limit: int | None = None,
        validate_changes=None,
    ):
        """功能名：在既定范围下开启一份工作台文件库。
        适用条件：宿主指定专用目录，明确新建还是打开，可为旧库指定历史锚点，显式设置逻辑上限至多 64 MiB。
        子功能：核对参数、最终目录及明文权限，加锁后按需创建空账本，打开时可预先限制读入规模。
        不适用条件：不覆盖已有资料库，不把锚点当作登录凭证。
        """
        check(
            checkpoint is None
            or type(checkpoint) is str
            and len(checkpoint) == 64
            and not create,
            "checkpoint",
        )
        check(
            logical_limit is None
            or type(logical_limit) is int
            and 0 < logical_limit <= 64 * 1024 * 1024,
            "journal_limit",
        )
        self._limit = logical_limit
        self._validate_changes = validate_changes
        self._routes = None
        self._checkpoint = checkpoint
        check(
            opening_budget is None
            or (type(opening_budget) is ReadBudget and not create),
            "budget",
        )
        check(type(scope) is Scope, "scope")
        self.scope = scope
        root = Path(directory).absolute()
        if create:
            root.mkdir(parents=True, exist_ok=True, mode=0o700)
        check_directory(root)
        check_layout(root)
        self.privacy_notice = workspace_notice(root)
        if self.privacy_notice and os.name == "posix":
            warnings.warn(self.privacy_notice, UserWarning, stacklevel=2)
        self.path = root / "journal.json"
        self.lock = ExclusiveFileLock(root / "journal.lock")
        self._cached = None
        self._opening = None
        with self.lock:
            check_local_file(self.path)
            if create:
                check(
                    not any(
                        os.path.lexists(root / name)
                        for name in (
                            "journal.json",
                            journal_documents.FILE,
                            "originals",
                        )
                    ),
                    "already_initialized",
                )
                self._save(Ledger(scope))
            self._read(budget=opening_budget, mode="full" if create else "open")

    @property
    def _capacity(self):
        """功能名：选定个人库逻辑字节上限。
        适用条件：可信调用方可以为单个打开实例明确设限。
        子功能：未指定时沿用工作台默认值，读写和迁移遵守同一限制。
        不适用条件：扩大宿主的每轮输入额度或让记忆自行调整限额。
        """
        return MAX_BYTES if self._limit is None else self._limit

    def _published(self):
        """功能名：定位当前已完成核验的索引快照。
        适用条件：持锁的内置查询或热层版本核对。
        子功能：首次使用重放并复算提交链，发布点变动时重新完整验证。
        不适用条件：交付原文或断言全库健康，查询还须核对选中的依据。
        """
        if self._opening is not None:
            self._read(mode="search")
        pair = self._cached
        check(pair.log.scope == self.scope, "scope")
        if _marker(self.path, None, self._capacity) != pair.marker:
            self._read()
        return self._cached

    def _search_port(self):
        """功能名：为一次内置检索建立只读端口。
        适用条件：已按项目和持有人打开的独立原件库。
        子功能：按次绑定快照，历史单文件沿用完整读取。
        不适用条件：写入、有界宿主或通用读取。
        """
        from .journal_search import SearchPort

        return SearchPort(self) if self.markdown else None

    def _read(self, *, budget: ReadBudget | None = None, mode="full"):
        """功能名：检查新读入的历史是否延续已知版本。
        适用条件：调用方已持有文件锁，可使用先前摘要或首次启动锚点。
        子功能：分开记录待查目录与已重放账本，复核已知摘要。完整读取须另行查验所有原件。
        不适用条件：发现回退或换支时不能私自接受新的历史。
        """
        if self._opening is not None and mode == "full" and budget is None:
            # 先重放提交链，再由 _warm 逐件核验全部原件，复用分组读取。
            self._published()
        pair = _decode(
            self.path,
            self.scope,
            self._cached,
            budget=budget,
            limit=self._capacity,
            mode=mode,
        )
        if isinstance(pair, journal_text.Directory):
            if self._checkpoint is None or self._checkpoint == pair.head:
                self._opening = pair
                return
            # 宿主给的是历史锚点。只有重放才能判断它是否确在这条历史中。
            pair = _decode(self.path, self.scope, limit=self._capacity, mode="search")
        pin = self.published_head
        check(pin is None or pair.log.includes(pin), "history_changed")
        check(self._opening is None or pair.refs is not None, "history_changed")
        check(
            not self._cached or self._cached.refs is None or pair.refs is not None,
            "history_changed",
        )
        if self._cached is not pair:
            self._routes = None
        self._cached = pair
        self._opening = None
        return pair.log

    @property
    def published_head(self):
        """功能名：返回当前实例所绑定的发布点。
        适用条件：开库或发起有版本约束的后续请求。
        子功能：完整重放前仅给出目录版号，之后使用已重放的版号。
        不适用条件：认证身份、断言原件已核验或判断目录仍为最新。
        """
        if self._opening is not None:
            return self._opening.head
        return self._cached.log.head if self._cached is not None else self._checkpoint

    def opening_directory(self):
        """功能名：给本机工作台准备轻量入口。
        适用条件：首次开库或在同一进程再次打开工作台。
        子功能：锁内确认清单与范围未变，仅给出待查版号和变更数。
        不适用条件：列出记忆、判断可见总数或证明原件完好。
        """
        with self.lock:
            pair = self._opening or self._cached
            if self._opening is None and not pair.refs:
                return None
            published = self._opening or pair.log
            check(published.scope == self.scope, "scope")
            check(
                _marker(self.path, None, self._capacity) == pair.marker,
                "stale_snapshot",
            )
            changes = (
                self._opening.changes
                if self._opening is not None
                else sum(len(batch.changes) for batch in pair.log.commits)
            )
            return published.head, changes

    @property
    def markdown(self):
        """功能名：显示已打开的账本格式。
        适用条件：工作台给持有人提示升级方式。
        子功能：区分只读历史格式和可写独立原件。
        不适用条件：据此授予访问权。
        """
        return self._opening is not None or self._cached.refs is not None

    def migrate(self, mode, expected=None):
        """功能名：预演、升级、复验个人库副本或重建检索列。
        适用条件：可信本机持有人已停止写入并整目录备份。
        子功能：以旧格式完整字节签收，发布前逐字读回重放，发布后重新读盘。重建只更新已核对的检索列。
        不适用条件：从工作台指定别的读者、把授权库当个人目录，或覆盖不一致的备份。
        """
        check(
            mode in ("plan", "apply", "verify", "index")
            and (mode == "plan") == (expected is None),
            "mode",
        )
        with self.lock:
            log = self._read()
            data = log.dump()
            ticket = sha256(data.encode("utf8")).hexdigest()
            check(mode == "plan" or expected == ticket, "stale_snapshot")
            documents = sum(
                (change.note is not None) + (change.utterance is not None)
                for batch in log.commits
                for change in batch.changes
            )
            written = 0
            if mode == "apply" and not self.markdown:
                root = self.path.parent
                staged = journal_documents.stage(root, log, data)
                check(len(staged.marker) <= self._capacity, "journal_limit")
                restored = journal_documents.restore(
                    root, staged.marker, self.scope, None, None, self._capacity
                )
                check(restored.log.dump() == data, "mismatch")
                check(
                    _decode(self.path, self.scope, limit=self._capacity).marker
                    == self._cached.marker,
                    "stale_snapshot",
                )
                atomic_write_text(
                    self.path, staged.marker.decode("utf8"), durable=False
                )
                published = _decode(self.path, self.scope, limit=self._capacity)
                check(
                    published.marker == staged.marker and published.log.dump() == data,
                    "mismatch",
                )
                self._routes = None
                self._cached = published
                written = documents
            if mode != "plan":
                check(self.markdown, "incomplete")
            if mode == "index":
                journal_documents.rebuild(self.path.parent, self._cached, data)
            return dict(
                status={"plan": "PLANNED", "index": "INDEXED"}.get(mode, "MATCHED"),
                markdown=self.markdown,
                ticket=ticket,
                head=log.head,
                written=written,
                batches=len(log.commits),
                documents=documents,
            )

    def _save(self, log):
        """功能名：替换本机账本文件。
        适用条件：已持锁且新版本通过账本检查。
        子功能：复查布局、字节上限和文件类型，替换成功后才更新缓存。
        不适用条件：此处未开启掉电持久化，不用于远程共享卷。
        """
        check_layout(self.path.parent)
        data = log.dump()
        raw = data.encode("utf-8")
        check(len(raw) <= self._capacity, "journal_limit")
        check_local_file(self.path)
        staged = journal_documents.stage(self.path.parent, log, data, self._cached)
        check(len(staged.marker) <= self._capacity, "journal_limit")
        atomic_write_text(self.path, staged.marker.decode("utf8"), durable=False)
        self._routes = None
        self._cached = staged

    def read(self):
        """功能名：在锁内获取当前不可变账本。
        适用条件：调用者需要这一次读取时的文件状态。
        子功能：持锁读取并校验，离开锁后返回已核对版本。
        不适用条件：锁不延伸到后续模型回答，跨轮要重新读取。
        """
        with self.lock:
            return self._read()

    def read_bounded(self, budget: ReadBudget) -> Ledger:
        """功能名：在共用额度内读取完整文件。
        适用条件：文件库已打开，给定本轮剩余额度。
        子功能：沿用同一把锁、完整内容比对和历史延续检查。
        不适用条件：不允许读取文件前缀后宣称没有结果。
        """
        with self.lock:
            return self._read(budget=budget)

    @property
    def cached_bytes(self) -> int:
        """功能名：计量发布清单声明的原件和批次大小。
        适用条件：本机账本已打开。
        子功能：为连接的留存策略提供清单、批次和原件的总字节数。
        不适用条件：估算进程内存、统计检索列或断言已读取所有原件。
        """
        cached = self._opening or self._cached
        return cached.size if cached is not None else 0

    def revision_hint(self) -> tuple[int, ...]:
        """功能名：为无关消息提供低成本文件变化提示。
        适用条件：工作台按原子替换约定写入，索引只用于排除无触发词的消息。
        子功能：侦测文件替换、长度和时间变化，提示下一轮应重建索引。
        不适用条件：元数据不能证明内容未变，绝不作为取出或交付正文的凭据。
        """
        info = self.path.lstat()
        return (
            info.st_dev,
            info.st_ino,
            info.st_size,
            info.st_mtime_ns,
            info.st_ctime_ns,
        )

    def write(self, changes, *, expected, token, known):
        """功能名：提交文件库变动并返回回执。
        适用条件：调用方持有对应范围的写入资格和预期版本。
        子功能：加锁重读，委托账本核对令牌和历史，只有新提交才替换文件。
        不适用条件：不接受冲突令牌，不代替宿主鉴别写入人。
        """
        with self.lock:
            previous = self._read()
            check(self.markdown, "markdown_upgrade_required")
            log, receipt = previous.append(
                changes, expected=expected, token=token, known=known
            )
            if not receipt.duplicate:
                if self._validate_changes and any(change.target for change in changes):
                    self._validate_changes(self, previous, changes)
                self._save(log)
            return receipt
