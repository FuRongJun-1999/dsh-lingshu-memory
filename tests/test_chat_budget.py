"""对话档位与会话隔离。"""

import unittest

from lingshu.kernel import Rejected
from lingshu.plugins.chat_recall import Conversation
from lingshu.plugins.answer_review import Turn
from lingshu.studio.session import Session


class BudgetTests(unittest.TestCase):
    def test_caps(self):
        now = Session.practice().now()
        chat = Conversation("here")
        rows = tuple(
            Turn(
                i * 3,
                now.isoformat(),
                f"灯塔工作室第{i}次展览。" + "今天的内容需要详细记录。" * 20,
                "我答应再帮你核实预算。",
            )
            for i in range(1, 161)
        )
        chat.extend("here", rows)
        ask = "帮我回忆一下以前灯塔工作室的展览内容？"
        before = chat.review("here", ask, now=now)
        for minimum, cap in ((0, 3200), (3200, 16000), (16000, 32000)):
            result = chat.review("here", ask, now=now, max_chars=cap)
            self.assertGreater(len(result.prompt), minimum)
            self.assertLessEqual(len(result.prompt), cap)
            for n in result.used_turns:
                self.assertEqual(n % 3, 0)
                self.assertIn(rows[n // 3 - 1].user, result.prompt)
            self.assertFalse(
                chat.review("elsewhere", ask, now=now, max_chars=cap).prompt
            )
            self.assertFalse(
                chat.review("here", "换个话题", now=now, max_chars=cap).used_turns
            )
        self.assertEqual(chat.review("here", ask, now=now), before)
        for cap in (True, 3201, 16001, 32001):
            with self.assertRaises(ValueError):
                chat.review("here", ask, now=now, max_chars=cap)

    def test_session(self):
        s = Session.practice()
        state = s.request({"op": "state"})
        self.assertEqual(state["chat_level"], "low")

        def configure(level):
            return s.request(
                dict(
                    op="configure",
                    enabled=list(s.enabled),
                    paused=False,
                    chat_level=level,
                    config=s.config,
                )
            )

        def preview():
            return s.request(
                dict(
                    op="chat_preview",
                    head=state["head"],
                    event="读书会",
                    question="还记得读书会吗？",
                    config=s.config,
                )
            )

        for invalid in ("HIGH", [], 32000, None):
            with self.assertRaises(Rejected):
                configure(invalid)
        for level, cap in (("medium", 16000), ("high", 32000), ("low", 3200)):
            configure(level)
            result = preview()
            self.assertEqual(result["limit"], cap)
            self.assertEqual(result["used"], len(result["prompt"]))
            self.assertEqual(Session.practice().chat_level, "low")
        s.request(
            dict(op="configure", config=s.config, enabled=["library"], paused=False)
        )
        with self.assertRaises(Rejected):
            preview()
