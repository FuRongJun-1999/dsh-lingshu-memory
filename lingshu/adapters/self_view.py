"""受管六问。复用原件、授权锁和 SQLite 事务，只追加持有人确认的指针。"""

from __future__ import annotations

from datetime import datetime, timezone

from ..kernel import self_view as six
from ..kernel.ledger import canonical, digest, loads
from ..kernel.model import Rejected, check, key
from ..kernel.records import known_day
from .issued_access import prove_holder
from .local_authority import _location, _read_key
from .record_store import current, transaction
from .records import _snapshot

SOURCES = {
    "identity": ("contacts", "自我说明"),
    "values": ("library", "价值原则"),
    "goals": ("library", "当前目标"),
    "skills": ("diary", "实测通过"),
    "actions": ("diary", "执行回执"),
    "relationships": ("contacts", "关系说明"),
}
_SCHEMA = """CREATE TABLE IF NOT EXISTS self_decisions (
    subject TEXT NOT NULL, revision INTEGER NOT NULL, request TEXT NOT NULL,
    entry TEXT NOT NULL, version TEXT NOT NULL,
    PRIMARY KEY(subject,revision), UNIQUE(subject,request))"""


def _scope(actor, policy):
    """功能名：锁定当前受管主体。
    适用条件：使用已签发的会话查询自我范围。
    子功能：排除任务会话，查本会话的主体与实际操作人，拒绝缺失治理或本人范围。
    不适用条件：不以项目权限、相同姓名或持有密钥推断读权。
    """
    scope = "self:" + actor.subject
    check(actor.session not in (policy.governance or {}).get("duties", {}), "access")
    check(policy.governance is not None and scope in actor.scopes(policy), "access")
    return scope


def _holder(store, policy, path):
    """功能名：核对当前本机裁决人。
    适用条件：持有人显式给工作台提供库外凭据。
    子功能：同时验证会话操作人、复核资格、密钥位置与既有签发指纹。
    不适用条件：不给模型、设计者或普通复核人提权。
    """
    actor = store.actor
    scope = _scope(actor, policy)
    check(
        path is not None
        and actor.operator_kind == "human"
        and policy.governance["holder"] == actor.operator
        and actor.allowed(policy, scope, "review"),
        "access",
    )
    _location(store.home, path)
    prove_holder(policy.governance, _read_key(path))


def check_holder(store, path):
    """功能名：启动时检查受管确认入口。
    适用条件：用户显式启用六问确认。
    子功能：无权或凭据不符时在监听端口之前失败。
    不适用条件：不替代每次编辑的重新核验。
    """
    with transaction(store.home, store.actor) as (db, policy):
        check(db.markdown, "markdown_upgrade_required")
        _holder(store, policy, path)


def _history(db, actor, holder, request=None):
    """功能名：重放一名主体的选择记录。
    适用条件：事务内已检查该主体的读取范围。
    子功能：核对版本顺序、摘要、前版、持有人和幂等请求。解除只移除当前指针。
    不适用条件：不保留正文副本，不承诺抵抗整库替换或截尾。
    """
    last = digest(["managed-self/1", actor.account, actor.subject])
    pins, prior = {}, None
    revision = 0
    if db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='self_decisions'"
    ).fetchone():
        for row in db.execute(
            "SELECT * FROM self_decisions WHERE subject=? ORDER BY revision",
            (actor.subject,),
        ):
            revision += 1
            entry = loads(row["entry"])
            check(
                type(entry) is dict
                and entry.get("holder") == holder
                and entry.get("subject") == actor.subject
                and entry.get("previous") == last
                and entry.get("revision") == revision == row["revision"]
                and entry.get("request") == row["request"]
                and digest(entry) == row["version"],
                "integrity",
            )
            last = row["version"]
            pin = entry["pin"]
            index = six.validate_pin(pin)
            if pin["selection"] is not None:
                pins[index] = pin
            else:
                check(index in pins, "integrity")
                del pins[index]
            if request == row["request"]:
                prior = entry
    return pins, revision, last, prior


def _reference(identity, event, version):
    """功能名：标记受管原件版次。
    适用条件：当前核准版，包含独立复核痕迹。
    子功能：分列记录类别、适用目的、发生日和核准时刻。
    不适用条件：不外送审阅人的说明、会话或密钥信息。
    """
    return dict(
        id=identity["id"],
        version=version,
        part=identity["part"],
        kind=event["purpose"],
        title=event["title"],
        at=event["at"],
        occurred_on=event.get("occurred_on"),
    )


class Board:
    """仅在本次受管事务内解析确切原件。"""

    def __init__(self, store, db, policy, request=None):
        """功能名：合成一份受管读取快照。
        适用条件：当前会话已通过事务授权核验。
        子功能：把原件、授权版和六问修订序列绑定到同一快照。
        不适用条件：不能跨会话缓存视图或裁决。
        """
        self.actor, self.db, self.policy = store.actor, db, policy
        self.scope = _scope(self.actor, policy)
        self.info = policy.governance
        self.pins, self.revision, self.last, self.prior = _history(
            db, self.actor, self.info["holder"], request
        )
        self.snapshot = _snapshot(db, self.actor)[0]
        self.head = digest([self.snapshot, self.last])

    def _source(self, rid, part, purpose):
        """功能名：复取本人范围的一条核准原件。
        适用条件：本主体直接记录，已按当前版本核准。
        子功能：核对原件正文、归属、部件、用途与撤权。
        不适用条件：历史归属不明、转交保管和未核准材料不能借此变成自述。
        """
        try:
            identity, event, version = current(
                self.db, self.actor, self.policy, rid, scope=self.scope
            )
        except Rejected as exc:
            if str(exc) == "unavailable":
                return None
            raise
        if not (
            identity["origin"] == "recorded"
            and identity.get("subject") == self.actor.subject
            and identity["part"] == part
            and event.get("purpose") == purpose
            and event["status"] == "verified"
            and event["review"]
        ):
            return None
        return _reference(identity, event, version), event

    def resolve(self, facet, rid):
        """功能名：复核六问的受管材料。
        适用条件：已固定本人范围，按明确用途读取。
        子功能：经历需要发生日，能力还须用实测核准引用精确定位方法版本。
        不适用条件：不把计划当回执，不用同名方法或最新版本替换已测版本。
        """
        source = self._source(rid, *SOURCES[facet])
        if not source:
            return None
        ref, event = source
        refs = [ref]
        details = {"basis": "reviewed_record"}
        if facet in ("actions", "skills"):
            day = ref["occurred_on"]
            if not day or day > known_day(event):
                return None
            details["occurred_on"] = day
        if facet == "skills":
            mid, _, version = event["review"]["evidence"].partition("@")
            if not key(mid) or not key(version):
                return None
            method = self._source(mid, "library", "方法")
            if not method or method[0]["version"] != version:
                return None
            refs.append(method[0])
            details.update(method=method[1]["title"], method_version=version)
        return six.Answer(rid, event["title"], event["content"], refs, details)

    def display(self, when, *, local=False, enabled=False):
        """功能名：交付受管六问。
        适用条件：当前读取会话已获主体自我范围。
        子功能：分离记忆主体、操作人、持有人和执行权限，编辑状态仅送本机。
        不适用条件：不能由人格声明、更正或亲密程度改变授权。
        """
        binding = dict(
            mode="managed",
            subject=self.actor.subject,
            scope=self.scope,
            kind=self.info["principals"][self.actor.subject],
        )
        editor = None
        if local:
            editor = dict(
                head=self.head,
                mode="managed",
                revision=self.revision,
                operator=self.actor.operator,
                operator_kind=self.actor.operator_kind,
                anchored=True,
                can_confirm=enabled,
            )
        return six.project(
            self.pins, self.resolve, binding=binding, when=when, editor=editor
        )

    def apply(self, request, args):
        """功能名：追加一条持有人决定。
        适用条件：密钥与复核权已在本次写事务内核对。
        子功能：快照乐观检查，冲突拒绝，重放只返原回执，不再交付材料。
        不适用条件：不订正原件、不代为核准原文、不签发任何权限。
        """
        fingerprint = digest(args)
        if self.prior:
            check(self.prior["fingerprint"] == fingerprint, "token_conflict")
            return dict(
                revision=self.prior["revision"],
                digest=digest(self.prior),
                duplicate=True,
            )
        check(self.head == args["head"], "stale_snapshot")
        pin = args["pin"]
        six.check_change(self.pins, pin, self.resolve)
        revision = self.revision + 1
        entry = dict(
            previous=self.last,
            revision=revision,
            request=request,
            fingerprint=fingerprint,
            subject=self.actor.subject,
            holder=self.actor.operator,
            stamp=self.actor.stamp,
            at=datetime.now(timezone.utc).isoformat(),
            pin=pin,
        )
        version = digest(entry)
        self.db.execute(_SCHEMA)
        self.db.execute(
            "INSERT INTO self_decisions VALUES(?,?,?,?,?)",
            (self.actor.subject, revision, request, canonical(entry), version),
        )
        return dict(revision=revision, digest=version, duplicate=False)


def read_self(store, when=""):
    """功能名：受管宿主只读入口。
    适用条件：一个已绑定会话，固定场合。
    子功能：只在只读事务中重验本人范围并投影已确认材料。
    不适用条件：不接受持有人密钥、其他主体或候选参数。
    """
    with transaction(store.home, store.actor) as (db, policy):
        return Board(store, db, policy).display(when)


def run(store, action, args, path=None):
    """功能名：处理受管工作台的六问操作。
    适用条件：本机阅览或已显式启用持有人裁决。
    子功能：先按受管目录限域找候选，交付时重查版本、权限与原文。
    不适用条件：未持有凭据的读者不可预选或修改，单一复核窗口不可调用。
    """
    six.validate_request(action, args)
    actor = store.actor
    request = None
    selected = None
    if action == six.OPTIONS:
        check(path is not None, "access")
        query = args["query"]
        part, purpose = SOURCES[args["facet"]]
        if not (key(query) and query.startswith("rec-") and len(query) == 68):
            selected = store.search(
                query=query,
                scope="self:" + actor.subject,
                part=part,
                purpose=purpose,
                verification="verified",
                limit=24,
            )
    if action == six.CONFIRM:
        request = digest([actor.account, actor.subject, actor.session, args["token"]])
    with transaction(store.home, actor, writing=action == six.CONFIRM) as (db, policy):
        if path is not None or action != six.READ:
            _holder(store, policy, path)
        board = Board(store, db, policy, request)
        if action == six.CONFIRM:
            return board.apply(request, args)
        if action == six.OPTIONS:
            check(board.head == args["head"], "stale_snapshot")
            facet = args["facet"]
            if selected is None:
                answer = board.resolve(facet, args["query"])
                return dict(options=[answer.show(facet)] if answer else [], more=False)
            check(selected["snapshot"] == board.snapshot, "stale_snapshot")
            answers = [
                answer.show(facet)
                for hit in selected["hits"]
                if (answer := board.resolve(facet, hit["id"])) is not None
            ]
            return dict(
                options=answers[:12], more=selected["truncated"] or len(answers) > 12
            )
        return board.display(args.get("when", ""), local=True, enabled=path is not None)
