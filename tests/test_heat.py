"""只用合成资料验证热度、显式查询、隔离和停用行为。"""

import unittest
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from lingshu.adapters.activity import MAX_ACTIVITY, ActivityStore
from lingshu.adapters.journal import FileStore, MemoryStore
from lingshu.kernel import Change, Horizon, Note, Rejected, Scope
from lingshu.kernel.ledger import canonical, digest, loads
from lingshu.kernel.model import Cost
from lingshu.plugins import heat, heat_actions
from lingshu.plugins.planning_rules import ZONE
from lingshu.studio.session import Session

SCOPE = Scope("trial", "keeper")
NOW = datetime(2026, 11, 9, 10, 0, tzinfo=ZONE)
Q = {
    "phrase": "资料",
    "mode": "related",
    "order": "all",
    "filters": {},
    "limit": 50,
    "bytes": 262144,
}


def note(j, **kw):
    """功能名：生成独立原件。
    适用条件：使用本试验的纯合成账本。
    子功能：提供共同关键词和可区分版本的时间，允许覆盖内容与角色。
    不适用条件：不读取已有用户文件。
    """
    fields = {
        "id": f"m{j}",
        "part": "diary",
        "kind": "message",
        "title": f"资料目录{j}",
        "body": f"校对原文{j}",
        "event": "核对",
        "occurred": NOW - timedelta(minutes=10 - j),
        "source": f"s{j}",
    }
    return Note(**{**fields, **kw})


class Desk:
    def __init__(self, store=None, entries=None):
        """功能名：创建带有可调时钟的工作台。
        适用条件：传入内存库或一次性文件库。
        子功能：独立会话、已有库重开和批量加入原件。
        不适用条件：不绑定真实身份或私有库。
        """
        self.now = NOW
        self.s = Session(store or MemoryStore(SCOPE), clock=lambda: self.now)
        self.epoch = "initial"
        if entries is None:
            entries = [note(1), note(2)]
        if entries:
            self.submit(*[Change("add", note=n) for n in entries])
        self.epoch = self.status()["epoch"]

    def submit(self, *changes):
        """功能名：更新测试账本。
        适用条件：原件或其治理状态将发生改变。
        子功能：在当前版本和测试时钟提交事务。
        不适用条件：不通过热度提交事实。
        """
        log = self.s.store.read()
        self.s.engine().submit(
            changes, expected=log.head, known=self.now, token=f"tx{len(log.commits)}"
        )

    def status(self):
        """功能名：读取用户能看到的开关。
        适用条件：工作台可正常打开。
        子功能：使用公开状态入口。
        不适用条件：不直接读取热层内部字段。
        """
        return self.s.request({"op": "state"})["heat"]

    def ask(self, op, **fields):
        """功能名：按当前状态提交请求。
        适用条件：测试已打开工作台。
        子功能：允许传入固定旧版本检测失效行为。
        不适用条件：不绕过入口检查。
        """
        return self.s.request(
            {
                "op": op,
                "head": self.s.store.read().head,
                "config": self.s.config,
                **fields,
            }
        )

    def run(self, action, **extra):
        """功能名：使用独立热层入口。
        适用条件：传入具体操作和所需的条件。
        子功能：只在显式写入时附加版本，并在成功后更新开关。
        不适用条件：不为失败操作自动重试。
        """
        args = {"action": action}
        if action != "inspect":
            args["epoch"] = self.epoch
        result = self.ask("heat", input={**args, **extra})
        self.epoch = result.get("epoch", self.epoch)
        return result

    def search(self, token=None, warm=True, **options):
        """功能名：提交或重绘一次搜索。
        适用条件：当前账户已同意记录。
        子功能：用标识区分交互与只读刷新。
        不适用条件：不伪造底层返回。
        """
        return self.run("search", token=token, warm=warm, query={**Q, **options})

    def mark(self, ticket, kind="used", target="m1"):
        """功能名：对一个结果反馈。
        适用条件：已拿到本会话的搜索标识。
        子功能：指定目标和信号。
        不适用条件：不修改原件。
        """
        return self.run("feedback", ticket=ticket, kind=kind, target=target)


class HeatTests(unittest.TestCase):
    def setUp(self):
        """功能名：为每项试验隔离状态。
        适用条件：使用合成材料。
        子功能：建立开启记录的工作台。
        不适用条件：不共用测试历史。
        """
        self.d = Desk()
        self.d.run("enable")

    def test_opt_in_and_passive_reads(self):
        """功能名：防止隐式记忆写入。
        适用条件：第一次接入和已开启的普通查阅。
        子功能：比较关闭、被动搜索、详情和热排序重绘的副作用。
        不适用条件：不替代重开文件测试。
        """
        d = Desk()
        self.assertFalse(d.status()["enabled"])
        with self.assertRaisesRegex(Rejected, "heat_off"):
            d.search("not-approved")
        for desk in (d, self.d):
            for _ in range(3):
                self.assertEqual(
                    desk.ask("find", history=False, **Q)["ids"], ["m2", "m1"]
                )
                desk.ask("detail", id="m1")
            self.assertEqual(desk.run("inspect")["recent"], [])
        self.d.search()
        self.assertEqual(self.d.run("inspect")["recent"], [])
        self.d.search("view")
        self.assertEqual(self.d.run("inspect")["active"], [])
        self.assertNotIn("资料", canonical(self.d.status()))

    def test_submit_retry_and_compare(self):
        """功能名：区分真实重查、请求重放和调序对照。
        适用条件：提交一次后重发同一标识。
        子功能：核对原始名次、变化原因、历史数量和事实账本不变。
        不适用条件：不从一次反馈推断内容已核真。
        """
        d = self.d
        before = d.s.store.read().dump()
        first = d.search("a")
        self.assertEqual(first["boost"], {})
        d.mark("a", "open")
        d.mark("a")
        d.mark("a", "open")
        hot = d.search("a")
        cold = d.search("a", False)
        self.assertEqual(cold["ids"], ["m2", "m1"])
        self.assertEqual(hot["ids"], ["m1", "m2"])
        self.assertEqual(
            {k: v for k, v in hot.items() if k not in ("ids", "boost")},
            {k: v for k, v in cold.items() if k != "ids"},
        )
        self.assertEqual(
            hot["boost"]["m1"], {"before": 2, "after": 1, "factor": 1.18, "level": 0.6}
        )
        self.assertEqual(len(d.run("inspect")["recent"]), 1)
        with self.assertRaisesRegex(Rejected, "token_conflict"):
            d.search("a", phrase="别的问题")
        d.search("again")
        self.assertEqual(d.run("inspect")["frequent"][0]["count"], 2)
        self.assertEqual(d.s.store.read().dump(), before)

    def test_implicit_title_needs_one_complete_match(self):
        """功能名：限制被动题名提及。
        适用条件：唯一精确题名、同名、有限预算和普通命中。
        子功能：只有唯一且完整时记录弱信号，列表曝光不产生信号。
        不适用条件：不推断模糊同名意图。
        """
        d = self.d
        d.search("a", phrase="资料目录1", limit=0)
        d.search("b")
        self.assertEqual(d.run("inspect")["active"], [])
        d.search("c", phrase="资料目录1")
        self.assertEqual(d.run("inspect")["active"][0]["kind"], "exact")
        self.assertEqual(d.search(phrase="资料目录1")["boost"], {})
        twin = Desk(entries=[note(1), note(2, title="资料目录1")])
        twin.run("enable")
        twin.search("a", phrase="资料目录1")
        self.assertEqual(twin.run("inspect")["active"], [])

    def test_usage_does_not_inject_candidates(self):
        """功能名：防止热度扩充证据池。
        适用条件：有使用反馈，之后缩小预算或排除部分条目。
        子功能：比较每次普通搜索与热层搜索的记录、资格与遗漏。
        不适用条件：不检验答题模型。
        """
        d = self.d
        d.search("a")
        d.mark("a")
        for opts in (
            {"limit": 1},
            {"bytes": 1},
            {"filters": {"exclude": {"source": ["s1"]}}},
            {"order": "attention"},
            {"phrase": "完全不相干"},
            {"phrase": "资料目录2"},
        ):
            base = d.ask("find", history=False, **{**Q, **opts})
            warm = d.search(**opts)
            self.assertEqual(base, {k: v for k, v in warm.items() if k in base})
        self.assertEqual(d.search(limit=1)["ids"], ["m2"])
        self.assertEqual(d.search(order="verified")["ids"], ["m1", "m2"])

    def test_fixed_boundaries_and_disputes(self):
        """功能名：保持职责与争议边界。
        适用条件：相同关键词下存在责任、完整原件、争议和未齐材料。
        子功能：保护责任位置与争议组，不允许争议成员接收可用反馈。
        不适用条件：不把排序用作放行规则。
        """
        d = Desk(
            entries=[
                note(1),
                note(2, role="duty"),
                note(3),
                note(4, against=("m3",)),
                note(5, complete=False),
            ]
        )
        d.run("enable")
        base = d.search("a")
        d.mark("a")
        hot = d.search()
        self.assertEqual(base["ids"], hot["ids"])
        self.assertLess(hot["ids"].index("m2"), hot["ids"].index("m1"))
        self.assertEqual(d.search(order="verified")["ids"], ["m2", "m1"])
        self.assertTrue(hot["disputed"])
        self.assertEqual(abs(hot["ids"].index("m3") - hot["ids"].index("m4")), 1)
        for k in ("m3", "m4", "m5"):
            with self.assertRaisesRegex(Rejected, "heat_target"):
                d.mark("a", target=k)

    def test_replace_configuration_releases_only_superseded_tickets(self):
        """功能名：换配置后撤下已过期的内存反馈凭条。
        适用条件：本人允许记搜索历史，当前会话刚收到一次可反馈的查询结果。
        子功能：无效设置不占用新代际，成功暂停即清空凭条，恢复后保留已批准的搜索历史。
        不适用条件：不把释放临时凭条当成擦除历史。
        """
        d = self.d
        d.search("before")
        settings = {"op": "configure", "config": d.s.config, "enabled": list(d.s.enabled)}
        with self.assertRaisesRegex(Rejected, "paused"):
            d.s.request({**settings, "paused": 1})
        self.assertIn("before", d.s._tickets)
        d.mark("before", target="m2")
        d.s.request({**settings, "paused": True})
        self.assertEqual(d.s._tickets, {})
        d.s.request({**settings, "config": d.s.config, "paused": False})
        with self.assertRaisesRegex(Rejected, "heat_ticket"):
            d.mark("before", target="m2")
        self.assertEqual(d.run("inspect")["recent"][0]["id"], "before")

    def test_ticket_and_authority(self):
        """功能名：检查反馈属于本次搜索。
        适用条件：结果只允许反馈窗口内的当前原件。
        子功能：拒绝编造目标、跨会话、旧配置、过期和越过回执缓存的操作。
        不适用条件：不声称防范持有人主动提供虚假反馈。
        """
        d = self.d
        d.search("a", limit=1)
        with self.assertRaisesRegex(Rejected, "heat_target"):
            d.mark("a")
        with self.assertRaisesRegex(Rejected, "heat_ticket"):
            d.mark("fake")
        with self.assertRaisesRegex(Rejected, "heat_kind"):
            d.mark("a", "exact", "m2")
        with self.assertRaisesRegex(Rejected, "heat_ticket"):
            self.damaged_ticket()
        d.now += timedelta(minutes=30)
        with self.assertRaisesRegex(Rejected, "heat_ticket"):
            d.mark("a", target="m2")
        d.search("b")
        d.s.request(
            {
                "op": "configure",
                "config": d.s.config,
                "paused": False,
                "enabled": list(d.s.enabled),
            }
        )
        with self.assertRaisesRegex(Rejected, "heat_ticket"):
            d.mark("b")
        d.search("c")
        for j in range(32):
            d.search(f"n{j}")
        with self.assertRaisesRegex(Rejected, "heat_ticket"):
            d.mark("c")

    def damaged_ticket(self):
        """功能名：在独立工作台尝试使用同名标识。
        适用条件：当前测试尚未发出该回执。
        子功能：只重用令牌，不重用服务器绑定。
        不适用条件：不涉及真实用户的凭据。
        """
        other = Desk()
        other.run("enable")
        other.mark("a")

    def test_many_weak_associations_do_not_bury_the_original_leader(self):
        """功能名：防止单条联想虽弱、合在一起挤走全部新材料。
        适用条件：九条相近记录中后八条都被联想到。
        子功能：核对冷启动第一位仍在前二，所有普通条目至多退一位。
        不适用条件：同条件下明确纠错另行降权。
        """
        d = Desk(entries=[note(i) for i in range(1, 10)])
        d.run("enable")
        before = d.search()["ids"]
        for i in range(1, 9):
            d.run("touch", target=f"m{i}", token=f"tok{i}", kind="associate")
        after = d.search()["ids"]
        self.assertEqual(before[0], "m9")
        self.assertEqual(after[:2], ["m8", "m9"])
        self.assertCountEqual(after, before)
        self.assertTrue(all(after.index(k) <= j + 1 for j, k in enumerate(before)))

    def test_repetition_bounded_and_clock_decay(self):
        """功能名：合并突发使用并核对衰减。
        适用条件：同一个十分钟时段反复打开同一原件。
        子功能：核对最强信号、七日实际次数、三层分级与九十天失效。
        不适用条件：不据此宣称半衰期已用真实用户校准。
        """
        d = self.d
        for j, kind in enumerate(("open", "used", "open")):
            d.search(f"t{j}")
            d.mark(f"t{j}", kind)
        card = d.run("inspect")["active"][0]
        self.assertEqual(
            (card["kind"], card["layer"], card["uses"]), ("used", "hot", 1)
        )
        self.assertEqual(card["counts"], [0] * 6 + [1])
        self.assertEqual(card["forecast"][0], card["level"])
        self.assertTrue(
            all(a > b for a, b in zip(card["forecast"], card["forecast"][1:]))
        )
        d.now = NOW + timedelta(days=3)
        later = d.run("inspect")["active"][0]
        self.assertEqual(
            (later["counts"], later["layer"]), ([0, 0, 0, 1, 0, 0, 0], "warm")
        )
        self.assertEqual(later["level"], card["forecast"][2])
        d.now = NOW + timedelta(days=90)
        self.assertEqual(d.run("inspect")["active"], [])
        self.assertEqual(d.search()["ids"], ["m2", "m1"])
        self.assertEqual(d.run("inspect")["recent"], [])

    def test_gap_requires_repetition_not_silence_or_budget(self):
        """功能名：识别反复未满足的需求。
        适用条件：同题没有命中、有预算截断或用户明确反馈。
        子功能：区分未命中与未作答，解决后重新计数。
        不适用条件：不根据沉默推断失败。
        """
        d = self.d
        for j in range(2):
            d.search(f"z{j}", limit=0)
            d.search(f"u{j}", bytes=0)
            d.search(f"l{j}", limit=1)
            d.search(f"v{j}")
            with self.assertRaisesRegex(Rejected, "heat_limited"):
                d.run("unresolved", ticket=f"z{j}")
        self.assertEqual(d.run("inspect")["gaps"], [])
        d.run("unresolved", ticket="v0")
        d.run("unresolved", ticket="v1")
        self.assertEqual(d.run("inspect")["gaps"][0]["count"], 2)
        d.mark("v1")
        self.assertEqual(d.run("inspect")["gaps"], [])
        for j in range(2):
            result = d.search(f"none{j}", phrase="山谷风车")
            self.assertEqual(result["outcome"], "miss")
        self.assertEqual(d.run("inspect")["gaps"][0]["query"]["phrase"], "山谷风车")

    def test_wrong_is_local_and_explicit_use_restores(self):
        """功能名：限定错配反馈的边界。
        适用条件：同一个原件在不同问题或筛选下仍有价值。
        子功能：同一问题上禁止高热抵消人工纠正，换问题或换筛选可重用。
        不适用条件：不撤回原件。
        """
        d = self.d
        d.search("a")
        d.mark("a")
        d.search("b")
        d.mark("b", "wrong")
        d.mark("b", "open")
        self.assertLess(d.search()["boost"]["m1"]["factor"], 1)
        self.assertGreater(d.search(phrase="目录")["boost"]["m1"]["factor"], 1)
        self.assertGreater(
            d.search(filters={"include": {"event": ["核对"]}})["boost"]["m1"]["factor"],
            1,
        )
        d.search("c")
        d.mark("c", "open")
        self.assertLess(d.search()["boost"]["m1"]["factor"], 1)
        d.mark("c")
        self.assertGreater(d.search()["boost"]["m1"]["factor"], 1)

    def test_scope_archive_revision_and_time(self):
        """功能名：热度绑定确切版本。
        适用条件：登记使用后变更原件或其可读范围。
        子功能：验证换版、撤回、归档、反证和停用部件时退出，不向新版本传递。
        不适用条件：不移除历史原件。
        """
        for action in [
            Change("withdraw", "m1"),
            Change("archive", "m1"),
            Change("correct", "m1", note(3, occurred=note(1).occurred)),
            Change("add", note=note(4, against=("m1",))),
        ]:
            with self.subTest(action=action.op):
                d = Desk()
                d.run("enable")
                d.search("old")
                d.mark("old")
                before = d.s.store.read().head
                d.now += timedelta(minutes=2)
                d.submit(action)
                self.assertEqual(d.run("inspect")["active"], [])
                self.assertEqual(d.run("inspect")["recent"], [])
                self.assertEqual(d.search()["boost"], {})
                with self.assertRaisesRegex(Rejected, "heat_ticket"):
                    d.mark("old")
                with self.assertRaisesRegex(Rejected, "stale_snapshot"):
                    d.ask("heat", head=before, input={"action": "inspect"})
        d = self.d
        d.search("a")
        d.mark("a")
        self.assertIsNone(d.ask("state", known="2026-11-08")["heat"])
        for field in ("at", "known"):
            with self.assertRaisesRegex(Rejected, "historical"):
                d.ask("heat", input={"action": "inspect"}, **{field: "2026-11-08"})
        enabled = list(d.s.enabled)
        for parts in (["diary"], ["library"]):
            d.s.request(
                {
                    "op": "configure",
                    "config": d.s.config,
                    "paused": False,
                    "enabled": parts,
                }
            )
            self.assertEqual(d.run("inspect")["recent"], [])
            self.assertEqual(d.search()["boost"], {})
        d.s.request(
            {
                "op": "configure",
                "config": d.s.config,
                "paused": False,
                "enabled": enabled,
            }
        )
        self.assertEqual(len(d.run("inspect")["recent"]), 1)
        d.s.request(
            {
                "op": "configure",
                "config": d.s.config,
                "paused": True,
                "enabled": enabled,
            }
        )
        with self.assertRaisesRegex(Rejected, "paused"):
            d.run("inspect")

    def test_unavailable_search_domain_is_not_a_missing_memory(self):
        """功能名：区分缺资料和没有合适的部件可查。
        适用条件：全部停用、只指定停用部件、缺少所需类别或排除全部。
        子功能：核对受限标记和反复查询后缺口数量，并以可用范围未命中作对照。
        不适用条件：不推测停用部件内的内容。
        """
        d = self.d
        for parts, filters in [
            ([], {}),
            (["diary"], {"include": {"part": ["contacts"]}}),
            (["diary"], {"include": {"part": ["diary", "contacts"]}}),
            (["diary"], {"include": {"kind": ["claim"]}}),
            (["diary"], {"exclude": {"part": ["diary"]}}),
        ]:
            d.s.request(
                {
                    "op": "configure",
                    "config": d.s.config,
                    "paused": False,
                    "enabled": parts,
                }
            )
            for _ in range(2):
                r = d.search(
                    f"case{len(d.run('inspect')['recent'])}{len(parts)}",
                    filters=filters,
                )
                self.assertEqual(r["outcome"], "limited")
            self.assertEqual(d.run("inspect")["gaps"], [])
        self.assertEqual(d.search(phrase="山谷风车")["outcome"], "miss")

    def test_normalize_filters_and_replay_keeps_budget(self):
        """功能名：区分查询意图与回放参数。
        适用条件：相同筛选的录入顺序、模式或预算发生变化。
        子功能：只按词和规范筛选归并，重查保留最近预算，禁止遗漏排除项。
        不适用条件：不合并同词不同事项。
        """
        d = self.d
        white = {"include": {"source": ["s2", "s1"]}, "exclude": {"event": ["另外"]}}
        reverse = {"include": {"source": ["s1", "s2"]}, "exclude": {"event": ["另外"]}}
        d.search("a", filters=white)
        d.search(
            "b", filters=reverse, mode="broad", order="verified", limit=3, bytes=100
        )
        d.search("c", filters={"include": {"source": ["s1"]}})
        r = d.run("inspect")
        self.assertEqual(len(r["frequent"]), 1)
        q = r["frequent"][0]
        self.assertEqual(q["count"], 2)
        self.assertEqual(
            q["query"],
            {
                **Q,
                "filters": {**reverse, "all": []},
                "mode": "broad",
                "order": "verified",
                "limit": 3,
                "bytes": 100,
            },
        )
        self.assertEqual(white["include"]["source"], ["s2", "s1"])
        self.assertEqual(d.search(**q["query"])["ids"], ["m2", "m1"])

    def test_association_cap_clock_and_handled_feedback(self):
        """功能名：给直接提及与联想限流。
        适用条件：用户在结果列表以外看见当前原件。
        子功能：精确去重、限制弱联想叠加、区分未知和零，时钟倒退时先隐藏。
        不适用条件：不把多次联想当明确采用。
        """
        d = self.d
        for j in range(8):
            d.now = NOW + timedelta(minutes=11 * j)
            d.run("touch", token=f"idea{j}", target="m1", kind="associate")
        d.run("touch", token="idea7", target="m1", kind="associate")
        with self.assertRaisesRegex(Rejected, "token_conflict"):
            d.run("touch", token="idea7", target="m2", kind="associate")
        with self.assertRaisesRegex(Rejected, "heat_kind"):
            d.run("touch", token="invented", target="m2", kind="used")
        r = d.run("inspect")
        self.assertEqual(r["recent"], [])
        self.assertEqual(r["active"][0]["uses"], 8)
        self.assertEqual(r["active"][0]["layer"], "cool")
        self.assertLess(r["active"][0]["level"], 0.048)
        d.run("touch", token="name", target="m2", kind="mention")
        self.assertEqual(d.run("inspect")["active"][0]["id"], "m2")
        d.now = NOW - timedelta(seconds=1)
        self.assertEqual(d.run("inspect")["active"], [])

    def test_decay_independent_of_impression_and_reconstruction(self):
        """功能名：将重要度和过去使用分开。
        适用条件：同一时刻相同操作，有的原件缺估价，有的重建昂贵。
        子功能：起点相同，分别验证印象下界、重建收益以及相同的冷却曲线。
        不适用条件：不使用取得成本代替重建成本。
        """
        d = Desk(
            entries=[
                note(1),
                note(2, kind="event", cost=Cost(acquisition=900)),
                note(3, kind="event", cost=Cost(rebuild=600, verify=60, chance=1)),
                note(4, kind="event", cost=Cost(rebuild=0, verify=0, chance=0)),
            ]
        )
        d.run("enable")
        for j in range(1, 5):
            d.run("touch", token=f"a{j}", target=f"m{j}", kind="mention")
        stats = {i["id"]: i for i in d.run("inspect")["active"]}
        self.assertEqual(len({i["level"] for i in stats.values()}), 1)
        self.assertGreater(stats["m1"]["importance"], 0)
        self.assertIsNone(stats["m2"]["importance"])
        self.assertAlmostEqual(stats["m3"]["importance"], 0.9)
        self.assertEqual(stats["m4"]["importance"], 0)
        self.assertEqual(stats["m1"]["forecast"], stats["m2"]["forecast"])
        self.assertEqual(stats["m3"]["forecast"], stats["m2"]["forecast"])
        self.assertEqual(stats["m3"]["grade"], "high")
        self.assertEqual(stats["m4"]["forecast"], stats["m2"]["forecast"])

    def test_paused_drop_and_clear_reject_old_tabs(self):
        """功能名：确认暂停、移除和清空的边界。
        适用条件：已有常用搜索和原件反馈。
        子功能：逐条清理、暂停保留、清空停用和旧回执失效。
        不适用条件：不保证媒体擦除。
        """
        d = self.d
        d.search("a")
        d.mark("a")
        d.search("b")
        d.run("drop", id="a")
        self.assertEqual(d.run("inspect")["active"], [])
        self.assertEqual(len(d.run("inspect")["recent"]), 1)
        with self.assertRaisesRegex(Rejected, "heat_ticket"):
            d.mark("b")
        d.run("pause")
        self.assertFalse(d.run("inspect")["enabled"])
        with self.assertRaisesRegex(Rejected, "heat_off"):
            d.search("c")
        self.assertEqual(len(d.run("inspect")["recent"]), 1)
        d.run("enable")
        epoch = d.epoch
        d.run("clear")
        self.assertFalse(d.status()["enabled"])
        self.assertEqual(d.run("inspect")["recent"], [])
        with self.assertRaisesRegex(Rejected, "heat_changed"):
            d.run("enable", epoch=epoch)
        self.assertEqual(d.ask("find", history=False, **Q)["ids"], ["m2", "m1"])

    def test_reset_one_memory_preserves_history_and_other_marks(self):
        """功能名：只重置一条原件的使用热度。
        适用条件：直接提及和一次多结果搜索同时存在。
        子功能：同一原件的正负标记退出，其他原件、搜索词和未解决状态保留。
        不适用条件：不恢复过期反馈回执。
        """
        d = self.d
        d.run("touch", target="m1", kind="mention", token="direct")
        d.search("a")
        d.mark("a", "wrong")
        d.mark("a", "open", "m2")
        d.run("unresolved", ticket="a")
        self.assertLess(d.search()["boost"]["m1"]["factor"], 1)
        d.run("reset", target="m1")
        report = d.run("inspect")
        self.assertEqual([card["id"] for card in report["active"]], ["m2"])
        self.assertEqual([r["result"] for r in report["recent"]], ["unsolved"])
        self.assertNotIn("m1", d.search()["boost"])
        with self.assertRaisesRegex(Rejected, "heat_ticket"):
            d.mark("a")
        with self.assertRaisesRegex(Rejected, "heat_missing"):
            d.run("reset", target="m1")

    def test_capacity_and_invalid_input(self):
        """功能名：验证容量、到期与格式。
        适用条件：历史达到容量上限或口径不合要求。
        子功能：独立核对淘汰顺序、时间边界、非法字段与查询类型。
        不适用条件：不据此承担大规模并发保证。
        """
        d = self.d
        view = d.s.engine().snapshot(Horizon(NOW, NOW))
        state = {"rows": [], "epoch": "test", "enabled": True}
        demand = heat.recipe(Q)
        for j in range(heat.CAPACITY + 3):
            heat_actions.append(state, view, NOW, f"r{j}", demand, "miss", {})
        heat_actions.validate(state)
        self.assertEqual((len(state["rows"]), state["rows"][0]["id"]), (256, "r3"))
        self.assertEqual(
            heat_actions.recent(state["rows"], NOW + timedelta(days=90)), []
        )
        for opts in [
            {"order": "unknown"},
            {"mode": []},
            {"filters": {"include": {"extra": ["item"]}}},
            {"limit": True},
            {"phrase": ""},
            {"head": "extra"},
            {"history": True},
        ]:
            with self.assertRaises(Rejected):
                d.search("bad", **opts)
        for action in (
            {"action": "inspect", "extra": "bad"},
            {"action": "unknown"},
            {"action": []},
            {"action": "touch", "target": "m1", "kind": "used"},
        ):
            with self.assertRaises(Rejected):
                d.ask("heat", input=action)
        self.assertEqual(d.run("inspect")["recent"], [])


class LocalFiles(unittest.TestCase):
    def setUp(self):
        """功能名：创建一次性文件库。
        适用条件：需要验证持久性和故障隔离。
        子功能：每次独立创建专用临时目录，固定快照。
        不适用条件：不读取任何用户目录。
        """
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.d = Desk(FileStore(self.root, SCOPE, create=True))
        self.path = self.root / "search-activity.json"
        self.fact = self.root / "journal.json"
        self.before = self.fact.read_bytes()

    def test_separate_storage_reopen_and_multiple_windows(self):
        """功能名：验证本机搜索记录独立存放。
        适用条件：首次打开、再次打开、两个会话先后操作。
        子功能：检查开关、调序、明文范围和清空后旧页面的处理。
        不适用条件：不保证恶意软件无法查看文件。
        """
        self.assertFalse(self.path.exists())
        self.d.ask("find", history=False, **Q)
        self.assertFalse(self.path.exists())
        self.d.run("enable")
        self.d.search("a")
        self.d.mark("a")
        text = self.path.read_text("utf8")
        self.assertIn("资料", text)
        self.assertNotIn("校对原文", text)
        self.assertNotIn("资料目录", text)
        other = Desk(FileStore(self.root, SCOPE), entries=[])
        self.assertTrue(other.status()["persistent"])
        self.assertEqual(other.search()["ids"], ["m1", "m2"])
        with self.assertRaisesRegex(Rejected, "heat_ticket"):
            other.mark("a")
        other.search("b", phrase="独立搜索")
        self.assertEqual(len(self.d.run("inspect")["recent"]), 2)
        other.run("clear")
        with self.assertRaisesRegex(Rejected, "heat_changed"):
            self.d.search("old")
        self.assertNotIn("独立搜索", self.path.read_text("utf8"))
        self.assertEqual(self.fact.read_bytes(), self.before)
        self.assertEqual(loads(self.path.read_text("utf8"))["state"]["rows"], [])

    def test_compare_both_versions_and_failed_storage(self):
        """功能名：验证并行保存和写盘异常。
        适用条件：已经拿到旧副本后，另一会话写入历史或原件。
        子功能：比较两份版本，注入写盘失败，检查上一份历史可读。
        不适用条件：不模拟断电恢复。
        """
        d = self.d
        d.run("enable")
        a = ActivityStore(d.s.store)
        head = d.s.store.read().head
        old, stamp = a.read(head)
        d.search("a")
        with self.assertRaisesRegex(Rejected, "heat_changed"):
            a.write(old, head=head, expected=stamp)
        before = self.path.read_bytes()
        with (
            patch(
                "lingshu.adapters.activity.atomic_write_text",
                side_effect=OSError("full"),
            ),
            self.assertRaises(OSError),
        ):
            d.search("b")
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(len(d.run("inspect")["recent"]), 1)
        self.assertEqual(d.ask("find", history=False, **Q)["ids"], ["m2", "m1"])
        d.submit(Change("add", note=note(3)))
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            a.write(old, head=head, expected=stamp)
        self.assertEqual(len(d.run("inspect")["recent"]), 1)

    def test_corruption_size_and_scope_are_isolated(self):
        """功能名：验证局部损坏不会污染基础检索。
        适用条件：非法文本、格式错误、摘要损坏、范围错误或容量超限。
        子功能：即使重新计算摘要也检查结构，禁止静默覆盖和无授权回放。
        不适用条件：不把无密钥摘要当成认证。
        """
        d = self.d
        d.run("enable")
        d.search("a")
        base = loads(self.path.read_text("utf8"))
        original = base.pop("digest")
        samples = [
            b"\xff",
            b"{",
            b"A" * (MAX_ACTIVITY + 1),
            canonical({**base, "digest": original[:-1]}).encode(),
        ]
        for key, value in (
            ("scope", "alien"),
            ("anchor", "f" * 64),
            ("format", True),
            ("state", {**base["state"], "rows": [None]}),
            ("state", {**base["state"], "enabled": "yes"}),
        ):
            body = {**base, key: value}
            samples.append(canonical({**body, "digest": digest(body)}).encode())
        for i, bad in enumerate(samples):
            with self.subTest(i=i):
                self.path.write_bytes(bad)
                self.assertFalse(d.status()["available"])
                self.assertEqual(d.ask("find", history=False, **Q)["ids"], ["m2", "m1"])
                with self.assertRaisesRegex(Rejected, "heat_data"):
                    d.run("inspect")
                with self.assertRaisesRegex(Rejected, "heat_data"):
                    d.run("clear")
                self.assertEqual(self.path.read_bytes(), bad)
        self.assertEqual(self.fact.read_bytes(), self.before)

    def test_matching_scope_but_unrelated_journal(self):
        """功能名：防止将记录移植到同名不同历史。
        适用条件：两个工作台具有相同范围名和不同资料。
        子功能：将独立副本放进另一临时目录，检查旧锚点被拒绝。
        不适用条件：不抵抗能恶意重写两份文件的进程。
        """
        self.d.run("enable")
        self.d.search("a")
        with TemporaryDirectory() as other:
            second = Desk(FileStore(other, SCOPE, create=True), entries=[note(4)])
            (Path(other) / "search-activity.json").write_bytes(self.path.read_bytes())
            self.assertFalse(second.status()["available"])
            self.assertEqual(second.ask("find", history=False, **Q)["ids"], ["m4"])


if __name__ == "__main__":
    unittest.main()
