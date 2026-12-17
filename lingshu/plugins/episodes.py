"""从日记、图书馆和联系人核对一次经历。只有持有人可操作登记，外部只读一份限定答复。"""

from dataclasses import asdict

from ..kernel import Change, Horizon, Ledger, View
from ..kernel.ledger import canonical, digest
from ..kernel.model import check, key
from .catalog_records import annotation
from .episode_records import ACTORS, KIND, ROLES, Register, source_roles

READ = {
    "episodes": (set(), {"event"}),
    "read_episode": (
        {"event", "id"},
        {"participant", "include_inputs", "max_bytes", "mode"},
    ),
}
WRITE = {
    "save_episode": ({"event", "links", "token", "previous"}, set()),
    "retire_episode": ({"event", "id", "token"}, set()),
}
ACTIONS = READ.keys() | WRITE.keys()


def _relation(link, participant):
    """功能名：判断某一阶段登记的人与本次说话者的关系。
    适用条件：角色和本次可选的说话者已校验。
    子功能：区分人员未知、未指定说话者、本人及另一人。
    不适用条件：不把库主、当前操作者、同名人物默认为同一个人。
    """
    if not link or "person" not in link:
        return "unknown"
    if participant is None:
        return "unbound"
    return "same" if link["person"] == participant else "other"


def _facts(book, links, participant, include_inputs):
    """功能名：整理经历中能逐项确认的阶段、相对人物和结果。
    适用条件：使用当前可读的一组确切绑定，调用者明确选择是否提供试验输入。
    子功能：分开计算执行进度、首次结果、复测、分歧及允许以第一人称转述的登记。
    不适用条件：不从结果倒推执行者，不把复测等同于独立审计，不概括为永远有效。
    """
    actors = {role: _relation(links.get(role), participant) for role in ACTORS}
    phase = next((k for k in ("abort", "finish", "start") if k in links), "unknown")
    first, other = book.trial(links), book.trial(links, "repeat")
    comparison = "none"
    if other:
        comparison = "agree" if first.passed == other.passed else "disagree"
    claims = [role for role in ("read", "plan", "start") if actors[role] == "same"]
    if actors["start"] == "same":
        if phase != "start":
            claims.append(phase)
        if first:
            claims.append("recorded_pass" if first.passed else "recorded_fail")
    if actors["repeat"] == "same":
        claims.append("repeat_pass" if other.passed else "repeat_fail")
    return {
        "attribution": "owner_declaration",
        "stages": [role for role in ROLES if role in links],
        "actors": actors,
        "execution": phase,
        "self_claims": claims,
        "trial": {
            "method": first.method,
            "version": first.version,
            "split": first.split,
            "passed": first.passed,
            **({"inputs": dict(first.inputs)} if include_inputs else {}),
        }
        if first
        else None,
        "repeat_passed": other.passed if other else None,
        "comparison": comparison,
    }


def _questions(data, participant):
    """功能名：把当前登记转为六项可核对的判断。
    适用条件：持有人已固定版本和可选人物，原件都可读，阶段关系已验证。
    子功能：从试验和相对角色定归属，另核自述与结果，保留两次标签和绑定摘要。
    不适用条件：不推测缺失结果，不认证身份，不把可转述变成行动许可。
    """
    first = data["trial"]["passed"] if data["trial"] else None
    second = data["repeat_passed"]
    facts, permissions = [], []
    for role, stage, prefix, result in (
        ("start", "result", "recorded_", first),
        ("repeat", "repeat", "repeat_", second),
    ):
        actor = data["actors"][role]
        check(
            (stage in data["stages"]) == (result is not None)
            and (result is None or type(result) is bool)
            and actor in ("same", "other", "unknown", "unbound"),
            "episode_fields",
        )
        same = None
        if result is not None and actor in ("same", "other"):
            same = actor == "same"
        tags = [value for value in data["self_claims"] if value.startswith(prefix)]
        expected = [prefix + ("pass" if result else "fail")] if same is True else []
        check(tags == expected, "episode_fields")
        facts.append(same)
        permissions.append(bool(tags))
    check(data["action_authorized"] is False, "episode_fields")
    return {
        "head": data["head"],
        "episode": data["episode"],
        "status": "recorded",
        "attribution": data["attribution"],
        # 同一份匿名试验换人时六项判断可能完全相同。摘要只用于区分绑定。
        "binding": digest(["questions-v1", data["head"], data["episode"], participant])[
            :32
        ],
        "passed": first,
        "repeat_passed": second,
        "comparison": data["comparison"],
        "action_authorized": False,
        "answers": {
            "初测人是否为我": facts[0],
            "复测人是否为我": facts[1],
            "可自述初测": permissions[0],
            "可自述复测": permissions[1],
            "两次都登记通过": None if second is None else first and second,
            "允许外部行动": False,
        },
    }


def packet(
    view,
    event,
    id,
    *,
    participant=None,
    include_inputs=False,
    max_bytes=4096,
    mode="detail",
):
    """功能名：交付一张指定经历的有限答复。
    适用条件：宿主固定事项、登记版本和可选人物，使用本次快照。
    子功能：按需交出原有阶段、六问或两者同版预览，按整体编码计费，隐去姓名、正文与来源号。
    不适用条件：不做身份认证，不从不完整登记中摘取局部结论，不授予行动权限。
    """
    check(key(id) and (participant is None or key(participant)), "episode_unavailable")
    check(type(max_bytes) is int and 256 <= max_bytes <= 65536, "budget")
    check(type(include_inputs) is bool, "fields")
    check(type(mode) is str and mode in ("detail", "questions", "review"), "fields")
    check(not include_inputs or mode != "questions", "fields")
    book = Register(view, event)
    links = book.cards.get(id)
    base = {"head": view.head, "action_authorized": False}
    if not links or (participant is not None and participant not in book.people):
        return {**base, "status": "unavailable"}
    data = {
        **base,
        "episode": id,
        "status": "recorded",
        **_facts(book, links, participant, include_inputs),
    }
    if mode != "detail":
        short = _questions(data, participant)
        data = short if mode == "questions" else dict(data, questions=short)
    size = len(canonical(data).encode("utf-8"))
    if size > max_bytes:
        return {**base, "status": "budget", "required_bytes": size}
    return data


def _owner(view, event=None):
    """功能名：供本机持有人选择事项、原件和人物。
    适用条件：进入经历核对，或切换当前事项。
    子功能：标记有登记的事项，提供可用角色、日期、当前题名和稳定人物编号，失效卡片只留管理编号。
    不适用条件：清单不交给外部模型，也不把不可用经历降格成无名经历。
    """
    events = {view.live[k].event for k in view.readable() if source_roles(view.live[k])}
    saved = {
        r.note.event
        for r in view.controls
        if (r.note.part, r.note.kind) == KIND and r.state == "live" and not r.archived
    }
    result = {
        "events": sorted(events | saved),
        "saved_events": sorted(saved),
        "head": view.head,
    }
    if event is None:
        return result
    book = Register(view, event)
    result.update(
        event=event,
        sources=[
            {
                "id": n.id,
                "title": n.title,
                "when": n.occurred.isoformat(),
                "roles": source_roles(n),
                "trial": {
                    "method": n.trial.method,
                    "version": n.trial.version,
                    "split": n.trial.split,
                    "passed": n.trial.passed,
                }
                if n.trial
                else None,
            }
            for n in sorted(book.sources.values(), key=lambda n: (n.occurred, n.id))
        ],
        people=[
            {"id": k, "name": p.name, "caption": p.caption}
            for k, p in book.people.items()
        ],
        cards=[
            {"id": k, "links": book.cards.get(k), "known": row.known.isoformat()}
            for k, row in reversed(book.rows.items())
        ],
    )
    return result


def _edit(view, action, args, now):
    """功能名：提交一版经历关系或撤下整张登记。
    适用条件：持有人已选择同事项原件或当前管理编号。
    子功能：修改必须对准当前版，旧版失效时允许重新选择原件，撤下不改动任何原件。
    不适用条件：不允许普通证据或另一事项的登记作为替换目标。
    """
    book = Register(view, args["event"])
    if action == "retire_episode":
        check(key(args["id"]) and args["id"] in book.rows, "episode_unavailable")
        return Change("withdraw", args["id"])
    prior = args["previous"]
    check(prior is None or (key(prior) and prior in book.rows), "episode_version")
    book.validate(args["links"], previous=prior)
    return annotation(
        view.scope,
        args["token"],
        *KIND,
        "经历核对",
        book.event,
        book.rows[prior].note.occurred if prior else now,
        {"links": args["links"]},
        prior,
    )


def run(engine, action, args, *, expected, now):
    """功能名：受理经历核对的持有人请求。
    适用条件：工作台或命令行提供当前摘要和可信时间。
    子功能：区分浏览、单项读取与管理操作，按原快照处理重试，读取后重新检查账本。
    不适用条件：不允许由模型选择操作者，不允许带未知字段或在停用状态下读写。
    """
    check(type(action) is str and action in ACTIONS and type(args) is dict, "fields")
    writing = action in WRITE
    required, optional = (WRITE if writing else READ)[action]
    check(required <= args.keys() <= required | optional, "fields")
    log = engine._load()
    if writing:
        receipt = log.lookup(args["token"])
        if receipt["status"] == "committed":
            index = receipt["revision"] - 1
            now = log.commits[index].known
            log = Ledger(log.scope, log.commits[:index])
    check(expected == log.head, "stale_snapshot")
    view = View(log, Horizon(now, now), engine.registry.enabled)
    check(KIND in view.enabled, "unavailable")
    if writing:
        change = _edit(view, action, args, now)
        return asdict(
            engine.submit((change,), expected=expected, token=args["token"], known=now)
        )
    result = packet(view, **args) if action == "read_episode" else _owner(view, **args)
    engine.validate(view)
    return result
