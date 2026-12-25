"""受管工作身份。任务和密级来自持有人签发表，个人工作台的显示模式不参与。"""

from .model import check, key

LEVELS = ("public", "internal", "restricted", "private", "secret")
LEVEL_NAMES = dict(
    zip(LEVELS, ("公开", "内部", "受限（错误处置）", "私人（本会话）", "机密"))
)
ROLES = {
    "designer": "设计者",
    "orchestr": "仲裁者",
    "record": "记录",
    "reflect": "反思",
    "verify": "验证",
    "output": "输出",
    "sustain": "维生",
    "guest": "访客",
}
# 0.12.1 的密级上限与岗位名。新版不向岗位开放签发、维护、批量迁入或自我层改写。
WRITERS = {"designer", "orchestr", "record", "reflect", "sustain"}
REVIEWERS = {"designer", "verify"}
INCIDENT = {"designer", "orchestr", "verify"}
FULL_WRITE = {"designer", "record"}


def duty(info, session):
    """功能名：取得在册任务。适用条件：已校验的签发表。
    子功能：按精确会话取岗位和密级，未分配者保留旧路径。不适用条件：从界面选择或工具参数推定任职。
    """
    return (info or {}).get("duties", {}).get(session)


def validate_label(label):
    """功能名：核实原件的任务与密级。适用条件：独立身份投影。
    子功能：限定任务与密级，私人件还须绑定原会话。不适用条件：为旧记录推测任务或分级。
    """
    check(
        type(label) is dict
        and set(label)
        == (
            {"task", "level", "session"}
            if label.get("level") == "private"
            else {"task", "level"}
        )
        and ("session" not in label or key(label["session"]))
        and key(label["task"])
        and label["level"] in LEVELS,
        "integrity",
    )


def validate(item):
    """功能名：核验工作身份。适用条件：持有人为单个会话配置任务。
    子功能：限制岗位、任务编号与密级上限。不适用条件：从角色名称取得读写权。
    """
    check(
        type(item) is dict
        and set(item) == {"role", "level", "task"}
        and type(item["role"]) is str
        and item["role"] in ROLES
        and key(item["task"])
        and item["level"] in LEVELS,
        "duty",
    )
    check(
        item["role"] == "designer"
        or LEVELS.index(item["level"]) <= 1
        or (item["level"] == "restricted" and item["role"] in INCIDENT),
        "duty_ceiling",
    )


def validate_assignments(info, table, rights):
    """功能名：限制签发上限。适用条件：受管账户核对本次全部有效任职。
    子功能：岗位只收窄已勾选动作，批量工具、账户维护不参与任务。不适用条件：代替执行人类别和持有人检查。
    """
    tasks = info.get("duties", {})
    check(type(tasks) is dict and tasks.keys() <= table["sessions"].keys(), "duty")
    for sid, item in tasks.items():
        validate(item)
        check(sid not in table.get("maintainers", ()), "duty_right")
    for group in rights.values():
        for action, ids in group.items():
            for sid in tasks.keys() & ids:
                role = tasks[sid]["role"]
                check(
                    (action == "write" and role in WRITERS)
                    or (action == "review" and role in REVIEWERS),
                    "duty_right",
                )


def readable(item, identity, session):
    """功能名：核对同任务和可读密级。适用条件：范围和读者另行核验。
    子功能：同任务向下读，私人件另核对原会话，错误处置件限定处置岗位。不适用条件：以公开密级绕过任务或原受众。
    """
    if "classification" not in identity:
        return item is None
    label = identity["classification"]
    validate_label(label)
    return (
        item is not None
        and label["task"] == item["task"]
        and (label["level"] != "private" or label["session"] == session)
        and (label["level"] != "restricted" or item["role"] in INCIDENT)
        and LEVELS.index(label["level"]) <= LEVELS.index(item["level"])
    )


def mutation(item, identity, action, session):
    """功能名：复核当前动作的去向。适用条件：范围、当前授权与版本同步复核。
    子功能：只许同级写，受限岗位仅可追加日记。校验首次提交和重领回执。不适用条件：任意改签标签、主动降密。
    """
    if item is None:
        check("classification" not in identity, "unavailable")
        return
    check(
        readable(item, identity, session)
        and item["level"] == identity["classification"]["level"],
        "access",
    )
    role = item["role"]
    if action in ("verify", "reopen"):
        check(role in REVIEWERS, "access")
    else:
        check(
            role in WRITERS
            and (
                role in FULL_WRITE or (action == "add" and identity["part"] == "diary")
            ),
            "access",
        )
