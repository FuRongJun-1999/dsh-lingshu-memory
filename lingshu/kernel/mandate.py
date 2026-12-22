"""把记忆归属、实际操作者和授权裁决分开。角色是持有人登记的声明。"""

import re

from .model import check, key, parse_time

KINDS = {"human": "人类", "ai": "AI", "designer": "AI 设计者", "service": "程序"}
ACTIONS = ("write", "review", "import")


def mandate(table, rights):
    """功能名：校验授权裁决与执行人。适用条件：受管签发表可选的持有人登记。
    子功能：持有人须登记为人类，每个会话都要有主体和执行人，人工操作不得交给自动角色。
    不适用条件：由人名、会话编号、用户画像或登记标签推断本人到场。
    """
    if "governance" not in table:
        return None
    info = table["governance"]
    check(
        type(info) is dict
        and set(info) == {"holder", "fingerprint", "principals", "operators", "at"}
        and key(info["holder"])
        and type(info["fingerprint"]) is str
        and re.fullmatch("[0-9a-f]{64}", info["fingerprint"]),
        "holder",
    )
    parse_time(info["at"])
    people, operators = info["principals"], info["operators"]
    sessions = table["sessions"]
    check(
        type(people) is dict
        and all(
            key(pid) and type(kind) is str and kind in KINDS
            for pid, kind in people.items()
        )
        and people.get(info["holder"]) == "human"
        and type(operators) is dict
        and operators.keys() == sessions.keys()
        and all(key(pid) and pid in people for pid in operators.values())
        and all(pid in people for pid in sessions.values()),
        "principal",
    )
    manual = set(table.get("maintainers", []))
    for roles in rights.values():
        manual.update(roles.get("review", ()))
        manual.update(roles.get("import", ()))
    check(all(people[operators[sid]] == "human" for sid in manual), "human_required")
    return info


def continuity(old, current):
    """功能名：防止改版偷换裁决人。适用条件：上一版已登记持有人。
    子功能：固定密钥指纹、人员类别和存续会话执行人，停用后仍保留人员类别。
    不适用条件：密钥找回、换届或接管其他持有人的账户。
    """
    check(
        current is not None
        and all(old[k] == current[k] for k in ("holder", "fingerprint"))
        and old["principals"].items() <= current["principals"].items(),
        "holder",
    )
    for sid, actor in old["operators"].items():
        check(current["operators"].get(sid, actor) == actor, "operator_change")


def delegate(info, session):
    """功能名：查找已签发的执行人。适用条件：按会话构造或复核受管读者。
    子功能：新表同时取编号和类别，旧表明确留空。不适用条件：为旧版本补造操作者。
    """
    if info is None:
        return None, None
    check(key(session), "binding")
    actor = info["operators"].get(session)
    check(actor is not None, "access")
    return actor, info["principals"][actor]
