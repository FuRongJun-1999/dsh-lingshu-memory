"""Issue #72: exercise real shadow reads and mutations under damaged audit evidence."""
import json
from pathlib import Path
import tempfile
import unittest

from shadow_runtime import surface
from test_shadow_runtime import ShadowMarkdownStore, ctx, write_req, Q


class AuditContentGateTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.store = ShadowMarkdownStore(self.root, synthetic=True)
        self.get = surface.get_request("node-1", Q)
        self.search = surface.read_request("orchid", Q, 1)
        self.expand = dict(self.get, kind="Read.expand", depth=1, limit=1)
        self.seed = write_req("first", "orchid private")
        self.assertEqual(self.store.execute(self.seed, ctx(), 10)["outcome"], "ok")
        self.log = self.root / "audit/audit.jsonl"
        self.original = self.log.read_bytes()

    def assert_blocked(self, request, **options):
        result = self.store.execute(request, ctx(), 11, **options)
        self.assertEqual(result["error_code"], "INTEGRITY_FAILURE")
        self.assertIsNone(result["records"])
        self.assertIsNone(result["next_cursor"])
        self.assertIsNone(result["historical_receipt"])
        self.assertNotIn("orchid private", json.dumps(result))

    def test_reset_tamper_and_truncation_block_content_until_restored(self):
        manifest = (self.root / "manifest.json").read_bytes()
        for damage in (None, b"", self.original[:-1], self.original.replace(b"alice", b"other")):
            with self.subTest(damage_length=None if damage is None else len(damage)):
                if damage is None:
                    self.log.unlink()
                else:
                    self.log.write_bytes(damage)
                self.store = ShadowMarkdownStore(self.root, synthetic=True)
                for request in (self.search, self.get, self.expand, write_req("new", "new"),
                                write_req("edit", "new", kind="Write.modify", node_id="node-1",
                                          expected_revision=1),
                                dict(kind="Govern.forget", caller_token="forget", node_id="node-1",
                                     expected_revision=1, reason="fixture")):
                    self.assert_blocked(request)
                self.assertNotEqual(surface.store_status(self.root, "t1")["integrity_state"], "healthy")
                receipt = self.store.execute(dict(kind="Read.receipt", operation="Write.create",
                                                  caller_token="first"), ctx(), 12)
                self.assertEqual(receipt["error_code"], "INTEGRITY_FAILURE")
                self.assertEqual(receipt["target"]["commit_status"], "unknown")
                recovered = self.store.recover_token_state(tenant="t1", principal="alice",
                                                           operation="Write.create", caller_token="first")
                self.assertEqual((recovered["commit_status"], recovered["audit_state"]), ("committed", "failed"))
                self.assertEqual((self.root / "manifest.json").read_bytes(), manifest)
                self.assertEqual(self.log.read_bytes() if self.log.exists() else None, damage)
                self.log.write_bytes(self.original)
                self.assertEqual(self.store.execute(self.get, ctx(), 13)["records"][0]["body"],
                                 "orchid private")
        self.assertEqual(self.store.execute(write_req("new", "restored"), ctx(), 14)["outcome"], "ok")

    def test_unreadable_token_is_not_evidence_of_an_empty_ledger(self):
        next((self.root / "tokens").glob("*.json")).write_bytes(b"\xff")
        self.assert_blocked(self.get)
        self.assert_blocked(self.search)
        self.assert_blocked(write_req("new", "other"))

    def test_late_reset_suppresses_prepared_output(self):
        def reset():
            self.log.write_bytes(b"")
            return ctx()

        for request in (self.search, self.get, self.expand):
            self.log.write_bytes(self.original)
            self.assert_blocked(request, current_context_provider=reset)

    def test_index_failure_is_separate_from_audit_failure(self):
        (self.root / "index/inverted.json").write_bytes(b"{}")
        self.assertEqual(self.store.execute(self.search, ctx(), 11)["error_code"], "INTEGRITY_FAILURE")
        self.assertEqual(self.store.execute(self.get, ctx(), 11)["outcome"], "ok")
        self.log.write_bytes(b"")
        self.assert_blocked(self.get)

    def test_empty_log_and_missing_ledger_cannot_disguise_existing_records(self):
        self.log.write_bytes(b"")
        next((self.root / "tokens").glob("*.json")).unlink()
        self.assert_blocked(self.get)
        self.assert_blocked(write_req("new", "other"))
        self.assertNotEqual(surface.store_status(self.root, "t1")["integrity_state"], "healthy")
