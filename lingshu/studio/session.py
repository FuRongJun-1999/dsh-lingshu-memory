"""Use-case adapter for one local operator. No filesystem paths, listeners or plugin names in data."""

from __future__ import annotations

from contextlib import contextmanager, nullcontext
from dataclasses import asdict
from datetime import date, datetime, time
from threading import RLock
from uuid import uuid4

from ..adapters.activity import ActivityStore
from ..adapters.navigation import Navigation
from ..adapters.release import VERSION, build_label
from ..adapters.shared_journal import SharedJournal, SharedWindow
from ..kernel import Engine, Horizon, Query, Scope, Selection, self_view
from ..kernel.ledger import canonical, change_from, loads, sequence
from ..kernel.model import Rejected, check, control_kind, key, parse_time
from ..plugins import catalog_actions, heat, heat_actions, work_records
from ..plugins._chat_budget import BUDGETS
from ..plugins.catalog import Catalog, CatalogIndex, checked
from ..plugins.catalog_records import Files, Filing, check_headings, file_change
from ..plugins.contact_records import NETWORK_KINDS as CONTACT_KINDS
from ..plugins.importance import ImpressionCache, Review, ValueCache
from ..plugins.search import PairBuckets
from ..plugins.learning import learn
from ..plugins.network import ContactIndex
from ..plugins.planning_rules import ZONE
from ..plugins.search import MATCH_MODES, builtins

_EXAMPLES = (
    "contact_example", "life_example", "planner_example", "event_example", "episode_example",
)


def public_id(id, visible):
    """功能名：隐藏视图以外的引用。适用条件：调用方已算出可展示的版本编号。
    子功能：可见时保留编号，其他情况返回空值。不适用条件：编号可见不代表正文可读。
    """
    return id if id in visible else None


def local_day(value, latest):
    """功能名：把日历日期转换为查阅截止时间。
    适用条件：请求使用本机日期，且已有当前时点。
    子功能：在当前时区取日末，今天按当前时刻截断。
    不适用条件：拒绝未来日期及支持年份以外的输入。
    """
    check(type(value) is str, "date")
    d = date.fromisoformat(value)
    check(1900 <= d.year <= 2199 and d <= latest.date(), "date")
    return min(datetime.combine(d, time.max, tzinfo=latest.tzinfo), latest)


def _card(row, view, review, readable):
    """功能名：为当前版本生成不含正文的索引卡。
    适用条件：行、评分、可见版本和可读集合来自同一视图。
    子功能：整理角色、时间、状态与论证路径，隐藏不可见的前身和反证引用。
    不适用条件：目录包含题名等本机元数据，不能直接作为对外正文或执行许可。
    """
    n = row.note
    proof = view.proofs.get(n.id)
    visible = view.editions.keys()

    def stamp(t):
        """功能名：统一卡片时间显示。适用条件：已有带时区的时间和查阅视图。
        子功能：换算到事实截止时区并保留偏移。不适用条件：不更改账本中的原始时点。
        """
        return t.astimezone(view.horizon.valid_at.tzinfo).isoformat()

    scores = review.scores
    score = asdict(scores[n.id]) if n.id in scores else None
    if score is not None:
        score["previous"] = public_id(score["previous"], visible)
    return {
        "id": n.id,
        "part": n.part,
        "kind": n.kind,
        "title": n.title,
        "event": n.event,
        "time": stamp(n.occurred),
        "known": stamp(row.known),
        "source": n.source,
        "role": n.role,
        "origin": n.origin,
        "archive_only": n.archive_only,
        "tags": n.tags,
        "revision": row.revision,
        "due": stamp(n.due) if n.due else None,
        "until": stamp(n.until) if n.until else None,
        "state": row.state,
        "archived": row.archived,
        "readable": n.id in readable,
        "score": score,
        "complete": n.complete,
        "prior": public_id(row.predecessor, visible),
        "override_of": public_id(row.override_of, visible),
        "subject": row.subject,
        "can_override": (
            n.part == "contacts"
            and n.kind == "preference"
            and row.override_of is None
            and n.root
            and n.complete
            and not n.against
            and not row.archived
            and row.state in ("live", "overridden")
        ),
        "belief": proof.belief if proof else "unknown",
        "use": proof.use if proof else row.state,
        "paths": [
            {
                "state": p.state,
                "refs": [public_id(k, visible) for k in p.refs],
                "readable": p.state == "clear" and all(k in readable for k in p.refs),
            }
            for p in proof.routes
        ]
        if proof
        else [],
        "against": [k for k in n.against if k in visible],
        "objections": [public_id(k, visible) for k in proof.objections]
        if proof
        else [],
    }


def _wire(x):
    """功能名：生成适合传输的普通数据。适用条件：已筛选的结果为数据类实例。
    子功能：按内核格式转换日期和嵌套结构。不适用条件：不负责过滤字段或决定读取范围。
    """
    return loads(canonical(asdict(x)))


class Session:
    """配置仅在当前工作台内生效，材料变更统一交账本提交。"""

    def __init__(self, store, *, demo=False, registry=None, clock=None, review_resolver=None, persona=None):
        """功能名：在已选存储上建立独立的工作台会话。
        适用条件：宿主先绑定账本，可选传入检索器、时钟和复核来源。
        子功能：建立部件表、实例锁、索引、配置和回执，只为专用内存练习库装入示例。
        不适用条件：练习不接收正式复核来源，创建会话本身不认证使用者。
        """
        check(type(demo) is bool, "configuration")
        if demo:
            from ..adapters.journal import MemoryStore

            check(type(store) is MemoryStore and store.scope.project == "example", "practice_store")
        check(review_resolver is None or (not demo and callable(review_resolver)), "review_provider")
        check(persona is None or (not demo and persona.store is store), "scope")
        self.persona = persona
        self._review_resolver = review_resolver
        self.store = store
        self.navigation = Navigation(store, demo)
        self.demo = demo
        self._builtin_search = registry is None
        self.searches = (
            {mode: builtins(mode) for mode in MATCH_MODES}
            if registry is None
            else {"related": registry}
        )
        self.catalog = self.searches["related"]
        self.clock = clock if clock is not None else lambda: datetime.now(ZONE)
        self._lock = RLock()
        self._personas = None
        self.backup_request = None
        self._member_name = None
        self._selected = None
        self._contacts = ContactIndex()
        self._directory_index = CatalogIndex()
        self._shared_window = SharedWindow()
        self._impressions = ImpressionCache()
        self._event_values = ValueCache()
        self._pairs = PairBuckets()
        self._activity_store = ActivityStore(store)
        self._tickets = {}
        self.paused = False
        self.chat_level = "low"
        self.enabled = tuple(self.catalog.readers)
        self.config = uuid4().hex
        if self.persona is not None:
            self.paused, self.enabled, self._settings_revision = self.persona.settings()
            from ..adapters.notifications import start
            from ..adapters import portrait_index
            start(store)
            portrait_index.schedule(self.persona)
        self._loaded_examples: set[str] = set()
        self._start = self.clock()
        if demo:
            from ..demo import seed

            seed(self.engine(), self._start.date())

    def close_background(self):
        """功能名：关闭工作台持有的后台任务。适用条件：工作台关停或端口绑定失败。
        子功能：等待本会话和选中人格的整理线程释放文件，关闭独立的 DSH 网页。不适用条件：不停止日常助手或其他服务。
        """
        from ..adapters import portrait_index

        with self._lock:
            portrait_index.stop(self.persona)
            if self._selected is not None:
                self._selected.close_background()
            if self._personas is not None:
                while self._personas.webs:
                    self._personas.webs.popitem()[1].close()

    @classmethod
    def practice(cls, clock=None):
        """功能名：打开练习工作台。适用条件：用户明确选择练习。
        子功能：创建专用内存范围并按给定时钟播种示例。不适用条件：不关联本机文件库。
        """
        from ..adapters.journal import MemoryStore

        return cls(MemoryStore(Scope("example", "local")), demo=True, clock=clock)

    def now(self):
        """功能名：取得本轮查阅时间。适用条件：会话时钟可用。
        子功能：练习保证能看到当天晚间示例并按实际间隔推进，正式资料沿用时钟。
        不适用条件：不据此推算使用者所在地。
        """
        now = self.clock()
        if self.demo:
            # 练习包含当晚十点的报告，日常材料沿用宿主时钟。
            end = datetime.combine(self._start.date(), time(22, 5), tzinfo=ZONE)
            return max(now, end + (now - self._start))
        return now

    def engine(self, mode="related", *, filings=None):
        """功能名：按查询装配检索器。适用条件：模式已启用。
        子功能：仅在本次内置关联查询中绑定可读编目。不适用条件：不替换外部检索器。
        """
        check(type(mode) is str and mode in self.searches, "match_mode")
        registry = self.searches[mode]
        if self._builtin_search and filings:
            registry = builtins(mode, filings=filings)
        return Engine(
            self.store,
            self.store.scope,
            registry.subset(self.enabled),
            paused=self.paused,
        )

    def summary(self, *, instant=None):
        """功能名：列出当前工作台能使用的部件和管理入口。
        适用条件：本机工作台持有经过选择的部件表。
        子功能：检查经验复盘、经历核对、工作现场、日程入口、笔记和交接核对能力，过滤普通录入不能选择的控制种类。
        不适用条件：不从同名部件推断功能齐全，不代表宿主正在读取。
        """
        events = (
            not self.paused
            and "diary" in self.enabled
            and {"event_link", "message"} <= set(self.catalog.readers["diary"].kinds)
        )
        example = (
            events
            and self.demo
            and "library" in self.enabled
            and "goal" in self.catalog.readers["library"].kinds
        )
        next_phase = None
        if example:
            from ..plugins.event_example import PHASES

            next_phase = next(
                (p for p in PHASES if "event_" + p not in self._loaded_examples), None
            )
        label = self._member_name
        if self.persona is not None and not self.paused and not label:
            from ..adapters.persona_catalog import active_profile, suggested
            label = suggested(active_profile(self.store)["prompt"])
        return {
            "config": self.config,
            "release": VERSION,
            "build_label": build_label(),
            **({"persona": True, "persona_name": label if not self.paused else None}
               if self.persona is not None else {}),
            "navigation": self.navigation.view(),
            "upgrade_required": not getattr(self.store, "markdown", True),
            "privacy_notice": " ".join(filter(None, (
                getattr(self.store, "privacy_notice", ""),
                "" if getattr(self.store, "markdown", True) else
                "旧格式仅可查阅，搜索历史仅在本次会话保留。请先整目录备份，再在副本上使用 lingshu1 originals personal plan。",
            ))),
            "events": events,
            "event_example": next_phase,
            "experience": not self.paused and "library" in self.enabled
            and {"retrospect", "nomination"} <= set(self.catalog.readers["library"].kinds),
            "self_view": not self.paused and (self.persona is not None or "library" in self.enabled
            and "self_pin" in self.catalog.readers["library"].kinds),
            "paused": self.paused,
            "chat_level": self.chat_level,
            "chat_limits": dict(BUDGETS),
            "episodes": not self.paused
            and "diary" in self.enabled
            and "episode" in self.catalog.readers["diary"].kinds,
            "working": not self.paused
            and "library" in self.enabled
            and {"workpoint", "schedule", "goal"}
            <= set(self.catalog.readers["library"].kinds),
            "planner": not self.paused
            and any(
                k in ("library", "diary", "contacts")
                and "schedule" in self.catalog.readers[k].kinds
                for k in self.enabled
            ),
            "episode_example": self.demo
            and not self.paused
            and {"library", "diary", "contacts"} <= set(self.enabled)
            and "episode_example" not in self._loaded_examples,
            "planner_example": self.demo
            and not self.paused
            and {"library", "diary", "contacts"} <= set(self.enabled)
            and "planner_example" not in self._loaded_examples,
            "checklist": not self.paused
            and "library" in self.enabled
            and "checklist" in self.catalog.readers["library"].kinds,
            "notebook": not self.paused
            and "library" in self.enabled
            and "excerpt" in self.catalog.readers["library"].kinds,
            "demo": self.demo,
            "network": not self.paused
            and "contacts" in self.enabled
            and all(k in self.catalog.readers["contacts"].kinds for k in CONTACT_KINDS),
            "life": not self.paused
            and "contacts" in self.enabled
            and all(
                k in self.catalog.readers["contacts"].kinds
                for k in (*CONTACT_KINDS, "experience")
            ),
            "now": (self.now() if instant is None else instant).isoformat(),
            "scope": asdict(self.store.scope),
            "match_modes": tuple(self.searches),
            "plugins": [
                {
                    "id": k,
                    "label": v.label,
                    "kinds": tuple(
                        kind for kind in v.kinds if not control_kind(k, kind)
                    ),
                    "labels": dict(getattr(v, "kind_labels", ())),
                    "enabled": k in self.enabled,
                    "filing": "filing" in v.kinds,
                }
                for k, v in self.catalog.readers.items()
            ],
        }

    def _horizon(self, args, now):
        """功能名：装配查询的双时间和对象。
        适用条件：请求已给出操作名，调用方固定了本轮当前时间。
        子功能：分别约束事实和获知日期，只在支持对象筛选的操作传递对象。
        不适用条件：对象筛选不能替代读取资格。
        """
        valid = local_day(args.get("at", str(now.date())), now)
        known = local_day(args.get("known", str(now.date())), now)
        subject = (
            args.get("subject")
            if args["op"] in ("detail", "state", "omit", "find", "reading")
            else None
        )
        return Horizon(valid, known, subject)

    def _shared_reads(self):
        """功能名：限定可复用的入口。适用条件：本机个人查阅。
        子功能：只接受共库原生存储和内置部件。不适用条件：外部查询实现、独立目录和限额读取。
        """
        return self._builtin_search and type(self.store) is SharedJournal

    @contextmanager
    def _read_view(self, horizon, now, *, base=None, delivery=None):
        """功能名：固定一次个人调阅。适用条件：查询、详情或历史。
        子功能：同一配置和双时间共用视图，先完成结果组装再复查版本与原件。
        不适用条件：写入、审批、复用授权或从网络接收快照。
        """
        if not self._shared_reads():
            engine = self.engine()
            view = engine.snapshot(horizon)
            yield view, self.request
            engine.validate(view)
            return

        with self._lock:
            if base is None:
                base = self.engine()
            base.check_active(self.store.scope)
            config = self.config
            with self.store._request_reader(self._shared_window) as reader:
                if not reader.same_binding:
                    self._impressions = ImpressionCache()
                    self._event_values = ValueCache()
                    self._pairs = PairBuckets()
                    self._directory_index.clear()
                engine = base._for_search(reader)
                view = engine.snapshot(horizon)

                def inspect(args):
                    """功能名：在已选视图内执行。适用条件：本轮内置查找或详情。
                    子功能：核对配置和账本版本后走原有查询逻辑。不适用条件：再次分派其他操作。
                    """
                    op = args["op"]
                    check(op in ("find", "detail"), "request")
                    check(args.get("config") == config, "stale_settings")
                    check(args.get("head") == view.head, "stale_snapshot")
                    engine.validate(view)
                    return self._inspect(args, op, engine, view, horizon, now)

                yield view, inspect
                if delivery:
                    reader.certify(view, delivery)
                check(self.store is reader.store and config == self.config, "stale_settings")
                engine.validate(view)

    def request_json(self, payload: bytes) -> tuple[str | None, bytes]:
        """功能名：处理一份完整的工作台消息。
        适用条件：本机传输层已核验会话、来源及长度，交入完整的 UTF-8 字节。
        子功能：严格解码后分派一次，成功返回空错误和结果字节，失败仅返回原因码和空正文。
        不适用条件：不读取网络头，不回传系统异常文本，不在编码或写入失败后自行重试。
        """
        try:
            result = self.request(loads(payload.decode("utf-8")))
            return None, canonical(result).encode("utf-8")
        except Rejected as exc:
            return str(exc), b""
        except (TypeError, ValueError, KeyError, IndexError, OverflowError, RecursionError):
            return "invalid", b""
        except (OSError, RuntimeError):
            return "unavailable", b""

    def _refresh_settings(self):
        """功能名：同步其他窗口的暂停与部件设置。适用条件：当前实例已上锁。
        子功能：清除旧回执并换发页面配置编号，阻止旧预览继续提交。不适用条件：不改其他人格的设置。
        """
        if self.persona is None:
            return
        paused, names, revision = self.persona.settings()
        if revision != self._settings_revision:
            self.paused, self.enabled, self._settings_revision = paused, names, revision
            self.config = uuid4().hex
            self._tickets.clear()
            self._directory_index.clear()
            self._contacts.clear()

    def request(self, args):
        """功能名：选择独立人格并把本机工作台请求交给当前会话。
        适用条件：工作台已核对请求来源，普通请求沿用当前资料库的配置和时间限制。
        子功能：切换仅接受已登记的人格，重建会话索引与配置版本，其他请求由选中的会话处理。
        不适用条件：不从练习库或 MCP 切换人格，不接受旧标签页的过期写入。
        """
        with self._lock:
            selected=self._selected or self
            if type(args) is dict and args.get("op")=="instance" and args.get("command")=="personas":
                from ..adapters.personas import Directory
                from ..adapters.instance import open_instance
                check(self.persona is not None and set(args)=={"op","config","command","input"},"operation")
                payload = args["input"]
                check(type(payload) is dict, "arguments")
                # 双库分享由分享入口统一按实例顺序上锁，避免相反次序持有两把锁。
                # 浏览目录时会逐一重开其他库。不得持有当前库再以第二个句柄重入同一资料库。
                browse = payload.get("action") in ("list", "info", "open", "share_list", "launch", "backup_recheck", "backup_discard")
                with nullcontext() if browse else selected.store.lock:
                    prior = selected.config
                    selected._refresh_settings()
                    if self._personas is None:
                        self._personas = Directory(self.store, type(self.persona))
                    if selected.config != prior:
                        self._personas.offers.clear()
                    check(args["config"] == selected.config, "stale_settings")
                    action = payload.get("action")
                    check(not selected.paused or action in ("list", "info", "open", "connections", "detach",
                            "history", "export_account", "export_portable", "restore_file"), "paused")
                    if action in ("backup_status", "backup_cancel", "backup_show"):
                        check(set(payload) == ({"action"} if action == "backup_status" else {"action", "id"}), "arguments")
                        if self.backup_request is None and action == "backup_status":
                            from ..adapters.backup_jobs import previous
                            return previous(selected.store.scope.owner)
                        check(self.backup_request is not None, "backup_desktop")
                        return self.backup_request(action, self._personas, selected.store, None, key=payload.get("id"))
                    if action in ("restore", "backup") and self.backup_request is not None:
                        check(not self.backup_request("backup_status", self._personas, selected.store, None).get("active"),
                              "backup_busy")
                    if action in ("export_account", "export_portable", "restore_file", "migrate", "review_copy"):
                        check(set(payload) == {"action"}, "arguments")
                        check(self.backup_request is not None, "backup_desktop")

                        def valid():
                            """功能名：在文件选择前后复验来源。适用条件：待处理的桌面请求。
                            子功能：核对人格、配置与暂停。不适用条件：不在持锁时等待用户。
                            """
                            with self._lock, selected.store.lock:
                                selected._refresh_settings()
                                return (self._selected or self) is selected and selected.config == prior

                        return self.backup_request(action, self._personas, selected.store, valid)
                    if action in ("share", "share_preview"):
                        from ..adapters import persona_share
                        revision = selected._settings_revision
                    else:
                        result = self._personas.request(selected.store, payload)
                if action in ("share", "share_preview"):
                    return persona_share.request(self._personas, selected.store, payload, expected=revision)
                if "open" in result:
                    store=self._personas.get(result["open"])
                    if result.get("restored"):
                        store=open_instance(store.path.parent)
                        if store.scope.owner==self._personas.anchor.scope.owner:
                            self._personas.anchor=store
                    self._personas.offers.clear()
                    label = (None if store.scope.owner == self._personas.anchor.scope.owner
                             else self._personas.member(store.scope.owner)["name"])
                    from ..adapters import portrait_index

                    next_session = Session(store,persona=self._personas.owner_for(store),clock=self.clock)
                    portrait_index.stop(selected.persona)
                    self._selected = next_session
                    self._selected._member_name = label
                return result
            return selected._request(args)

    def _request(self, args):
        """功能名：按会话设置和时点分派本机请求。
        适用条件：已选择当前资料库和可用部件。
        子功能：检查暂停、配置与时间，换配置时清理旧搜索回执，复盘只受理当前事项。
        不适用条件：不允许正式空间加载示例，也不允许回看时提交排期。
        """
        with self._lock, (self.store.lock if self.persona is not None else nullcontext()):
            self._refresh_settings()
            check(type(args) is dict and type(args.get("op")) is str, "request")
            op = args["op"]
            if op in (
                "configure",
                "write",
                *_EXAMPLES,
                "catalog_edit",
                self_view.CONFIRM,
                "experience_edit",
                "work",
                "state",
            ):
                self._contacts.clear()
                if op != "state":
                    self._directory_index.clear()
            if self.paused and self.persona is not None:
                if op == "instance" and set(args) == {"op", "config", "command", "input"}:
                    check(args["config"] == self.config, "stale_settings")
                    if args["command"] == "paused_view":
                        return self.persona.paused_view(args["input"])
                    if (args["command"] == "assistant" and type(args["input"]) is dict
                            and args["input"].get("action") in ("status", "disconnect")):
                        return self.persona.local("assistant", args["input"])
                if op == "configure" and args.get("config") == self.config:
                    check(args.get("paused") is False, "paused")
                check(op in ("state", "configure", "pause_status"), "paused")
            if op == "navigation":
                check(set(args) == {"op", "config", "mode", "expected"}, "request")
                check(self.config == args["config"], "stale_settings")
                return self.navigation.choose(args["mode"], args["expected"])
            if op == "configure":
                check(
                    set(args) - {"chat_level"} == {"op", "config", "enabled", "paused"}
                    and self.config == args["config"],
                    "stale_settings",
                )
                names = sequence(args["enabled"])
                self.catalog.subset(names)
                check(type(args["paused"]) is bool, "paused")
                level = args.get("chat_level", self.chat_level)
                check(type(level) is str and level in BUDGETS, "budget")
                if self.persona is not None:
                    self._settings_revision = self.persona.configure(args["paused"], names, self._settings_revision)
                self.chat_level = level
                self.enabled = names
                self.paused = args["paused"]
                self.config = uuid4().hex
                self._tickets.clear()
                result = self.summary()
                if self.persona and self.persona.context_delayed:
                    result["refresh"] = "设置已保存，暂未通知 Codex。请重新打开 Codex 后开始新聊天。"
                return result
            if op == "pause_status":
                check(
                    self.persona is not None and set(args) == {"op", "config"}
                    and type(args["config"]) is str,
                    "request",
                )
                return {"paused": self.paused}
            if op == "state" and self.paused:
                return self.summary()
            if (
                op == "state" and args.get("initial") is True
                and set(args) == {"op", "initial"} and self._builtin_search
            ):
                # 普通首页和旧客户端仍请求完整视图。大库首次进入可先打开目录。
                open_directory = getattr(self.store, "opening_directory", None)
                try:
                    pending = open_directory() if open_directory else None
                except Rejected as exc:
                    if str(exc) != "stale_snapshot":
                        raise
                    # 外部写入后重新进入首页。下面按完整视图校验提交历史，不能继续展示旧目录。
                    pending = None
                if pending is not None and pending[1] >= 4096:
                    return {**self.summary(), "head": pending[0], "directory_changes": pending[1]}
            check(not self.paused, "paused")
            if op != "state":
                check(args.get("config") == self.config, "stale_settings")
            if op == "instance":
                check(self.persona is not None and set(args) == {"op", "config", "command", "input"}, "operation")
                return self.persona.local(args["command"], args["input"])
            if op == "clock":
                return {"now": self.now().isoformat()}
            if op == "hint":
                from framework.date_hint import date_hint

                what = date_hint(args["phrase"], self.now().date())
                return {
                    "status": what.status,
                    "options": [str(t.on) for t in what.options],
                }
            e = self.engine(args.get("mode", "related") if op == "find" else "related")
            if op in ("experience", "experience_edit"):
                from ..plugins.experience_actions import run

                check(set(args) == {"op", "config", "event", "params"}, "request")
                editable = getattr(self.store, "markdown", True)
                return run(e, args["event"], op, args["params"], self.now(), editable=editable)
            if op in self_view.ACTIONS:
                from ..plugins.self_view import run

                check(set(args) == {"op", "config", "event", "params"}, "request")
                editable = getattr(self.store, "markdown", True)
                return run(e, args["event"], op, args["params"], self.now(), editable=editable)
            if op == "write":
                return self._write(e, args)
            now = self.now()
            horizon = self._horizon(args, now)
            if op == "chat_preview":
                check(
                    set(args) == {"op", "head", "config", "event", "question"},
                    "request",
                )
                check("diary" in self.enabled, "disabled")
                event = args["event"]
                check(type(event) is str and 0 < len(event) <= 96, "request")
                view = e.snapshot(horizon)
                check(view.head == args["head"], "stale")
                notes = sorted(
                    (
                        view.live[k]
                        for k in view.readable(event)
                        if k in view.live
                        and view.live[k].event == event
                        and view.live[k].part == "diary"
                        and view.live[k].kind == "message"
                    ),
                    key=lambda n: (n.occurred, n.id),
                )
                from ..plugins.diary_recall import review_diary

                cap = BUDGETS[self.chat_level]
                try:
                    result = review_diary(
                        e,
                        e.scope,
                        event,
                        tuple(enumerate((n.id for n in notes), 1)),
                        args["question"],
                        horizon=horizon,
                        max_chars=cap,
                    )
                except ValueError as error:
                    raise Rejected("request") from error
                check(result.head == view.head, "stale")
                return {
                    "status": result.packet.status,
                    "prompt": result.packet.prompt,
                    "used": len(result.packet.prompt),
                    "limit": cap,
                    "sources": result.sources,
                    "omitted_format": result.omitted_format,
                }
            if op == "catalog_edit":
                check(horizon == Horizon(now, now), "historical")
                check(
                    set(args) - {"known", "at"}
                    == {"op", "config", "head", "token", "input"},
                    "request",
                )
                return catalog_actions.edit(
                    e,
                    token=args["token"],
                    data=args["input"],
                    now=now,
                    expected=args["head"],
                )
            if op in _EXAMPLES:
                check(horizon == Horizon(now, now), "request")
                return self._example(args, e, now)
            if op == "work":
                from ..workflow import run

                check(horizon == Horizon(now, now), "historical")
                result=run(e, args["input"], expected=args["head"], now=now)
                action=args["input"].get("action")
                if self.persona is not None and action in ("planner","work_tree"):
                    return self.persona.current_plans(action,result,now)
                return result
            if op == "find" and args.get("order", "all") != "all":
                check(
                    horizon == Horizon(now, now, horizon.subject)
                    and args.get("history") is False,
                    "historical",
                )
            if op in ("skill", "packet"):
                check(horizon == Horizon(now, now), "historical")
            if op == "reading":
                from ..plugins import reading

                request = reading.Request(
                    sequence(args["targets"]),
                    args["items"],
                    args["capacity"],
                    args.get("states", 2048),
                )
                if "picked" in args:
                    result, rows = reading.read_selected(
                        e,
                        request,
                        horizon,
                        expected=args["head"],
                        picked=sequence(args["picked"]),
                    )
                    return {**asdict(result), "originals": [asdict(n) for n in rows]}
                return asdict(reading.plan(e, request, horizon, expected=args["head"]))
            if op in ("bundle", "packet"):
                if op == "packet":
                    capacity = args["capacity"]
                    check(type(capacity) is int and 0 <= capacity <= 262144, "budget")
                    if not capacity:
                        return {
                            "status": "budget",
                            "source_state": "not_read",
                            "unfilled": [],
                        }
                reads = args["reads"]
                check(type(reads) is int and 0 <= reads <= 3, "budget")
                phrase = args["phrase"]
                from framework.review_bundle import Budget
                from ..plugins.handover import handover

                nodes, leaves = e.bundle(
                    handover(signed=args["signed"]),
                    Budget(reads, 4, 1, 2),
                    Query(phrase, 3, args["bytes"]),
                    horizon,
                    expected=args["head"],
                )
                if op == "packet":
                    missing = [
                        r.node
                        for r in nodes
                        if r.node in ("method", "run", "responsible") and not r.items
                    ]
                    source = {"source_state": nodes[0].state, "unfilled": missing}
                    picked = tuple(h.document.id for r in nodes for h in r.items)
                    if nodes[0].state == "blocked" or not picked:
                        return {"status": "blocked", **source}
                    check(picked == sequence(args["picked"]), "selection")
                    # A separate, requested read. Never use a previous delivery flag as presence.
                    from ..plugins.context import Request as ContextRequest, prepare

                    req = ContextRequest(
                        e.scope, phrase, picked, max_bytes=args["capacity"]
                    )
                    return {
                        **source,
                        **asdict(
                            prepare(e, req, now=self.now(), expected=args["head"])
                        ),
                    }
                return {
                    "nodes": [
                        {
                            "id": r.node,
                            "state": r.state,
                            "reads": r.reads,
                            "hits": [h.document.id for h in r.items],
                        }
                        for r in nodes
                    ],
                    "receipts": [
                        {
                            "part": p,
                            "status": r.status,
                            "cost": r.bytes_used,
                            "omitted": r.omitted,
                        }
                        for p, r in leaves
                    ],
                }
            # 排序、历史时点等前置条件已经核对。快照只改变查阅方式。
            if op in ("find", "detail") and self._shared_reads():
                with self._read_view(horizon, now, base=e) as (_, inspect):
                    return inspect(args)
            if self._builtin_search and (
                op in ("find", "state")
                or op == "heat"
                and type(args.get("input")) is dict
                and args["input"].get("action") in ("search", "inspect")
            ):
                e = e._for_search()
            view = e.snapshot(horizon)
            if op != "state":
                check(view.head == args.get("head"), "stale_snapshot")
            if op == "heat":
                result = self._heat(args, view, horizon, now, e._probe)
            else:
                result = self._inspect(args, op, e, view, horizon, now)
            # 全景要展示所有条目。只在交付前整库核验一次，不能使用搜索端口的局部核对。
            validator = self.engine() if op == "state" and e._probe is not None else e
            validator.validate(view)
            return result

    def _write(self, engine, args):
        """功能名：提交用户明确确认的原件与可选编目。
        适用条件：当前会话已核对配置，提交的登记内容固定，不依赖重建旧材料。
        子功能：把编目与原件合为一批，以同一次取时核对当前条件并提交，按原令牌接收回执。
        不适用条件：不允许用户直接构造控制记录，不把重试回执当作重新读取的授权。
        """
        check(
            set(args) - {"filing", "auto_file"}
            == {"op", "config", "expected", "token", "change"},
            "request",
        )
        c = change_from(args["change"])
        check(not c.note or c.note.role != "control", "control")
        changes = (c,)
        auto = args.get("auto_file", False)
        check(type(auto) is bool, "request")
        if "filing" in args or auto:
            check(c.note is not None, "filing")
            filing = Filing.from_data(args.get("filing", {}))
            if auto:
                from ..plugins.auto_filing import complete_filing

                filing = complete_filing(c.note, filing)
            if filing != Filing() or "filing" in args:
                changes += (file_change(engine.scope, args["token"], c.note, filing),)

        def check_current(base):
            """功能名：复核本次登记的分类、引用与发生时刻。
            适用条件：账本仍处于用户提交的预期版本。
            子功能：用同一份历史比对分类含义和启用范围内的目标与依据，拒绝未来观察。
            不适用条件：不直接读取其他快照，不处理旧回执的内容冲突。
            """
            if "filing" in args:
                check_headings(base.ledger, filing)
            allowed = base.view.editions.keys()
            check(c.target is None or c.target in allowed, "missing_target")
            if c.note:
                check(c.note.references <= allowed, "missing_reference")
                check(c.note.occurred <= base.known, "future_observation")

        result = engine.submit(
            changes,
            expected=args["expected"],
            token=args["token"],
            known=self.now(),
            check_current=check_current,
        )
        return asdict(result)

    def _example(self, args, engine, now):
        """功能名：按用户选择加载一组练习材料。
        适用条件：已核对当前配置和查阅时点，且确为内存练习会话。
        子功能：核对动作、参数和事件进度后再加载对应脚本，成功后才登记练习步骤。
        不适用条件：正式会话不装入示例，不从输入拼接导入位置。
        """
        op = args["op"]
        check(self.demo and op in _EXAMPLES, "request")
        fields = {"op", "config", "head", "token"}
        check(set(args) == (fields | {"phase"} if op == "event_example" else fields), "request")
        options = {"expected": args["head"], "token": args["token"], "now": now}
        marker = op
        if op == "event_example":
            phase = args.get("phase")
            check(
                type(phase) is str
                and self.summary(instant=now)["event_example"] == phase,
                "request",
            )
            from ..plugins.event_example import load_example

            options["phase"] = phase
            marker = "event_" + phase
        elif op == "episode_example":
            from ..plugins.episode_example import load_example
        elif op == "planner_example":
            from ..plugins.planner_example import load_example
        elif op == "contact_example":
            from ..plugins.contact_example import load_example
        elif op == "life_example":
            from ..plugins.life_example import load_example
        else:
            raise Rejected("request")
        result = load_example(engine, **options)
        self._loaded_examples.add(marker)
        return result if op == "episode_example" else asdict(result)

    def _activity(self, view):
        """功能名：打开本次工作台可用的搜索记录。
        适用条件：宿主已绑定当前时点和资料库。
        子功能：读取独立版本、校验结构，损坏时让热层单独退出。
        不适用条件：不允许把错误解释成一份可以覆盖的空历史。
        """
        try:
            state, version = self._activity_store.read(view.head)
            heat_actions.validate(state)
            return state, version
        except (
            ValueError,
            OSError,
            TypeError,
            KeyError,
            RuntimeError,
            OverflowError,
        ) as exc:
            if isinstance(exc, Rejected) and str(exc) == "stale_snapshot":
                raise
            raise Rejected("heat_data") from exc

    def _heat_status(self, view, state=None):
        """功能名：提供开关状态。
        适用条件：当前视图需要判断能否记录或按使用调序。
        子功能：返回开关版本和存储类型，异常时允许基础检索独立工作。
        不适用条件：不向普通首页附带查询词或原件使用情况。
        """
        persistent = self._activity_store.path is not None
        if state is None:
            try:
                state, _ = self._activity(view)
            except Rejected as exc:
                if str(exc) != "heat_data":
                    raise
                return {"available": False, "enabled": False, "persistent": persistent}
        return {
            "available": True,
            "enabled": state["enabled"],
            "epoch": state["epoch"],
            "persistent": persistent,
        }

    def _heat(self, args, view, horizon, now, port=None):
        """功能名：把搜索和使用反馈接到独立热层。
        适用条件：当前工作台处于今日，身份、部件组合和账本版本已经核对。
        子功能：区分明确提交与页面重绘，以短期回执约束反馈，保存前校验双版本。
        不适用条件：不改变普通搜索、历史查询、宿主查证或事实账本的行为。
        """
        check(horizon == Horizon(now, now), "historical")
        check(
            set(args) <= {"op", "config", "head", "at", "known", "input"},
            "heat_request",
        )
        inp = args.get("input")
        state, version = self._activity(view)
        action = heat_actions.request(state, inp)
        rows = heat.visible(view, state["rows"], now)
        if action == "inspect":
            if port is not None:
                # 反馈可关联多条记录；显示历史前同时复核关联的原件和依据。
                port.certify(view, {k for row in rows for k in row["marks"]})
            return {**self._heat_status(view, state), **heat.report(view, rows, now)}
        response = None
        pending = None
        changed = True
        state["rows"] = heat_actions.recent(state["rows"], now)
        if action in heat_actions.MANAGE:
            heat_actions.manage(state, inp, rows, uuid4().hex)
        elif action == "touch":
            changed = heat_actions.touch(state, view, now, inp)
        elif action == "search":
            q = heat.recipe(inp["query"])
            engine = self.engine(q["mode"])
            if port is not None:
                engine = engine._for_search(port)
            response = self._inspect(
                {**q, "history": False},
                "find",
                engine,
                view,
                horizon,
                now,
                heat_options=(rows, q) if inp["warm"] else None,
            )
            engine.validate(view)
            token = inp["token"]
            response.update(ticket=token, outcome=heat.classify(response, q, view))
            if token is None:
                return response
            prior = next((r for r in state["rows"] if r["id"] == token), None)
            if prior:
                receipt = self._tickets.get(token)
                check(
                    receipt
                    and receipt[:3] == (view.head, self.config, state["epoch"])
                    and prior["query"] == q
                    and prior in rows
                    and now - parse_time(prior["at"]) < heat_actions.LIFETIME,
                    "token_conflict",
                )
                return response
            eligible = heat_actions.search(state, view, now, token, q, response)
            pending = (token, (view.head, self.config, state["epoch"], eligible))
        else:
            receipt = self._tickets.get(inp["ticket"])
            check(
                receipt and receipt[:3] == (view.head, self.config, state["epoch"]),
                "heat_ticket",
            )
            heat_actions.feedback(view, now, inp, rows, receipt[3])
            if action == "feedback":
                row = next(r for r in rows if r["id"] == inp["ticket"])
                response = {"kept": row["marks"][inp["target"]]["kind"]}
        if changed:
            heat_actions.validate(state)
            self._activity_store.write(state, head=view.head, expected=version)
        if pending:
            if len(self._tickets) >= 32:
                self._tickets.pop(next(iter(self._tickets)))
            self._tickets[pending[0]] = pending[1]
        elif action in heat_actions.MANAGE:
            self._tickets.clear()
        return response if response is not None else self._heat_status(view, state)

    def _contact_index(self,horizon,now,history=False):
        """功能名：选择人物归属。适用条件：当前版、历史回看和非人格工作台。
        子功能：当前版关系网、目录和筛选使用同一人物归属。不适用条件：历史不提前应用今天的整理。
        """
        if self.persona and not history and horizon==Horizon(now,now):
            return self.persona.contact_index(self._contacts)
        return self._contacts

    def _inspect(self, args, op, e, view, horizon, now, *, heat_options=None):
        """功能名：把当前可见条目和功能状态交给本机页面。
        适用条件：工作台已核对配置、快照与查看时点。
        子功能：分派只读视图，仅在当前时点提示是否有固定工作位置，说明内容另按需调阅。
        不适用条件：不能从入口提示推断任务仍适用，也不允许回看时续写当前任务。
        """
        if op == "catalog":
            check(
                set(args)
                <= {"op", "config", "at", "known", "head", "history", "filters"},
                "request",
            )
            filters = args.get("filters", {})
            catalog = Catalog(
                view,
                history=args.get("history", False),
                index=self._contact_index(horizon,now,args.get("history")),
                cache=self._directory_index,
            )
            return {
                **catalog.browse(filters),
                "catalog": self._directory(catalog, filters, horizon, now),
            }
        if op == "contact_read":
            from ..plugins.contact_actions import read

            return read(view, args["input"], index=self._contact_index(horizon,now))
        if op == "skill":
            method = next(
                (
                    s
                    for s in learn(view)
                    if s.name == args["name"] and s.version == args["version"]
                ),
                None,
            )
            check(method is not None, "unknown_method")
            status, gaps = method.inspect(
                args["values"],
                version=args["version"],
                engine=e,
                view=view,
                now=horizon.valid_at,
            )
            return {"status": status, "gaps": gaps}
        if op == "find":
            check(
                set(args)
                <= {
                    "op",
                    "head",
                    "config",
                    "at",
                    "known",
                    "subject",
                    "mode",
                    "order",
                    "phrase",
                    "history",
                    "limit",
                    "bytes",
                    "filters",
                    "preview",
                },
                "request",
            )
            filters = args.get("filters")
            if "filters" in args:
                checked(filters)
            order = args.get("order", "all")
            check(order in ("all", "verified", "attention"), "query")
            query = Query(
                args["phrase"],
                args.get("limit", 50),
                args.get("bytes", 262144),
                inspect=order == "all",
                history=args["history"],
            )
            if "preview" in args:
                check(
                    args["preview"] is True and e._probe is not None and not self._shared_reads()
                    and order == "verified" and not query.history and filters is None
                    and horizon == Horizon(now, now)
                    and 0 < query.limit <= 6 and 2 <= query.max_bytes <= 8192,
                    "request",
                )
            scoped = (
                e.focus(view, query.phrase) if query.limit and query.max_bytes else view
            )
            catalog = (
                Catalog(
                    scoped or view,
                    history=query.history,
                    index=self._contact_index(horizon,now,query.history),
                    cache=self._directory_index,
                )
                if filters is not None
                else None
            )
            directory = (
                {"catalog": self._directory(catalog, filters, horizon, now)}
                if catalog
                else {}
            )
            if scoped is None:
                e._certify(view, ())
                return {
                    **directory,
                    "ranked": 0,
                    "ids": [],
                    "omitted": 0,
                    "failed": [],
                    "ambiguous": True,
                    "review_limited": False,
                    "review_outside": False,
                    "matched": 0,
                    "weak": 0,
                    "duplicates": 0,
                    "disputed": False,
                    "evidence_count": 0,
                    "subject": None,
                    "flags": {},
                }
            view = scoped
            selection = catalog.select(filters) if catalog else None
            current_info, labels = {}, {}
            if (self.persona is not None and self._builtin_search and not query.history
                    and horizon.valid_at == horizon.known_by == now):
                current_info, labels, excluded = self.persona.desk_search(view)
                if excluded:
                    pool = selection.ids if selection else frozenset(view.editions)
                    selection = Selection(view, pool - excluded)
            # Dispatch only to readers with a selected edition. Each actual reader
            # keeps both version checks, and request() validates even the empty case.
            parts = self.enabled
            if catalog is not None and selection is not None:
                present = {
                    p
                    for p, ids in catalog.postings["part"].items()
                    if not selection.ids.isdisjoint(ids)
                }
                parts = tuple(p for p in self.enabled if p in present)
            filings = None
            related = self._builtin_search and args.get("mode", "related") == "related"
            if (
                related
                and order == "all"
                and query.phrase
                and not query.history
                and query.limit
                and query.max_bytes
                and view.controls
            ):
                allowed = view.readable()
                if selection is not None:
                    filings = {
                        k: f
                        for k, f in catalog.files.items()
                        if k in allowed and k in selection.ids
                    }
                else:
                    filings = Files(view, allowed=allowed).items
            buckets = None
            if related and not labels and self._shared_reads() and e._probe is not None:
                buckets = self._pairs.bind(view.editions)
            if filings or buckets is not None or labels:
                registry = builtins(
                    args.get("mode", "related"), filings=filings or None,
                    _projected=e._probe is not None, _buckets=buckets, _labels=labels or None
                )
                ranked = Engine(e.store, e.scope, registry.subset(self.enabled))
                e = ranked if e._probe is None else ranked._for_search(e._probe)
            results = [(p, e.in_view(p, query, view, within=selection)) for p in parts]
            e._certify(view, (r for _, r in results))
            hits = [h for p, r in results for h in r.hits]
            hits.sort(key=lambda h: (h.use == "candidate", -h.score))
            # Rank a disputed set by its best match and keep the visible
            # members adjacent even when they have different lexical scores.
            units = {}
            for h in hits:
                k = h.document.id
                units.setdefault(view.disputes.get(k, k), []).append(k)
            group_ids = {
                k: i
                for i, group in enumerate(
                    (key for key in units if isinstance(key, frozenset)), start=1
                )
                for k in units[group]
            }
            ids = [k for unit in units.values() for k in unit]
            if order == "attention":
                from ..plugins.attention import order as rerank

                ids = [p.id for p in rerank(view, query.phrase, hits)]
            if heat_options:
                rows, demand = heat_options
                ids, boost = heat.rank(view, rows, demand, ids, hits, now)
                directory["boost"] = boost
            readable = view.readable()
            if args.get("preview"):
                # 只从本次原件核对通过的命中取原文，排除线索、争议及历史版本。
                ready = {h.document.id: h.document for h in hits if h.use == "ready"}
                previews = directory["previews"] = []
                # 预览数组按实际传输的紧凑 JSON 扣费，包含方括号、逗号与转义。
                remaining = query.max_bytes - 2
                for k in ids:
                    if k not in ready or k not in readable or k not in view.live:
                        continue
                    doc = ready[k]
                    if len(doc.body) > remaining:
                        continue
                    stamp = doc.occurred.astimezone(horizon.valid_at.tzinfo)
                    item = dict(
                        id=k, part=view.live[k].part, title=current_info.get(k, {}).get("title", doc.title),
                        body=doc.body, at=stamp.isoformat(),
                    )
                    cost = len(canonical(item).encode("utf8")) + bool(previews)
                    if cost > remaining:
                        continue
                    previews.append(item)
                    remaining -= cost
                    if len(previews) == query.limit:
                        break
            return {
                "ids": ids,
                **directory,
                "ranked": sum(r.ranked for _, r in results),
                "flags": {
                    h.document.id: {
                        "use": h.use,
                        "dispute": group_ids.get(h.document.id),
                        "belief": h.belief,
                        "state": view.editions[h.document.id].state,
                        "readable": h.document.id in readable and h.use == "ready",
                    }
                    for h in hits
                },
                "subject": view.horizon.subject,
                "ambiguous": False,
                "matched": sum(r.matched for p, r in results),
                "weak": sum(r.weak for p, r in results),
                "duplicates": sum(r.duplicates for p, r in results),
                "disputed": any(r.disputes for p, r in results),
                "review_limited": any(r.review_limited for p, r in results),
                "review_outside": any(r.review_outside for _, r in results),
                "evidence_count": len(
                    view.direct_sources(h.document.id for h in hits if h.use == "ready")
                ),
                "omitted": sum(r.omitted for p, r in results),
                "failed": [p for p, r in results if r.status == "invalid"],
            }
        if op == "detail":
            from ..plugins.trust import inspect_chain

            k = args["id"]
            check(key(k) and k in view.editions, "missing_target")
            row = view.editions[k]
            n = row.note
            if self._shared_reads() and e._probe is not None:
                review = Review(view, _cache=self._impressions, _event=n.event)
                required = {k, *review.by_event[n.event]}
                required.update(d.previous for d in review.scores.values() if d.previous)
                e._probe.certify(view, required)
            else:
                review = Review(view)
            return {
                "head": view.head,
                "card": _card(row, view, review, view.readable()),
                "trust": inspect_chain(view, k, now, self._review_resolver,
                                       args.get("inspect_review") is True),
                "notes": sum(
                    e.note.event == k
                    and e.note.kind == "excerpt"
                    and e.note.part == "library"
                    and e.state == "live"
                    and not e.archived
                    for e in view.controls
                )
                if horizon == Horizon(now, now, horizon.subject)
                else 0,
                "filing": asdict(Files(view, only=k).items.get(k, Filing())),
                "body": n.body,
                "utterance": row.utterance,
                "cost": asdict(n.cost),
                "feeling": asdict(n.feeling),
                "trial": asdict(n.trial) if n.trial else None,
                "impact": _wire(review.segment((k,))) if k in view.live else None,
                "episode": _wire(review.event(n.event)),
                "day_episode": _wire(
                    review.event(
                        n.event,
                        day=n.occurred.astimezone(horizon.valid_at.tzinfo).date(),
                    )
                ),
            }
        review = Review(view)
        if op == "omit":
            selected = sequence(args["ids"])
            check(len(selected) <= 4096 and all(key(k) for k in selected), "selection")
            return _wire(review.segment(selected))
        check(op == "state", "request")
        return self._home(review, now)

    def _home(self, review: Review, now: datetime) -> dict:
        """功能名：在一次读取内组装工作台首页。
        适用条件：持有人视图已生成，当前时刻与请求最初获取的时刻一致。
        子功能：当前页共用一次技能判定，历史页只读当时可见的候选，统一返回目录、日期和回顾。
        不适用条件：不加载写入工作流，不把历史投影当成当前待办或当前授权。
        """
        view = review.view
        horizon = view.horizon
        current = horizon == Horizon(now, now)
        readable = view.readable()
        if current:
            from ..plugins.followups import collect

            learned, followups = collect(view, include_candidates=True)
        else:
            learned = learn(view)
            followups = {"entries": [], "skills": []}
        cards=[_card(r,view,review,readable) for r in reversed(view.history)]
        contact_count = None
        if current and self.persona and not self.paused and "contacts" in self.enabled:
            contact_count = self.persona.contact_count(view)
            if contact_count is None:
                contact_count = "暂时无法统计"
        if self.persona is not None and cards:
            assignments=self.persona.local("work_index",dict(head=view.head))
            current_info = self.persona.desk_search(view)[0] if current else {}
            for card in cards:
                card["assignment"]=assignments[card["id"]]
                if card["id"] in current_info:
                    card["current_info"] = current_info[card["id"]]
        return {
            # 即使生成首页期间跨过午夜，页面时钟与快照仍使用同一次取时。
            **self.summary(instant=now),
            **({"contact_count": contact_count} if contact_count is not None else {}),
            "heat": self._heat_status(view) if current else None,
            "has_work": current
            and any(
                (r.note.part, r.note.kind) == work_records.KIND
                and r.state == "live"
                and not r.archived
                and r.note.title == work_records.TITLES["pin"]
                for r in view.controls
            ),
            # 两种练习可同时存在，已撤回的示例仍不能重新导入。
            "examples": sorted(
                {"life_example", "contact_example"} - self._loaded_examples
            )
            if self.demo
            and current
            and {"library", "diary", "contacts"} <= set(self.enabled)
            else [],
            "head": view.head,
            "at": str(horizon.valid_at.date()),
            "valid_at": horizon.valid_at.isoformat(),
            "known": str(horizon.known_by.date()),
            "records": cards,
            "skills": [asdict(s) for s in learned],
            "followups": followups,
            "day": _wire(review.day(horizon.valid_at.date())),
        }

    @staticmethod
    def _directory(catalog, filters, horizon, now):
        """功能名：汇总目录和保存查询入口。适用条件：已在指定视图完成编目。
        子功能：返回当前筛选的目录说明，实时视图启用收藏检索时才附加已保存查询。
        不适用条件：历史视图或能力停用时不能据此保存新查询。
        """
        can_save = (
            horizon == Horizon(now, now, horizon.subject)
            and ("library", "saved_search") in catalog.view.enabled
        )
        return {
            **catalog.describe(filters),
            "can_save": can_save,
            "saved": catalog_actions.saved(catalog.view) if can_save else [],
        }
