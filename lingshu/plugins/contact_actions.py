"""命令行和工作台共用的持有人联系人操作。只按明确动作读写。"""

from __future__ import annotations

from dataclasses import asdict

from ..kernel import Change, Horizon, Note
from ..kernel.ledger import sequence
from ..kernel.model import check, key, parse_time, text
from .contact_records import Item, Person, Relation, annotate, identifier
from .contact_sources import category, source_ok

READ = {
    "person_life": (
        ("person",),
        (
            "group",
            "order",
            "since",
            "through",
            "topic",
            "matter",
            "offset",
            "limit",
            "locate",
            "include_inferences",
        ),
    ),
    "life_people": (("source",), ("offset", "limit")),
    "life_sources": ((), ("query", "matter", "offset", "limit")),
    "life_review": (("person",), ("offset", "limit")),
    "contact_directory": ((), ("query",)),
    "contact_sources": ((), ("person",)),
    "contact_review": (("person", "matter", "edition"), ()),
    "contact_references": (("source",), ("offset", "limit")),
    "contact_view": (("person", "matter"), ("include_relations",)),
    "contact_network": (
        ("matter", "start"),
        (
            "target",
            "direction",
            "max_nodes",
            "max_edges",
            "max_depth",
            "max_steps",
        ),
    ),
}
_required, _limits = READ["contact_network"]
READ["contact_scene"] = (_required, (*_limits, "selected"))
WRITE = {
    "save_experience": (("person", "source", "role", "topic"), ("previous",)),
    "record_experience": (
        ("title", "body", "matter", "occurred", "origin", "topic", "participants"),
        (),
    ),
    "save_person": (("name",), ("caption", "aliases", "previous")),
    "save_relation": (
        ("left", "right", "label", "matter", "symmetric", "evidence"),
        ("previous", "until", "observation"),
    ),
    "pin_contact": (("person", "source"), ("previous",)),
    "end_relation": (("edition",), ()),
    "remove_contact": (("edition",), ()),
}


def _fields(args, required, optional):
    """功能名：核对联系人动作的字段范围。
    适用条件：已从动作表中取出必需项和可选项。
    子功能：拒绝缺项或多余字段，未填可选项允许省略。
    不适用条件：不检查字段值和关系依据。
    """
    check(set(required) <= args.keys() <= set(required) | set(optional), "fields")


def read(view, request, *, index=None):
    """功能名：用同一份视图执行一个联系人或经历查询。
    适用条件：请求包含已登记的读取动作以及相符的参数。
    子功能：核对字段，按需选择原件、人物经历、目录、关系或画布，禁止未实现的动作落入详情读取。
    不适用条件：不修改账本，不根据姓名自动关联原件。
    """
    check(type(request) is dict, "request")
    args = dict(request)
    action = args.pop("action", None)
    check(type(action) is str and action in READ, "action")
    _fields(args, *READ[action])
    if action == "life_sources":
        from .biography import sources

        return sources(view, **args)
    from .network import Network

    net = Network(view, index=index)
    if action in ("person_life", "life_people", "life_review"):
        from .biography import Biography

        if action == "person_life":
            return Biography(net).life(**args)
        if action == "life_people":
            return Biography(net).people(**args)
        return Biography(net).review(**args)
    if action == "contact_review":
        return net.inspect(**args)
    if action == "contact_references":
        return net.references(**args)
    if action == "contact_sources":
        return net.sources(**args)
    if action == "contact_directory":
        return net.directory(**args)
    if action == "contact_scene":
        return net.scene(**args)
    if action == "contact_network":
        return net.graph(**args)
    check(action == "contact_view", "action")
    return net.detail(**args)


def _current(net, edition, kind=None):
    """功能名：取出可供本次变更的标注版本。
    适用条件：已按当前视图构建关系网，调用方指定版本及可选类别。
    子功能：核对版本编号和类别，返回原记录、解码结果及版本链。
    不适用条件：不自动替换成其他版本，不按姓名回退查找。
    """
    check(key(edition) and edition in net.editions, "stale_target")
    old, data, chain = net.editions[edition]
    check(kind is None or isinstance(data, kind), "stale_target")
    return old, data, chain


def _relation(
    net,
    token,
    *,
    left,
    right,
    label,
    matter,
    symmetric,
    evidence,
    previous=None,
    until=None,
    observation=None,
):
    """功能名：准备一条有明确依据的关系。
    适用条件：持有人指定两端人物、方向、事项、关系名和来源，或提供一次新的现场记录。
    子功能：检查改版归属、同事项依据、重复关系与期限，必要时同批生成日记原件。
    不适用条件：不从经历共现猜测关系，不允许混用已有依据和现场记录。
    """
    view = net.view
    now = view.horizon.valid_at
    check(all(key(k) and k in net.people for k in (left, right)), "missing_target")
    prior = None
    if previous is not None:
        prior, before, _ = _current(net, previous, Relation)
        check(
            (before.left, before.right, before.matter) == (left, right, matter),
            "wrong_lineage",
        )
    refs = sequence(evidence)
    addition = ()
    if observation is not None:
        # 现场记录与指针同批提交，任一项不通过就都不写。
        check(not refs and text(observation, 4000), "observation")
        check(("diary", "event") in view.enabled, "unavailable")
        id = identifier(view, token, "observation")
        refs = (id,)
        addition = (
            Change(
                "add",
                note=Note(
                    id,
                    "diary",
                    "event",
                    label,
                    observation,
                    matter,
                    now,
                    id,
                    origin="observed",
                ),
            ),
        )
    data = Relation(left, right, label, matter, symmetric, refs)
    check(
        addition or all(source_ok(view, k, matter) for k in refs), "missing_reference"
    )
    check(net.taken.get(data.identity) in (previous, None), "duplicate_relation")
    end = None if until is None else parse_time(until)
    return (annotate(view, token, data, previous=prior, until=end), *addition)


def _changes(net, action, args, token):
    """功能名：为明确指定的写入动作构造变更批次。
    适用条件：字段完整，已有本次人物与原件视图。
    子功能：按动作核对人物、关系、经历或资料关联，区分关系结束与整条标注链撤回。
    不适用条件：不修改底层原件，不以撤回作为未知动作的默认处理。
    """
    view = net.view
    if action == "save_experience":
        from .life_events import save_experience

        return save_experience(net, token, **args)
    if action == "record_experience":
        from .life_events import record_experience

        return record_experience(net, token, **args)
    if action == "save_person":
        previous = args.get("previous")
        before = _current(net, previous, Person)[0] if previous is not None else None
        person = Person(
            args["name"], args.get("caption", ""), sequence(args.get("aliases", []))
        )
        return (annotate(view, token, person, previous=before),)
    if action == "save_relation":
        return _relation(net, token, **args)
    if action == "pin_contact":
        k, p = args["source"], args["person"]
        check(key(p) and p in net.people, "missing_target")
        check(key(k) and k in view.live, "missing_reference")
        matter = view.live[k].event
        check(category(view, k, matter) is not None, "missing_reference")
        check((p, k) not in net.pins, "duplicate_item")
        old = None
        if args.get("previous") is not None:
            old, before, _ = _current(net, args["previous"], Item)
            check((p, matter) == (before.person, before.matter), "wrong_lineage")
        return (annotate(view, token, Item(p, k, matter), previous=old),)
    if action == "end_relation":
        old, data, _ = _current(net, args["edition"], Relation)
        return (
            annotate(
                view,
                token,
                data,
                previous=old,
                correct=True,
                until=view.horizon.valid_at,
            ),
        )
    check(action == "remove_contact", "action")
    # 只撤回明确指定的标注链，原件、其他人物和未结承诺保持原状。
    edition = args["edition"]
    check(key(edition) and edition in net.removable, "stale_target")
    chain = net.removable[edition]
    return tuple(Change("withdraw", k) for k in chain)


def run(engine, action, args, *, expected, now):
    """功能名：执行一次持有人明确请求的联系人操作。
    适用条件：已给出引擎、独立动作名、业务字段、预期版本和当前时间。
    子功能：复制参数，读取时限制两个时间并复核视图，写入时核对动作、原版本和操作标记，重复确认只重取相同批次的回执。
    不适用条件：不接受双重动作名，不重写调用者的参数，不从过期快照继续写入。
    """
    check(type(action) is str and (action in READ or action in WRITE), "action")
    check(type(args) is dict and "action" not in args, "request")
    args = args.copy()
    if action in READ:
        valid = parse_time(args.pop("valid_at")) if "valid_at" in args else now
        known = parse_time(args.pop("known_by")) if "known_by" in args else now
        check(valid <= now and known <= now, "time")
        view = engine.snapshot(Horizon(valid, known))
        check(view.head == expected, "stale_snapshot")
        result = read(view, {"action": action, **args})
        engine.validate(view)
        return result
    token = args.pop("token", None)
    check(key(token), "stamp")
    _fields(args, *WRITE[action])
    from .network import Network

    def build_contacts(basis):
        """功能名：重建联系人提交批次。
        适用条件：已有持有人操作和首次提交前的视图。
        子功能：用当次人物、关系和时间重建全部变更，交给账本比对。
        不适用条件：不向界面返回旧视图，不在重试时重新采集时间或原文。
        """
        return _changes(Network(basis.view), action, args, token)

    return asdict(
        engine.submit_edit(build_contacts, expected=expected, token=token, known=now)
    )
