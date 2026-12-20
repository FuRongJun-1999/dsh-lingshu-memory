"""关注反馈、消息印象和变更确认的边界。"""

import unittest
from dataclasses import replace
from datetime import UTC, datetime
from unittest.mock import Mock, patch

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Engine, Feeling, Horizon, Note, Rejected, Scope
from lingshu.plugins import changes, heat, importance
from lingshu.plugins.search import builtins


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        """功能名：创建按登记次序排列的合成原件。
        适用条件：本地空白内存库。
        子功能：登记原话、外部观察、单字和重复消息，故意把个人偏差和外在表达设为不同值。
        不适用条件：不使用真实聊天和情感记录。
        """
        scope = Scope("scratch", "operator")
        self.e = Engine(MemoryStore(scope), scope, builtins())
        self.t = t = datetime(2026, 2, 1, tzinfo=UTC)
        self.at = Horizon(t, t)
        batch = []
        for index, body in enumerate(
            ("书店赠书", "图书馆赠书", "图书馆赠书", "书", "书 店赠书", "末条")
        ):
            n = Note(
                f"n{index}",
                "diary",
                "message",
                "赠书",
                body,
                "活动",
                t,
                f"s{index}",
                origin="observed" if index == 1 else "stated",
                feeling=Feeling(None if index % 2 == 0 else 0.5, 0.8),
            )
            batch.append(Change("add", note=n))
        self.e.submit(
            tuple(batch), expected=self.e.store.read().head, token="seed", known=t
        )
        self.view = self.e.snapshot(self.at)

    def test_one_feedback_does_not_score_later_messages(self):
        """功能名：记录一次提及时只比较目标和更早的原话。
        适用条件：前后都有材料，部分材料是观察而非自述。
        子功能：记录实际切分过的文字，对比完整回顾的印象下界，核对一字与重复消息。
        不适用条件：不把数据引用数当作磁盘或网络读取量。
        """
        reference = importance.Review(self.view)
        with patch.object(importance, "grams", wraps=importance.grams) as tokenize:
            mark = heat.signal(self.view, "n2", "mention", self.t)
        self.assertCountEqual(
            [c.args[0] for c in tokenize.call_args_list], ["书店赠书", "图书馆赠书"]
        )
        self.assertEqual(mark["importance"], round(reference.scores["n2"].low / 100, 5))
        for k, score in reference.scores.items():
            self.assertEqual(importance.message_floor(self.view, k), score.low)
        self.assertIsNone(importance.message_floor(self.view, "n1"))

    def test_overlap_keeps_each_previous_message_separate(self):
        """功能名：一次只能用一条既往原话解释当前消息的重合量。
        适用条件：当前消息的一半词组在前一条，另一半在更早一条，后面另有完全相同的一条。
        子功能：独立算出单条最大重合对应的下界，同时检查完整重合后的提前停止。
        不适用条件：双字重合不证明两条消息说的是同一个事件。
        """
        words = ("采茶", "茶叶", "采茶叶", "采茶叶", "采茶", "采茶")
        scope = Scope("separate", "reader")
        e = Engine(MemoryStore(scope), scope, builtins())
        e.submit(
            tuple(
                Change(
                    "add",
                    note=Note(
                        f"x{i}", "diary", "message", "日记", word, "采茶", self.t, "s"
                    ),
                )
                for i, word in enumerate(words)
            ),
            expected=e.store.read().head,
            token="batch",
            known=self.t,
        )
        view = e.snapshot(self.at)
        self.assertEqual(importance.message_floor(view, "x2"), 35)
        with patch.object(importance, "grams", wraps=importance.grams) as grams:
            self.assertEqual(importance.message_floor(view, "x5"), 0)
        self.assertEqual(grams.call_count, 2)

    def test_only_readable_targets_after_withdrawal_or_archive(self):
        """功能名：隐去旧原件后重新比较当下可读消息。
        适用条件：一份参与重合量计算的原话被撤回，另一份归档。
        子功能：检查不可读目标被拒绝，仍可读原件与同一视图完整回顾一致。
        不适用条件：不把归档当作物理清除。
        """
        self.e.submit(
            (Change("withdraw", "n0"), Change("archive", "n2")),
            expected=self.view.head,
            token="retire",
            known=self.t,
        )
        v = self.e.snapshot(self.at)
        for k in ("n0", "n2"):
            with self.assertRaises(Rejected):
                heat.signal(v, k, "mention", self.t)
            with self.assertRaises(Rejected):
                importance.message_floor(v, k)
        self.assertEqual(
            importance.message_floor(v, "n4"), importance.Review(v).scores["n4"].low
        )

    def test_score_contract_checks_the_emotion_and_overlap_fields(self):
        """功能名：替换评分器后仍区分个人偏差和外在表达。
        适用条件：注入返回值，覆盖热度以外的展示字段。
        子功能：检查非法计数、首次标记、历史指针与擅自填入的情绪被判为评分错误。
        不适用条件：结构核对不证明外部算法准确。
        """
        scores = list(importance.Review(self.view).scores.values())
        for extra in (
            {"deviation": 0.8},
            {"deviation": True},
            {"cold": 1},
            {"cold": False},
            {"shared": -1},
            {"shared": True},
            {"shared": 1},
            {"total": 0},
            {"total": 1.5},
            {"previous": []},
            {"previous": [], "shared": 1},
            {"previous": "n5"},
            {"previous": "n5", "shared": 1},
        ):
            scorer = Mock()
            scorer.next.side_effect = [replace(scores[0], **extra), *scores[1:]]
            with self.subTest(extra=extra), self.assertRaisesRegex(Rejected, "^score$"):
                importance.Review(self.view, scorer=scorer)
        scorer = Mock()
        scorer.next.side_effect = scores
        self.assertEqual(
            list(importance.Review(self.view, scorer=scorer).scores.values()), scores
        )

    def test_unhandled_suggestion_cannot_become_an_update(self):
        """功能名：新建议类型必须具备明确的写入语义。
        适用条件：模拟建议模块返回尚未支持的变更关系。
        子功能：即使提供完整复述和匹配的预览标记，也必须停止并保持原版本。
        不适用条件：不增加可由用户自选的变更类别。
        """
        text = "更正一下，地点改为西馆。"
        proposed = changes.suggest(self.view, "活动", text, focus="n0")
        [candidate] = proposed.candidates
        for trial in (
            replace(candidate, relation="other"),
            replace(candidate, target="n2"),
        ):
            review = replace(proposed, candidates=(trial,))
            with (
                patch.object(changes, "suggest", return_value=review),
                self.assertRaisesRegex(Rejected, "^selection$"),
            ):
                changes.confirm(
                    self.e,
                    expected=self.view.head,
                    token="replace",
                    now=self.t,
                    event="活动",
                    message=text,
                    target="n0",
                    fingerprint=candidate.fingerprint,
                    title="赠书",
                    body="地点在西馆",
                )
            self.assertEqual(self.e.store.read().head, self.view.head)
