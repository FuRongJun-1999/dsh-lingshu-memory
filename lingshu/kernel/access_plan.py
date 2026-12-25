"""将有限的授权编辑项编译回现有签发表。页面不能指定账户、持有人、版号或撤回清单。"""

from . import duties
from .mandate import ACTIONS, KINDS
from .model import check, key

ROW = {
    "session",
    "subject",
    "subject_kind",
    "operator",
    "operator_kind",
    "grants",
    "maintain",
}
GROUPS = {"project": "projects", "shared": "shares"}


def empty(account):
    """功能名：建立空白底稿。适用条件：持有人明确新建专用空目录内的账户。
    子功能：关闭公开范围，未填会话与动作。不适用条件：还原丢失的授权文件或替代第一版签发。
    """
    return dict(
        account=account,
        revision=0,
        status="current",
        sessions={},
        public=False,
        identities=[],
        projects={},
        shares={},
        withdrawn={},
    )


def rows(table):
    """功能名：投影逐会话的实际权利。适用条件：经检查的签发表或空白底稿。
    子功能：列出任务岗位、密级、本人库联动和项目、共享成员，旧版未登记的人物留空。
    不适用条件：展示被撤回的编号、密钥摘要、记忆正文或未登记身份的推测结果。
    """
    info = table.get("governance", {})
    people = info.get("principals", {})
    out = {}
    for sid, subject in sorted(table["sessions"].items()):
        actor = info.get("operators", {}).get(sid, "")
        out[sid] = dict(
            session=sid,
            subject=subject,
            subject_kind=people.get(subject, ""),
            operator=actor,
            operator_kind=people.get(actor, ""),
            grants={"session:" + sid: []},
            maintain=sid in table.get("maintainers", ()),
        )
        if item := duties.duty(info, sid):
            out[sid]["duty"] = dict(item)
        if subject in table["identities"]:
            out[sid]["grants"]["self:" + subject] = []
    for prefix, field in GROUPS.items():
        for name, members in sorted(table[field].items()):
            for sid in members:
                out[sid]["grants"][prefix + ":" + name] = []
    for scope, rights in table.get("rights", {}).items():
        for role in ACTIONS:
            for sid in rights.get(role, ()):
                out[sid]["grants"][scope].append(role)
    return out


def _register(people, person, kind):
    """功能名：登记单个角色。适用条件：用户明确给出编号和类别。
    子功能：同一账户下禁止人类和程序互换或同编号多种类别。不适用条件：外部实名核验。
    """
    check(key(person) and type(kind) is str and kind in KINDS, "principal")
    check(people.setdefault(person, kind) == kind, "kind_conflict")


def _grants(table, row):
    """功能名：编排一个会话的权限。适用条件：主体、操作者与本次会话均已登记。
    子功能：核对专有会话、本人和命名范围，逐项收集动作。不适用条件：跨会话代读或设置公开库。
    """
    sid, subject, grants = row["session"], row["subject"], row["grants"]
    private = "session:" + sid
    check(type(grants) is dict and private in grants, "session_scope")
    for scope, actions in grants.items():
        check(
            type(scope) is str
            and type(actions) is list
            and all(type(r) is str and r in ACTIONS for r in actions)
            and len(set(actions)) == len(actions),
            "rights",
        )
        kind, _, name = scope.partition(":")
        if kind in GROUPS:
            check(key(name), "scope")
            table[GROUPS[kind]].setdefault(name, []).append(sid)
        elif kind == "self":
            check(name == subject, "self_scope")
            table["identities"].add(subject)
        else:
            check(scope == private, "scope")
        for action in actions:
            table["rights"].setdefault(scope, {}).setdefault(action, []).append(sid)


def compile_plan(base, draft, *, holder, fingerprint, at):
    """功能名：把明确选择编译为下一版。适用条件：宿主固定账户、版次、密钥指纹和裁决人。
    子功能：保留公开设置、撤回和停用范围，校验工作身份、显式停用清单与同主体会话的联动。
    不适用条件：接收整张原表、凭遗漏字段撤权或替代签发层的上限与前版核验。
    """
    check(
        type(draft) is dict
        and set(draft) == {"rows", "retire"}
        and type(draft["rows"]) is list
        and type(draft["retire"]) is list
        and all(map(key, draft["retire"])),
        "draft",
    )
    old = base.get("governance", {})
    people = dict(old.get("principals", {}))
    _register(people, holder, "human")
    info = dict(
        holder=holder, fingerprint=fingerprint, principals=people, operators={}, at=at
    )
    table = dict(
        base,
        revision=base["revision"] + 1,
        sessions={},
        rights={},
        maintainers=[],
        identities=set(),
        governance=info,
    )
    for field in GROUPS.values():
        table[field] = {name: [] for name in base[field]}
    if "duties" in old:
        info["duties"] = {}
    for item in draft["rows"]:
        check(
            type(item) is dict
            and set(item) - {"duty"} == ROW
            and key(item["session"])
            and type(item["maintain"]) is bool,
            "draft",
        )
        sid = item["session"]
        check(sid not in table["sessions"], "duplicate_session")
        for role in ("subject", "operator"):
            _register(people, item[role], item[role + "_kind"])
        table["sessions"][sid] = item["subject"]
        info["operators"][sid] = item["operator"]
        if item["maintain"]:
            table["maintainers"].append(sid)
        if "duty" in item:
            duties.validate(item["duty"])
            info.setdefault("duties", {})[sid] = dict(item["duty"])
        _grants(table, item)
    check(
        sorted(draft["retire"])
        == sorted(base["sessions"].keys() - table["sessions"].keys()),
        "retire_required",
    )
    check(base["revision"] or table["sessions"], "no_session")
    for item in draft["rows"]:
        if item["subject"] in table["identities"]:
            check("self:" + item["subject"] in item["grants"], "self_scope")
    # 无活动会话的旧范围保持原样。再次登记该主体时须在预览中明确整组取舍。
    table["identities"].update(
        set(base["identities"]) - set(table["sessions"].values())
    )
    # 改岗、停用或缩减原登记的个人库资格，自动移除模板。恢复资格不复活旧绑定。
    retained = {}
    for sid, entry in old.get("personal", {}).items():
        pid = table["sessions"].get(sid)
        if (
            pid == base["sessions"][sid]
            and info["operators"][sid] == old["operators"][sid]
            and pid in table["identities"]
            and not duties.duty(info, sid)
            and (
                not (entry["write"] or entry.get("ingest"))
                or sid in table["rights"].get("self:" + pid, {}).get("write", ())
            )
        ):
            retained[sid] = dict(entry)
            # 来源停用、换人或转为任务后永久移出本次模板。其他来源不受牵连。
            if "sources" in entry:
                retained[sid]["sources"] = [
                    old_sid
                    for old_sid in entry["sources"]
                    if table["sessions"].get(old_sid) == pid
                    and info["operators"][old_sid] == info["operators"][sid]
                    and not duties.duty(info, old_sid)
                ]
                if entry.get("ingest") and not retained[sid]["sources"]:
                    del retained[sid]
    if retained:
        info["personal"] = retained
    table["identities"] = sorted(table["identities"])
    return table


def changes(base, table):
    """功能名：比较改版前后的实权。适用条件：同账户两份合规底稿。
    子功能：按会话展示新增、停用、角色和全部范围，忽略呈现次序。不适用条件：推断某条正文一定可读。
    """
    before, after = rows(base), rows(table)
    result = [
        dict(session=sid, before=before.get(sid), after=after.get(sid))
        for sid in sorted(before.keys() | after.keys())
        if before.get(sid) != after.get(sid)
    ]
    check(result or "governance" not in base, "unchanged")
    return result
