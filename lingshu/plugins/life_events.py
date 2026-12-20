"""人物经历仅登记明确参与者，不凭参与关系建立社交连线或改变义务。"""

from __future__ import annotations

from ..kernel import Change, Note
from ..kernel.ledger import digest, sequence
from ..kernel.model import check, key, parse_time, short, text
from .contact_records import KINDS, Experience, annotate, identifier
from .contact_sources import category

TOPICS = {
    "message": "对话",
    "event": "事件",
    "feedback": "反馈",
    "feeling": "感受",
    "trial": "试验",
    "promise": "承诺",
    "preference": "偏好",
    "profile": "个人资料",
    "agreement": "约定",
    "claim": "知识",
}


def life_kind(view, source):
    """功能名：判定原件在人物经历中的用途。
    适用条件：当前视图中指定一个来源编号。
    子功能：为可读的日记试验和感受保留独立类别，其余交给同事项资料分类。
    不适用条件：无法定位时不补造原件，感受和试验不能因此成为关系依据。
    """
    n = view.live.get(source)
    if n is None:
        return None
    if (
        n.part == "diary"
        and n.kind in ("trial", "feeling")
        and n.root
        and source in view.readable()
    ):
        return n.kind
    return category(view, source, n.event)


def require_life(view):
    """功能名：确认人物经历所需的标注均已启用。
    适用条件：准备查询或维护人物经历。
    子功能：逐项核对联系人部件所需类型，缺少任一项就报告不可用。
    不适用条件：不验证某个具体人物或原文的读取资格。
    """
    check(all(("contacts", k) in view.enabled for k in KINDS), "unavailable")


def save_experience(net, token, *, person, source, role, topic, previous=None):
    """功能名：为已有原件制作一条人物经历标注。
    适用条件：人物已登记，原件可用且不属于待核推断。
    子功能：核对来源、角色、主题和同人同事项前版，排除该人与同一来源的重复绑定。
    不适用条件：不改写原件，不把参与经历推成社交关系。
    """
    view = net.view
    require_life(view)
    check(key(person) and person in net.people, "missing_target")
    check(
        key(source) and life_kind(view, source) not in (None, "inference"),
        "missing_reference",
    )
    data = Experience(person, source, view.live[source].event, role, topic)
    prior = None
    if previous is not None:
        check(key(previous) and previous in net.experiences, "stale_target")
        before = net.experiences[previous]
        check((before.person, before.matter) == (person, data.matter), "wrong_lineage")
        prior = net.editions[previous][0]
    check(
        not any(
            (v.person, v.source) == (person, source) and k != previous
            for k, v in net.experiences.items()
        ),
        "duplicate_experience",
    )
    return (annotate(view, token, data, previous=prior),)


def record_experience(
    net, token, *, title, body, matter, occurred, origin, topic, participants
):
    """功能名：将一份日记原件与参与者标注组成同一批变更。
    适用条件：给定一至十六名不同的已登记人物、明确角色及已发生的观察或转述。
    子功能：核对时间和来源，创建日记原件，再按人生成引用同一原件的标注。
    不适用条件：不回填获知时间，不单独提交某位参与者，不改变已有承诺。
    """
    view = net.view
    require_life(view)
    check(("diary", "event") in view.enabled, "unavailable")
    check(origin in ("observed", "stated"), "origin")
    check(short(title, 96) and text(body, 16000) and short(matter, 96), "content")
    when = parse_time(occurred)
    check(when <= view.horizon.valid_at, "future_observation")
    group = sequence(participants)
    check(1 <= len(group) <= 16, "participants")
    source = identifier(view, token, "episode")
    original = Note(
        source, "diary", "event", title, body, matter, when, source, origin=origin
    )
    changes = [Change("add", note=original)]
    seen = set()
    for who in group:
        check(type(who) is dict and set(who) == {"person", "role"}, "participants")
        person = who["person"]
        check(key(person) and person in net.people, "missing_target")
        check(person not in seen, "participants")
        seen.add(person)
        attribution = Experience(person, source, matter, who["role"], topic)
        changes.append(annotate(view, digest([token, person]), attribution))
    return tuple(changes)
