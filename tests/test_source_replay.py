"""Source identity is part of a write, independent of the entry point (#72 C)."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from framework import model, write_token
from shadow_runtime import surface

ROOT = Path(__file__).resolve().parents[1]
AT, NOW = surface.parse_instant("2026-01-01T00:00:00Z")


def old_fingerprint(request):
    # Pre-upgrade algorithm, independent of the current model.
    body = {k: v for k, v in request.items() if k != "source_attribution"}
    data = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(data).hexdigest()


def create(source="origin-A", token="one"):
    return surface.write_request(token, "orchid", AT, ["writer"], 0, source_id=source,
                                 principal="writer")


def modify():
    return dict(create("editor", "two"), kind="Write.modify", node_id="node-1",
                expected_revision=1, content="iris")


class SourceReplayTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        surface.write_marker(self.root, "local")
        self.context = surface.context("writer", "local", 3)

    def send(self, request):
        return surface.open_store(self.root).execute(request, self.context, NOW, trusted_session_id="fixture")

    def legacy(self, request):
        with mock.patch.object(write_token, "request_fingerprint", old_fingerprint):
            reply = self.send(request)
        self.assertEqual(reply["outcome"], "ok")
        receipt = reply["historical_receipt"]
        self.assertEqual(receipt["fingerprint"], old_fingerprint(request))
        return receipt

    def assert_conflict(self, request):
        reply = self.send(request)
        self.assertEqual(reply["error_code"], "TOKEN_PAYLOAD_CONFLICT")
        self.assertIsNone(reply["historical_receipt"])

    def verify(self, verifier):
        return surface.open_store(self.root).verify_record(
            node_id="node-1", expected_revision=1, verifier_id=verifier, scope="restore",
            method_allowed=True, credential_exists=True, credential_time=NOW - 1, verified_at=NOW)

    def test_origin_and_kind_bound_without_changing_the_original_proof_subject(self):
        first = self.send(create())["historical_receipt"]
        self.assert_conflict(create("origin-B"))
        self.assert_conflict(dict(create(), source_attribution=dict(source_kind="tool", source_id="origin-A")))
        self.assertEqual(self.send(create())["historical_receipt"], first)
        self.assertFalse(self.verify("origin-A"))
        self.assertTrue(self.verify("reviewer"))
        proof, = (self.root / "verifications").glob("*.json")
        self.assertEqual(json.loads(proof.read_text("utf-8"))["source_id"], "origin-A")
        self.assertEqual(surface.store_status(self.root, "local")["node_revisions"], 1)

    def test_modified_revision_and_in_flight_intent_bind_origin(self):
        self.send(create())
        receipt = self.send(modify())["historical_receipt"]
        self.assertEqual(receipt["revision"], 2)
        changed = modify()
        changed["source_attribution"]["source_id"] = "different"
        self.assert_conflict(changed)
        self.assertEqual(self.send(modify())["historical_receipt"], receipt)
        args = dict(token=None, token_corrupt=False, intent={"fingerprint": receipt["fingerprint"]},
                    intent_corrupt=False)
        self.assertEqual(write_token.decide_write(modify(), **args).action, "query_only")
        self.assertEqual(write_token.decide_write(changed, **args).action, "conflict")

    def test_legacy_replay_checks_original_revision_after_a_later_edit(self):
        original = self.legacy(create())
        edited = self.legacy(modify())
        self.assertEqual(self.send(create())["historical_receipt"], original)
        self.assertEqual(self.send(modify())["historical_receipt"], edited)
        self.assert_conflict(create("editor"))
        self.assert_conflict(dict(modify(), source_attribution=create()["source_attribution"]))
        self.assert_conflict(dict(create(), content="changed"))
        query = dict(kind="Read.receipt", operation="Write.create", caller_token="one")
        self.assertEqual(self.send(query)["historical_receipt"], original)
        self.assertEqual(surface.store_status(self.root, "local")["node_revisions"], 2)

    def test_literal_old_transport_names_are_not_aliases_or_wildcards(self):
        for name in ("adapter", "mcp"):
            receipt = self.legacy(create(name, name))
            self.assertEqual(self.send(create(name, name))["historical_receipt"], receipt)
            for other in ("writer", "mcp" if name == "adapter" else "adapter"):
                self.assert_conflict(create(other, name))
            query = dict(kind="Read.receipt", operation="Write.create", caller_token=name)
            self.assertEqual(self.send(query)["historical_receipt"], receipt)
        self.assertNotEqual(model.request_fingerprint(create("mcp")), model.request_fingerprint(create("adapter")))

    def test_missing_or_damaged_legacy_evidence_cannot_authorize_a_retry(self):
        self.legacy(create())
        store = surface.open_store(self.root)
        meta = store._meta_path("node-1", 1)
        raw = meta.read_bytes()
        for damaged in (b"{}", None):
            if damaged is None:
                meta.unlink()
            else:
                meta.write_bytes(damaged)
            reply = self.send(create())
            self.assertEqual(reply["error_code"], "INTEGRITY_FAILURE")
            self.assertIsNone(reply["historical_receipt"])
            meta.write_bytes(raw)
        self.assertEqual(self.send(create())["outcome"], "ok")

    def test_legacy_source_check_cannot_be_skipped_by_reordering_or_changing_time(self):
        original = self.legacy(create())
        self.assertEqual(self.send(dict(reversed(list(create().items()))))["historical_receipt"], original)
        later = deepcopy(create())
        later["bitemporal"]["effective"]["start"]["value"] = "2026-01-02T00:00:00Z"
        self.assert_conflict(later)
        changed = create()
        changed["source_attribution"]["source_kind"] = "document"
        self.assert_conflict(changed)

    def test_cross_process_cli_and_mcp_retries_use_the_writer_in_both_directions(self):
        def run(script, args, stdin=""):
            command = [sys.executable, "-X", "utf8", "-B", "scripts/" + script]
            if script == "lingshu_cli.py":
                command.append("write")
            result = subprocess.run([*command, "--root", str(self.root), *args],
                                    cwd=ROOT, env=dict(os.environ, PYTHONUTF8="1"), input=stdin,
                                    encoding="utf-8", shell=False, timeout=45, check=True, capture_output=True)
            return json.loads(result.stdout)

        def cli(token):
            return run("lingshu_cli.py", ["--as-principal", "writer", "--content", "orchid",
                                           "--at", AT, "--token", token, "--sensitivity", "0"])

        def mcp(token):
            message = dict(jsonrpc="2.0", id=1, method="tools/call",
                           params=dict(name="memory_write", arguments=dict(content="orchid", at=AT,
                                                                           token=token, sensitivity=0)))
            reply = run("lingshu_mcp.py", ["--principal", "writer"], json.dumps(message) + "\n")
            self.assertFalse(reply["result"]["isError"])
            return json.loads(reply["result"]["content"][0]["text"])

        for token, first, second in (("cli-first", cli, mcp), ("mcp-first", mcp, cli)):
            initial, retry = first(token), second(token)
            self.assertEqual(initial["node_id"], retry["node_id"])
            self.assertEqual(initial["revision"], retry["revision"])
            self.assert_conflict(create("origin-B", token))
            store = surface.open_store(self.root)
            meta = store._read_meta_verified(store._meta_path(initial["node_id"], 1))
            self.assertEqual(meta["source_attribution"], {"source_kind": "human", "source_id": "writer"})
        self.assertFalse(self.verify("writer"))
        self.assertTrue(self.verify("reviewer"))
        self.assertEqual(surface.store_status(self.root, "local")["node_revisions"], 2)

    def test_mutant_omitting_attribution_reproduces_false_replay(self):
        with mock.patch.object(write_token, "request_fingerprint", old_fingerprint):
            first = self.send(create())
            second = self.send(create("origin-B"))
        self.assertEqual(first["outcome"], "ok")
        self.assertEqual(second["historical_receipt"], first["historical_receipt"])
