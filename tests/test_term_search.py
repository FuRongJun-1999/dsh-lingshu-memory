"""Independent length, eligibility and score checks for the local rankers."""

from datetime import datetime, timezone
from math import log1p
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from lingshu.adapters.instance import open_instance
from lingshu.kernel.parts import Document, Match
from lingshu.persona import Persona
from lingshu.plugins.term_search import anchored, distinctive, literal, terms, word_anchored

AT = datetime(2026, 1, 1, tzinfo=timezone.utc)


class TermSearchTests(TestCase):
    def test_session_number_across_scripts(self):
        """功能名：核对同名活动在两种场次写法下的相对次序。
        适用条件：干扰项在前，场次在题名或正文中。
        子功能：要求目标严格高分，候选、标志和连续匹配保持原样。
        不适用条件：不将关联命中当作逐字匹配。
        """
        for stored, asked in (("2", "二"), ("二", "2")):
            for in_title in (False, True):
                with self.subTest(stored=stored, in_title=in_title):
                    docs = tuple(
                        Document(key, "library", text if in_title else "",
                                 "" if in_title else text, "", (), AT, None, "personal")
                        for key, text in (("other", "柳台第3场航模赛"),
                                          ("target", f"柳台第{stored}场航模赛"),
                                          ("outside", f"第{stored}场"))
                    )
                    phrase = f"柳台第{asked}场航模赛"
                    before = anchored(phrase, docs, AT)
                    hits = word_anchored(phrase, docs, AT)
                    self.assertEqual([m.id for m in hits], ["other", "target"])
                    self.assertEqual(hits[0], before[0])
                    self.assertGreater(hits[1].score, hits[0].score)
                    self.assertEqual(hits[1].candidate_only, before[1].candidate_only)
                    self.assertFalse(literal(phrase, docs, AT))

    def test_session_number_limits(self):
        """功能名：核对场次补分的边界。适用条件：原检索可见的合成条目。
        子功能：多场、否定、复合数字、缺主题、题名精确和无候选都与原分值对照。
        不适用条件：不验证自然语言中的所有否定表达。
        """
        docs = (Document("a", "library", "柳台第二场航模赛", "",
                         "", (), AT, None, "personal"),
                Document("b", "library", "柳台航模赛", "柳台第2场和第12场",
                         "", (), AT, None, "personal"),
                Document("c", "library", "柳台航模赛", "柳台不是第2场",
                         "", (), AT, None, "personal"),
                Document("d", "library", "赛事", "第2场航运",
                         "", (), AT, None, "personal"))
        for phrase in ("柳台第二场航模赛", "柳台第二场航模赛在哪", "无关话题"):
            with self.subTest(phrase=phrase):
                self.assertEqual(word_anchored(phrase, docs, AT), anchored(phrase, docs, AT))
        docs = (Document("e", "library", "航模赛", "柳台第2场航模赛",
                         "", (), AT, None, "personal"),)
        for phrase in ("柳台第二场和第十场", "柳台第十二场", "柳台不要第二场",
                       "第二场", "柳台航模赛", "柳台第2场", "柳台第三场"):
            with self.subTest(phrase=phrase):
                self.assertEqual(word_anchored(phrase, docs, AT), anchored(phrase, docs, AT))

    def test_session_ambiguous_context(self):
        """功能名：排除否定、并列、复合数和非场次词误加分。
        适用条件：候选本来同分且有相同的活动名。
        子功能：在问句和材料两侧分别替换上下文，核对整组结果。
        不适用条件：不判定自由文本的全部语义。
        """
        query = "柳台第二场航模赛"
        for template in ("柳台请不要再查第{}场航模赛", "柳台第{}场航模赛除外",
                         "柳台第{}场航模赛已取消", "柳台第{}场和四场航模赛",
                         "柳台第{}场馆航模赛", "柳台第{}场地航模赛",
                         "柳台第{}场景航模赛", "柳台第十{}场航模赛",
                         "柳台第{}场至第三场航模赛", "柳台第1{}场航模赛"):
            for in_query in (True, False):
                with self.subTest(template=template, in_query=in_query):
                    phrase = template.format("二") if in_query else query
                    text = "柳台第{}场航模赛" if in_query else template
                    docs = tuple(Document(n, "library", "", text.format(n), "", (),
                                          AT, None, "personal") for n in ("3", "2"))
                    before = anchored(phrase, docs, AT)
                    self.assertEqual(len(before), 2)
                    self.assertEqual(word_anchored(phrase, docs, AT), before)

    def test_session_conflicting_evidence(self):
        """功能名：核对另一个字段中的取消信息和并列首位的歧义。
        适用条件：场次分句本身相同，且有足以触发调整的双字。
        子功能：题名、正文交换，另加与两条记录同分的不同活动。
        不适用条件：不据排序结果判断活动是否有效。
        """
        query = "柳台第二场航模赛"
        for title in (True, False):
            with self.subTest(title=title):
                a = ("柳台第3场航模赛", "照常")
                b = ("柳台第2场航模赛", "取消")
                docs = tuple(Document(key, "library", *(row if title else row[::-1]),
                                      "", (), AT, None, "personal")
                             for key, row in (("a", a), ("b", b)))
                before = anchored(query, docs, AT)
                self.assertEqual(before[0].score, before[1].score)
                self.assertEqual(word_anchored(query, docs, AT), before)
        docs = tuple(Document(n, "library", "", f"柳台第{n}场{event}",
                              "", (), AT, None, "personal")
                     for n, event in (("2", "木工坊"), ("3", "木工坊"), ("4", "摄影展")))
        before = anchored(query, docs, AT)
        self.assertEqual(len(before), 3)
        self.assertEqual(len({m.score for m in before}), 1)
        self.assertEqual(word_anchored(query, docs, AT), before)

    def test_session_same_activity(self):
        """功能名：只在与原首位活动描述一致的场次之间调整。
        适用条件：原查询对场次使用另一写法。
        子功能：覆盖不同活动、不同地区、跨分值、分句、全角数字和双向一至九。
        不适用条件：不推断活动别名，不跨分句认定活动。
        """
        query = "柳台第二场航模赛"
        for other, target in (("柳台第3场航模赛", "柳台第2场木工坊"),
                              ("柳台第3场航模赛", "云树第2场航模赛"),
                              ("柳台第3场航模赛", "柳台第2场航模赛预选赛"),
                              ("柳台第3场木工坊", "柳台第2场摄影展"),
                              ("柳台，松山第3场", "柳台，松山第2场")):
            docs = tuple(Document(key, "library", "", text, "", (), AT, None, "personal")
                         for key, text in (("a", other), ("b", target)))
            before = anchored(query, docs, AT)
            self.assertEqual(len(before), 2)
            self.assertEqual(word_anchored(query, docs, AT), before)
        docs = tuple(Document(key, "library", "", text, "", (), AT, None, "personal")
                     for key, text in (("a", "柳台第3场航模赛"),
                                       ("b", "柳台第2场航模赛，在广场集合")))
        before = anchored(query, docs, AT)
        self.assertLess(before[1].score, before[0].score)
        after = word_anchored(query, docs, AT)
        self.assertGreater(after[1].score, before[0].score)
        self.assertLessEqual(after[1].score, before[1].score + 1)
        # 已经领先或落后超过一分时，两条原分值都应保留。
        phrase = "柳台第二场青少年航模邀请赛"
        for leading in (True, False):
            with self.subTest(leading=leading):
                other = "柳台第3场青少年航模邀请赛" + ("，在广场集合" if leading else "")
                target = "柳台第2场青少年航模邀请赛" + ("" if leading else "，" + "景色宜人" * 18)
                docs = tuple(Document(key, "library", "", text, "", (), AT, None, "personal")
                             for key, text in (("a", other), ("b", target)))
                before = anchored(phrase, docs, AT)
                if leading:
                    self.assertGreater(before[1].score, before[0].score)
                else:
                    self.assertLess(before[1].score + 1, before[0].score)
                self.assertEqual(word_anchored(phrase, docs, AT), before)
        for n, han in enumerate("一二三四五六七八九", 1):
            other = "3" if n != 3 else "2"
            for asked, stored in ((han, str(n)), (str(n), han), (han, chr(0xff10 + n))):
                with self.subTest(asked=asked, stored=stored):
                    docs = tuple(Document(key, "library", "", f"柳台第{num}场航模赛，{key}",
                                          "", (), AT, None, "personal")
                                 for key, num in (("a", other), ("b", stored)))
                    phrase = f"柳台第{asked}场航模赛在哪个广场"
                    for order in (docs, docs[::-1]):
                        before = anchored(phrase, order, AT)
                        self.assertEqual(before[0].score, before[1].score)
                        hits = {m.id: m for m in word_anchored(phrase, order, AT)}
                        self.assertEqual(hits["a"].score, before[0].score)
                        self.assertGreater(hits["b"].score, before[0].score)

    def test_session_context_fields(self):
        """功能名：核对场次补分时事项、标签、对象的一致性。
        适用条件：题名与正文的场次分句相同，原首位为同一活动的其他场次。
        子功能：标签含已取消及事项、标签、对象任一不一致时保留原分，三字段一致时照常补分。
        不适用条件：不据标签或对象推断活动别名。
        """
        query = "柳台第二场航模赛"

        def docs(leader, target):
            return tuple(
                Document(key, "library", "", body, event, tags, AT, None, "personal", subject)
                for key, body, event, tags, subject in (
                    ("leader", "柳台第3场航模赛", *leader),
                    ("target", "柳台第2场航模赛", *target),
                )
            )

        for name, leader, target in (
            ("tags已取消", ("", (), None), ("", ("已取消",), None)),
            ("event不一致", ("航模赛", (), None), ("木工坊", (), None)),
            ("tags不一致", ("", ("户外",), None), ("", ("室内",), None)),
            ("subject不一致", ("", (), "甲组"), ("", (), "乙组")),
        ):
            with self.subTest(name=name):
                pair = docs(leader, target)
                before = anchored(query, pair, AT)
                self.assertEqual(len(before), 2)
                self.assertEqual(word_anchored(query, pair, AT), before)
        same = ("航模赛", ("户外",), "甲组")
        pair = docs(same, same)
        before = anchored(query, pair, AT)
        after = word_anchored(query, pair, AT)
        self.assertEqual(after[0], before[0])
        self.assertGreater(after[1].score, after[0].score)
        # 标注日期是原件出处，和活动标签分开核对。
        a, b = "资料标注日期 2026-07-04", "资料标注日期 2026-07-06"
        for lead, target, boost in (
            ((a,), (b,), True),
            ((), (b,), True),
            (("户外", a), (b, "户外"), True),
            (("户外", a), (b, "室内"), False),
            ((a,), (b, "已取消"), False),
            ((), ("资料标注日期 2026-02-30",), False),
        ):
            with self.subTest(lead=lead, target=target):
                pair = docs(("航模赛", lead, "甲组"), ("航模赛", target, "甲组"))
                before = anchored(query, pair, AT)
                after = word_anchored(query, pair, AT)
                if boost:
                    self.assertEqual(after[0], before[0])
                    self.assertGreater(after[1].score, after[0].score)
                else:
                    self.assertEqual(after, before)

    def test_session_exclusions_and_conflicts(self):
        """功能名：核对排除、撤销和题名冲突时的原分与交付顺序。
        适用条件：同一事项中每次只存两条合成原件，互换写入顺序。
        子功能：比对全体分值和候选标志，实际取一条或三条核对相关标记与原文。
        不适用条件：首位仅为原排序对照，不把其他场次当作正确答案。
        """
        query = "柳台第二场航模赛"
        first = ("航模赛", "柳台第3场航模赛")
        second = ("航模赛", "柳台第2场航模赛，入口在西侧")
        for phrase, a, b in (
            (query + "以外的场次", first, second),
            ("别查" + query + "，我只想看其他场次", first, second),
            (query, first, ("航模赛", "柳台第2场航模赛，已撤销")),
            (query, first, ("航模赛", "柳台第2场航模赛，已取消")),
            ("柳台第二场篮球",
             ("校园篮球赛", "柳台第3场，北门见。需按顺序签到后入场，凭证自带，未成年人有家长陪同。"),
             ("校园排球赛", "柳台第2场，南门见。")),
            ("柳台第二场女单", ("女子单打", "柳台第3场，北门见。"),
             ("男子单打", "柳台第2场，南门见。")),
        ):
            for order in ((a, b), (b, a)):
                docs = tuple(Document(str(i), "library", *row, "", (), AT, None, "personal")
                             for i, row in enumerate(order))
                with self.subTest(phrase=phrase, order=order):
                    before = anchored(phrase, docs, AT)
                    self.assertEqual(len(before), 2)
                    self.assertEqual(word_anchored(phrase, docs, AT), before)
                with TemporaryDirectory() as tmp:
                    p = Persona(open_instance(Path(tmp) / "instance", create=True))
                    chat = p.agent("identity", dict(task="虚构赛事"))["conversation"]
                    for title, body in order:
                        p.agent("remember", dict(conversation=chat, part="library", area="common",
                                                 title=title, content=body))
                        entry, = p.dashboard()["pending"]
                        self.assertEqual(p.batch([entry], True)[0]["status"], "saved")
                    for limit in (1, 3):
                        with self.subTest(phrase=phrase, order=order, limit=limit):
                            result = p.agent("recall", dict(conversation=chat, query=phrase,
                                                            cross=True, limit=limit))
                            self.assertEqual(
                                [(r["title"], r["content"], r["match"]) for r in result["items"]],
                                [(*a, "related"), (*b, "related")][:limit],
                            )

    def test_session_partial_topic(self):
        """功能名：防止两条原件彼此相似却只满足查询的部分约束。
        适用条件：同场次分句，地点、活动、组别或题名的一侧不符。
        子功能：核对两种顺序下的整组分值和标志。
        不适用条件：不猜测简称与原名的对应关系。
        """
        for phrase, text, titles in (
            ("柳台第二场航模赛", "柳台第{}场木工坊", ("木工坊", "木工坊")),
            ("柳台第二场航模赛", "云树第{}场航模赛", ("航模赛", "航模赛")),
            ("柳台第二场", "柳台第{}场航模赛", ("航模赛", "航模赛")),
            ("第二场航模赛", "柳台第{}场航模赛", ("航模赛", "航模赛")),
            ("柳台第二场航模赛", "柳台第{}场航模赛", ("女子组", "男子组")),
            ("西柳台第二场航模赛", "柳台第{}场航模赛", ("航模赛", "航模赛")),
            ("柳台第二场航模赛女子组", "柳台第{}场航模赛", ("航模赛", "航模赛")),
            ("柳台第二场航模赛", "柳台第{}场航模赛", ("女子 A1234", "女子 B5678")),
            ("柳台第二场航模赛 A1234", "柳台第{}场航模赛", ("女子 A1234", "女子 A5678")),
            ("柳台第二场航模赛", "柳台第{}场航模赛，已经失效", ("航模赛", "航模赛")),
        ):
            docs = tuple(Document(n, "library", title, text.format(n), "", (), AT, None, "personal")
                         for title, n in zip(titles, ("3", "2")))
            for order in (docs, docs[::-1]):
                with self.subTest(phrase=phrase, order=order):
                    before = anchored(phrase, order, AT)
                    self.assertEqual(len(before), 2)
                    self.assertEqual(word_anchored(phrase, order, AT), before)

    def test_session_reordered_request(self):
        """功能名：核对明确活动在场次前的问法。适用条件：题名附独立的同前缀长编号。
        子功能：题名保留原文，问句要求同一地区与完整活动名。
        不适用条件：不等同不同编号的原件，不处理直接指定编号的查询。
        """
        docs = tuple(Document(n, "library", title, f"柳台第{n}场航模赛", "", (), AT, None, "personal")
                     for n, title in (("3", "航模赛 A1234"), ("2", "航模赛 A5678")))
        for phrase in ("我要参加柳台的航模赛，第二场到哪儿集合？", "请查柳台航模赛第二场"):
            with self.subTest(phrase=phrase):
                before = anchored(phrase, docs, AT)
                self.assertEqual(before[0].score, before[1].score)
                hits = word_anchored(phrase, docs, AT)
                self.assertGreater(hits[1].score, hits[0].score)

    def test_terms(self):
        """功能名：核对分字与相邻双字。
        适用条件：输入含全角字母、大小写折叠、标点和重复字。
        子功能：检查首现顺序、重叠计数与分隔后的重新起算。
        不适用条件：不按语义或拼音扩展词项。
        """
        counts = terms("Ｃａß，重 重重重。猫")
        self.assertEqual(
            list(counts), ["c", "a", "ca", "s", "as", "ss", "重", "重重", "猫"]
        )
        self.assertEqual(list(counts.values()), [1, 1, 1, 2, 1, 1, 4, 2, 1])

    def test_related(self):
        """功能名：核对关联候选的完整长度与分值。
        适用条件：有正文、标题、事项、标签和对象，另有只含单字的干扰项。
        子功能：独立计算名称双倍权重、非查询词长度、平均长度和各项加分。
        不适用条件：双字不能跨标点拼接，也不能由不同名称字段拼成。
        """
        docs = (
            Document(
                "a",
                "message",
                "甲",
                "甲乙甲乙 x",
                "乙",
                ("甲乙",),
                AT,
                None,
                "personal",
                "甲乙",
            ),
            Document("b", "message", "", "甲乙", "", (), AT, None, "personal"),
            Document("c", "message", "甲乙", "", "", (), AT, None, "personal"),
            Document("d", "message", "甲", "甲、乙", "乙", (), AT, None, "personal"),
        )
        # Only a, b, c qualify. Weighted lengths are 24, 3 and 6.
        common = log1p(0.5 / 3.5)
        expected = []
        for key, size, single, pair, bonus in (("a", 24, 8, 6, 8), ("b", 3, 1, 1, 4)):
            norm = 1.2 * (0.4 + 0.6 * size / 11)
            one = 0.2 * common * 2.2 * single / (single + norm)
            two = common * 2.2 * pair / (pair + norm)
            expected.append(Match(key, one + one + two + bonus))
        expected.append(Match("c", 1000000))
        self.assertEqual(anchored("甲乙", docs, AT), tuple(expected))

    def test_broad(self):
        """功能名：核对宽泛检索分母与短词回退。
        适用条件：一份正文命中单字，另一份不含查询词。
        子功能：宽泛评分仍计未命中文档的长度，关联单字依旧按连续匹配。
        不适用条件：空白与标点没有可用词频，应沿用字面匹配。
        """
        docs = (
            Document("a", "message", "", "A", "", (), AT, None, "personal"),
            Document("b", "message", "", "bbbbb!", "", (), AT, None, "personal"),
        )
        weight = 0.2 * log1p(1.5 / 1.5)
        score = weight * 2.2 / (1 + 1.2 * (0.4 + 0.6 / 5)) + 4
        self.assertEqual(distinctive("Ａ", docs, AT), (Match("a", score),))
        self.assertEqual(anchored("Ａ", docs, AT), (Match("a", 4),))
        self.assertEqual(distinctive("!", docs, AT), (Match("b", 4),))
        self.assertEqual(anchored(" ", docs, AT), (Match("a", 1), Match("b", 1)))
