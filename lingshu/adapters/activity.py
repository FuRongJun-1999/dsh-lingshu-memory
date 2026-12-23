"""本机可清空的使用记录。共用文件锁，独立保存，不向事实账本写入查询。"""

from dataclasses import asdict
from threading import RLock

from .durability import atomic_write_text, check_local_file

from ..kernel.ledger import canonical, digest, loads
from ..kernel.model import check
from .journal import FileStore

MAX_ACTIVITY = 6 * 1024 * 1024


class ActivityStore:
    def __init__(self, journal):
        """功能名：绑定使用记录的存放位置。
        适用条件：单机工作台已打开本人的资料库。
        子功能：新格式文件库共用已有的锁，旧库查阅、演练或自定义端口只保留本会话副本。
        不适用条件：不在打开资料库时创建记录文件，不能作为跨机同步端口。
        """
        self.journal = journal
        self.scope = digest(asdict(journal.scope))
        self.path = None
        self.lock = RLock()
        self._text = None
        if isinstance(journal, FileStore) and journal.markdown:
            self.path = journal.path.with_name("search-activity.json")
            self.lock = journal.lock

    def _load(self, head):
        """功能名：核对使用记录的范围与版本。
        适用条件：已持锁且持有原账本的当前快照。
        子功能：限制长度、检查格式和摘要，确认保存时的账本仍在本支历史中。
        不适用条件：不把摘要当签名，不修补损坏文件，不把搜索内容混入账本。
        """
        log = self.journal._published().log if self.path else self.journal.read()
        check(log.head == head, "stale_snapshot")
        text = self._text
        if self.path:
            check_local_file(self.path)
            try:
                with self.path.open("rb") as stream:
                    raw = stream.read(MAX_ACTIVITY + 1)
            except FileNotFoundError:
                raw = None
            if raw is not None:
                check(len(raw) <= MAX_ACTIVITY, "heat_limit")
                text = raw.decode("utf8")
        if text is None:
            return {"enabled": False, "epoch": "initial", "rows": []}, None
        item = loads(text)
        check(
            type(item) is dict
            and set(item) == {"format", "scope", "anchor", "state", "digest"},
            "heat_data",
        )
        version = item.pop("digest")
        check(
            type(item["format"]) is int
            and item["format"] == 1
            and item["scope"] == self.scope
            and version == digest(item)
            and type(item["anchor"]) is str
            and log.includes(item["anchor"]),
            "heat_data",
        )
        return item["state"], version

    def read(self, head):
        """功能名：读取独立的搜索历史。
        适用条件：持有当前账本版本。
        子功能：加锁、核对并返回可供下次比较的版本。
        不适用条件：不对调用者持有的旧副本提供持续有效性保证。
        """
        with self.lock:
            return self._load(head)

    def write(self, state, *, head, expected):
        """功能名：原子替换使用记录。
        适用条件：调用方已经核对内容，并且两份资料都未被并发改写。
        子功能：锁内再读、拒绝覆盖其他会话更新，按范围和账本版本封装。
        不适用条件：不改写事实历史，不承诺物理擦除或掉电恢复。
        """
        with self.lock:
            check(self._load(head)[1] == expected, "heat_changed")
            item = {"format": 1, "scope": self.scope, "anchor": head, "state": state}
            text = canonical({**item, "digest": digest(item)})
            check(len(text.encode("utf8")) <= MAX_ACTIVITY, "heat_limit")
            if self.path:
                check_local_file(self.path)
                atomic_write_text(self.path, text, durable=False)
            else:
                self._text = text
