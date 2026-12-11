"""Issue #72 D. Differential observations at the ordinary MCP boundary."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from scripts import lingshu_mcp as mcp
from shadow_runtime import bucket_index, surface
from shadow_runtime.host_session import Grant, HostReader

AT, NOW = surface.parse_instant("2026-01-01T12:00:00Z")


class HostedPrivacy(unittest.TestCase):
    def setUp(self):
        self.new_store()

    def new_store(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        surface.write_marker(self.root, "local")
        self.store = surface.open_store(self.root)
        self.grant = Grant("fixture", "local", "bob", 0, 1, 1, NOW + 300)
        self.server = self.connect()
        self.sequence = 0

    def connect(self):
        return mcp.HostedServer(HostReader(self.root, resolve=lambda: self.grant, clock=lambda: NOW))

    def seed(self, text, *, hidden=False, edit=None, deferred=False):
        self.sequence += 1
        readers = ["alice"] if hidden else ["alice", "bob"]
        req = surface.write_request(str(self.sequence), text, AT, readers, 0, principal="alice")
        if edit:
            req.update(kind="Write.modify", node_id=edit, expected_revision=1)
        if deferred:
            req["condition_space"]["method"] = {"state": "unknown"}
        result = self.store.execute(req, surface.context("alice", "local", 3), NOW,
                                    trusted_session_id="writer")
        self.assertEqual(result["outcome"], "ok", result)
        return result["historical_receipt"]["node_id"]

    def invoke(self, name, *, server=None, failed=False, **args):
        msg = dict(jsonrpc="2.0", id=1, method="tools/call", params=dict(name=name, arguments=args))
        reply = mcp.handle(server or self.server, msg)
        self.assertIn("result", reply, reply)
        self.assertEqual(reply["result"]["isError"], failed, reply)
        return json.loads(reply["result"]["content"][0]["text"])

    def search(self, query="orchid", **args):
        return self.invoke("memory_read", **dict({"query": query, "limit": 1, "at": AT}, **args))

    def get(self, token, **args):
        return self.invoke("memory_get", node_id=token, at=AT, **args)

    def ref(self, page):
        locator = page["hits"][0]["locator"]
        self.assertEqual(set(locator), {"id"})
        self.assertRegex(locator["id"], r"^ref-[0-9a-f]{64}$")
        return locator["id"]

    def test_zero_and_thirty_hidden_give_same_public_page_and_get(self):
        observations = []
        for count in (0, 30):
            if count:
                self.new_store()
            for _ in range(count):
                self.seed("orchid secret", hidden=True)
            self.assertEqual(self.search(), {"hits": [], "records": 0, "next_cursor": None})
            body = "orchid " + "x" * 450
            raw = self.seed(body)
            page = self.search()
            ref = self.ref(page)
            self.assertEqual((page["records"], page["next_cursor"]), (1, None))
            self.assertTrue(page["hits"][0]["truncated"])
            full = self.get(ref)
            self.assertEqual(full, dict(found=True, node_id=ref, locator={"id": ref}, body=body,
                                        body_length=len(body), truncated=False))
            observations.append(json.dumps([page, full], sort_keys=True).replace(ref, "<ref>"))
            operator = mcp.Server(self.root, "local", "bob", 0, "operator")
            self.assertEqual(operator.call("memory_status", {})[1]["node_revisions"], count + 1)
            self.assertEqual(operator.call("memory_get", dict(node_id=raw, at=AT))[1]["body"], body)
            self.assertNotIn("memory_status", self.server.tools)
        self.assertEqual(observations[0], observations[1])

    def test_physical_id_is_not_a_term_or_ranking_signal(self):
        for _ in range(8):
            self.seed("private", hidden=True)
        self.assertEqual(self.seed("orchid alpha"), "node-9")
        self.assertEqual(self.seed("orchid bravo"), "node-10")
        for query in ("node", "9", "10", "node-10"):
            self.assertEqual(self.search(query)["records"], 0)
        for query in ("orchid", "orchid 10", "最早"):
            page = self.search(query, limit=2)
            self.assertEqual([hit["body"] for hit in page["hits"]], ["orchid alpha", "orchid bravo"])
        self.seed("node 10 is actual text")
        self.assertEqual(self.search("10")["hits"][0]["body"], "node 10 is actual text")

    def test_hidden_rows_cannot_spend_the_day_scan_budget(self):
        self.seed("secret", hidden=True)
        self.seed("unrelated visible text")
        with mock.patch.object(bucket_index, "MAX_SCAN_PER_BUCKET", 1):
            self.assertEqual(self.search("最早")["hits"][0]["body"], "unrelated visible text")

    def test_raw_foreign_tampered_and_evicted_handles_are_uniform_misses(self):
        raw = self.seed("orchid alpha")
        hidden = self.seed("orchid hidden", hidden=True)
        ref = self.ref(self.search())
        other = self.connect()
        foreign = self.ref(self.search(server=other))
        self.assertNotEqual(ref, foreign)
        with mock.patch.object(self.server.reader, "read", side_effect=AssertionError):
            for token in (raw, hidden, "node-999", foreign, ref + "0", "page-" + ref[4:]):
                self.assertEqual(self.get(token), {"found": False})
        self.assertEqual(self.get(ref, server=other), {"found": False})
        with mock.patch.object(self.server, "MAX_HANDLES", 1):
            self.seed("different")
            self.ref(self.search("different"))
            self.assertEqual(self.get(ref), {"found": False})

    def test_get_rechecks_revision_and_current_access(self):
        for hidden in (False, True):
            self.new_store()
            raw = self.seed("orchid original")
            ref = self.ref(self.search())
            self.seed("orchid replacement", edit=raw, hidden=hidden)
            self.assertEqual(self.get(ref), {"found": False})
            self.assertEqual(self.search()["records"], 0 if hidden else 1)
            if not hidden:
                fresh = self.ref(self.search())
                self.assertNotEqual(ref, fresh)
                self.assertEqual(self.get(fresh)["body"], "orchid replacement")

    def test_hidden_growth_does_not_break_or_change_continuations(self):
        self.seed("orchid alpha")
        self.seed("orchid bravo")
        page = self.search()
        cursor = page["next_cursor"]
        self.assertRegex(cursor, r"^page-[0-9a-f]{64}$")
        second = self.search(cursor=cursor)
        self.assertEqual(second["hits"][0]["body"], "orchid bravo")
        self.assertIsNone(second["next_cursor"])
        hidden = self.seed("orchid secret", hidden=True)
        self.seed("another secret", hidden=True, edit=hidden)
        self.assertEqual(self.search(), page)
        self.assertEqual(self.invoke("memory_read", query="orchid", limit=1, cursor=cursor), second)
        self.seed("orchid third")
        self.assertEqual(self.search(cursor=cursor, failed=True)["error_code"], "POLICY_CHANGED")

    def test_cursor_is_bound_to_query_limit_instant_kind_and_connection(self):
        self.seed("orchid alpha")
        self.seed("orchid bravo")
        page = self.search()
        cursor = page["next_cursor"]
        self.assertEqual(self.get(cursor), {"found": False})
        for change in (dict(query="alpha"), dict(limit=2), dict(at="2026-01-01T12:00:01Z"),
                       dict(cursor=self.ref(page)), dict(cursor=cursor + "0"), dict(server=self.connect())):
            result = self.search(failed=True, **dict({"cursor": cursor}, **change))
            self.assertEqual(result, dict(outcome="error", error_code="POLICY_CHANGED",
                                          next_action="refresh_snapshot"))

    def test_unresolved_condition_cannot_be_probed_by_id_or_invalidate_a_page(self):
        self.seed("orchid alpha")
        self.seed("orchid bravo")
        first = self.search()
        self.seed("orchid unresolved", deferred=True)
        self.assertEqual(self.search("3")["records"], 0)
        self.assertEqual(self.search(), first)
        self.assertEqual(self.search(cursor=first["next_cursor"])["records"], 1)

    def test_damage_still_blocks_delivery_without_operator_details(self):
        self.seed("orchid")
        ref = self.ref(self.search())
        (self.root / "audit/audit.jsonl").write_bytes(b"")
        for result in (self.search(failed=True), self.get(ref, failed=True)):
            self.assertEqual(result, dict(outcome="error", error_code="INTEGRITY_FAILURE",
                                          next_action="reconcile_audit"))

    def test_mutation_using_operator_search_exposes_number_and_growth(self):
        self.seed("orchid alpha")
        self.seed("orchid bravo")
        self.assertEqual(self.search("2")["records"], 0)
        with mock.patch.object(surface, "open_store", return_value=self.store):
            self.assertEqual(self.search("2")["hits"][0]["body"], "orchid bravo")
            cursor = self.search()["next_cursor"]
            self.seed("hidden", hidden=True)
            self.assertEqual(self.search(cursor=cursor, failed=True)["error_code"], "POLICY_CHANGED")
