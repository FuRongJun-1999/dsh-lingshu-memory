"""事件关系按层核对，断言原件、独立分支、人工归属与管理记录。"""

import unittest
from datetime import datetime, timedelta
from tempfile import TemporaryDirectory

from lingshu.adapters.journal import FileStore, MemoryStore
from lingshu.kernel import Change, Engine, Horizon, Note, Rejected, Scope
from lingshu.kernel.ledger import canonical
from lingshu.plugins import event_links, event_tree, trip_clues
from lingshu.plugins.planning_rules import ZONE
from lingshu.plugins.search import builtins
from lingshu.studio.session import Session
from lingshu.workflow import run

SCOPE = Scope("project", "owner")
WHEN = datetime(2026, 11, 2, 9, tzinfo=ZONE)
NOW = WHEN + timedelta(hours=4)
LATER = NOW + timedelta(minutes=20)
EVENT = "课外"
MEET = "书展明天上午九点在北门集合"
ROOT = {"event": EVENT, "message_id": "m1"}


def note(i, body, *, event=EVENT, at=None, pair=("diary", "message"), **kw):
    """功能名：生成一条合成原件。
    适用条件：已给出版本与合成文本。
    子功能：分开事项、角色、发言时间及原件类型。
    不适用条件：不引入真实对话。
    """
    return Note(
        f"m{i}",
        *pair,
        f"标题{i}",
        body,
        event,
        at or WHEN + timedelta(seconds=i * 30),
        f"doc{i}",
        **kw,
    )


def commit(e, *items, known=NOW):
    """功能名：提交一批测试变更。
    适用条件：已建立独立内存库。
    子功能：兼容正文和管理动作，指定独立获知时间。
    不适用条件：不代替落盘测试。
    """
    data = e.store.read()
    return e.submit(
        tuple(
            row if isinstance(row, Change) else Change("add", note=row) for row in items
        ),
        expected=data.head,
        known=known,
        token=f"tx{len(data.commits)}",
    )


def start(*entries):
    """功能名：创建事件验收现场。
    适用条件：一组独立案例。
    子功能：按编号生成原话，允许传入其他完整版本。
    不适用条件：不借用其他测试中的状态。
    """
    e = Engine(MemoryStore(SCOPE), SCOPE, builtins())
    commit(
        e,
        *(
            note(i, row) if isinstance(row, str) else row
            for i, row in enumerate(entries, 1)
        ),
    )
    return e


def work(e, action="event_tree", now=NOW, **kw):
    """功能名：用持有人工作流验证。
    适用条件：已有测试账本。
    子功能：绑定当前版本，自动填入事项和默认起点。
    不适用条件：不复用前一轮写入令牌。
    """
    opts = {"action": action, "event": EVENT}
    if action == "event_tree":
        opts["message_id"] = "m1"
    return run(e, {**opts, **kw}, now=now, expected=e.store.read().head)


def link(e, source, target, relation, previous=None, now=NOW):
    """功能名：手动确认一条测试关系。
    适用条件：明确选定方向、两端与关系。
    子功能：同时测试新建和换版。
    不适用条件：不跳过真实的事件登记校验。
    """
    return work(
        e,
        "save_event_link",
        source=source,
        target=target,
        relation=relation,
        previous=previous,
        now=now,
        token=f"save{len(e.store.read().commits)}",
    )


def values(result):
    """功能名：取出单对象案例的字段。
    适用条件：每种分支字段至多一个对象。
    子功能：便于逐项比对。
    不适用条件：多个随行对象需直接核对数组。
    """
    return {r["field"]: r for g in result["branches"] for r in g["items"]}


class BranchTests(unittest.TestCase):
    def test_split_and_exact_quote(self):
        """功能名：核对票务、交通和随行的独立原话。
        适用条件：同一消息带全角标点和表情。
        子功能：按原件半开区间核对，区分交通费用、报价、请客意愿与实际购票。
        不适用条件：不把原话当作支付流水。
        """
        raw = "书展门票３０元一张，林禾说她请，😊，团子就不带了"
        e = start(
            MEET,
            "约好拼车去书展，上午九点在北门集合",
            "书展车费平摊",
            raw,
            "摄影展门票六十元",
        )
        before = e.store.read().head
        t = work(e)
        self.assertEqual(t["appointment"]["state"], "planned")
        self.assertEqual(e.store.read().head, before)
        v = values(t)
        self.assertEqual(
            {k: r["status"] for k, r in v.items()},
            {
                "ride": "arranged",
                "fare": "split",
                "order": "unknown",
                "price": "quoted",
                "offer": "offered",
                "bring": "leave",
            },
        )
        self.assertEqual(v["price"]["value"], "30元")
        self.assertEqual(v["bring"]["value"], "团子")
        for field in ("offer", "price", "bring"):
            (h,) = v[field]["history"]
            self.assertEqual(h["id"], "m4")
            self.assertEqual(h["quote"], raw[h["start"] : h["end"]])
            self.assertEqual(h["known"], NOW.isoformat())
        self.assertEqual(v["price"]["history"][0]["quote"], "书展门票３０元一张")
        self.assertNotIn("六十元", canonical(t))
        self.assertNotIn("３０元", canonical(t["appointment"]))

    def test_independent_changes(self):
        """功能名：按子项处理变动。
        适用条件：开售时刻、拼车取消、退票申请与活动变更先后出现。
        子功能：保持会合时间，检查改期核对、活动取消后退款待查、独立退票。
        不适用条件：不根据父项反写票务。
        """
        e = start(
            MEET,
            "书展门票明天上午八点开售",
            "书展门票已经买好",
            "书展的拼车取消了",
            "书展门票正在申请退票",
            "书展车费对半分",
        )
        a = work(e)
        self.assertIn("T09:00", a["appointment"]["due"])
        self.assertEqual(values(a)["order"]["status"], "purchased")
        self.assertEqual(values(a)["ride"]["status"], "cancelled")
        commit(e, note(7, "书展改到后天上午十点集合"))
        a = work(e)
        self.assertIn("T10:00", a["appointment"]["due"])
        self.assertEqual(values(a)["order"]["impact"], "recheck")
        self.assertEqual(values(a)["ride"]["impact"], "none")
        commit(e, note(8, "书展活动取消了，门票还没退"))
        a = work(e)
        self.assertEqual(a["appointment"]["state"], "cancelled")
        self.assertEqual(values(a)["order"]["impact"], "check_refund")
        self.assertEqual(values(a)["fare"]["impact"], "paused")
        commit(e, note(9, "书展门票已经退掉了"))
        order = values(work(e))["order"]
        self.assertEqual(order["status"], "refunded")
        self.assertEqual(order["impact"], "none")
        self.assertEqual(order["sources"], ["m9"])
        self.assertEqual([r["id"] for r in order["history"]], ["m3", "m9"])

    def test_competing_claims(self):
        """功能名：核对冲突和明确更正。
        适用条件：同一票价有不同说法。
        子功能：同时刻不按编号定胜负，晚到旧说法不覆盖明确修订。
        不适用条件：不把简单重复视为纠错。
        """
        for at in (WHEN + timedelta(seconds=60), WHEN + timedelta(seconds=90)):
            e = start(
                MEET,
                "书展门票二十元",
                note(3, "书展门票三十元", at=at),
                "书展票价是三十元",
            )
            price = values(work(e))["price"]
            self.assertEqual((price["status"], price["value"]), ("conflict", None))
            self.assertEqual(set(price["sources"]), {"m2", "m3", "m4"})
            commit(e, note(5, "书展票价改成了三十五元"))
            commit(
                e,
                note(6, "书展门票四十元", at=WHEN + timedelta(seconds=122)),
                known=LATER,
            )
            price = values(work(e, now=LATER))["price"]
            self.assertEqual(
                (price["status"], price["value"], price["sources"]),
                ("quoted", "三十五元", ["m5"]),
            )
            self.assertEqual(
                [r["id"] for r in price["history"]], ["m2", "m3", "m4", "m6", "m5"]
            )

    def test_names_and_ambiguity(self):
        """功能名：互不覆盖的随行选择。
        适用条件：点名两个对象，随后只修改其中一个。
        子功能：不同活动、同句多活动、同名片段不串入。
        不适用条件：不把称呼自动关联到某位联系人。
        """
        e = start(
            MEET,
            "书展我带上小安",
            "书展，团子就不带了",
            "书展，最终决定不带小安",
            "儿童书展门票八十元",
            "摄影展门票二十元，书展车费平摊",
        )
        t = work(e)
        self.assertEqual(t["appointment"]["status"], "candidate")
        children = t["branches"][-1]["items"]
        self.assertEqual(
            [(c["value"], c["status"]) for c in children],
            [("小安", "leave"), ("团子", "leave")],
        )
        self.assertEqual(values(t)["price"]["status"], "unknown")
        self.assertEqual(values(t)["fare"]["status"], "unknown")
        commit(e, note(7, "书展明天上午八点集合"))
        self.assertEqual(work(e)["appointment"]["status"], "ambiguous")
        self.assertEqual(work(e)["branches"], [])

    def test_negation(self):
        """功能名：验证不确定与否定表达。
        适用条件：输入提问、引用、假设或失败叙述。
        子功能：逐句校验，区别没有买到、没有退成和已经购票。
        不适用条件：不声称穷尽自然语言表达。
        """
        for text in (
            "门票多少钱？",
            "门票已经买了吗",
            "门票退票失败",
            "退票申请中",
            "我没说已经买票",
            "如果取消就退票",
            "听说书展取消了，门票已经买了",
            "我不确定拼车",
            "我没有约好拼车",
            "当时说好拼车去书展，后来没约好",
            "车费不平摊了",
            "我还没决定带上豆豆",
            "我不想带上豆豆",
            "不带豆豆，还是带豆豆？",
            "票价90元起",
            "书展门票不是20元",
            "票价是二十元还是三十元",
            "车票已经买好",
            "别记录，门票20元",
            "“书展门票已买”",
            "暂定拼车已约好",
            "真希望能约好拼车",
            "我不会带上小安",
            "我没买到门票但后来买到了",
            "车费我付不起",
            "车费我出不了",
            "票价20元待核",
            "门票二十元一张是假的",
        ):
            with self.subTest(text=text):
                self.assertFalse(trip_clues.extract(text, trip_clues.GROUPS))
        for text, status in (
            ("我没买到门票", "unbought"),
            ("没有买到门票", "unbought"),
            ("书展门票还没买好", "unbought"),
            ("门票买了又退了", "refunded"),
            ("买票成功", "purchased"),
        ):
            (row,) = trip_clues.extract(text, trip_clues.GROUPS)
            self.assertEqual(row.status, status)

    def test_occurrences(self):
        """功能名：分开同名活动的不同场次。
        适用条件：周一讨论周二的活动，后改至周三。
        子功能：排除另一天的报价、旧场次追认和错误查询，同时保留改期前的历史。
        不适用条件：不靠同名和同日判断两件活动完全相同。
        """
        e = start(
            MEET,
            "明天的书展门票二十元",
            "后天书展门票八十元",
            "昨天去书展门票十元",
            "周四书展门票十二元",
            "下周二书展门票二十六元",
            "今天书展门票三十元",
        )
        before = values(work(e))["price"]
        self.assertEqual((before["sources"], before["value"]), (["m2"], "二十元"))
        link(e, "m1", "m3", "contains")
        self.assertEqual(values(work(e))["price"], before)
        commit(e, note(8, "书展改到后天上午十点集合"), note(9, "周二书展门票十元"))
        self.assertEqual(values(work(e))["price"]["impact"], "recheck")
        self.assertEqual(
            work(e, question="明天的书展门票多少钱"), {"status": "no_route"}
        )
        self.assertEqual(work(e, question="周四的票价"), {"status": "no_route"})
        tuesday = WHEN + timedelta(days=1)
        commit(e, note(10, "明天的书展门票改成了三十五元", at=tuesday), known=tuesday)
        price = values(work(e, question="周三票价", now=tuesday))["price"]
        self.assertEqual(
            (price["sources"], price["value"], price["impact"]),
            (["m10"], "三十五元", "none"),
        )
        self.assertEqual([r["id"] for r in price["history"]], ["m2", "m10"])

    def test_distinct_dates(self):
        """功能名：区分日常叙述、交易日期和会合日期。
        适用条件：一句话出现多个时间修饰语。
        子功能：保留今天买明天的票、无关心情及交通安排，拒绝其他场次。
        不适用条件：只检查有清楚字面依据的日期与动作。
        """
        e = start(
            MEET,
            "今天心情好，周二约好拼车去书展，上午九点在北门集合",
            "今天买了明天的书展门票",
            "书展门票今天买好了",
            "今天买了后天的书展门票",
            "今天心情好，明天的书展门票三十元",
        )
        v = values(work(e))
        self.assertEqual(v["order"]["sources"], ["m3", "m4"])
        self.assertEqual(v["ride"]["sources"], ["m2"])
        self.assertEqual(v["price"]["sources"], ["m6"])

    def test_conditional_scope(self):
        """功能名：保留整句条件的作用范围。
        适用条件：一句话同时涉及主活动和子安排。
        子功能：排除假设式取消、转述改期，识别明确取消后尚未退票的对比。
        不适用条件：不根据沉默判断是否已经退票。
        """
        for text in (
            "如果拼车取消，书展取消了",
            "听说门票售罄，书展改到后天十点集合",
            "万一门票没买到，书展取消吗？",
        ):
            e = start(MEET, text)
            self.assertEqual(work(e)["appointment"]["state"], "planned")
            self.assertEqual(values(work(e))["ride"]["status"], "unknown")
        e = start(MEET, "书展门票买好了", "书展取消了但门票还没退")
        self.assertEqual(work(e)["appointment"]["state"], "cancelled")
        self.assertEqual(values(work(e))["order"]["impact"], "check_refund")


class RegistrationTests(unittest.TestCase):
    def test_pending(self):
        """功能名：验证相邻消息的归属与排除。
        适用条件：同伴称呼重复，第二条没有活动名。
        子功能：比较确认前、确认后、排除后、解除后与此前获知视图。
        不适用条件：不利用第二条再吸纳第三条。
        """
        e = start(
            "明天上午九点在北门集合",
            "我跟小岚约好拼车去书展，上午九点在北门集合",
            "门票20元一张小岚说她请，竹子就不带了",
            "小岚说她请门票",
        )
        initial = work(e)
        (batch,) = initial["pending"]
        self.assertEqual({r["id"] for r in batch}, {"m3"})
        self.assertEqual({r["via"] for r in batch}, {"m2"})
        self.assertEqual({r["field"] for r in batch}, {"offer", "price", "bring"})
        self.assertEqual(values(initial)["price"]["status"], "unknown")
        link(e, "m1", "m3", "contains")
        confirmed = work(e)
        self.assertEqual(values(confirmed)["price"]["value"], "20元")
        self.assertEqual(values(confirmed)["price"]["history"][0]["method"], "owner")
        self.assertEqual(values(confirmed)["order"]["status"], "unknown")
        self.assertEqual(confirmed["pending"], [])
        version = confirmed["links"][0]["id"]
        link(e, "m1", "m3", "exclude", previous=version, now=LATER)
        excluded = work(e, now=LATER)
        self.assertEqual(excluded["links"][0]["relation"], "exclude")
        self.assertEqual(values(excluded)["price"]["status"], "unknown")
        self.assertEqual(excluded["pending"], [])
        old = event_tree.tree(e.snapshot(Horizon(LATER, NOW)), **ROOT)
        self.assertEqual(old["links"][0]["id"], version)
        self.assertEqual(values(old)["price"]["value"], "20元")
        work(
            e, "remove_event_link", now=LATER, token="rm", id=excluded["links"][0]["id"]
        )
        self.assertEqual(work(e, now=LATER)["pending"], initial["pending"])

    def test_weak_signals(self):
        """功能名：验证弱线索的限制。
        适用条件：原话没有直接提及活动名称。
        子功能：逐一去掉同伴称呼、时距或相邻关系，并核对题名冲突。
        不适用条件：不能检测所有同名人物。
        """
        for others in (
            ("门票二十元",),
            ("天气不错", "门票二十元小岚说她请"),
            ("摄影展门票二十元小岚说她请",),
            (note(3, "门票二十元小岚说她请", at=WHEN + timedelta(minutes=4)),),
        ):
            e = start(
                "明天上午九点在北门集合",
                "我跟小岚约好拼车去书展，上午九点在北门集合",
                *others,
            )
            self.assertEqual(work(e)["pending"], [])
            self.assertEqual(values(work(e))["price"]["status"], "unknown")
        e = start(MEET, "摄影展门票二十元", "书展门票二十五元")
        link(e, "m1", "m2", "contains")
        link(e, "m1", "m3", "exclude")
        self.assertEqual(values(work(e))["price"]["status"], "unknown")

    def test_nested(self):
        """功能名：展开已登记的两层前提和邻接边。
        适用条件：日记、图书馆内有独立的可读原件。
        子功能：核对方向、深度、反查上级、截断无关的相关链，管理记录不进入事实集。
        不适用条件：可见前提不代表验收完成。
        """
        e = start(
            note(1, "参展", pair=("diary", "event")),
            note(2, "准备凭证", pair=("library", "goal")),
            note(3, "核对编号", pair=("library", "goal")),
            "附近酒店",
            "酒店评价",
        )
        for s, t, k in (
            ("m1", "m2", "contains"),
            ("m2", "m3", "requires"),
            ("m1", "m4", "related"),
            ("m4", "m5", "related"),
        ):
            link(e, s, t, k)
        t = work(e)
        self.assertEqual(t["appointment"], {"status": "record"})
        self.assertEqual(t["branches"], [])
        self.assertEqual(
            {(r["depth"], r["target"], r["incoming"]) for r in t["links"]},
            {(1, "m2", False), (1, "m4", False), (2, "m3", False)},
        )
        self.assertEqual(
            [(r["target"], r["incoming"]) for r in work(e, message_id="m3")["links"]],
            [("m2", True)],
        )
        self.assertEqual(
            {r["target"] for r in work(e, message_id="m4")["links"]}, {"m1", "m5"}
        )
        v = e.snapshot(Horizon(NOW, NOW))
        for row in t["links"]:
            self.assertNotIn(row["id"], v.readable(EVENT))
            self.assertEqual(work(e, message_id=row["id"]), {"status": "unknown"})

    def test_related_is_one_edge(self):
        """功能名：同一条双向相关关系只展示一次。
        适用条件：子项能沿前提到达，也能经一跳相关直接找到。
        子功能：验证反向登记与正向等效，层内反查相关不越过一步，不将相关当作归属。
        不适用条件：不要求相关边构成有向无环图。
        """
        for source, target in (("m3", "m1"), ("m1", "m3")):
            e = start(MEET, "凭证", "书展门票二十元", "发票", "抬头")
            link(e, "m1", "m2", "contains")
            link(e, "m2", "m3", "requires")
            link(e, source, target, "related")
            link(e, "m4", "m2", "related")
            link(e, "m4", "m5", "requires")
            t = work(e)
            self.assertEqual(len(t["links"]), 4)
            self.assertEqual(len({r["id"] for r in t["links"]}), 4)
            self.assertEqual({r["target"] for r in t["links"]}, {"m2", "m3", "m4"})
            self.assertEqual(values(t)["price"]["status"], "unknown")

    def test_bad_topology(self):
        """功能名：拒绝错误关系。
        适用条件：已有两层依赖。
        子功能：验证联合环、重复、错端点、跨事项、自环、双上级及错版。
        不适用条件：不把图结构正确当作内容正确。
        """
        e = start(MEET, "票务", "收据", "同事", note(5, "票务", event="另一个事项"))
        link(e, "m1", "m2", "contains")
        link(e, "m2", "m3", "requires")
        old = work(e)["links"][0]["id"]
        head = e.store.read().head
        cases = (
            ("m3", "m1", "contains", None, "event_cycle"),
            ("m2", "m1", "related", None, "event_duplicate"),
            ("m4", "m2", "contains", None, "event_parent"),
            ("m1", "m2", "contains", old, "event_duplicate"),
            ("m4", "m1", "related", old, "event_version"),
            ("m1", "m5", "contains", None, "event_endpoint"),
            ("m1", "m1", "contains", None, "event_endpoint"),
            ("m1", "m3", "caused", None, "event_relation"),
        )
        for source, target, kind, prior, reason in cases:
            with self.subTest(reason=reason), self.assertRaisesRegex(Rejected, reason):
                link(e, source, target, kind, prior)
        self.assertEqual(e.store.read().head, head)

    def test_unavailable(self):
        """功能名：隐藏失效端点并保留解除入口。
        适用条件：登记后原件不可用、受质疑或换版。
        子功能：不带出旧编号、标题、正文或下一层，不跟随新版本。
        不适用条件：不擦除已保存的历史。
        """
        for action in (
            Change("archive", "m2"),
            Change("withdraw", "m2"),
            Change(
                "correct", "m2", note(4, "门票二十元", at=WHEN + timedelta(minutes=1))
            ),
            Change("add", note=note(4, "存疑", against=("m2",))),
        ):
            e = start(MEET, "门票十元", "票根")
            link(e, "m1", "m2", "contains")
            link(e, "m2", "m3", "requires")
            self.assertEqual(values(work(e))["price"]["value"], "十元")
            commit(e, action, known=LATER)
            t = work(e, now=LATER)
            (lost,) = t["links"]
            self.assertEqual(lost["state"], "missing")
            self.assertIsNone(lost["target"])
            self.assertIsNone(lost["title"])
            self.assertIsNone(lost["kind"])
            self.assertNotIn("十元", canonical(t))
            self.assertNotIn('"m2"', canonical(t))
            self.assertEqual(values(t)["price"]["status"], "unknown")
            work(e, "remove_event_link", now=LATER, id=lost["id"], token="rm")
            self.assertEqual(work(e, now=LATER)["links"], [])

    def test_retry(self):
        """功能名：核对关系写入重试。
        适用条件：相同令牌绑定旧版请求。
        子功能：重放相同内容，拒绝改用不同端点与过时写入。
        不适用条件：不把重试认定为另一次人工核对。
        """
        e = start(MEET, "门票二十元", "门票三十元")
        req = {
            "action": "save_event_link",
            "source": "m1",
            "target": "m2",
            "relation": "contains",
            "event": EVENT,
            "previous": None,
            "token": "proof",
        }
        old = e.store.read().head
        first = run(e, req, expected=old, now=NOW)
        head = e.store.read().head
        retry = run(e, req, expected=old, now=LATER)
        self.assertEqual(first["revision"], retry["revision"])
        with self.assertRaises(Rejected):
            run(e, {**req, "target": "m3"}, expected=old, now=LATER)
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            run(e, {**req, "token": "new"}, expected=old, now=LATER)
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            run(e, {"action": "event_tree", **ROOT}, expected=old, now=LATER)
        self.assertEqual(head, e.store.read().head)

    def test_separate_parent(self):
        """功能名：尊重已选择的另一条上级。
        适用条件：消息提到同名活动，持有人已把它归给另一个目标。
        子功能：确认当前出行不会再自动收编该原件。
        不适用条件：不改变主约定的日历证据。
        """
        e = start(MEET, "书展门票十五元", note(3, "场馆报价", pair=("library", "goal")))
        self.assertEqual(values(work(e))["price"]["value"], "十五元")
        link(e, "m3", "m2", "contains")
        self.assertEqual(values(work(e))["price"]["status"], "unknown")
        self.assertEqual(work(e, message_id="m3")["links"][0]["target"], "m2")

    def test_reopen(self):
        """功能名：在独立文件库核对归属登记。
        适用条件：在临时目录顺序打开三次工作台。
        子功能：复核原件、关系的持久化和排除换版，确保重复读取不改账。
        不适用条件：不代表断电或多主机验收。
        """
        with TemporaryDirectory() as directory:
            e = Engine(FileStore(directory, SCOPE, create=True), SCOPE, builtins())
            commit(e, note(1, MEET), note(2, "门票二十元"))
            link(e, "m1", "m2", "contains")
            before = work(e)
            e2 = Engine(FileStore(directory, SCOPE), SCOPE, builtins())
            self.assertEqual(work(e2), before)
            link(e2, "m1", "m2", "exclude", before["links"][0]["id"], now=LATER)
            e3 = Engine(FileStore(directory, SCOPE), SCOPE, builtins())
            stamp = e3.store.path.read_bytes()
            self.assertEqual(values(work(e3, now=LATER))["price"]["status"], "unknown")
            self.assertEqual(e3.store.path.read_bytes(), stamp)


class ReadTests(unittest.TestCase):
    def test_question_budget(self):
        """功能名：核对问题选材与整包计量。
        适用条件：报价有争议，同一次出行还有交通、随行及任务。
        子功能：指定票务后不返回其他分支、关系或整条原话，预算不足则不截断冲突。
        不适用条件：按出行类别查阅不能替代对外授权。
        """
        e = start(
            MEET, "书展门票十元，车费平摊，团子就不带了", "书展门票二十元", "核对凭证"
        )
        link(e, "m1", "m4", "requires")
        q = {"question": "书展门票买了吗"}
        t = work(e, **q)
        self.assertEqual(set(values(t)), {"order", "price", "offer"})
        self.assertEqual(set(t["appointment"]), {"state", "activity"})
        self.assertEqual(values(t)["price"]["status"], "conflict")
        self.assertNotIn("links", t)
        for word in ("团子", "车费", "核对凭证", "北门"):
            self.assertNotIn(word, canonical(t))
        size = len(canonical(t).encode())
        self.assertEqual(work(e, max_bytes=size, **q), t)
        self.assertEqual(work(e, max_bytes=size - 1, **q), {"status": "budget"})
        self.assertEqual(work(e, question="摄影展的门票呢"), {"status": "no_route"})
        self.assertEqual(work(e, question="怎么穿"), {"status": "no_route"})
        self.assertEqual(
            [
                row["group"]
                for row in work(e, question="怎么去，是否带上团子")["branches"]
            ],
            ["transport", "company"],
        )
        self.assertEqual(work(e, max_bytes=0), {"status": "budget"})

    def test_sources(self):
        """功能名：当前可用性和双时间检查。
        适用条件：材料包含后来补录、跨事项、拒记、转述、残缺及未启用部件。
        子功能：约束发生和得知的时点，停用部件，撤回起点。
        不适用条件：不验证生产身份。
        """
        e = start(
            MEET,
            note(2, "书展门票十二元", event="其他"),
            note(3, "书展门票十五元", origin="retold"),
            "请不要记录，书展门票十九元",
            note(5, "书展门票十七元", complete=False),
        )
        commit(e, note(6, "书展门票八元"), known=LATER)
        for valid, known in ((LATER, NOW), (WHEN + timedelta(seconds=150), LATER)):
            t = event_tree.tree(e.snapshot(Horizon(valid, known)), **ROOT)
            self.assertEqual(values(t)["price"]["status"], "unknown")
        t = work(e, now=LATER)
        self.assertEqual(values(t)["price"]["value"], "八元")
        for target in ("m2", "m3", "m4", "m5"):
            with self.assertRaisesRegex(Rejected, "event_endpoint"):
                link(e, "m1", target, "contains", now=LATER)
        disabled = Engine(e.store, SCOPE, builtins().subset(("contacts",)))
        with self.assertRaisesRegex(Rejected, "unavailable"):
            work(disabled, now=LATER)
        diary = Engine(e.store, SCOPE, builtins().subset(("diary",)))
        a = work(diary, now=LATER)["appointment"]
        self.assertNotIn("operation", a)
        self.assertEqual(a["registration"], "unavailable")
        commit(e, Change("withdraw", "m1"), known=LATER)
        self.assertEqual(work(e, now=LATER), {"status": "unknown"})

    def test_limits(self):
        """功能名：拒绝越界和未声明的输入。
        适用条件：预算、题名、种类或分支证据过多。
        子功能：验证连续边界值及独立的出行证据数上限。
        不适用条件：不从被截断的部分得出缺席结论。
        """
        e = start(MEET, *["书展门票已买"] * 64)
        self.assertEqual(work(e, max_bytes=262144)["status"], "ok")
        commit(e, note(66, "书展门票已买"))
        self.assertEqual(work(e, max_bytes=262144), {"status": "limit"})
        self.assertEqual(work(e, question="怎么去")["status"], "ok")
        for args in (
            {"max_bytes": True},
            {"max_bytes": -1},
            {"max_bytes": 262145},
            {"arbitrary": True},
            {"question": False},
            {"question": " "},
            {"question": "票" * 257},
            {"topics": ["书展", "书展"]},
            {"message_id": []},
            {"topics": ["展"]},
        ):
            with self.subTest(args=args), self.assertRaises(Rejected):
                work(e, **args)
        chain = [event_links.Link(f"p{i}", f"p{i + 1}", "requires") for i in range(129)]
        event_links._validate(chain[:128])
        with self.assertRaisesRegex(Rejected, "event_capacity"):
            event_links._validate(chain)

    def test_example(self):
        """功能名：隔离正式空间与示例。
        适用条件：工作台处于当前时间且仅在示例库可演练。
        子功能：核对乱序、重复和正式空间阻断，以及登记、更新、结案的分步确认。
        不适用条件：不替用户把真实日程写入示例。
        """
        session = Session.practice(clock=lambda: NOW)
        real = Session(MemoryStore(SCOPE), clock=lambda: NOW)

        def invoke(s, phase):
            """功能名：按当前工作台版本请求场景。
            适用条件：显式指定阶段。
            子功能：绑定配置和令牌。
            不适用条件：不复用其他空间的回执。
            """
            return s.request(
                {
                    "op": "event_example",
                    "head": s.store.read().head,
                    "config": s.config,
                    "phase": phase,
                    "token": "load-" + phase,
                }
            )

        for s, phase in ((real, "start"), (session, "cancel"), (session, "change")):
            with self.assertRaises(Rejected):
                invoke(s, phase)
        self.assertFalse(real.store.read().commits)
        root = {"event": "周末看展", "message_id": "outing-meet"}
        for phase, operation, status in (
            ("start", "add", "current"),
            ("change", "change", "current"),
            ("cancel", "close", "closed"),
        ):
            invoke(session, phase)
            with self.assertRaises(Rejected):
                invoke(session, phase)
            e = session.engine()
            t = work(e, **root, now=session.now())
            a = t["appointment"]
            self.assertEqual(a["operation"], operation)
            self.assertEqual(a["registration"], "pending")
            work(
                e,
                "confirm_event",
                **root,
                replace_id=a.get("replace_id"),
                max_bytes=262144,
                fingerprint=a["fingerprint"],
                token="ok-" + phase,
                now=session.now(),
            )
            t = work(e, **root, now=session.now())
            self.assertEqual(t["appointment"]["registration"], status)
            self.assertFalse(t["appointment"].get("operation"))
            self.assertEqual(values(t)["order"]["status"], "purchased")
            self.assertEqual(values(t)["price"]["status"], "unknown")
            self.assertEqual(len(t["pending"]), 1)
