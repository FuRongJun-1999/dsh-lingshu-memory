"""双库只读投影。调用现有工作台查询和记录接口，不构造合并账本。"""

from threading import Lock
from uuid import uuid4

from ..adapters.journal import inspect_head
from ..adapters.shared_journal import SharedJournal
from ..adapters.local_authority import check_joint_reader
from ..kernel.ledger import canonical, loads
from ..kernel.material import Material
from ..kernel.model import Rejected, check, text


def _personal_card(row, view):
    """功能名：投影个人版本。适用条件：原视图内的可见条目。
    子功能：分开展示依据、时间和用途。不适用条件：映射为受管核准或自动使用授权。
    """
    note = row.note
    proof = view.proofs.get(note.id)
    return dict(
        id=note.id,
        version=note.id,
        revision=row.revision,
        title=note.title,
        part=note.part,
        kind=note.kind,
        origin=note.origin,
        source=note.source,
        occurred=note.occurred.isoformat(),
        known_at=row.known.isoformat(),
        state=row.state,
        archived=row.archived,
        complete=note.complete,
        belief=proof.belief if proof else "unknown",
        use=proof.use if proof else row.state,
        readable=note.id in view.readable(),
    )


def _chain(view, rid):
    """功能名：定位订正与变化链。适用条件：持有人当前双时间视图。
    子功能：只沿投影保留的前身链接遍历，撤回会切断链接。不适用条件：按相同标题、例外或出处猜测历史。
    """
    check(rid in view.editions, "unavailable")
    related = {rid}
    row = view.editions[rid]
    while row.predecessor in view.editions:
        related.add(row.predecessor)
        row = view.editions[row.predecessor]
    for item in view.history:
        if item.predecessor in related:
            related.add(item.note.id)
    return [r for r in reversed(view.history) if r.note.id in related]


class UnifiedDesk:
    """一次本机绑定只服务一个在用视图。窗口重新选库即换票，不持久化查询和选材。"""

    unified_read = True

    def __init__(self, personal, managed, key_file):
        """功能名：固定两个原入口。适用条件：启动者已经完成本机绑定。
        子功能：保存服务端对象、授权复核和串行锁。不适用条件：由页面提交身份、路径、授权或原始操作。
        """
        self.personal = personal
        self.managed = managed
        self.key_file = key_file
        self.lock = Lock()
        self._clear()
        self.check_access()

    def check_access(self):
        """功能名：核对实际挂载对象。适用条件：主机选定的两个入口。
        子功能：从个人原库取范围与目录，复核受管绑定。不适用条件：不接受客户端自报的持有人。
        """
        store = self.personal.store
        if isinstance(store, SharedJournal):
            check(store.managed is self.managed and store.key_file == self.key_file, "access")
            store.check_access()
            return
        check_joint_reader(
            self.managed, store.path.parent, store.scope.owner, self.key_file
        )

    def _clear(self):
        """功能名：清空窗口。适用条件：初始化、切库或拒绝。
        子功能：清除旧查询和版本票据。不适用条件：撤回已交付的副本。
        """
        self.ticket = self.source = self.snapshot = None
        self.refs = {}
        self.dates = {}

    def _ref(self, item):
        """功能名：签发临时定位符。适用条件：本次获准的检索或历史页。
        子功能：只在内存保存编号与版本。不适用条件：把定位符当读权。
        """
        ref = uuid4().hex
        self.refs[ref] = (item["id"], item["version"])
        return dict(item, ref=ref)

    def _personal(self, action, args, rid):
        """功能名：个人库只读调阅。适用条件：已绑定持有人，已选择个人来源。
        子功能：沿用 find、detail、双时间投影和最终原件复核。不适用条件：不直接读取索引或管理记录。
        """
        session = self.personal
        engine = session.engine()
        now = session.now()
        if action == "search":
            check(set(args) <= {"query", "at", "known", "history"}, "invalid")
            self.dates = {k: args[k] for k in ("at", "known") if k in args}
        horizon = session._horizon(dict(op="find", **self.dates), now)
        view = engine.snapshot(horizon)
        if action != "search":
            check(self.snapshot == view.head, "stale_snapshot")
        self.snapshot = view.head
        common = dict(head=view.head, config=session.config, **self.dates)
        if action == "search":
            result = session.request(
                dict(
                    op="find",
                    phrase=args["query"],
                    history=args.get("history", False),
                    **common,
                )
            )
            hits = [
                self._ref(
                    dict(
                        _personal_card(view.editions[k], view), match=result["flags"][k]
                    )
                )
                for k in result["ids"]
            ]
            output = dict(
                hits=hits,
                **{
                    k: result[k]
                    for k in (
                        "omitted",
                        "failed",
                        "ambiguous",
                        "review_limited",
                        "review_outside",
                        "disputed",
                    )
                },
            )
        elif action == "history":
            rows = _chain(view, rid)
            start = args.get("offset", 0)
            output = dict(
                versions=[
                    self._ref(_personal_card(row, view))
                    for row in rows[start : start + 12]
                ],
                truncated=len(rows) > start + 12,
            )
        else:
            check(not args, "invalid")
            result = session.request(dict(op="detail", id=rid, **common))
            item = dict(
                result["card"],
                version=rid,
                content=result["body"],
                utterance=result["utterance"],
                trust=result["trust"],
            )
            output = Material.personal(item, view.editions[rid]).detail()
        engine.validate(view)
        return output

    def _managed(self, action, args, rid, version):
        """功能名：受管库只读调阅。适用条件：当前授权版本和固定会话。
        子功能：在 Records 内筛选、读指定版和查看受审历史，保留旧件查档限制。不适用条件：不能加载宿主情景或核准。
        """
        store = self.managed
        if action == "search":
            check(set(args) <= {"query", "scope", "verification", "offset"}, "invalid")
            offset = args.get("offset", 0)
            check(not offset or self.snapshot is not None, "stale_snapshot")
            result = store.search(
                **args, limit=12, snapshot=self.snapshot if offset else None
            )
            self.snapshot = result.pop("snapshot")
            for i, hit in enumerate(result["hits"]):
                body = hit.pop("content")
                hit["excerpt"] = body[:92] + ("…" if len(body) > 92 else "")
                result["hits"][i] = self._ref(hit)
            return result
        check(store.snapshot() == self.snapshot, "stale_snapshot")
        if action == "history":
            rows = store.history(rid, limit=13, before=args.get("before"))
            return dict(
                versions=[
                    self._ref(dict(r, id=rid, use="reference_only")) for r in rows[:12]
                ],
                truncated=len(rows) > 12,
            )
        if args:
            check(args == {"original": True} and args["original"] is True, "invalid")
            item = store.original(rid)
            check(item["version"] == version, "stale_snapshot")
            return Material.legacy(item).detail()
        return store.material(rid, version=version).detail()

    def _dispatch(self, body):
        """功能名：限定只读协议。适用条件：通过会话标记的本机请求。
        子功能：拒绝额外字段，选库和检索均替换旧引用。不适用条件：透传任意 op、动作或过滤条件。
        """
        check(type(body) is dict, "invalid")
        action = body["op"]
        actor = self.managed.actor
        if action == "open":
            self._clear()
            check(
                set(body) == {"op", "source"}
                and body["source"] in ("personal", "managed"),
                "invalid",
            )
            self.source = body["source"]
            self.ticket = uuid4().hex
            scope = self.personal.store.scope
            return dict(
                ticket=self.ticket,
                account=actor.account,
                subject=actor.subject,
                operator=actor.operator,
                session=actor.session,
                project=scope.project,
                owner=scope.owner,
                scopes=list(self.managed.scopes()),
                actions=["search", "get", "history"],
                readonly=True,
                filters=(
                    ["at", "known", "history"]
                    if self.source == "personal"
                    else ["scope", "verification"]
                ),
            )
        check(self.ticket and body["ticket"] == self.ticket, "stale_snapshot")
        check(body["source"] == self.source, "invalid")
        check(set(body) == {"op", "ticket", "source", "params"}, "invalid")
        args = body["params"]
        check(type(args) is dict, "invalid")
        rid = version = None
        if action == "watch":
            check(not args, "invalid")
            if self.snapshot and self.source == "personal":
                store = self.personal.store
                current = (
                    store.check_access() if isinstance(store, SharedJournal)
                    else inspect_head(store.path.parent, store.scope)
                )
                check(current == self.snapshot, "stale_snapshot")
            return dict(active=True)
        if action == "search":
            check(text(args["query"], 128), "invalid")
            self.refs.clear()
        else:
            check(action in ("get", "history"), "invalid")
            ref = args.pop("ref")
            check(type(ref) is str and ref in self.refs, "stale_snapshot")
            rid, version = self.refs[ref]
            if action == "history":
                if self.source == "personal":
                    n = args.get("offset", 0)
                    check(
                        set(args) <= {"offset"} and type(n) is int and n >= 0, "invalid"
                    )
                else:
                    check(set(args) <= {"before"}, "invalid")
        if self.source == "personal":
            return self._personal(action, args, rid)
        return self._managed(action, args, rid, version)

    def request_json(self, payload):
        """功能名：封装一次读请求。适用条件：服务端固定双库绑定。
        子功能：串行分派，交付前复查快照、授权和持有人，拒绝时不返回部分正文。不适用条件：取代原件校验。
        """
        with self.lock:
            try:
                self.check_access()
                result = self._dispatch(loads(payload.decode("utf8")))
                output = canonical(dict(source=self.source, **result)).encode("utf8")
                if self.source == "managed" and self.snapshot:
                    check(self.managed.snapshot() == self.snapshot, "stale_snapshot")
                self.check_access()
                return None, output
            except Rejected as exc:
                reason = str(exc)
                if reason not in (
                    "stale_snapshot",
                    "stale_access",
                    "access",
                    "invalid",
                    "holder_key",
                    "integrity",
                    "original_unavailable",
                ):
                    reason = "unavailable"
            except (TypeError, KeyError, ValueError, OverflowError, RecursionError):
                reason = "invalid"
            except (OSError, RuntimeError):
                reason = "unavailable"
            self._clear()
            return reason, b""
