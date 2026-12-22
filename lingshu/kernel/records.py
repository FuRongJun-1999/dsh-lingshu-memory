"""受管记忆的版本和采信规则。只有明确复核能改变核验状态。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from .ledger import digest
from .mandate import delegate
from .model import check, key, parse_time, short, text

PARTS = {"diary", "library", "contacts"}
ACTIONS = {
    "add": "write",
    "edit": "write",
    "withdraw": "write",
    "verify": "review",
    "reopen": "review",
    "import": "import",
}


@dataclass(frozen=True, repr=False)
class Reader:
    """身份由可信宿主在分派现场提供。工具参数不参与绑定。"""

    account: str
    subject: str
    session: str
    stamp: str
    operator: str | None = None
    operator_kind: str | None = None

    def __post_init__(self) -> None:
        """功能名：检查调用主体。适用条件：宿主已验证账户与会话。
        子功能：要求三个独立标识及授权版本。不适用条件：凭记忆内容认证。
        """
        check(
            all(map(key, (self.account, self.subject, self.session, self.stamp))),
            "binding",
        )

    def check(self, policy) -> None:
        """功能名：逐次核验身份。适用条件：正式发布的本机授权表。
        子功能：检查账户、会话归属和整版摘要。不适用条件：换号时沿用旧对象。
        """
        check(
            policy.issued
            and self.account == policy.account
            and policy.sessions.get(self.session) == self.subject,
            "access",
        )
        check(self.stamp == policy.stamp, "stale_access")
        check(
            (self.operator, self.operator_kind)
            == delegate(policy.governance, self.session),
            "access",
        )

    def scopes(self, policy) -> tuple[str, ...]:
        """功能名：列出本次读取范围。适用条件：私人会话及授权项目、本人或共享范围。
        子功能：重新核对身份，排除公开投放。不适用条件：按会话名猜测身份。
        """
        self.check(policy)
        return ("session:" + self.session,) + tuple(
            k
            for k, ids in policy.audiences.items()
            if self.session in ids and k != "public"
        )

    def allowed(self, policy, scope: str, right: str) -> bool:
        """功能名：核对动作资格。适用条件：对一个已绑定范围操作。
        子功能：取当前读权与独立动作名单的交集。不适用条件：用审阅权代替写入权。
        """
        return scope in self.scopes(policy) and self.session in policy.rights.get(
            scope, {}
        ).get(right, ())

    def audience(self, policy, scope: str) -> list[str]:
        """功能名：固定首次交付上限。适用条件：持有当前读权。
        子功能：共享和项目保存会话名单，私人会话按编号，本人范围按主体。
        不适用条件：恢复时扩展当初的共享对象。
        """
        check(scope in self.scopes(policy), "access")
        if scope.startswith(("project:", "shared:")):
            return sorted(policy.audiences[scope])
        return []


def available(policy, reader: Reader, identity: dict) -> bool:
    """功能名：判断当前读权和撤回。适用条件：一份受管记录的原始范围。
    子功能：同时查稳定编号、旧编号和原读者上限。不适用条件：授权访问已撤回正文。
    """
    scope = identity["scope"]
    if identity["account"] != reader.account or scope not in reader.scopes(policy):
        return False
    if (
        scope.startswith(("project:", "shared:"))
        and reader.session not in identity["audience"]
    ):
        return False
    if identity["origin"] == "legacy" and "custody" in identity["legacy"]["origin"]:
        if scope != "session:" + reader.session or any(
            identity["old_id"] in ids or identity["id"] in ids
            for ids in policy.withdrawn.values()
        ):
            return False
    denied = policy.withdrawn.get(scope, ())
    return identity["id"] not in denied and identity.get("old_id") not in denied


def validate_request(action: str, data: dict) -> None:
    """功能名：核对受管动作的输入。适用条件：经宿主分派的人工操作。
    子功能：完整核对命令字段，编辑和审阅必须指向具体版本。
    不适用条件：通过写入参数自报核验结果、角色或材料来源。
    """
    check(
        type(action) is str
        and action in ACTIONS
        and action != "import"
        and type(data) is dict,
        "action",
    )
    expected = {"token", "scope"}
    if action != "add":
        expected.update(("id", "expected"))
    if action in ("add", "edit"):
        expected.update(("title", "content"))
    if action == "add":
        expected.add("part")
    if action in ("verify", "reopen"):
        expected.add("basis")
    if action == "verify":
        expected.add("evidence")
    check(
        set(data) == expected and key(data["token"]) and short(data["scope"], 110),
        "fields",
    )
    if action != "add":
        check(key(data["id"]) and key(data["expected"]), "version")
    if action in ("add", "edit"):
        check(short(data["title"], 96) and text(data["content"], 16000), "content")
    if action == "add":
        check(type(data["part"]) is str and data["part"] in PARTS, "part")
    if action in ("verify", "reopen"):
        check(text(data["basis"], 1024), "basis")
    if action == "verify":
        check(
            short(data["evidence"], 512)
            and data["evidence"] not in (data["id"], data["expected"]),
            "evidence",
        )


def revision(
    reader: Reader, action: str, data: dict, now: datetime, previous: dict | None
) -> dict:
    """功能名：按动作产生下一版本。适用条件：调用方已按范围授予单项操作。
    子功能：新写入和修改默认未验证，核实记录当事人、时间、依据和原版，撤回不可逆。
    不适用条件：导入旧验证结论或将修订后的文字沿用旧核验。
    """
    stage = "unverified"
    review = None
    if previous is not None:
        check(previous["status"] != "withdrawn", "unavailable")
        check(now >= parse_time(previous["at"]), "clock")
        if action == "verify":
            check(previous["status"] == "unverified", "state")
            stage = "verified"
            review = {
                "reviewer": reader.operator or reader.subject,
                "at": now.isoformat(),
                "basis": data["basis"],
                "evidence": data["evidence"],
                "reviewed_version": data["expected"],
            }
        if action == "reopen":
            check(previous["status"] == "verified", "state")
        if action == "withdraw":
            stage = "withdrawn"
    check((previous is None) == (action in ("add", "import")), "state")
    source = data if action in ("add", "import", "edit") else previous
    return {
        "previous": data.get("expected"),
        "at": now.isoformat(),
        "action": action,
        "status": stage,
        "actor": reader.subject,
        **(
            {"operator": reader.operator, "operator_kind": reader.operator_kind}
            if reader.operator is not None
            else {}
        ),
        "session": reader.session,
        "stamp": reader.stamp,
        "title": source["title"] if stage != "withdrawn" else "",
        "content": source["content"] if stage != "withdrawn" else "",
        "review": review,
        "reason": data.get("basis") if action == "reopen" else None,
    }


def present(identity: dict, entry: dict, version: str, *, detail=False) -> dict:
    """功能名：构造一条有核验标记的受管材料。适用条件：读权和当前可见版本已确认。
    子功能：明确来源、用途、状态与实际审阅，详情仅给当前获准阅读的材料。
    不适用条件：从已核实推断不受时间、条件或许可约束。
    """
    check(entry["status"] in ("unverified", "verified"), "unavailable")
    reviewed = entry["status"] == "verified"
    check(reviewed == (entry["review"] is not None), "integrity")
    origin = identity["origin"]
    result = {
        "id": identity["id"],
        "version": version,
        "scope": identity["scope"],
        "part": identity["part"],
        "origin": origin,
        "title": entry["title"],
        "content": entry["content"],
        "verification": entry["status"],
        "use": "reviewed" if reviewed else "reference_only",
        "known_at": entry["at"],
        "source": identity.get("source") or digest(identity),
    }
    if origin == "legacy":
        legacy = identity["legacy"]
        result["old_id"] = identity["old_id"]
        result["history"] = legacy["history"]
        result["issues"] = legacy["issues"]
        if "custody" in legacy["origin"]:
            result["attribution"] = "unknown"
            result["restricted_to_session"] = True
        if detail:
            result["legacy"] = dict(
                layer=legacy["layer"],
                classification=legacy["classification"],
                protection=legacy["protection"],
                history_gaps=legacy["history_gaps"],
                missing=legacy["origin"]["missing"],
            )
    if detail:
        if "operator" in entry:
            result.update(
                subject=identity.get("subject"),
                session_subject=entry["actor"],
                operator=entry["operator"],
                operator_kind=entry["operator_kind"],
            )
        result["review"] = entry["review"]
        result["action"] = entry["action"]
        result["reason"] = entry["reason"]
    return result
