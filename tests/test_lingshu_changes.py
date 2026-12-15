"""Independent synthetic utterances. Recognition alone must never write."""

import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Engine, Horizon, Ledger, Note, Rejected, Scope
from lingshu.plugins.changes import confirm, suggest
from lingshu.plugins.search import builtins

T = datetime(2026, 6, 2, 10, tzinfo=UTC)
NOW = T + timedelta(hours=6)
EVENT = "画展"


def entry(k, **kw):
    return Note(k, "diary", "message", "画展开幕", "周六三点开幕", EVENT, T, k, **kw)


class ChangeReviewTests(unittest.TestCase):
    def setUp(self):
        scope = Scope("local", "example")
        self.e = Engine(MemoryStore(scope), scope, builtins())
        self.log = self.e.store
        self.seed = self.e.submit(
            tuple(
                Change("add", note=n)
                for n in (
                    entry("old", origin="observed"),
                    entry("backup"),
                    entry("child", paths=(("old",),)),
                    entry("safe", paths=(("old",), ("backup",))),
                    replace(entry("other"), event="明年画展"),
                    entry("rumour", origin="retold"),
                )
            ),
            expected=self.log.read().head,
            token="seed",
            known=T,
        )
        self.v = self.e.snapshot(Horizon(NOW, NOW))

    def draft(self, message, focus="old", **kwargs):
        r = suggest(self.v, EVENT, message, focus=focus)
        self.assertEqual(r.status, "proposed")
        c = r.candidates[0]
        return dict(
            expected=self.v.head,
            now=NOW,
            token="accepted",
            event=EVENT,
            message=message,
            target=focus,
            fingerprint=c.fingerprint,
            **kwargs,
        )

    def test_recognition_impact_and_no_write(self):
        for phrase, expected in (
            ("更正一下，周六五点开幕。", "correct"),
            ("之前写错了，应该是六点。", "correct"),
            ("画展开幕时间改为周六五点。", "reschedule"),
            ("改到周日。", "reschedule"),
            ("地点换成东楼。", "update"),
            ("我撤回上一条。", "withdraw"),
            ("实测与原通知不符。", "challenge"),
            ("找到反例，礼堂还未开门。", "challenge"),
        ):
            with self.subTest(phrase=phrase):
                r = suggest(self.v, EVENT, phrase, focus="old")
                self.assertEqual(r.candidates[0].relation, expected)
                self.assertEqual(r.candidates[0].affected, ("child",))
        self.assertEqual(len(self.log.read().commits), 1)

    def test_unresolved_ambiguity_and_wrong_event(self):
        r = suggest(self.v, EVENT, "改到周一", limit=1)
        self.assertEqual((r.status, r.omitted), ("choose", 1))
        for focus in ("other", "rumour", "child"):
            self.assertEqual(
                suggest(self.v, EVENT, "更正，五点", focus=focus).status, "no_target"
            )
        for phrase in (
            "并没有撤回",
            "要不要改到周一？",
            "如果改期，告诉我",
            "听说改到五点",
            "朋友说撤销了",
            "“改期”两个字",
            "不需要改到周一",
            "有没有反例",
            "暂时不打算改期",
            "可能改到六点",
            "天气很好",
            "我撤回上一条，又改到周二。",
            "谁说要取消会议",
        ):
            self.assertFalse(suggest(self.v, EVENT, phrase).candidates, phrase)

    def test_correct_and_change_are_different_clocks(self):
        msg = "更正，原来就定在五点"
        ack = confirm(self.e, **self.draft(msg, title="画展开幕", body="周六五点开幕"))
        id = ack.ids[0]
        then = self.e.snapshot(Horizon(T, T))
        revised = self.e.snapshot(Horizon(T, NOW))
        self.assertIn("old", then.ready)
        self.assertIn(id, revised.ready)
        self.assertNotIn("old", revised.live)
        self.assertEqual(revised.live[id].origin, "stated")
        self.assertEqual(revised.editions[id].utterance, msg)
        self.assertEqual(revised.live[id].body, "周六五点开幕")
        self.assertIn("safe", revised.ready)
        self.assertNotIn("child", revised.ready)
        data = self.log.read().dump()
        self.assertEqual(Ledger.load(data, self.e.scope), self.log.read())
        with self.assertRaisesRegex(Rejected, "integrity"):
            Ledger.load(data.replace("原来", "本来"), self.e.scope)

    def test_reschedule_does_not_rewrite_previous_date(self):
        ack = confirm(
            self.e, **self.draft("周六改到五点", title="画展", body="周六五点")
        )
        self.assertIn("old", self.e.snapshot(Horizon(T, NOW)).ready)
        self.assertIn(ack.ids[0], self.e.snapshot(Horizon(NOW, NOW)).ready)

    def test_objection_preserves_old_path_and_new_source(self):
        r = confirm(
            self.e, **self.draft("反例，周六没有开门", title="复核", body="周六闭馆")
        )
        view = self.e.snapshot(Horizon(NOW, NOW))
        self.assertEqual(view.proofs["old"].belief, "conflict")
        self.assertEqual(view.proofs["old"].objections, r.ids)
        self.assertIn("child", view.positive)
        self.assertNotIn("child", view.ready)
        self.assertIn("safe", view.ready)
        self.assertNotIn(
            "utterance", Ledger(self.e.scope, (self.log.read().commits[0],)).dump()
        )

    def test_withdrawal_hides_target_even_on_lookback(self):
        r = confirm(self.e, **self.draft("撤回原来的通知"))
        self.assertFalse(r.ids)
        self.assertNotIn("old", self.e.snapshot(Horizon(T, T)).editions)
        self.assertNotIn("child", self.e.snapshot(Horizon(NOW, NOW)).positive)
        self.assertEqual(self.log.read().lookup("accepted")["status"], "committed")

    def test_bind_selection_to_message_target_enabled_parts_and_head(self):
        args = self.draft("更正为六点", title="展览", body="六点")
        for patch in (
            {"target": "backup"},
            {"message": "撤回"},
            {"event": "别的事"},
            {"body": ""},
        ):
            with self.assertRaises(Rejected):
                confirm(self.e, **(args | patch))
        other = Engine(self.log, self.e.scope, self.e.registry.subset(("diary",)))
        with self.assertRaisesRegex(Rejected, "selection"):
            confirm(other, **args)
        self.e.submit(
            (Change("archive", "old"),), expected=self.v.head, token="remove", known=NOW
        )
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            confirm(self.e, **args)
        self.assertFalse(
            suggest(
                self.e.snapshot(Horizon(NOW, NOW)), EVENT, "撤回", focus="old"
            ).candidates
        )

    def test_review_cannot_erase_a_deadline(self):
        duty = Note(
            "due",
            "contacts",
            "promise",
            "值班",
            "门口等候",
            EVENT,
            T,
            "promise",
            role="duty",
            due=NOW,
        )
        self.e.submit(
            (Change("add", note=duty),), expected=self.v.head, token="duty", known=NOW
        )
        self.v = self.e.snapshot(Horizon(NOW, NOW))
        args = self.draft("推迟到明天", "due", title="值班", body="明天等候")
        with self.assertRaisesRegex(Rejected, "due"):
            confirm(self.e, **args)
        ack = confirm(self.e, **args, due=NOW + timedelta(days=1))
        self.assertEqual(
            self.e.snapshot(Horizon(NOW, NOW)).live[ack.ids[0]].role, "duty"
        )
