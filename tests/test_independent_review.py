"""独立预期，宿主与记忆条目各自持有不同的合成信息。"""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
import unittest

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Engine, Horizon, Note, Rejected, Scope
from lingshu.kernel.review import Receipt, applies, subjects
from lingshu.plugins.project_recall import reviewed_recall, recall
from lingshu.plugins.search import builtins

NOW = datetime(2026, 3, 1, tzinfo=UTC)
D = timedelta(seconds=1)
EVENT = "核对"


class IndependentReview(unittest.TestCase):
    def setUp(self):
        scope = Scope("project", "owner")
        self.engine = Engine(MemoryStore(scope), scope, builtins("exact"))
        self.root = Note("a", "diary", "message", "原件", "记录甲", EVENT, NOW, "doc1")
        self.claim = Note(
            "b",
            "library",
            "claim",
            "结论",
            "推论乙",
            EVENT,
            NOW,
            "doc2",
            paths=(("a",),),
        )
        self.submit(
            "initial", Change("add", note=self.root), Change("add", note=self.claim)
        )
        view = self.engine.snapshot(Horizon(NOW, NOW))
        self.proofs = {
            k: Receipt(
                subjects(view, (k,), EVENT)[k],
                "alice",
                "bob",
                "recall",
                "check",
                NOW - D,
                NOW,
                NOW + 3 * D,
                True,
                True,
            )
            for k in ("a", "b")
        }
        self.query = dict(event=EVENT, queries=["结论"], now=NOW + D)

    def submit(self, token, *batch):
        return self.engine.submit(
            batch, expected=self.engine.store.read().head, token=token, known=NOW
        )

    def ask(self, **kw):
        return reviewed_recall(
            self.engine, resolve=lambda s: self.proofs.get(s.ident), **(self.query | kw)
        )

    def test_every_row_and_no_grant(self):
        before = self.engine.store.read().head
        packet = self.ask()
        self.assertEqual(packet["review_scope"], "recall")
        self.assertEqual({s["id"] for s in packet["sources"]}, {"a", "b"})
        self.assertNotIn("bob", str(packet))
        self.assertNotIn("alice", str(packet))
        self.assertEqual(self.engine.store.read().head, before)
        self.assertNotIn("review_scope", recall(self.engine, **self.query))
        for k in ("a", "b"):
            proof = self.proofs.pop(k)
            denied = self.ask()
            self.assertEqual(denied["sources"], [])
            self.assertEqual(denied["results"], [{"query": "结论", "status": "review"}])
            self.proofs[k] = proof
        self.assertNotIn("记录甲", str(self.ask(max_bytes=256)))
        with self.assertRaises(Rejected):
            reviewed_recall(self.engine, resolve=None, **self.query)

    def test_identity_credential_scope_and_time(self):
        r = self.proofs["a"]
        for diff in (
            dict(verifier="alice"),
            dict(verifier="ALICE"),
            dict(verifier="doc1"),
            dict(credential_at=NOW),
            dict(verified_at=NOW - D, credential_at=NOW - 2 * D),
            dict(verified_at=NOW + 2 * D),
            dict(expires_at=NOW + D),
            dict(method_allowed=1),
            dict(credential_active=False),
            dict(method=""),
            dict(purpose="restore"),
            dict(purpose="execute"),
        ):
            with self.subTest(diff=diff):
                self.proofs["a"] = replace(r, **diff)
                self.assertEqual(self.ask()["results"][0]["status"], "review")
        self.assertFalse(applies(r.subject, r, NOW, "restore"))
        self.assertTrue(applies(r.subject, replace(r, purpose="full"), NOW, "restore"))
        self.assertFalse(applies(r.subject, replace(r, purpose="full"), NOW, "execute"))

    def test_no_transplant(self):
        r = self.proofs["a"]
        for diff in (
            dict(scope=Scope("another", "owner")),
            dict(event="另一事项"),
            dict(ident="z"),
            dict(source="doc3"),
            dict(content_sha="wrong"),
            dict(edition_sha="wrong"),
            dict(revision=True),
            dict(revision=2),
        ):
            with self.subTest(diff=diff):
                self.proofs["a"] = replace(r, subject=replace(r.subject, **diff))
                self.assertEqual(self.ask()["sources"], [])
        self.proofs["a"] = r
        revised = replace(self.root, id="c", body="记录丙")
        self.submit("revision", Change("correct", target="a", note=revised))
        self.proofs["c"] = r
        self.assertEqual(self.ask(queries=["原件"])["results"][0]["status"], "review")
        self.assertEqual(self.ask()["sources"], [])

    def test_dispute_and_withdrawal_still_block(self):
        objection = replace(
            self.root, id="c", title="异议", source="doc3", against=("a",)
        )
        self.submit("challenge", Change("add", note=objection))
        self.assertEqual(self.ask()["sources"], [])
        self.submit("remove", Change("withdraw", target="c"))
        self.assertEqual(self.ask()["results"][0]["status"], "found")
        self.submit("archive", Change("archive", target="a"))
        self.assertEqual(self.ask()["sources"], [])

    def test_non_readable_and_unavailable_host(self):
        view = self.engine.snapshot(Horizon(NOW, NOW))
        with self.assertRaises(Rejected):
            subjects(view, ("a",), "另一事项")

        def unavailable(_):
            raise TimeoutError

        with self.assertRaises(TimeoutError):
            reviewed_recall(self.engine, resolve=unavailable, **self.query)

    def test_detail_requires_explicit_request_and_rechecks(self):
        from lingshu.studio.session import Session

        seen = []
        clock = [NOW + D]

        def resolve(bound):
            seen.append(bound.ident)
            return self.proofs.get(bound.ident)

        ui = Session(self.engine.store, clock=lambda: clock[0], review_resolver=resolve)
        state = ui.request({"op": "state"})
        req = dict(op="detail", config=ui.config, head=state["head"], id="b")
        self.assertEqual(ui.request(req)["trust"]["status"], "idle")
        self.assertFalse(seen)
        req["inspect_review"] = True
        verified = ui.request(req)["trust"]
        self.assertEqual(verified["status"], "verified")
        self.assertEqual(seen, ["b", "a"])
        self.assertEqual(verified["total"], 2)
        self.assertNotIn("alice", str(verified))
        self.assertNotIn("credential", str(verified))
        original = self.proofs["a"]
        for diff, expected in (
            (dict(credential_active=False), "inactive"),
            (dict(verifier="alice"), "self_review"),
            (dict(method_allowed=False), "method"),
            (dict(purpose="restore"), "purpose"),
            (dict(subject=self.proofs["b"].subject), "mismatch"),
            (dict(credential_at=NOW), "time"),
        ):
            self.proofs["a"] = replace(original, **diff)
            result = ui.request(req)["trust"]
            self.assertEqual((result["stopped_at"], result["status"]), ("a", expected))
            self.assertEqual(len(result["passed"]), 1)
        self.proofs["a"] = original
        self.assertEqual(ui.request(req)["trust"]["status"], "verified")
        clock[0] = NOW + 3 * D
        self.assertEqual(ui.request(req)["trust"]["status"], "expired")
        clock[0] = NOW + timedelta(days=1)
        seen.clear()
        self.assertEqual(
            ui.request(dict(req, at="2026-03-01"))["trust"]["status"], "historical"
        )
        self.assertFalse(seen)
        self.assertEqual(ui.store.read().head, state["head"])

    def test_detail_disallows_stale_or_outside_evidence(self):
        from lingshu.studio.session import Session

        seen = []

        def change(bound):
            seen.append(bound.ident)
            if bound.ident == "a":
                self.submit("withdraw", Change("withdraw", target="a"))
            return self.proofs.get(bound.ident)

        ui = Session(self.engine.store, clock=lambda: NOW + D, review_resolver=change)
        foreign = replace(self.claim, id="foreign", event="其他事项")
        self.submit("foreign", Change("add", note=foreign))
        req = dict(
            op="detail",
            config=ui.config,
            head=ui.store.read().head,
            inspect_review=True,
        )
        self.assertEqual(
            ui.request(dict(req, id="foreign"))["trust"]["local"], "outside"
        )
        self.assertFalse(seen)
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            ui.request(dict(req, id="b"))
        req["head"] = ui.store.read().head
        self.assertEqual(ui.request(dict(req, id="b"))["trust"]["local"], "basis")

    def test_detail_stops_at_limit(self):
        from lingshu.studio.session import Session

        changes = []
        last = "a"
        for i in range(64):
            note = replace(self.claim, id=f"n{i}", paths=((last,),))
            changes.append(Change("add", note=note))
            last = note.id
        self.submit("long", *changes)
        seen = []
        ui = Session(
            self.engine.store, clock=lambda: NOW + D, review_resolver=seen.append
        )
        req = dict(
            op="detail",
            config=ui.config,
            head=ui.store.read().head,
            id=last,
            inspect_review=True,
        )
        self.assertEqual(ui.request(req)["trust"]["status"], "limit")
        self.assertFalse(seen)

    def test_small_budget(self):
        """功能名：极小复核包。适用条件：问题本身超限。子功能：保留用途并重验。不适用条件：不凭空补回问题。"""
        queries = ["结论"] + [str(i) + "字" * 63 for i in range(5)]
        r = self.ask(max_bytes=256, queries=queries)
        self.assertEqual(
            (r["status"], r["results"], r["sources"], r["review_scope"]),
            ("budget", [], [], "recall"),
        )
        self.assertEqual(r["head"], self.engine.store.read().head)
        self.assertEqual(r["event"], EVENT)
        long = self.ask(max_bytes=256, event="事" * 96, queries=queries)
        self.assertIsNone(long["event"])

        def changed(s):
            """功能名：模拟撤回。适用条件：解析时。子功能：使快照过期。不适用条件：不修改原文。"""
            if s.ident == "a":
                self.submit("withdraw", Change("withdraw", target="a"))
            return self.proofs[s.ident]

        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            reviewed_recall(
                self.engine,
                resolve=changed,
                event=EVENT,
                now=NOW + D,
                queries=queries,
                max_bytes=1150,
            )

    def test_change_during_resolution(self):
        def changed(s):
            if s.ident == "a":
                self.submit("withdraw", Change("withdraw", target="a"))
            return self.proofs[s.ident]

        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            reviewed_recall(self.engine, resolve=changed, **self.query)
