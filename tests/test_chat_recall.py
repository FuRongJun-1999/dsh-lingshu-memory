"""只用构造的小窗口验收，调用时不需要服务、密钥或历表。"""

from datetime import date, datetime, timedelta
import unittest

from lingshu.plugins.answer_review import Turn
from lingshu.plugins.chat_dates import cues
from lingshu.plugins.chat_recall import Conversation, Recall

KEY = "reader:one/version:4"
WHEN = "2026-01-01T11:00:00-05:00"
NOW = datetime.fromisoformat("2026-01-02T09:00:00-05:00")
APPOINTMENT = Turn(11, WHEN, "提醒我明天上午去星桥面试，别忘了。", "我会提醒你。")
HELLO = "早安，刚起床。"


def opened(*rows, lunar=None):
    """功能名：建立单个窗口。适用条件：同一版本的虚构原话。子功能：追加历史。不适用条件：不导入个人内容。"""
    stream = Conversation(KEY, lunar=lunar)
    stream.extend(KEY, rows)
    return stream


class DateCues(unittest.TestCase):
    def test_history_in_another_sentence(self):
        """功能名：限定历史修饰范围。适用条件：下一句明确要求相对日期提醒。
        子功能：查原文位置、到期调阅、旧日期和取消。不适用条件：不推断隐含的约定。
        """
        origin = date(2026, 1, 1)
        for prefix, request, phrase, day in (
            ("上星期五出差。", "提醒我明天去面试。", "明天", 2),
            ("去年出差！", "明天提醒我去面试。", "明天", 2),
            ("前年出差；", "提醒我下周一还书。", "下周一", 5),
            ("我生日按农历。\n", "提醒我三天后还书。", "三天后", 4),
        ):
            with self.subTest(prefix=prefix):
                text = prefix + request
                (hint,) = cues(text, origin)
                self.assertEqual(
                    (hint.start, hint.phrase, hint.on),
                    (text.index(phrase), phrase, date(2026, 1, day)),
                )
        text = "上星期五出差。" + APPOINTMENT.user
        chat = opened(Turn(11, WHEN, text, APPOINTMENT.assistant))
        for dates_only in (False, True):
            result = chat.review(KEY, HELLO, now=NOW, dates_only=dates_only)
            (item,) = result.reminders
            self.assertEqual((item.turn, item.hint.on), (11, NOW.date()))
            self.assertIn(text, result.prompt)
        for text in (
            "去年1月2日去面试。提醒我上星期五的事。",
            "去年出差。提醒我明天去面试的事取消了。",
            "上星期五出差。明天不用提醒我面试。",
            "我生日按农历。提醒我八月十五去聚餐。",
            "她去年说过。她说“提醒我明天面试”。",
            "去年出差。比如提醒我明天去取书。",
            "去年出差。我妈让我提醒我爸明天去面试。",
            "去年出差。提醒我明天去面试？",
            "上星期五出差。并未说提醒我明天去面试。",
            "上星期出差。假如提醒我明天去面试呢？",
            "去年消息里写着“好。提醒我明天去面试。”",
        ):
            with self.subTest(text=text):
                self.assertFalse(cues(text, origin))

    def test_arrival_is_not_an_interval(self):
        """功能名：复核“到”字后的动作。适用条件：直接要求相对日期提醒。
        子功能：核对时标位置、按日调阅与取消。不适用条件：不改变提醒门槛。
        """
        for text, phrase, day in (
            ("提醒我明天到医院复查。", "明天", 2),
            ("请提醒我明天到期续费", "明天", 2),
            ("请你提醒我后天到站。", "后天", 3),
            ("提醒我下周一到车站接妹妹。", "下周一", 5),
            ("提醒我三天后到图书馆还书。", "三天后", 4),
        ):
            with self.subTest(text=text):
                chat = opened(Turn(11, WHEN, text))
                now = NOW.replace(day=day)
                msg = chat.review(KEY, HELLO, now=now, dates_only=True)
                (item,) = msg.reminders
                self.assertEqual((item.turn, item.hint.on), (11, now.date()))
                self.assertEqual(
                    (item.hint.phrase, item.hint.start), (phrase, text.index(phrase))
                )
                self.assertIn(text, msg.prompt)
        # 接人有日期，强度不足时依然不主动调阅。
        pickup = "提醒我明天到车站接妹妹。"
        self.assertEqual([m.on for m in cues(pickup, date(2026, 1, 1))], [NOW.date()])
        self.assertFalse(
            opened(Turn(11, WHEN, pickup)).review(KEY, HELLO, now=NOW).reminders
        )
        chat = opened(Turn(11, WHEN, "提醒我明天到医院复查。"))
        self.assertFalse(chat.lookup("other", HELLO, now=NOW).prompt)
        chat.extend(KEY, (Turn(13, WHEN, "医院复查取消了。"),))
        self.assertFalse(chat.lookup(KEY, HELLO, now=NOW).reminders)

    def test_do_not_guess_range_start(self):
        """功能名：保留区间过滤。适用条件：相对时标紧跟到或至。
        子功能：区分区间起点、末尾、引文、假设、否认与转述。不适用条件：不替代历法换算。
        """
        origin = date(2026, 1, 1)
        for text in (
            "提醒我明天到后天到医院复查。",
            "提醒我明天至周日值班。",
            "提醒我明天到期末都要还书。",
            "提醒我明天到下个月复诊。",
            "提醒我明天到站台等通知。",
            "提醒我明天到车站接谁？",
            "提醒我明天到期吗？",
            "提醒我明天到医院复查，后来取消了。",
            "如果提醒我明天到站。",
            "别提醒我明天到医院复查。",
            "她说：提醒我明天到站。",
            "她写着“好。提醒我明天到站。”",
            "这只是假设。提醒我明天到站。",
            "上星期五搬家。提醒我明天到车站接妹妹。",
            "她说              提醒我明天到期。",
        ):
            with self.subTest(text=text):
                self.assertNotIn("明天", [m.phrase for m in cues(text, origin)])
        self.assertEqual(
            [m.on for m in cues("提醒我明天到后天值班。", origin)],
            [date(2026, 1, 3)],
        )

    def test_explicit_calendar_offsets(self):
        """功能名：日期偏移。适用条件：公历。子功能：跨年、历史排除和改期。不适用条件：不猜农历。"""
        origin = date(2026, 1, 1)
        for phrase, expected in (
            ("明年12月5日", date(2027, 12, 5)),
            ("后年2月29日", date(2028, 2, 29)),
            ("下下个月5号", date(2026, 3, 5)),
            ("下下月底", date(2026, 3, 31)),
        ):
            self.assertEqual(
                [m.on for m in cues("提醒我" + phrase + "去面试", origin)], [expected]
            )
        for old in ("上个月15号", "上月15号", "去年12月5日", "下下个月32号"):
            self.assertFalse(cues("提醒我" + old + "定的面试", origin))
        moved = Turn(15, WHEN, "星桥面试取消了，改到1月4号提醒我别忘了。")
        chat = opened(APPOINTMENT, moved)
        self.assertFalse(chat.review(KEY, HELLO, now=NOW).reminders)
        self.assertTrue(chat.review(KEY, HELLO, now=NOW + timedelta(days=2)).reminders)
        self.assertEqual(
            [m.on for m in cues("原定1月2号取消了，改到1月4号提醒我", origin)],
            [date(2026, 1, 4)],
        )
        for verb in ("换到", "提前到", "改期到", "约到"):
            self.assertEqual(
                [m.on for m in cues(f"取消原约，{verb}1月4号提醒我复查", origin)],
                [date(2026, 1, 4)],
                verb,
            )
        self.assertFalse(cues(moved.user + "后来又取消了", origin))
        self.assertFalse(cues("提醒我下下下周五去面试", origin))
        self.assertFalse(cues("提醒我下下下个月5号去面试", origin))

    def test_reschedule_target_and_unrelated_verbs(self):
        """功能名：区分改期和无关动词。适用条件：同一轮原话有日期和改动说明。
        子功能：对照明确新日期、改动地点、预约状态、相邻独立事项和否认改期。
        不适用条件：不根据无日期的指代补全新约。
        """
        origin = date(2026, 1, 1)
        for text, days in (
            ("原定1月2号，改期到1月4号提醒我", [4]),
            ("原定1月2号，改到 1月5号提醒我", [5]),
            ("1月5号的复查提前到1月4号，提醒我", [4]),
            ("1月2号查账，1月4号面试换到1月5号", [2, 5]),
            ("1月2号开会。换到1月5号复查，提醒我", [2, 5]),
            ("明天提醒我确认是否约到了医生", [2]),
            ("明天提醒我预约到期续办", [2]),
            ("1月2号开会，教材提前到货", [2]),
            ("明天提醒我把座位换到门口", [2]),
            ("明天提醒我确认能否约到下周三", [2]),
            ("1月2号的面试改到下周再说，提醒我", []),
            ("1月2号签字，另约到1月3号见面", [2, 3]),
            ("1月2号的复查不改期到1月5号", [2]),
            ("原定1月2号，没改期到1月4号", [2]),
            ("原定1月2号，不改到1月4号", [2]),
            ("明天提醒我确认是否能预约到下周五", [2]),
            ("1月3号签字，不允许改到1月4号", [3]),
            ("1月3号签字，改为1月4号", [4]),
            ("取消原约，没有约到明天提醒我复查", []),
            ("取消原约，别再约到明天提醒我", []),
            ("取消原约，改约到明天又取消了", []),
        ):
            with self.subTest(text=text):
                self.assertEqual(
                    [m.on for m in cues(text, origin)],
                    [date(2026, 1, d) for d in days],
                )

    def test_refused_or_questioned_moves(self):
        """功能名：保留没有明确改期的原约。适用条件：已知原日，另有直接拒绝或问句。
        子功能：对照同轮和后续轮，分别核对两个日期，限定疑问范围。
        不适用条件：不判定隐含语气或远处的指代。
        """
        origin = date(2026, 1, 1)
        for change in (
            "拒绝改到1月4号",
            "不应该改到1月4号",
            "不可能改到1月4号",
            "拒绝改期",
            "改期了吗",
            "别再提前到1月4号",
            "不要提前到1月4号",
            "不愿意改期到1月4号",
            "切勿改到1月4号",
            "勿改到1月4号",
            "改到1月4号了吗？",
            "改期到1月4号吗",
            "改到1月4号？",
            "换到1月4号下午可以吗？",
        ):
            with self.subTest(change=change):
                text = f"原定1月2号开会，{change}，提醒我"
                self.assertEqual([m.on.day for m in cues(text, origin)], [2])
                chat = opened(APPOINTMENT, Turn(16, WHEN, "星桥面试" + change))
                old = chat.review(KEY, HELLO, now=NOW)
                self.assertEqual([m.turn for m in old.reminders], [11])
                self.assertFalse(
                    chat.review(KEY, HELLO, now=NOW + timedelta(days=2)).reminders
                )
        confirmed = "原定1月2号开会，已改到1月4号。你能提醒我吗？"
        self.assertEqual([m.on.day for m in cues(confirmed, origin)], [4])

    def test_moved_reminder_reaches_the_new_day_only(self):
        """功能名：检查日期进入提醒的实际路径。适用条件：同一事项由原轮改期。
        子功能：问候时核对旧日沉默和新日原件，逐种验证改期动词。
        不适用条件：不对外发送通知。
        """
        for verb in ("挪到", "换到", "提前到", "改期到", "约到", "改为", "延到"):
            with self.subTest(verb=verb):
                change = Turn(16, WHEN, f"星桥面试{verb} 1月4号提醒我复查。")
                chat = opened(APPOINTMENT, change)
                self.assertFalse(chat.review(KEY, HELLO, now=NOW).reminders)
                new = chat.review(KEY, HELLO, now=NOW + timedelta(days=2))
                self.assertEqual([m.turn for m in new.reminders], [16])

    def test_unconfirmed_move_keeps_the_original_reminder(self):
        """功能名：核对未改期的旧约。适用条件：相邻轮提及同一场面试。
        子功能：否定、询问和无关动词均保留原日的提醒，不新增第二个提醒。
        不适用条件：不代替用户判断外部预约是否生效。
        """
        for note in (
            "没约到1月4号",
            "不能改期到1月4号",
            "不改到1月4号",
            "不允许改到1月4号",
            "是否能预约到1月4号",
            "能否换到1月4号",
            "教材提前到货了",
        ):
            with self.subTest(note=note):
                chat = opened(APPOINTMENT, Turn(16, WHEN, "星桥面试" + note))
                old = chat.review(KEY, HELLO, now=NOW)
                self.assertEqual([m.turn for m in old.reminders], [11])
                self.assertFalse(
                    chat.review(KEY, HELLO, now=NOW + timedelta(days=2)).reminders
                )

    def test_calendar(self):
        """功能名：核实中文时标。适用条件：周日且接近年底。子功能：对照独立算出的日期和原文位置。不适用条件：不处理时区数据库。"""
        origin = date(2026, 12, 27)
        for phrase, expected in (
            ("明天", "2026-12-28"),
            ("大后天", "2026-12-30"),
            ("3日后", "2026-12-30"),
            ("三天之后", "2026-12-30"),
            ("下周二", "2026-12-29"),
            ("下下周日", "2027-01-10"),
            ("月底", "2026-12-31"),
            ("下个月底", "2027-01-31"),
            ("一月三日", "2027-01-03"),
            ("2027年1月3日", "2027-01-03"),
            ("2027-01-03", "2027-01-03"),
            ("元旦前两天", "2026-12-30"),
        ):
            with self.subTest(phrase=phrase):
                message = f"✉ 提醒我{phrase}去面试"
                (m,) = cues(message, origin)
                self.assertEqual(
                    (m.start, m.phrase, m.on),
                    (message.index(phrase), phrase, date.fromisoformat(expected)),
                )
        (leap,) = cues("提醒我下个月底去学校", date(2028, 1, 23))
        self.assertEqual(leap.on, date(2028, 2, 29))

    def test_invalid_or_non_dates(self):
        """功能名：排除明显歧义。适用条件：线路、历史、无效日期、范围和已取消约定。子功能：检查局部重叠。不适用条件：不保证识别各种口语。"""
        origin = date(2026, 1, 1)
        for text in (
            "15号线",
            "明后天",
            "今年2月30日",
            "2026-13-07",
            "上周五",
            "五一二三",
            "提醒我3号取件的事取消了",
            "昨天",
        ):
            with self.subTest(text=text):
                self.assertEqual(cues(text, origin), ())
        (fri,) = cues("提醒我周五一起去图书馆", origin)
        self.assertEqual((fri.phrase, fri.on), ("周五", date(2026, 1, 2)))
        self.assertEqual(cues("我没说具体日期", origin, "我会提醒你明天出发"), ())

    def test_host_calendar(self):
        """功能名：农历换算契约。适用条件：传入宿主模拟历表。子功能：检查缺省、错误类型、无该日和原词。不适用条件：不验证真实历书。"""
        origin = date(2026, 9, 1)

        def convert(year, month, day):
            """功能名：返回模拟日期。适用条件：唯一的合成月日。子功能：拒绝其他输入。不适用条件：非真实历法。"""
            if (year, month, day) == (2026, 8, 15):
                return date(2026, 9, 28)
            return None

        msg = "提醒我农历八月十五送书"
        self.assertEqual(cues(msg, origin), ())
        (note,) = cues(msg, origin, calendar=convert)
        self.assertEqual((note.phrase, note.on), ("农历八月十五", date(2026, 9, 28)))
        self.assertEqual(
            cues("提醒我中秋节去看展", origin, calendar=lambda *_: NOW), ()
        )
        with self.assertRaises(ValueError):
            cues(msg, origin, calendar=42)
        with self.assertRaises(ValueError):
            cues(msg, NOW)

    def test_malformed_and_bounded(self):
        """功能名：拒收不可用时标。适用条件：日历年份与输入长度有界。子功能：覆盖错误类型和长度。不适用条件：不为宿主截短原话。"""
        for value in (b"x", 0, "好" * 3201):
            with self.assertRaises(ValueError):
                cues(value, NOW.date())
        for year in (1899, 2200):
            with self.assertRaises(ValueError):
                cues("明天", date(year, 1, 1))
        self.assertFalse(cues("提醒我2029-01-01上课", NOW.date()))


class Window(unittest.TestCase):
    def test_calendar_privacy(self):
        """功能名：日期材料边界。适用条件：独立日期和查证。子功能：阻止保密原轮、相邻和近期带回。不适用条件：不替代身份核验。"""
        secret = Turn(10, WHEN, "早安，保密，提醒我明天星桥面试。", "我会提醒你。")
        extra = Turn(12, WHEN, "星桥如何？", "保密。")
        for rows in ((secret,), (secret, APPOINTMENT, extra)):
            chat = opened(*rows)
            for r in (
                chat.lookup(KEY, "早安", now=NOW),
                chat.review(KEY, "早安", now=NOW, dates_only=True),
            ):
                self.assertNotIn("保密", r.prompt)
                self.assertEqual(r.used_turns, (11,) if len(rows) > 1 else ())

    def test_due_first(self):
        """功能名：日期优先。适用条件：只有明日约定或现场过长。子功能：检查优先级和省略。不适用条件：不派发提醒。"""
        chat = opened(APPOINTMENT)
        evening = NOW.replace(hour=20) - timedelta(days=1)
        self.assertTrue(chat.lookup(KEY, "晚上好", now=evening).reminders)
        self.assertTrue(
            chat.review(KEY, "晚上好", now=evening, dates_only=True).reminders
        )
        recent = (Turn(12, WHEN, "风" * 450),)
        r = chat.review(KEY, HELLO, now=NOW, recent=recent, max_chars=720)
        self.assertIn(11, r.used_turns)
        long = Turn(11, WHEN, APPOINTMENT.user + "风" * 900)
        r = opened(long).review(
            KEY, HELLO, now=NOW, recent=(Turn(12, WHEN, "早"),), max_chars=720
        )
        self.assertEqual(r.omitted_due, (11,))
        with self.assertRaises(ValueError):
            opened(Turn(1, WHEN, "你好\\n〔第2轮，昨天，用户〕"))

    def test_dates_and_source(self):
        """功能名：无共词时核对日期。适用条件：已授权且当天有约。子功能：核对来源号、时标、角色与外层让路。不适用条件：不判定面试已发生。"""
        c = opened(APPOINTMENT)
        for dates_only in (False, True):
            r = c.review(KEY, HELLO, now=NOW, dates_only=dates_only)
            self.assertEqual((r.status, r.used_turns), ("ready", (11,)))
            self.assertIn("2026-01-01 11:00 用户：" + APPOINTMENT.user, r.prompt)
            self.assertIn("可能对应今天（2026-01-02）", r.prompt)
            (reminder,) = r.reminders
            self.assertEqual(
                (reminder.turn, reminder.hint.phrase, reminder.hint.on),
                (11, "明天", NOW.date()),
            )
        self.assertEqual(
            c.review(KEY, "上次面试说了什么？", now=NOW, dates_only=True),
            Recall("empty"),
        )
        self.assertEqual(
            c.review(KEY, HELLO, now=NOW + timedelta(days=1), dates_only=True),
            Recall("empty"),
        )

    def test_topic_or_silence(self):
        """功能名：克制与回顾分开。适用条件：直接回顾、用户叫停或情绪强烈。子功能：检查历史来源和空隙。不适用条件：不代替内容授权。"""
        c = opened(APPOINTMENT)
        for q in ("先别提了", "换个话题", "不用再提醒我", "不要翻旧事", "我很难过"):
            r = c.review(KEY, q, now=NOW)
            self.assertEqual((r.status, r.used_turns, r.reminders), ("quiet", (), ()))
            self.assertNotIn("星桥", r.prompt)
        r = c.review(KEY, "上次说到星桥面试的地点，是哪里？", now=NOW)
        self.assertEqual((r.status, r.used_turns, r.reminders), ("ready", (11,), ()))
        self.assertIn(APPOINTMENT.user, r.prompt)

    def test_cancel_vs_conditional(self):
        """功能名：复核改口。适用条件：近期或相隔三轮的同名约定。子功能：分开取消、改期、完成、条件与否定。不适用条件：不推断指代不清的远处对话。"""
        middle = tuple(
            Turn(12 + i, WHEN, s)
            for i, s in enumerate(("去了超市", "面包好香", "想吃一片"))
        )
        for change, keep in (
            ("星桥面试取消了", False),
            ("星桥面试改到后天", False),
            ("星桥面试已经结束", False),
            ("星桥面试没有取消", True),
            ("如果下雨星桥面试就不去了", True),
            ("电影票退掉了", True),
        ):
            with self.subTest(change=change):
                c = opened(APPOINTMENT, *middle, Turn(55, WHEN, change))
                r = c.review(KEY, HELLO, now=NOW)
                self.assertEqual(bool(r.reminders), keep)
        c = opened(APPOINTMENT, Turn(22, WHEN, "不用了，取消了。"))
        self.assertFalse(c.review(KEY, HELLO, now=NOW).reminders)

    def test_time_boundaries(self):
        """功能名：按宿主当地日期取材。适用条件：目标日、晚间或更换偏移。子功能：校验提前、过期及时间旅行。不适用条件：不推断跨夏令时的同一地点。"""
        c = opened(APPOINTMENT)
        self.assertFalse(c.review(KEY, HELLO, now=NOW - timedelta(hours=19)).reminders)
        t = NOW.astimezone(datetime.fromisoformat("2026-01-02T22:00:00+08:00").tzinfo)
        self.assertFalse(c.review(KEY, HELLO, now=t).reminders)
        with self.assertRaises(ValueError):
            c.review(KEY, HELLO, now=NOW - timedelta(days=1))
        with self.assertRaises(ValueError):
            c.review(KEY, HELLO, now=NOW.replace(tzinfo=None))
        c = opened(Turn(4, WHEN, "提醒我1月2日交报名表，1月3日去面试。"))
        r = c.review(KEY, "今天有什么安排？", now=NOW.replace(hour=20))
        self.assertEqual([m.hint.on for m in r.reminders], [NOW.date()])

    def test_invalid_binding(self):
        """功能名：避免不同窗口复用。适用条件：宿主绑定变化。子功能：检查读写失败与空绑定。不适用条件：不认证调用方。"""
        c = opened(APPOINTMENT)
        self.assertEqual(c.review("another", HELLO, now=NOW), Recall("stale"))
        with self.assertRaises(ValueError):
            c.extend("another", (Turn(17, WHEN, "取消了"),))
        self.assertTrue(c.review(KEY, HELLO, now=NOW).reminders)
        for value in (False, "", " \t", "x" * 513):
            with self.assertRaises(ValueError):
                Conversation(value)
        with self.assertRaises(ValueError):
            Conversation(KEY, lunar=True)

    def test_tail_and_rewind(self):
        """功能名：仅在本次续写内使用现场对话。适用条件：宿主保留同一历史截点。子功能：核对角色和多次回放。不适用条件：不将临时尾段写入长期库。"""
        c = opened(APPOINTMENT)
        before = c.review(KEY, HELLO, now=NOW)
        resume = (
            Turn(
                100,
                NOW.isoformat(),
                "星桥面试取消了，今天准备画纸鸢。",
                "我答：彩纸收好啦。",
            ),
        )
        for _ in range(3):
            r = c.review(KEY, HELLO, now=NOW, recent=resume)
            self.assertFalse(r.reminders)
            self.assertIn(100, r.used_turns)
            self.assertIn("画纸鸢", r.prompt)
            self.assertIn("我答：我答：彩纸收好啦。", r.prompt)
            self.assertEqual(c.review(KEY, HELLO, now=NOW), before)
        # 暂用的轮号应当已经释放。
        c.extend(KEY, (Turn(100, NOW.isoformat(), "好"),))
        self.assertNotIn("纸鸢", c.review(KEY, "纸鸢在哪里？", now=NOW).prompt)

    def test_atomic_extension(self):
        """功能名：批次全收或回退。适用条件：后半批不合法。子功能：时标、轮号和倒排同步回退。不适用条件：不模拟进程崩溃。"""
        c = opened()
        for bad in (
            Turn(11, WHEN, "重复"),
            Turn(12, "2026-01-01T15:59:00Z", "倒序"),
            Turn(12, "2026-01-01T17:00:00", "缺时区"),
            Turn(12, WHEN, ""),
            Turn(12, WHEN, "字" * 3201),
            Turn(12, WHEN, "【请核对日期】"),
            Turn(12, WHEN, "旧句\n我答：另一句"),
            Turn(12, WHEN, "2026-01-01 21:00 用户：谁？"),
            Turn(12, WHEN, "嗯", "我答：好\n我答：又一个"),
            Turn(12, WHEN, "嗯", "【相关背景】"),
            Turn(12, WHEN, "〔7·旧日〕"),
            Turn(True, WHEN, "非法编号"),
        ):
            with self.subTest(turn=bad.turn):
                with self.assertRaises(ValueError):
                    c.extend(KEY, (APPOINTMENT, bad))
                self.assertEqual(c.review(KEY, HELLO, now=NOW), Recall("empty"))
        c.extend(KEY, (APPOINTMENT,))
        self.assertEqual(
            c.review(KEY, HELLO, now=NOW),
            opened(APPOINTMENT).review(KEY, HELLO, now=NOW),
        )

    def test_failed_tail(self):
        """功能名：现场校验失败也要回退。适用条件：续写包含未来消息或未授权格式。子功能：检查下一次查询与原窗口一致。不适用条件：不改动历史原件。"""
        c = opened(APPOINTMENT)
        before = c.review(KEY, HELLO, now=NOW)
        future = (NOW + timedelta(seconds=1)).isoformat()
        for bad in (
            Turn(24, future, "下一秒"),
            Turn(23, WHEN, "重复了"),
            Turn(24, WHEN, "助手：a"),
        ):
            with self.assertRaises(ValueError):
                c.review(
                    KEY, HELLO, now=NOW, recent=(Turn(23, WHEN, "星桥面试取消了"), bad)
                )
            self.assertEqual(c.review(KEY, HELLO, now=NOW), before)

    def test_budget(self):
        """功能名：按实际字符限额交付。适用条件：原文和提示均计数。子功能：核查零预算、缺位、来源和日期一起取舍。不适用条件：不换算成模型词元。"""
        c = opened(APPOINTMENT)
        for dates_only in (False, True):
            for cap in (0, 10, 80, 199, 300, 540, 3200):
                r = c.review(KEY, HELLO, now=NOW, max_chars=cap, dates_only=dates_only)
                self.assertLessEqual(len(r.prompt), cap)
                if r.status == "ready":
                    self.assertEqual(r.used_turns, (11,))
                    self.assertIn(APPOINTMENT.user, r.prompt)
                    self.assertEqual([m.turn for m in r.reminders], [11])
                else:
                    self.assertEqual(r, Recall("budget"))
        long = Turn(201, NOW.isoformat(), "红" * 3000)
        r = c.review(KEY, "换个话题", now=NOW, recent=(long,))
        self.assertEqual(r, Recall("budget"))
        recent = (long, Turn(203, NOW.isoformat(), "画纸鸢"))
        r = c.review(KEY, "换个话题", now=NOW, recent=recent)
        self.assertEqual((r.used_turns, r.omitted_recent), ((203,), (201,)))
        self.assertNotIn("星桥", r.prompt)

    def test_reject_bad_shape(self):
        """功能名：审核调用契约。适用条件：畸形问题、现场或预算。子功能：区分调用错误和缺资料。不适用条件：不做隐式类型转换。"""
        c = opened()
        for args in (
            {"max_chars": True},
            {"max_chars": 3201},
            {"max_chars": -1},
            {"dates_only": 1},
            {"recent": []},
            {"recent": (APPOINTMENT,) * 9},
            {"recent": (APPOINTMENT,), "dates_only": True},
        ):
            with self.assertRaises(ValueError):
                c.review(KEY, HELLO, now=NOW, **args)
        for q in ("", " ", "问" * 3201, None):
            with self.assertRaises(ValueError):
                c.review(KEY, q, now=NOW)
        with self.assertRaises(ValueError):
            c.extend(KEY, [APPOINTMENT])

    def test_multi_turn_origin(self):
        """功能名：从原话误差中找回关联轮。适用条件：有大段无关历史、句间补充和当前问法。子功能：核查预算、回放和跳号。不适用条件：不将共词认作同一事件。"""
        unrelated = tuple(Turn(2 * i, WHEN, "院里又开花了。") for i in range(1, 16))
        base = Turn(77, WHEN, "彩虹风筝的尾巴定了三根丝带。")
        edit = Turn(82, WHEN, "不对，彩虹风筝改成两根丝带。")
        c = opened(*unrelated, base, edit)
        r = c.review(KEY, "之前的彩虹风筝有几根丝带？", now=NOW)
        self.assertEqual(r.status, "ready")
        self.assertTrue({77, 82} <= set(r.used_turns))
        self.assertEqual(tuple(sorted(set(r.used_turns))), r.used_turns)
        self.assertLess(r.prompt.index(base.user), r.prompt.index(edit.user))
        self.assertFalse(r.reminders)

    def test_blank_calendar_and_failing_converter(self):
        """功能名：空日历时仍可查话题。适用条件：可选日历提供者异常。子功能：检查异常后窗口可重用。不适用条件：不解决第三方换算错误。"""

        def fail(y, m, d):
            """功能名：模拟历表错误。适用条件：可选换算。子功能：中止写入。不适用条件：不产生日期。"""
            raise RuntimeError("offline")

        c = opened(lunar=fail)
        with self.assertRaises(RuntimeError):
            c.extend(KEY, (APPOINTMENT, Turn(14, WHEN, "提醒我端午节还书")))
        self.assertEqual(c.review(KEY, HELLO, now=NOW), Recall("empty"))
        c.extend(KEY, (Turn(9, NOW.isoformat(), "雨天记得去门口拿蓝伞。"),))
        r = c.review(KEY, "今天下雨怎么办？", now=NOW)
        self.assertEqual((r.status, r.used_turns, r.reminders), ("ready", (9,), ()))
        self.assertIn("蓝伞", r.prompt)

    def test_reschedule(self):
        """功能名：用改期原话替代旧约。适用条件：用同一事项名明确给出新日期。子功能：旧日免打扰，新日回查新来源。不适用条件：不代替提醒服务。"""
        change = Turn(28, WHEN, "星桥面试改到1月4号了，提醒我别忘了")
        c = opened(APPOINTMENT, change)
        self.assertFalse(c.review(KEY, HELLO, now=NOW).reminders)
        r = c.review(KEY, HELLO, now=NOW + timedelta(days=2))
        (event,) = r.reminders
        self.assertEqual((event.turn, event.hint.on), (28, date(2026, 1, 4)))
        self.assertIn(change.user, r.prompt)
        for negative in ("星桥面试不用取消", "星桥面试没有取消"):
            c = opened(APPOINTMENT, Turn(28, WHEN, negative))
            self.assertTrue(c.review(KEY, HELLO, now=NOW).reminders)

    def test_familiar_names_and_negation(self):
        """功能名：借用已有同义词表。适用条件：当前提问无直接命中。子功能：分开改写、否定和人名。不适用条件：不把词面推断写回原文。"""
        at = NOW + timedelta(days=6)
        for source, question in (
            ("雨天拿蓝伞。", "今天要下雨，怎么办？"),
            ("停电要先关闭投影仪", "断电了怎么办？"),
            ("断网了就用离线表格", "网络中断怎么办？"),
            ("报销凭证在第二格", "报账怎么办？"),
        ):
            c = opened(Turn(71, WHEN, source))
            r = c.review(KEY, question, now=at)
            self.assertEqual(r.used_turns, (71,))
            self.assertIn(source, r.prompt)
            self.assertFalse(r.reminders)
        c = opened(Turn(71, WHEN, "雨天拿蓝伞。"))
        for q in ("肯定不会下雨，怎么办？", "小雨的名字叫什么？"):
            self.assertFalse(c.review(KEY, q, now=at).used_turns)

    def test_missing_and_replaced_turns(self):
        """功能名：编号有空洞时精确回放。适用条件：缩短过的可见历史。子功能：检查按外部号返回、时间相同和按前缀分批建索引。不适用条件：不从空洞推断删除。"""
        rows = (
            Turn(3, WHEN, "今天去取风筝。"),
            APPOINTMENT,
            Turn(300, WHEN, "等了一阵子。"),
        )
        a = opened(*rows)
        b = opened()
        for row in rows:
            b.extend(KEY, (row,))
        for q in (HELLO, "哪天去星桥面试？", "刚才说到什么？", "换个话题"):
            main = a.review(KEY, q, now=NOW)
            self.assertEqual(main, b.review(KEY, q, now=NOW))
            self.assertLessEqual(set(main.used_turns), {3, 11, 300})
            self.assertLessEqual({x.turn for x in main.reminders}, set(main.used_turns))

    def test_calendar_reentry(self):
        """功能名：避免嵌套修改。适用条件：宿主提供的历表可能回调窗口。子功能：中止递归、回退和重新读取。不适用条件：不承诺并发共享。"""

        def recurse(y, m, d):
            """功能名：模拟嵌套调用。适用条件：模拟日期提供器。子功能：再次尝试写入。不适用条件：无有效日历结果。"""
            stream.extend(KEY, (APPOINTMENT,))

        stream = opened(lunar=recurse)
        with self.assertRaises(RuntimeError):
            stream.extend(KEY, (Turn(1, WHEN, "中秋节提醒我去看展"),))
        self.assertEqual(stream.review(KEY, HELLO, now=NOW), Recall("empty"))
