"""Text and in-memory ports for a single host-authorized, local owner."""

from __future__ import annotations

import threading
from pathlib import Path

from shadow_runtime.durability import (
    ExclusiveFileLock,
    atomic_write_text,
    check_directory,
    check_local_file,
)

from ..kernel.ledger import Ledger
from ..kernel.model import Rejected, Scope, check


class MemoryStore:
    def __init__(self, scope):
        check(type(scope) is Scope, "scope")
        self.scope = scope
        self._log = Ledger(scope)
        self._lock = threading.RLock()

    def read(self):
        with self._lock:
            return self._log

    def write(self, changes, *, expected, token, known):
        with self._lock:
            self._log, receipt = self._log.append(
                changes, expected=expected, token=token, known=known
            )
            return receipt


MAX_BYTES = 32 * 1024 * 1024


def _decode(path, scope, cached=None):
    """功能名：读取并核对本机账本文件。
    适用条件：给定当前范围、文件位置及可选的上次原始字节。
    子功能：核对文件、限制长度，全文相同才复用旧结果，否则解码并重放历史。
    不适用条件：不凭文件长度或修改时间跳过核验，不能自动修复损坏数据。
    """
    check_local_file(path)
    check(path.is_file(), "missing_journal")
    with path.open("rb") as f:
        blob = f.read(MAX_BYTES + 1)
    check(len(blob) <= MAX_BYTES, "journal_limit")
    if cached is not None and blob == cached[0]:
        return cached
    try:
        log = Ledger.load(blob.decode("utf8"), scope)
    except (ValueError, TypeError, OverflowError, RecursionError) as exc:
        if isinstance(exc, Rejected) and str(exc) == "scope":
            raise
        raise Rejected("integrity") from exc
    return blob, log


def inspect_head(directory, scope):
    """Validate without creating a lock. The real open must check this head again."""
    return _decode(Path(directory) / "journal.json", scope)[1].head


class FileStore:
    """Small trusted local directories only. No server authentication or power-loss promise."""

    def __init__(self, directory, scope, *, create=False, checkpoint=None):
        """功能名：在既定范围下开启一份工作台文件库。
        适用条件：宿主指定专用目录，明确新建还是打开，可为旧库指定历史锚点。
        子功能：核对参数和目录，加锁后按需创建空账本，再读取当前文件。
        不适用条件：不覆盖已有资料库，不把锚点当作登录凭证。
        """
        check(
            checkpoint is None
            or type(checkpoint) is str
            and len(checkpoint) == 64
            and not create,
            "checkpoint",
        )
        self._checkpoint = checkpoint
        check(type(scope) is Scope, "scope")
        self.scope = scope
        root = Path(directory).absolute()
        if create:
            root.mkdir(parents=True, exist_ok=True, mode=0o700)
        check_directory(root)
        self.path = root / "journal.json"
        self.lock = ExclusiveFileLock(root / "journal.lock")
        self._cached = None
        with self.lock:
            check_local_file(self.path)
            if create:
                check(not self.path.exists(), "already_initialized")
                self._save(Ledger(scope))
            self._read()

    def _read(self):
        """功能名：检查新读入的历史是否延续已知版本。
        适用条件：调用方已持有文件锁，可使用先前摘要或首次启动锚点。
        子功能：完整字节相同则复用，否则确认包含已知摘要，再替换进程内缓存。
        不适用条件：发现回退或换支时不能私自接受新的历史。
        """
        pair = _decode(self.path, self.scope, self._cached)
        if pair is self._cached:
            return pair[1]
        blob, log = pair
        pin = self._cached[1].head if self._cached is not None else self._checkpoint
        check(pin is None or log.includes(pin), "history_changed")
        self._cached = (blob, log)
        return log

    def _save(self, log):
        data = log.dump()
        raw = data.encode("utf-8")
        check(len(raw) <= MAX_BYTES, "journal_limit")
        check_local_file(self.path)
        atomic_write_text(self.path, data, durable=False)
        self._cached = (raw, log)

    def read(self):
        """功能名：在锁内获取当前不可变账本。
        适用条件：调用者需要这一次读取时的文件状态。
        子功能：持锁读取并校验，离开锁后返回已核对版本。
        不适用条件：锁不延伸到后续模型回答，跨轮要重新读取。
        """
        with self.lock:
            return self._read()

    def write(self, changes, *, expected, token, known):
        with self.lock:
            log, receipt = self._read().append(
                changes, expected=expected, token=token, known=known
            )
            if not receipt.duplicate:
                self._save(log)
            return receipt
