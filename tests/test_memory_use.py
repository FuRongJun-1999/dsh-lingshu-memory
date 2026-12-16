"""Independent expectations for listeners, evidence, budgets and event identities."""

import unittest
from dataclasses import replace
from datetime import date, timedelta

from framework import memory_use as use
from framework.memory_view import Horizon, MemoryView, Record, Scope

D = date(2026, 5, 3)
DAY = timedelta(days=1)
S = Scope("garden", "owner")
ALONE = frozenset({"owner"})
PAIR = ALONE | {"helper"}
FIELD = use.Field("图纸", "地点")
NOTE = Record("A", S, "X", "图纸", "地点", "南厅", D - DAY, D - DAY)
PRIVATE = replace(NOTE, key="B", source="Y", attribute="作者", value="匿名同事")
TEXT = "图纸在南厅。"


def support(*records, field=FIELD):
    return use.Support(field, frozenset(records))


def permit(*supports, purpose="report", audience=PAIR, text=TEXT):
    return use.Permit("visit", purpose, audience, text, supports, D - DAY, D + DAY)


PERMIT = permit(support(NOTE))
REQ = use.Request(S, D, "visit", "report", PAIR)
SNAP = use.Snapshot((NOTE, PRIVATE), (PERMIT,), complete=True)


class MessageTests(unittest.TestCase):
    def test_allow_only_complete_exact_plain_text(self):
        self.assertEqual(use.review(REQ, SNAP), use.Review("ready", ("A",), TEXT))
        self.assertEqual(use.release(REQ, SNAP, TEXT), TEXT)
        for changed in (
            None,
            False,
            TEXT.encode(),
            "图纸不在南厅。",
            TEXT + " ",
            TEXT[:-1],
            TEXT + PRIVATE.value,
            TEXT + "\n",
            "图纸在南\u200b厅。",
            TEXT * 2,
        ):
            with self.subTest(changed=changed):
                self.assertIsNone(use.release(REQ, SNAP, changed))

    def test_cardinality_alone_does_not_identify_bystanders(self):
        for audience in (
            None,
            frozenset(),
            ALONE,
            PAIR | {"other"},
            ALONE | {"another"},
        ):
            with self.subTest(audience=audience):
                self.assertIsNone(
                    use.release(replace(REQ, audience=audience), SNAP, TEXT)
                )
        for change in (
            {"scope": Scope("other", "owner")},
            {"scope": Scope("garden", "helper")},
            {"task": "other"},
            {"purpose": "ask"},
            {"today": D - DAY * 2},
            {"today": D + DAY},
        ):
            self.assertIsNone(use.release(replace(REQ, **change), SNAP, TEXT))
        self.assertEqual(use.release(replace(REQ, today=D - DAY), SNAP, TEXT), TEXT)

    def test_private_requires_owner_alone_even_if_permit_was_mistaken(self):
        secret = support(PRIVATE, field=use.Field("图纸", "作者"))
        for audience in (PAIR, frozenset({"helper"}), ALONE):
            req = replace(REQ, purpose="private", audience=audience)
            p = permit(
                secret, purpose="private", audience=audience, text="作者只供核对。"
            )
            value = use.release(req, replace(SNAP, permits=(p,)), p.text)
            self.assertEqual(value, p.text if audience == ALONE else None)

    def test_no_coverage_no_permit_denial_and_double_approval(self):
        self.assertEqual(
            use.review(REQ, use.Snapshot((NOTE,), (PERMIT,))).status, "incomplete"
        )
        self.assertEqual(
            use.review(REQ, replace(SNAP, permits=())).status, "not_permitted"
        )
        for extra in (PERMIT, replace(PERMIT, text="另一种获准的写法。")):
            self.assertEqual(
                use.review(REQ, replace(SNAP, permits=(PERMIT, extra))).status,
                "ambiguous",
            )
        self.assertEqual(
            use.review(REQ, replace(SNAP, blocked=frozenset({FIELD}))),
            use.Review("blocked"),
        )
        self.assertEqual(use.release(REQ, replace(SNAP, records=(NOTE,)), TEXT), TEXT)

    def test_whole_message_budget_and_mandatory_dependencies(self):
        size = len(TEXT.encode())
        for n in (0, len(TEXT), size - 1):
            self.assertEqual(
                use.review(replace(REQ, max_bytes=n), SNAP), use.Review("budget")
            )
        self.assertEqual(use.release(replace(REQ, max_bytes=size), SNAP, TEXT), TEXT)
        both = permit(support(NOTE), support(PRIVATE, field=use.Field("图纸", "作者")))
        self.assertIsNone(
            use.release(REQ, replace(SNAP, permits=(both,), records=(NOTE,)), TEXT)
        )
        self.assertEqual(
            use.review(REQ, replace(SNAP, permits=(both,))).refs, ("A", "B")
        )

    def test_omitted_conflict_cannot_be_hidden_by_permissions(self):
        other = replace(NOTE, key="C", source="Z", value="北厅", learned=D)
        conflict = replace(SNAP, records=(NOTE, other))
        self.assertEqual(use.review(REQ, conflict), use.Review("conflict", ("A", "C")))
        self.assertIsNone(use.release(REQ, conflict, TEXT))
        for irrelevant in (
            replace(other, learned=D + DAY),
            replace(other, effective=D + DAY),
            replace(other, origin="guess"),
            replace(other, scope=Scope("garden", "other")),
        ):
            self.assertEqual(
                use.release(REQ, replace(SNAP, records=(NOTE, irrelevant)), TEXT), TEXT
            )
        self.assertEqual(
            use.review(REQ, replace(SNAP, records=(NOTE, NOTE))),
            use.Review("invalid_view"),
        )

    def test_only_owner_can_review_a_pinned_conflict_without_resolving_it(self):
        other = replace(NOTE, key="C", source="Z", value="北厅")
        disagreement = replace(support(NOTE, other), expected="conflict")
        req = replace(REQ, purpose="private", audience=ALONE)
        summary = "甲说南厅，乙说北厅，暂时不能确定。"
        p = permit(disagreement, purpose="private", audience=ALONE, text=summary)
        snap = use.Snapshot((NOTE, other), (p,), complete=True)
        self.assertEqual(use.release(req, snap, summary), summary)
        self.assertIsNone(use.release(req, snap, TEXT))
        self.assertIsNone(use.release(req, replace(snap, records=(NOTE,)), summary))
        self.assertIsNone(
            use.release(
                req,
                replace(snap, records=(NOTE, other, replace(other, key="D"))),
                summary,
            )
        )
        narrower = replace(
            p, supports=(replace(disagreement, records=frozenset({NOTE})),)
        )
        self.assertIsNone(use.release(req, replace(snap, permits=(narrower,)), summary))
        with self.assertRaises(ValueError):
            replace(p, purpose="report")
        with self.assertRaises(ValueError):
            replace(disagreement, expected="unknown")

    def test_pin_all_supports_including_same_key_or_same_value(self):
        for altered in (
            replace(NOTE, value="西厅"),
            replace(NOTE, source="new"),
            replace(NOTE, effective=D),
        ):
            self.assertEqual(
                use.review(REQ, replace(SNAP, records=(altered,))).status, "changed"
            )
        also = replace(NOTE, key="Z")
        more = replace(SNAP, records=(also, NOTE))
        self.assertEqual(use.review(REQ, more).status, "changed")
        self.assertEqual(
            use.review(REQ, replace(more, permits=(permit(support(also, NOTE)),))).refs,
            ("A", "Z"),
        )

    def test_correction_does_not_inherit_or_resurrect_permission(self):
        new = replace(
            NOTE, key="N", value="北厅", action="correct", replaces=NOTE.key, learned=D
        )
        fixed = replace(SNAP, records=(NOTE, new))
        self.assertIsNone(use.release(REQ, fixed, TEXT))
        updated = permit(support(new), text="图纸在北厅。")
        self.assertEqual(
            use.release(REQ, replace(fixed, permits=(updated,)), updated.text),
            updated.text,
        )
        withdrawn = replace(fixed, records=(NOTE, replace(new, withdrawn=True)))
        self.assertEqual(use.review(REQ, withdrawn).status, "withdrawn")
        self.assertEqual(
            use.review(REQ, replace(fixed, records=(new,))).status, "invalid_view"
        )

    def test_exception_and_hold_cannot_be_bypassed_using_parent(self):
        child = use.Field("副图", "地点", parent="图纸")
        family = permit(support(NOTE, field=child), text="副图在南厅。")
        plan = replace(SNAP, permits=(family,))
        self.assertEqual(use.release(REQ, plan, family.text), family.text)
        for blocked in (FIELD, child, replace(child, parent=None)):
            self.assertEqual(
                use.review(REQ, replace(plan, blocked=frozenset({blocked}))).status,
                "blocked",
            )
        exception = replace(NOTE, excludes=("副图",))
        self.assertEqual(
            use.review(REQ, replace(plan, records=(exception,))).status, "exception"
        )

    def test_bad_shapes_are_not_narrowed_into_valid_consent(self):
        for kwargs in (
            {"audience": ["owner"]},
            {"audience": frozenset({" "})},
            {"audience": frozenset({"owner\u202e"})},
            {"max_bytes": True},
            {"max_bytes": -1},
            {"purpose": "publish"},
            {"task": ""},
            {"today": "tomorrow"},
        ):
            with self.assertRaises(ValueError):
                replace(REQ, **kwargs)
        for kwargs in (
            {"audience": None},
            {"text": ""},
            {"text": "a\rb"},
            {"start": PERMIT.until},
            {"supports": ()},
            {"supports": PERMIT.supports * 2},
            {"purpose": "remind"},
        ):
            with self.assertRaises(ValueError):
                replace(PERMIT, **kwargs)
        for kwargs in (
            {"complete": 1},
            {"records": [NOTE]},
            {"blocked": {FIELD}},
            {"permits": (True,)},
        ):
            with self.assertRaises(ValueError):
                replace(SNAP, **kwargs)
        with self.assertRaises(ValueError):
            support(PRIVATE)
        with self.assertRaises(ValueError):
            use.Field("提醒", "日期", "promise")
        with self.assertRaises(ValueError):
            use.review(REQ, None)


EVENT = replace(
    NOTE, kind="promise", entity="visit-A", attribute="due", value=D.isoformat()
)
OTHER = replace(EVENT, key="Y", entity="visit-B")


def status(*records, at=D, known=D, event="visit-A"):
    return use.agenda(MemoryView(Horizon(S, at, known), records), event).status


def remind(record):
    s = support(record, field=use.Field(record.entity, "due", "promise"))
    return permit(s, audience=ALONE, purpose="remind", text="今天去取图。")


class AgendaTests(unittest.TestCase):
    def test_dates_do_not_match_by_prefix_or_day_of_month(self):
        self.assertEqual(status(EVENT, at=D - DAY), "upcoming")
        self.assertEqual(status(EVENT), "today")
        self.assertEqual(status(EVENT, at=D + DAY), "past")
        for value in (
            "2026-05-03 10:00",
            "20260503",
            "2026-02-30",
            "三号",
            "2026-W18-7",
            "2210-05-03",
        ):
            self.assertEqual(status(replace(EVENT, value=value)), "invalid_date")
        self.assertEqual(status(replace(EVENT, origin="joke")), "unknown")
        self.assertEqual(status(replace(EVENT, until=D)), "expired")

    def test_cancellation_or_completion_affects_only_one_event(self):
        for reason in ("cancelled", "completed", "closed"):
            end = replace(
                EVENT,
                key="E",
                value=reason,
                effective=D,
                learned=D,
                action="close",
                replaces=EVENT.key,
            )
            self.assertEqual(status(OTHER, EVENT, end), reason)
            self.assertEqual(status(OTHER, EVENT, end, event=OTHER.entity), "today")
            self.assertEqual(status(OTHER, EVENT, end, known=D - DAY), "today")
            self.assertEqual(status(EVENT, replace(end, effective=D + DAY)), "today")
            self.assertEqual(status(EVENT, end, at=D + DAY), reason)

    def test_missing_link_is_not_proof_of_a_reschedule(self):
        later = replace(EVENT, key="Z", value=(D + DAY).isoformat(), effective=D)
        self.assertEqual(status(EVENT, later), "conflict")
        for moved in (
            replace(later, action="change"),
            replace(later, action="correct", replaces="A"),
        ):
            self.assertEqual(status(EVENT, moved), "upcoming")
            self.assertEqual(status(EVENT, moved, at=D + DAY), "today")

    def test_reschedule_then_reject_late_completion_for_the_old_version(self):
        snap = use.Snapshot((EVENT, OTHER), complete=True)
        moved = use.revise_due(
            snap, EVENT, D, key="V2", source="plan", action="move", due=D + DAY
        )
        self.assertEqual(
            (moved.replaces, moved.value), (EVENT.key, (D + DAY).isoformat())
        )
        updated = replace(snap, records=(*snap.records, moved))
        self.assertEqual(status(*updated.records), "upcoming")
        self.assertEqual(status(*updated.records, at=D - DAY), "upcoming")
        self.assertEqual(status(*updated.records, at=D + DAY), "today")
        with self.assertRaisesRegex(ValueError, "REVIEW_REQUIRED"):
            use.revise_due(
                updated, EVENT, D, key="V3", source="reply", action="completed"
            )
        for reason in ("completed", "cancelled"):
            end = use.revise_due(
                updated, moved, D + DAY, key="V3", source="new", action=reason
            )
            self.assertEqual(
                status(*updated.records, end, at=D + DAY, known=D + DAY), reason
            )
            self.assertEqual(
                status(*updated.records, end, at=D + DAY, known=D), "today"
            )
            self.assertEqual(status(*updated.records, end, event=OTHER.entity), "today")
            with self.assertRaises(ValueError):
                use.revise_due(
                    replace(updated, records=(*updated.records, end)),
                    moved,
                    D + DAY,
                    key="V4",
                    source="late",
                    action="move",
                    due=D + DAY,
                )

    def test_no_edit_against_incomplete_unknown_or_ambiguous_head(self):
        snap = use.Snapshot((EVENT,), complete=True)
        options = {"key": "new", "source": "message", "action": "cancelled"}
        for changes in (
            {"action": "reopen"},
            {"action": "move"},
            {"due": D},
            {"action": "move", "due": D - DAY},
            {"key": "A"},
            {"source": " "},
        ):
            with self.assertRaises(ValueError):
                use.revise_due(snap, EVENT, D, **(options | changes))
        for v in (
            replace(snap, complete=False),
            replace(snap, records=()),
            replace(snap, records=(EVENT, replace(EVENT, key="extra"))),
            replace(
                snap,
                records=(
                    EVENT,
                    replace(EVENT, key="planned", effective=D + DAY, action="change"),
                ),
            ),
        ):
            with self.assertRaises(ValueError):
                use.revise_due(v, EVENT, D, **options)
        with self.assertRaises(ValueError):
            use.revise_due(snap, replace(EVENT, source="another"), D, **options)

    def test_day_matching_and_recipient_are_both_required(self):
        p = remind(EVENT)
        req = replace(REQ, purpose="remind", audience=ALONE)
        snap = use.Snapshot((EVENT,), (p,), complete=True)
        self.assertEqual(use.release(req, snap, p.text), p.text)
        self.assertEqual(
            use.review(replace(req, today=D - DAY), snap).status, "upcoming"
        )
        self.assertIsNone(
            use.release(
                replace(req, audience=PAIR),
                replace(snap, permits=(replace(p, audience=PAIR),)),
                p.text,
            )
        )
        end = replace(
            EVENT, key="C", value="cancelled", action="close", replaces=EVENT.key
        )
        self.assertIsNone(use.release(req, replace(snap, records=(EVENT, end)), p.text))
