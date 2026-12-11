"""Adversarial host/stdio boundary tests. Only synthetic principals and records."""
from dataclasses import replace
import inspect
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from scripts import lingshu_mcp as mcp
from shadow_runtime import host_session, surface
from shadow_runtime.host_session import Grant, HostReader, SessionDenied

ROOT = Path(__file__).resolve().parents[1]
AT, START = surface.parse_instant("2026-01-01T00:00:00Z")
NOW = START + 60
ALICE = Grant("s1", "local", "alice", 3, 1, 1, NOW + 60)


def call(name="memory_read", **args):
    return {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": name, "arguments": {"at": AT, **args}}}


def payload(reply):
    return json.loads(reply["result"]["content"][0]["text"])


class HostedReads(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        surface.write_marker(self.root, "local")
        self.grant = ALICE
        self.now = NOW

    def connect(self, cls=HostReader):
        return cls(self.root, resolve=lambda: self.grant, clock=lambda: self.now)

    def seed(self, body, level=0, principal="alice"):
        write = surface.write_request(body, body, AT, [principal], level, principal=principal)
        result = surface.open_store(self.root).execute(
            write, surface.context(principal, "local", 3), START, trusted_session_id="writer")
        self.assertEqual(result["outcome"], "ok")
        return result["historical_receipt"]["node_id"]

    def test_host_owns_process_identity_despite_argv_env_and_wire(self):
        alice = self.seed("orchid-alice")
        self.seed("orchid-bob", principal="bob")
        # The trusted launcher owns its interpreter, imports, root and resolver.
        launcher = f"""
import sys
sys.path.insert(0, {str(ROOT)!r})
from scripts.lingshu_mcp import serve_hosted
from shadow_runtime.host_session import Grant
def resolve():
    return Grant("s2", "local", "bob", 0, 1, 1, 4000000000)
raise SystemExit(serve_hosted({str(self.root)!r}, resolve=resolve, stream=sys.stdin.buffer))
"""
        forged = call(query="orchid")
        forged["params"].update(principal="alice", _meta={"principal": "alice", "clearance": 3})
        messages = [forged, call("memory_get", node_id=alice)]
        for key in ("principal", "tenant", "root", "session", "clearance", "auth_epoch", "profile"):
            messages.append(call(query="orchid", **{key: "alice"}))
        proc = subprocess.run(
            [sys.executable, "-I", "-X", "utf8", "-B", "-c", launcher,
             "--principal", "alice", "--clearance", "3", "--tenant", "other", "--root", "other"],
            cwd=self.root, env=dict(os.environ, PYTHONUTF8="1", LINGSHU_PRINCIPAL="alice",
                                    LINGSHU_CLEARANCE="3", LINGSHU_TENANT="other"),
            input="".join(json.dumps(item) + "\n" for item in messages),
            capture_output=True, check=True, shell=False, text=True, encoding="utf-8", timeout=30)
        replies = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual(len(replies), len(messages))
        self.assertEqual([hit["body"] for hit in payload(replies[0])["hits"]], ["orchid-bob"])
        self.assertNotIn("orchid-alice", proc.stdout + proc.stderr)
        self.assertFalse(payload(replies[1]).get("found"))
        for reply in replies[2:]:
            self.assertEqual(reply["error"]["code"], -32602)

    def test_operator_tools_absent_even_for_direct_calls_and_notifications(self):
        server = mcp.HostedServer(self.connect())
        reply = mcp.handle(server, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        self.assertEqual({tool["name"] for tool in reply["result"]["tools"]}, {"memory_read", "memory_get"})
        with mock.patch.object(server, "call", side_effect=AssertionError) as invoke:
            for name in ("memory_status", "memory_write"):
                msg = call(name)
                self.assertEqual(mcp.handle(server, msg)["error"]["code"], -32602)
                del msg["id"]
                self.assertIsNone(mcp.handle(server, msg))
            invoke.assert_not_called()
        for request in (surface.read_request("x", AT, 1, include_provenance=True),
                        surface.write_request("x", "x", AT, ["alice"], 0)):
            with self.assertRaises(SessionDenied):
                server.reader.read(request)

    def test_level_zero_get_search_and_mutation_control(self):
        visible = self.seed("orchid-open")
        private = self.seed("orchid-restricted", level=1)
        server = mcp.HostedServer(self.connect())
        locator = payload(mcp.handle(server, call(query="orchid")))["hits"][0]["locator"]
        self.assertNotEqual(locator["id"], visible)
        self.assertEqual(payload(mcp.handle(server, call("memory_get", node_id=locator["id"])))["body"], "orchid-open")
        self.assertEqual(server.reader.read(surface.get_request(private, AT))["error_code"], "NOT_FOUND_OR_DENIED")
        self.assertFalse(payload(mcp.handle(server, call("memory_get", node_id=private))).get("found"))
        query = call(query="orchid")
        self.assertEqual(payload(mcp.handle(server, query))["records"], 1)
        # Prove the fixture detects omission of the clearance cap.
        source = inspect.getsource(HostReader).replace('context["clearance"] = 0', 'pass')
        scope = dict(vars(host_session))
        exec(compile(source, "<uncapped-reader>", "exec"), scope)
        mutant = mcp.HostedServer(self.connect(scope["HostReader"]))
        self.assertEqual(payload(mcp.handle(mutant, query))["records"], 2)

    def test_missing_provider_invalid_grant_and_wrong_store_fail_closed(self):
        for value in (None, vars(ALICE), replace(ALICE, session_id=""), replace(ALICE, tenant="other"),
                      replace(ALICE, principal=""), replace(ALICE, auth_epoch=True),
                      replace(ALICE, clearance=4), replace(ALICE, expires_at=NOW)):
            self.grant = value
            with self.assertRaises(SessionDenied):
                self.connect()
        with self.assertRaises(SessionDenied):
            HostReader(self.root, resolve=None)
        self.grant = ALICE
        marker = self.root / surface.STORE_MARKER
        marker.unlink()
        with self.assertRaises(SessionDenied):
            self.connect()
        for text in ('{"format":true,"tenant":"local"}', '{"format":1,"tenant":"other","tenant":"local"}', '{'):
            marker.write_text(text, encoding="utf-8")
            with self.assertRaises(SessionDenied):
                self.connect()

    def test_every_change_invalidates_even_if_original_grant_returns(self):
        for key, value in dict(session_id="s2", tenant="other", principal="bob", clearance=2,
                               auth_epoch=2, policy_generation=2, expires_at=NOW + 100).items():
            with self.subTest(field=key):
                reader = self.connect()
                self.grant = replace(ALICE, **{key: value})
                with self.assertRaises(SessionDenied):
                    reader.read(surface.read_request("orchid", AT, 1))
                self.grant = ALICE
                with self.assertRaises(SessionDenied):
                    reader.check_live()
        reader = self.connect()
        surface.write_marker(self.root, "other")
        with self.assertRaises(SessionDenied):
            reader.check_live()

    def test_query_time_cannot_extend_grant_or_hide_clock_rollback(self):
        self.seed("orchid")
        for invalid in (ALICE.expires_at, NOW - 1, True):
            self.now = NOW
            server = mcp.HostedServer(self.connect())
            self.assertEqual(payload(mcp.handle(server, call(query="orchid")))["records"], 1)
            self.now = invalid
            reply = mcp.handle(server, call(query="orchid"))
            self.assertEqual(reply["error"]["message"], "AUTH_REQUIRED")
            self.assertNotIn("orchid", str(reply))

    def test_cursor_is_not_transferable_even_with_identical_grant(self):
        self.seed("orchid-1")
        self.seed("orchid-2")
        server = mcp.HostedServer(self.connect())
        page = payload(mcp.handle(server, call(query="orchid", limit=1)))
        self.assertTrue(page["next_cursor"])
        again = call(query="orchid", limit=1, cursor=page["next_cursor"])
        other = mcp.handle(mcp.HostedServer(self.connect()), again)
        self.assertTrue(other["result"]["isError"])
        self.assertNotIn("orchid-", str(other))
        self.assertEqual(payload(mcp.handle(server, again))["records"], 1)

    def test_revoked_before_emit_discards_entire_batch_and_closes_stream(self):
        self.seed("orchid-1")
        server = mcp.HostedServer(self.connect())
        frame = json.dumps([call(query="orchid"), call(query="orchid")]).encode() + b"\n"
        stream = io.BytesIO(frame * 2)
        real = mcp.handle

        def revoke_after_dispatch(*args):
            reply = real(*args)
            self.assertIn("orchid-1", str(reply))
            self.grant = None
            return reply

        with mock.patch.object(mcp, "handle", revoke_after_dispatch), mock.patch.object(mcp, "emit") as emit:
            self.assertEqual(mcp._serve(server, stream), 1)
            emit.assert_called_once_with(mcp.error(None, -32603, "AUTH_REQUIRED"))
            self.assertEqual(stream.read(), frame)

    def test_resolver_error_during_read_is_terminal_and_redacted(self):
        self.seed("orchid")
        resolve = mock.Mock(side_effect=[ALICE, ALICE, RuntimeError("private detail"), ALICE])
        reader = HostReader(self.root, resolve=resolve, clock=lambda: NOW)
        reply = mcp.handle(mcp.HostedServer(reader), call(query="orchid"))
        self.assertEqual(reply, mcp.error(1, -32603, "AUTH_REQUIRED"))
        with self.assertRaises(SessionDenied):
            reader.check_live()
