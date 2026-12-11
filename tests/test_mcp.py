"""Stdio MCP adapter: protocol shape and one end-to-end round trip."""
import json
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


import importlib.util


def load_adapter():
    path = ROOT / "scripts" / "lingshu_mcp.py"
    spec = importlib.util.spec_from_file_location("lingshu_mcp_adapter", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def request(rid, method, params=None):
    message = {"jsonrpc": "2.0", "id": rid, "method": method}
    if params is not None:
        message["params"] = params
    return json.dumps(message, ensure_ascii=False)


class McpTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = self.temp.name
        subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_cli.py",
                        "init", "--root", self.root], cwd=ROOT, check=True,
                       capture_output=True, text=True, encoding="utf-8", env=dict(os.environ, PYTHONUTF8="1"))

    def tearDown(self):
        self.temp.cleanup()

    def converse(self, messages, *options):
        payload = "\n".join(messages) + "\n"
        proc = subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_mcp.py",
                               "--root", self.root, *options], cwd=ROOT, input=payload, capture_output=True,
                              text=True, encoding="utf-8", errors="replace",
                              env=dict(os.environ, PYTHONUTF8="1"), shell=False, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        lines = [line for line in proc.stdout.splitlines() if line.strip()]
        return [json.loads(line) for line in lines]

    def test_initialize_lists_tools_and_reports_version(self):
        replies = self.converse([request(1, "initialize", {}), request(2, "tools/list")])
        self.assertEqual(replies[0]["result"]["protocolVersion"], "2024-11-05")
        self.assertEqual(replies[0]["result"]["capabilities"]["tools"]["listChanged"], False)
        names = [tool["name"] for tool in replies[1]["result"]["tools"]]
        self.assertEqual(names, ["memory_write", "memory_read", "memory_get", "memory_status"])

    def test_codex_config_is_opt_in_and_works_outside_checkout(self):
        def generate(root, *options):
            return subprocess.run(
                [sys.executable, "-X", "utf8", "-B", str(ROOT / "scripts" / "codex_config.py"),
                 "--root", str(root), *options], cwd=self.root, capture_output=True, text=True,
                encoding="utf-8", env=dict(os.environ, PYTHONUTF8="1"), shell=False, timeout=30)

        missing = Path(self.root) / "不存在 missing"
        bad = generate(missing)
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn("STORE_NOT_INITIALISED", bad.stderr)
        self.assertEqual(bad.stdout, "")
        self.assertFalse(missing.exists())
        for options in ([], ["--approve-reads"]):
            result = generate(self.root, *options)
            self.assertEqual(result.returncode, 0, result.stderr)
            config = tomllib.loads(result.stdout)["mcp_servers"]["lingshu"]
            self.assertEqual(set(config["enabled_tools"]), {"memory_read", "memory_get"})
            self.assertTrue(config["required"])
            self.assertEqual(config.get("tools", {}), {
                name: {"approval_mode": "approve"} for name in config["enabled_tools"]
            } if options else {})
            child = subprocess.run(
                [config["command"], *config["args"]], cwd=self.root, capture_output=True,
                input=request(1, "tools/list") + "\n", text=True, encoding="utf-8",
                env=dict(os.environ, PYTHONUTF8="1"), shell=False, timeout=30, check=True)
            tools = json.loads(child.stdout)["result"]["tools"]
            self.assertEqual({tool["name"] for tool in tools}, {"memory_read", "memory_get"})

    def test_read_only_search_and_get_across_processes(self):
        body = "LOTUS " + "文" * 401 + " iris-593"
        write, = self.converse([request(1, "tools/call", {"name": "memory_write",
                                 "arguments": {"content": body, "token": "seed"}})])
        self.assertFalse(write["result"]["isError"])
        listing, search = self.converse([
            request(2, "tools/list"),
            request(3, "tools/call", {"name": "memory_read", "arguments": {"query": "LOTUS"}}),
        ], "--read-only")
        self.assertEqual([t["name"] for t in listing["result"]["tools"]], ["memory_read", "memory_get"])
        hit, = json.loads(search["result"]["content"][0]["text"])["hits"]
        self.assertTrue(hit["truncated"])
        self.assertNotIn("iris-593", hit["body"])
        get, = self.converse([request(4, "tools/call", {"name": "memory_get",
                               "arguments": {"node_id": hit["locator"]["id"]}})], "--read-only")
        full = json.loads(get["result"]["content"][0]["text"])
        self.assertEqual(full["locator"], hit["locator"])
        self.assertEqual(full["body"], body)

    def test_read_only_denies_hidden_tools_even_in_batch_and_notification(self):
        write = {"name": "memory_write", "arguments": {"content": "forbidden", "token": "blocked"}}
        batch = [{"jsonrpc": "2.0", "method": "tools/call", "params": write},
                 json.loads(request(1, "tools/call", write)),
                 json.loads(request(2, "tools/call", {"name": "memory_status"}))]
        replies, = self.converse([json.dumps(batch)], "--read-only")
        self.assertEqual([r["id"] for r in replies], [1, 2])
        for reply in replies:
            self.assertIn("error", reply)
            self.assertEqual(reply["error"]["code"], -32602)
        status, = self.converse([request(3, "tools/call", {"name": "memory_status"})])
        self.assertEqual(json.loads(status["result"]["content"][0]["text"])["node_revisions"], 0)

    def test_write_then_read_round_trip_through_tools(self):
        replies = self.converse([
            request(1, "tools/call", {"name": "memory_write", "arguments": {
                "content": "night shift banana reminder", "token": "tok-1",
                "at": "2026-12-07T10:00:00Z"}}),
            request(2, "tools/call", {"name": "memory_read", "arguments": {
                "query": "banana", "at": "2026-12-07T12:00:00Z"}}),
            request(3, "tools/call", {"name": "memory_status", "arguments": {}}),
        ])
        write = json.loads(replies[0]["result"]["content"][0]["text"])
        self.assertFalse(replies[0]["result"]["isError"])
        self.assertEqual(write["commit_status"], "committed")
        self.assertEqual(write["node_id"], "node-1")
        read = json.loads(replies[1]["result"]["content"][0]["text"])
        self.assertEqual(read["records"], 1)
        self.assertIn("banana", read["hits"][0]["body"])
        status = json.loads(replies[2]["result"]["content"][0]["text"])
        self.assertEqual(status["node_revisions"], 1)

    def test_rejected_write_is_flagged_as_error(self):
        # The adapter principal is local-user here, so naming only alice leaves the
        # writer outside its own ceiling: a malformed call, reported as such.
        replies = self.converse([request(1, "tools/call", {"name": "memory_write", "arguments": {
            "content": "alice only", "token": "tok-1", "readers": ["alice"],
            "at": "2026-12-07T10:00:00Z"}})])
        self.assertEqual(replies[0]["error"]["code"], -32602)
        self.assertEqual(replies[0]["error"]["message"], "INVALID_ARGUMENT")

    def test_unknown_tool_and_method_are_rejected(self):
        replies = self.converse([request(1, "tools/call", {"name": "nope", "arguments": {}}),
                                 request(2, "resources/list")])
        self.assertEqual(replies[0]["error"]["code"], -32602)
        self.assertEqual(replies[1]["error"]["code"], -32601)

    def test_malformed_line_is_reported_without_killing_the_stream(self):
        replies = self.converse(["{not json", request(2, "ping")])
        self.assertEqual(replies[0]["error"]["code"], -32700)
        self.assertEqual(replies[1]["result"], {})


class McpProtocolRegressionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = self.temp.name
        subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_cli.py",
                        "init", "--root", self.root], cwd=ROOT, check=True,
                       capture_output=True, text=True, encoding="utf-8", env=dict(os.environ, PYTHONUTF8="1"))
        self.mcp = load_adapter()
        self.surface = self.mcp.surface

    def tearDown(self):
        self.temp.cleanup()

    def converse(self, frames):
        payload = "".join(json.dumps(frame, ensure_ascii=False) + "\n" for frame in frames)
        proc = subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_mcp.py",
                               "--root", self.root], cwd=ROOT, input=payload, capture_output=True,
                              text=True, encoding="utf-8", errors="replace",
                              env=dict(os.environ, PYTHONUTF8="1"), shell=False, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]

    def test_batch_scalars_and_notifications_do_not_kill_the_stream(self):
        frames = [
            [{"jsonrpc": "2.0", "method": "ping", "id": "a"}, 7, ["nested"], {},
             {"jsonrpc": "2.0", "method": "ping", "id": None}],
            [],
            123,
            "text",
            None,
            [{"jsonrpc": "2.0", "method": "ping", "id": "b"},
             {"jsonrpc": "2.0", "method": "notifications/initialized"}],
            {"jsonrpc": "2.0", "id": "last", "method": "ping"},
        ]
        replies = self.converse(frames)
        self.assertEqual(len(replies), 7, replies)
        batch = replies[0]
        self.assertEqual(len(batch), 5)
        self.assertEqual(batch[0], {"jsonrpc": "2.0", "id": "a", "result": {}})
        for reply in batch[1:4]:
            self.assertIsNone(reply["id"])
            self.assertEqual(reply["error"]["code"], -32600)
        # MCP 2024-11-05 forbids a null id, so it is an invalid request, not a ping.
        self.assertEqual(batch[4], {"jsonrpc": "2.0", "id": None,
                                    "error": {"code": -32600, "message": "Invalid Request: id must not be null"}})
        for reply in replies[1:5]:
            self.assertIsNone(reply["id"])
            self.assertEqual(reply["error"]["code"], -32600)
        self.assertEqual(replies[5], [{"jsonrpc": "2.0", "id": "b", "result": {}}])
        self.assertEqual(replies[6], {"jsonrpc": "2.0", "id": "last", "result": {}})

    def test_wrong_argument_types_are_invalid_params(self):
        server = self.mcp.Server(self.root, "local", "alice", 2, "mcp")
        base = {"content": "body", "token": "token"}
        cases = [
            ("memory_write", dict(base, readers="alice")),
            ("memory_write", dict(base, readers=[1])),
            ("memory_write", dict(base, sensitivity="1")),
            ("memory_write", dict(base, sensitivity=True)),
            ("memory_write", dict(base, sensitivity=-1)),
            ("memory_read", {"query": "body", "limit": 1.5}),
            ("memory_read", {"query": "body", "at": 1}),
            ("memory_read", {}),
            ("memory_read", {"query": "body", "bogus": 1}),
            ("memory_status", []),
        ]
        for name, arguments in cases:
            with self.subTest(tool=name, arguments=arguments):
                reply = self.mcp.handle(server, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                                 "params": {"name": name, "arguments": arguments}})
                self.assertEqual(reply["error"]["code"], -32602)

    def test_instant_and_length_errors_are_distinguishable(self):
        server = self.mcp.Server(self.root, "local", "alice", 2, "mcp")
        bad_at = self.mcp.handle(server, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                          "params": {"name": "memory_read",
                                                     "arguments": {"query": "x", "at": "2026-02-30T10:00:00Z"}}})
        too_long = self.mcp.handle(server, {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                            "params": {"name": "memory_write",
                                                       "arguments": {"token": "t", "content": "x" * 65537}}})
        self.assertEqual(bad_at["error"], {"code": -32602, "message": "INVALID_INSTANT"})
        self.assertEqual(too_long["error"]["code"], -32602)
        self.assertEqual(too_long["error"]["message"], "CONTENT_TOO_LONG")
        self.assertEqual(too_long["error"]["data"],
                         {"limit_chars": 65536, "limit_bytes": 131072, "limit_scope": "content"})

    def test_body_preview_declares_length_and_truncation(self):
        import importlib.util
        preview = self.surface.body_preview("文" * 401, 400)
        self.assertEqual(preview["body"], "文" * 400)
        self.assertEqual(preview["body_length"], 401)
        self.assertTrue(preview["truncated"])
        self.assertEqual(preview["limit"], 400)
        exact = self.surface.body_preview("文" * 400, 400)
        self.assertFalse(exact["truncated"])
        self.assertEqual(self.surface.body_preview("", 400),
                         {"body": "", "body_length": 0, "truncated": False, "limit": 400})

    def test_free_text_from_backend_is_not_echoed(self):
        server = self.mcp.Server(self.root, "local", "alice", 2, "mcp")
        class Boom:
            def execute(self, *args, **kwargs):
                raise ValueError("unexpected value: internal detail")
        with mock.patch.object(self.surface, "open_store", return_value=Boom()):
            reply = self.mcp.handle(server, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                             "params": {"name": "memory_read",
                                                        "arguments": {"query": "x"}}})
        self.assertEqual(reply["error"], {"code": -32603, "message": "INTEGRITY_FAILURE"})


    def test_memory_get_returns_the_full_body_past_the_preview_limit(self):
        body = "长" * 900
        write = self.converse([{"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
            "name": "memory_write", "arguments": {"content": body, "token": "tok-get",
                                                  "at": "2026-12-07T10:00:00Z"}}}])[0]
        self.assertFalse(write["result"]["isError"])
        search = self.converse([{"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
            "name": "memory_read", "arguments": {"query": "长", "at": "2026-12-07T12:00:00Z"}}}])[0]
        hit = json.loads(search["result"]["content"][0]["text"])["hits"][0]
        self.assertEqual(hit["body_length"], 900)
        self.assertTrue(hit["truncated"])
        self.assertEqual(len(hit["body"]), 400)
        fetched = self.converse([{"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {
            "name": "memory_get", "arguments": {"node_id": hit["locator"]["id"],
                                                "at": "2026-12-07T12:00:00Z"}}}])[0]
        payload = json.loads(fetched["result"]["content"][0]["text"])
        self.assertTrue(payload["found"])
        self.assertEqual(payload["body_length"], 900)
        self.assertEqual(payload["body"], body)

    def test_oversized_frame_is_refused_without_losing_the_stream(self):
        payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping",
                              "params": {"blob": "x" * 262144}}) + "\n"
        payload += json.dumps({"jsonrpc": "2.0", "id": 2, "method": "ping"}) + "\n"
        proc = subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_mcp.py",
                               "--root", self.root], cwd=ROOT, input=payload, capture_output=True,
                              text=True, encoding="utf-8", errors="replace",
                              env=dict(os.environ, PYTHONUTF8="1"), shell=False, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        replies = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
        self.assertEqual(replies[0]["error"]["code"], -32600)
        self.assertIn("limit", replies[0]["error"]["message"])
        self.assertEqual(replies[1], {"jsonrpc": "2.0", "id": 2, "result": {}})


    def test_chinese_body_is_cut_by_bytes_with_a_clear_code(self):
        server = self.mcp.Server(self.root, "local", "alice", 2, "mcp")
        ok = self.mcp.handle(server, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
            "name": "memory_write", "arguments": {"token": "tok-cn", "content": "文" * 40000}}})
        self.assertFalse(ok["result"]["isError"], ok)
        over = self.mcp.handle(server, {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
            "name": "memory_write", "arguments": {"token": "tok-cn2", "content": "文" * 44000}}})
        self.assertEqual(over["error"]["code"], -32602)
        self.assertEqual(over["error"]["message"], "CONTENT_TOO_LONG")
        self.assertEqual(over["error"]["data"],
                         {"limit_chars": 65536, "limit_bytes": 131072, "limit_scope": "content"})

    def test_framework_argument_errors_keep_their_code(self):
        server = self.mcp.Server(self.root, "local", "alice", 2, "mcp")
        cases = [
            ({"token": "t-sens", "content": "body", "sensitivity": 4}, "sensitivity must be <= 3, got 4"),
            ({"token": "t-empty", "content": ""}, "content must be at least 1 character(s)"),
        ]
        for arguments, expected in cases:
            with self.subTest(arguments=arguments):
                reply = self.mcp.handle(server, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                                 "params": {"name": "memory_write", "arguments": arguments}})
                self.assertEqual(reply["error"]["code"], -32602)
                self.assertEqual(reply["error"]["message"], expected)
        over_limit = self.mcp.handle(server, {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                              "params": {"name": "memory_read",
                                                         "arguments": {"query": "body", "limit": 101}}})
        self.assertEqual(over_limit["error"]["code"], -32602)
        self.assertEqual(over_limit["error"]["message"], "limit must be <= 100, got 101")

    def test_store_must_be_initialised_before_use(self):
        missing = tempfile.TemporaryDirectory()
        root = Path(missing.name) / "absent"
        server = self.mcp.Server(str(root), "local", "alice", 2, "mcp")
        reply = self.mcp.handle(server, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                         "params": {"name": "memory_write",
                                                    "arguments": {"token": "t", "content": "body"}}})
        self.assertEqual(reply["error"]["code"], -32602)
        self.assertEqual(reply["error"]["message"], "STORE_NOT_INITIALISED")
        self.assertIn("next_action", reply["error"]["data"])
        self.assertFalse(root.exists())
        missing.cleanup()

    def test_status_counts_only_this_tenant(self):
        other = tempfile.TemporaryDirectory()
        env = dict(os.environ, PYTHONUTF8="1")
        subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_cli.py", "init",
                        "--root", other.name, "--tenant", "other"], cwd=ROOT, check=True,
                       capture_output=True, text=True, encoding="utf-8", env=env)
        subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_cli.py", "write",
                        "--root", other.name, "--tenant", "other", "--as-principal", "bob",
                        "--content", "other tenant body", "--token", "t-other"],
                       cwd=ROOT, check=True, capture_output=True, text=True, encoding="utf-8", env=env)
        server = self.mcp.Server(other.name, "local", "alice", 2, "mcp")
        reply = self.mcp.handle(server, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                         "params": {"name": "memory_status", "arguments": {}}})
        payload = json.loads(reply["result"]["content"][0]["text"])
        self.assertEqual(payload["node_revisions"], 0)
        self.assertEqual(payload["counts_scope"], "this-tenant")
        self.assertNotIn("other_tenant_revisions", payload)
        self.assertNotIn("audit_rows", payload)
        other.cleanup()


    def test_accepts_the_declared_boundaries(self):
        server = self.mcp.Server(self.root, "local", "alice", 3, "mcp")
        write = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                 "params": {"name": "memory_write",
                            "arguments": {"token": "t-max", "content": "body", "sensitivity": 3}}}
        self.assertFalse(self.mcp.handle(server, write)["result"]["isError"])
        for lim in (100,):
            read = {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                    "params": {"name": "memory_read", "arguments": {"query": "body", "limit": lim}}}
            self.assertFalse(self.mcp.handle(server, read)["result"]["isError"])

    def test_directory_with_unrelated_files_is_not_a_store(self):
        unrelated = tempfile.TemporaryDirectory()
        Path(unrelated.name, "notes.txt").write_text("not a store", encoding="utf-8")
        server = self.mcp.Server(unrelated.name, "local", "alice", 2, "mcp")
        reply = self.mcp.handle(server, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                         "params": {"name": "memory_read", "arguments": {"query": "x"}}})
        self.assertEqual(reply["error"]["message"], "STORE_NOT_INITIALISED")
        self.assertEqual(sorted(p.name for p in Path(unrelated.name).iterdir()), ["notes.txt"])
        unrelated.cleanup()

    def test_search_results_do_not_claim_absence(self):
        server = self.mcp.Server(self.root, "local", "alice", 2, "mcp")
        reply = self.mcp.handle(server, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                         "params": {"name": "memory_read", "arguments": {"query": "nothing"}}})
        payload = json.loads(reply["result"]["content"][0]["text"])
        self.assertEqual(payload["records"], 0)
        self.assertNotIn("absence_claimed", payload)
        self.assertNotIn("absence_basis", payload)


    def test_corrupt_marker_and_empty_directory_are_refused(self):
        broken = tempfile.TemporaryDirectory()
        Path(broken.name, "store.json").write_text("not json", encoding="utf-8")
        server = self.mcp.Server(broken.name, "local", "alice", 2, "mcp")
        reply = self.mcp.handle(server, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                         "params": {"name": "memory_read", "arguments": {"query": "x"}}})
        self.assertEqual(reply["error"]["message"], "STORE_NOT_INITIALISED")
        broken.cleanup()

    def test_legacy_store_without_marker_still_works(self):
        legacy = tempfile.TemporaryDirectory()
        env = dict(os.environ, PYTHONUTF8="1")
        subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_cli.py", "init",
                        "--root", legacy.name], cwd=ROOT, check=True, capture_output=True,
                       text=True, encoding="utf-8", env=env)
        subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_cli.py", "write",
                        "--root", legacy.name, "--content", "legacy body", "--token", "t-legacy",
                        "--as-principal", "alice"],
                       cwd=ROOT, check=True, capture_output=True, text=True, encoding="utf-8", env=env)
        Path(legacy.name, "store.json").unlink()
        server = self.mcp.Server(legacy.name, "local", "alice", 2, "mcp")
        reply = self.mcp.handle(server, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                         "params": {"name": "memory_read", "arguments": {"query": "legacy"}}})
        self.assertFalse(reply["result"]["isError"], reply)
        payload = json.loads(reply["result"]["content"][0]["text"])
        self.assertEqual(payload["records"], 1)
        legacy.cleanup()


    def test_rerunning_init_heals_a_store_without_a_marker(self):
        stale = tempfile.TemporaryDirectory()
        env = dict(os.environ, PYTHONUTF8="1")
        subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_cli.py", "init",
                        "--root", stale.name], cwd=ROOT, check=True, capture_output=True,
                       text=True, encoding="utf-8", env=env)
        Path(stale.name, "store.json").unlink()
        server = self.mcp.Server(stale.name, "local", "alice", 2, "mcp")
        refused = self.mcp.handle(server, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                            "params": {"name": "memory_read", "arguments": {"query": "x"}}})
        self.assertEqual(refused["error"]["message"], "STORE_NOT_INITIALISED")
        subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_cli.py", "init",
                        "--root", stale.name], cwd=ROOT, check=True, capture_output=True,
                       text=True, encoding="utf-8", env=env)
        healed = self.mcp.handle(server, {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                           "params": {"name": "memory_read", "arguments": {"query": "x"}}})
        self.assertFalse(healed["result"]["isError"], healed)
        stale.cleanup()

    def test_memory_get_missing_node_is_a_plain_not_found(self):
        server = self.mcp.Server(self.root, "local", "alice", 2, "mcp")
        reply = self.mcp.handle(server, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                         "params": {"name": "memory_get", "arguments": {"node_id": "node-missing"}}})
        self.assertTrue(reply["result"]["isError"])
        payload = json.loads(reply["result"]["content"][0]["text"])
        self.assertEqual(payload["error_code"], "NOT_FOUND_OR_DENIED")
        self.assertNotIn("absence_claimed", payload)


    def test_broken_or_unrelated_manifest_is_not_a_legacy_store(self):
        for content in ("not json", '{"nodes": "nope"}', '[]'):
            with self.subTest(content=content):
                case = tempfile.TemporaryDirectory()
                Path(case.name, "manifest.json").write_text(content, encoding="utf-8")
                server = self.mcp.Server(case.name, "local", "alice", 2, "mcp")
                reply = self.mcp.handle(server, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                                 "params": {"name": "memory_read", "arguments": {"query": "x"}}})
                self.assertEqual(reply["error"]["message"], "STORE_NOT_INITIALISED")
                case.cleanup()


    def test_planted_manifest_is_not_a_store(self):
        planted = tempfile.TemporaryDirectory()
        Path(planted.name, "manifest.json").write_text('{"nodes": {}}', encoding="utf-8")
        before = sorted(p.name for p in Path(planted.name).iterdir())
        server = self.mcp.Server(planted.name, "local", "alice", 2, "mcp")
        for name, arguments in (("memory_read", {"query": "x"}),
                                ("memory_write", {"token": "t", "content": "body"})):
            reply = self.mcp.handle(server, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                             "params": {"name": name, "arguments": arguments}})
            self.assertEqual(reply["error"]["code"], -32602)
            self.assertEqual(reply["error"]["message"], "STORE_NOT_INITIALISED")
        self.assertEqual(sorted(p.name for p in Path(planted.name).iterdir()), before)
        planted.cleanup()

    def test_token_bounds_are_advertised(self):
        server = self.mcp.Server(self.root, "local", "alice", 2, "mcp")
        schema = [t for t in self.mcp.TOOLS if t["name"] == "memory_write"][0]["inputSchema"]
        self.assertEqual(schema["properties"]["token"]["maxLength"], 128)
        self.assertEqual(schema["properties"]["token"]["minLength"], 1)
        reply = self.mcp.handle(server, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                         "params": {"name": "memory_write",
                                                    "arguments": {"token": "t" * 129, "content": "body"}}})
        self.assertEqual(reply["error"]["code"], -32602)
        self.assertEqual(reply["error"]["message"],
                         "token must be at most 128 character(s), got 129")

    def test_unencodable_content_is_an_argument_error(self):
        server = self.mcp.Server(self.root, "local", "alice", 2, "mcp")
        reply = self.mcp.handle(server, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                         "params": {"name": "memory_write",
                                                    "arguments": {"token": "t-sur", "content": "\ud800"}}})
        self.assertEqual(reply["error"]["code"], -32602)
        self.assertEqual(reply["error"]["message"], "CONTENT_NOT_ENCODABLE")

    def test_status_names_the_broken_record(self):
        env = dict(os.environ, PYTHONUTF8="1")
        broken = tempfile.TemporaryDirectory()
        subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_cli.py", "init",
                        "--root", broken.name], cwd=ROOT, check=True, capture_output=True,
                       text=True, encoding="utf-8", env=env)
        subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_cli.py", "write",
                        "--root", broken.name, "--content", "first body", "--token", "t-one",
                        "--as-principal", "alice"], cwd=ROOT, check=True, capture_output=True,
                       text=True, encoding="utf-8", env=env)
        subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_cli.py", "write",
                        "--root", broken.name, "--content", "second body", "--token", "t-two",
                        "--as-principal", "alice"], cwd=ROOT, check=True, capture_output=True,
                       text=True, encoding="utf-8", env=env)
        bodies = sorted(Path(broken.name, "nodes").rglob("rev_*.md"))
        bodies[0].write_text("tampered body", encoding="utf-8")
        server = self.mcp.Server(broken.name, "local", "alice", 2, "mcp")
        status = json.loads(self.mcp.handle(
            server, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                     "params": {"name": "memory_status", "arguments": {}}})["result"]["content"][0]["text"])
        self.assertEqual(status["node_revisions"], 1)
        self.assertEqual(len(status["broken_node_ids"]), 1)
        broken.cleanup()


    def test_empty_readers_falls_back_to_the_principal(self):
        server = self.mcp.Server(self.root, "local", "alice", 2, "mcp")
        reply = self.mcp.handle(server, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                         "params": {"name": "memory_write",
                                                    "arguments": {"token": "t-empty-readers",
                                                                  "content": "body", "readers": []}}})
        self.assertFalse(reply["result"]["isError"], reply)
        read = json.loads(self.mcp.handle(server, {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                                  "params": {"name": "memory_read",
                                                             "arguments": {"query": "body"}}}
                                )["result"]["content"][0]["text"])
        self.assertEqual(read["records"], 1)


    def test_status_reports_the_size_of_the_damage(self):
        env = dict(os.environ, PYTHONUTF8="1")
        damaged = tempfile.TemporaryDirectory()
        subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_cli.py", "init",
                        "--root", damaged.name], cwd=ROOT, check=True, capture_output=True,
                       text=True, encoding="utf-8", env=env)
        for index in range(12):
            subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_cli.py", "write",
                            "--root", damaged.name, "--content", "body %d" % index,
                            "--token", "t-%d" % index, "--as-principal", "alice"], cwd=ROOT,
                           check=True, capture_output=True, text=True, encoding="utf-8", env=env)
        for body in sorted(Path(damaged.name, "nodes").rglob("rev_*.md")):
            body.write_text("tampered", encoding="utf-8")
        server = self.mcp.Server(damaged.name, "local", "alice", 2, "mcp")
        status = json.loads(self.mcp.handle(
            server, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                     "params": {"name": "memory_status", "arguments": {}}})["result"]["content"][0]["text"])
        self.assertEqual(status["node_revisions"], 0)
        self.assertEqual(status["broken_count"], 12)
        self.assertEqual(len(status["broken_node_ids"]), 10)
        self.assertEqual(status["status_schema"], 7)
        self.assertIn("store_wide", status)
        self.assertNotIn("shared", status)
        damaged.cleanup()

    def test_server_version_tracks_the_product(self):
        """When HEAD carries a release tag, the advertised version must be that tag."""
        server = self.mcp.Server(self.root, "local", "alice", 2, "mcp")
        hello = self.mcp.handle(server, {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                          "params": {}})
        advertised = hello["result"]["serverInfo"]["version"]
        described = subprocess.run(["git", "describe", "--tags", "--exact-match", "HEAD"], cwd=ROOT,
                                   capture_output=True, text=True)
        if described.returncode != 0:
            self.assertTrue(advertised[0] in "0123456789")
            return
        self.assertEqual(advertised, described.stdout.strip().lstrip("v"))

    def test_frame_limit_accepts_exactly_the_limit_and_rejects_one_more(self):
        base = {"jsonrpc": "2.0", "id": 1, "method": "ping", "params": {"pad": ""}}
        overhead = len(json.dumps(base, ensure_ascii=True, sort_keys=True))
        env = dict(os.environ, PYTHONUTF8="1")
        lines = []
        for size, rid in ((262144, 1), (262145, 2), (262144, 3)):
            pad = size - overhead
            message = dict(base, id=rid, params={"pad": "x" * pad})
            line = json.dumps(message, ensure_ascii=True, sort_keys=True)
            self.assertEqual(len(line), size)
            lines.append(line)
        payload = ("\n".join(lines) + "\n").encode("utf-8")   # bytes: no newline translation
        proc = subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_mcp.py",
                               "--root", self.root], input=payload,
                              cwd=ROOT, capture_output=True, env=env)
        replies = [json.loads(l) for l in proc.stdout.splitlines() if l.strip()]
        self.assertEqual([r.get("id") for r in replies], [1, None, 3])
        self.assertIn("result", replies[0])
        self.assertEqual(replies[1]["error"]["code"], -32600)
        self.assertIn("result", replies[2])


    def test_status_reports_expected_nodes_from_the_manifest(self):
        env = dict(os.environ, PYTHONUTF8="1")
        counted = tempfile.TemporaryDirectory()
        subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_cli.py", "init",
                        "--root", counted.name], cwd=ROOT, check=True, capture_output=True,
                       text=True, encoding="utf-8", env=env)
        for index in range(3):
            subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_cli.py", "write",
                            "--root", counted.name, "--content", "body %d" % index,
                            "--token", "t-%d" % index, "--as-principal", "alice"], cwd=ROOT,
                           check=True, capture_output=True, text=True, encoding="utf-8", env=env)
        server = self.mcp.Server(counted.name, "local", "alice", 2, "mcp")
        status = json.loads(self.mcp.handle(
            server, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                     "params": {"name": "memory_status", "arguments": {}}})["result"]["content"][0]["text"])
        self.assertEqual(status["expected_nodes"], 3)
        self.assertEqual(status["node_revisions"], 3)
        self.assertEqual(status["broken_count"], 0)
        counted.cleanup()

    def test_delimiter_rules_are_explicit(self):
        base = {"jsonrpc": "2.0", "id": 1, "method": "ping", "params": {"pad": ""}}
        overhead = len(json.dumps(base, ensure_ascii=True, sort_keys=True))
        env = dict(os.environ, PYTHONUTF8="1")

        def reply(payload):
            proc = subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_mcp.py",
                                   "--root", self.root], input=payload,
                                  cwd=ROOT, capture_output=True, env=env)
            return json.loads(proc.stdout.decode("utf-8").splitlines()[0])

        line_max = json.dumps(dict(base, id=1, params={"pad": "x" * (262144 - overhead)}),
                              ensure_ascii=True, sort_keys=True)
        self.assertEqual(len(line_max), 262144)
        self.assertIn("result", reply(line_max.encode("utf-8") + b"\n"))
        self.assertIn("result", reply(line_max.encode("utf-8")))          # EOF 也结束一帧
        crlf_max = reply(line_max.encode("utf-8") + b"\r\n")              # CR 计入载荷
        self.assertEqual(crlf_max["error"]["code"], -32600)
        line_fit = json.dumps(dict(base, id=2, params={"pad": "x" * (262143 - overhead)}),
                              ensure_ascii=True, sort_keys=True)
        self.assertIn("result", reply(line_fit.encode("utf-8") + b"\r\n"))

    def test_status_flags_a_missing_revision_as_broken(self):
        env = dict(os.environ, PYTHONUTF8="1")
        damaged = tempfile.TemporaryDirectory()
        subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_cli.py", "init",
                        "--root", damaged.name], cwd=ROOT, check=True, capture_output=True,
                       text=True, encoding="utf-8", env=env)
        for index in range(3):
            subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_cli.py", "write",
                            "--root", damaged.name, "--content", "body %d" % index,
                            "--token", "t-%d" % index, "--as-principal", "alice"], cwd=ROOT,
                           check=True, capture_output=True, text=True, encoding="utf-8", env=env)
        victim = sorted(Path(damaged.name, "nodes").glob("*"))[0]
        node_id = json.loads(sorted(victim.glob("rev_*.meta.json"))[0].read_text(encoding="utf-8"))["node_id"]
        for path in sorted(victim.glob("rev_*")):
            path.unlink()
        server = self.mcp.Server(damaged.name, "local", "alice", 2, "mcp")
        status = json.loads(self.mcp.handle(
            server, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                     "params": {"name": "memory_status", "arguments": {}}})["result"]["content"][0]["text"])
        self.assertEqual(status["expected_nodes"], 3)
        self.assertEqual(status["expected_revisions"], 3)
        self.assertEqual(status["node_revisions"], 2)
        self.assertEqual(status["broken_count"], 1)
        self.assertIn(node_id, status["broken_node_ids"])
        read = self.mcp.handle(server, {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                         "params": {"name": "memory_read", "arguments": {"query": "body"}}})
        self.assertEqual(read["error"]["code"], -32603)
        self.assertEqual(read["error"]["message"], "INTEGRITY_FAILURE")
        self.assertTrue(status["manifest_valid"])
        damaged.cleanup()

if __name__ == "__main__":
    unittest.main()

class StoreIntegrityStateTests(unittest.TestCase):
    """A20: the four states must be distinguishable, not just counted."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = self.temp.name

    def tearDown(self):
        self.temp.cleanup()

    def cli(self, *args):
        proc = subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_cli.py", *args,
                               "--root", self.root], cwd=ROOT, capture_output=True, text=True,
                              encoding="utf-8", env=dict(os.environ, PYTHONUTF8="1"), timeout=60)
        return proc

    def status(self):
        payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                              "params": {"name": "memory_status", "arguments": {}}})
        proc = subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_mcp.py",
                               "--root", self.root], cwd=ROOT, input=payload + "\n", capture_output=True,
                              text=True, encoding="utf-8", errors="replace",
                              env=dict(os.environ, PYTHONUTF8="1"), timeout=60)
        lines = [line for line in proc.stdout.splitlines() if line.strip()]
        reply = json.loads(lines[0])
        return json.loads(reply["result"]["content"][0]["text"])

    def write(self, token, body):
        self.assertEqual(self.cli("write", "--content", body, "--token", token).returncode, 0)

    def private_meta(self):
        for meta in sorted((Path(self.root) / "nodes").rglob("rev_*.meta.json")):
            record = json.loads(meta.read_text(encoding="utf-8"))
            if record.get("creation_readers") == ["alice"] or record.get("creating_readers") == ["alice"]:
                return meta, record
        return None, None

    def test_initialised_store_without_records_is_empty(self):
        self.assertEqual(self.cli("init").returncode, 0)
        status = self.status()
        self.assertEqual(status["integrity_state"], "empty")
        self.assertEqual(status["integrity_detail"], "initialised_without_records")

    def test_unknown_directory_without_marker_is_indeterminate(self):
        status = self.status()
        self.assertEqual(status["integrity_state"], "indeterminate")
        self.assertEqual(status["integrity_detail"], "no_store_marker")

    def test_healthy_store_reports_healthy(self):
        self.assertEqual(self.cli("init").returncode, 0)
        self.write("t1", "alpha body")
        status = self.status()
        self.assertEqual(status["integrity_state"], "healthy")
        self.assertEqual(status["status_schema"], 7)
        self.assertEqual(status["node_revisions"], status["expected_revisions"])

    def test_manifest_removed_with_data_is_corrupt(self):
        self.assertEqual(self.cli("init").returncode, 0)
        self.write("t1", "alpha body")
        (Path(self.root) / "manifest.json").unlink()
        status = self.status()
        self.assertEqual(status["integrity_state"], "corrupt")
        self.assertEqual(status["integrity_detail"], "manifest_missing_with_data")

    def test_truncated_manifest_is_corrupt(self):
        self.assertEqual(self.cli("init").returncode, 0)
        self.write("t1", "alpha body")
        manifest = Path(self.root) / "manifest.json"
        manifest.write_text(manifest.read_text(encoding="utf-8")[:20], encoding="utf-8")
        status = self.status()
        self.assertEqual(status["integrity_state"], "corrupt")

    def test_stripped_acl_metadata_is_corrupt(self):
        self.assertEqual(self.cli("init").returncode, 0)
        self.cli("write", "--content", "secret body", "--token", "priv", "--readers", "alice",
                 "--as-principal", "alice", "--clearance", "3")
        meta, record = self.private_meta()
        self.assertIsNotNone(meta, "expected a private record with alice as reader")
        stripped = {k: v for k, v in record.items() if k not in ("creation_readers", "creating_readers", "current_readers")}
        meta.write_text(json.dumps(stripped), encoding="utf-8")
        status = self.status()
        self.assertEqual(status["integrity_state"], "corrupt")
        self.assertEqual(status["integrity_detail"], "broken_revisions")
        self.assertGreaterEqual(status["broken_count"], 1)

class InstantAndQueryBoundTests(unittest.TestCase):
    """A01/A02: out-of-domain instants and unbounded queries are argument errors."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = self.temp.name
        subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_cli.py", "init", "--root", self.root],
                       cwd=ROOT, check=True, capture_output=True, text=True, encoding="utf-8",
                       env=dict(os.environ, PYTHONUTF8="1"))

    def tearDown(self):
        self.temp.cleanup()

    def call(self, name, arguments):
        payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                              "params": {"name": name, "arguments": arguments}})
        proc = subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_mcp.py", "--root", self.root],
                              cwd=ROOT, input=payload + "\n", capture_output=True, text=True,
                              encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONUTF8="1"), timeout=60)
        return json.loads([line for line in proc.stdout.splitlines() if line.strip()][0])

    def test_write_before_epoch_is_invalid_instant(self):
        reply = self.call("memory_write", {"token": "t1900", "content": "x", "at": "1900-01-01T00:00:00Z"})
        self.assertEqual(reply["error"]["code"], -32602)
        self.assertEqual(reply["error"]["message"], "INVALID_INSTANT")

    def test_write_after_far_edge_is_invalid_instant(self):
        reply = self.call("memory_write", {"token": "t2031", "content": "x", "at": "2031-01-01T00:00:00Z"})
        self.assertEqual(reply["error"]["code"], -32602)
        self.assertEqual(reply["error"]["message"], "INVALID_INSTANT")

    def test_read_at_outside_domain_is_invalid_instant(self):
        reply = self.call("memory_read", {"query": "x", "at": "1900-01-01T00:00:00Z"})
        self.assertEqual(reply["error"]["code"], -32602)
        self.assertEqual(reply["error"]["message"], "INVALID_INSTANT")

    def test_empty_query_is_rejected_by_schema(self):
        reply = self.call("memory_read", {"query": ""})
        self.assertEqual(reply["error"]["code"], -32602)
        self.assertIn("at least 1", reply["error"]["message"])

    def test_long_query_is_rejected_by_schema(self):
        reply = self.call("memory_read", {"query": "a" * 5000})
        self.assertEqual(reply["error"]["code"], -32602)
        self.assertIn("at most 4096", reply["error"]["message"])

class ProtocolPolishTests(unittest.TestCase):
    """A05/A06/A15: deep nesting, symlinked marker and version negotiation."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = self.temp.name

    def tearDown(self):
        self.temp.cleanup()

    def converse(self, messages):
        payload = "\n".join(messages) + "\n"
        proc = subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_mcp.py", "--root", self.root],
                              cwd=ROOT, input=payload, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env=dict(os.environ, PYTHONUTF8="1"), timeout=60)
        return [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]

    def test_deep_nesting_names_the_limit(self):
        depth = 2000
        frame = '{"jsonrpc":"2.0","id":1,"method":"ping","params":' + '{"n":' * depth + '"x"' + '}' * depth + '}'
        reply = self.converse([frame])[0]
        self.assertEqual(reply["error"]["code"], -32700)
        self.assertIn("nesting deeper than 64", reply["error"]["message"])

    def test_symlinked_marker_is_refused_and_indeterminate(self):
        subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_cli.py", "init", "--root", self.root],
                       cwd=ROOT, check=True, capture_output=True, text=True, encoding="utf-8",
                       env=dict(os.environ, PYTHONUTF8="1"))
        marker = Path(self.root) / "store.json"
        target = Path(self.root) / "elsewhere.json"
        target.write_text('{"format": 1, "tenant": "local"}\n', encoding="utf-8")
        marker.unlink()
        try:
            marker.symlink_to(target)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are not available here")
        write = json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                            "params": {"name": "memory_write", "arguments": {"token": "t", "content": "x"}}})
        status = json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                             "params": {"name": "memory_status", "arguments": {}}})
        replies = self.converse([write, status])
        self.assertEqual(replies[0]["error"]["code"], -32602)
        self.assertEqual(replies[0]["error"]["message"], "STORE_NOT_INITIALISED")
        payload = json.loads(replies[1]["result"]["content"][0]["text"])
        self.assertEqual(payload["integrity_state"], "indeterminate")
        self.assertEqual(payload["integrity_detail"], "marker_is_symlink")

    def test_initialize_answers_supported_version(self):
        supported = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                                           "clientInfo": {"name": "p", "version": "0"}}})
        unknown = json.dumps({"jsonrpc": "2.0", "id": 2, "method": "initialize",
                              "params": {"protocolVersion": "2099-01-01", "capabilities": {},
                                         "clientInfo": {"name": "p", "version": "0"}}})
        bare = json.dumps({"jsonrpc": "2.0", "id": 3, "method": "initialize", "params": {}})
        replies = self.converse([supported, unknown, bare])
        for reply in replies:
            self.assertEqual(reply["result"]["protocolVersion"], "2024-11-05")
