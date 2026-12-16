"""Independent calendar boundaries, stable blocks and exact-source pagination."""

import unittest
from copy import deepcopy
from datetime import datetime

from lingshu.kernel import Rejected
from lingshu.plugins.life_calendar import calendar_fields, page

OLD = "2023-12-31"
NEW = "2024-01-01"
LEAP = "2024-02-29"


def row(source, day, time, topic="工作", matter="纸样"):
    # Explicit expected local dates, independent of calendar_fields.
    return {
        "day": day,
        "time": time[:5],
        "occurred": f"{day}T{time}+08:00",
        "source": source,
        "topic": topic,
        "matter": matter,
        "category": "interaction",
    }


def sources(result):
    return "".join(r["source"] for r in result["rows"])


class LifeCalendarTests(unittest.TestCase):
    def setUp(self):
        self.rows = [
            row("h", LEAP, "09:00:00"),
            row("d", NEW, "10:00:00", matter="纸样复核"),
            row("e", NEW, "10:00:00.000001"),
            row("b", OLD, "09:00:00", "读书", "借阅"),
            row("g", NEW, "22:00:00", "读书", "借阅"),
            row("f", NEW, "10:00:01"),
            row("c", NEW, "10:00:00"),
            row("a", OLD, "23:59:00"),
        ]

    def test_beijing_instant_can_cross_year_and_leap_day(self):
        self.assertEqual(
            calendar_fields(datetime.fromisoformat("2023-12-31T16:00:01.000002+00:00")),
            {
                "day": NEW,
                "time": "00:00",
                "occurred": "2024-01-01T00:00:01.000002+08:00",
            },
        )
        self.assertEqual(
            calendar_fields(datetime.fromisoformat("2024-03-01T00:59:59+09:00")),
            {"day": LEAP, "time": "23:59", "occurred": "2024-02-29T23:59:59+08:00"},
        )
        for bad in (datetime.fromisoformat(LEAP), True, LEAP):
            with self.assertRaisesRegex(Rejected, "^time$"):
                calendar_fields(bad)

    def test_ties_and_fractional_seconds_in_both_orders(self):
        expected = {
            ("day", "asc"): "abcdefgh",
            ("day", "desc"): "hfecdgab",
            ("topic", "asc"): "acdefhbg",
            ("topic", "desc"): "hfecdagb",
        }
        for (group, order), sequence in expected.items():
            for rows in (self.rows, self.rows[::-1]):
                result = page(rows, group=group, order=order)
                self.assertEqual(sources(result), sequence)
                self.assertEqual(result["topic_counts"], {"工作": 6, "读书": 2})
                self.assertIsNone(result["located"])

    def test_inclusive_dates_and_exact_names_before_paging(self):
        result = page(
            self.rows,
            since=OLD,
            through=NEW,
            topic="工作",
            matter="纸样",
            offset=1,
            limit=2,
        )
        self.assertEqual(sources(result), "ec")
        self.assertEqual(
            [result[k] for k in ("available", "total", "days", "first", "last")],
            [8, 4, 2, OLD, NEW],
        )
        self.assertEqual(result["topic_counts"], {"工作": 4})
        self.assertEqual(result["topics"], ["工作", "读书"])
        self.assertEqual(result["matters"], ["借阅", "纸样", "纸样复核"])
        self.assertTrue(result["more"])
        self.assertTrue(result["partial_start"])
        self.assertFalse(result["partial_end"])
        self.assertEqual(sources(page(self.rows, since=LEAP, through=LEAP)), "h")

    def test_partial_flags_only_split_the_same_day_and_topic(self):
        for offset, limit, expected, start, end in (
            (2, 4, "cdef", False, False),
            (3, 2, "de", True, True),
            (2, 1, "c", False, True),
            (4, 2, "ef", True, False),
            (6, 2, "gh", False, False),
        ):
            result = page(self.rows, order="asc", offset=offset, limit=limit)
            self.assertEqual(sources(result), expected)
            self.assertIs(result["partial_start"], start)
            self.assertIs(result["partial_end"], end)
            self.assertIs(result["more"], offset + limit < 8)
        # Same topic across a year boundary is still a new block.
        result = page(self.rows, group="topic", order="asc", offset=1, limit=4)
        self.assertEqual(sources(result), "cdef")
        self.assertFalse(result["partial_start"] or result["partial_end"])

    def test_anchor_uses_the_filtered_order_without_revealing_hidden_matches(self):
        result = page(
            self.rows,
            group="topic",
            order="asc",
            matter="纸样",
            locate="f",
            offset=7,
            limit=2,
        )
        self.assertIs(result["located"], True)
        self.assertEqual((result["offset"], sources(result)), (2, "ef"))
        self.assertTrue(result["partial_start"])
        self.assertFalse(result["partial_end"])
        # A filtered-out anchor is indistinguishable from an absent source.
        options = {"topic": "工作", "offset": 1, "limit": 2}
        missed = page(self.rows, locate="g", **options)
        self.assertIs(missed["located"], False)
        self.assertEqual((missed["offset"], sources(missed)), (1, "fe"))
        self.assertEqual(missed, page(self.rows, locate="absent", **options))
        first = page(self.rows, locate="h", offset=1_000_000, limit=1)
        self.assertEqual((first["offset"], sources(first)), (0, "h"))

    def test_empty_range_and_page_beyond_end_have_distinct_counts(self):
        for rows in ([], self.rows):
            result = page(rows, topic="工", locate="unknown")
            self.assertEqual(result["available"], len(rows))
            self.assertEqual((result["rows"], result["topic_counts"]), ([], {}))
            self.assertEqual(
                (result["total"], result["days"], result["first"], result["last"]),
                (0, 0, None, None),
            )
            self.assertFalse(result["located"])
        end = page(self.rows, offset=1_000_000, limit=100)
        self.assertEqual((end["rows"], end["total"], end["days"]), ([], 8, 3))
        self.assertEqual((end["first"], end["last"]), (OLD, LEAP))
        self.assertFalse(end["more"] or end["partial_start"] or end["partial_end"])

    def test_does_not_copy_text_or_alias_mutable_metadata(self):
        self.rows[0].update(body="原文", utterance="口述", tags=["登记"])
        original = deepcopy(self.rows)
        result = page(self.rows, limit=1)
        (first,) = result["rows"]
        self.assertNotIn("body", first)
        self.assertNotIn("utterance", first)
        first["tags"].append("后改")
        first["matter"] = "另一个事项"
        self.assertEqual(self.rows, original)

    def test_rejects_non_calendar_dates_and_bad_arguments(self):
        for value in (
            "2023-02-29",
            "2024-02-30",
            "2024-1-01",
            "20240101",
            "2024-W01-1",
            "2024-01-01 ",
            False,
            1,
        ):
            for name in ("since", "through"):
                with self.assertRaisesRegex(Rejected, "^date$"):
                    page([], **{name: value})
        with self.assertRaisesRegex(Rejected, "^date$"):
            page([], since=NEW, through=OLD)
        for name, values, reason in (
            ("offset", (-1, 1_000_001, 0.0, False), "budget"),
            ("limit", (0, 101, True, 1.0), "budget"),
            ("group", ("year", None, True), "group"),
            ("order", ("ASC", [], True), "order"),
            ("topic", ("", True), "topic"),
            ("matter", (" ", True), "matter"),
            ("locate", ("bad key", False), "selection"),
        ):
            for value in values:
                with self.assertRaisesRegex(Rejected, f"^{reason}$"):
                    page(self.rows, **{name: value})
