"""Independent length, eligibility and score checks for the local rankers."""

from datetime import datetime, timezone
from math import log1p
from unittest import TestCase

from lingshu.kernel.parts import Document, Match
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
                    before = anchored(phrase, docs, AT)
                    self.assertEqual(before[0].score, before[1].score)
                    hits = word_anchored(phrase, docs, AT)
                    self.assertEqual(hits[0], before[0])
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
