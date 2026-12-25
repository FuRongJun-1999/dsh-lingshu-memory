"""独立的授权台。页面只负责编辑和送审，签发只从启动时的本机终端进入。"""

from secrets import token_hex
from threading import Lock
from time import monotonic

from ..kernel.ledger import canonical, digest, loads
from ..kernel.mandate import KINDS
from ..kernel.duties import ROLES, LEVEL_NAMES, FULL_WRITE
from ..kernel.model import Rejected, check

LIFETIME = 15 * 60
REVIEW = 120
VERBS = {"write": "写入/订正/撤回", "review": "核准/重开", "import": "迁入"}


def _line(row):
    """功能名：转述一份会话授权。适用条件：持有人终端确认冻结的原案。
    子功能：列明岗位、任务、密级、归属、执行者、全部可读范围和操作权。不适用条件：显示记忆或透露密钥。
    """
    if not row:
        return "未登记"
    owner = row["subject"] + "（" + KINDS.get(row["subject_kind"], "未分类") + "）"
    actor = (
        (row["operator"] or "未登记")
        + "（"
        + KINDS.get(row["operator_kind"], "未分类")
        + "）"
    )
    task = row.get("duty")
    verbs = VERBS if not task or task["role"] in FULL_WRITE else dict(VERBS, write="仅追加日记")
    scopes = []
    for scope, rights in sorted(row["grants"].items()):
        scopes.append(
            scope + " [" + "、".join(["读取", *(verbs[r] for r in rights)]) + "]"
        )
    limit = (
        f"任务 {task['task']} / 岗位 {ROLES[task['role']]} / 读取上限与获权写入级别 {LEVEL_NAMES[task['level']]} / "
        if task
        else ""
    )
    return (
        limit
        + f"主体 {owner} / 执行人 {actor} / "
        + "，".join(scopes)
        + (" / 维护索引" if row["maintain"] else "")
    )


def notice(view, ticket):
    """功能名：在独立终端核对签发内容。适用条件：一份已经预览并明确送审的提案。
    子功能：同时显示改版前后、永久停用、影响范围和专属确认编号。不适用条件：自动确认或将命令当作聊天工具。
    """
    lines = [
        f"\n授权裁决 · 账户 {view['account']} · 持有人 {view['holder']} · 第 {view['revision']} 版",
        f"提案 {ticket} · 摘要 {view['stamp']} · 生效后共 {view['total']} 个会话",
    ]
    if view["mode"] != "manage":
        lines.append("首次登记持有人，将创建独立密钥。请确认你有权管理这个账户。")
    if view["public"]:
        lines.append("账户已开放独立公共发布库，全部在册会话一并具有该范围的读取资格。")
    for item in view["changes"]:
        lines.append("会话 " + item["session"])
        lines.append("  原  " + _line(item["before"]))
        lines.append(
            "  新  "
            + (_line(item["after"]) if item["after"] else "永久停用，编号不可复用")
        )
    lines.extend(
        [
            "原授权连接须重新绑定。若有一处与预期不符，请拒绝。",
            f"在本终端确认请输入 approve {ticket}    拒绝请输入 deny {ticket}",
        ]
    )
    return "\n".join(lines)


class AccessConsole:
    """每次仅允许一个不可变提案，终端和页面共享同一把会话锁。"""

    access_console = True

    def __init__(self, authority, notify, *, clock=monotonic):
        """功能名：固定持有人会话。适用条件：本机密钥和账户已由操作员确认。
        子功能：固定有效期、独立输出、锁和内存提案。不适用条件：跨进程、长期后台运行或传入远程回调。
        """
        self._host, self._notify, self._clock = authority, notify, clock
        self._end = clock() + LIFETIME
        self._lock = Lock()
        self._pending = self._result = None

    def _live(self):
        """功能名：约束页面与提案期限。适用条件：在会话锁内收到网页或终端操作。
        子功能：过期即丢弃草案并拒绝旧编号。不适用条件：用刷新延长期限。
        """
        now = self._clock()
        if now >= self._end:
            self._pending = self._result = None
            raise Rejected("locked")
        if self._pending and now >= self._pending["due"]:
            self._finish("expired")
        return int(self._end - now)

    def _finish(self, status, **extra):
        """功能名：结清一份提案。适用条件：终端决定、明确取消或到期。
        子功能：仅保留最后一张无正文回执并销毁待办。不适用条件：持久审计或重复签发。
        """
        self._result = dict(ticket=self._pending["ticket"], status=status, **extra)
        self._pending = None
        return self._result

    def decide(self, command):
        """功能名：本机终端裁决。适用条件：持有人在启动该进程的终端输入原提案编号。
        子功能：核对时限、送审状态、内容摘要和授权版次，单次消费。不适用条件：HTTP、MCP 或聊天请求。
        """
        with self._lock:
            self._live()
            plan = self._pending
            check(plan and plan["sent"], "no_request")
            if command == "deny " + plan["ticket"]:
                return self._finish("denied")
            check(command == "approve " + plan["ticket"], "confirmation")
            try:
                check(digest(plan["table"]) == plan["digest"], "confirmation")
                active = self._host.confirm(plan["table"], plan["base"])
                check(active.stamp == plan["view"]["stamp"], "stale_access")
                return self._finish(
                    "issued", stamp=active.stamp, revision=active.revision
                )
            except Rejected as exc:
                self._finish("failed", reason=str(exc))
                raise
            except (RuntimeError, OSError):
                self._finish("failed", reason="unavailable")
                raise

    def _invoke(self, message):
        """功能名：接收持有人页面操作。适用条件：传输层已核对私有会话、同源和请求大小。
        子功能：仅允许读取名单、预览、送审、查回执、取消和锁定。拒绝多余字段与重复送审。
        不适用条件：发布、选择账户目录、指定持有人或修改已送审提案。
        """
        ttl = self._live()
        check(type(message) is dict and type(message.get("op")) is str, "invalid")
        op = message.pop("op")
        if op == "lock" and not message:
            self._end = self._clock()
            self._pending = self._result = None
            return dict(status="locked")
        if op == "state" and not message:
            return dict(self._host.state(), ttl=ttl)
        if op == "preview" and set(message) == {"stamp", "draft"}:
            check(self._pending is None, "pending")
            table, view = self._host.preview(message["stamp"], message["draft"])
            ticket = token_hex(5)
            self._live()
            due = min(self._end, self._clock() + REVIEW)
            self._pending = dict(
                table=table,
                digest=digest(table),
                view=view,
                ticket=ticket,
                base=message["stamp"],
                due=due,
                sent=False,
            )
            return dict(view, ticket=ticket, ttl=int(due - self._clock()))
        check(
            op in ("submit", "result", "cancel") and set(message) == {"ticket"},
            "invalid",
        )
        ticket = message["ticket"]
        if op == "result" and self._result and self._result["ticket"] == ticket:
            return self._result
        plan = self._pending
        check(plan and plan["ticket"] == ticket, "expired")
        if op == "cancel":
            return self._finish("cancelled")
        if op == "submit":
            check(not plan["sent"], "pending")
            self._notify(notice(plan["view"], ticket))
            plan["sent"] = True
        return dict(status="waiting" if plan["sent"] else "preview", ticket=ticket)

    def request_json(self, body):
        """功能名：隔离授权台请求。适用条件：持有人专用的回环服务。
        子功能：严格解码并串行处理，只回固定错误码。不适用条件：返回堆栈、文件路径、原始签发表或密钥。
        """
        with self._lock:
            try:
                return None, canonical(self._invoke(loads(body))).encode("utf-8")
            except Rejected as exc:
                return str(exc), b""
            except (ValueError, TypeError, OverflowError, KeyError, RecursionError):
                return "invalid", b""
            except (OSError, RuntimeError):
                return "unavailable", b""
