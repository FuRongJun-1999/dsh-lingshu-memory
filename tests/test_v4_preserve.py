"""在新的单人格磁盘实例上重复旧用例的断言，原用例仍独立运行。"""
from contextlib import ExitStack
from datetime import datetime
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from lingshu.adapters.instance import open_instance
from lingshu.persona import Persona
from lingshu.studio.session import Session
from lingshu.demo import ZONE

CASES = (
    "test_lingshu_changes.ChangeReviewTests.test_reschedule_does_not_rewrite_previous_date",
    "test_lingshu_changes.ChangeReviewTests.test_cancellation_retains_history_and_duty_closure",
    "test_lingshu_kernel.Core.test_close_only_the_current_obligation",
    "test_lingshu_kernel.Core.test_handover_and_singletons",
    "test_lingshu_kernel.Core.test_handover_checks_type_and_exact_event_before_ranking",
    "test_lingshu_kernel.Core.test_handover_checks_support_before_offering_candidates_to_a_reader",
    "test_lingshu_studio.SessionTests.test_current_and_as_known_corrections_and_overriding_withdrawal",
    "test_lingshu_catalog.FilingContract.test_boolean_selection_and_contextual_counts",
    "test_heat.HeatTests.test_submit_retry_and_compare",
    "test_heat.HeatTests.test_repetition_bounded_and_clock_decay",
    "test_heat.HeatTests.test_gap_requires_repetition_not_silence_or_budget",
    "test_episodes.EpisodeTests.test_roles_and_change_of_speaker",
    "test_reconstruction.ReconstructionTests.test_time_line",
    "test_feedback_boundaries.FeedbackTests.test_only_readable_targets_after_withdrawal_or_archive",
    "test_lingshu_network.ContactTests.test_inline_observation_commits_once_and_withdrawal_is_separate",
    "test_lingshu_notebook.NotebookTests.test_done_is_personal_and_does_not_close_a_duty",
    "test_planner.PlannerTests.test_deadline_order_and_close",
    "test_checklist.ChecklistTests.test_change_requires_explicit_approval",
    "test_checklist.ChecklistTests.test_subject_case_does_not_drop_exception",
    "test_checklist.ChecklistTests.test_scope_ambiguity_and_dispute",
    "test_checklist.ChecklistTests.test_evidence_and_expiry",
    "test_checklist.ChecklistTests.test_race_and_restricted_host",
    "test_working.WorkTests.test_explicit_position_persists_and_browsing_is_inert",
    "test_lingshu_changes.ChangeReviewTests.test_recognition_impact_and_no_write",
    "test_lingshu_inquiry.InquiryTests.test_gap_traces_revision_chain_and_objection_without_replacing",
    "test_lingshu_levels.LevelTests.test_workflow_selection_and_freshness",
    "test_lingshu_knowledge.KnowledgeTests.test_no_chasing_replacements_version_diff_and_reopen",
    "test_lingshu_assets.AssetTests.test_independent_replay_requires_negative_cases_and_success",
    "test_lingshu_attention.AttentionTests.test_preferences_replace_not_stack_and_can_be_removed",
    "test_experience.ReviewCases.test_promote_and_replay",
    "test_experience_skills.SkillDraftCases.test_independent_review_then_pin_once",
    "test_self_personal.PersonalSelfTests.test_six",
)


class RetainedTests(TestCase):
    def test_repeat_with_actual_disk(self):
        """功能名：在新实例重跑旧断言。适用条件：每个场景独立临时磁盘。
        子功能：替换存储夹具，执行原测试并重开核对。不适用条件：不据此代替全部回归。
        """
        for name in CASES:
            with self.subTest(name), TemporaryDirectory() as folder, ExitStack() as stack:
                store = open_instance(Path(folder), create=True)
                mod, suite, case = name.split(".")
                module = import_module(mod)
                if hasattr(module, "SCOPE"):
                    stack.enter_context(patch.object(module, "SCOPE", store.scope))
                stack.enter_context(patch.object(module, "Scope", return_value=store.scope))
                stack.enter_context(patch.object(module, "MemoryStore", return_value=store))
                if hasattr(module, "Session"):
                    def studio(port, **kw):
                        """功能名：装配带人格的旧界面测试。适用条件：临时磁盘端口。
                        子功能：保留原时钟及参数并安装人格入口。不适用条件：不改变原测试期待。
                        """
                        return Session(port, persona=Persona(port), **kw)
                    studio.practice = Session.practice
                    stack.enter_context(patch.object(module, "Session", studio))
                getattr(module, suite)(case).debug()
                reopened = open_instance(Path(folder))
                self.assertTrue(reopened.read().commits)
                self.assertEqual(store.read().dump(), reopened.read().dump())
                self.assertEqual(Persona(reopened).dashboard()["mode"], "ask")

    def test_reconstruct_branches(self):
        """功能名：在独立人格上重放事件重建的全部分支。适用条件：原测试每次 start 都要空存储。
        子功能：逐例替换内存端口，另开文件确认原件。不适用条件：不复用其他用例的身份或状态。
        """
        mod = import_module("test_reconstruction")
        original = mod.start
        for case in sorted(k for k in vars(mod.ReconstructionTests) if k.startswith("test_")):
            with self.subTest(case), TemporaryDirectory() as tmp, patch.object(mod, "SCOPE", mod.SCOPE):
                opened = []

                def start(*items):
                    """功能名：创建空情景。适用条件：本用例内每批独立输入。
                    子功能：保留原有引擎和样本。不适用条件：不替换事件判定。
                    """
                    root = Path(tmp) / str(len(opened))
                    store = open_instance(root, create=True)
                    mod.SCOPE = store.scope
                    opened.append((root, store))
                    with patch.object(mod, "MemoryStore", return_value=store):
                        return original(*items)

                with patch.object(mod, "start", start):
                    mod.ReconstructionTests(case).debug()
                self.assertTrue(opened)
                for root, store in opened:
                    self.assertTrue(store.read().commits)
                    self.assertEqual(store.read().dump(), open_instance(root).read().dump())

    def test_heat_on_reopened_persona(self):
        """功能名：核对长期热度的独立落盘。适用条件：打开两个同人格的工作台。
        子功能：复跑旧端口的开关、清理、过时窗口与明文边界。不适用条件：不将热度变成事实。
        """
        mod = import_module("test_heat")

        def disk(folder, scope, create=False):
            """功能名：替换持久化夹具。适用条件：旧测试给出的临时目录。
            子功能：核对重开归属。不适用条件：不复用旧存储标记。
            """
            port = open_instance(folder, create=create)
            if create:
                mod.SCOPE = port.scope
            else:
                self.assertEqual(port.scope, scope)
            return port

        def studio(port, **kw):
            """功能名：挂接新入口。适用条件：指定时钟的热度测试。
            子功能：在同一账本加载工作台。不适用条件：不改变热度设置。
            """
            return Session(port, persona=Persona(port), **kw)

        with (patch.object(mod, "SCOPE", mod.SCOPE), patch.object(mod, "FileStore", disk),
              patch.object(mod, "Session", studio)):
            mod.LocalFiles("test_separate_storage_reopen_and_multiple_windows").debug()

    def test_calendar_edges(self):
        """功能名：核对工作台日历提示。适用条件：时钟固定在月末、年末或闰日附近。
        子功能：检查次日、跨周、月底模糊提示及无效日期，不应写入事实。不适用条件：不代替人工确认。
        """
        with TemporaryDirectory() as tmp:
            port = open_instance(Path(tmp), create=True)
            for day, phrase, status, dates in (
                ("2028-02-28", "明天", "candidate", ["2028-02-29"]),
                ("2028-02-29", "明天", "candidate", ["2028-03-01"]),
                ("2027-12-31", "下周一", "candidate", ["2028-01-03"]),
                ("2028-02-10", "月底", "approximate", ["2028-02-29"]),
                ("2028-02-27", "本周一", "outside", []),
            ):
                now = datetime.fromisoformat(day + "T23:58:00").replace(tzinfo=ZONE)
                desk = Session(port, persona=Persona(port), clock=lambda at=now: at)
                with self.subTest(day=day, phrase=phrase):
                    result = desk.request(dict(op="hint", config=desk.config, phrase=phrase))
                    self.assertEqual(result, dict(status=status, options=dates))
            self.assertFalse(port.read().commits)

    def test_common_self_across_reopen(self):
        """功能名：跨工作找回自我偏好。适用条件：保存后重开同一实例。
        子功能：核对另一工作续用、订正和使用状态。不适用条件：不授予事实核准。
        """
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            first = Persona(open_instance(root, create=True))
            first.switch("full", 0)
            who = first.agent("identity", dict(task="初见"))["conversation"]
            ref = first.agent("remember", dict(conversation=who, title="表达偏好", part="self",
                                               content="先给出结论"))["id"]
            second = Persona(open_instance(root))
            other = second.agent("identity", dict(task="写作"))["conversation"]
            lookup = dict(conversation=other, query="表达偏好")
            self.assertEqual(second.agent("recall", lookup)["items"][0]["id"], ref)
            second.agent("update_memory", dict(conversation=other, target=ref, title="表达偏好",
                                               content="先说关键结论"))
            result, = first.agent("recall", dict(lookup, conversation=who))["items"]
            self.assertEqual(result["content"], "先说关键结论")
            self.assertNotEqual(result["use"], "ready")
