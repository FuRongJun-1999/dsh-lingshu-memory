"""不允许只改复选框、漏掉阶段或把标题当证据。"""
import unittest
from unittest.mock import patch
from scripts.v4_tasks import IDS, RELEASE, SCENARIOS, PERSONA, check_persona, check_release, check_tree


class GroupTests(unittest.TestCase):
    def test_groups(self):
        """功能名：命令错位不能跳过实测。适用条件：分组验收入口。
        子功能：验证全量、点名、空分组、解压目录误作分组和不存在的目录。不适用条件：不运行外部助手。
        """
        from scripts import v11_client

        calls = []

        def run(*args):
            """功能名：仅记录执行顺序。适用条件：伪造命令行。
            子功能：用两个简单函数代替外部测试。不适用条件：不能取代实机读数。
            """
            argv = ["run", "node", "dsh", *args]
            with patch("sys.argv", argv), patch.object(v11_client, "options", return_value="ok"):
                v11_client.run_sections(one=lambda _: calls.append(1), two=lambda _: calls.append(2))

        run()
        run("all")
        run("two")
        self.assertEqual(calls, [1, 2, 1, 2, 2])
        with self.assertRaises(SystemExit):
            v11_client.run_sections()
        for args in (("directory",), ("bad", "folder"), ("all", "missing-bundle-qa")):
            with self.assertRaises(SystemExit):
                run(*args)
        self.assertEqual(calls, [1, 2, 1, 2, 2])


class PersonaTreeTests(unittest.TestCase):
    def test_gaps(self):
        """功能名：验证人格树与首答凭据。适用条件：合成 86 项和成功行。
        子功能：缺号、漏证、缺反例和误列人工均不能放行。不适用条件：不核实页面真实效果。
        """
        tree = "\n".join(f"- [ ] {k} 验证｜每项条件" for k in PERSONA)
        self.assertEqual(len(check_persona(tree, "")), 86)
        manual = tree.replace("[ ] M8.9", "[x] M8.9")
        proof = "## M8.9 首答\n" + "\n".join(
            f"- {k}　这是合成测试" for k in ("版本环境", "实现内容", "复跑命令", "DSH 实测", "未覆盖"))
        proof += "\n- M8.9 通过　合成通过记录"
        for bad in (manual, tree[8:], tree + "\n" + tree, tree.replace("｜", ""), tree.replace("[ ]", "[x]", 1)):
            with self.assertRaises(ValueError):
                check_persona(bad, proof)
        required = ("独立作答", "答前零工具", "反例结果", "模型边界")
        lines = [f"\n- {field}　合成的分项测试证据" for field in required]
        for item in lines:
            with self.assertRaises(ValueError):
                check_persona(manual, proof+"".join(row for row in lines if row != item))
        self.assertEqual(len(check_persona(manual, proof+"".join(lines))), 85)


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


class ReleaseTreeTests(unittest.TestCase):
    plan = "\n".join(f"- [ ] {key} 验证｜逐项实测" for key in RELEASE)
    scenes = "\n".join(f"| {key} | 动作 | 预期 |" for key in SCENARIOS)

    def test_coverage(self):
        """功能名：验证任务和端到端场景覆盖。适用条件：有意移除或重复首尾项。
        子功能：拒绝漏项和空预期，保留阶段次序。不适用条件：不判断产品实测结果。
        """
        self.assertEqual(len(check_release(self.plan, "", self.scenes)), 144)
        for tree, cases in ((self.plan[30:], self.scenes), (self.plan, self.scenes[:-8]),
                            (self.plan+"\n"+self.plan, self.scenes), (self.plan.replace("｜", ""), self.scenes)):
            with self.assertRaises(ValueError):
                check_release(tree, "", cases)

    def test_individual_proofs(self):
        """功能名：防止单项结论替整阶段放行。适用条件：合并环境和两条验收标准。
        子功能：逐个核对通过行、实测字段和结论。不适用条件：不证明正文真实性。
        """
        plan = self.plan.replace("[ ]", "[x]", 2)
        note = "## R0.1 R0.2 复查\n" + "\n".join(
            f"- {key}　隔离合成资料" for key in ("版本环境", "实现内容", "复跑命令", "DSH 实测", "未覆盖"))
        note += "\n- R0.1 通过　两个版本一致\n- R0.2 通过　三版实测一致"
        for bad in ("", note.replace("R0.2 通过", "R0.2 失败"), note.replace("DSH 实测", "测试计划")):
            with self.assertRaises(ValueError):
                check_release(plan, bad, self.scenes)
        self.assertTrue(check_release(plan, note, self.scenes)[0].startswith("R0.3 "))

class SPlanTests(unittest.TestCase):
    def test_s_checks(self):
        """功能名：实测证据必须覆盖两端与确定场景。适用条件：当前任务树和临时登记文本。
        子功能：构造空表、乱序、假勾选、缺单端及有效首项。不适用条件：不据此认证真实结果。
        """
        import re
        from scripts.v4_tasks import ROOT, check_s, s_register

        plan = (ROOT / "docs/V4_S_TASKS.md").read_text(encoding="utf-8").replace("- [x]", "- [ ]")
        plan = re.sub(r"(?<=\| )通过(?= \|)", "未测", plan)
        table = "\n".join(f"{stage} | {key} | 任务 | 未测 | —" for stage, key in s_register())
        self.assertEqual(len(check_s(plan, table)), 142)
        with self.assertRaises(ValueError):
            check_s(plan, table[12:])
        with self.assertRaises(ValueError):
            check_s(plan.replace("[ ]", "[x]", 1), table)
        proof = table.replace("未测 | —", "通过 | qa", 1) + "\n### qa 合成\n"
        proof += "\n".join(f"- {name}　单独的合成核对步骤" for name in ("实现", "命令", "DSH", "Codex", "边界"))
        proof += "\n- S0.1 通过　合成样本与原条件一致"
        self.assertEqual(len(check_s(plan, proof)), 141)
        for name in ("DSH", "Codex", "S0.1 通过"):
            with self.assertRaises(ValueError):
                check_s(plan, proof.replace(name, "缺项"))


class IssuePlanTests(unittest.TestCase):
    def test_issue_order_and_hosts(self):
        """功能名：防止少一个宿主就通过。适用条件：十项反馈的验收表。
        子功能：对照第一项真实格式与缺失、错序、无证据、重复结论。不适用条件：不运行客户程序。
        """
        from scripts.v4_tasks import ROOT, check_issues

        plan = (ROOT / "docs/V4_I_TASKS.md").read_text(encoding="utf-8").replace("- [x]", "- [ ]")
        self.assertEqual(len(check_issues(plan, "")), 58)
        first = plan.replace("[ ]", "[x]", 1)
        proof = "### I0 首次\n" + "\n".join(
            f"- {field}　临时样本实际核对" for field in ("版本", "实现", "命令", "DSH", "Codex", "边界")
        ) + "\n- I0.1 通过　一次独立结果\n"
        self.assertTrue(check_issues(first, proof)[0].startswith("I0.2 "))
        for invalid in ("", proof.replace("DSH", "其他"), proof.replace("Codex", "其他"),
                        proof + proof, proof.replace("I0 首次", "I1 首次")):
            with self.assertRaises(ValueError):
                check_issues(first, invalid)
        with self.assertRaises(ValueError):
            check_issues(plan.replace("I3.18 ", "I3.17 "), "")

    def test_j_order_and_evidence(self):
        """功能名：禁止 J 轮漏项。适用条件：已确认的 71 个选择和双端核验。
        子功能：检查错误选项、跳项、无证据和失败结论。不适用条件：不替代人工复核。
        """
        from scripts.v4_tasks import ROOT, J_IDS, check_j
        plan, decisions = [(ROOT / f"docs/V4_J_{name}.md").read_text(encoding="utf8")
                           for name in ("TASKS", "DECISIONS")]
        plan = plan.replace("- [x]", "- [ ]")
        self.assertEqual(check_j(plan, decisions, ""), J_IDS)
        first = plan.replace("[ ] J0.1 ", "[x] J0.1 ")
        proof = "### J0 核对\n" + "".join(f"- {k}　五项逐个核对\n" for k in
                                         ("版本", "实现", "命令", "DSH", "Codex", "回归", "边界"))
        proof += "- J0.1 通过　实际测得五项通过\n"
        self.assertEqual(check_j(first, decisions, proof), J_IDS[1:])
        for broken in ("", proof.replace("Codex", "未跑"), proof.replace("通过", "失败"),
                       proof.replace("DSH", "未跑")):
            with self.assertRaises(ValueError):
                check_j(first, decisions, broken)
        for damaged in (plan.replace("J2.2 ", "J2.1 "), plan.replace("[ ] J2.1 ", "[x] J2.1 ")):
            with self.assertRaises(ValueError):
                check_j(damaged, decisions, "")
        with self.assertRaises(ValueError):
            check_j(plan, decisions.replace("11-7 A", "11-7 C"), "")
