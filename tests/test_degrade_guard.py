import unittest

from framework import degrade_guard as guard


class DegradeGuardTests(unittest.TestCase):
    def test_repetition_uses_bigram_and_lcs_signals(self):
        text = "我把结论改写一下，因为给定材料明确了这个条件。"
        report = guard.check_chain([text, text, text])
        self.assertEqual(report["verdict"], "degraded")
        self.assertTrue(any("Jaccard" in item for item in report["failures"]))
        common = "某个关键条件决定后续所有判定口径且必须按原始证据核验"
        left = "甲开头" + common + "甲尾部完全不同的具体条件与数据描述"
        right = "乙开头" + common + "乙尾部换成新的上下文、范围和处理方式"
        report = guard.check_chain([left, right])
        self.assertTrue(any("最长公共子串" in item for item in report["failures"]))
        self.assertEqual(guard.check_chain(["短。", "另一个完全不同句子。"])["verdict"], "ok")

    def test_short_line_run_is_advisory_signal(self):
        sample = "做。\n给。\n执行。\n正文内容到此结束。"
        self.assertEqual(guard.nag_runs(sample), 3)
        report = guard.check_chain([sample, "换一个长回复，包含新的工作说明和结果。"])
        self.assertTrue(any("仅伴随信号" in x for x in report["warnings"]))
        self.assertFalse(any("催稿" in x or "短句连排" in x for x in report["failures"]))

    def test_insufficient_turns_do_not_pass(self):
        self.assertEqual(guard.check_chain(["只有一轮"])["verdict"], "insufficient")

    def test_reason_presence_and_opening_diversity(self):
        text = "我把它理解成开放而不是发布，因为材料如此。"
        report = guard.check_chain([text] * 4, requirement="reason")
        self.assertEqual(report["verdict"], "degraded")
        self.assertTrue(any("唯一率" in item for item in report["failures"]))
        no_reason = guard.check_chain(["只是描述事实。", "仍然只是描述事实。"], requirement="reason")
        self.assertTrue(any("存在率" in item for item in no_reason["failures"]))

    def test_source_fixation_observes_changing_pool_condition(self):
        repeated = [("item-1", "稳定输出 A") for _ in range(4)]
        self.assertTrue(guard.source_fixation(repeated)["degraded"])
        self.assertFalse(guard.source_fixation(repeated, pool_varies=False)["degraded"])
        changing = [("item-1", "输出 alpha"), ("item-1", "输出 beta"), ("item-1", "输出 gamma")]
        self.assertFalse(guard.source_fixation(changing)["degraded"])

    def test_threshold_mutation_changes_classification(self):
        text = "同一段理由因为资料如此。"
        old = guard.CROSS_TURN_JACCARD
        try:
            guard.CROSS_TURN_JACCARD = 1.01
            self.assertEqual(guard.check_chain([text, text])["verdict"], "ok")
        finally:
            guard.CROSS_TURN_JACCARD = old
        self.assertEqual(guard.check_chain([text, text])["verdict"], "degraded")

    def test_result_only_reports_caller_visible_shape_fields(self):
        report = guard.check_chain(["新输出。", "另一个输出。"])
        self.assertEqual(report["verdict"], "ok")
        self.assertEqual(set(report), {"verdict", "n_turns", "failures", "warnings", "metrics"})


if __name__ == "__main__":
    unittest.main()
