"""条件路由的合成反例与原件交付断言。"""

from dataclasses import replace
from datetime import timedelta
import unittest

from test_project_recall import EVENT, NOW, ask, entry, fixture

from lingshu.codex_mcp import _read_batch
from lingshu.kernel import Change, Cost, Horizon, Rejected
from lingshu.kernel.ledger import canonical, loads
from lingshu.plugins.importance import assess
from lingshu.plugins.value_route import Recent


class ValueRouteTests(unittest.TestCase):
    def test_five_dimensions(self):
        """功能名：分离五维输入。适用条件：含替代路径、重复来源和跨事项依赖。
        子功能：核对关键前提、付出与重建、直接复用数、未知基线和词面差。不适用条件：不推断真实跨域收益。
        """
        e = fixture(
            entry("x", "底稿", "同一内容"),
            entry("y", "底稿二", "同一内容", cost=Cost(acquisition=900)),
            entry("z", "底稿三", "新版本", cost=Cost(rebuild=90)),
            entry("p", "承诺", "按时交付", role="duty", paths=(("x", "y"), ("x", "z"))),
            entry("w", "规程", "重用"),
            *(
                replace(entry(key, key, "操作", paths=(("w",),)), source=src)
                for key, src in [("a", "one"), ("b", "two"), ("c", "two")]
            ),
            replace(
                entry("other", "另案", "不参与", event="外部", paths=(("w",),)),
                source="three",
            ),
        )
        v = assess(e.snapshot(Horizon(NOW, NOW)), EVENT)
        self.assertNotIn("other", v)
        self.assertIsNone(v["x"].novelty)
        self.assertIsNone(v["x"].rebuild)
        self.assertEqual(v["x"].grade, "critical")
        self.assertEqual(v["y"].novelty, 0)
        self.assertEqual(v["y"].grade, "useful")
        self.assertEqual(v["z"].grade, "high")
        self.assertEqual((v["w"].reuse_sources, v["w"].grade), (2, "high"))

    def test_hot_cold(self):
        """功能名：冷关键保留、同级热项前移。适用条件：标题超窗并反复询问。
        子功能：模拟实际只读批次及时间流逝，确保不写回。不适用条件：不跨进程追踪使用者。
        """
        e = fixture(
            entry("rescue", "应急预案", "留存", tags=("生存关键",)),
            *(entry(f"k{i}", f"日常{i}", "留存") for i in range(12)),
        )
        head = e.store.read().head
        recent = Recent()

        def call(queries, now=NOW):
            """功能名：固定同一时钟回查。适用条件：进程内共用热层。
            子功能：调用文件入口相同批次逻辑。不适用条件：不测试标准流传输。
            """
            return loads(
                _read_batch(
                    e.store,
                    e.registry,
                    event=EVENT,
                    queries=queries,
                    show_titles=True,
                    now=now,
                    recent=recent,
                )
            )

        self.assertNotIn("应急预案", ask(e, show_titles=True)["title_hints"])
        self.assertEqual(call([])["title_hints"][0], "应急预案")
        self.assertFalse(recent.items)
        for _ in range(5):
            call(["日常0"])
        hot = call([])
        self.assertEqual(hot["title_hints"][:2], ["应急预案", "日常0"])
        self.assertEqual(hot["routing"][0]["grade"], "critical")
        self.assertEqual(hot["routing"][1]["heat"], 0.2)
        self.assertNotIn("日常0", call([], NOW + timedelta(days=90))["title_hints"])
        self.assertEqual(e.store.read().head, head)

    def test_eligibility_first(self):
        """功能名：拒绝热度覆盖证据判定。适用条件：旧命中被撤回或遭反驳。
        子功能：同名、高热、缺证及范围外均不交付。不适用条件：不证明独立事实正确。
        """
        e = fixture(
            entry("a", "规则", "初版", tags=("生存关键",)),
            entry("b", "原料", "纸张"),
            entry("c", "重复", "一"),
            entry("d", "重复", "二"),
            entry("u", "传闻", "资料", origin="retold", tags=("生存关键",)),
        )
        recent = Recent()
        recent.observe(ask(e, "规则", "原料"), NOW)
        e.submit(
            (
                Change("withdraw", "b"),
                Change(
                    "add",
                    note=entry("no", "反证", "隐去", against=("a",), event="别处"),
                ),
            ),
            expected=e.store.read().head,
            token="later",
            known=NOW,
        )
        r = ask(e, "规则", "原料", "重复", "传闻", recent=recent)
        self.assertEqual(
            [i["status"] for i in r["results"][:3]], ["disputed", "unknown", "review"]
        )
        self.assertFalse(r["sources"])
        self.assertNotIn("隐去", canonical(r))
        self.assertNotIn("routing", r)
        self.assertFalse(ask(e, "规则", recent=recent)["sources"])

    def test_budget_and_shared_proof(self):
        """功能名：同预算内尽量交齐。适用条件：一个大项与两个共享原件的小项竞争。
        子功能：按真实整包字节精确构造边界，退一字节不能拆包。不适用条件：不近似估算令牌数。
        """
        e = fixture(
            entry("x", "长资料", "甲" * 100),
            entry("p", "共同依据", '转义"\n'),
            entry("a", "短资料甲", "一", paths=(("p",),)),
            entry("b", "短资料乙", "二", paths=(("p",),)),
        )
        q = ["长资料", "短资料甲", "短资料乙"]
        want = ask(e, *q)
        want["results"][0] = {"query": q[0], "status": "budget"}
        want["sources"] = [s for s in want["sources"] if s["id"] != "x"]
        size = len(canonical(want).encode())
        old = ask(e, *q, max_bytes=size)
        self.assertEqual([s["id"] for s in old["sources"]], ["x"])
        self.assertEqual(ask(e, *q, max_bytes=size, recent=Recent()), want)
        cut = ask(e, *q, max_bytes=size - 1, recent=Recent())
        self.assertEqual(sum(i["status"] == "found" for i in cut["results"]), 1)
        self.assertLess(len(canonical(cut).encode()), size)

    def test_critical_first_and_no_false_heat(self):
        """功能名：单项预算留给关键项。适用条件：早先普通项很热。
        子功能：检查回执中的冷热、只记实际交付、固定单据拒绝混用。不适用条件：不把访问当作持有人确认。
        """
        e = fixture(
            entry("a", "常用", "甲"), entry("b", "应急", "乙", tags=("生存关键",))
        )
        recent = Recent()
        recent.observe(ask(e, "常用"), NOW)
        packet = ask(e, "常用", "应急")
        packet["results"][1] = {"query": "应急", "status": "budget"}
        packet["sources"].pop()
        r = loads(
            _read_batch(
                e.store,
                e.registry,
                event=EVENT,
                queries=["常用", "应急"],
                now=NOW,
                max_bytes=len(canonical(packet).encode()),
                recent=recent,
            )
        )
        self.assertEqual([v["status"] for v in r["results"]], ["budget", "found"])
        self.assertEqual(list(recent.items), [("a", NOW), ("b", NOW)])
        with self.assertRaises(Rejected):
            _read_batch(
                e.store,
                e.registry,
                event=EVENT,
                queries=None,
                now=NOW,
                pin="x",
                recent=recent,
            )
