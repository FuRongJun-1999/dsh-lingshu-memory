"""DSH 单会话试接。宿主必须隔离每条连接，工具参数没有选库权。"""

import argparse
import asyncio
import hashlib
import secrets
from dataclasses import dataclass
from time import monotonic
from datetime import datetime, timezone
from pathlib import Path

from .record_channel import RecordChannel
from .adapters.dsh_access import current
from .adapters import frozen, import_receipt
from .adapters.issued_access import HEAD, TABLE, scope_directory
from .adapters.journal import local_store
from .dsh_read import (
    Reader,
    ReadLimits,
    Source,
    eligible as _eligible,
    filings_for as _filings,
    payload as _payload,
    permitted as _permitted,
)
from .kernel import Change, Engine, Horizon, Note, Rejected
from .kernel.model import check, key, parse_time, text
from .plugins.catalog_records import Filing, file_change
from .plugins.search import builtins
from .plugins.legacy_requests import Bridge, NAMES


def _open_engine(folder: Path) -> Engine:
    """功能名：为已绑定目录装配独立的 DSH 记忆引擎。
    适用条件：通道按宿主指定的会话或发布范围算出了目录。
    子功能：只打开已有本机账本，使用工作台默认的关联检索部件。
    不适用条件：不创建工作台会话，不沿用界面设置，不替代每次交付前的资格核对。
    """
    store = local_store(folder)
    return Engine(store, store.scope, builtins())


def directory(home, session):
    """功能名：定位会话工作台。
    适用条件：宿主提供账户专用绝对目录和不可复用的会话编号。
    子功能：逐字节区分大小写，固定子目录名，不拼接外来路径。
    不适用条件：目录名不能认证调用者，禁止在不同账户间共享根目录。
    """
    check(home.is_absolute() and key(session), "binding")
    return home / hashlib.sha256(session.encode()).hexdigest()


class Channel:
    def __init__(
        self,
        home,
        session,
        *,
        writable=False,
        scope_home=None,
        domain=None,
        scopes=(),
        indexed=False,
        auto_file=False,
        writer_role="",
    ):
        """功能名：绑定一份私库和显式授权的发布库。
        适用条件：所有工作台均已初始化，范围由可信宿主选定。
        子功能：只接受显式布尔写入开关，写入限私库，拒绝重复、超额或不完整范围。
        不适用条件：任一库缺失时不回退，不改变其他库的内容。
        """
        check(type(writable) is bool, "binding")
        check(type(scopes) is tuple and len(scopes) <= 8, "binding")
        check(scopes or (scope_home is None and domain is None), "binding")
        paths = [scope_directory(scope_home, domain, s) for s in scopes]
        check(len(set(paths)) == len(paths), "binding")
        folder = directory(home, session)
        self.roots = (home, scope_home) if scopes else (home,)
        self._static_only()
        self.session = session
        self.engine = _open_engine(folder)
        self.writable = writable
        check(type(indexed) is bool and (not writer_role or writable), "binding")
        check(type(auto_file) is bool and (not auto_file or writable), "binding")
        self.auto_file = auto_file
        self.indexed = indexed or auto_file
        self._reader = Reader(indexed=self.indexed)
        self.writer_role = Filing(identity=writer_role).identity
        self.source = "dsh-" + folder.name
        self.publications = tuple(
            Source(s, p.name, _open_engine(p)) for s, p in zip(scopes, paths)
        )

    def _static_only(self):
        """功能名：核对静态通道仍可用。
        适用条件：静态通道打开或处理请求时，已绑定私库及可选的发布根目录。
        子功能：逐个查看根目录，只有未发现动态授权表时才能继续。
        不适用条件：不解释授权表的内容，不防止本机持有人移动表文件。
        """
        for root in self.roots:
            for name in (TABLE, HEAD):
                try:
                    (root / name).lstat()
                except FileNotFoundError:
                    continue
                raise Rejected("managed_access_required")

    def call(self, name, args):
        """功能名：记录工具陈述或查阅当前会话。
        适用条件：私库限本通道日记，发布库限已授权范围。
        子功能：按令牌重放，读取前过滤可用原件，交付前核对版本。
        不适用条件：不证明陈述属实，不发送归档、撤回或未授权记录。
        """
        check(type(args) is dict, "arguments")
        self._static_only()
        now = datetime.now(timezone.utc)
        if name == "memory_write":
            view = self.engine.snapshot(Horizon(now, now))
            check(
                self.writable
                and set(args) - {"recall"} == {"token", "content"}
                and key(args["token"]),
                "write",
            )
            token = (
                "dsh-"
                + hashlib.sha256(
                    (self.source + ":" + args["token"]).encode()
                ).hexdigest()
            )
            previous = view.editions.get(token)
            stamp = previous.note.occurred if previous else now
            note = Note(
                token,
                "diary",
                "message",
                "DSH 工具陈述",
                args["content"],
                "DSH 会话",
                stamp,
                self.source,
            )
            raw = args.get("recall", {})
            check(
                type(raw) is dict
                and set(raw) <= {"function_name", "purposes", "aliases"},
                "filing",
            )
            filing = Filing.from_data(dict(raw, identity=self.writer_role))
            if self.auto_file:
                from .plugins.auto_filing import complete_filing

                filing = complete_filing(note, filing)
            changes = (Change("add", note=note),)
            if filing != Filing():
                changes += (file_change(view.scope, token, note, filing),)
            receipt = self.engine.submit(
                changes, expected=view.head, token=token, known=now
            )
            return {
                "id": token,
                "duplicate": receipt.duplicate,
                "revision": receipt.revision,
            }
        exact = name == "memory_get"
        check(exact or name == "memory_read", "tool")
        private = Source("session:" + self.session, self.source, self.engine)
        result, _ = self._reader.page(
            (private, *self.publications), Horizon(now, now), exact, args
        )
        self._static_only()
        return result


def _transfer_record(home, key):
    """功能名：只隔离迁移回执的读错。适用条件：已由宿主确定受管范围。
    子功能：回执缺失与内容不可核分开，异常不带入响应。不适用条件：忽略授权或主账本错误。
    """
    try:
        return import_receipt.read(home, key), None
    except (OSError, ValueError, OverflowError, RecursionError):
        return None, "receipt_unreadable"


@dataclass(frozen=True, repr=False)
class _Publication:
    """仅绑定本次连接的一份解析结果，不保留查到的命中或读取资格。"""

    folder: Path
    receipt: import_receipt.Record
    engine: Engine


def _bound_publication(home, scope, folder, access, retained=None):
    """功能名：按本轮授权绑定可查转述。适用条件：受管发布范围。
    子功能：仅签发版可读，核对授权摘要、范围、原始提交和当前末端。
    不适用条件：凭来源字符串开放转述、读取其他账户或绕过事实核验。
    """
    row, warning = None, None
    if access.issued:
        row, warning = _transfer_record(home, folder.name.removeprefix("scope-"))
    if not row or row.state != "ready" or row.stamp != access.stamp:
        return Source(scope, folder.name, _open_engine(folder)), None, warning
    if retained is not None and retained.folder == folder and retained.receipt == row:
        # 目录或文件已移除时不让锁构造器补建目录。字节仍由 FileStore 在锁内全部重读。
        frozen.local(folder / "journal.json")
        engine = retained.engine
    else:
        engine = _open_engine(folder)
    log = engine.store.read()
    try:
        ids = import_receipt.imported(row, log)
    except Rejected:
        return Source(scope, folder.name, engine), None, "batch_mismatch"
    return Source(scope, folder.name, engine, log.head, ids, row.ticket), row, None


class ManagedChannel:
    """只接受宿主实时授权的读取通道，独立于静态会话的写入装配。"""

    writable = False
    # 每条连接最多保留一份已核实的导入账本，按序列化字节计量。
    retained_bytes = 8 * frozen.CHUNK

    def __init__(
        self,
        home,
        session,
        account,
        subject,
        *,
        selection=None,
        indexed=False,
        review_scope=None,
        require_issued=False,
        bridge=None,
    ):
        """功能名：绑定动态只读通道。
        适用条件：一账户一目录一会话一连接。
        子功能：核对身份，可由本地对照程序在匹配前进一步收窄候选。
        不适用条件：工具参数不能选库、扩大范围或写入。
        """
        self.home, self.session, self.account, self.subject = (
            home,
            session,
            account,
            subject,
        )
        check(type(require_issued) is bool, "binding")
        check(
            bridge is None
            or (type(bridge) is Bridge and require_issued and review_scope is None),
            "binding",
        )
        self.bridge = bridge
        self.transfer_notices = frozenset()
        self.access = current(
            home, account, subject, session, require_issued=require_issued
        )
        check(
            review_scope is None
            or (
                selection is None
                and (review_scope == "session" or review_scope in self.access.scopes)
            ),
            "binding",
        )
        self.review_scope = review_scope
        self.selection = (
            None
            if selection is None
            else {scope: frozenset(ids) for scope, ids in selection.items()}
        )
        self._reader = Reader(indexed=indexed)
        self.indexed = indexed
        folder = directory(home, session)
        self.source = "dsh-" + folder.name
        self.engine = _open_engine(folder)
        self.pages = {}
        self._publication = None

    def _discard(self) -> None:
        """功能名：撤下本连接旧授权下的查询状态。
        适用条件：已经读到新授权，或本轮无法确认授权仍有效。
        子功能：一并释放旧查询词、续页句柄及线索索引，保留上次核实的授权版本供防回退检查。
        不适用条件：不删除源记录，不保证物理擦除进程内存。
        """
        self.pages.clear()
        self._reader.clear()
        self._publication = None
        self.transfer_notices = frozenset()

    def _retain_publication(self, paths, bindings):
        """功能名：保留一份已通过交付前复核的账本解析结果。
        适用条件：本连接启用索引，受管授权与首批回执有效。
        子功能：只留已选择且不超过容量的一个范围，每轮重算时点、权限、候选与页。
        不适用条件：保存结果页、在不同连接之间共享或凭时间戳判断内容未变。
        """
        if not self.indexed:
            return
        for path, (src, receipt, _) in zip(paths, bindings, strict=True):
            if not receipt or (
                self.selection is not None and not self.selection.get(src.scope)
            ):
                continue
            if self.bridge and receipt.ticket != self.bridge.ticket:
                continue
            if src.engine.store.cached_bytes <= self.retained_bytes:
                self._publication = _Publication(path, receipt, src.engine)
                break

    def _refresh(self):
        """功能名：更新本连接的动态授权。
        适用条件：同一宿主身份下每次请求或交付前重读授权表。
        子功能：拒绝版本倒退及同版变更，清理过期续页，授权改变或无法确认时撤下全部查询状态。
        不适用条件：不防止整份账户目录被外部还原，旧试验表只在连接内比较版本。
        """
        try:
            access = current(
                self.home,
                self.account,
                self.subject,
                self.session,
                require_issued=self.access.issued,
            )
            check(
                access.revision > self.access.revision
                or access.stamp == self.access.stamp,
                "stale_access",
            )
        except (OSError, ValueError, TypeError):
            self._discard()
            raise
        if self.access.stamp != access.stamp:
            self._discard()
        elif self.pages:
            now = monotonic()
            for cursor, page in tuple(self.pages.items()):
                if now >= page[0]:
                    del self.pages[cursor]
        self.access = access
        return access

    def _review(self, access, now, args):
        """功能名：在宿主绑定的库内只读复核。适用条件：可信宿主私有通道。
        子功能：逐轮核对指定用户原话、事项及当前权限，输出带出处的候选和论证。
        不适用条件：禁止参数选库，不从发言内容推断归属，不恢复旧知识资格。
        """
        check(
            self.review_scope is not None
            and set(args) <= {"matter", "query", "originals", "recent", "mode"},
            "review",
        )
        matter, query = args.get("matter"), args.get("query")
        refs = args.get("originals", [])
        recent = args.get("recent", 0)
        mode = args.get("mode", "associate")
        check(
            text(matter, 96)
            and text(query, 3200)
            and mode in ("associate", "lookup")
            and type(refs) is list
            and len(refs) <= 512
            and all(key(k) for k in refs)
            and len(set(refs)) == len(refs)
            and type(recent) is int
            and 0 <= recent <= min(8, len(refs))
            and (not recent or mode == "associate"),
            "review",
        )
        scope = self.review_scope
        if scope == "session":
            scope = "session:" + self.session
            label, namespace, engine = "session", self.source, self.engine
        else:
            check(scope in access.scopes, "binding")
            folder = scope_directory(self.home, self.account, scope)
            label, namespace, engine = (
                scope.partition(":")[0],
                folder.name,
                _open_engine(folder),
            )
        view = engine.snapshot(Horizon(now, now))
        denied = access.withdrawn.get(scope, frozenset())
        pool = frozenset(
            k
            for k in view.readable(matter)
            if _eligible(view.live[k], label, namespace)
        )
        allowed = _permitted(view, pool, denied)

        def payload(k):
            """功能名：取本次复核准予交付的原件。
            适用条件：已有复核范围、可用集合及对应快照。
            子功能：逐项确认编号仍在本轮集合中，再按账户和范围封装引用。
            不适用条件：不可用时停止，不按原始编号跨范围补找。
            """
            check(k in allowed, "unavailable")
            return _payload(label, namespace, self.account, k, view.editions[k])

        originals = {}
        if refs:
            for k in allowed:
                n = view.live[k]
                if (n.part, n.kind, n.origin, n.role) == (
                    "diary",
                    "message",
                    "stated",
                    "normal",
                ) and n.root:
                    originals[payload(k)["id"]] = k
        check(all(ref in originals for ref in refs), "unavailable")
        ids = tuple(originals[ref] for ref in refs)
        from .plugins import context_review

        status, via, checks = context_review.review(
            view,
            matter,
            allowed,
            denied,
            query,
            ids,
            recent,
            mode == "lookup",
            _filings(view, allowed, None, denied),
        )
        hits = {k: dict(payload(k), via=sorted(reasons)) for k, reasons in via.items()}
        routes = [
            dict(
                claim=hits[k]["id"],
                paths=[[hits[r]["id"] for r in path] for path in paths],
            )
            for k, paths in checks.items()
        ]
        engine.validate(view)
        check(self._refresh().stamp == access.stamp, "stale_access")
        return dict(
            status=status,
            hits=list(hits.values()),
            checks=routes,
            use="reference_only",
            access_stamp=access.stamp,
        )

    def _remember(self, stamp, term, horizon, offset, state):
        """功能名：保存下一页的查询位置。
        适用条件：已有更多命中，授权版本、查询条件与快照状态已固定。
        子功能：本连接最多保留十六项，每项记录六十秒使用期限及下一页偏移，满额时移除最早一项。
        不适用条件：不缓存命中正文，不保证到期时立即清除查询文本。
        """
        if len(self.pages) >= 16:
            self.pages.pop(next(iter(self.pages)))
        token = secrets.token_hex(24)
        self.pages[token] = (monotonic() + 60, stamp, term, horizon, offset, state)
        return token

    def call(self, name, args, *, inventory=False):
        """功能名：按实时授权交付资料。
        适用条件：宿主已固定本连接的身份和会话。
        子功能：回看取交集，限域对照仅首屏附清单，复验各库快照并再次核对授权后才签发续页。
        不适用条件：不恢复当年的权限，不对已发出的资料追溯收回。
        """
        self.transfer_notices = frozenset()
        translated = False
        if type(name) is str and name in NAMES:
            check(self.bridge is not None and not inventory, "unsupported")
            name, args = self.bridge.translate(name, args)
            translated = name == "memory_get"
        check(
            not inventory
            or (
                self.bridge is None
                and self.selection is not None
                and name == "memory_read"
            ),
            "binding",
        )
        check(
            type(args) is dict
            and name
            in (
                "memory_read",
                "memory_get",
                "memory_history",
                "memory_next",
                "memory_review",
            ),
            "arguments",
        )
        access = self._refresh()
        now = datetime.now(timezone.utc)
        if name == "memory_review":
            return self._review(access, now, args)
        horizon = previous = None
        offset = 0
        if name == "memory_next":
            check(
                set(args) == {"cursor"}
                and key(args["cursor"])
                and args["cursor"] in self.pages,
                "cursor",
            )
            deadline, stamp, term, horizon, offset, previous = self.pages.pop(
                args["cursor"]
            )
            check(monotonic() < deadline and access.stamp == stamp, "stale_cursor")
            args = {"query": term}
        elif name == "memory_history":
            check(set(args) == {"query", "valid_at", "known_by"}, "arguments")
            horizon = Horizon(
                parse_time(args["valid_at"]), parse_time(args["known_by"])
            )
            check(max(horizon.valid_at, horizon.known_by) <= now, "future")
            args = {"query": args["query"]}
        paths = [scope_directory(self.home, self.account, s) for s in access.scopes]
        retained, self._publication = self._publication, None
        bindings = tuple(
            _bound_publication(self.home, s, p, access, retained)
            for s, p in zip(access.scopes, paths)
        )
        publications = tuple(src for src, _, _ in bindings)
        self.transfer_notices = frozenset(
            warning for _, _, warning in bindings if warning
        )
        private = Source("session:" + self.session, self.source, self.engine)
        selection = (
            self.bridge.narrow(publications, self.selection)
            if self.bridge
            else self.selection
        )
        result, state = self._reader.page(
            (private, *publications),
            Horizon(now, now),
            name == "memory_get",
            args,
            limits=ReadLimits(self.account, access.withdrawn, selection),
            translated=translated,
            horizon=horizon,
            offset=offset,
            previous=previous,
            inventory=inventory,
        )
        partial = False
        for src, receipt, warning in bindings:
            if selection is not None and not selection.get(src.scope):
                continue
            if warning:
                partial = True
            if receipt:
                row, _ = _transfer_record(self.home, receipt.scope)
                if row != receipt:
                    self._discard()
                    self.transfer_notices = frozenset(("receipt_changed",))
                    raise Rejected("stale_transfer")
        check(self._refresh().stamp == access.stamp, "stale_access")
        self._retain_publication(paths, bindings)
        if partial:
            result["partial"] = True
        if name != "memory_get" and result["truncated"]:
            result["cursor"] = self._remember(
                access.stamp, args["query"], horizon, offset + 5, state
            )
        result["access_stamp"] = access.stamp
        result["use"] = "reference_only"
        if self.bridge is not None:
            result["format"] = "lingshu-transfer-read/1"
        return result


async def serve(channel: Channel | ManagedChannel | RecordChannel) -> None:
    """功能名：将一条已绑定的 DSH 通道接到标准流。
    适用条件：宿主已完成静态或受管通道的装配并准备本地连接。
    子功能：固定本连接的读写、索引与复核开关，把通道调用交给传输层。
    不适用条件：不从工具参数选择会话、主题或权限，不代替通道逐次复查读取资格。
    """
    from .adapters.dsh_wire import serve as serve_tools

    if isinstance(channel, RecordChannel):
        await serve_tools(
            channel.call,
            indexed=False,
            writable=channel.writable,
            managed=True,
            review=False,
            records=True,
        )
        return
    managed = isinstance(channel, ManagedChannel)
    await serve_tools(
        channel.call,
        indexed=channel.indexed,
        writable=channel.writable,
        managed=managed,
        review=managed and channel.review_scope is not None,
        legacy=managed and channel.bridge is not None,
    )


def _initialize(folder):
    """功能名：创建本机试用库。适用条件：操作员显式选择了新的会话或发布库绝对路径。
    子功能：只在已核对的本机目录下逐级创建缺少的父目录，拒绝重定向和重复初始化。
    不适用条件：隐式创建受管账户、覆盖同名库或认证并发写入者。
    """
    check(
        folder.is_absolute()
        and ".." not in folder.parts
        and not str(folder).startswith(("//", "\\\\")),
        "path",
    )
    missing = []
    base = folder.parent
    while True:
        try:
            base.lstat()
            break
        except FileNotFoundError:
            if base.parent == base:
                raise
            missing.append(base)
            base = base.parent
    frozen.local(base, True)
    for path in reversed(missing):
        path.mkdir(mode=0o700)
    folder.mkdir(mode=0o700)
    local_store(folder, create=True)


def main():
    """功能名：初始化工作台或启动授权通道。
    适用条件：可信宿主提供本地根目录和会话。
    子功能：显式初始化可创建缺少的父目录，正常启动只打开已有库。
    不适用条件：不接管旧库，不接受运行中切换会话。
    """
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--home", type=Path, required=True)
    p.add_argument("--session")
    p.add_argument("--personal-file", type=Path, help=argparse.SUPPRESS)
    p.add_argument("--personal-digest", help=argparse.SUPPRESS)
    p.add_argument("--personal-stamp", help=argparse.SUPPRESS)
    p.add_argument("--personal-until", type=int, help=argparse.SUPPRESS)
    p.add_argument("--indexed", action="store_true", help="启用原文与编目联合检索")
    p.add_argument(
        "--auto-file", action="store_true", help="可写私库自动补编目并开启联合检索"
    )
    p.add_argument("--writer-role", default="", help="宿主提供的记录角色，只用于检索")
    p.add_argument("--review-scope", help="受管宿主的独立复核范围，仅限私有连接")
    p.add_argument(
        "--record-scope", help="受管记忆的唯一读写范围，必须已签发且显式绑定"
    )
    p.add_argument(
        "--record-write",
        action="store_true",
        help="允许本会话受管写入、修改与撤回，不能审阅",
    )
    p.add_argument("--account")
    p.add_argument("--subject")
    p.add_argument(
        "--require-issued", action="store_true", help="迁移受管通道必须核对持久授权版本"
    )
    p.add_argument("--domain")
    p.add_argument("--legacy-ticket", help="将只读连接限定在一份已验收转述回执")
    p.add_argument("--legacy-tenant", help="旧编号所属的非机密域标识，仅用于旧号换算")
    p.add_argument("--scope-home", type=Path)
    p.add_argument("--read-scope", action="append", default=[])
    group = p.add_mutually_exclusive_group()
    group.add_argument("--init", action="store_true")
    group.add_argument("--init-scope")
    group.add_argument("--write", action="store_true")
    a = p.parse_args()
    personal = None
    lease = (a.personal_file, a.personal_digest, a.personal_stamp, a.personal_until)
    if any(v is not None for v in lease):
        if (
            not all(lease)
            or not a.record_scope
            or not a.subject
            or a.record_scope != "self:" + a.subject
        ):
            p.error("个人连接缺少现场确认或范围不符")
        personal = dict(
            path=a.personal_file,
            fingerprint=a.personal_digest,
            stamp=a.personal_stamp,
            until=a.personal_until,
            write=a.record_write,
        )
    if a.record_scope is not None or a.record_write:
        if (
            not a.record_scope
            or not a.require_issued
            or a.indexed
            or a.auto_file
            or a.writer_role
            or a.review_scope is not None
            or a.legacy_ticket is not None
            or a.legacy_tenant is not None
            or a.init
            or a.init_scope is not None
            or a.write
            or a.domain is not None
            or a.scope_home is not None
            or a.read_scope
        ):
            p.error("受管记忆只接受独立的签发连接")
        try:
            channel = RecordChannel(
                a.home,
                a.session,
                a.account,
                a.subject,
                a.record_scope,
                writable=a.record_write,
                personal=personal,
            )
        except (ValueError, TypeError, OSError, RuntimeError):
            p.error("受管账户或操作权不可用")
        asyncio.run(serve(channel))
        return
    bridge = None
    if a.legacy_ticket is not None or a.legacy_tenant is not None:
        if not a.require_issued or a.review_scope is not None:
            p.error("旧读请求仅适用于独立签发的只读连接")
        try:
            bridge = Bridge(a.legacy_ticket, a.legacy_tenant)
        except ValueError:
            p.error("需要有效的迁移回执和旧域编号")
    if a.require_issued and not (a.account and a.subject):
        p.error("持久授权仅适用于动态读取通道")
    if a.review_scope is not None and not (a.account and a.subject):
        p.error("复核仅适用于受管宿主")
    if a.auto_file and not a.write:
        p.error("自动编目仅适用于可写通道")
    if a.writer_role and not a.write:
        p.error("记录角色仅适用于可写通道")
    if a.account is not None or a.subject is not None:
        if (
            not a.account
            or not a.subject
            or a.write
            or a.init
            or a.init_scope is not None
            or a.domain is not None
            or a.scope_home is not None
            or a.read_scope
        ):
            p.error("动态读取必须独立绑定账户、主体和会话")
        try:
            channel = ManagedChannel(
                a.home,
                a.session,
                a.account,
                a.subject,
                indexed=a.indexed,
                review_scope=a.review_scope,
                require_issued=a.require_issued,
                bridge=bridge,
            )
        except (OSError, ValueError, TypeError):
            p.error("当前身份或读取资格不可核对，已暂停接入")
        asyncio.run(serve(channel))
        return
    if a.init or a.init_scope is not None:
        if (
            a.read_scope
            or a.scope_home is not None
            or (a.init and a.domain is not None)
            or (not a.init and a.session is not None)
        ):
            p.error("初始化只能选择一个目标库")
        try:
            folder = (
                directory(a.home, a.session)
                if a.init
                else scope_directory(a.home, a.domain, a.init_scope)
            )
            _initialize(folder)
        except FileExistsError:
            p.error("目标目录已存在，不能重复初始化")
        except (OSError, ValueError, RuntimeError):
            p.error("初始化未完成，请核对本地绝对目录、会话、域和范围")
        print(folder)
        return
    asyncio.run(
        serve(
            Channel(
                a.home,
                a.session,
                writable=a.write,
                auto_file=a.auto_file,
                indexed=a.indexed,
                writer_role=a.writer_role,
                scope_home=a.scope_home,
                domain=a.domain,
                scopes=tuple(a.read_scope),
            )
        )
    )


if __name__ == "__main__":
    main()
