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
        self.assertEqual(revised.live[id].source, "owner")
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

    def test_segmented_declarations_and_nonasserting_mentions(self):
        for msg, kind in (
            ("准备出发了。对了，活动改到下周一。你吃饭了吗？", "reschedule"),
            ("上周散步真好。其实搞混了，画展在东区。", "correct"),
            ("周三讲座地点改为三号厅。", "update"),
            ("更正，日期是六月五日。要带伞吗？", "correct"),
            ("复核结果与原主张不一致。", "challenge"),
        ):
            item = suggest(self.v, EVENT, msg, focus="old").candidates[0]
            self.assertEqual(item.relation, kind)
            self.assertIn(item.excerpt, msg)
        for msg in (
            "程序报错了。",
            "今天读到反证法。",
            "我撤回失败了。",
            "暂时没有反证。",
            "改到后面眼睛都酸了。",
            "差点取消了。",
            "不能排除推迟。",
            "原来想换成橙色，现在决定不换。",
            "我只是在演示撤回操作。",
            "改到周六。改到周日。",
            "地点改成南门。更正，东门。",
            "先记下来，省得记错。",
            "我说“昨晚的事。时间改到五点。天气还好。”",
        ):
            self.assertFalse(suggest(self.v, EVENT, msg, focus="old").candidates, msg)

    def test_explicit_opt_out_filters_all_sentences_without_withdrawing(self):
        accepted = self.draft("会议改到周日。", title="会期", body="周日开会")
        for msg in (
            "会议改到周日。这条别记。",
            "先别记下来。会议改到周日。",
            "会议改到周日。请不要存这条消息。",
            "不要写进日记。会议改到周日。",
            "会议改到周日，这几句不用记笔记。",
            "别把刚才的话记下来。上一条不作数。",
            "会议取消了。不要放进长期记忆。",
            "地点改成北门。请勿保存。",
            "会议取消了。别记在我的日记里。",
            "请不要把它写进记忆。地点改成东区。",
        ):
            with self.subTest(msg=msg):
                result = suggest(self.v, EVENT, msg)
                self.assertEqual(
                    (result.status, result.candidates, result.omitted),
                    ("opt_out", (), 0),
                )
                with self.assertRaisesRegex(Rejected, "selection"):
                    confirm(self.e, **{**accepted, "message": msg})
        self.assertEqual(self.log.read().head, self.v.head)
        self.assertEqual(
            suggest(self.v, EVENT, "上一条不作数。", focus="old")
            .candidates[0]
            .relation,
            "withdraw",
        )

    def test_message_qualifier_has_scope_beyond_its_sentence(self):
        for statement, expected in (
            ("更正，原来就在北门", "correct"),
            ("会议改到周日", "reschedule"),
            ("地点改成东区", "update"),
            ("我撤回上一条消息", "withdraw"),
            ("复测与原结论相反", "challenge"),
            ("会议取消了", "cancel"),
        ):
            for suffix in (
                "这消息还没核实。",
                "刚才那句不算。",
                "以上是示例。",
                "只是传闻，尚未证实。",
                "这只是我的猜测。",
                "先别信这条消息。",
                "以上只是个假设。",
            ):
                msg = statement + "。" + suffix
                with self.subTest(msg=msg):
                    r = suggest(self.v, EVENT, msg, focus="old")
                    self.assertEqual((r.status, r.candidates), ("unconfirmed", ()))
            for suffix in (
                "别记错了。",
                "两份回执请分别记录。",
                "你怎么过去？",
                "车票还没确认。",
                "她问“这条消息还没核实吗？”",
                "不用记得带伞。",
            ):
                msg = statement + "。" + suffix
                with self.subTest(msg=msg):
                    r = suggest(self.v, EVENT, msg, focus="old")
                    self.assertEqual(r.candidates[0].relation, expected)
        self.assertFalse(
            suggest(self.v, EVENT, "还不确定这条消息。会议改到周日。").candidates
        )
        self.assertEqual(self.log.read().head, self.v.head)

    def test_chinese_address_arrival_and_pending_proposals(self):
        # An address and an arrival can both contain a clock or a number.
        for msg, relation in (
            ("集合地址改到青竹街一百零八号。", "update"),
            ("地点改在星期天咖啡馆。", "update"),
            ("签到改到东大路 17 号。", "update"),
            ("收件人换成小周一行。", "update"),
            ("原定地点不变，时间改到下月五号。", "reschedule"),
            ("报到提前到了周三八点。", "reschedule"),
            ("会议提前十分钟。", "reschedule"),
            ("发车提前到明早。", "reschedule"),
            ("报名截止提前到八月。", "reschedule"),
            ("校会提前半小时。", "reschedule"),
            ("开场提前一小时到九点。", "reschedule"),
            ("预算改为三万一千元。", "update"),
            ("发车时间挪至礼拜四。", "reschedule"),
            ("开幕日抄错了，原本是月初。", "correct"),
            ("延期申请已经获批，会议改到下周。", "reschedule"),
            ("找到一份足以推翻原结论的反例。", "challenge"),
            ("活动取消了，我来说明原因。", "cancel"),
        ):
            with self.subTest(message=msg):
                r = suggest(self.v, EVENT, msg, focus="old")
                self.assertEqual([s.relation for s in r.candidates], [relation])
        for msg in (
            "工作人员提前到达门口。",
            "主持人提前了两刻钟到了。",
            "我提前到了四十分钟。",
            "我提前到现场拍了照。",
            "我提前一天到办公室。",
            "店员提前十分钟来上班了。",
            "我提前半小时出门了。",
            "万一推迟呢？",
            "同事平时会提前半小时到场。",
            "若活动取消，就用备用计划。",
            "更正请求已遭驳回。",
            "改期申请未通过审批。",
            "上回取消预约的原因是下雨。",
            "请查找能够推翻原结论的反例。",
            "列举两种延期的方式。",
            "活动照常，接送车取消了。",
            "我反复检查以防抄错时间。",
        ):
            with self.subTest(message=msg):
                self.assertFalse(suggest(self.v, EVENT, msg, focus="old").candidates)
        self.assertEqual(len(self.log.read().commits), 1)

    def test_contact_conventions_have_a_narrow_target_and_no_implicit_authority(self):
        notes = (
            ("alias", "preference", "展览里的称呼", "讨论布展时叫我阿苏。", "personal"),
            ("topic", "agreement", "可以谈哪些话题", "可以聊布展的进度。", "normal"),
            ("meal", "preference", "用餐", "收工后一起吃素面。", "personal"),
            ("bio", "profile", "自述的称呼", "单位里叫我苏工。", "personal"),
            ("task", "promise", "帮大家取胸牌", "进门时要交给主持人。", "duty"),
            ("seats", "promise", "去预留位置", "答应要帮忙留两把椅子。", "duty"),
        )
        self.e.submit(
            tuple(
                Change(
                    "add",
                    note=Note(k, "contacts", kind, title, body, EVENT, T, k, role=role),
                )
                for k, kind, title, body, role in notes
            ),
            expected=self.v.head,
            token="contacts",
            known=NOW,
        )
        self.v = self.e.snapshot(Horizon(NOW, NOW))
        msg = "以后只有布展的时候，你可以叫我小苏，平时还是苏工。"
        for text, relation, target in (
            (msg, "update", "alias"),
            ("以后别叫我小苏了，直接叫我苏工。", "update", "alias"),
            ("今后写清单时我叫你小助手。", "update", "alias"),
            ("以后别主动提布展进度，等我问。", "update", "topic"),
            ("之前答应去取胸牌的事，取消哈。", "close", "task"),
        ):
            with self.subTest(message=text):
                r = suggest(self.v, EVENT, text)
                self.assertEqual(
                    [(c.relation, c.target) for c in r.candidates], [(relation, target)]
                )
                self.assertFalse(suggest(self.v, EVENT, text, focus="bio").candidates)
        for text in (
            "以后记得叫我起床。",
            "以后别叫我起床了。",
            "这次我没再把早晚的顺序弄反。",
            "以后我叫你来帮忙。",
            "如果以后叫我组长，我会很不习惯。",
            "以后叫我小苏吗？",
            "以后别提前告诉我结果。",
            "以后别提供链接。",
            "说好取胸牌的事，没取消哈。",
            "之前答应去寄包裹的事，取消哈。",
            "以后有人说要叫我阿星。",
            "不必记录这些，以后请叫我阿苏。",
            "我需要纠正一下。",
        ):
            with self.subTest(message=text):
                self.assertFalse(suggest(self.v, EVENT, text).candidates)
        self.assertEqual(self.log.read().head, self.v.head)
        receipt = confirm(
            self.e,
            **self.draft(
                msg,
                focus="alias",
                title="展览里的称呼",
                body="只在布展时叫我小苏，平时还是苏工。",
            ),
        )
        v = self.e.snapshot(Horizon(NOW, NOW))
        self.assertEqual(v.live[receipt.ids[0]].kind, "preference")
        self.assertEqual(v.live[receipt.ids[0]].role, "personal")
        self.assertTrue({"task", "bio", "topic", "meal", "old"} <= v.ready)
        self.assertFalse(v.controls)
        self.assertEqual(
            suggest(v, EVENT, "上回两份材料我说混了，先看周报。", focus="old")
            .candidates[0]
            .relation,
            "correct",
        )

    def test_cancellation_retains_history_and_duty_closure(self):
        msg = "周末的会议取消。"
        r = suggest(self.v, EVENT, msg, focus="old")
        self.assertEqual(r.candidates[0].relation, "cancel")
        ack = confirm(self.e, **self.draft(msg, title="活动取消", body="活动已取消。"))
        self.assertIn("old", self.e.snapshot(Horizon(T, NOW)).ready)
        self.assertIn(ack.ids[0], self.e.snapshot(Horizon(NOW, NOW)).ready)
        duty = Note(
            "duty",
            "contacts",
            "promise",
            "通知",
            "我负责通知",
            EVENT,
            T,
            "person",
            role="duty",
        )
        self.e.submit(
            (Change("add", note=duty),),
            expected=ack.digest,
            token="add-duty",
            known=NOW,
        )
        self.v = self.e.snapshot(Horizon(NOW, NOW))
        self.assertEqual(
            suggest(self.v, EVENT, msg, focus="duty").candidates[0].relation, "close"
        )
        args = self.draft(msg, focus="duty")
        confirm(self.e, **(args | {"token": "ended"}))
        self.assertEqual(
            self.e.snapshot(Horizon(NOW, NOW)).editions["duty"].state, "closed"
        )
        self.assertIn("duty", self.e.snapshot(Horizon(T, NOW)).ready)

    def test_rank_the_matched_field_ahead_of_recent_unrelated_news(self):
        e = Engine(MemoryStore(self.e.scope), self.e.scope, builtins())
        messages = (
            ("schedule", "画展原定在周三开门"),
            ("price", "画展票价二十元"),
            ("loc", "画展地点是东门"),
            ("poster", "画展海报用蓝色背景"),
        )
        e.submit(
            tuple(
                Change(
                    "add",
                    note=replace(
                        entry(k),
                        title="通知",
                        body=body,
                        occurred=T + timedelta(minutes=j),
                    ),
                )
                for j, (k, body) in enumerate(messages)
            ),
            expected=e.store.read().head,
            token="messages",
            known=NOW,
        )
        for msg, target, reason in (
            ("画展改到周五", "schedule", "time"),
            ("画展改到周五，地点还是东门。", "schedule", "time"),
            ("画展票价不变，改到周五。", "schedule", "time"),
            ("画展地点改到北门", "loc", "place"),
            ("票价改为三十元", "price", "amount"),
        ):
            choice = suggest(e.snapshot(Horizon(NOW, NOW)), EVENT, msg, limit=1)
            self.assertEqual(choice.status, "choose")
            self.assertEqual(
                (choice.candidates[0].target, choice.candidates[0].reason),
                (target, reason),
            )

    def test_durative_edit_and_date_change_have_different_targets(self):
        for text in (
            "校稿一直改到凌晨一点，还有很多页。",
            "稿子改到半夜，第二天白天都起不来。",
            "改到这会儿，眼睛发酸。",
            "改到后头就有点走神。",
            "修改到深夜才想起要休息。",
            "我又翻出了那时决定场地换成南区的记录。",
            "上次说的那条通知作废，是不是记反了。",
            "他昨晚说过申请作废，那只是一句转述。",
            "如果前两天好像记错了，那就更正为五点。",
            "我似乎要把值班改到凌晨。",
            "那天定下的计划改成室外，我经常回想起这件事。",
            "改到十页就别再动了。",
            "我们在学怎么把不再使用的卡片作废。",
            "我现在也不清楚是哪一条写错了。",
            "昨晚记错了吧？",
        ):
            self.assertFalse(suggest(self.v, EVENT, text).candidates, text)
        for msg, kind in (
            ("值班时间改到凌晨一点。", "reschedule"),
            ("发车延到明早八点。", "reschedule"),
            ("场地不变，演出往后挪一天。", "reschedule"),
            ("需要延到下周三，演出没取消。", "reschedule"),
            ("改用新馆的入口。", "update"),
            ("以后不叫林老师了，直接叫小林。", "update"),
            ("前次申报的数量记岔了，实际有九件。", "correct"),
            ("上回说好像是周一，刚核对过，之前说错了，是周二。", "correct"),
            ("工作人员的名字改过来了，姓名是小苏。", "correct"),
            ("那个旧的预约，这个取消。", "cancel"),
        ):
            item = suggest(self.v, EVENT, msg, focus="old").candidates
            self.assertEqual([r.relation for r in item], [kind], msg)

    def test_last_retrievable_route_is_distinct_from_last_support(self):
        self.e.submit(
            (Change("archive", "backup"),),
            expected=self.v.head,
            token="store-away",
            known=NOW,
        )
        v = self.e.snapshot(Horizon(NOW, NOW))
        candidate = suggest(v, EVENT, "周六改到六点", focus="old").candidates[0]
        self.assertEqual(candidate.affected, ("child",))
        self.assertEqual(candidate.unreadable, ("safe",))
        self.assertIn("safe", v.readable())
        confirm(
            self.e,
            expected=v.head,
            token="shift",
            now=NOW,
            event=EVENT,
            message="周六改到六点",
            target="old",
            fingerprint=candidate.fingerprint,
            title="闭馆时间",
            body="六点",
        )
        after = self.e.snapshot(Horizon(NOW, NOW))
        self.assertIn("safe", after.ready)
        self.assertNotIn("safe", after.readable())
        self.assertNotIn("child", after.ready)
