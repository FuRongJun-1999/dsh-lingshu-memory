"""持有人个人账本和受管修订共用 SQLite、账户锁和独立 Markdown 原件。"""

from contextlib import contextmanager
from pathlib import Path

from ..kernel.ledger import Ledger, canonical, digest, loads
from ..kernel.model import Scope, check
from . import journal_documents as docs
from .journal_search import SearchPort, _Routes
from .durability import ExclusiveFileLock, atomic_write_text, check_directory
from .journal import FileStore, MAX_BYTES, check_layout, _marker
from .local_authority import check_holder, check_joint_reader
from .record_store import transaction


def _installed(db):
    """功能名：检查共库格式。适用条件：已核对账户。
    子功能：两张表同时存在或同时缺席。不适用条件：部分损坏时自动初始化。
    """
    count = db.execute(
        "SELECT count(*) FROM sqlite_master WHERE type='table' "
        "AND name IN ('personal_root','personal_batches')"
    ).fetchone()[0]
    check(count in (0, 2), "integrity")
    return count == 2


def _root(db):
    """功能名：读取唯一发布点。适用条件：当前账户的只读或写入事务。
    子功能：限定状态、清单格式和长度。不适用条件：仅凭发布点交付原文。
    """
    check(_installed(db), "missing_store")
    rows = db.execute("SELECT state,marker,base FROM personal_root LIMIT 2").fetchall()
    check(len(rows) == 1, "integrity")
    state, marker, base = rows[0]
    check(
        state in ("active", "returning", "returned") and type(marker) is bytes,
        "integrity",
    )
    check(len(marker) <= MAX_BYTES, "journal_limit")
    return state, marker, base


def _require_active(state):
    """功能名：区分导回中断和已完成。适用条件：已核对唯一发布点。
    子功能：未完成时提示续作，完成后禁止再开旧区。不适用条件：确认独立目录可用。
    """
    check(state != "returning", "return_pending")
    check(state == "active", "returned")


def _count(db, refs):
    """功能名：核对批次数。适用条件：已获取受限清单。
    子功能：拒绝多余或缺失批次。不适用条件：替代逐批摘要检查。
    """
    check(
        db.execute("SELECT count(*) FROM personal_batches").fetchone()[0] == len(refs),
        "integrity",
    )


def _restore(db, scope, budget=None, *, sources=None):
    """功能名：按清单恢复全链。适用条件：已获准的个人账本。
    子功能：核对发布点、原件和前后顺序，包含撤回及控制记录。不适用条件：从可见搜索命中重建历史。
    """
    state, marker, base = _root(db)
    if budget:
        budget.reserve(len(marker))
    header = docs._manifest(marker, scope, MAX_BYTES)
    check(header is not None, "integrity")
    head, refs, size = header
    if budget:
        budget.reserve(size)
        check(len(refs) <= budget.max_changes, "input_budget")
    _count(db, refs)
    events = (
        docs._load_batch(
            db.reads, db, ref, sources if sources is not None else [], shared=True
        )
        for ref in refs
    )
    log = Ledger._replay(
        scope,
        head,
        events,
        limit=MAX_BYTES,
        max_changes=budget.max_changes if budget else None,
    )
    check(log.includes(base), "integrity")
    return state, log, refs, base


def _append(db, log, refs, base, generation):
    """功能名：发布个人提交。适用条件：持有人写事务，已有前缀已核对。
    子功能：只追加缺少的批次，先写原件再更新同一事务内的清单。不适用条件：把个人记录写进受管检索或签发授权。
    """
    data = log.dump()
    check(len(data.encode("utf8")) <= MAX_BYTES, "journal_limit")
    for batch in loads(data)["commits"][len(refs) :]:
        docs._split(db.pending, log.scope, batch)
        raw = canonical(batch).encode("utf8")
        key = digest(batch)
        db.execute("INSERT INTO personal_batches VALUES (?,?)", (key, raw))
        refs.append(
            [
                key,
                len(raw),
                sum(box[field]["size"] for box, field in docs._pieces(batch)),
            ]
        )
    db.pending.flush()
    marker = docs._marker(log.scope, log.head, refs)
    check(len(marker) <= MAX_BYTES, "journal_limit")
    db.execute(
        "INSERT OR REPLACE INTO personal_root VALUES(1,'active',?,?,?,NULL)",
        (marker, base, generation),
    )
    check(_restore(db, log.scope)[1].dump() == data, "integrity")
    return marker


class SharedWindow:
    """单个串行工作台的上一次成功发布点。仅保留加速数据，不保存读权。"""

    def __init__(self):
        """功能名：建立空窗口。适用条件：本机内置查询。
        子功能：限定一份快照和绑定。不适用条件：多连接共用。
        """
        self.binding = self.pair = self.routes = self.base = None


class _RequestReader(SearchPort):
    """一次有效的共库读端口。清单和访问检查由受管事务承担。"""

    def __init__(self, store, db, window):
        """功能名：固定本轮的个人视图。适用条件：已在账户锁内重验持有人。
        子功能：同一绑定和完整发布点复用定位，变化后全链重放。不适用条件：复用先前授权。
        """
        super().__init__(store)
        self.scope = store.scope
        self._binding = self._identity()
        self.mandatory = set()
        state, marker, base = self._root = _root(db)
        _require_active(state)
        self.same_binding = window.binding == self._binding
        if self.same_binding and window.pair.marker == marker:
            check(base == window.base, "integrity")
            self.pair, self.routes = window.pair, window.routes
            check(store._pin == self.pair.log.head, "stale_snapshot")
        else:
            sources = []
            log, refs, base = store._active(db, sources=sources)
            size = len(marker) + sum(n + m for _, n, m in refs)
            self.pair = docs.Snapshot(marker, log, tuple(map(tuple, refs)), size, tuple(sources))
            self.routes = _Routes(self.pair)
        self._log = self.pair.log

    def certify(self, view, ids):
        """功能名：登记本轮必读原件。适用条件：内置查询、详情及历史已选定。
        子功能：沿前版、争议、反证和编目扩展，交付前集中复核。不适用条件：提前交付。
        """
        check(
            self._log is not None and view.head == self._log.head and view.scope == self.scope,
            "stale_snapshot",
        )
        self.mandatory.update(self._positions(view, ids)[1])

    def _identity(self):
        """功能名：取得本次绑定。适用条件：已选定共库。
        子功能：区分相同末端的不同会话、凭据和回迁代次。不适用条件：替代持有人认证。
        """
        store = self.store
        m = store.managed
        return store, m, m.home, m.actor, store.key_file, store.scope, store._generation

    def _check(self, *, delivery):
        """功能名：复核请求内快照。适用条件：复用或交付前。
        子功能：每次重新验权并比对完整发布点，交付时重验全部批次并按层核对原件。
        不适用条件：依据文件时间、索引或仅命中原件放行。
        """
        log = self._log
        check(log is not None and self._binding == self._identity(), "stale_snapshot")
        with self.store._open() as db:
            check(
                self.store._pin == log.head and _root(db) == self._root,
                "stale_snapshot",
            )
            if delivery:
                _count(db, self.pair.refs)
                for ref in self.pair.refs:
                    docs._entry(db, ref, shared=True)
                self.routes.coverage.recheck(
                    self.store.managed.home, self.pair.sources, self.mandatory
                )
        check(self._binding == self._identity(), "stale_snapshot")
        return log

    def read(self):
        """功能名：复用账本。适用条件：同一内置查询。
        子功能：沿用引擎逐部件的版本与权限复查。不适用条件：交付、写入或新请求。
        """
        return self._check(delivery=False)


class SharedJournal:
    """一个已有受管账户只接收一个明确绑定的持有人个人工作区。"""

    def __init__(self, managed, scope, key_file):
        """功能名：绑定目标。适用条件：已签发的受管会话。
        子功能：固定范围和独立凭据。不适用条件：由浏览器选择身份或目录。
        """
        check(type(scope) is Scope, "scope")
        self.managed = managed
        self.scope = scope
        self.key_file = key_file
        self._pin = None
        self._generation = None

    @contextmanager
    def _open(self, writing=False):
        """功能名：在共用账户锁内复核权限。适用条件：每次读取或变更。
        子功能：持有人双向复核，写入另验本人范围写权。不适用条件：普通本人会话或 AI 代办。
        """
        m = self.managed
        with transaction(m.home, m.actor, writing=writing) as (db, policy):
            check_holder(m, policy, self.scope.owner, self.key_file)
            check(db.markdown, "markdown_upgrade_required")
            if writing:
                check(
                    m.actor.allowed(policy, "self:" + self.scope.owner, "write"),
                    "access",
                )
                check(
                    not db.execute(
                        "SELECT 1 FROM imports WHERE state NOT IN ('visible','cancelled') LIMIT 1"
                    ).fetchone(),
                    "import_pending",
                )
            generation = 0
            if _installed(db):
                rows = db.execute(
                    "SELECT generation FROM personal_root LIMIT 2"
                ).fetchall()
                check(
                    len(rows) == 1 and type(rows[0][0]) is int and rows[0][0] > 0,
                    "integrity",
                )
                generation = rows[0][0]
            check(self._generation in (None, generation), "stale_snapshot")
            self._generation = generation
            yield db
            check_holder(m, policy, self.scope.owner, self.key_file)

    def _active(self, db, budget=None, *, sources=None):
        """功能名：核实当前分支。适用条件：持锁访问。
        子功能：拒绝回退后读取和不包含已读版本的历史。不适用条件：跨机器选主。
        """
        state, log, refs, base = _restore(db, self.scope, budget, sources=sources)
        _require_active(state)
        check(self._pin is None or log.includes(self._pin), "history_changed")
        return log, refs, base

    @contextmanager
    def _request_reader(self, window=None):
        """功能名：在单次个人查阅中重验并复用定位。适用条件：串行内置查询。
        子功能：归还前分层复核，失败丢弃缓存，排序期间不持账户锁。
        不适用条件：外部插件、限额调阅、写入或用缓存签发资格。
        """
        window = window or SharedWindow()
        reader = None
        try:
            with self._open() as db:
                reader = _RequestReader(self, db, window)
            self._pin = reader.pair.log.head
            yield reader
            reader._check(delivery=True)
            window.pair, window.routes = reader.pair, reader.routes
            window.base, window.binding = reader._root[2], reader._binding
        except BaseException:
            window.__init__()
            raise
        finally:
            if reader is not None:
                reader._log = None

    def check_access(self):
        """功能名：复查工作台绑定。适用条件：只读窗口。
        子功能：检查账户和个人区是否仍在用。不适用条件：用状态标记代替正文核对。
        """
        with self._open() as db:
            state, marker, _ = _root(db)
            _require_active(state)
            return docs.inspect(marker, self.scope, MAX_BYTES)

    def read(self):
        """功能名：完整读取。适用条件：本机持有人。子功能：核对历史。不适用条件：共享搜索。"""
        return self.read_bounded(None)

    def read_bounded(self, budget):
        """功能名：计量完整读取。适用条件：已绑定会话。
        子功能：计入清单和原件，返回前重验身份。不适用条件：只验目录宣称全库健康。
        """
        with self._open() as db:
            log, _, _ = self._active(db, budget)
        self._pin = log.head
        return log

    def write(self, changes, *, expected, token, known):
        """功能名：提交个人增量。适用条件：持有人显式写入。
        子功能：复用账本幂等和预期版本约束，复核原件后提交。不适用条件：页面或 MCP 直接写入。
        """
        with self._open(True) as db:
            current, refs, base = self._active(db)
            log, receipt = current.append(
                changes, expected=expected, token=token, known=known
            )
            if not receipt.duplicate:
                _append(db, log, refs, base, self._generation)
        self._pin = log.head
        return receipt

    def _report(self, log, state, *, prior=False):
        """功能名：生成无正文回执。适用条件：已按范围核对提交。
        子功能：绑定账户、签发版、会话和末端。不适用条件：当作授权票据。
        """
        actor = self.managed.actor
        return dict(
            status=state,
            commits=len(log.commits),
            head=log.head,
            expect=digest(
                [
                    "personal-v1",
                    str(self.managed.home.resolve()),
                    actor.account,
                    actor.session,
                    actor.stamp,
                    "apply" if state == "planned" else "return",
                    self._generation - int(prior),
                    log.head,
                ]
            ),
        )

    def transfer(self, source, *, expect=None):
        """功能名：预演或迁入一个完整工作区。适用条件：持有人已停写且保留源库。
        子功能：锁定源与目标，逐批重放，Markdown 原件地址和批次须保持一致，重试不覆盖新写入。
        不适用条件：拼接无关账本或接管其他账户。
        """
        check_joint_reader(self.managed, source, self.scope.owner, self.key_file)
        store = FileStore(source, self.scope)
        with store.lock, self._open(expect is not None) as db:
            log = store._read()
            refs = []
            receipt = self._report(log, "planned")
            if expect is not None and expect != receipt["expect"]:
                check(
                    self._generation
                    and expect == self._report(log, "planned", prior=True)["expect"],
                    "stale_snapshot",
                )
                check(_restore(db, self.scope)[0] == "active", "stale_snapshot")
            if _installed(db):
                state, prior, refs, base = _restore(db, self.scope)
                if state == "active":
                    check(log.head == base, "occupied")
                    return self._report(prior, "already_active")
                check(state == "returned", "return_pending")
                check(log.includes(prior.head), "history_changed")
            elif expect is not None:
                db.execute(
                    "CREATE TABLE personal_root(singleton INTEGER PRIMARY KEY CHECK(singleton=1),"
                    "state TEXT NOT NULL,marker BLOB NOT NULL,base TEXT NOT NULL,generation INTEGER NOT NULL,destination TEXT)"
                )
                db.execute(
                    "CREATE TABLE personal_batches(key TEXT PRIMARY KEY,entry BLOB NOT NULL) WITHOUT ROWID"
                )
            if expect is None:
                return receipt
            marker = _append(db, log, refs, log.head, self._generation + 1)
            if store.markdown:
                check(marker == store._cached.marker, "integrity")
            check(store._read().dump() == log.dump(), "history_changed")
        self._generation += 1
        self._pin = log.head
        return self._report(log, "active")

    def verify(self, source=None):
        """功能名：核对共库和可选旧库。适用条件：已激活的个人区。
        子功能：全量核读并按原提交顺序比较前缀，指出新增提交数。不适用条件：检查无权访问的其他受管资料。
        """
        if source is None:
            with self._open() as db:
                state, log, _, _ = _restore(db, self.scope)
                check(self._pin is None or log.includes(self._pin), "history_changed")
                return self._report(log, "verified" if state == "active" else state)
        check_joint_reader(self.managed, source, self.scope.owner, self.key_file)
        store = FileStore(source, self.scope)
        with store.lock, self._open() as db:
            original = store._read()
            live, _, base = self._active(db)
            check(original.head == base, "history_changed")
            count = len(original.commits)
            check(
                Ledger(self.scope, live.commits[:count]).dump() == original.dump(),
                "integrity",
            )
            return dict(self._report(live, "verified"), added=len(live.commits) - count)

    def rollback(self, target, *, expect):
        """功能名：导回当前个人账本。适用条件：独立新目录，停写后已核对最新提交。
        子功能：保留迁入后新增和撤回，逐字复验成功后停用共库个人区，受管记录与授权表保持原位。
        不适用条件：覆盖原库、恢复旧授权或将未收到成功回执的中间目录用于日常工作。
        """
        check(
            isinstance(target, Path)
            and target.is_absolute()
            and ".." not in target.parts,
            "selection",
        )
        home = self.managed.home.resolve()
        check(
            not target.resolve().is_relative_to(home)
            and not home.is_relative_to(target.resolve()),
            "selection",
        )
        location = digest(str(target.resolve()))
        with self._open(True) as db:
            state, log, _, _ = _restore(db, self.scope)
            check(self._pin is None or log.includes(self._pin), "history_changed")
            check(expect == self._report(log, "verified")["expect"], "stale_snapshot")
            if state == "active":
                check(not target.exists(), "occupied")
                target.mkdir(mode=0o700)
                staged = docs.stage(target, log, log.dump())
                restored = docs.restore(
                    target, staged.marker, self.scope, None, None, MAX_BYTES
                )
                check(restored.log.dump() == log.dump(), "integrity")
                db.execute(
                    "UPDATE personal_root SET state='returning', destination=? WHERE singleton=1",
                    (location,),
                )
            else:
                check(state == "returning", "returned")
                saved = db.execute(
                    "SELECT destination FROM personal_root WHERE singleton=1"
                ).fetchone()
                check(saved and saved[0] == location, "return_pending")
        # 先让旧连接失效，再发布目标清单。中断后只允许在同一路径续办。
        check_directory(target)
        check_layout(target)
        with ExclusiveFileLock(target / "journal.lock"), self._open(True) as db:
            row = db.execute(
                "SELECT state,marker,destination FROM personal_root WHERE singleton=1"
            ).fetchone()
            check(
                row and row["state"] == "returning" and row["destination"] == location,
                "return_pending",
            )
            marker = row["marker"]
            restored = docs.restore(target, marker, self.scope, None, None, MAX_BYTES)
            check(restored.log.dump() == log.dump(), "integrity")
            path = target / "journal.json"
            if not path.exists():
                atomic_write_text(path, marker.decode("utf8"), durable=False)
            else:
                check(_marker(path, None, MAX_BYTES) == marker, "history_changed")
            db.execute("UPDATE personal_root SET state='returned' WHERE singleton=1")
        return self._report(log, "returned")
