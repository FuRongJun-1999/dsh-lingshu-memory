"""隔离受管通道的逐条复验。仅用临时原件、关系和合成声明。"""

import unittest
from datetime import timedelta
from unittest.mock import patch

import test_dsh_mcp as dsh
from lingshu.desktop import session_for
from lingshu.dsh_mcp import ManagedChannel, scope_directory
from lingshu.kernel import Change, Note, Rejected
from lingshu.plugins.catalog_records import Filing, file_change
from lingshu.workflow import run


class ContextReview(unittest.TestCase):
    def setUp(self):
        lab = self.lab = dsh.ManagedReads()
        lab.setUp()
        self.addCleanup(lab.doCleanups)
        self.home = lab.home / "U"
        self.engine = session_for(
            "open", scope_directory(self.home, "U", "public")
        ).engine()
        self.reader = ManagedChannel(self.home, "A", "U", "one", review_scope="public")
        self.now = lab.t0 + timedelta(hours=2)
        lab.clock.now.return_value = self.now
        self.matter = "交接"

    def add(
        self, k, body, *, part="diary", kind="message", title="陈述", ago=0, **fields
    ):
        at = self.now - timedelta(seconds=ago)
        note = Note(k, part, kind, title, body, self.matter, at, "author", **fields)
        self.engine.submit(
            (Change("add", note=note),),
            token="seed-" + k,
            known=self.now,
            expected=self.engine.store.read().head,
        )
        hits = self.reader.call("memory_read", dict(query=body[:20]))["hits"]
        return next((h["id"] for h in hits if h["content"] == body), None)

    def ask(self, q, *refs, **args):
        return self.reader.call(
            "memory_review",
            dict(matter=self.matter, query=q, originals=list(refs), **args),
        )

    def contact(self, action, **data):
        head = self.engine.store.read().head
        return run(
            self.engine,
            dict(action=action, token="contact-" + head[:12], **data),
            expected=head,
            now=self.now,
        )["ids"][0]

    def test_guest_change_and_recent_not_persisted(self):
        dad = self.add("dad", "我爸只吃素。", ago=3600)
        mom = self.add("mom", "我妈只吃肉。", ago=3600)
        guest = self.add("guest", "我父亲下周要来我家做客。")
        head = self.engine.store.read().head
        for q, expected in (("帮我订一份菜单。", dad), ("改给我妈订一份菜单。", mom)):
            r = self.ask(q, dad, mom, guest, recent=1)
            self.assertEqual([h["id"] for h in r["hits"]], [expected])
            self.assertEqual(r["use"], "reference_only")
            self.assertEqual(r["checks"], [])
        self.assertFalse(self.ask("帮我订一份菜单。", dad, mom)["hits"])
        self.assertFalse(self.ask("帮我订一份菜单。")["hits"])
        self.assertEqual(self.engine.store.read().head, head)

    def test_parent_belongs_to_the_right_person(self):
        """功能名：核对同一亲属的不同称谓。适用条件：已确认用户原话。
        子功能：自己和两位他人分别匹配，未提及或嵌套称谓暂缓。不适用条件：不猜测联系人身份。
        """
        dad = self.add("dad", "我爸只吃素。", ago=3600)
        lin = self.add("lin", "小林的父亲只喝茶。", ago=3500)
        chen = self.add("chen", "小陈的爸爸只吃鱼。", ago=3400)
        for question, expected in (
            ("父亲吃什么？", [dad]),
            ("我的爸爸吃什么？", [dad]),
            ("给小林的爸爸做什么菜？", [lin]),
            ("小陈的父亲有什么忌口？", [chen]),
            ("小杨的父亲吃什么？", []),
            ("我爸爸的父亲吃什么？", []),
        ):
            r = self.ask(question, dad, lin, chen)
            self.assertEqual([h["id"] for h in r["hits"]], expected, question)
            self.assertEqual(r["use"], "reference_only")
        self.assertFalse(self.ask("我父亲吃什么？", lin)["hits"])
        self.assertFalse(self.ask("小林的父亲吃什么？", dad)["hits"])

    def test_family_aliases_do_not_bypass_disputes_or_withdrawals(self):
        """功能名：复查称谓改写后的冲突。适用条件：原件和后续发言均已确认。
        子功能：换称谓仍要查撤回，其他人的相反说法不算反证。不适用条件：不替用户裁决矛盾。
        """
        dad = self.add("dad", "父亲只吃素。", ago=3600)
        other = self.add("other", "小林的父亲不吃素。", ago=3500)
        against = self.add("against", "我爸不吃素。", ago=3400)
        cancel = self.add("cancel", "之前我爸爸那条撤回。", ago=3300)
        q = "我父亲吃什么？"
        self.assertEqual([h["id"] for h in self.ask(q, dad, other)["hits"]], [dad])
        self.assertEqual(self.ask(q, dad, against)["status"], "conflict")
        self.assertFalse(self.ask(q, dad, cancel)["hits"])

    def test_people_weather_and_stop(self):
        a = self.add("a1", "同事小林不喝酒。")
        b = self.add("a2", "朋友小林只喝果汁。")
        self.assertEqual(
            [h["id"] for h in self.ask("同事小林约我吃饭。", a, b)["hits"]], [a]
        )
        self.assertFalse(self.ask("小林约我吃饭。", a, b)["hits"])
        rain = self.add("rain", "下雨我习惯带伞。")
        self.assertEqual(self.ask("外面有降水。", rain)["hits"][0]["id"], rain)
        self.assertEqual(self.ask("换个话题，外面有降水。", rain)["status"], "quiet")
        cancel = self.add("cancel", "雨天这事取消。")
        self.assertFalse(self.ask("外面有降水。", rain, cancel)["hits"])

    def test_lookup_and_invalid_bindings(self):
        k = self.add("l1", "灯塔桌牌的预算是38元。")
        q = "灯塔桌牌的预算是多少？"
        self.assertEqual(self.ask(q, k, mode="lookup")["hits"][0]["id"], k)
        for args in [
            dict(scope="public"),
            dict(originals=[k, k]),
            dict(originals=["l1"]),
            dict(matter="错项", originals=[k]),
            dict(recent=True),
        ]:
            with self.assertRaises(Rejected):
                self.reader.call(
                    "memory_review", dict({"matter": self.matter, "query": q}, **args)
                )
        with self.assertRaises(Rejected):
            self.lab.reader("A").call(
                "memory_review", dict(matter=self.matter, query=q)
            )
        with self.assertRaises(Rejected):
            self.ask(q, self.add("event", "旁人转述", origin="retold"))

    def test_reviewed_knowledge_requires_all_originals(self):
        a = self.add("root1", "原始清单第一行")
        b = self.add("root2", "复核单第二行")
        k = self.add(
            "claim",
            "核查通过的摘录",
            part="library",
            kind="claim",
            title="车辆交接",
            role="review",
            paths=(("root1",), ("root2",)),
        )
        q = "请核对车辆交接"
        result = self.ask(q)
        self.assertEqual(result["status"], "review")
        self.assertEqual(result["checks"], [dict(claim=k, paths=[[a], [b]])])
        self.assertEqual({h["id"] for h in result["hits"]}, {a, b, k})
        for h in result["hits"]:
            self.assertEqual(
                self.reader.call("memory_get", dict(id=h["id"]))["hits"][0]["content"],
                h["content"],
            )
        self.lab.table.update(revision=2, withdrawn={"public": ["root1"]})
        self.lab.publish()
        self.assertFalse(self.ask(q)["hits"])

    def test_budget_and_conflict(self):
        self.add("big", "核" * 3199)
        self.add(
            "claim",
            "超出会话材料预算",
            part="library",
            kind="claim",
            title="银杏归档",
            role="review",
            paths=(("big",),),
        )
        self.assertEqual(self.ask("银杏归档")["status"], "budget")
        self.assertFalse(self.ask("银杏归档")["hits"])
        self.add("objection", "原件尚待核实", against=("big",))
        self.assertFalse(self.ask("银杏归档")["hits"])

    def test_relation_exact_witness_alias_and_revocation(self):
        item = self.add("link", "交割单的原始内容")
        a = self.contact("save_person", name="苏年", caption="", aliases=["小苏"])
        b = self.contact("save_person", name="吴雨", caption="", aliases=[])
        edge = self.contact(
            "save_relation",
            left=a,
            right=b,
            matter=self.matter,
            label="供货",
            evidence=["link"],
            symmetric=False,
        )
        r = self.ask("小苏的供货情况呢")
        self.assertEqual([h["id"] for h in r["hits"]], [item])
        self.assertEqual(r["hits"][0]["via"], ["relation"])
        self.assertFalse(r["checks"])
        self.lab.table.update(revision=2, withdrawn={"public": [edge]})
        self.lab.publish()
        self.assertFalse(self.ask("小苏的供货情况呢")["hits"])
        self.contact("save_person", name="苏宁", caption="", aliases=["小苏"])
        self.assertEqual(self.ask("小苏的供货情况呢")["status"], "ambiguous")

    def test_two_hops_require_a_relationship_question(self):
        people = [
            self.contact("save_person", name=name, caption="", aliases=[])
            for name in ("吴琳", "李凯", "周怡")
        ]
        refs = set()
        for i in range(2):
            k = f"edge{i}"
            refs.add(self.add(k, "核对单" + str(i)))
            self.contact(
                "save_relation",
                left=people[i],
                right=people[i + 1],
                matter=self.matter,
                label="供货",
                evidence=[k],
                symmetric=False,
            )
        self.assertFalse(self.ask("吴琳和周怡今天吃什么？")["hits"])
        packet = self.ask("周怡和吴琳有什么关系？")
        self.assertEqual({h["id"] for h in packet["hits"]}, refs)
        self.assertFalse(packet["checks"])
        self.lab.table.update(revision=2, withdrawn={"public": ["edge1"]})
        self.lab.publish()
        self.assertFalse(self.ask("周怡和吴琳有什么关系？")["hits"])

    def test_topic_filing_is_a_hint_until_expiry(self):
        ref = self.add(
            "rem",
            "随身物品请收好",
            part="contacts",
            kind="preference",
            until=self.now + timedelta(seconds=2),
        )
        log = self.engine.store.read()
        note = log.commits[-1].changes[0].note
        change = file_change(self.engine.scope, "file", note, Filing(aliases=("降雨",)))
        self.engine.submit((change,), expected=log.head, token="file", known=self.now)
        q = "要下雨了怎么办"
        result = self.ask(q)
        self.assertEqual([h["id"] for h in result["hits"]], [ref])
        self.assertEqual(result["status"], "candidates")
        self.assertFalse(result["checks"])
        self.lab.clock.now.return_value = self.now + timedelta(seconds=3)
        self.assertFalse(self.ask(q)["hits"])

    def test_compound_lookup_narrows_before_budget_and_rechecks_rights(self):
        """功能名：多条件查证。适用条件：已授权用户原话。子功能：排除同题干扰，换版撤权后拒绝旧引用。不适用条件：不开放未提供的历史。"""
        a = self.add("a1", "周五由苏年主持灯塔项目的评审。", ago=100)
        b = self.add("b1", "周五由吴雨主持灯塔评审。" + "乙" * 2400, ago=90)
        c = self.add("c1", "苏年周四主持灯塔评审。" + "丙" * 2400, ago=80)
        q = "苏年星期五主持的灯塔评审在哪里？"
        head = self.engine.store.read().head
        packet = self.ask(q, a, b, c, mode="lookup")
        self.assertEqual([h["id"] for h in packet["hits"]], [a])
        self.assertEqual(packet["hits"][0]["via"], ["lookup"])
        self.assertEqual(packet["use"], "reference_only")
        self.assertEqual(self.ask(q, b, c, mode="lookup")["status"], "empty")
        self.assertEqual(
            self.ask("换个话题，" + q, a, b, c, mode="lookup")["status"], "quiet"
        )
        self.assertEqual(self.engine.store.read().head, head)
        self.lab.table.update(revision=2, withdrawn={"public": ["a1"]})
        self.lab.publish()
        with self.assertRaises(Rejected):
            self.ask(q, a, b, c, mode="lookup")

    def test_compound_lookup_keeps_original_after_calculation(self):
        """功能名：复核受管查证里的计算用语。
        适用条件：先有符合人物、日期和项目的原话，随后只谈计算。
        子功能：只交付匹配的原件，保持引用用途，撤权后拒绝旧引用。
        不适用条件：不核准记忆，也不授予读取邻轮的权限。
        """
        q = "周五苏年主持的灯塔评审在哪里？"
        a = self.add("a1", "周五苏年主持灯塔评审，在南厅。", ago=90)
        b = self.add("b1", "算了两遍，还是这个结果。", ago=80)
        head = self.engine.store.read().head
        packet = self.ask(q, a, b, mode="lookup")
        self.assertEqual(packet["status"], "candidates")
        self.assertEqual([h["id"] for h in packet["hits"]], [a])
        self.assertEqual(packet["use"], "reference_only")
        self.assertEqual(self.engine.store.read().head, head)
        self.lab.table.update(revision=2, withdrawn={"public": ["a1"]})
        self.lab.publish()
        with self.assertRaises(Rejected):
            self.ask(q, a, b, mode="lookup")

    def test_compound_does_not_drop_adjacent_correction_or_oversized_original(self):
        """功能名：交付缺口。适用条件：更正仅出现于后续原话。子功能：孤立旧说法或原件太大时暂缓。不适用条件：不自动裁决改期。"""
        q = "周五苏年主持的灯塔评审在哪里？"
        a = self.add("a1", "周五苏年主持灯塔评审。", ago=90)
        b = self.add("b1", "改到周四了。", ago=80)
        big = self.add("c1", "周五苏年主持灯塔评审，需要准备".ljust(3200, "甲"))
        for refs in [(a, b), (big,)]:
            result = self.ask(q, *refs, mode="lookup")
            self.assertEqual(result["status"], "incomplete")
            self.assertFalse(result["hits"])

    def test_compound_topic_disambiguation_keeps_the_complete_proof(self):
        """功能名：同题名知识查证。适用条件：明确查证同事项。子功能：按附加条件选取唯一条目，保留原始依据。不适用条件：不凭同名解除争议。"""
        source = self.add("proof", "评审签字单。")
        for k, day in [("old", "周一"), ("new", "周三")]:
            item = self.add(
                k,
                day + "由何宁主持，地点为西楼。",
                part="library",
                kind="claim",
                title="海棠评审",
                role="review",
                paths=(("proof",),),
            )
        q = "何宁星期三主持的海棠评审在哪里？"
        result = self.ask(q, mode="lookup")
        self.assertEqual(result["checks"], [dict(claim=item, paths=[[source]])])
        self.assertEqual({h["id"] for h in result["hits"]}, {item, source})
        self.assertEqual(self.ask(q)["status"], "ambiguous")
        self.lab.table.update(revision=2, withdrawn={"public": ["proof"]})
        self.lab.publish()
        self.assertFalse(self.ask(q, mode="lookup")["hits"])

    def test_lookup_accepts_full_existing_window(self):
        refs = [self.add(f"m{i}", f"银杏车票编号 {i}。") for i in range(28)]
        result = self.ask("银杏车票编号有哪些？", *refs, mode="lookup")
        self.assertEqual(result["status"], "candidates")
        self.assertGreater(len(result["hits"]), 24)
        self.assertLessEqual(sum(len(h["content"]) for h in result["hits"]), 3200)

    def test_revocation_during_delivery(self):
        k = self.add("rain", "下雨我习惯带伞。")
        from lingshu.plugins import context_review

        original = context_review.review

        def revoke(*args):
            result = original(*args)
            self.lab.advance()
            return result

        with (
            patch.object(context_review, "review", revoke),
            self.assertRaises(Rejected),
        ):
            self.ask("降水", k)
