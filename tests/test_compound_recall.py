"""用合成原件独立指定期望命中，检查扫描、索引和受管查证。"""

import unittest
from datetime import timedelta
from itertools import product

import test_context_review as context
from lingshu.dsh_mcp import ManagedChannel
from lingshu.kernel import Change, Note
from lingshu.plugins.catalog_records import Filing, file_change
from lingshu.plugins.cue_index import CueIndex
from lingshu.plugins.recall_cues import CueQuery


class CompoundRecall(unittest.TestCase):
    def _compare(self, rows, cases, *, budget=160000):
        """功能名：逐题比对原件编号。
        适用条件：题目自带期望编号，按原件顺序排列。
        子功能：分别对全表及倒排候选计分，两路各自核对期望。
        不适用条件：不能仅以两路相同断定正确。
        """
        index = CueIndex(((i, *row) for i, row in enumerate(rows)), budget=budget)
        for phrase, expected in cases:
            with self.subTest(phrase=phrase, budget=budget):
                q = CueQuery(phrase)
                self.assertIsNotNone(q.compound)
                self.assertEqual(
                    [i for i, r in enumerate(rows) if q.score(*r)], expected
                )
                self.assertEqual(
                    [i for i in index.candidates(q) if q.score(*rows[i])], expected
                )

    def _managed(self, rows, cases):
        """功能名：核对受管索引与事项查证的完整命中集合。
        适用条件：同一合成事项下至多二十条不同原话，事先固定授权和时钟。
        子功能：原文和用途一起入账，取回可见引用，检查分页、显式查证与只读性。
        不适用条件：不读取宿主资料，不把候选命中当作回答得分。
        """
        lab = context.ContextReview()
        lab.setUp()
        self.addCleanup(lab.doCleanups)
        lab.reader = ManagedChannel(
            lab.home, "A", "U", "one", review_scope="public", indexed=True
        )
        changes = []
        for i, (body, filing) in enumerate(rows):
            at = lab.now - timedelta(seconds=3500 - i)
            note = Note(
                f"id{i}", "diary", "message", "记录", body, lab.matter, at, "author"
            )
            changes.append(Change("add", note=note))
            if filing:
                changes.append(file_change(lab.engine.scope, f"cue{i}", note, filing))
        store = lab.engine.store
        lab.engine.submit(
            tuple(changes),
            token="compound-seed",
            known=lab.now,
            expected=store.read().head,
        )
        head = store.read().head
        refs = []
        for body, _ in rows:
            found = lab.reader.call("memory_read", {"query": body})
            refs.append(next(h["id"] for h in found["hits"] if h["content"] == body))
        self.assertEqual(len(set(refs)), len(rows))
        for phrase, expected in cases:
            with self.subTest(phrase=phrase):
                page = lab.reader.call("memory_read", {"query": phrase})
                seen = []
                while True:
                    seen.extend(refs.index(h["id"]) for h in page["hits"])
                    if not page["truncated"]:
                        break
                    self.assertTrue(page["hits"])
                    self.assertLess(len(seen), len(rows))
                    page = lab.reader.call("memory_next", {"cursor": page["cursor"]})
                self.assertCountEqual(seen, expected)
                reply = lab.ask(phrase, *refs, mode="lookup")
                self.assertEqual(reply["status"], "candidates" if expected else "empty")
                self.assertCountEqual(
                    [refs.index(h["id"]) for h in reply["hits"]], expected
                )
        self.assertEqual(head, store.read().head)

    def test_same_suffix_and_denials(self):
        """功能名：分清短名、长名和否定。
        适用条件：同一次验收同时存在几份容易混淆的原话。
        子功能：检查两个姓名方向、三种否定、肯定原话和含“本人”的写法，重复读取。
        不适用条件：不根据身份标签、别名或排位替换执行人。
        """
        rows = [
            ("星期三由陈小林负责松林项目验收。", Filing(identity="小林")),
            ("周三松林验收没有由周岚负责。", None),
            ("周三松林验收没由周岚负责。", None),
            ("周三松林验收未曾由周岚负责。", None),
            ("周三松林验收由周岚负责。", None),
            ("小林礼拜三负责松林验收。", None),
            ("周三由小林本人负责松林验收。", None),
        ]
        cases = [
            ("周三由小林负责的松林验收在哪里？", [5, 6]),
            ("周三由周岚负责的松林验收在哪里？", [4]),
            ("周三由陈小林负责的松林验收在哪里？", [0]),
            ("周三由小林负责的松林项目验收在哪里？", []),
        ]
        for cap in (0, 70, 160000):
            self._compare(rows, cases, budget=cap)
        self._managed(rows, cases * 2)

    def test_actions_and_local_scope(self):
        """功能名：验证执行人和否定范围。
        适用条件：单分句任务，星期在姓名之前或之后。
        子功能：六种动作分别交换姓名、引导词、空白及否定，保留其他分句的肯定说法。
        不适用条件：不推断指代、多重否定或多人的分工。
        """
        for action in ("负责", "提交", "审核", "主持", "承办", "办理"):
            q = CueQuery(f"请问周三由小林{action}的松林验收在哪里？")
            for lead in ("由", "是", "让", "", "：", "由 "):
                for name in ("陈小林", "小林燕", "王小林燕", "小林同事"):
                    self.assertEqual(
                        q.score(f"周三{lead}{name}{action}松林验收", None), 0
                    )
                self.assertGreater(q.score(f"周三{lead}小林 {action}松林验收", None), 0)
            for lead in (
                "不是由",
                "并非由",
                "不由",
                "没由",
                "没有 由",
                "未曾由",
                "没让",
                "尚未交由",
                "不是 是由",
            ):
                body = f"松林验收{lead} 小林星期三{action}"
                self.assertEqual(q.score(body, None), 0, body)
            self.assertGreater(
                q.score(f"没有改期，周三由小林{action}松林验收", None), 0
            )
            self.assertEqual(
                q.score(f"周三由小林{action}松林验收又由小陈{action}", None), 0
            )

    def test_purpose_denials_and_filing(self):
        """功能名：区分明确用途、否定和编目补充。
        适用条件：同一事项有冲突编目、改述和独立的肯定原话。
        子功能：分别用全表、倒排、受管索引和事项查证核对可交付原件。
        不适用条件：不据此确认已完成报销，不判断转述和双重否定。
        """
        filed = Filing(purposes=("报销",))
        rows = [
            ("松林收据用于报销。", None),
            ("松林收据没有用于报销。", None),
            ("松林收据没用来报销。", None),
            ("松林收据未曾用于报销。", None),
            ("松林收据不再用来报销。", filed),
            ("松林收据，编号未变。", filed),
            ("松林收据没有被用于报销。", filed),
            ("松林收据存放在东楼。没有用于报销。", filed),
            ("松林收据不能用于报销。", filed),
            ("松林收据未用于存档。", filed),
            ("松林收据用于报销，青桥收据并非用于报销。", filed),
            ("青桥收据不用于报销。松林收据用来报销。", None),
            ("松林收据并未 用于 报销。", None),
            ("松林收据没有遗失，仍可用来报销。", None),
            ("松林收据，没有更换。", Filing(aliases=("报销",))),
        ]
        cases = [
            ("松林用于报销的收据在哪里？", [0, 5, 9, 10, 11]),
            ("请查用来报销的青桥收据", []),
            ("请问松林用于存档的收据在哪儿？", []),
        ]
        for limit in (1, 160000):
            self._compare(rows, cases, budget=limit)
        self._managed(rows, cases)

    def test_local_negation_for_purposes_and_assignees(self):
        """功能名：只核对用途或执行人附近的否定。
        适用条件：明确的否定紧邻用途、被动标记或派工词。
        子功能：检查不同说法、空格、动作及不相关的相邻分句。
        不适用条件：不解析跨句指代，不猜测未提及的条件。
        """
        q = CueQuery("青桥用于报销的凭证在哪里？")
        for link in ("用于", "用来"):
            for denied in (
                "没",
                "没有",
                "未曾",
                "不能",
                "不得",
                "未被",
                "不再被",
                "不必",
                "不可",
                "不许",
                "不准",
                "没必要",
                "没有必要",
                "无必要",
                "禁止",
                "严禁",
                "拒绝",
            ):
                body = f"青桥凭证{denied} {link} 报销。"
                self.assertEqual(q.score(body, None), 0, body)
            self.assertGreater(q.score(f"没有缺项，青桥凭证{link} 报销。", None), 0)
        actor = CueQuery("周三由周岚负责的松林验收在哪里？")
        for denied in (
            "没能",
            "未能",
            "没有安排",
            "不得",
            "不用",
            "不必",
            "不可",
            "不许",
            "不准",
            "没必要",
            "没有必要",
            "无必要",
            "禁止",
            "严禁",
        ):
            body = f"周三松林验收{denied}由周岚负责。"
            self.assertEqual(actor.score(body, None), 0, body)
        self.assertEqual(actor.score("周三松林验收拒绝让周岚负责。", None), 0)
        self.assertGreater(actor.score("没有延期，周三松林验收由周岚负责。", None), 0)
        # 明确否认用途后，编目身份/别名不能替异对象的肯定分句补齐实词。
        pine = CueQuery("松林用于报销的收据在哪里？")
        for filing in (
            Filing(purposes=("报销",), identity="松林收据"),
            Filing(purposes=("报销",), aliases=("松林收据",)),
        ):
            self.assertEqual(
                pine.score("青桥凭证用于报销。松林收据不用于报销。", filing), 0
            )
            self.assertEqual(
                pine.score("松林收据不用于报销。青桥凭证用于报销。", filing), 0
            )

    def test_direct_instructions_and_qualified_purpose(self):
        """功能名：区分禁止使用、拒绝派工和独立的肯定说法。
        适用条件：已授权原件带用途编目或直接写明用途。
        子功能：核对短修饰语、明确指令、同形词尾与原有双重否定边界。
        不适用条件：命中不证明已经执行。
        """
        filing = Filing(purposes=("备份",), aliases=("白帆清单",))
        purpose = CueQuery("白帆用于备份的清单在哪里？")
        actor = CueQuery("周三由张三负责的松林验收在哪里？")
        for denial in (
            "不要",
            "别",
            "勿",
            "切勿",
            "不应该",
            "不想",
            "不打算",
            "不愿",
            "不愿意",
            "不可能",
            "拒绝",
        ):
            with self.subTest(denial=denial):
                body = f"白帆清单{denial}用于备份。清单在柜里。"
                self.assertFalse(purpose.score(body, filing))
                self.assertFalse(actor.score(f"周三松林验收{denial}让张三负责", None))
        rows = [
            ("白帆清单不要用于备份。清单在柜里。", filing),
            ("白帆清单不用于日常备份。青桥凭证用于备份。", filing),
            ("白帆清单不要用来定期的备份。", filing),
            ("白帆清单不用于日常核对。", filing),
            ("白帆清单专门用于备份。", None),
            ("白帆清单特别用于备份。", None),
            ("白帆清单不禁止用于备份。", filing),
            ("周三松林验收别让张三负责。", None),
            ("周三松林验收由张三负责。", None),
        ]
        cases = [
            ("白帆用于备份的清单在哪里？", [3, 4, 5, 6]),
            ("周三由张三负责的松林验收在哪里？", [8]),
        ]
        for budget in (1, 160000):
            self._compare(rows, cases, budget=budget)
        self._managed(rows, cases)

    def test_denied_purpose_requires_its_own_object(self):
        """功能名：按原件复核被否定的用途。适用条件：同一记录涉及两种对象。
        子功能：核对编目补词、独立的肯定原话、同一主体的否定派工及受管查证结果。
        不适用条件：不裁决多条相反原话中哪一条可信。
        """
        alias = Filing(purposes=("报销",), aliases=("松林收据",))
        named = Filing(purposes=("报销",), identity="松林收据")
        rows = [
            ("青桥凭证用于报销。松林收据禁止用于报销。", alias),
            ("松林收据不用于报销。青桥凭证用于报销。", named),
            ("青桥凭证不用于报销。松林收据用于报销。", alias),
            ("松林收据不允许用来报销。", named),
            ("松林收据不可以用于报销。", None),
            ("松林收据不需要用于报销。", alias),
            ("松林收据不能再用于报销。", None),
            ("松林收据不用于归档。", named),
            ("周三松林验收不允许由周岚负责。", None),
            ("周三松林验收由周岚负责。", None),
        ]
        cases = [
            ("松林用于报销的收据在哪里？", [2, 7]),
            ("周三由周岚负责的松林验收在哪里？", [9]),
        ]
        for limit in (1, 160000):
            self._compare(rows, cases, budget=limit)
        self._managed(rows, cases)

    def test_development_55(self):
        """功能名：复演五十五道开发题。
        适用条件：固定二十条合成原件，四十九题应命中，六题应查空。
        子功能：按题面指定人物、星期、项目、编号及用途，复核索引和受管查证。
        不适用条件：题型参与过调试，不代表未见数据表现。
        """
        rows, cases = [], []
        sites = ("青桥", "河湾")
        for who, day, site in product(("小林", "小陈"), ("周三", "周四"), sites):
            i = len(rows)
            rows.append(
                (f"{day}由{who}负责{site}项目的验收会议，地点是东楼{i}。", None)
            )
            cases.extend(
                [
                    (f"{who}{day}负责的{site}验收在哪里？", [i]),
                    (f"请问{site}的验收会议{day}是{who}负责的吗？", [i]),
                    (f"帮我查一下{day}{who}负责的{site}验收", [i]),
                    (f"星期{day[-1]}{who}负责的{site}验收在哪儿？", [i]),
                ]
            )
        for code, why, site in product(
            ("GT-12", "GT-123"), ("差旅报销", "预算审核"), sites
        ):
            i = len(rows)
            rows.append(
                (
                    f"{site}项目的凭证编号 {code}，存放在柜子{i}。",
                    Filing(purposes=(why,)),
                )
            )
            cases.extend(
                [
                    (f"请问{site}用于{why}的凭证{code}在哪里？", [i]),
                    (f"帮我查一下用于{why}的{site}凭证 {code}", [i]),
                ]
            )
        rows.extend(
            [
                ("小林负责活动开幕。周三由小杨负责青桥验收。", None),
                ("周三小林参加青桥验收，小陈负责签到。", None),
                ("小林周三不负责青桥验收。", None),
                ("小林负责青桥验收。周四参加培训。", None),
            ]
        )
        cases.extend(
            [
                ("小林周五负责的青桥验收在哪里", []),
                ("周三小杨负责的青桥验收在哪里", [16]),
                ("小林周三负责的青桥结算在哪里", []),
                ("青桥用于预算审核的凭证GT-1在哪", []),
                ("小林下周三负责的青桥验收在哪里", []),
                ("青桥用于保险理赔的凭证GT-12在哪里", []),
                ("周三小何负责的青桥验收在哪里", []),
            ]
        )
        self.assertEqual((len(cases), sum(not ids for _, ids in cases)), (55, 6))
        self._compare(rows, cases)
        self._managed(rows, cases)

    def test_templates_777(self):
        """功能名：复演七百七十七组模板。
        适用条件：三人、四个星期值、五种动作、三个主题和四十五份编号凭证。
        子功能：按生成位置指定期望编号，覆盖重排、不同周次、子主题和全角前缀。
        不适用条件：同一模板的变化不能当作独立用户样本。
        """
        rows, cases, irrigation = [], [], {}
        people = ("陈岚", "吴舟", "方琪")
        verbs = ("提交", "审核", "主持", "承办", "办理")
        sites = ("河港建设", "晨星散文", "小麦灌溉")
        for who, day, verb, site in product(people, "一二五六", verbs, sites):
            i = len(rows)
            rows.append((f"礼拜{day}由{who}{verb}的{site}方案归档在三楼。", None))
            if verb == "提交" and site == "小麦灌溉":
                irrigation[who, day] = i
            cases.extend(
                [
                    (f"请问{who}星期{day}{verb}的{site}方案去哪找？", [i]),
                    (f"帮我找一下{site}方案周{day}由{who}{verb}的", [i]),
                    (f"请问{who}周{day}{verb}的{site}方案在哪里？", [i]),
                    (f"请问{who}下周{day}{verb}的{site}方案在哪里？", []),
                ]
            )
        for (who, day), i in irrigation.items():
            cases.append((f"帮我查一下{who}周{day}提交的灌溉方案", [i]))
        for n in range(100, 145):
            i = len(rows)
            rows.append((f"合作合同的凭证为 HG-{n} 。", Filing(purposes=("海外科研",))))
            cases.append((f"帮我查一下用于海外科研的合作合同凭证ＨＧ-{n}。", [i]))
        self.assertEqual((len(rows), len(cases)), (225, 777))
        self._compare(rows, cases)
