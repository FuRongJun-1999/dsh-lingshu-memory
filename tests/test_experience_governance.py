"""治理层的参考规则分层和偏好裁定。只使用内存中的合成账户。"""

from datetime import timedelta, timezone
from unittest import TestCase

from test_experience import EVENT, NOW, browse, decision, request, submit, three, write
from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Horizon, Note, Rejected, Scope
from lingshu.kernel.ledger import canonical
from lingshu.studio.session import Session


def approved(s):
    """功能名：批准合成库的一条参考规则。
    适用条件：当前时刻已知，且空库没有其他纠正。
    子功能：经过实际三次提名链路，返回获准版本号。
    不适用条件：替代人工在真实库下判断。
    """
    write(s, "decide", decision(s, three(s)))
    return browse(s, "promoted")["items"][0]["id"]


def preference(ident, body, days=0, *, tags=(), event=EVENT, until=None):
    """功能名：构造有明确来源和生效时刻的偏好。
    适用条件：同一合成事项或显式指定其他事项。
    子功能：区分记录时间和登记顺序。不适用条件：从自由文本推断归属。
    """
    return Change(
        "add",
        note=Note(
            ident,
            "contacts",
            "preference",
            "出行方式",
            body,
            event,
            NOW - timedelta(days=days),
            "ref-" + ident,
            tags=tags,
            until=until,
        ),
    )


def detail(s, row=None):
    """功能名：打开一组偏好的完整核对清单。
    适用条件：当前单组或已从多组中选定一组。
    子功能：固定当前头版本。不适用条件：跨组组合。
    """
    if row is None:
        (row,) = browse(s, "preferences")["items"]
    return request(s, "preference", id=row["id"], head=s.store.read().head)


def pick(group, ident):
    """功能名：声明选择和原因。
    适用条件：已有预览。
    子功能：附上预览指纹。不适用条件：自动同意。
    """
    return dict(
        id=group["id"],
        selection=ident,
        fingerprint=group["fingerprint"],
        basis="已逐条对照适用场合",
    )


class GovernanceCases(TestCase):
    def setUp(self):
        """功能名：隔离治理验证。
        适用条件：独立的内存库。
        子功能：可推进时钟。不适用条件：生产环境。
        """
        self.now = NOW
        self.s = Session(MemoryStore(Scope("book", "reader")), clock=lambda: self.now)

    def test_tiers(self):
        """功能名：验收四，30 天、90 天边界与恢复。
        适用条件：读同一版本且持有人未登记使用。
        子功能：核对同一瞬间不同时区、显式查询、回温和软归档。
        不适用条件：仅靠查询次数改变可见性。
        """
        s = self.s
        ident = approved(s)
        head = s.store.read().head
        self.assertFalse(request(s, "suggest", when="新书", head=head)["suggestions"])
        for seconds, level in (
            (30 * 86400 - 1, "hot"),
            (30 * 86400, "warm"),
            (90 * 86400 - 1, "warm"),
            (90 * 86400, "archived"),
        ):
            self.now = (NOW + timedelta(seconds=seconds)).astimezone(
                timezone(timedelta(hours=-6))
            )
            (record,) = browse(s, "promoted", "单位")["items"]
            self.assertEqual(record["usage"]["level"], level)
            self.assertEqual(record["usage"]["uses"], 0)
            cues = request(s, "suggest", when="新书入库", head=head)
            self.assertEqual(
                [x["id"] for x in cues["suggestions"]],
                [ident] if level == "hot" else [],
            )
            self.assertEqual(head, s.store.read().head)
        settings = dict(head=head, token="use-once")
        data = dict(rule=ident, basis="书号核对时重新看秤")
        write(s, "rule_use", data, **settings)
        self.assertTrue(write(s, "rule_use", data, **settings)["duplicate"])
        line = browse(s, "promoted")["items"][0]["usage"]
        self.assertEqual((line["level"], line["uses"], line["days"]), ("hot", 1, 0))
        self.assertEqual(
            len(
                request(s, "suggest", when="新书入库", head=s.store.read().head)[
                    "suggestions"
                ]
            ),
            1,
        )
        self.assertEqual(
            s.engine().snapshot(Horizon(self.now, self.now)).readable(EVENT),
            {"after-0", "after-1", "after-2"},
        )

    def test_no_attention_bypass(self):
        """功能名：验收四，未经采纳、已撤回或跨事项均不得回温。
        适用条件：持有人曾见过提名。
        子功能：尝试以提名编号、前版和旧引用恢复热度，验证拒绝。
        不适用条件：研究个性化推荐。
        """
        s = self.s
        draft = three(s)
        with self.assertRaises(Rejected):
            write(s, "rule_use", dict(rule=draft["id"], basis="待审"))
        write(s, "decide", decision(s, draft))
        ident = browse(s, "promoted")["items"][0]["id"]
        data = dict(rule=ident, basis="盘点")
        for extra in (dict(basis=""), dict(now=NOW), dict(days=1)):
            with self.assertRaises(Rejected):
                write(s, "rule_use", data | extra)
        with self.assertRaises(Rejected):
            write(s, "rule_use", data, event="无关")
        write(s, "rule_use", data)
        submit(s, Change("withdraw", "after-0"))
        self.assertFalse(
            request(s, "suggest", when="新书入库", head=s.store.read().head)[
                "suggestions"
            ]
        )
        with self.assertRaises(Rejected):
            write(s, "rule_use", data)

    def test_order_and_evidence(self):
        """功能名：验收五，具体场合优先、同级按生效时间排序。
        适用条件：晚到的旧说法、较新的通用偏好与具体场合并存。
        子功能：确认另一选择，验证所有原件和上一份裁定仍可核对。
        不适用条件：用裁定记录替换原始偏好。
        """
        s = self.s
        tags = ("对象：林舟", "场合：出差")
        submit(
            s,
            preference("taxi", "出租车", 2, tags=tags),
            preference("rail", "动车", 6, tags=tags),
            preference("bus", "公交", tags=tags[:1]),
        )
        group = detail(s)
        self.assertEqual(
            (group["recommended"], group["reason"]), ("taxi", "specific_recency")
        )
        self.assertEqual(len(group["entries"]), 3)
        self.assertEqual(group["status"], "pending")
        for bad in (
            {"selection": "absent"},
            {"fingerprint": "error"},
            {"basis": " "},
            {"permissions": "all"},
        ):
            with self.assertRaises(Rejected):
                write(s, "prefer", pick(group, "rail") | bad)
        write(s, "prefer", pick(group, "rail"))
        first = detail(s)
        self.assertEqual(first["decision"]["selection"], "rail")
        self.assertEqual(first["decision"]["basis"], "已逐条对照适用场合")
        with self.assertRaises(Rejected):
            write(s, "prefer", pick(group, "bus"))
        write(s, "prefer", pick(first, "bus"))
        self.assertEqual(detail(s)["decision"]["selection"], "bus")
        v = s.engine().snapshot(Horizon(NOW, NOW))
        self.assertEqual(v.readable(EVENT), {"taxi", "rail", "bus"})
        self.assertEqual(v.controls[-1].predecessor, first["decision"]["id"])
        self.assertEqual(v.controls[0].state, "superseded")

    def test_tie_and_recheck(self):
        """功能名：验收五，同时冲突不作建议，后到新证据要求重看。
        适用条件：同标题两份互异偏好，随后出现新原件。
        子功能：撤回已选择项不沿用，其他项不被静默覆盖。
        不适用条件：追认未选择的另一项。
        """
        s = self.s
        submit(s, preference("a", "步行", 3), preference("b", "骑车", 3))
        g = detail(s)
        self.assertIsNone(g["recommended"])
        self.assertEqual(g["reason"], "tie")
        write(s, "prefer", pick(g, "b"))
        submit(s, preference("c", "地铁", 1))
        self.assertEqual(detail(s)["status"], "pending")
        self.assertEqual(detail(s)["recommended"], "c")
        with self.assertRaises(Rejected):
            write(s, "prefer", pick(g, "a"))
        write(s, "prefer", pick(detail(s), "b"))
        submit(s, Change("withdraw", "b"))
        self.assertEqual(detail(s)["status"], "pending")
        self.assertNotIn("骑车", canonical(detail(s)))
        self.assertIsNone(detail(s)["decision"])

    def test_scopes(self):
        """功能名：验收五，人物、事项、场合与可见时间隔离。
        适用条件：有多名对象和一项即将到期的通用偏好。
        子功能：确认不同场合不相互竞争，到期后拒绝沿用选择，停用后不再读取。
        不适用条件：无据推断两名同名对象等价。
        """
        s = self.s
        t = ("对象：书坊",)
        submit(
            s,
            preference("mine", "通用", tags=t, until=NOW + timedelta(seconds=1)),
            preference("x", "更近", tags=t + ("场合:短途",)),
            preference("y", "更远", tags=t + ("场合:远途",)),
            preference("z", "未分配"),
            preference("other", "别人的", tags=("对象：他人",)),
            preference("out", "其他事项", tags=t, event="外出"),
        )
        rows = browse(s, "preferences")["items"]
        self.assertEqual({r["when"] for r in rows}, {"短途", "远途"})
        g = detail(s, rows[0])
        self.assertEqual(g["reason"], "specific")
        self.assertEqual(len(g["entries"]), 2)
        self.now += timedelta(seconds=1)
        self.assertEqual(browse(s, "preferences")["total"], 0)
        with self.assertRaises(Rejected):
            write(s, "prefer", pick(g, "mine"))
        s.enabled = ("library",)
        self.assertFalse(browse(s, "lessons")["preferences_enabled"])
        with self.assertRaises(Rejected):
            browse(s, "preferences")

    def test_limits(self):
        """功能名：验收五，边界不明或成员过多不能截断裁定。
        适用条件：多重场合标签和超限组合。
        子功能：显示待核原因，不发选择建议。
        不适用条件：自动改写含混标签。
        """
        s = self.s
        submit(
            s,
            preference("mixed", "不明", tags=("场合：远途", "场合：出差")),
            *[preference(f"x{n}", str(n)) for n in range(33)],
        )
        rows = browse(s, "preferences")["items"]
        self.assertEqual({r["reason"] for r in rows}, {"labels", "limit"})
        for row in rows:
            self.assertEqual(row["status"], "incomplete")
            with self.assertRaises(Rejected):
                detail(s, row)

    def test_literals_and_objections(self):
        """功能名：对象和具体值保持原样，异议不会因停用部件消失。
        适用条件：两个编号仅大小写不同，有一条新反证。
        子功能：保留指代范围，确认反证阻止使用后旧裁决和材料一起退出。
        不适用条件：判断两个名称是否为同一人。
        """
        s = self.s
        tag = ("对象：A",)
        submit(
            s,
            preference("first", "A", tags=tag),
            preference("second", "a", tags=tag),
            preference("other", "他人", tags=("对象:a",)),
        )
        g = detail(s)
        self.assertEqual(g["reason"], "tie")
        self.assertEqual(len(g["entries"]), 2)
        write(s, "prefer", pick(g, "first"))
        submit(
            s,
            Change(
                "add",
                note=Note(
                    "veto",
                    "diary",
                    "event",
                    "需重查",
                    "不确定",
                    EVENT,
                    NOW,
                    "ref",
                    against=("first",),
                ),
            ),
        )
        s.enabled = ("contacts", "library")
        self.assertFalse(browse(s, "preferences")["items"])
        with self.assertRaises(Rejected):
            write(s, "prefer", pick(g, "first"))
