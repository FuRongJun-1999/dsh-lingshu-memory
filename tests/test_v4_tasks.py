"""不允许只改复选框、漏掉阶段或把标题当证据。"""
import unittest
from scripts.v4_tasks import IDS, check_tree


class TaskTreeTests(unittest.TestCase):
    plan = "\n".join(f"- [ ] {key} 逐项实测" for key in IDS)

    def test_missing_or_duplicate(self):
        """功能名：核对任务编号完整。适用条件：原有完整清单。
        子功能：分别删除和重复条目并断言报错。不适用条件：不验证正文真实性。
        """
        for text in (self.plan.split("\n", 1)[1:], [self.plan, self.plan]):
            with self.assertRaises(ValueError):
                check_tree("\n".join(text), "")

    def test_evidence(self):
        """功能名：检查逐项实测字段。适用条件：计划已有已完成任务。
        子功能：拒绝缺证和缺字段，接受完整样本。不适用条件：不据此准许发布。
        """
        checked = self.plan.replace("[ ]", "[x]", 1)
        for evidence in ("", "## P0.1\n- 实测结果　待复核"):
            with self.assertRaises(ValueError):
                check_tree(checked, evidence)
        report = "## P0.1 \n" + "\n".join(
            f"- {key}　独立的合成样例" for key in ("版本环境", "复跑命令", "实测结果", "未覆盖")
        )
        self.assertTrue(check_tree(checked, report)[0].startswith("P0.2 "))
