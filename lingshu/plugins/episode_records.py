"""持有人明确声明的经历关系。只引用确切原件，不复制正文或凭相似度推定操作者。"""

from collections import defaultdict

from ..kernel.model import Rejected, check, key, text
from .catalog_records import decode
from .contact_records import NETWORK_KINDS, Person, records

KIND = ("diary", "episode")
ACTORS = ("read", "plan", "start", "repeat")
UNIQUE = ("read", "start", "finish", "abort", "result", "repeat")
EVENT = {("diary", "event", "observed")}
TRIAL = {("diary", "trial", "observed")}
ROLES = {
    "paper": {("library", "claim", "stated"), ("diary", "message", "stated")},
    "read": EVENT,
    "plan": {("library", "goal", "stated")},
    "start": EVENT,
    "finish": EVENT,
    "abort": EVENT,
    "result": TRIAL,
    "repeat": TRIAL,
}
BEFORE = (
    ("paper", "read"),
    ("plan", "start"),
    ("plan", "result"),
    ("start", "abort"),
    ("start", "finish"),
    ("finish", "result"),
    ("result", "repeat"),
)


def source_roles(note):
    """功能名：按原件的部件、种类和取得方式选择用途。
    适用条件：当前事项内可读、完整的直接原件。
    子功能：分开陈述、目标、现场观察和带标签的试验。
    不适用条件：推测、争议、转述和管理记录不能代替观察。
    """
    if not note.root or not note.complete or note.against:
        return []
    triple = note.part, note.kind, note.origin
    return [role for role, kinds in ROLES.items() if triple in kinds]


def _sequence(notes, links):
    """功能名：核对单次经历的阶段和对照条件。
    适用条件：各角色已经逐项绑定当前原件和可用人物。
    子功能：检查先后、互斥、缺项和复测的双人双来源、同方法同口径。
    不适用条件：角色归属来自持有人，不能证明两次执行相互独立。
    """
    check("read" not in notes or "paper" in notes, "episode_sequence")
    check(not ({"abort", "finish"} <= notes.keys()), "episode_sequence")
    check(
        not ({"abort", "finish"} & notes.keys()) or "start" in notes, "episode_sequence"
    )
    check(
        not ({"result", "start"} <= notes.keys()) or "finish" in notes,
        "episode_sequence",
    )
    for first, last in BEFORE:
        if first in notes and last in notes:
            check(notes[first].occurred <= notes[last].occurred, "episode_time")
    if "repeat" not in notes:
        return
    check({"finish", "result"} <= notes.keys(), "episode_repeat")
    first, second = notes["result"], notes["repeat"]
    actor, other = links["start"].get("person"), links["repeat"].get("person")
    a, b = first.trial, second.trial
    check(
        actor
        and other
        and actor != other
        and first.source != second.source
        and (a.method, a.version, a.split) == (b.method, b.version, b.split)
        and dict(a.inputs) == dict(b.inputs),
        "episode_repeat",
    )


def _decode(view, row):
    """功能名：核对经历登记的管理封装。
    适用条件：回放当前版本，可能遇到低层导入的异常内容。
    子功能：只接受校验相符、字段精确的一组角色绑定。
    不适用条件：损坏的登记不能回退采用上一版，也不自动修补。
    """
    data = decode(view.scope, row)
    check(type(data) is dict and set(data) == {"links"}, "episode_fields")
    links = data["links"]
    check(
        type(links) is dict and links and links.keys() <= ROLES.keys(), "episode_fields"
    )
    return links


class Register:
    """单次请求内的经历目录。原件改版或人员停用时保留管理入口，暂停向外提供判断。"""

    def __init__(self, view, event):
        """功能名：在同一快照内整理可用原件、联系人和经历。
        适用条件：事项名明确，查看、修改或核查一次经历。
        子功能：过滤失效材料，检查人物首次登记时间，拒绝重叠绑定和坏记录。
        不适用条件：不借用其他事项的结果，不把停用的联系人改成匿名重新放行。
        """
        check(text(event, 96), "episode_event")
        self.view, self.event = view, event
        self.sources, self.people, self.rows, self.cards = {}, {}, {}, {}
        self._reserved = defaultdict(set)
        if KIND not in view.enabled:
            return
        for ident in view.readable(event):
            note = view.live[ident]
            if source_roles(note):
                self.sources[ident] = note
        self._created = {
            r.note.id: r.revision for r in view.controls if r.note.part == "contacts"
        }
        if all(("contacts", k) in view.enabled for k in NETWORK_KINDS):
            self.people = {
                ident: data
                for ident, _, data, _ in records(view)
                if isinstance(data, Person) and ident in self._created
            }
        for row in view.controls:
            n = row.note
            if (
                (n.part, n.kind) != KIND
                or n.event != event
                or row.archived
                or row.state != "live"
            ):
                continue
            self.rows[n.id] = row
            try:
                links = _decode(view, row)
                # 即使人员停用或材料有争议，也不得把同一原件另行认领。
                for role in UNIQUE:
                    ref = links.get(role)
                    if type(ref) is dict and key(ref.get("id")):
                        self._reserved[ref["id"]].add(n.id)
                self.validate(links, revision=row.revision)
            except (Rejected, ValueError, TypeError, OverflowError, RecursionError):
                continue
            self.cards[n.id] = links
        for owners in self._reserved.values():
            if len(owners) > 1:
                for ident in owners:
                    self.cards.pop(ident, None)

    def validate(self, links, *, previous=None, revision=None):
        """功能名：精确检查经历中的每一项引用。
        适用条件：本人提交或回放一组角色，回放附带登记版本。
        子功能：拒绝错类型、未来材料、一件多用、跨卡重复认领与无效人物。
        不适用条件：同名和同一会话不构成同一人，不核实声明的真实性。
        """
        check(
            type(links) is dict and links and links.keys() <= ROLES.keys(),
            "episode_fields",
        )
        notes, used = {}, set()
        for role, ref in links.items():
            allowed = {"id", "person"} if role in ACTORS else {"id"}
            check(
                type(ref) is dict and ref.keys() <= allowed and key(ref.get("id")),
                "episode_fields",
            )
            ident = ref["id"]
            note = self.sources.get(ident)
            check(note and role in source_roles(note), "episode_source")
            check(ident not in used, "episode_duplicate")
            used.add(ident)
            if revision is not None:
                check(self.view.editions[ident].revision < revision, "episode_time")
            elif role in UNIQUE:
                check(
                    not (self._reserved.get(ident, set()) - {previous}),
                    "episode_duplicate",
                )
            if "person" in ref:
                actor = ref["person"]
                check(key(actor) and actor in self.people, "episode_person")
                check(
                    revision is None or self._created[actor] < revision, "episode_time"
                )
            notes[role] = note
        _sequence(notes, links)

    def trial(self, links, role="result"):
        """功能名：取得登记对应的原始试验标签。
        适用条件：链接已通过本快照逐项核查。
        子功能：按初测或复测取值，缺失时保留空值。
        不适用条件：不根据题名、正文或接手者的自述填补结果。
        """
        return self.sources[links[role]["id"]].trial if role in links else None

    def requirement(self, ident, role):
        """功能名：复算工作任务所需的一次通过或双人一致通过。
        适用条件：引用一张确切经历，要求试验通过或另有同条件的他人复测通过。
        子功能：区分缺失、无结果、未通过、复测不一致和缺少复测。
        不适用条件：不把一次试验当作任务验收，不向接手者提供人物和输入。
        """
        links = self.cards.get(ident)
        reason = None
        if not links:
            reason = "missing"
        else:
            first, other = self.trial(links), self.trial(links, "repeat")
            if not first:
                reason = "no_result"
            elif other and first.passed != other.passed:
                reason = "disagree"
            elif not first.passed:
                reason = "failed"
            elif role == "repeat" and not other:
                reason = "no_repeat"
        return {
            "role": role,
            "id": ident if links else None,
            "title": "试验通过" if role == "trial" else "双人复测通过",
            "review": None,
            "state": "missing" if not links else "pending" if reason else "met",
            **({"reason": reason} if reason else {}),
        }
