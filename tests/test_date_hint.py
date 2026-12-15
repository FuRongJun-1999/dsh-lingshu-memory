"""Dates are candidates for review, with independent calendar examples."""

import calendar
import unittest
from datetime import UTC, date, datetime, timedelta

from framework.date_hint import CalendarMark, Possibility, date_hint

START = date(2028, 2, 27)  # Sunday
LAUNCH = CalendarMark("开幕日", date(2028, 3, 1), "schedule-v2")


class DateHintTest(unittest.TestCase):
    def one(self, phrase, expected, *, origin=START, marks=(), approx=False):
        hint = date_hint(phrase, origin, marks=marks)
        self.assertEqual((hint.spoken_on, hint.phrase), (origin, phrase))
        self.assertEqual(hint.status, "approximate" if approx else "candidate")
        self.assertEqual(len(hint.options), 1)
        target = hint.options[0]
        self.assertEqual((target.on, target.approximate), (expected, approx))
        return target

    def test_future_is_relative_to_the_speaker(self):
        for term in ("明天", "明早", "明晚", "一天后", "1天后", "下周一", "下个星期一"):
            self.assertIsNone(self.one(term, date(2028, 2, 28)).basis)
        for term in ("后天", "两天后", "2天后", "下礼拜二", "下个周二"):
            self.one(term, date(2028, 2, 29))
        self.one("大后天", date(2028, 3, 1))
        self.one("下周天", date(2028, 3, 5))
        self.one("本周日", START, origin=date(2028, 2, 26))
        for term in ("本周一", "这星期天", "这周六"):
            self.assertEqual(date_hint(term, START).status, "outside")

    def test_month_end_is_not_an_exact_order(self):
        self.one("月底", date(2028, 2, 29), approx=True)
        self.one("这个月末", date(2028, 2, 29), approx=True)
        self.one("本月最后一天", date(2028, 2, 29))
        self.one("下月底", date(2028, 3, 31), approx=True)
        self.one("下个月最后一天", date(2029, 1, 31), origin=date(2028, 12, 31))
        self.assertEqual(date_hint("月底", date(2028, 2, 29)).status, "outside")

    def test_count_only_the_arithmetic_interpretation_of_an_interval(self):
        t = self.one("开幕日前两天", date(2028, 2, 28), marks=(LAUNCH,), approx=True)
        self.assertEqual(t.basis, LAUNCH)
        self.one("开幕日后第三天", date(2028, 3, 4), marks=(LAUNCH,))
        self.one(
            "开幕日前第十天",
            date(2028, 2, 20),
            marks=(LAUNCH,),
            origin=date(2028, 2, 1),
        )
        self.one("开幕日", LAUNCH.on, marks=(LAUNCH,))
        self.assertEqual(date_hint("开幕日", START).status, "unresolved")
        self.assertEqual(date_hint("开幕日后第三天", START).options, ())

    def test_distinguish_agreement_conflict_and_missing_reference(self):
        alt = CalendarMark("开幕日", date(2028, 3, 2), "second")
        another = CalendarMark("开幕日", LAUNCH.on, "invitation")
        x = date_hint("开幕日", START, marks=(LAUNCH, another))
        self.assertEqual(x.status, "candidate")
        self.assertEqual(
            x.options,
            (Possibility(LAUNCH.on, LAUNCH), Possibility(another.on, another)),
        )
        y = date_hint("开幕日前一天", START, marks=(LAUNCH, alt))
        self.assertEqual(y.status, "ambiguous")
        self.assertEqual(
            {p.on for p in y.options}, {date(2028, 2, 29), date(2028, 3, 1)}
        )
        clash = CalendarMark("明早", LAUNCH.on, "other")
        self.assertEqual(date_hint("明早", START, marks=(clash,)).status, "ambiguous")

    def test_calendar_without_marks_is_not_invented(self):
        for phrase in (
            "春节",
            "农历三月十六",
            "春节前十天",
            "除夕",
            "大年初三",
            "下周",
            "5号楼",
            "每周二",
            "下周二或周三",
            "月底前后",
            "下下周六",
            "昨天",
            "不去明天",
            "明天取消",
            "0天后",
            "3670天后",
            "十十天后",
            "下周一再说",
        ):
            with self.subTest(phrase=phrase):
                self.assertEqual(date_hint(phrase, START).status, "unresolved")
        target = CalendarMark("开馆日", date(2032, 4, 5), "synthetic")
        self.assertEqual(
            self.one(
                target.label, target.on, origin=date(2032, 4, 1), marks=(target,)
            ).basis,
            target,
        )

    def test_target_not_anchor_controls_eligibility(self):
        origin = date(2027, 1, 1)
        mark = CalendarMark("年会", date(2028, 1, 4), "schedule")
        other = CalendarMark("年会", date(2026, 12, 1), "past")
        direct = CalendarMark("年会前两天", date(2027, 1, 4), "special")
        self.one(
            "年会前两天", date(2028, 1, 2), origin=origin, marks=(mark,), approx=True
        )
        self.one("年会前两天", direct.on, origin=origin, marks=(direct, other))
        self.assertEqual(date_hint("年会", origin, marks=(mark,)).status, "outside")
        self.assertEqual(date_hint("明天", date(2199, 12, 31)).status, "outside")
        self.one("366天后", date(2028, 1, 2), origin=origin)
        self.assertEqual(date_hint("367天后", origin).status, "outside")

    def test_every_weekday_and_month_boundary_in_a_four_year_cycle(self):
        for year in range(2026, 2030):
            for month in range(1, 13):
                final = calendar.monthrange(year, month)[1]
                for day in range(1, final + 1):
                    current = date(year, month, day)
                    if day < final:
                        self.one(
                            "月底",
                            date(year, month, final),
                            origin=current,
                            approx=True,
                        )
                    monday = current + timedelta(days=1)
                    while monday.weekday() != 0:
                        monday += timedelta(days=1)
                    for i, weekday in enumerate("一二三四五六日"):
                        self.one(
                            "下周" + weekday, monday + timedelta(days=i), origin=current
                        )

    def test_count_exact_numerals(self):
        for text, n in (
            ("九", 9),
            ("十", 10),
            ("十一", 11),
            ("二十", 20),
            ("三十六", 36),
            ("九十九", 99),
            ("100", 100),
        ):
            self.one(text + "天后", START + timedelta(days=n))
        for n in range(1, 367):
            self.one(f"{n}天后", START + timedelta(days=n))

    def test_only_bounded_single_phrases_and_calendar_entries(self):
        bad_time = datetime(2028, 2, 27, 12, tzinfo=UTC)
        for phrase in (None, True, ["明天"], " ", "明天\n", " 明天", "一" * 65):
            with self.assertRaises(ValueError):
                date_hint(phrase, START)
        for args in (
            ("节日", bad_time, "a"),
            ("节日", START, ""),
            ("节日", START, "bad\n"),
            ("", START, "a"),
        ):
            with self.assertRaises(ValueError):
                CalendarMark(*args)
        for marks in ([LAUNCH], (LAUNCH, 1), (LAUNCH,) * 65):
            with self.assertRaises(ValueError):
                date_hint("开幕日", START, marks=marks)
        with self.assertRaises(ValueError):
            date_hint("明早", bad_time)

    def test_only_explicit_confirmation_can_end_in_a_reminder(self):
        from framework.memory_use import (
            Field,
            Permit,
            Request,
            Snapshot,
            Support,
            agenda,
            release,
        )
        from framework.memory_view import Horizon, MemoryView, Record, Scope

        owner = Scope("demo", "author")
        candidate = date_hint("开幕日", START, marks=(LAUNCH,)).options[0]
        today = candidate.on
        horizon = Horizon(owner, today, today)
        self.assertEqual(agenda(MemoryView(horizon, ()), "show").status, "unknown")

        # The host now supplies an explicit commitment to a particular event.
        item = Record(
            "v1",
            owner,
            "confirmation",
            "show",
            "due",
            str(today),
            START,
            START,
            kind="promise",
        )
        self.assertEqual(agenda(MemoryView(horizon, (item,)), "show").status, "today")
        request = Request(owner, today, "board", "remind", frozenset({"author"}))
        message = "今天布展。"
        self.assertIsNone(release(request, Snapshot((item,), complete=True), message))
        grant = Permit(
            "board",
            "remind",
            request.audience,
            message,
            (Support(Field("show", "due", "promise"), frozenset({item})),),
            START,
            today + timedelta(days=1),
        )
        state = Snapshot((item,), (grant,), complete=True)
        self.assertEqual(release(request, state, message), message)
