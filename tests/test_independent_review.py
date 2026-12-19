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

    def test_change_during_resolution(self):
        def changed(s):
            if s.ident == "a":
                self.submit("withdraw", Change("withdraw", target="a"))
            return self.proofs[s.ident]

        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            reviewed_recall(self.engine, resolve=changed, **self.query)
