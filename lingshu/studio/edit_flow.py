"""统一工作台写入。单窗口的一份临时提案，只在原入口确认时落账。"""

from dataclasses import dataclass, replace

from ..kernel import Change, Note
from ..kernel.ledger import _change_data
from ..kernel.model import check
from ..kernel.records import validate_request


KINDS = {"diary": "message", "library": "claim", "contacts": "profile"}


@dataclass(frozen=True)
class Proposal:
    """候选冻结调用参数和预期版本。浏览器只能提交裁定，不能替换内容。"""

    token: str
    action: str
    payload: str
    snapshot: str
    expires: float


def can_correct(view, rid):
    """功能名：限定可订正自述。适用条件：个人原件详情或提案。
    子功能：排除非当前版本、控制项、来源和反证关系。不适用条件：代替写权。
    """
    if rid not in view.live:
        return False
    row = view.editions[rid]
    old = row.note
    return (
        not row.archived
        and row.state == "live"
        and old.role == "normal"
        and not old.archive_only
        and not old.references
        and old.origin == "stated"
        and not row.override_of
        and old.kind == KINDS.get(old.part)
        and not view.proofs[rid].objections
    )


def managed_actions(rights, item):
    """功能名：列出本版允许的操作。适用条件：受管原件详情或提案。
    子功能：匹配范围、原件保护和核验状态。不适用条件：历史版或代替事务复查。
    """
    if not item["current"]:
        return []
    rights = rights.get(item["scope"], ())
    actions = []
    if "write" in rights and item.get("retention") != "immutable":
        actions.append("edit")
    if "review" in rights:
        actions.append("verify" if item["verification"] == "unverified" else "reopen")
    return actions


def personal(view, target, rights, config, owner, now, action, args, token):
    """功能名：准备本人自述。适用条件：新增或订正普通自述。
    子功能：保留原事件与生效时间，换版不继承齐备状态。不适用条件：改写证据关系、控制项、争议或导入原件。
    """
    scope = "self:" + owner
    check(action in ("add", "edit") and "write" in rights.get(scope, ()), "access")
    before = None
    if action == "add":
        part = args.pop("part")
        event = args.pop("event")
        check(part in KINDS, "invalid")
        note = Note(
            token,
            part,
            KINDS[part],
            args["title"],
            args["content"],
            event,
            now,
            token,
            complete=False,
        )
        change = Change("add", note=note)
    else:
        rid, version = target
        check(
            rid == version and rid in view.live,
            "stale_snapshot",
        )
        row = view.editions[rid]
        old = row.note
        check(can_correct(view, rid), "unavailable")
        before = dict(id=rid, version=rid, title=old.title, content=old.body)
        note = replace(
            old, id=token, title=args["title"], body=args["content"], complete=False
        )
        change = Change("correct", target=rid, note=note)
    check(set(args) == {"title", "content"}, "invalid")
    data = dict(
        op="write",
        config=config,
        expected=view.head,
        token=token,
        change=_change_data(change),
    )
    return (
        data,
        view.head,
        dict(
            scope=scope,
            part=note.part,
            event=note.event,
            before=before,
            after=args,
            effect="personal_entry",
        ),
    )


def managed(head, item, rights, action, args, token):
    """功能名：准备受管变更。适用条件：按范围持有对应动作资格。
    子功能：由原件确定修订范围与版本，分别检查写权、核准依据或重开理由。不适用条件：接受页面声明的身份或核验状态。
    """
    check(action in ("add", "edit", "verify", "reopen"), "invalid")
    if action == "add":
        scope = args.pop("scope")
        part = args.pop("part")
        before = None
        binding = dict(part=part)
    else:
        rid, version = item["id"], item["version"]
        scope, part = item["scope"], item["part"]
        before = {
            k: item[k] for k in ("id", "version", "title", "content", "verification")
        }
        binding = dict(id=rid, expected=version)
        check(action in managed_actions(rights, item), "unavailable")
    if action == "add":
        check("write" in rights.get(scope, ()), "access")
    fields = (
        {"title", "content"}
        if action in ("add", "edit")
        else ({"basis", "evidence"} if action == "verify" else {"basis"})
    )
    check(set(args) == fields, "invalid")
    data = dict(token=token, scope=scope, **binding, **args)
    validate_request(action, data)
    return (
        data,
        head,
        dict(
            scope=scope,
            part=part,
            before=before,
            after=args,
            effect="verified" if action == "verify" else "unverified",
        ),
    )
