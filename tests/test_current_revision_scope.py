"""Issue #72 E. No history oracle in effective-time search or get."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from scripts import lingshu_mcp as mcp
from shadow_runtime import surface
from shadow_runtime.host_session import Grant, HostReader
from test_cli import invoke

FIRST, T1 = surface.parse_instant("2026-01-01T12:00:00Z")
LATER, T3 = surface.parse_instant("2026-01-03T12:00:00Z")
BEFORE = "2026-01-03T11:59:59Z"
EMPTY = {"hits": [], "records": 0, "next_cursor": None}


class CurrentRevisionScope(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        surface.write_marker(self.root, "local")
        self.store = surface.open_store(self.root)

    def write(self, *, edit=False, share=False):
        at, now, text = (LATER, T3, "orchid new") if edit else (FIRST, T1, "orchid old")
        req = surface.write_request(text, text, at, ["alice", "bob"] if share else ["alice"],
                                    0, principal="alice")
        if edit:
            req.update(kind="Write.modify", node_id="node-1", expected_revision=1)
        result = self.store.execute(req, surface.context("alice", "local", 3), now,
                                    trusted_session_id="fixture")
        self.assertEqual(result["outcome"], "ok")

    def host(self, who):
        grant = Grant("fixture", "local", who, 0, 1, 1, T3 + 60)
        return mcp.HostedServer(HostReader(self.root, resolve=lambda: grant, clock=lambda: T3))

    def operator(self):
        return mcp.Server(self.root, "local", "alice", 0, "fixture")

    def cli(self, command, at, *args):
        proc = invoke(command, "--root", str(self.root), "--as-principal", "alice", "--at", at, *args)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        result = json.loads(proc.stdout)
        result.pop("root")
        return result

    def test_help_and_tool_discovery_explain_scope_even_on_empty_store(self):
        for command in ("read", "get"):
            proc = invoke(command, "--help")
            self.assertEqual(proc.returncode, 0)
            help_text = " ".join(proc.stdout.split())
            self.assertIn("current revision", help_text)
            self.assertIn("does not prove historical absence", help_text)
        for server in (self.host("bob"), self.operator()):
            response = mcp.handle(server, dict(jsonrpc="2.0", method="tools/list", id=1))
            tools = {tool["name"]: tool for tool in response["result"]["tools"]}
            for name in ("memory_read", "memory_get"):
                tool = tools[name]
                self.assertIn("current revision", tool["inputSchema"]["properties"]["at"]["description"])
                self.assertIn("does not prove historical absence", tool["description"])

    def test_cli_search_and_get_use_current_effective_interval(self):
        self.write()
        for command, args in (("read", ("--query", "orchid")), ("get", ("--node-id", "node-1"))):
            self.assertIn("orchid old", str(self.cli(command, FIRST, *args)))
        self.write(edit=True)
        self.assertEqual(self.cli("read", FIRST, "--query", "orchid"), EMPTY)
        self.assertEqual(self.cli("get", BEFORE, "--node-id", "node-1"), dict(found=False, node_id="node-1"))
        self.assertEqual(self.cli("get", LATER, "--node-id", "node-1")["body"], "orchid new")
        self.assertEqual(self.cli("read", LATER, "--query", "orchid")["hits"][0]["body"], "orchid new")

    def test_operator_and_host_keep_empty_and_out_of_range_indistinguishable(self):
        for server in (self.operator(), self.host("alice")):
            self.assertEqual(server.call("memory_read", dict(query="orchid", at=FIRST)), (False, EMPTY))
        self.write()
        alice, bob = self.host("alice"), self.host("bob")
        self.assertEqual(alice.call("memory_read", dict(query="orchid", at=FIRST))[1]["records"], 1)
        self.write(edit=True)
        for server in (self.operator(), alice):
            for at in (FIRST, BEFORE):
                self.assertEqual(server.call("memory_read", dict(query="orchid", at=at)), (False, EMPTY))
            hit = server.call("memory_read", dict(query="orchid", at=LATER))[1]["hits"][0]
            token = hit["locator"]["id"]
            self.assertFalse(server.call("memory_get", dict(node_id=token, at=FIRST))[1]["found"])
            self.assertEqual(server.call("memory_get", dict(node_id=token, at=LATER))[1]["body"], "orchid new")
        for at in (FIRST, BEFORE, LATER):
            self.assertEqual(bob.call("memory_read", dict(query="orchid", at=at)), (False, EMPTY))

    def test_old_time_and_previous_handle_cannot_restore_revoked_access(self):
        self.write(share=True)
        bob = self.host("bob")
        token = bob.call("memory_read", dict(query="orchid", at=FIRST))[1]["hits"][0]["locator"]["id"]
        self.assertEqual(bob.call("memory_get", dict(node_id=token, at=FIRST))[1]["body"], "orchid old")
        self.write(edit=True)
        for at in (FIRST, LATER):
            self.assertEqual(bob.call("memory_get", dict(node_id=token, at=at)), (False, {"found": False}))
            self.assertEqual(bob.call("memory_read", dict(query="orchid", at=at)), (False, EMPTY))

    def test_mutation_dropping_effective_time_would_return_new_body_in_the_past(self):
        self.write()
        self.write(edit=True)
        request = dict(query="orchid", at=FIRST)
        server = self.operator()
        self.assertEqual(server.call("memory_read", request), (False, EMPTY))
        with mock.patch("framework.read_search.bitemporal_match", return_value="MATCH"):
            leaked = server.call("memory_read", request)[1]["hits"][0]
            self.assertEqual(leaked["body"], "orchid new")
