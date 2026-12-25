"""在单个事项中，将当前人物、图书馆、经历登记与直接关系投影到六问。"""

from dataclasses import asdict

from ..kernel import Change, Horizon
from ..kernel import self_view as six
from ..kernel.ledger import digest
from ..kernel.model import check, text
from .catalog_records import annotation, decode
from .contact_records import NETWORK_KINDS
from .episode_records import KIND as EPISODE, Register
from .network import Network

KIND = ("library", "self_pin")


def _ref(n):
    """功能名：标明个人原件所处版本。
    适用条件：来源已经在本事项复核，或为持有人确选的人物标注。
    子功能：给出不可复用的版号、日期和所属部件。
    不适用条件：不输出其他事项、人物别名或控制正文。
    """
    return dict(
        id=n.id,
        version=digest(asdict(n)),
        part=n.part,
        kind=n.kind,
        title=n.title if n.role != "control" else "",
        at=n.occurred.isoformat(),
    )


def _person(card):
    """功能名：只引用人物的指定版次。
    适用条件：当前联系人中可见的人物。
    子功能：以稳定编号区分同名，修订后要求重认。
    不适用条件：不用显示名称推断同一人。
    """
    return dict(
        id=card["id"],
        version=card["edition"],
        part="contacts",
        kind="person",
        title=card["name"],
        at=card["since"],
    )


class Personal:
    """控制记录只引用选择，不进入普通记忆的证明链。"""

    def __init__(self, view, event):
        """功能名：按事项恢复六问登记。
        适用条件：使用当前双时间视图。
        子功能：只接受现行标注，逐版本匹配持有人选中的人物。
        不适用条件：不自动将项目拥有者、同名人物和执行者等同。
        """
        check(text(event, 96) and KIND in view.enabled, "unavailable")
        self.event, self.view = event, view
        self.pins, self.rows = {}, {}
        for row in view.controls:
            n = row.note
            if (
                (n.part, n.kind) != KIND
                or n.event != event
                or row.archived
                or row.state != "live"
            ):
                continue
            data = decode(view.scope, row)
            index = six.validate_pin(data)
            check(data["selection"] is not None and index not in self.pins, "integrity")
            self.pins[index], self.rows[index] = data, row
        self.network = (
            Network(view)
            if all(("contacts", k) in view.enabled for k in NETWORK_KINDS)
            else None
        )
        self.me = None
        self.answers = {k: {} for k in six.QUESTIONS}
        if self.network is None:
            return
        for pid, person in self.network.people.items():
            self.answers["identity"][pid] = six.Answer(
                pid,
                person["name"],
                person["caption"],
                [_person(person)],
                {"person": pid},
            )
        index = ("identity", 0)
        if index not in self.pins:
            return
        ref = self.pins[index]["selection"]
        me = self.resolve("identity", ref["id"])
        if me is None or me.pointer("identity") != ref:
            return
        self.me = me
        # 明确解除后再选回同一个人，也不能悄悄复活以前的登记。
        self.anchor = [*me.sources, _ref(self.rows[index].note)]
        self._library()
        self._episodes()
        self._relations()

    def _library(self):
        """功能名：选取持有人可声明的价值原则。
        适用条件：当前事项中可直接引用的图书馆陈述。
        子功能：排除假设、推导、异议与代述，保留原话。
        不适用条件：不把阅读频率或情绪直接归纳成价值观。
        """
        for rid in sorted(self.view.readable(self.event)):
            n = self.view.live[rid]
            if (
                n.root
                and not n.against
                and (n.part, n.kind, n.origin) == ("library", "claim", "stated")
            ):
                self.answers["values"][rid] = six.Answer(
                    rid, n.title, n.body, [*self.anchor, _ref(n)]
                )

    def _episodes(self):
        """功能名：沿经历的角色和阶段核对意向、行动与能力。
        适用条件：日记启用，人物与本事项的登记均可复核。
        子功能：目标归计划人，完成归执行人，复测另计。通过的核验须带方法、版本与输入。
        不适用条件：未指名、只查阅、只开始、训练样本或初复测相反均不证明能力。
        """
        if EPISODE not in self.view.enabled:
            return
        book = Register(self.view, self.event)
        for eid, links in book.cards.items():
            sources = [*self.anchor, _ref(book.rows[eid].note)]
            if links.get("plan", {}).get("person") == self.me.id:
                n = book.sources[links["plan"]["id"]]
                self.answers["goals"][eid] = six.Answer(
                    eid, n.title, n.body, [*sources, _ref(n)], {"stage": "plan"}
                )
            first, repeat = book.trial(links), book.trial(links, "repeat")
            disagreement = bool(first and repeat and first.passed != repeat.passed)
            for role, end, result in (
                ("start", "finish", "result"),
                ("repeat", "repeat", "repeat"),
            ):
                if links.get(role, {}).get("person") != self.me.id or end not in links:
                    continue
                n = book.sources[links[end]["id"]]
                refs = [
                    *sources,
                    *[
                        _ref(book.sources[links[k]["id"]])
                        for k in ("start", "finish", "result", "repeat")
                        if k in links
                    ],
                ]
                trial = book.trial(links, result)
                details = dict(
                    stage=end,
                    passed=trial.passed if trial else None,
                    disagreement=disagreement,
                )
                self.answers["actions"][eid] = six.Answer(
                    eid, n.title, n.body, refs, details
                )
                if (
                    trial
                    and trial.passed
                    and trial.split in ("check", "transfer")
                    and not disagreement
                ):
                    original = book.sources[links[result]["id"]]
                    self.answers["skills"][eid] = six.Answer(
                        eid,
                        trial.method,
                        original.body,
                        refs,
                        dict(
                            **details,
                            method_version=trial.version,
                            split=trial.split,
                            inputs=dict(trial.inputs),
                        ),
                    )

    def _relations(self):
        """功能名：提取当前人物直接参与的关系。
        适用条件：联系人网络中关系有效且全部依据属于本事项。
        子功能：区分对方指向我、我指向对方与双向，固定对方和边的版次。
        不适用条件：不沿朋友的朋友传播关系或读写权。
        """
        for edge in self.network.adjacent[self.me.id, self.event]:
            outgoing = edge["left"] == self.me.id
            other = self.network.people[edge["right" if outgoing else "left"]]
            direction = "both" if edge["symmetric"] else ("out" if outgoing else "in")
            refs = [
                *self.anchor,
                _person(other),
                _ref(self.network.editions[edge["edition"]][0]),
            ]
            refs.extend(_ref(self.view.live[rid]) for rid in edge["evidence"])
            self.answers["relationships"][edge["id"]] = six.Answer(
                edge["id"],
                other["name"],
                edge["label"],
                refs,
                {"counterparty": other["id"], "direction": direction},
            )

    def resolve(self, facet, rid):
        """功能名：按本次投影取回候选。
        适用条件：同一事项的精确问题和原件。
        子功能：只查通过角色及可见性判定的集合。
        不适用条件：没有近似匹配回退。
        """
        return self.answers[facet].get(rid)

    def display(self, when, *, local=False, editable=False):
        """功能名：显示个人事项内的六问。
        适用条件：发送给本机或固定事项的只读入口。
        子功能：将项目持有人与被描述的人物分开，提供下一步核对提示。
        不适用条件：不对外提供编辑依据或候选。
        """
        editor = None
        if local:
            editor = dict(
                head=self.view.head,
                can_confirm=editable,
                anchored=self.me is not None,
                mode="personal",
            )
        return six.project(
            self.pins,
            self.resolve,
            when=when,
            editor=editor,
            binding=dict(
                mode="personal",
                project=self.view.scope.project,
                event=self.event,
                owner=self.view.scope.owner,
                subject=self.me.id if self.me else None,
            ),
        )

    def options(self, facet, query):
        """功能名：本机按问题查看可选原件。
        适用条件：持有人在六问编辑前检查候选。
        子功能：允许按姓名、标题或编号缩小范围，显示截断。
        不适用条件：不向普通召回交付候选。
        """
        matches = [
            a
            for a in self.answers[facet].values()
            if any(query.casefold() in t.casefold() for t in (a.title, a.id, a.text))
        ]
        return dict(
            options=[a.show(facet) for a in matches[:12]], more=len(matches) > 12
        )

    def change(self, args, at):
        """功能名：生成一条可回放的六问变更。
        适用条件：本机持有人明确确认选中的原件和场合。
        子功能：新增、订正或解除，保留旧版依据，避免把登记写成新事实。
        不适用条件：不改原件、他人标注或授权表。
        """
        pin = args["pin"]
        six.check_change(self.pins, pin, self.resolve)
        prior = self.rows.get(six.validate_pin(pin))
        if pin["selection"] is None:
            return Change("withdraw", prior.note.id)
        return annotation(
            self.view.scope,
            args["token"],
            *KIND,
            "六问登记",
            self.event,
            prior.note.occurred if prior else at,
            pin,
            prior.note.id if prior else None,
        )


def run(engine, event, action, args, now, *, editable):
    """功能名：执行本机个人六问请求。
    适用条件：当前工作台绑定的库、部件、时钟与事项。
    子功能：读后复查账本，写入走原子编辑和原回执重放。
    不适用条件：不接受外部指定历史时点或自选持有人。
    """
    six.validate_request(action, args)
    check(editable is True or action == six.READ, "markdown_upgrade_required")
    if action == six.CONFIRM:

        def build(base):
            """功能名：在原快照内复核一次选择。
            适用条件：按编辑契约提交或重放。
            子功能：从存储的原件重新构造被选内容。
            不适用条件：不信任客户端提交的正文。
            """
            return (Personal(base.view, event).change(args, base.known),)

        return asdict(
            engine.submit_edit(
                build, expected=args["head"], token=args["token"], known=now
            )
        )
    view = engine.snapshot(Horizon(now, now))
    board = Personal(view, event)
    if action == six.OPTIONS:
        check(args["head"] == view.head, "stale_snapshot")
        result = board.options(args["facet"], args["query"])
    else:
        result = board.display(args.get("when", ""), local=True, editable=editable)
    engine.validate(view)
    return result
