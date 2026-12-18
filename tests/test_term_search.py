"""Independent length, eligibility and score checks for the local rankers."""

from datetime import datetime, timezone
from math import log1p
from unittest import TestCase

from lingshu.kernel.parts import Document, Match
from lingshu.plugins.term_search import anchored, distinctive, terms

AT = datetime(2026, 1, 1, tzinfo=timezone.utc)


class TermSearchTests(TestCase):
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
