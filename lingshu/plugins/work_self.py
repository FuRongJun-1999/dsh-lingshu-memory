"""一个实例只有一份人格六问，旧事项六问保留独立入口。"""

from __future__ import annotations

from ..kernel import self_view as six
from ..kernel.ledger import digest
from ..kernel.model import check
from .contact_records import NETWORK_KINDS
from .network import Network, ContactIndex
from .self_view import Personal, _person
from .work_people import ContactRows


class Common(Personal):
    """沿用原来的实测、经历和直接关系核对规则，以人格为主体。"""

    def __init__(self, d, active, principles, sections):
        """功能名：组装人格六问。适用条件：本机持有人查看当前人格。
        子功能：区分生效提示、附加依据和普通共同材料，按卡号锚定本人。不适用条件：不从姓名、会话标题或事项推定主体。
        """
        self.d = d
        self.view = d.view
        self.active = active
        self.pins = {}
        self.rows = {}
        self.me = None
        self.background = {"values": principles}
        self.materials = []
        known = {
            "身份": "identity",
            "目标": "goals",
            "原则": "values",
            "关系": "relationships",
        }
        if active["confirmed"]:
            for block in sections:
                if block["title"] not in known or not block["body"].strip():
                    continue
                facet = known[block["title"]]
                self.background[facet] = (
                    self.background.get(facet, "") + "\n" + block["body"]
                ).strip()
            self.background.setdefault(
                "identity", "已确认完整人格说明。请在「人格」查看全文。"
            )
        self.answers = {k: {} for k in six.QUESTIONS}
        self.head = digest(
            [
                self.view.scope.owner,
                self.view.head,
                active["version"],
                sorted(self.view.enabled),
                [rows[-1]["version"] for rows in d.book.history.values()],
            ]
        )
        for token, value in d.book.items("six"):
            pin = value["pin"]
            index = six.validate_pin(pin)
            check(token == self.index(pin), "integrity")
            if pin["selection"] is not None:
                self.pins[index] = pin
        for i, row in reversed(list(d.live.items())):
            n = row.note
            if (
                d.assigned[n.id].area == "common"
                and d.valid(i)
                and not d.inactive(d.placement(i)["matter"])
                and not d.placement(i).get("reference_for")
            ):
                self.materials.append(
                    dict(
                        id=i,
                        title=n.title,
                        part=n.part,
                        verified=n.id in self.view.ready,
                    )
                )
                if len(self.materials) == 12:
                    break
        self.network = None
        if not all(("contacts", k) in self.view.enabled for k in NETWORK_KINDS):
            return
        self.network = Network(self.view, index=ContactRows(ContactIndex(), d.book))
        for pid, card in self.network.people.items():
            if pid in d.people and self.access(pid):
                self.answers["identity"][pid] = six.Answer(
                    pid, card["name"], card["caption"], [_person(card)], {"person": pid}
                )
        saved = self.pins.get(("identity", 0))
        if not saved:
            return
        ref = saved["selection"]
        me = self.resolve("identity", ref["id"])
        if not me or me.pointer("identity") != ref:
            return
        self.me = me
        self.anchor = [
            *me.sources,
            dict(
                id="six.identity.0",
                version=d.book.current("six", "six.identity.0")["version"],
                part="library",
                kind="self_pin",
                title="人格六问本人",
                at=None,
            ),
        ]
        for event in sorted(
            {
                n.event
                for n in self.view.live.values()
                if d.assigned[n.id].area == "common"
            }
        ):
            self.event = event
            self._library()
            self._episodes()
            self._relations()
        for key, rows in self.answers.items():
            for rid, answer in list(rows.items()):
                if not all(self.access(s["id"]) for s in answer.sources):
                    del rows[rid]

    def access(self, rid):
        """功能名：校对共同素材。适用条件：核对人格六问每项依据。
        子功能：原件必须来自共同范围，人物卡为持有人明确选择的公开卡。排除私密、争议和失效状态。不适用条件：不授权跨人格读取。
        """
        if rid == "six.identity.0":
            return True
        d = self.d
        route = d.assigned.get(rid)
        if not route or route.area == "session":
            return False
        i = d.roots.get(rid)
        if i in d.live:
            return (
                route.area == "common"
                and d.live[i].note.id == rid
                and d.valid(i)
                and not d.inactive(d.placement(i)["matter"])
                and rid in self.view.ready
            )
        if i in d.people or i in d.links:
            return d.valid(i) and not d.inactive(d.placement(i)["matter"])
        return i in d.facets and route.area == "common"

    @staticmethod
    def index(pin):
        """功能名：标明持有人选择的回答位置。适用条件：已核对的六问关联。
        子功能：按问题和序号区分。不适用条件：不以工作身份和事项命名。
        """
        facet, slot = six.validate_pin(pin)
        return f"six.{facet}.{slot}"

    def board(self, when):
        """功能名：展示人格和追加依据。适用条件：无记忆也可打开。
        子功能：仅呈现已生效的固定内容与明确选中的依据。不适用条件：不把自述、计划或核对材料当成实测。
        """
        result = six.project(
            self.pins,
            self.resolve,
            when=when,
            editor=dict(
                head=self.head,
                can_confirm=True,
                anchored=self.me is not None,
                mode="persona",
            ),
            binding=dict(
                mode="persona",
                owner=self.view.scope.owner,
                subject=self.me.id if self.me else None,
                scope="当前人格 · 全部事项共享",
            ),
        )
        for q in result["questions"]:
            if q["facet"] in self.background:
                q["profile"] = self.background[q["facet"]]
                q["status"] = "confirmed"
        return dict(
            result, profile_version=self.active["version"], materials=self.materials
        )

    def prepare(self, pin):
        """功能名：只为六问登记关联。适用条件：持有人已勾选核对版本。
        子功能：按原有场合、重复和内容指纹约束提交，不写人格层。不适用条件：不把记忆批准当作人格确认。
        """
        six.check_change(self.pins, pin, self.resolve)
        ids = []
        if pin["selection"]:
            answer = self.resolve(pin["facet"], pin["selection"]["id"])
            ids = [
                self.d.roots[r["id"]] for r in answer.sources if r["id"] in self.d.roots
            ]
        self.d.book.put("six", self.index(pin), dict(pin=pin, refs=ids))
