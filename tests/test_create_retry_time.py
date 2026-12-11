"""Committed create retries reuse only an omitted adapter time (#72 F)."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from framework import write_token
from scripts import lingshu_mcp as mcp
from shadow_runtime import surface
from shadow_runtime.store import InjectedCrash
from test_source_replay import old_fingerprint

ROOT = Path(__file__).resolve().parents[1]
A, FIRST = surface.parse_instant("2026-01-01T00:00:00Z")
B, LATER = surface.parse_instant("2026-01-02T00:00:00Z")


class CreateRetryTime(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        surface.write_marker(self.root, "local")
        self.ctx = surface.context("writer", "local", 3)
        self.store = surface.open_store(self.root)

    def request(self, at=A, token="one"):
        return surface.write_request(token, "orchid", at, ["writer"], 0, principal="writer")

    def send(self, req, implicit=False, **options):
        return self.store.execute(req, self.ctx, LATER, reuse_create_time=implicit, **options)

    def test_both_process_directions_omit_time_and_cross_a_clock_boundary(self):
        # Independent interpreters. Advance only the adapter clock, without a sleep.
        def run(entry, token, clock):
            code = """
import runpy,sys
from shadow_runtime import surface
original=surface.parse_instant
clock=sys.argv.pop(1)
surface.parse_instant=lambda value: original(value.strip() or clock)
runpy.run_module(sys.argv.pop(1),run_name='__main__')
"""
            command = [sys.executable, "-X", "utf8", "-B", "-c", code, clock, "scripts.lingshu_" + entry]
            if entry == "cli":
                command += ["write", "--as-principal", "writer", "--content", "orchid", "--token", token]
                wire = ""
            else:
                command += ["--principal", "writer"]
                wire = json.dumps(dict(jsonrpc="2.0", id=1, method="tools/call",
                                       params=dict(name="memory_write", arguments=dict(token=token, content="orchid")))) + "\n"
            result = subprocess.run(command + ["--root", str(self.root)], cwd=ROOT, shell=False,
                                    input=wire, capture_output=True, encoding="utf-8", timeout=45,
                                    env=dict(os.environ, PYTHONUTF8="1"))
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            payload = json.loads(result.stdout)
            if entry == "mcp":
                self.assertFalse(payload["result"]["isError"], payload)
                payload = json.loads(payload["result"]["content"][0]["text"])
            return payload["node_id"], payload["revision"]

        for first, second in (("cli", "mcp"), ("mcp", "cli")):
            initial = run(first, first, A)
            self.assertEqual(run(second, first, B), initial)
            meta = self.store._read_meta_verified(self.store._meta_path(*initial))
            self.assertEqual(meta["bitemporal"]["effective"]["start"]["value"], A)
        self.assertEqual(surface.store_status(self.root, "local")["node_revisions"], 2)

    def test_explicit_change_conflicts_but_omitted_retry_preserves_original(self):
        server = mcp.Server(self.root, "local", "writer", 3, "fixture")
        args = dict(token="one", content="orchid", sensitivity=0, at=A)
        refused, first = server.call("memory_write", args)
        self.assertFalse(refused)
        for value in ("", "  ", A):
            self.assertEqual(server.call("memory_write", dict(args, at=value)), (False, first))
        self.assertEqual(server.call("memory_write", dict(args, at=B))[1]["error_code"], "TOKEN_PAYLOAD_CONFLICT")
        with self.assertRaisesRegex(ValueError, "INVALID_INSTANT"):
            server.call("memory_write", dict(args, at="invalid"))

    def test_only_starts_are_reused_and_direct_callers_stay_strict(self):
        first = self.send(self.request())["historical_receipt"]
        later = self.request(B)
        unchanged = deepcopy(later)
        self.assertEqual(self.send(later)["error_code"], "TOKEN_PAYLOAD_CONFLICT")
        self.assertEqual(self.send(later, True)["historical_receipt"], first)
        self.assertEqual(later, unchanged)
        shorter = deepcopy(later)
        shorter["bitemporal"]["effective"]["end"]["value"] = "2028-01-01T00:00:00Z"
        for changed in (dict(later, content="other"), dict(later, reader_ceiling=["other", "writer"]),
                        dict(later, declared_sensitivity=1), shorter,
                        dict(later, source_attribution=dict(source_kind="human", source_id="other"))):
            result = self.send(changed, True)
            self.assertEqual(result["error_code"], "TOKEN_PAYLOAD_CONFLICT")
            self.assertIsNone(result["historical_receipt"])

    def test_original_revision_survives_edit_but_damaged_evidence_fails_closed(self):
        first = self.send(self.request())["historical_receipt"]
        edit = dict(self.request(B, "edit"), kind="Write.modify", node_id="node-1",
                    expected_revision=1, content="new")
        self.assertEqual(self.send(edit)["outcome"], "ok")
        self.assertEqual(self.send(self.request(B), True)["historical_receipt"], first)
        for path in (self.store._meta_path("node-1", 1), self.store._md_path("node-1", 1)):
            raw = path.read_bytes()
            path.write_bytes(b"{}")
            result = self.send(self.request(B), True)
            self.assertEqual(result["error_code"], "INTEGRITY_FAILURE")
            self.assertIsNone(result["historical_receipt"])
            path.write_bytes(raw)
        self.assertEqual(self.send(self.request(B), True)["historical_receipt"], first)

    def test_legacy_hash_still_checks_source_after_time_binding(self):
        with mock.patch.object(write_token, "request_fingerprint", old_fingerprint):
            first = self.send(self.request())["historical_receipt"]
        self.assertEqual(self.send(self.request(B), True)["historical_receipt"], first)
        other = dict(self.request(B), source_attribution=dict(source_kind="human", source_id="other"))
        self.assertEqual(self.send(other, True)["error_code"], "TOKEN_PAYLOAD_CONFLICT")

    def test_omitted_time_does_not_revive_cancelled_or_incomplete_writes(self):
        cancel = dict(kind="Operation.cancel", target_operation="Write.create", caller_token="one",
                      fencing_epoch=1, reason="fixture")
        self.assertEqual(self.send(cancel)["error_code"], "CANCELLED")
        self.assertEqual(self.send(self.request(B), True)["error_code"], "CANCELLED")

        def crash(stage, _path):
            if stage == "token:before_replace":
                raise InjectedCrash(stage)

        with self.assertRaises(InjectedCrash):
            self.send(self.request(A, "pending"), True, fault_hook=crash)
        replay = self.send(self.request(B, "pending"), True)
        self.assertNotEqual(replay["outcome"], "ok")
        self.assertIsNone(replay["historical_receipt"])
        self.assertLessEqual(surface.store_status(self.root, "local")["node_revisions"], 1)

    def test_concurrent_first_writes_agree_on_one_receipt_and_revision(self):
        def submit(at):
            return surface.open_store(self.root).execute(self.request(at), self.ctx, LATER, reuse_create_time=True)
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(submit, [A, B] * 3))
        self.assertTrue(all(r["outcome"] == "ok" for r in results), results)
        self.assertTrue(all(r["historical_receipt"] == results[0]["historical_receipt"] for r in results))
        self.assertEqual(surface.store_status(self.root, "local")["node_revisions"], 1)

    def test_reuse_cannot_rewind_authentication_or_cross_principal_scope(self):
        self.send(self.request())
        expired = dict(self.ctx, expires_at=FIRST + 1)
        denied = self.store.execute(self.request(B), expired, LATER, reuse_create_time=True)
        self.assertEqual(denied["error_code"], "AUTH_REQUIRED")
        other = surface.write_request("one", "orchid", B, ["other"], 0, principal="other")
        fresh = self.store.execute(other, dict(self.ctx, principal="other"), LATER, reuse_create_time=True)
        self.assertEqual(fresh["historical_receipt"]["node_id"], "node-2")
        meta = self.store._read_meta_verified(self.store._meta_path("node-2", 1))
        self.assertEqual(meta["bitemporal"]["effective"]["start"]["value"], B)

    def test_mutation_treating_explicit_change_as_omission_would_hide_a_conflict(self):
        server = mcp.Server(self.root, "local", "writer", 3, "fixture")
        args = dict(token="one", content="orchid", at=A)
        first = server.call("memory_write", args)
        self.assertFalse(first[0])
        self.assertTrue(server.call("memory_write", dict(args, at=B))[0])
        with mock.patch.object(surface, "at_was_explicit", return_value=False):
            self.assertEqual(server.call("memory_write", dict(args, at=B)), first)
