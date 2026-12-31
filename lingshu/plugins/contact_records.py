"""持有人标注与原件证据、行动授权分别管理。沿用首版编号，改名需要显式修订，引用只认对应版本。"""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass, replace

from ..kernel import Change, Note, Rejected
from ..kernel.ledger import canonical, digest, loads, sequence
from ..kernel.model import check, key, keys, short, text
from .matching import clean

NETWORK_KINDS = ("person", "relation", "contact_item")
KINDS = (*NETWORK_KINDS, "experience")


def person_codes(stable_ids):
    """功能名：生成联系人显示编号。适用条件：已过滤可见人物。子功能：仅尾号相撞时显示完整编号。不适用条件：持久引用须沿用原编号。"""
    ids = set(stable_ids)
    counts = Counter(k[-6:] for k in ids)
    return {k: k[-6:] if counts[k[-6:]] == 1 else k for k in ids}


@dataclass(frozen=True)
class Person:
    name: str
    caption: str
    aliases: tuple[str, ...]

    def __post_init__(self):
        """功能名：核对人物姓名、附注与别名。
        适用条件：持有人新建或修订人物卡，或正在读回已有卡片。
        子功能：限制各字段长度和别名数量，将姓名与别名规范化后检查重复。
        不适用条件：不同卡片允许同名，不凭名字确认身份。
        """
        check(
            short(self.name, 48) and (self.caption == "" or short(self.caption, 64)),
            "person",
        )
        check(
            type(self.aliases) is tuple
            and len(self.aliases) <= 12
            and all(short(a, 48) for a in self.aliases)
            and len({clean(s) for s in (self.name, *self.aliases)})
            == len(self.aliases) + 1,
            "aliases",
        )


@dataclass(frozen=True)
class Relation:
    left: str
    right: str
    label: str
    matter: str
    symmetric: bool
    evidence: tuple[str, ...]

    def __post_init__(self):
        """功能名：核对关系两端与依据清单。
        适用条件：准备保存或读回一条显式关系。
        子功能：检查两个不同编号、关系名、对称标记、事项和一至八个依据编号。
        不适用条件：不检查人物和原件当前是否可见。
        """
        check(key(self.left) and key(self.right) and self.left != self.right, "link")
        check(short(self.label, 32) and type(self.symmetric) is bool, "link")
        check(text(self.matter, 96), "matter")
        check(self.evidence and keys(self.evidence, 8), "missing_reference")

    @property
    def identity(self):
        """功能名：得出同一关系的判重条件。
        适用条件：关系字段已通过格式检查。
        子功能：对称关系排序端点，有向关系保留方向，加上事项、规范化名称和无序依据集合。
        不适用条件：不按人物对合并不同事项或不同依据的关系。
        """
        pair = (self.left, self.right)
        if self.symmetric:
            pair = tuple(sorted(pair))
        return (
            *pair,
            self.symmetric,
            self.matter,
            clean(self.label),
            frozenset(self.evidence),
        )


@dataclass(frozen=True)
class Item:
    person: str
    source: str
    matter: str

    def __post_init__(self):
        """功能名：核对人物与单份资料的关联字段。
        适用条件：持有人标记一份资料归属某人。
        子功能：检查人物、来源编号和事项文本。
        不适用条件：不判断原文是否仍可用，不建立人物之间的关系。
        """
        check(key(self.person) and key(self.source) and text(self.matter, 96), "item")


@dataclass(frozen=True)
class Experience:
    """持有人给一个人与一版确切原件作出的经历标注。"""

    person: str
    source: str
    matter: str
    role: str
    topic: str

    def __post_init__(self):
        """功能名：核对人物经历的归属标注。
        适用条件：已填写人物、原件、事项、角色和主题。
        子功能：检查编号与文本边界，排除系统保留的待核推断主题。
        不适用条件：不证明某人实际参与过该事件。
        """
        check(key(self.person) and key(self.source) and text(self.matter, 96), "item")
        check(short(self.role, 24), "role")
        check(short(self.topic, 32) and clean(self.topic) != "待核推断", "topic")


def identifier(view, token, kind):
    """功能名：为这次标注生成版本编号。
    适用条件：已选定视图和标注类别，并给出合法操作标记。
    子功能：以当前账本版本、操作标记和类别共同计算带类别前缀的编号。
    不适用条件：不能用来判断真实人物身份或跨账本去重。
    """
    check(key(token), "stamp")
    return kind + "-" + digest([view.head, token, kind])[:32]


def tentative(note):
    """功能名：辨认尚需查证的人物线索。适用条件：已解码的人物关联控制记录。
    子功能：不让推断借助已证实的依据进入事实关系图。不适用条件：不决定原件的事实状态。
    """
    return note.source.startswith("clue.")


def _seal(scope, note, previous, *, clue=False):
    """功能名：计算标注与版本链的绑定摘要。
    适用条件：已知持有人范围、标注原件和直接前版。
    子功能：把范围、版本、链首、前版、类别、名称、正文及时间范围一并计入摘要。
    不适用条件：只检查内容绑定，不认证操作者或签发权限。
    """
    return ("clue." if clue else "") + digest(
        [
            "contact/clue/1" if clue else "contact/1",
            asdict(scope),
            note.id,
            note.event,
            previous,
            note.kind,
            note.title,
            note.body,
            note.occurred,
            note.until,
        ]
    )


def annotate(view, token, data, *, previous=None, until=None, correct=False, clue=False):
    """功能名：生成一条联系人控制记录变更。
    适用条件：已构造人物、关系、资料指针或经历对象，改版时提供原版。
    子功能：按类型编码，更新链首与时间，绑定摘要，选择新增、换版或更正。
    不适用条件：不直接写账本，不把标注当作可引用的事实。
    """
    kind = {
        Person: "person",
        Relation: "relation",
        Item: "contact_item",
        Experience: "experience",
    }[type(data)]
    id = identifier(view, token, kind)
    prior = previous.id if previous else None
    note = Note(
        id,
        "contacts",
        kind,
        kind,
        canonical(asdict(data)),
        previous.event if previous else id,
        previous.occurred if correct else view.horizon.valid_at,
        "pending",
        role="control",
        complete=False,
        until=until,
    )
    note = replace(note, source=_seal(view.scope, note, prior, clue=clue))
    return Change("correct" if correct else "change" if prior else "add", prior, note)


def _decode(row, scope):
    """功能名：按类别还原一版联系人标注。
    适用条件：输入是当前控制记录及其所属范围。
    子功能：核对编号、链首、标题和摘要，转换依据或别名序列，再按类型检查字段。
    不适用条件：不沿关系找人，不替调用者处理损坏的记录。
    """
    n = row.note
    check(
        n.id.startswith(n.kind + "-") and key(n.event) and n.title == n.kind, "control"
    )
    check(n.source == _seal(scope, n, row.predecessor, clue=tentative(n)), "control")
    fields = loads(n.body)
    check(type(fields) is dict, "control")
    if n.kind == "relation":
        fields["evidence"] = sequence(fields["evidence"])
        return Relation(**fields)
    check(n.until is None, "control")
    if n.kind == "person":
        fields["aliases"] = sequence(fields["aliases"])
        return Person(**fields)
    if n.kind == "experience":
        return Experience(**fields)
    return Item(**fields)


def records(view, *, include_expired=False):
    """功能名：逐链交还当前可用的标注版本。
    适用条件：关系网的三类控制记录都已启用，可选择是否包含到期记录。
    子功能：逐条复核类型、前版和归属，跳过异常记录，按链返回末版与历史编号。
    不适用条件：不退回已被替代的旧版，不让单条错误影响无关人物，不恢复视图外的撤回内容。
    """
    check(all(("contacts", k) in view.enabled for k in NETWORK_KINDS), "unavailable")
    versions = {}
    for row in view.controls:
        n = row.note
        if n.part != "contacts" or n.kind not in KINDS:
            continue
        try:
            data = _decode(row, view.scope)
            chain = versions.setdefault(n.event, [])
            if chain:
                old, before = chain[-1]
                check(
                    row.predecessor == old.note.id and type(data) is type(before),
                    "control",
                )
                if isinstance(data, Relation):
                    check(
                        (data.left, data.right, data.matter)
                        == (before.left, before.right, before.matter),
                        "control",
                    )
                if isinstance(data, (Item, Experience)):
                    check(
                        (data.person, data.matter) == (before.person, before.matter),
                        "control",
                    )
            else:
                check(n.event == n.id and row.predecessor is None, "control")
            chain.append((row, data))
        except (Rejected, KeyError, TypeError, ValueError, OverflowError, UnicodeError):
            continue
    for stable, chain in versions.items():
        if chain:
            row, data = chain[-1]
            if not row.archived and (
                row.state == "live" or (include_expired and row.state == "expired")
            ):
                yield stable, row, data, tuple(item.note.id for item, _ in chain)
