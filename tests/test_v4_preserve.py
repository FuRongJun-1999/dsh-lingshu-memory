"""在新的单人格磁盘实例上重复旧用例的断言，原用例仍独立运行。"""
from contextlib import ExitStack
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from lingshu.adapters.instance import open_instance
from lingshu.persona import Persona
from lingshu.studio.session import Session

CASES = (
    "test_lingshu_changes.ChangeReviewTests.test_reschedule_does_not_rewrite_previous_date",
    "test_lingshu_changes.ChangeReviewTests.test_cancellation_retains_history_and_duty_closure",
    "test_lingshu_kernel.Core.test_close_only_the_current_obligation",
    "test_lingshu_studio.SessionTests.test_current_and_as_known_corrections_and_overriding_withdrawal",
    "test_lingshu_catalog.FilingContract.test_boolean_selection_and_contextual_counts",
    "test_heat.HeatTests.test_submit_retry_and_compare",
    "test_episodes.EpisodeTests.test_roles_and_change_of_speaker",
    "test_reconstruction.ReconstructionTests.test_time_line",
    "test_feedback_boundaries.FeedbackTests.test_only_readable_targets_after_withdrawal_or_archive",
    "test_lingshu_network.ContactTests.test_inline_observation_commits_once_and_withdrawal_is_separate",
    "test_lingshu_notebook.NotebookTests.test_done_is_personal_and_does_not_close_a_duty",
    "test_planner.PlannerTests.test_deadline_order_and_close",
    "test_checklist.ChecklistTests.test_change_requires_explicit_approval",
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
