"""Frozen external examples for the shadow indexing migration in #12."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from framework import ranking
from sandbox_runtime import store as synthetic
from shadow_runtime import store as shadow
from shadow_runtime import surface


class IndexReplay(unittest.TestCase):
    def test_token_boundaries(self):
        # Include both ends of the Han range, adjacent exclusions and repetition.
        for action in (synthetic.wordset, ranking.wordset):
            with self.subTest(provider=action.__module__):
                self.assertEqual(action("Ａ😀㏿㐀鿿ꀀ北北 API_42-aPi_42"), {"㐀", "鿿", "北", "api_42"})
                self.assertEqual(action(""), frozenset())

    def replay(self, write_terms, read_terms):
        at, now = surface.parse_instant("2026-01-01T12:00:00Z")
        body = "aPi_42 北㐀鿿"
        sha = hashlib.sha256(body.encode("utf8")).hexdigest()

        def execute(db, request, who):
            result = db.execute(request, surface.context(who, "local", 0), now, trusted_session_id="fixture")
            self.assertEqual(result["outcome"], "ok")
            return result

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            surface.write_marker(root, "local")
            with patch.object(shadow, "wordset", write_terms):
                db = surface.open_store(root)
                for token, content, readers in (
                    ("private", "API_42 㐀 北 violet", ["alice"]),
                    ("shared", body, ["alice", "bob"]),
                ):
                    request = surface.write_request(token, content, at, readers, 0, principal="alice")
                    receipt = execute(db, request, "alice")["historical_receipt"]
                    self.assertEqual(receipt["revision"], 1)
                self.assertEqual(receipt["content_sha"], sha)
                path = root / "index" / "inverted.json"
                saved = path.read_bytes()
                index = json.loads(saved)
                self.assertEqual(index["schema_version"], 3)
                self.assertEqual(index["inverted"]["api_42"], ["node-1", "node-2"], "api_42 posting")
                self.assertEqual(index["inverted"]["鿿"], ["node-2"])

            with patch.object(shadow, "wordset", read_terms):
                reopened = surface.open_store(root)
                for q in ("API_42", "㐀", "鿿", "violet", "missing"):
                    page = execute(reopened, surface.read_request(q, at, 1), "bob")
                    wanted = [body] if q in ("API_42", "㐀", "鿿") else []
                    self.assertEqual([r["body"] for r in page["records"]], wanted)
                    self.assertIsNone(page["next_cursor"])
                (row,) = execute(reopened, surface.get_request("node-2", at), "bob")["records"]
                self.assertEqual(row["locator"], {"id": "node-2", "revision": 1, "content_sha": sha})
                self.assertEqual(row["body"], body)
                self.assertEqual(path.read_bytes(), saved)

    def test_dropping_a_mixed_token_from_one_record_is_detected(self):
        def missing_posting(text):
            terms = ranking.wordset(text)
            return terms - {"api_42"} if "鿿" in text else terms

        with self.assertRaisesRegex(AssertionError, "api_42 posting"):
            self.replay(missing_posting, ranking.wordset)

    def test_old_and_current_stores_reopen_each_others_indexes(self):
        old, current = synthetic.wordset, shadow.wordset
        for writer, reader in ((old, current), (current, old), (current, current)):
            with self.subTest(writer=writer.__module__, reader=reader.__module__):
                self.replay(writer, reader)
