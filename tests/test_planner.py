"""计划、优先级、工作树与定量验收。独立日期和角色预期均为合成值。"""

import ast
import re
import unittest
from dataclasses import fields, replace
from datetime import UTC, datetime, timedelta
from itertools import product
from pathlib import Path
from unittest.mock import patch

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Engine, Horizon, Ledger, Note, Rejected, Scope
from lingshu.kernel.ledger import canonical, project, scheduled
from lingshu.plugins.catalog_records import annotation
from lingshu.plugins.search import builtins
from lingshu.studio.session import Session
from lingshu.workflow import run

NOW = datetime(2028, 2, 28, 4, tzinfo=UTC)
DAY = timedelta(days=1)
EVENT = "夜间清点"
BASE = {"owner": "甲组", "day": "2028-02-29", "time": "12:00"}
TEST = {"fact": "count", "rule": "rule", "unit": "件", "value": 12}
REPORT = {"reviewer": "乙组", "source": "record-2", "unit": "件", "value": 12}


def note(ident, kind="goal", **kwargs):
    """功能名：准备同题名不同版本的合成原件。
    适用条件：固定在闰日前一天，所有例子同名。
    子功能：按试题给定来源、时间和类型，承诺另设受保护的责任。
    不适用条件：不从产品映射表推算试题期望。
    """
    part = {
        "event": "diary",
        "method": "library",
        "goal": "library",
        "promise": "contacts",
        "agreement": "contacts",
        "message": "diary",
        "claim": "library",
    }[kind]
    return Note(
        ident,
        part,
        kind,
        "清点",
        "数量按件",
        kwargs.pop("event", EVENT),
        kwargs.pop("occurred", NOW),
        kwargs.pop("source", ident),
        role="duty" if kind == "promise" else "normal",
        **kwargs,
    )


class PlannerTests(unittest.TestCase):
    def setUp(self):
        """功能名：隔离每个日程试题。
        适用条件：每题从新内存库开始。
        子功能：固定项目持有人、时点与命令标记序列。
        不适用条件：不使用个人历史。
        """
        scope = Scope("schedule", "owner")
        self.store = MemoryStore(scope)
        self.e = Engine(self.store, scope, builtins())
        self.serial = 0

    def submit(self, *changes):
        """功能名：模拟外围条目与状态变更。
        适用条件：使用合成条目或显式账本操作。
        子功能：绑定前序摘要后原子提交。
        不适用条件：不借用计划编辑的计算结果。
        """
        self.serial += 1
        return self.e.submit(
            tuple(Change("add", note=n) if type(n) is Note else n for n in changes),
            expected=self.store.read().head,
            token=f"raw-{self.serial}",
            known=NOW,
        )

    def work(self, action="planner", *, now=NOW, engine=None, expected=None, **args):
        """功能名：从共用入口读写日程。
        适用条件：给定时钟、部件组合和调用字段。
        子功能：默认使用当前摘要，允许传旧摘要模拟竞争。
        不适用条件：不替换底层核验。
        """
        self.serial += 1
        if action in ("new_plan", "save_plan", "clear_plan", "assess_plan"):
            args.setdefault("token", f"edit-{self.serial}")
        return run(
            engine or self.e,
            dict(args, action=action),
            expected=self.store.read().head if expected is None else expected,
            now=now,
        )

    def rows(self, **kwargs):
        """功能名：按版本定位试题读数。
        适用条件：工作流返回计划清单。
        子功能：检查无重复并保留同名不同记录。
        不适用条件：不把标题当作唯一键。
        """
        rows = self.work(**kwargs)["items"]
        result = {r["id"]: r for r in rows}
        self.assertEqual(len(result), len(rows))
        return result

    def seed(self, **options):
        """功能名：登记一项带两种原件的待验任务。
        适用条件：三份不同来源，固定版本和量化条件。
        子功能：先存原件，随后绑定计划并返回计划版本。
        不适用条件：不同时提交实测报告。
        """
        self.submit(
            note("target"),
            note("count", "event", origin="observed"),
            note("rule", "method"),
        )
        return self.work(
            "save_plan",
            target="target",
            previous=None,
            settings={**BASE, "check": TEST, **options},
        )["ids"][0]

    def measure(self, version, previous=None, **changes):
        """功能名：用指定版本提交新的实测值。
        适用条件：已登记独立的目标和输入。
        子功能：替换单个回报字段并绑定上次实测。
        不适用条件：不从计划自动填充实际观测。
        """
        return self.work(
            "assess_plan",
            target="target",
            version=version,
            previous=previous,
            result={**REPORT, **changes},
        )["ids"][0]

    def test_priority_truth_table(self):
        """功能名：交叉检验四象限的自动与手动选择。
        适用条件：闰年二月，今天十二时。
        子功能：穷举六种时间、三种重要性、加急和本人处理的每种组合。
        不适用条件：不以生产代码计算的时间界限作预期。
        """
        slots = (
            (None, None, False, False),
            ("2028-02-28", "11:59", True, True),
            ("2028-02-28", "12:00", True, False),
            ("2028-02-28", None, True, False),
            ("2028-02-29", "12:00", True, False),
            ("2028-02-29", "12:01", False, False),
        )
        cases = {}
        for (day, clock, close, late), important, urgent, done in product(
            slots, (None, True, False), (True, False), (True, False)
        ):
            p = {
                "day": day,
                "time": clock,
                "important": important,
                "urgent": urgent,
                "handled": done,
            }
            k = self.work(
                "new_plan", event=EVENT, title="清点", kind="goal", settings=p
            )["ids"][0]
            cases[k] = (
                (
                    {
                        (True, True): 1,
                        (True, False): 2,
                        (False, True): 3,
                        (False, False): 4,
                    }[important is not False, (close or urgent) and not done]
                ),
                late and not done,
            )
        rows = self.rows()
        self.assertEqual(len(rows), 72)
        for k, (q, late) in cases.items():
            self.assertEqual((rows[k]["quadrant"], bool(rows[k]["late"])), (q, late))

    def test_day_clock_and_rollover(self):
        """功能名：检查整日、跨月与时区的边界。
        适用条件：本地时刻为东八区，宿主读数来自零时区。
        子功能：触及二十四小时、到期、超期及换日瞬间，核对下次刷新。
        不适用条件：不以字符串偏移猜测本地日期。
        """
        self.submit(
            note("a", "promise", due=NOW + DAY + timedelta(minutes=1)),
            note("b", "promise", due=datetime(2028, 2, 29, 16, tzinfo=UTC)),
        )
        self.assertEqual(
            datetime.fromisoformat(self.work()["refresh"]), NOW + timedelta(minutes=1)
        )
        self.assertFalse(self.rows()["a"]["urgent"])
        self.assertTrue(self.rows(now=NOW + timedelta(minutes=1))["a"]["urgent"])
        self.assertEqual(
            self.rows()["b"]["slots"],
            [{"kind": "due", "day": "2028-03-01", "time": "00:00"}],
        )
        self.work(
            "save_plan", target="a", previous=None, settings={"day": "2028-02-28"}
        )
        self.assertFalse(
            self.rows(now=NOW + timedelta(hours=12, microseconds=-1))["a"]["late"]
        )
        self.assertEqual(
            self.rows(now=NOW + timedelta(hours=12))["a"]["late"], ["plan"]
        )
        self.assertEqual(
            self.rows(now=NOW + DAY + timedelta(minutes=1))["a"]["late"], ["plan"]
        )
        self.assertEqual(
            self.rows(now=NOW + DAY + timedelta(minutes=1, microseconds=1))["a"][
                "late"
            ],
            ["plan", "due"],
        )

    def test_no_fabricated_date(self):
        """功能名：保护发生时间、计划日和截止时刻的不同含义。
        适用条件：合成日记、未定日的约定和承诺同名。
        子功能：为旧事加提醒，又改期再解除，核对不可挪动的原始日期。
        不适用条件：不从文字猜将来哪一天。
        """
        self.submit(
            note("event", "event", occurred=NOW - DAY),
            note("date", "agreement"),
            note("pledge", "promise", due=NOW + DAY),
        )
        before = self.rows()
        self.assertEqual(before["event"]["status"], "record")
        self.assertEqual(before["date"]["slots"], [])
        self.assertEqual(before["date"]["gaps"], ["day", "owner"])
        self.assertFalse(before["event"]["late"])
        first = self.work("save_plan", target="event", previous=None, settings=BASE)[
            "ids"
        ][0]
        self.assertEqual(
            [s["kind"] for s in self.rows()["event"]["slots"]], ["occurred", "plan"]
        )
        second = self.work(
            "save_plan", target="event", previous=first, settings={"day": "2028-03-01"}
        )["ids"][0]
        self.assertEqual(self.rows()["event"]["slots"][0], before["event"]["slots"][0])
        self.work("clear_plan", target="event", previous=second)
        self.assertEqual(self.rows()["event"], before["event"])

    def test_deadline_order_and_close(self):
        """功能名：区分计划风险与承诺结案。
        适用条件：同日未填钟点，改期跨过原约定，随后勾选已处理。
        子功能：先提示时刻未知，再提示计划晚于截止，最后只有显式结案移除承诺。
        不适用条件：不让手动取消加急掩盖临期责任。
        """
        task, v = self.work(
            "new_plan",
            kind="promise",
            title="交付",
            event=EVENT,
            due="2028-02-29T11:00",
            settings={"day": "2028-02-29", "owner": "甲"},
        )["ids"]
        self.assertEqual(self.rows()[task]["gaps"], ["clock"])
        version = self.work("save_plan", target=task, previous=v, settings=BASE)["ids"][
            0
        ]
        self.assertEqual(self.rows()[task]["gaps"], ["order"])
        self.work(
            "save_plan",
            target=task,
            previous=version,
            settings=dict(BASE, handled=True, urgent=False),
        )
        a = self.rows()[task]
        self.assertTrue(a["urgent"])
        self.assertEqual(a["near"], ["due"])
        self.assertEqual(a["status"], "pending")
        self.assertEqual(a["slots"][1]["time"], "11:00")
        self.submit(Change("close", task))
        self.assertNotIn(task, self.rows())

    def test_malformed_plans_atomic(self):
        """功能名：在写入前拦截缺省错误与混淆日期。
        适用条件：给新建计划逐次加入非法单字段。
        子功能：覆盖闰年、周日期、非标准时刻、布尔冒充整数、缺期限和伪造未来事件。
        不适用条件：不把解析失败后的部分数据保存。
        """
        head = self.store.read().head
        cases = [
            {"settings": d}
            for d in (
                None,
                [],
                {"time": "09:00"},
                {"time": "09:00:00", "day": "2028-03-01"},
                {"day": "2027-02-29"},
                {"day": "20280229"},
                {"day": "2028-W10-1"},
                {"day": "2200-01-01"},
                {"time": "24:00", "day": "2028-02-29"},
                {"owner": "  "},
                {"owner": "甲\n乙"},
                {"important": 1},
                {"urgent": "false"},
                {"handled": 0},
                {"quadrant": 1},
                {"parent": []},
            )
        ]
        for fields in [
            *cases,
            {"due": "2028-03-01T11:30"},
            {"kind": "promise"},
            {"kind": "event"},
            {"kind": "promise", "due": "2028-02-27T11:00"},
            {"event": " "},
            {"kind": "promise", "due": "2028-02-29"},
        ]:
            with self.subTest(case=fields), self.assertRaises(Rejected):
                self.work(
                    "new_plan",
                    **{
                        "kind": "goal",
                        "event": EVENT,
                        "title": "测试",
                        "settings": BASE,
                        **fields,
                    },
                )
            self.assertEqual(head, self.store.read().head)
        with self.assertRaisesRegex(Rejected, "fields"):
            self.work(extra=1)

    def test_replay_versions_and_race(self):
        """功能名：检验写回执和读写竞争。
        适用条件：一次操作有固定标记和已读版本。
        子功能：后续操作后重试、改参重试、错版本覆盖与读取途中改账本。
        不适用条件：不承诺多机一致性。
        """
        old = self.store.read().head
        args = {
            "title": "核对",
            "kind": "goal",
            "event": EVENT,
            "settings": BASE,
            "token": "same",
            "expected": old,
        }
        a = self.work("new_plan", **args)
        k, v = a["ids"]
        self.submit(note("second"))
        retry = self.work("new_plan", **args, now=NOW + DAY)
        self.assertTrue(retry["duplicate"])
        self.assertEqual(a["ids"], retry["ids"])
        with self.assertRaisesRegex(Rejected, "token_conflict"):
            self.work("new_plan", **{**args, "title": "不同"})
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.work(expected=a["digest"])
        with self.assertRaisesRegex(Rejected, "plan_version"):
            self.work("save_plan", target=k, previous=None, settings={})
        with self.assertRaisesRegex(Rejected, "plan_unchanged"):
            self.work("save_plan", target=k, previous=v, settings=BASE)
        before = self.store.read()
        self.submit(Change("withdraw", k))
        with (
            patch.object(self.store, "read", side_effect=[before, self.store.read()]),
            self.assertRaisesRegex(Rejected, "stale_snapshot"),
        ):
            self.work(expected=before.head)
        self.assertNotIn(k, self.rows())

    def test_schedule_shares_current_view_but_projects_only_announcement_fields(self):
        """功能名：把当前日程和预告按同一版本分开。
        适用条件：联系人同时有生效和待生效的承诺、约定。
        子功能：核对一次读取、预告的七个字段、当前证据和重新取时的变化。
        不适用条件：不把预告当成已经发生的事项。
        """
        self.submit(
            note("now", "promise"),
            note("tomorrow", "agreement", occurred=NOW + DAY, tags=("待核",)),
            note("later", "promise", occurred=NOW + 2 * DAY, due=NOW + 4 * DAY),
        )
        head = self.store.read().head
        with patch.object(self.store, "read", wraps=self.store.read) as read:
            view, upcoming = self.e.schedule_view(expected=head, now=NOW)
            read.assert_called_once_with()
        self.assertEqual(view.head, head)
        self.assertEqual(set(view.editions), {"now"})
        self.assertEqual([n.id for n in upcoming], ["tomorrow", "later"])
        self.assertEqual(upcoming[1].due, NOW + 4 * DAY)
        for entry in upcoming:
            self.assertEqual(
                {f.name for f in fields(entry)},
                {"id", "kind", "title", "event", "occurred", "due", "until"},
            )
            self.assertFalse(hasattr(entry, "__dict__"))
        view, upcoming = self.e.schedule_view(expected=head, now=NOW + DAY)
        self.assertEqual(set(view.editions), {"now", "tomorrow"})
        self.assertEqual([n.id for n in upcoming], ["later"])

    def test_schedule_respects_kind_and_schedule_switches(self):
        """功能名：日程预告分别核对联系人种类和日程开关。
        适用条件：用精简的联系人读取器查看同一版本。
        子功能：按四种登记组合核对缺失日程、缺失原件种类和正常预告。
        不适用条件：不以工作台是否显示某个按钮判断后端资格。
        """
        self.submit(
            note("a", "promise", occurred=NOW + DAY),
            note("b", "agreement", occurred=NOW + DAY),
        )
        head = self.store.read().head
        registry = self.e.registry
        for kinds, expected in (
            (("promise", "agreement"), set()),
            (("schedule",), set()),
            (("schedule", "agreement"), {"b"}),
            (("promise", "schedule"), {"a"}),
        ):
            with self.subTest(kinds=kinds):
                reader = replace(
                    registry.readers["contacts"], kinds=kinds, kind_labels=()
                )
                engine = Engine(self.store, self.store.scope, registry.replace(reader))
                _, rows = engine.schedule_view(expected=head, now=NOW)
                self.assertEqual({row.id for row in rows}, expected)

    def test_planner_rejects_unrecognized_input_before_read(self):
        """功能名：日程直接入口在读取前拒绝未定义的请求。
        适用条件：本机宿主直调插件，动作或参数类型不合约定。
        子功能：复核错误类别和账本零读取。
        不适用条件：不替代工作流入口对整份请求的校验。
        """
        from lingshu.plugins import planner

        head = self.store.read().head
        with patch.object(self.store, "read", wraps=self.store.read) as read:
            for action, args, error in (
                ("other", {}, "action"),
                ([], {}, "action"),
                ("planner", None, "fields"),
                ("planner", {"token": "write"}, "fields"),
            ):
                with (
                    self.subTest(action=action),
                    self.assertRaisesRegex(Rejected, error),
                ):
                    planner.run(self.e, action, args, expected=head, now=NOW)
            read.assert_not_called()

    def test_upcoming_changes_and_closure(self):
        """功能名：用逐时点全量投影复核未来预告。
        适用条件：存在先登记后生效、连续改期、同刻纠错、撤回和结案的承诺。
        子功能：单次索引的结果应与每个独立时点看到的生效版本完全一致。
        不适用条件：未生效前不得把预告当作事实或编辑对象。
        """
        self.submit(
            note("first", "promise"),
            note("other", "promise"),
            note("keep", "promise"),
            note("direct", "agreement", occurred=NOW + DAY),
        )
        for j in range(1, 18):
            self.submit(
                *(
                    Change(
                        "change",
                        f"{root}-{j - 1}" if j > 1 else root,
                        note(f"{root}-{j}", "promise", occurred=NOW + DAY * j),
                    )
                    for root in ("first", "other", "keep")
                )
            )
        self.submit(
            Change(
                "correct",
                "first-17",
                note("correct", "promise", occurred=NOW + DAY * 17),
            ),
            Change("close", "other"),
            Change("withdraw", "keep-12"),
            Change("archive", "direct"),
        )
        log = self.store.read()
        expected = set()
        for day in range(1, 18):
            at = NOW + DAY * day
            expected.update(
                e.note.id
                for e in project(log, Horizon(at, NOW))
                if e.note.occurred == at and e.state == "live" and not e.archived
            )
        self.assertEqual(
            {n.id for n in scheduled(log, NOW, self.e.registry.enabled)}, expected
        )
        self.assertEqual(
            {k for k, r in self.rows().items() if r["status"] == "upcoming"}, expected
        )
        self.assertFalse(any(k.startswith("other") for k in expected))
        with self.assertRaisesRegex(Rejected, "plan_target"):
            self.work("save_plan", target="first-1", previous=None, settings=BASE)
        self.assertEqual(
            self.rows(now=NOW + DAY)["first-1"]["slots"],
            [{"kind": "starts", "day": "2028-02-29", "time": "12:00"}],
        )
        self.assertFalse(self.rows(now=NOW + DAY)["first-1"]["late"])
        self.assertNotIn("first-1", self.e.snapshot(Horizon(NOW, NOW)).live)
        self.assertEqual(scheduled(log, NOW, frozenset({("diary", "event")})), ())

    def test_forest_and_cycles(self):
        """功能名：核对分工归属与断链。
        适用条件：三层同名任务、一条约定、另一个事项和一个非任务。
        子功能：拒绝自指、长环、跨事项与错误类型，归档根节点后显示子项缺口。
        不适用条件：不让父项自动继承子项完成状态。
        """
        self.submit(
            note("root"),
            note("child"),
            note("leaf", "agreement"),
            note("foreign", event="别组"),
            note("x", "event"),
        )
        self.work(
            "save_plan",
            target="child",
            previous=None,
            settings=dict(BASE, parent="root"),
        )
        self.work(
            "save_plan",
            target="leaf",
            previous=None,
            settings=dict(BASE, parent="child", handled=True),
        )
        for p, reason in (
            ("child", "plan_cycle"),
            ("root", "plan_cycle"),
            ("foreign", "plan_parent"),
            ("x", "plan_parent"),
        ):
            with self.assertRaisesRegex(Rejected, reason):
                self.work(
                    "save_plan", target="root", previous=None, settings={"parent": p}
                )
        self.assertEqual(self.rows()["child"]["status"], "pending")
        self.submit(Change("archive", "root"))
        result = self.rows()
        self.assertNotIn("root", result)
        self.assertIsNone(result["child"]["settings"]["parent"])
        self.assertIn("parent", result["leaf"]["gaps"])
        self.submit(Change("restore", "root"))
        self.assertFalse(self.rows()["leaf"]["gaps"])

    def test_one_shelf_at_a_time(self):
        """功能名：停用两个部件时仍可操作剩余日程。
        适用条件：三种记录各一条，约定原来有图书馆上级。
        子功能：逐个独立启用，核对可见条目、可新建类型、隐去的引用和自身写入。
        不适用条件：不向关闭的部件借用编号或标题。
        """
        self.submit(
            note("secret-parent"),
            note("meeting", "agreement"),
            note("record", "event", origin="observed"),
        )
        self.work(
            "save_plan",
            target="meeting",
            previous=None,
            settings=dict(BASE, parent="secret-parent"),
        )
        for part, k, kinds in (
            ("contacts", "meeting", {"agreement", "promise"}),
            ("diary", "record", set()),
            ("library", "secret-parent", {"goal"}),
        ):
            e = Engine(self.store, self.e.scope, self.e.registry.subset((part,)))
            data = self.work(engine=e)
            self.assertEqual([r["id"] for r in data["items"]], [k])
            self.assertEqual(set(data["create"]), kinds)
            if part == "contacts":
                self.assertNotIn("secret-parent", canonical(data))
                self.assertIn("parent", data["items"][0]["gaps"])
            self.work(
                "save_plan",
                engine=e,
                target=k,
                previous=data["items"][0]["version"],
                settings=BASE,
            )
        self.assertEqual(len(self.rows()), 3)
        paused = Engine(self.store, self.e.scope, self.e.registry, paused=True)
        with self.assertRaisesRegex(Rejected, "paused"):
            self.work(engine=paused)

    def test_long_forest(self):
        """功能名：复核超过常规递归深度的工作链。
        适用条件：同批导入一千二百个合成任务及其绑定。
        子功能：逐层连接后检测根指向末端的长环，确认原清单可读。
        不适用条件：不由此宣称支持无限容量。
        """
        changes = []
        for j in range(1200):
            k = f"node-{j}"
            changes.append(note(k))
            if j:
                changes.append(
                    annotation(
                        self.e.scope,
                        f"multi-{j}",
                        "library",
                        "schedule",
                        "日期规划",
                        EVENT,
                        NOW,
                        {"target": k, "settings": {"parent": f"node-{j - 1}"}},
                    )
                )
        self.submit(*changes)
        self.assertEqual(len(self.rows()), 1200)
        with self.assertRaisesRegex(Rejected, "plan_cycle"):
            self.work(
                "save_plan",
                target="node-0",
                previous=None,
                settings={"parent": "node-1199"},
            )

    def test_mandatory_roles(self):
        """功能名：检验声明条件的完整性与角色边界。
        适用条件：同题名的实录、方法、普通发言、依赖推论和异事项记录。
        子功能：删除每个必填项，调换角色或来源，禁止把无类别依据送去验收。
        不适用条件：没有机器声明的业务规则仍须人工发现。
        """
        self.submit(
            note("target"),
            note("count", "event", origin="observed"),
            note("rule", "method"),
            note("same", "method", source="COUNT"),
            note("another", "event", origin="observed"),
            note("alternate", "method"),
            note("talk", "message", origin="observed"),
            note("link", "method", paths=(("rule",),)),
            note("foreign", "method", event="远端"),
            note("wrong", "method", origin="observed"),
            note("declared", "event"),
            note("meeting", "agreement"),
        )
        head = self.store.read().head
        # 来源均独立，只有语义角色出错。不能让来源重复检查替代类型检查。
        for fact, rule, error in (
            ("count", "another", "plan_rule"),
            ("alternate", "rule", "plan_fact"),
            ("rule", "count", "plan_fact"),
        ):
            with (
                self.subTest(fact=fact, rule=rule),
                self.assertRaisesRegex(Rejected, error),
            ):
                self.work(
                    "save_plan",
                    target="target",
                    previous=None,
                    settings=dict(BASE, check=dict(TEST, fact=fact, rule=rule)),
                )
        rejects = [
            *[{k: v for k, v in TEST.items() if k != d} for d in TEST],
            dict(TEST, value=-1),
            dict(TEST, value=1.0),
            dict(TEST, unit="本群"),
            dict(TEST, passed=True),
            dict(TEST, fact=True),
            dict(TEST, unit=["件"]),
            dict(TEST, rule="count"),
            dict(TEST, fact="rule"),
            dict(TEST, fact="talk"),
            dict(TEST, fact="declared"),
            *[
                dict(TEST, rule=k)
                for k in ("same", "link", "foreign", "wrong", "absent")
            ],
        ]
        for case in rejects:
            with (
                self.subTest(case=case),
                self.assertRaisesRegex(Rejected, "plan_(check|rule|fact|lineage)"),
            ):
                self.work(
                    "save_plan",
                    target="target",
                    previous=None,
                    settings=dict(BASE, check=case),
                )
        for target, p in (
            ("meeting", BASE),
            ("target", {"owner": "甲"}),
            ("target", {"day": "2028-02-29"}),
        ):
            with self.assertRaisesRegex(Rejected, "plan_check"):
                self.work(
                    "save_plan",
                    target=target,
                    previous=None,
                    settings=dict(p, check=TEST),
                )
        self.assertEqual(head, self.store.read().head)

    def test_reports_not_self_approval(self):
        """功能名：检查复核人与独立实测来源。
        适用条件：本人已经勾选处理，并设定验收要求。
        子功能：覆盖同名、全角、重复来源、伪造通过、数值错误、单位错误和新实测覆盖。
        不适用条件：不检验真人身份、来源真实性或别名。
        """
        v = self.seed(handled=True)
        before = self.rows()["target"]
        self.assertEqual(
            (before["status"], before["assessment"]), ("handled", "awaiting")
        )
        for x in (
            {"reviewer": "甲 组"},
            {"source": "Count"},
            {"source": "target"},
            {"source": "rule"},
            {"value": True},
            {"value": -1},
            {"unit": None},
            {"source": "?!?"},
            {"matched": True},
        ):
            with (
                self.subTest(case=x),
                self.assertRaisesRegex(Rejected, "plan_(independent|result)"),
            ):
                self.measure(v, **x)
        a = self.measure(v, value=11)
        self.assertEqual(self.rows()["target"]["assessment"], "mismatch")
        with self.assertRaisesRegex(Rejected, "plan_version"):
            self.measure(v)
        b = self.measure(v, a, unit="千克")
        self.assertEqual(self.rows()["target"]["assessment"], "unit")
        self.measure(v, b)
        self.assertEqual(self.rows()["target"]["assessment"], "matched")
        self.assertEqual(len(self.e.snapshot(Horizon(NOW, NOW)).live), 3)

    def test_assessment_follows_contract_not_progress(self):
        """功能名：区分验收条件与本人进度。
        适用条件：已验收后改急迫程度、标记处理、改派再改回。
        子功能：优先级与勾选保留报告，过期写入被拒，改派与改回均要求新实测。
        不适用条件：不会把两次不连续的同名负责人合并为同版任务。
        """
        v = self.seed()
        a = self.measure(v)
        p = dict(BASE, check=TEST, important=False, urgent=True)
        v2 = self.work("save_plan", target="target", previous=v, settings=p)["ids"][0]
        self.assertEqual(self.rows()["target"]["review_id"], a)
        v3 = self.work(
            "save_plan", target="target", previous=v2, settings=dict(p, handled=True)
        )["ids"][0]
        row = self.rows()["target"]
        self.assertEqual(
            (row["status"], row["assessment"], row["quadrant"]),
            ("handled", "matched", 4),
        )
        with self.assertRaisesRegex(Rejected, "plan_version"):
            self.measure(v, a)
        self.measure(v3, a, value=10)
        self.assertEqual(self.rows()["target"]["assessment"], "mismatch")
        v4 = self.work(
            "save_plan", target="target", previous=v3, settings=dict(p, owner="丙组")
        )["ids"][0]
        self.assertIsNone(self.rows()["target"]["review_id"])
        self.work("save_plan", target="target", previous=v4, settings=p)
        self.assertEqual(self.rows()["target"]["assessment"], "awaiting")

    def test_criterion_changes_and_replay(self):
        """功能名：核对时间、上级和度量发生变化后的版本隔离。
        适用条件：每次改动前都有同版实测。
        子功能：分别改日、时刻、分工、数值、单位，按旧标记重试并从序列化账本复核。
        不适用条件：不能凭旧结果推定重新验收通过。
        """
        v = self.seed()
        self.submit(note("root"))
        p = dict(BASE, check=TEST)
        for changed in (
            {"day": "2028-03-01"},
            {"time": "09:30"},
            {"parent": "root"},
            {"check": dict(TEST, value=13)},
            {"check": dict(TEST, value=13, unit="千克")},
        ):
            self.measure(v, unit=p["check"]["unit"], value=p["check"]["value"])
            self.assertEqual(self.rows()["target"]["assessment"], "matched")
            p.update(changed)
            before = self.store.read().head
            args = {
                "previous": v,
                "target": "target",
                "settings": p,
                "token": "bind-" + v,
                "expected": before,
            }
            v = self.work("save_plan", **args)["ids"][0]
            self.assertTrue(self.work("save_plan", **args, now=NOW + DAY)["duplicate"])
            self.assertEqual(self.rows()["target"]["assessment"], "awaiting")
        log = self.store.read()
        self.assertEqual(Ledger.load(log.dump(), self.e.scope), log)

    def test_withdraw_correct_and_rebind(self):
        """功能名：在相同题名下追踪原件换版。
        适用条件：验收后把计件规则改成计重，并主动明确启用新版本。
        子功能：要求重新绑定、重新实测，撤回实录后再次阻断且不暴露旧编号。
        不适用条件：仅修改原文不会被自动解析为新的单位。
        """
        v = self.seed()
        self.measure(v)
        self.submit(
            Change("correct", "rule", replace(note("weight", "method"), body="按千克"))
        )
        row = self.rows()["target"]
        self.assertEqual((row["assessment"], row["gaps"]), ("blocked", ["rule"]))
        self.assertIsNone(row["settings"]["check"]["rule"])
        with self.assertRaisesRegex(Rejected, "plan_blocked"):
            self.measure(v, row["review_id"])
        p = dict(BASE, check=dict(TEST, rule="weight", unit="千克"))
        new = self.work("save_plan", target="target", previous=v, settings=p)["ids"][0]
        self.assertEqual(self.rows()["target"]["assessment"], "awaiting")
        self.measure(new, unit="千克")
        self.assertEqual(self.rows()["target"]["assessment"], "matched")
        self.submit(Change("withdraw", "count"))
        row = self.rows()["target"]
        self.assertEqual((row["assessment"], row["gaps"]), ("blocked", ["fact"]))
        self.assertIsNone(row["settings"]["check"]["fact"])

    def test_archive_disable_and_dispute(self):
        """功能名：在支持仍存在时响应不可用和争议。
        适用条件：现行规则一度归档或遭到其他部件反证。
        子功能：停用日记后隐藏实录，恢复原件后重算，停用反证所在部件仍不能消除冲突。
        不适用条件：不将不可用解释为证伪。
        """
        v = self.seed()
        self.measure(v)
        library = Engine(self.store, self.e.scope, self.e.registry.subset(("library",)))
        row = self.rows(engine=library)["target"]
        self.assertEqual(row["gaps"], ["fact"])
        self.assertIsNone(row["settings"]["check"]["fact"])
        self.submit(Change("archive", "rule"))
        self.assertEqual(self.rows()["target"]["assessment"], "blocked")
        self.submit(Change("restore", "rule"))
        self.assertEqual(self.rows()["target"]["assessment"], "matched")
        self.submit(note("objection", "agreement", against=("rule",)))
        scoped = Engine(
            self.store, self.e.scope, self.e.registry.subset(("library", "diary"))
        )
        self.assertEqual(self.rows(engine=scoped)["target"]["gaps"], ["rule"])
        self.assertEqual(self.rows()["target"]["assessment"], "blocked")

    def test_stale_target_and_readable_dependencies(self):
        """功能名：重算上级和任务本身的依赖。
        适用条件：上级原件发生争议或目标被更正。
        子功能：阻止依据不完整的任务，原版本的排期和复核不得漂移。
        不适用条件：不把树形分组当作逻辑推导路径。
        """
        self.submit(note("parent"))
        self.seed(parent="parent")
        self.submit(
            note("other", "agreement", against=("parent",)),
            note("derived", paths=(("parent",),)),
        )
        self.assertEqual(self.rows()["target"]["gaps"], ["parent"])
        self.assertIn("target", self.rows()["derived"]["gaps"])
        self.submit(Change("correct", "target", note("next")))
        self.assertNotIn("target", self.rows())
        self.assertIsNone(self.rows()["next"]["version"])
        self.assertEqual(self.rows()["next"]["assessment"], "unset")

    def test_old_checklist_and_control_isolation(self):
        """功能名：确认旧核对单保持原部件约束。
        适用条件：用移除日程类型的旧版阅读器先存一份核对单。
        子功能：升级后重开，核对单与排期均不进入原件、普通录入种类或可读事实。
        不适用条件：不允许停用部件后继续用原单。
        """
        reg = self.e.registry
        for part in reg.readers.values():
            reg = reg.replace(
                replace(part, kinds=tuple(k for k in part.kinds if k != "schedule"))
            )
        old = Engine(self.store, self.e.scope, reg)
        receipt = self.work(
            "save_checklist",
            engine=old,
            event=EVENT,
            name="核实",
            token="legacy",
            needs=[{"kind": "fact", "title": "清点"}],
        )
        self.assertEqual(
            self.work("checklists", event=EVENT)["sheets"][0]["id"], receipt["ids"][0]
        )
        v = self.seed()
        session = Session(self.store, clock=lambda: NOW)
        d = session.request({"op": "state"})
        self.assertFalse(any("schedule" in part["kinds"] for part in d["plugins"]))
        self.assertFalse(any(r["id"] == v for r in d["records"]))
        self.assertNotIn(v, self.e.snapshot(Horizon(NOW, NOW)).readable())
        disabled = Engine(self.store, self.e.scope, reg.subset(("library",)))
        self.assertEqual(
            self.work("checklists", event=EVENT, engine=disabled)["sheets"], []
        )
        with self.assertRaisesRegex(Rejected, "missing_target"):
            session.request(
                {
                    "op": "write",
                    "token": "try",
                    "config": d["config"],
                    "expected": d["head"],
                    "change": {"op": "withdraw", "target": v},
                }
            )

    def test_history_pause_and_demo(self):
        """功能名：约束本机练习和历史视图。
        适用条件：分别打开空资料库和练习空间。
        子功能：正式空间拒载入，历史页与暂停页拒操作，示例可重放且含四象限和三层分工。
        不适用条件：不向现有个人工作区写入示例。
        """
        s = Session(self.store, clock=lambda: NOW)
        base = {"config": s.config, "head": self.store.read().head}
        with self.assertRaisesRegex(Rejected, "request"):
            s.request(dict(base, op="planner_example", token="load"))
        with self.assertRaisesRegex(Rejected, "historical"):
            s.request(
                dict(base, op="work", input={"action": "planner"}, at="2028-02-27")
            )
        s.request(
            {
                "op": "configure",
                "config": s.config,
                "paused": True,
                "enabled": ["library"],
            }
        )
        self.assertFalse(s.summary()["planner"])
        with self.assertRaisesRegex(Rejected, "paused"):
            s.request(dict(base, op="work", input={"action": "planner"}))
        demo = Session.practice(clock=lambda: NOW)
        request = {
            "op": "planner_example",
            "config": demo.config,
            "head": demo.store.read().head,
            "token": "load",
        }
        self.assertFalse(demo.request(request)["duplicate"])
        self.assertTrue(demo.request(request)["duplicate"])
        self.assertFalse(demo.summary()["planner_example"])
        data = demo.request(
            {
                "op": "work",
                "head": demo.store.read().head,
                "config": demo.config,
                "input": {"action": "planner"},
            }
        )
        items = {r["id"]: r for r in data["items"]}
        self.assertEqual({r["quadrant"] for r in items.values()}, {1, 2, 3, 4})
        self.assertEqual(
            items[items["book-labels"]["settings"]["parent"]]["settings"]["parent"],
            "book-show",
        )

    def test_sample_requirement_cannot_disappear(self):
        """功能名：核对预先登记的样件目标。
        适用条件：已声明实录、规则、计量与样件摘要。
        子功能：拒绝遗漏、非法格式、非约定摘要，区分数量相等、错件与全部符合。
        不适用条件：摘要不证明样件的业务正确性。
        """
        v = self.seed()
        with self.assertRaisesRegex(Rejected, "plan_sample"):
            self.measure(v, sha256="a" * 64)
        for bad in ("a" * 63, None, True, "A" * 64, "z" * 64, ["b"]):
            with self.assertRaisesRegex(Rejected, "plan_check"):
                self.work(
                    "save_plan",
                    target="target",
                    previous=v,
                    settings=dict(BASE, check=dict(TEST, sha256=bad)),
                )
        new = self.work(
            "save_plan",
            target="target",
            previous=v,
            settings=dict(BASE, check=dict(TEST, sha256="a" * 64)),
        )["ids"][0]
        with self.assertRaisesRegex(Rejected, "plan_sample"):
            self.measure(new)
        wrong = self.measure(new, sha256="b" * 64)
        self.assertEqual(self.rows()["target"]["assessment"], "content")
        self.measure(new, wrong, sha256="a" * 64)
        self.assertEqual(self.rows()["target"]["assessment"], "passed")
        self.work(
            "save_plan", target="target", previous=new, settings=dict(BASE, check=TEST)
        )
        self.assertEqual(self.rows()["target"]["assessment"], "awaiting")

    def test_important_diary_without_action(self):
        """功能名：把往事的重要程度与待办义务分开。
        适用条件：本人只对一件往事标为重要。
        子功能：保留发生时间，在第二象限显示，不创造逾期、未分配或缺计划日提示。
        不适用条件：不判断这件往事是否值得主动追问。
        """
        self.submit(note("visit", "event", occurred=NOW - DAY * 12))
        self.work(
            "save_plan", target="visit", previous=None, settings={"important": True}
        )
        r = self.rows()["visit"]
        self.assertEqual(
            (r["status"], r["quadrant"], r["gaps"], r["late"]), ("record", 2, [], [])
        )

    def test_disabled_reference_and_duplicate_control(self):
        """功能名：证据失效时核对展示和字段检查。
        适用条件：方案先通过，后停用日记或替换同名来源。
        子功能：只显示缺口，不能保存缺少的引用，也不能以普通提交伪造管理角色。
        不适用条件：不防持有人重写整个本地账本。
        """
        self.seed()
        registry = self.e.registry.subset(("library", "contacts"))
        other = Engine(self.store, self.e.scope, registry)
        view = self.rows(engine=other)["target"]
        self.assertEqual(view["assessment"], "blocked")
        self.assertIsNone(view["settings"]["check"]["fact"])
        with self.assertRaisesRegex(Rejected, "plan_fact"):
            self.work(
                "save_plan",
                target="target",
                previous=view["version"],
                engine=other,
                settings=dict(BASE, check=TEST, urgent=True),
            )
        with self.assertRaisesRegex(Rejected, "control"):
            replace(note("wrong"), kind="schedule")
        self.submit(
            annotation(
                self.e.scope,
                "bad",
                "library",
                "schedule",
                "另一个排期",
                EVENT,
                NOW,
                {"target": "target", "settings": BASE},
            )
        )
        with self.assertRaisesRegex(Rejected, "plan_fields"):
            self.rows()

    def test_planner_function_evidence(self):
        """功能名：逐个核对日程设计与实测记录。
        适用条件：新增日程模块、本次改动入口、验收方法及浏览器具名函数。
        子功能：把文件名和函数名与实测表对应，逐项检查四行说明和两列证据。
        不适用条件：不凭字段齐全认定业务结论正确，不核验未改动的旧方法和匿名回调。
        """
        root = Path(__file__).resolve().parents[1]
        entries = {}
        for line in (
            (root / "docs/PLANNER_TESTS.md").read_text(encoding="utf8").splitlines()
        ):
            if not line.startswith("| `") or line.count("|") != 5:
                continue
            file, names, method, performance = (
                v.strip() for v in line.strip("|").split("|")
            )
            for name in names.split("、"):
                k = (file.strip("`"), name.strip("` "))
                self.assertNotIn(k, entries)
                self.assertTrue(method and performance, k)
                entries[k] = True
        defs = {}
        for file, names in {
            "lingshu/kernel/model.py": {"control_kind"},
            "lingshu/kernel/ledger.py": {"scheduled"},
            "lingshu/kernel/parts.py": {"schedule_view"},
            "lingshu/__main__.py": {"run", "annotation"},
            "lingshu/workflow.py": {"run"},
            "lingshu/plugins/planner.py": None,
            "lingshu/plugins/planning_rules.py": None,
            "lingshu/plugins/planner_example.py": None,
            "lingshu/plugins/checklist.py": {"_bindings", "_sheets", "_edit"},
            "lingshu/studio/session.py": {"summary", "request"},
            "scripts/verify_planner.py": None,
            "scripts/studio_browser.py": None,
            "tests/test_planner.py": None,
        }.items():
            for fn in ast.walk(ast.parse((root / file).read_text(encoding="utf8"))):
                if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                if names is not None and fn.name not in names:
                    continue
                if file.endswith("studio_browser.py") and not (
                    fn.name.startswith("test_planner_") or fn.name == "_plan_example"
                ):
                    continue
                defs[file, fn.name] = (ast.get_docstring(fn) or "").splitlines()
        for script in ("planner.js", "plan-editor.js", "app.js"):
            file = "lingshu/studio/" + script
            lines = (root / file).read_text(encoding="utf8").splitlines()
            for j, ln in enumerate(lines):
                match = re.match(
                    r"^(?:export )?(?:async )?function (\w+)\(|^const (pageName) = |^  c\.(commit|problem) = ",
                    ln,
                )
                if not match:
                    continue
                name = match[1] or match[2] or match[3]
                if script == "app.js" and name not in {
                    "pageName",
                    "renderRail",
                    "load",
                    "detail",
                    "handover",
                    "watchDates",
                    "render",
                    "configure",
                    "action",
                }:
                    continue
                defs[file, name] = [
                    s.strip().removeprefix("// ") for s in lines[j - 4 : j]
                ]
        self.assertEqual(set(defs), set(entries))
        for ident, lines in defs.items():
            with self.subTest(function=ident):
                self.assertEqual(
                    [s.partition("：")[0] for s in lines],
                    ["功能名", "适用条件", "子功能", "不适用条件"],
                )
                self.assertTrue(all(s.partition("：")[2].strip() for s in lines))
