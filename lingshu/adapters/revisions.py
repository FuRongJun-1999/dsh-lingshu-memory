"""实例库内的追加式业务版本。与原件共用锁、版本目录和发布回执。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

from ..kernel.ledger import canonical, digest, loads
from ..kernel.model import check, key, text
from hashlib import sha256


def chat_code(sid: str) -> str:
    """功能名：给同名聊天显示可对照的短标记。适用条件：本实例已登记的会话摘要。
    子功能：使用独立前缀生成只读标记，换工作、重启或停用后仍能核对原申请。
    不适用条件：标记不是凭据，不用于查找、绑定或停用会话。
    """
    code = sha256(("display-chat:" + sid).encode("ascii")).hexdigest().upper()
    return f"{code[:4]}-{code[4:8]}-{code[8:12]}"

_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS work_revisions (seq INTEGER PRIMARY KEY, "
    "series TEXT NOT NULL, item TEXT NOT NULL, version TEXT NOT NULL UNIQUE, previous TEXT, "
    "request TEXT NOT NULL, author TEXT NOT NULL, actor TEXT NOT NULL, at TEXT NOT NULL, "
    "reason TEXT NOT NULL, payload TEXT NOT NULL, UNIQUE(series,item,request))",
    "CREATE INDEX IF NOT EXISTS work_latest ON work_revisions(series,item,seq)",
    "CREATE TABLE IF NOT EXISTS work_publishing (request TEXT PRIMARY KEY, batch TEXT NOT NULL, stamp TEXT NOT NULL)",
)


def _ensure(db):
    """功能名：首次写入建立版本索引。适用条件：已在原库中开启写事务。
    子功能：按需增加只追加的业务表，不改旧原件和控制记录。不适用条件：只读查询不执行迁移。
    """
    for statement in _SCHEMA:
        db.execute(statement)


def _tag(series, item, previous, request, author, actor, at, reason, payload):
    """功能名：标记一次业务修订。适用条件：版本字段已经过领域校验。
    子功能：绑定直接前版、操作来由、登记信息和所见数据。不适用条件：不充当外部签名或恢复凭据。
    """
    return digest([series, item, previous, request, author, actor, at, reason, payload])


@dataclass
class Versions:
    """在同一把实例锁下读取的业务历史和本批尚未提交的差异。"""

    history: dict = field(default_factory=dict)
    edits: dict = field(default_factory=dict)
    pins: dict = field(default_factory=dict)
    receipt: dict = field(default_factory=dict)
    preview: list = field(default_factory=list)
    choices: list = field(default_factory=list)
    # 完整的首版来源只在实例锁内用于权限检查。展示用的短标记不能参与鉴权。
    origins: dict = field(default_factory=dict, repr=False)

    @classmethod
    def read(cls, db):
        """功能名：按登记顺序核对版本链。适用条件：已取得当前实例读事务。
        子功能：保留每一版的操作者、原始来源、理由与时间，拒绝断链和损坏。不适用条件：不重写旧库或替用户决定归属。
        """
        book = cls()
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='work_revisions'"
        ).fetchone():
            return book
        rows = db.execute(
            "SELECT series,item,version,previous,request,author,actor,at,reason,payload "
            "FROM work_revisions ORDER BY seq"
        )
        for series, item, version, previous, rid, sid, actor, at, reason, raw in rows:
            values = loads(raw)
            chain = book.history.setdefault((series, item), [])
            prior = chain[-1]["version"] if chain else None
            check(
                prior == previous
                and isinstance(values, dict)
                and version
                == _tag(series, item, previous, rid, sid, actor, at, reason, values),
                "integrity",
            )
            book.origins.setdefault((series, item), sid)
            chain.append(
                dict(
                    version=version,
                    previous=previous,
                    request=rid,
                    author=chat_code(sid) if sid else "本机",
                    actor=actor,
                    at=at,
                    reason=reason,
                    values=values,
                )
            )
        return book

    def current(self, series, item):
        """功能名：查看稳定编号的最新已登记版。适用条件：本次已核对快照。
        子功能：返回不可混作草稿的现行值和版本。不适用条件：不越过业务读权检查。
        """
        chain = self.history.get((series, item))
        return chain[-1] if chain else None

    def pin(self, group, item, signature):
        """功能名：记录依赖的确切状态。适用条件：对审批有影响的原件或版本。
        子功能：按编号去重，无关变更不会影响核对。不适用条件：不把事后查询结果作为所见版本。
        """
        pair = (group, item)
        check(pair not in self.pins or self.pins[pair] == signature, "stale_snapshot")
        self.pins[pair] = signature

    def get(self, series, item, *, watch=False):
        """功能名：读取本批业务值。适用条件：已识别编号及类别。
        子功能：按需锁定审批所见前版，叠加同批修改，返回独立副本。不适用条件：不发布暂存内容。
        """
        row = self.current(series, item)
        if watch:
            self.pin(series, item, row["version"] if row else None)
        value = self.edits.get((series, item), row["values"] if row else None)
        return loads(canonical(value)) if value is not None else None

    def items(self, series):
        """功能名：枚举同类稳定编号。适用条件：创建领域投影。
        子功能：同批更新覆盖原投影，每项仅返回一次。不适用条件：未经读权过滤不对外输出。
        """
        for group, item in dict.fromkeys((*self.history, *self.edits)):
            if group == series:
                yield item, self.get(series, item)

    def put(self, series, item, values):
        """功能名：登记本批修改。适用条件：明确业务类型、稳定编号和完整的新内容。
        子功能：记录前版，合并同一批对同一编号的修改。不适用条件：不能从调用参数直接写入内部业务表。
        """
        check(key(series) and key(item) and isinstance(values, dict), "arguments")
        self.get(series, item, watch=True)
        self.edits[series, item] = loads(canonical(values))

    def guard(self):
        """功能名：生成审批依赖摘要。适用条件：所有依据及所改前版已登记。
        子功能：固定顺序比对所见版本，不包含不相关的库变更。不适用条件：不替代实际批准人。
        """
        dependencies = [[*k, v] for k, v in sorted(self.pins.items()) if v is not None]
        return digest(dependencies) if dependencies else None

    def stage(self, db, request, sid, actor, when: datetime, reason):
        """功能名：登记待发布差异。适用条件：请求已在同一事务内进入发布状态。
        子功能：锁定前版并保存一份核对过的整批意图，供原件成功后一次落账。不适用条件：不能提前交付给读者。
        """
        if not self.edits:
            return
        check(text(reason, 512), "reason")
        _ensure(db)
        changes = []
        for (series, item), values in self.edits.items():
            current = db.execute(
                "SELECT version FROM work_revisions WHERE series=? AND item=? "
                "ORDER BY seq DESC LIMIT 1",
                (series, item),
            ).fetchone()
            previous = current[0] if current else None
            check(previous == self.pins[series, item], "stale_snapshot")
            changes.append([series, item, previous, values])
        batch = dict(
            changes=changes,
            sid=sid,
            actor=actor,
            at=when.isoformat(),
            reason=reason,
            receipt=self.receipt,
        )
        db.execute(
            "INSERT INTO work_publishing VALUES(?,?,?)",
            (request, canonical(batch), digest([request, batch])),
        )


def local_pending(db):
    """功能名：查找本机尚未对账的发布。适用条件：本机业务数据与原生条目共同提交。
    子功能：仅恢复本机前缀的请求，兼容未创建扩展表的旧资料。不适用条件：不接受外部审批或修改身份。
    """
    if not db.execute(
        "SELECT 1 FROM sqlite_master WHERE name='work_publishing' AND type='table'"
    ).fetchone():
        return []
    return [
        r[0]
        for r in db.execute(
            "SELECT request FROM work_publishing WHERE request GLOB 'desk.*'"
        )
    ]


def finish(db, request, committed):
    """功能名：提交或清除整批业务修改。适用条件：持有实例锁并已知原件提交结果。
    子功能：异常重开时按同一提交令牌补齐收据、前版及时间，任一异常由外层事务回滚。
    不适用条件：不重放原始写操作，旧版没有业务批次时沿用原回执。
    """
    if not db.execute(
        "SELECT 1 FROM sqlite_master WHERE name='work_publishing' AND type='table'"
    ).fetchone():
        row = None
    else:
        row = db.execute(
            "SELECT batch,stamp FROM work_publishing WHERE request=?", (request,)
        ).fetchone()
    if not row:
        # 无业务差异的保存没有 publishing 行，但工作台回执仍须落为已保存，
        # 否则重开页面会把已确认的保存报成未保存并恢复表单。
        if committed and db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='desk_saves' AND type='table'"
        ).fetchone() and db.execute(
            "SELECT 1 FROM desk_saves WHERE rid=? AND body IS NOT NULL", (request,)
        ).fetchone():
            db.execute(
                "UPDATE desk_saves SET body=NULL,failure=NULL WHERE rid=?", (request,)
            )
            if not db.execute(
                "SELECT 1 FROM decisions WHERE action IN (?,?)",
                ("work." + request, "desktop." + request),
            ).fetchone():
                db.execute(
                    "INSERT INTO decisions(action,ref,at) VALUES(?,?,?)",
                    ("work." + request, canonical({"status": "saved"}),
                     datetime.now(UTC).isoformat()),
                )
        return
    batch = loads(row[0])
    check(digest([request, batch]) == row[1], "integrity")
    if committed:
        for series, item, previous, values in batch["changes"]:
            current = db.execute(
                "SELECT version FROM work_revisions WHERE series=? AND item=? "
                "ORDER BY seq DESC LIMIT 1",
                (series, item),
            ).fetchone()
            check((current[0] if current else None) == previous, "integrity")
            fields = (batch["sid"], batch["actor"], batch["at"], batch["reason"])
            version = _tag(series, item, previous, request, *fields, values)
            db.execute(
                "INSERT INTO work_revisions(series,item,version,previous,request,author,actor,at,reason,payload) "
                "VALUES(?,?,?,?,?,?,?,?,?,?)",
                (series, item, version, previous, request, *fields, canonical(values)),
            )
        # 同一事务内清掉点按时暂存的表单。已成功的结果沿用正式业务回执。
        if batch["actor"]=="human" and db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='desk_saves' AND type='table'"
        ).fetchone():
            db.execute("UPDATE desk_saves SET body=NULL,failure=NULL WHERE rid=?", (request,))
        if batch["receipt"]:
            db.execute(
                "INSERT INTO decisions(action,ref,at) VALUES(?,?,?)",
                ("work." + request, canonical(batch["receipt"]), batch["at"]),
            )
    db.execute("DELETE FROM work_publishing WHERE request=?", (request,))


def receipt(db, request):
    """功能名：查一项已核对的业务回执。适用条件：原聊天已经通过归属和状态检查。
    子功能：返回允许公开的稳定编号，不复制原件正文。不适用条件：不列出其他聊天申请。
    """
    row = db.execute(
        "SELECT ref FROM decisions WHERE action=?", ("work." + request,)
    ).fetchone()
    return loads(row[0]) if row else {}
