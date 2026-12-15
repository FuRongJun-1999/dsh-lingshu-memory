"""Budget, presence, plugin and restore tests. All records are generated here."""

from __future__ import annotations

import json
import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from itertools import product
from tempfile import TemporaryDirectory
from unittest.mock import patch

from lingshu.adapters.journal import FileStore, MemoryStore
from lingshu.kernel import Change, Engine, Horizon, Note, Query, Rejected, Scope
from lingshu.kernel.ledger import Ledger, compare
from lingshu.plugins.context import Request, confirm, prepare
from lingshu.plugins.search import builtins

T = datetime(2026, 12, 1, tzinfo=UTC)
D = timedelta(days=1)
S = Scope("art", "a")


def add(id, body="风筝", **opts):
    return Change(
        "add",
        note=Note(
            id,
            "diary",
            "event",
            id,
            body,
            opts.pop("event", "旅行"),
            T,
            "guide",
            **opts,
        ),
    )


class ContextTests(unittest.TestCase):
    def setUp(self):
        self.store = MemoryStore(S)
        self.e = Engine(self.store, S, builtins())
        self.store.write(
            (
                add("r", "带好水", role="duty"),
                add("large", "行" * 500),
                add("x", "小雨"),
                add("elsewhere", event="散步"),
                add("later", until=T + D),
                add("hold", complete=False),
            ),
            expected=self.store.read().head,
            token="batch",
            known=T,
        )
        self.req = Request(S, "旅行", ("r",), ("large", "x"))
        self.single = replace(self.req, optional=())
        self.base = prepare(self.e, self.single, now=T)

    def test_account_for_exact_bytes_and_distinguish_what_is_present(self):
        report = prepare(self.e, self.req, now=T)
        self.assertEqual(report.status, "ready")
        self.assertEqual(report.added, ("r", "large", "x"))
        self.assertEqual(report.bytes_used, len(report.append.encode("utf8")))
        self.assertEqual(json.loads(self.base.append)["source"], "guide")
        self.assertEqual(json.loads(self.base.append)["body"], "带好水")
        self.assertIsNone(report.tokens_used)
        self.assertIsNone(report.used)
        partial = prepare(self.e, self.req, now=T, present=self.base.append)
        self.assertEqual(partial.added, ("large", "x"))
        self.assertEqual(partial.present, ("r",))
        self.assertEqual(self.base.append + partial.append, report.append)
        self.assertEqual(partial.bytes_used, report.bytes_used)
        all_present = prepare(self.e, self.req, now=T, present=report.append)
        self.assertEqual(all_present.append, "")
        self.assertEqual(all_present.present, report.added)
        self.assertIsNone(confirm(self.e, self.req, all_present, now=T, present=""))
        self.assertEqual(confirm(self.e, self.req, report, now=T), report.append)
        self.assertIsNone(
            confirm(self.e, replace(self.req, max_bytes=4097), report, now=T)
        )

    def test_overlong_optional_cannot_starve_shorter_later_card(self):
        shorter = prepare(self.e, replace(self.req, optional=("x",)), now=T)
        q = replace(self.req, max_bytes=shorter.bytes_used)
        result = prepare(self.e, q, now=T)
        self.assertEqual(result.status, "partial")
        self.assertEqual(result.append, shorter.append)
        self.assertEqual(result.oversized, ("large",))
        self.assertEqual(result.excluded, ())
        self.assertEqual(confirm(self.e, q, result, now=T), shorter.append)
        too_little = replace(q, max_bytes=self.base.bytes_used - 1)
        blocked = prepare(self.e, too_little, now=T)
        self.assertEqual((blocked.status, blocked.append), ("budget", ""))
        self.assertIsNone(confirm(self.e, too_little, blocked, now=T))

    def test_full_message_meter_can_be_nonadditive(self):
        def meter(payload):
            return 7 + len(payload) // 2

        q = replace(self.req, optional=("x",))
        complete = prepare(self.e, q, now=T)
        capacity = meter(complete.append)
        for difference in (-1, 0):
            result = prepare(
                self.e,
                replace(q, max_tokens=capacity + difference),
                present=self.base.append,
                now=T,
                count_tokens=meter,
            )
            self.assertEqual(
                result.tokens_used, meter(self.base.append + result.append)
            )
            self.assertEqual(result.added, () if difference < 0 else ("x",))
        with self.assertRaisesRegex(Rejected, "meter"):
            prepare(self.e, q, now=T, count_tokens=lambda _: True)
        with patch.object(self.store, "read", side_effect=AssertionError):
            for cap, expected in [(0, "budget"), (1, "meter_unavailable")]:
                self.assertEqual(
                    prepare(self.e, replace(q, max_tokens=cap), now=T).status, expected
                )

    def test_expiry_old_body_conflicting_source_or_wrong_event(self):
        for present in (
            self.base.append[:-1],
            self.base.append * 2,
            self.base.append.replace("水", "伞"),
            self.base.append.replace("guide", "other"),
            self.base.append.replace('"owner":"a"', '"owner":"b"'),
        ):
            p = prepare(self.e, self.single, now=T, present=present)
            self.assertEqual((p.status, p.append), ("rebuild", ""))
        for missing in ("hold", "unknown", "elsewhere"):
            q = replace(self.single, required=("r", missing))
            report = prepare(self.e, q, now=T)
            self.assertEqual((report.status, report.append), ("blocked", ""))
            self.assertEqual(report.excluded, (missing,))
        q = replace(self.single, required=("later",))
        before = prepare(self.e, q, now=T)
        self.assertEqual(before.status, "ready")
        self.assertIsNone(confirm(self.e, q, before, now=T + D))
        self.assertEqual(
            prepare(self.e, q, now=T + D, present=before.append).status, "rebuild"
        )

    def test_recheck_after_selection(self):
        def withdraw(payload):
            self.store.write(
                (Change("withdraw", "r"),),
                expected=self.store.read().head,
                token="w",
                known=T,
            )
            return len(payload)

        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            prepare(self.e, self.single, now=T, count_tokens=withdraw)
        self.assertIsNone(confirm(self.e, self.single, self.base, now=T))
        self.assertEqual(
            prepare(self.e, self.single, now=T, present=self.base.append).status,
            "rebuild",
        )

    def test_all_eight_catalog_combinations(self):
        h = Horizon(T, T)
        parts = ("diary", "library", "contacts")
        for selected in product((False, True), repeat=3):
            registry = builtins().subset(
                tuple(x for x, t in zip(parts, selected, strict=True) if t)
            )
            engine = Engine(self.store, S, registry)
            for p in parts:
                found = engine.search(p, Query(""), h)
                self.assertEqual(
                    found.status,
                    ("found" if p == "diary" else "unknown")
                    if p in registry.readers
                    else "unavailable",
                )
            self.assertEqual(
                prepare(engine, self.single, now=T).status,
                "ready" if selected[0] else "blocked",
            )

    def test_context_uses_a_grounded_certificate_not_the_first_listed_path(self):
        self.e.submit(
            (add("a", paths=(("b",), ("r",))), add("b", paths=(("a",),))),
            expected=self.store.read().head,
            token="cycle",
            known=T,
        )
        result = prepare(self.e, replace(self.single, required=("a", "b")), now=T)
        self.assertEqual(result.status, "ready")
        parents = {
            c["id"]: c["basis"] for c in map(json.loads, result.append.splitlines())
        }
        self.assertEqual(parents, {"a": ["r"], "b": ["a"]})

    def test_context_requires_a_complete_path_inside_this_event(self):
        self.e.submit(
            (
                add("via", paths=(("elsewhere",),)),
                add("dependent", paths=(("via",),)),
                add("local", paths=(("elsewhere",), ("x",))),
                add("mixed", paths=(("r", "elsewhere"),)),
            ),
            expected=self.store.read().head,
            token="bridges",
            known=T,
        )
        # The owner can still see the global proof. No local route supports via,
        # its transitive descendant, or the mixed AND group.
        view = self.e.snapshot(Horizon(T, T))
        self.assertTrue(view.ready.issuperset({"via", "dependent", "mixed"}))
        req = replace(
            self.single, required=("local",), optional=("via", "dependent", "mixed")
        )
        result = prepare(self.e, req, now=T)
        self.assertEqual(result.status, "partial")
        self.assertEqual(result.excluded, req.optional)
        self.assertEqual(json.loads(result.append)["basis"], ["x"])
        self.assertNotIn("elsewhere", result.append)
        only = replace(self.single, required=("dependent",))
        denied = prepare(self.e, only, now=T)
        self.assertEqual((denied.status, denied.append), ("blocked", ""))

    def test_outside_objection_still_blocks_even_if_its_reader_is_disabled(self):
        objection = replace(
            add("contrary", event="另一次核验", against=("x",)).note,
            part="library",
            kind="claim",
        )
        self.e.submit(
            (Change("add", note=objection), add("relies", paths=(("x",),))),
            expected=self.store.read().head,
            token="question",
            known=T,
        )
        self.e.submit(
            (Change("archive", "contrary"),),
            expected=self.store.read().head,
            token="file",
            known=T,
        )
        engine = Engine(self.store, S, builtins().subset(("diary",)))
        for current in (self.e, engine):
            q = replace(self.single, required=("relies",))
            denied = prepare(current, q, now=T)
            self.assertEqual((denied.status, denied.append), ("blocked", ""))
            self.assertEqual(denied.excluded, ("relies",))
            self.assertNotIn("contrary", str(denied))

    def test_archive_reselects_a_grounded_route_and_invalidates_old_context(self):
        self.e.submit(
            (add("a", paths=(("b",), ("large",), ("x",))), add("b", paths=(("a",),))),
            expected=self.store.read().head,
            token="two_roots",
            known=T,
        )
        req = replace(self.single, required=("a", "b"))
        first = prepare(self.e, req, now=T)

        def archive(k):
            self.e.submit(
                (Change("archive", k),),
                expected=self.store.read().head,
                token="hide-" + k,
                known=T,
            )

        def basis(packet):
            return {
                row["id"]: row["basis"]
                for row in map(json.loads, packet.append.splitlines())
            }

        self.assertEqual(basis(first), {"a": ["large"], "b": ["a"]})
        archive("large")
        self.assertIsNone(confirm(self.e, req, first, now=T))
        self.assertEqual(
            prepare(self.e, req, now=T, present=first.append).status, "rebuild"
        )
        second = prepare(self.e, req, now=T)
        self.assertEqual(basis(second), {"a": ["x"], "b": ["a"]})
        archive("x")
        final = prepare(self.e, req, now=T)
        self.assertEqual((final.status, final.append), ("blocked", ""))
        self.assertTrue(self.e.snapshot(Horizon(T, T)).ready.issuperset({"a", "b"}))

    def test_kind_restriction_applies_to_replay_writes_and_ranking(self):
        registry = builtins()
        diary = replace(registry.readers["diary"], kinds=("message",))
        partial = Engine(self.store, S, registry.replace(diary))
        self.assertFalse(partial.snapshot(Horizon(T, T)).history)
        self.assertEqual(
            partial.search("diary", Query(""), Horizon(T, T)).status, "unknown"
        )
        off = Engine(self.store, S, registry.subset(("library",)))
        for engine in (off, partial):
            with self.assertRaisesRegex(Rejected, "missing_target"):
                engine.submit(
                    (Change("withdraw", "x"),),
                    expected=self.store.read().head,
                    token="a",
                    known=T,
                )
            with self.assertRaisesRegex(Rejected, "missing_reference"):
                unrelated = replace(
                    add("z").note, part="library", kind="claim", paths=(("x",),)
                )
                engine.submit(
                    (Change("add", note=unrelated),),
                    expected=self.store.read().head,
                    token="b",
                    known=T,
                )
            with self.assertRaisesRegex(Rejected, "scope"):
                engine.in_view("diary", Query(""), self.e.snapshot(Horizon(T, T)))

    def test_scope_and_input_validation(self):
        for kw in (
            {"required": ()},
            {"optional": ("r",)},
            {"max_bytes": False},
            {"max_tokens": -1},
        ):
            with self.assertRaises(Rejected):
                replace(self.req, **kw)
        with self.assertRaisesRegex(Rejected, "scope"):
            prepare(self.e, replace(self.req, scope=Scope("book", "a")), now=T)


class CheckpointTests(unittest.TestCase):
    def test_live_handle_rejects_pre_withdrawal_backup(self):
        with TemporaryDirectory() as tmp:
            store = FileStore(tmp, S, create=True)
            first = store.write(
                (add("r"),), expected=store.read().head, token="first", known=T
            )
            prior = store.path.read_bytes()
            second = store.write(
                (Change("withdraw", "r"),), expected=first.digest, token="w", known=T
            )
            latest = store.path.read_bytes()
            store.path.write_bytes(prior)
            with self.assertRaisesRegex(Rejected, "history_changed"):
                store.read()
            with self.assertRaisesRegex(Rejected, "history_changed"):
                FileStore(tmp, S, checkpoint=second.digest)
            store.path.write_bytes(latest)
            recovered = FileStore(tmp, S, checkpoint=first.digest).read()
            self.assertEqual(recovered.head, second.digest)
            self.assertEqual(
                recovered.lookup("w"),
                {"status": "committed", "revision": 2, "head": second.digest},
            )
            self.assertEqual(recovered.lookup("pending"), {"status": "unknown"})
            self.assertNotIn("r", recovered.lookup("first"))

    def test_branch_reports_only_never_apply(self):
        start = Ledger(S)
        common, _ = start.append(
            (add("r"),), expected=start.head, token="first", known=T
        )
        left, _ = common.append(
            (Change("withdraw", "r"),), expected=common.head, token="same", known=T
        )
        right, _ = common.append(
            (add("s"),), expected=common.head, token="same", known=T
        )
        self.assertEqual(compare(left, common).relation, "older")
        self.assertEqual(compare(common, left).relation, "extends")
        self.assertEqual(compare(left, left).relation, "same")
        report = compare(left, right)
        self.assertEqual(
            (
                report.relation,
                report.common_revisions,
                report.competing_tokens,
                report.unmatched_withdrawals,
            ),
            ("diverged", 1, 1, 1),
        )
        self.assertNotEqual(left.head, right.head)
        self.assertEqual(len(left.commits), 2)
        with self.assertRaisesRegex(Rejected, "scope"):
            compare(left, Ledger(Scope("art", "other")))
