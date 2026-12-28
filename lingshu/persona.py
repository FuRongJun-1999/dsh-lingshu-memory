"""单人格写入服务。MCP 只调 agent，工作台在本机调用 decide 与 switch。"""
from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

from .adapters.assistant import setup
from .adapters.connection import configuration
from .adapters.identities import Context, contains_handle, correct_job, identity, job_choices, resolve, revoke
from .adapters.instance import catalog
from .kernel import Change, Engine, Horizon, Note, Rejected
from .kernel.ledger import canonical, digest, loads
from .kernel.model import check, key, text
from .adapters.persona_read import SOURCE_DATE, Route, recall, routes, usable, valid_source_date
from .plugins.search import builtins

KINDS = {"diary": "message", "library": "claim", "contacts": "profile", "self": "claim"}
WRITES = {
    "remember": ({"title", "content"}, {"part", "area", "source_date"}),
    "update_memory": ({"target", "title", "content"}, {"merge"}),
    "forget": ({"target"}, set()),
    "reflect": ({"title", "content", "basis", "condition"}, set()),
}


def _audit(db, action: str, ref: str) -> None:
    """功能名：记下本机操作。适用条件：与裁决或切换同一事务。
    子功能：保存动作、引用与时间。不适用条件：不持久化第二份正文。
    """
    db.execute("INSERT INTO decisions(action,ref,at) VALUES(?,?,?)",
               (action, ref, datetime.now(UTC).isoformat()))


def _mode(db) -> tuple[str, int]:
    """功能名：取当前开关。适用条件：实例已核对。
    子功能：只接受两个合法值与版次。不适用条件：损坏时不能自动切为完全访问。
    """
    mode, rev = db.execute("SELECT mode,revision FROM persona").fetchone()
    check(mode in ("ask", "full") and type(rev) is int and rev >= 0, "integrity")
    return mode, rev


def _arguments(action: str, data: dict) -> None:
    """功能名：约束模型可提交的变更。适用条件：工具请求或重验草稿。
    子功能：按动作检查字段、原件编号、条件和依据。不适用条件：不接受归属身份或管理动作。
    """
    check(action in WRITES and type(data) is dict, "operation")
    required, optional = WRITES[action]
    check(required <= data.keys() <= required | optional, "arguments")
    if action != "forget":
        check(text(data["title"], 96) and text(data["content"], 16000), "content")
    if "target" in data:
        check(key(data["target"]), "target")
    if "merge" in data:
        group = data["merge"]
        check(type(group) is list and 1 <= len(group) <= 12 and all(map(key, group))
              and len(set(group)) == len(group) and data["target"] not in group, "merge")
    if action == "remember":
        check(data.get("part", "diary") in KINDS and
              data.get("area", "work") in ("common", "work", "session"), "scope")
        check(data.get("part") != "self" or data.get("area", "common") == "common", "scope")
        if "source_date" in data:
            check(valid_source_date(data["source_date"]), "source_date")
    if action == "reflect":
        basis = data["basis"]
        check(type(basis) is list and 1 <= len(basis) <= 12 and all(map(key, basis))
              and len(set(basis)) == len(basis) and text(data["condition"], 512), "basis")


def _settings(db):
    """功能名：读取实例开关。适用条件：已打开实例目录。
    子功能：未设置过的兼容旧试用包使用初始值。不可解析的设置拒绝使用。
    不适用条件：不影响旧个人库。
    """
    row = db.execute("SELECT ref FROM decisions WHERE action='configure' ORDER BY seq DESC LIMIT 1").fetchone()
    if row is None:
        return False, tuple(builtins("related").readers), 0
    value = loads(row[0])
    check(isinstance(value, dict) and type(value.get("paused")) is bool and type(value.get("enabled")) is list
          and type(value.get("version")) is int and value["version"] > 0, "integrity")
    names = tuple(value["enabled"])
    builtins("related").subset(names)
    return value["paused"], names, value["version"]


def _prepare(engine, who, action, data, now, rid=None):
    """功能名：用当前视图准备提交。适用条件：初次提议或本机批准。
    子功能：复核归属与可见依据，同时核对原申请和最终正文，不把会话凭据留在待批或保存内容中。
    不适用条件：跨身份查阅不授权修改，不能将会话私有材料直接提升为共同知识。
    """
    _arguments(action, data)
    log = engine.store.read()
    view = engine.snapshot(Horizon(now, now))
    assigned = routes(engine.store, log)
    part = data.get("part", "diary")
    enabled = engine.registry.readers
    if action in ("remember", "reflect"):
        check(("library" if action == "reflect" or part == "self" else part) in enabled, "disabled")
    area = "common" if action == "reflect" or part == "self" else data.get("area", "work")
    route = Route(who.sid, who.job, area, who.name)
    target = data.get("target")
    if target:
        check(target in view.live and assigned[target].allows(who, False)
              and not view.editions[target].archived, "stale_target")
        old = view.live[target]
        check(old.part in enabled, "disabled")
        check(old.kind == KINDS.get(old.part) and old.role == "normal"
              and not old.archive_only and not old.against and target not in view.disputes, "protected")
        route = replace(route, area=assigned[target].area)
    rid = rid or route.identifier()
    check(route.identifier(rid.split(".")[1]) == rid, "stale_snapshot")
    if action == "forget":
        change = Change("withdraw", target)
    elif action == "update_memory":
        check(usable(view, target), "stale_target")
        check(not old.paths or "工作提炼" in old.tags, "protected")
        body = data["content"]
        if "工作提炼" in old.tags:
            _, separator, condition = old.body.rpartition("\n\n适用条件　")
            check(separator and condition, "stale_basis")
            body = body.partition(separator)[0] + separator + condition
        note = replace(old, id=rid, title=data["title"], body=body, complete=False)
        change = Change("correct", target, note)
    else:
        event = who.name
        tags, paths = (), ()
        body = data["content"]
        if action == "reflect":
            for ref in data["basis"]:
                check(ref in view.live and assigned[ref].allows(who, False)
                      and assigned[ref].area != "session" and usable(view, ref, enabled), "stale_basis")
            paths = (tuple(data["basis"]),)
            tags = ("工作提炼",)
            part, event = "library", "共同经验"
            body = f"{body}\n\n适用条件　{data['condition']}"
        if part == "self":
            tags, event = ("自我",), "自我"
        if "source_date" in data:
            tags += (SOURCE_DATE + data["source_date"],)
        note = Note(rid, "library" if part == "self" else part, KINDS[part],
                    data["title"], body, event, now, rid, tags=tags, paths=paths, complete=False)
        change = Change("add", note=note)
    if change.note:
        # 待批保留原申请，订正经验时最终正文会沿用旧条件。两份文字都不能夹带会话凭据。
        fields = (who.name, data["title"], data["content"], data.get("condition", ""),
                  change.note.title, change.note.body, change.note.source)
        with catalog(engine.store) as db:
            check(not contains_handle(db, *dict.fromkeys(fields)), "private_value")
    changes = [change]
    for other in data.get("merge", []):
        check(other in view.live and assigned[other].allows(who, False)
              and assigned[other].area == route.area and usable(view, other), "stale_target")
        item = view.live[other]
        check(not old.references and not item.references and item.role == old.role == "normal"
              and (item.part, item.kind, item.event, item.tags) == (old.part, old.kind, old.event, old.tags)
              and not item.complete and not old.complete and item.until == old.until is None
              and not any(other in n.references for n in view.live.values()), "protected")
        changes.append(Change("withdraw", other))
    return rid, route, tuple(changes), view.head


class Persona:
    def __init__(self, store):
        """功能名：装配单人格读写入口。适用条件：已初始化的实例。
        子功能：复用工作台 Engine 和部件，先对账中断的提交。不适用条件：不暴露本机裁决给模型。
        """
        self.store = store
        self.engine = Engine(store, store.scope, builtins("related", _whole_words=True))
        with store.lock:
            self._reconcile()

    def _reconcile(self):
        """功能名：处理账本发布与回执之间的中断。适用条件：持有整个实例的锁。
        子功能：检查令牌是否已入账，已发布补回执，未发布退回待批。不适用条件：不代替人类重提。
        """
        with catalog(self.store) as db:
            rows = db.execute("SELECT id,actor FROM requests WHERE state='publishing'").fetchall()
        if rows:
            log = self.store.read()
            with catalog(self.store, write=True) as db:
                for rid, actor in rows:
                    if log.lookup(rid)["status"] == "committed":
                        _audit(db, actor, rid)
                        db.execute("UPDATE requests SET state='saved',draft=NULL WHERE id=?", (rid,))
                    else:
                        db.execute("UPDATE requests SET state='pending',actor=NULL WHERE id=?", (rid,))

    def switch(self, mode: str, expected: int) -> dict:
        """功能名：本机人类切换权限。适用条件：页面核对过当前开关的版次。
        子功能：串行换版、保留旧待办、记下动作。不适用条件：不能沿用旧窗口的开关。
        """
        check(mode in ("ask", "full") and type(expected) is int, "mode")
        with catalog(self.store, write=True) as db:
            _, rev = _mode(db)
            check(rev == expected, "stale_settings")
            db.execute("UPDATE persona SET mode=?,revision=revision+1", (mode,))
            _audit(db, "switch", mode)
            return dict(mode=mode, revision=rev + 1)

    def settings(self):
        """功能名：同步本机工作台设置。适用条件：一次请求开始。
        子功能：获取暂停、可用部件及设置版次。不适用条件：不提供给 AI 修改。
        """
        with catalog(self.store) as db:
            return _settings(db)

    def configure(self, paused, enabled, version):
        """功能名：保存工作台开关。适用条件：持有人操作已核对的设置页。
        子功能：校验当前版次，单事务记录开关。不适用条件：不改变审批模式。
        """
        check(type(paused) is bool, "paused")
        builtins("related").subset(enabled)
        with catalog(self.store, write=True) as db:
            check(version == _settings(db)[2], "stale_settings")
            _audit(db, "configure", canonical(dict(paused=paused, enabled=enabled, version=version+1)))
        return version+1

    def _sync(self):
        """功能名：在同一把锁下校验暂停和部件。适用条件：工具操作或本机批准。
        子功能：必要时重建启用范围。不适用条件：不沿用上一窗口的缓存授权。
        """
        paused, names, _ = self.settings()
        check(not paused, "paused")
        if tuple(self.engine.registry.readers) != names:
            readers = builtins("related", _whole_words=True).subset(names)
            self.engine = Engine(self.store, self.store.scope, readers)

    def agent(self, tool: str, args: dict) -> dict:
        """功能名：分派 AI 工具。适用条件：标准 MCP 已解析参数。
        子功能：分离身份与检索，持锁读取实时开关，所有变更先固化草稿，再决定是否直接提交。
        不适用条件：禁止模型自批、读待办、切换模式或自行指定归属工作。
        """
        check(type(args) is dict and type(tool) is str, "arguments")
        with self.store.lock:
            if tool != "memory_status":
                self._sync()
            return self._dispatch(tool, args)

    def _dispatch(self, tool, args):
        """功能名：执行一次请求。适用条件：已同步持久开关并持有文件锁。
        子功能：可选请求号按会话去重，重连时返回原回执。不适用条件：不允许同号替换载荷。
        """
        data = dict(args)
        if tool == "identity":
            return identity(self.store, **data)
        if tool == "memory_status":
            check(not data, "arguments")
            with catalog(self.store) as db:
                return dict(mode=_mode(db)[0], persona=self.store.scope.owner)
        handle = data.pop("conversation", None)
        if tool == "recall":
            return recall(self.engine, handle, **data)
        check(tool in WRITES, "operation")
        request = data.pop("request_id", None)
        check(request is None or key(request), "request_id")
        with self.store.lock:
            self._reconcile()
            with catalog(self.store) as db:
                who = resolve(db, handle)
                mode, revision = _mode(db)
                if request:
                    nonce = digest([who.sid, request])
                    signature = digest([tool, data, who.job])
                    replay = db.execute("SELECT ref FROM decisions WHERE action=?", ("retry."+nonce,)).fetchone()
                    if replay:
                        previous = loads(replay[0])
                        check(previous["signature"] == signature, "request_conflict")
                        row = db.execute("SELECT state FROM requests WHERE id=? AND sid=?",
                                         (previous["rid"], who.sid)).fetchone()
                        check(row and row[0] in ("pending", "saved", "rejected"), "integrity")
                        return dict(status=row[0], id=previous["rid"])
            now = datetime.now(UTC)
            rid, route, changes, head = _prepare(self.engine, who, tool, data, now)
            actor = "automatic" if mode == "full" else None
            state = "publishing" if actor else "pending"
            with catalog(self.store, write=True) as db:
                db.execute("INSERT INTO requests VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                           (rid, who.sid, who.job, route.area, tool, changes[0].target, canonical(data),
                            state, actor, now.isoformat(), digest([rid, data]), revision))
                if request:
                    _audit(db, "retry."+nonce, canonical(dict(rid=rid, signature=signature)))
            if actor:
                self._publish(rid, changes, head, now)
            return dict(status="saved" if actor else "pending", id=rid)

    def _publish(self, rid, changes, head, now):
        """功能名：发布已核对的一笔变更。适用条件：外层锁等待账本和回执两步完成。
        子功能：由原引擎校验版本和令牌，成功后清除草稿副本。不适用条件：不捕获中断冒充成功。
        """
        try:
            self.engine.submit(changes, expected=head, token=rid, known=now)
        finally:
            self._reconcile()

    def decide(self, rid: str, stamp: str, accept: bool, edits: dict | None = None) -> dict:
        """功能名：本机批准或拒绝一项确定的草稿。适用条件：人类看到完整变更及对应摘要。
        子功能：比对提案、现行归属、依据和原版本，修改仅含题文；重试返回已有状态。
        不适用条件：不可借审批替换目标、来源、权限或另一工作身份。
        """
        check(key(rid) and type(accept) is bool, "arguments")
        with self.store.lock:
            self._reconcile()
            with catalog(self.store, write=True) as db:
                row = db.execute("SELECT state,stamp,sid,job,action,draft FROM requests WHERE id=?", (rid,)).fetchone()
                check(row and row[1] == stamp, "stale_snapshot")
                state, _, sid, job, action, draft = row
                if state != "pending":
                    return dict(id=rid, status=state)
                if not accept:
                    db.execute("UPDATE requests SET state='rejected',actor='human',draft=NULL WHERE id=?", (rid,))
                    _audit(db, "reject", rid)
                    return dict(id=rid, status="rejected")
                current = db.execute("SELECT j.name FROM jobs j JOIN conversations c ON j.id=c.job "
                                     "WHERE c.id=? AND j.id=?", (sid, job)).fetchone()
                check(current, "stale_snapshot")
            data = loads(draft)
            check(stamp == digest([rid, data]), "integrity")
            if edits is not None:
                check(type(edits) is dict and edits.keys() <= {"title", "content"} and action != "forget", "arguments")
                data.update(edits)
            now = datetime.now(UTC)
            who = Context(sid, job, current[0], "approval")
            self._sync()
            _, _, changes, head = _prepare(self.engine, who, action, data, now, rid)
            with catalog(self.store, write=True) as db:
                db.execute("UPDATE requests SET state='publishing',actor=? WHERE id=?",
                           ("edited" if edits else "approved", rid))
            self._publish(rid, changes, head, now)
            return dict(status="saved", id=rid)

    def batch(self, items: list, accept: bool) -> list:
        """功能名：集中处理勾选项。适用条件：非空的本机明确选择。
        子功能：逐项复核独立提交，保留失败原因及未处理项目。不适用条件：不宣称跨项原子提交。
        """
        check(type(items) is list and 0 < len(items) <= 100 and type(accept) is bool, "selection")
        results = []
        for item in items:
            try:
                results.append(self.decide(item["id"], item["stamp"], accept, item.get("edits")))
            except Rejected as exc:
                results.append(dict(id=item["id"], status="blocked", reason=str(exc)))
        return results

    def local(self, command: str, data: dict):
        """功能名：处理本机工作台操作。适用条件：已核验来源和工作台会话标记。
        子功能：分派开关、待批查询、审批、会话停用、身份修正和本机助手接入。不适用条件：不接受任意方法、路径或启动命令。
        """
        check(type(data) is dict, "arguments")
        if command == "dashboard" and not data:
            return self.dashboard()
        if command == "pending" and data.keys() <= {"since"}:
            return self.pending(**data)
        if command == "work_index" and set(data) == {"head"}:
            with self.store.lock:
                log = self.store.read()
                check(log.head == data["head"], "stale_snapshot")
                return {rid: dict(job=route.job or "desktop", name=route.name)
                        for rid, route in routes(self.store, log).items()}
        if command == "switch":
            return self.switch(**data)
        if command == "batch":
            return self.batch(**data)
        if command == "revoke" and set(data) == {"sid", "expected"}:
            revoke(self.store, **data)
            return {"status": "revoked"}
        if command == "correct":
            correct_job(self.store, **data)
            return {"status": "corrected"}
        if command == "assistant":
            return setup(self.store.path.parent, data)
        if command == "config" and set(data) == {"style"}:
            return {"text": configuration(self.store.path.parent, data["style"])}
        raise Rejected("operation")

    def pending(self, since: str | None = None) -> dict:
        """功能名：刷新本机待批列表。适用条件：工作台已检查会话、配置和暂停状态。
        子功能：侧栏只计数，列表按编号、草稿摘要和会话有效性检查变化，只有变化时取原文。
        不适用条件：不按时间或数量推测内容相同，不产生批准或修改权限。
        """
        check(since is None or (type(since) is str and len(since) in (0, 64)), "arguments")
        with self.store.lock:
            if since == "":
                self._reconcile()
            with catalog(self.store) as db:
                if since is None:
                    return dict(count=db.execute("SELECT COUNT(*) FROM requests WHERE state='pending'").fetchone()[0])
                entries = db.execute(
                    "SELECT r.id,r.stamp,NOT EXISTS(SELECT 1 FROM conversations c WHERE c.id=r.sid AND c.job=r.job) "
                    "FROM requests r WHERE state='pending' ORDER BY r.created,r.rowid").fetchall()
            version = digest(entries)
            result = dict(count=len(entries), version=version)
            if version != since:
                result["pending"] = self._cards() if entries else []
                check(len(result["pending"]) == len(entries), "integrity")
            return result

    def _cards(self, view=None) -> list[dict]:
        """功能名：组装待批准的卡片。适用条件：持有同一实例锁，首页或列表读取变更。
        子功能：逐条核对草稿，按需读取现行原文和提炼依据。不适用条件：不能用卡片替代批准时的重验。
        """
        with catalog(self.store) as db:
            rows = db.execute("SELECT r.id,r.stamp,j.name,r.area,r.action,r.draft,"
                              "NOT EXISTS(SELECT 1 FROM conversations c WHERE c.id=r.sid AND c.job=r.job) "
                              "FROM requests r "
                              "JOIN jobs j ON j.id=r.job WHERE state='pending' ORDER BY r.created,r.rowid").fetchall()
        pending = []
        for rid, stamp, name, area, action, raw, inactive in rows:
            data = loads(raw)
            check(digest([rid, data]) == stamp, "integrity")
            refs = data.get("basis", data.get("merge", []))
            if view is None and ("target" in data or refs):
                now = datetime.now(UTC)
                view = self.engine.snapshot(Horizon(now, now))
            live = view.live if view is not None else {}
            old = live.get(data.get("target"))
            basis = [dict(id=k, title=live[k].title, content=live[k].body) for k in refs if k in live]
            pending.append(dict(id=rid, stamp=stamp, task=name, area=area, action=action, data=data,
                                inactive=bool(inactive),
                                before=dict(title=old.title, content=old.body) if old else None, sources=basis))
        return pending

    def dashboard(self) -> dict:
        """功能名：取得本机工作与待办。适用条件：仅在已核对来源的工作台。
        子功能：读取真实现行版、原文、依据、匹配原因和操作人。不适用条件：不向 MCP 枚举待办。
        """
        with self.store.lock:
            self._reconcile()
            now = datetime.now(UTC)
            view = self.engine.snapshot(Horizon(now, now))
            assigned = routes(self.store, self.store.read())
            with catalog(self.store) as db:
                mode, rev = _mode(db)
                jobs = [dict(sid=sid, job=job, name=name, reason=reason, created=at)
                        for sid, job, name, reason, at in db.execute(
                            "SELECT c.id,j.id,j.name,c.reason,c.created FROM conversations c "
                            "JOIN jobs j ON c.job=j.id WHERE length(c.id)=64 ORDER BY c.created DESC")]
                choices = [dict(job=job, name=name, created=created) for job, _, name, created in job_choices(db)]
                actors = dict(db.execute("SELECT id,actor FROM requests WHERE state='saved'"))
            # 没有本实例申请回执的历史原件可能来自旧助手，不能据此声称人工操作。
            check(all(actor in ("automatic", "approved", "edited") for actor in actors.values()), "integrity")
            check(all(k in actors for k in view.live if k.startswith("ai.")), "integrity")
            pending = self._cards(view)
            records = [dict(id=k, title=n.title, task=assigned[k].name, area=assigned[k].area,
                            actor=actors.get(k, "human" if assigned[k].sid else "local"),
                            part=n.part, time=view.editions[k].known.isoformat())
                       for k, n in view.live.items() if not view.editions[k].archived]
            return dict(mode=mode, revision=rev, conversations=jobs, choices=choices, pending=pending,
                        records=sorted(records, key=lambda r: r["time"], reverse=True))
