"""个人事项六问复用实际的联系人网络、经历登记和可读性判定。"""

from datetime import UTC, datetime
from unittest import TestCase
from uuid import uuid4

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Horizon, Note, Rejected, Scope, Trial
from lingshu.kernel.ledger import canonical
from lingshu.plugins import episodes
from lingshu.plugins.contact_records import Person, Relation, annotate
from lingshu.plugins.self_view import Personal
from lingshu.studio.session import Session

EVENT = "校对目录"


def ask(s, action="self_view", *, event=EVENT, **params):
    """功能名：用工作台格式操作六问。
    适用条件：个人合成库。
    子功能：每次绑定当前配置、事项和参数。
    不适用条件：不模拟已批准的真实操作。
    """
    return s.request(dict(op=action, config=s.config, event=event, params=params))


def submit(s, *changes):
    """功能名：提交合成的普通原件或标注。
    适用条件：单人测试。
    子功能：沿真实账本复核版本。
    不适用条件：不直接编辑存储。
    """
    return s.engine().submit(
        changes, expected=s.store.read().head, known=s.now(), token=uuid4().hex
    )


def seed(s, *, passed=True, repeat=None, split="check", assigned=True):
    """功能名：建立有重名、归属和方向的校对经历。
    适用条件：空白合成账本。
    子功能：分开目标、开始、完成、实测、他人复测和有向关系。
    不适用条件：不替持有人确认六问。
    """
    now = s.now()
    view = s.engine().snapshot(Horizon(now, now))
    edits = [
        annotate(view, k, Person(name, caption, ()))
        for k, name, caption in (
            ("one", "小砚", "逐页校对的助手"),
            ("two", "小砚", "复核员"),
            ("third", "小溪", "记录人"),
        )
    ]
    me, peer, third = [e.note.id for e in edits]
    for k, left, right, rid in (
        ("forward", peer, me, "agreement"),
        ("elsewhere", third, peer, "unrelated"),
    ):
        edits.append(
            annotate(view, k, Relation(left, right, "复核", EVENT, False, (rid,)))
        )
    for rid, part, kind, title, body in (
        (
            "agreement",
            "contacts",
            "agreement",
            "复核约定",
            "复核员负责核对助手提交的目录。",
        ),
        ("unrelated", "contacts", "agreement", "另一项约定", "无关的联系。"),
        ("rule", "library", "claim", "保留原文", "出处不明确时先复核来源。"),
        ("plan", "library", "goal", "校对书目", "按原件核对上架清单。"),
        ("start", "diary", "event", "开始核对", "打开了目录。"),
        ("finish", "diary", "event", "校对了十二条书目", "完成本次目录核对。"),
        ("result", "diary", "trial", "目录抽查", "登记实测结果。"),
        ("repeat", "diary", "trial", "复核员复测", "换人复测。"),
    ):
        if rid == "repeat" and repeat is None:
            continue
        trial = (
            Trial(
                "逐页核对",
                "v1",
                split,
                (("纸质目录", True),),
                passed if rid == "result" else repeat,
            )
            if kind == "trial"
            else None
        )
        edits.append(
            Change(
                "add",
                note=Note(
                    rid,
                    part,
                    kind,
                    title,
                    body,
                    EVENT,
                    now,
                    rid,
                    origin="observed" if part == "diary" else "stated",
                    trial=trial,
                ),
            )
        )
    submit(s, *edits)
    links = {k: {"id": k} for k in ("plan", "start", "finish", "result")}
    links["plan"]["person"] = me
    if assigned:
        links["start"]["person"] = me
    if repeat is not None:
        links["repeat"] = dict(id="repeat", person=peer)
    episodes.run(
        s.engine(),
        "save_episode",
        dict(event=EVENT, links=links, token="episode", previous=None),
        expected=s.store.read().head,
        now=s.now(),
    )
    return me, peer


def options(s, facet, query=""):
    """功能名：获取持有人本次的选项。
    适用条件：已绑定事项。
    子功能：使用最新快照核对候选。
    不适用条件：不返回其他事项。
    """
    return ask(
        s, "self_candidates", facet=facet, head=s.store.read().head, query=query
    )["options"]


def confirm(s, facet, *, query="", when="", slot=0):
    """功能名：确认一个精确版本。
    适用条件：有且只有一条相符选项。
    子功能：保留重放参数。
    不适用条件：不凭同名选择人物。
    """
    choices = options(s, facet, query)
    assert len(choices) == 1, facet
    pin = dict(facet=facet, slot=slot, selection=choices[0]["selection"], when=when)
    args = dict(confirmed=True, head=s.store.read().head, token=uuid4().hex, pin=pin)
    ask(s, "self_confirm", **args)
    return args


def exposed(s):
    """功能名：取不带本机候选的六问。
    适用条件：模拟固定事项的只读交付。
    子功能：仅提取对外字段。
    不适用条件：不改变查询时点。
    """
    now = s.now()
    board = Personal(s.engine().snapshot(Horizon(now, now)), EVENT)
    return {row["facet"]: row["entries"] for row in board.display("")["questions"]}


class PersonalSelfTests(TestCase):
    def setUp(self):
        """功能名：固定合成时间与所有者。
        适用条件：每次独立内存测试。
        子功能：建立处于当前时刻的全功能工作台。
        不适用条件：不加载本机项目。
        """
        self.s = Session(
            MemoryStore(Scope("compiled", "owner")),
            clock=lambda: datetime(2025, 5, 7, tzinfo=UTC),
        )

    def test_six(self):
        """功能名：验证完整链路与失效传播。
        适用条件：已选具体人物和六份依据。
        子功能：检查实测输入、角色、关系方向、跨事项隔离、撤回后按依赖失效。
        不适用条件：不把已确认说明当作任何新证据。
        """
        s = self.s
        me, peer = seed(s)
        self.assertFalse(any(exposed(s).values()))
        self.assertEqual(len(options(s, "identity", "小砚")), 2)
        self.assertEqual(options(s, "goals"), [])
        confirm(s, "identity", query=me)
        for facet in ("values", "goals", "skills", "actions", "relationships"):
            confirm(s, facet)
        result = exposed(s)
        self.assertEqual(len(result), 6)
        self.assertTrue(all(len(rows) == 1 for rows in result.values()))
        self.assertEqual(result["identity"][0]["selection"]["id"], me)
        self.assertEqual(
            result["relationships"][0]["details"],
            dict(counterparty=peer, direction="in"),
        )
        self.assertEqual(result["skills"][0]["details"]["inputs"], {"纸质目录": True})
        self.assertEqual(result["goals"][0]["details"]["stage"], "plan")
        self.assertNotIn("另一项约定", canonical(result))
        self.assertIsNone(ask(s, event="另一件事")["binding"]["subject"])
        self.assertEqual(s.store.read().commits[-1].changes[0].note.role, "control")
        self.assertNotIn("复核员", s.store.read().commits[-1].changes[0].note.body)
        submit(s, Change("withdraw", "finish"), Change("withdraw", "agreement"))
        result = exposed(s)
        for facet in ("skills", "actions", "goals", "relationships"):
            self.assertEqual(result[facet], [])
        self.assertTrue(result["values"])

    def test_reassign(self):
        """功能名：验证人物切换与重复操作。
        适用条件：同名者分别承担计划和复测。
        子功能：核对换人后无旧自述、旧技能或旧计划复活，复测仍归复测人。
        不适用条件：不根据人名、所在会话或显示顺序猜身份。
        """
        s = self.s
        me, peer = seed(s, repeat=True)
        original = confirm(s, "identity", query=me)
        self.assertTrue(ask(s, "self_confirm", **original)["duplicate"])
        confirm(s, "goals")
        confirm(s, "values")
        confirm(s, "identity", query=peer)
        self.assertFalse(exposed(s)["goals"])
        self.assertFalse(options(s, "goals"))
        self.assertEqual(options(s, "actions")[0]["details"]["stage"], "repeat")
        confirm(s, "identity", query=me)
        self.assertFalse(exposed(s)["values"])
        self.assertTrue(options(s, "goals"))
        self.assertNotIn("出处不明确", canonical(ask(s)))
        fresh = confirm(s, "values", when="校样")
        self.assertNotIn("出处不明确", canonical(exposed(s)))
        self.assertIn("出处不明确", canonical(ask(s, when="校样")))
        args = dict(
            fresh,
            token="unlink",
            head=s.store.read().head,
            pin=dict(fresh["pin"], selection=None, when=""),
        )
        ask(s, "self_confirm", **args)
        self.assertNotIn("出处不明确", canonical(ask(s, when="校样")))

    def test_trials(self):
        """功能名：验证技能需要本人的、符合目的且通过的实测。
        适用条件：多种有效的经历登记。
        子功能：没有指定人、训练、失败、复核相反分别判定。
        不适用条件：不将做过等同于做成。
        """
        for config in (
            dict(repeat=False),
            dict(passed=False),
            dict(split="learn"),
            dict(assigned=False),
        ):
            with self.subTest(config=config):
                s = Session(MemoryStore(Scope("trial", "owner")))
                me, _ = seed(s, **config)
                confirm(s, "identity", query=me)
                self.assertFalse(options(s, "skills"))
                actions = options(s, "actions")
                self.assertEqual(bool(actions), config.get("assigned", True))
                if "repeat" in config:
                    self.assertIs(actions[0]["details"]["disagreement"], True)

    def test_objection_and_pause(self):
        """功能名：验证反证与停用。
        适用条件：已确认原则，随后出现反证。
        子功能：已确认项仍须响应反证、部件关闭、暂停和旧配置。
        不适用条件：不自动撤销用户的原始决定。
        """
        s = self.s
        me, _ = seed(s)
        confirm(s, "identity", query=me)
        confirm(s, "values")
        args = dict(op="self_view", event=EVENT, config=s.config, params={})
        with self.assertRaises(Rejected):
            s.request(dict(args, at="2020-01-10"))
        submit(
            s,
            Change(
                "add",
                note=Note(
                    "deny",
                    "diary",
                    "event",
                    "分歧",
                    "出现相反证据",
                    EVENT,
                    s.now(),
                    "independent",
                    "observed",
                    against=("rule",),
                ),
            ),
        )
        self.assertFalse(exposed(s)["values"])
        s.request(
            dict(op="configure", enabled=["library"], config=s.config, paused=False)
        )
        self.assertFalse(any(exposed(s).values()))
        with self.assertRaises(Rejected):
            s.request(args)
        s.request(
            dict(op="configure", enabled=["library"], config=s.config, paused=True)
        )
        with self.assertRaisesRegex(Rejected, "paused"):
            ask(s)
