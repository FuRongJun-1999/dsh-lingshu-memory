"""可丢弃的人物词位索引。仅存版本摘要和原话中的字符区间，不持久化权限决定。"""

from __future__ import annotations

from datetime import UTC, datetime
import json
from threading import Thread
from time import sleep
import sqlite3

from ..kernel import Horizon
from ..kernel.ledger import digest
from .instance import catalog
from .instance_data import CONTACT_RANGES
from .persona_read import routes
from .revisions import Versions

VERSION = "112.4"
BATCH = 48
FAILURES = (OSError, ValueError, RuntimeError, sqlite3.Error)


def signature(n):
    """功能名：确定词位索引版本。适用条件：当前原件和识别规则。
    子功能：绑定原件版号、正文与标签。不适用条件：不能替代读取授权。
    """
    return digest([VERSION, n.id, n.body, n.tags])


def present(db):
    """功能名：检查索引是否已建立。适用条件：实例已核验。
    子功能：只查本实例内的辅助表。不适用条件：不扫描外部文件。
    """
    return bool(
        db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='contact_ranges'"
        ).fetchone()
    )


def read_cache(store):
    """功能名：读回候选位置。适用条件：已获本实例访问权。
    子功能：读取可再生索引，表不可用时回退原件。不适用条件：不从索引显示任何用户内容。
    """
    try:
        with catalog(store) as db:
            if present(db):
                return dict(db.execute("SELECT edition,ranges FROM contact_ranges"))
    except FAILURES:
        pass
    return {}


def decode(n, raw, names):
    """功能名：把区间映射回当前有效原文。适用条件：版本、摘要与区间全部一致。
    子功能：逐个核对偏移，损坏即重新提取。不适用条件：不允许索引包含自带文本。
    """
    if raw is None:
        return None
    try:
        stamp, spans = json.loads(raw)
        if stamp != digest([signature(n), spans]) or not isinstance(spans, list):
            return None
        if not all(
            type(i) is int
            and type(j) is int
            and 0 <= i < j <= len(n.body)
            and j - i <= 48
            for i, j in spans
        ):
            return None
        return [names.Mention(i, j, n.body[i:j]) for i, j in spans]
    except (TypeError, ValueError, RecursionError):
        return None


def encode(n, names):
    """功能名：提取可重建位置。适用条件：有效的当前原件。
    子功能：保存词位数组和签名。不适用条件：不在表中存储姓名、原话或授权。
    """
    spans = [[m.start, m.end] for m in names.find_names(n.body, n.tags)]
    return json.dumps([digest([signature(n), spans]), spans], separators=(",", ":"))


def install(persona, has_history):
    """功能名：旧实例首次启用人物索引。适用条件：已取得实例锁，当前未暂停。
    子功能：原有资料先交给既有备份流程校验留档，成功后增加可再生辅助表。不适用条件：备份异常不动结构。
    """
    store = persona.store
    with catalog(store) as db:
        if present(db):
            return
    if has_history:
        from .persona_backups import archive
        from .personas import Directory as Instances

        folder = Instances(store, type(persona)).folder
        archive(folder / "archives" / store.scope.owner, store)
    with catalog(store, write=True) as db:
        db.execute(CONTACT_RANGES)


def record(store, changes, names):
    """功能名：提交成功后立即更新变动位置。适用条件：持有实例锁的发布出口。
    子功能：失效版本先移除，为新原件写入词位。处理异常留给后台重试。不适用条件：不传播异常去回滚已经完成的原件发布。
    """
    try:
        with catalog(store) as db:
            if not present(db):
                return False
        with catalog(store, write=True) as db:
            for change in changes:
                if change.target:
                    db.execute(
                        "DELETE FROM contact_ranges WHERE edition=?", (change.target,)
                    )
                n = change.note
                if (
                    n
                    and n.role == "normal"
                    and not n.references
                    and n.part in ("diary", "library", "contacts")
                ):
                    db.execute(
                        "INSERT OR REPLACE INTO contact_ranges VALUES(?,?)",
                        (n.id, encode(n, names)),
                    )
        return True
    except FAILURES:
        return False


def scoped(persona):
    """功能名：在整理时重新获得本机可见原件。适用条件：在实例锁中。
    子功能：复核暂停和部件设置，构建目录。不适用条件：不沿用上一批记录的权限判断。
    """
    persona._sync()
    if "contacts" not in persona.engine.registry.readers:
        return {}
    store = persona.store
    now = datetime.now(UTC)
    view = persona.engine.snapshot(Horizon(now, now))
    with catalog(store) as db:
        book = Versions.read(db)
    return persona._contact_sources(view, routes(store, store.read()), book)


def batch(persona, priority="", limit=BATCH):
    """功能名：给活跃实例回填一次可中断的历史词位。适用条件：只在已连接的工作台或 MCP 内运行。
    子功能：先取优先词命中和新资料，每批在同一锁内核对版本和提交进度。不适用条件：关闭后不另开进程。
    """
    store = persona.store
    with store.lock:
        if persona.settings()[0]:
            return 0
        eligible = scoped(persona)
        install(persona, bool(eligible))
        cache = read_cache(store)
        todo = [
            n
            for n in reversed(eligible.values())
            if decode(n, cache.get(n.id), persona._contact_names) is None
        ]
        if priority:
            todo.sort(key=lambda n: priority not in n.body and priority not in n.title)
        stale = cache.keys() - eligible.keys()
        if not todo and not stale:
            return 0
        rows = [(n.id, encode(n, persona._contact_names)) for n in todo[:limit]]
        with catalog(store, write=True) as db:
            db.executemany(
                "DELETE FROM contact_ranges WHERE edition=?", [(key,) for key in stale]
            )
            db.executemany("INSERT OR REPLACE INTO contact_ranges VALUES(?,?)", rows)
        return max(0, len(todo) - limit)


def run(persona):
    """功能名：后台回填历史原件。适用条件：当前程序活跃，实例可读。
    子功能：每批释放锁，按请求调整次序，失败后退让并重试。不适用条件：永久失败等待下次重试，不阻塞普通读写。
    """
    retries = 0
    while True:
        try:
            priority = persona._contact_priority
            if not batch(persona, priority):
                persona._contact_failed = False
                return
            retries = 0
            sleep(0.05)
        except FAILURES:
            persona._contact_failed = True
            retries += 1
            if retries >= 3:
                return
            sleep(0.25 * retries)


def start(persona, priority=""):
    """功能名：唤起实例内唯一回填线程。适用条件：工作台开启、恢复或有历史资料缺口。
    子功能：允许更新优先词，避免在同一服务内重复启动。不适用条件：不操作暂停实例。
    """
    with persona.store.lock:
        if priority:
            persona._contact_priority = priority
        if persona._contact_worker and persona._contact_worker.is_alive():
            return
        paused, enabled, _ = persona.settings()
        if paused or "contacts" not in enabled:
            return
        # 空实例没有历史原件。避免启动目录检查结束后仍占用锁文件的空任务。
        if not persona.store.read().commits:
            return
        worker = Thread(
            target=run, args=(persona,), daemon=True, name="LingshuContactIndex"
        )
        persona._contact_worker = worker
        worker.start()


class Scan:
    """先核授权，再按原件取当前索引。没有缓存也能即时回答当前查询。"""

    def __init__(self, store, names):
        """功能名：准备读取批次。适用条件：有效实例。
        子功能：保留同一次读取的索引和本次可见计数。不适用条件：不混用其他身份计数。
        """
        self.names = names
        self.cache = read_cache(store)
        self.total = self.done = 0

    def __call__(self, n):
        """功能名：从有权查看的原件中找人。适用条件：当前目录已核验来源。
        子功能：缓存未完成时直接按当前原件补齐，不影响读取。不适用条件：从不返回失效版内容。
        """
        self.total += 1
        found = decode(n, self.cache.get(n.id), self.names)
        if found is not None:
            self.done += 1
            return found
        return self.names.find_names(n.body, n.tags)

    def progress(self):
        """功能名：显示本次可见范围进度。适用条件：已经完整读取本次可见目录。
        子功能：只给当前用户可见原件总数和已缓存数。不适用条件：不泄露全库信息。
        """
        return dict(done=self.done, total=self.total, pending=self.total - self.done)


def stamp(store):
    """功能名：检测工作台联系人变化。适用条件：本机只读刷新。
    子功能：对比原件、修订和索引文件时间及大小。不适用条件：不作为授权与写入前置条件。
    """
    signals = []
    for name in ("journal.json", "journal.sqlite3", "journal.sqlite3-wal"):
        try:
            stat = (store.path.parent / name).stat()
            signals.append((name, stat.st_mtime_ns, stat.st_size))
        except OSError:
            signals.append((name, None, None))
    return digest(signals)
