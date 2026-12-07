"""Stdio MCP adapter: protocol shape and one end-to-end round trip."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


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

    def converse(self, messages):
        payload = "\n".join(messages) + "\n"
        proc = subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_mcp.py",
                               "--root", self.root], cwd=ROOT, input=payload, capture_output=True,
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
        self.assertEqual(names, ["memory_write", "memory_read", "memory_status"])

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
        replies = self.converse([request(1, "tools/call", {"name": "memory_write", "arguments": {
            "content": "alice only", "token": "tok-1", "readers": ["alice"],
            "at": "2026-12-07T10:00:00Z"}})])
        self.assertTrue(replies[0]["result"]["isError"])
        payload = json.loads(replies[0]["result"]["content"][0]["text"])
        self.assertEqual(payload["error_code"], "NOT_FOUND_OR_DENIED")

    def test_unknown_tool_and_method_are_rejected(self):
        replies = self.converse([request(1, "tools/call", {"name": "nope", "arguments": {}}),
                                 request(2, "resources/list")])
        self.assertEqual(replies[0]["error"]["code"], -32602)
        self.assertEqual(replies[1]["error"]["code"], -32601)

    def test_malformed_line_is_reported_without_killing_the_stream(self):
        replies = self.converse(["{not json", request(2, "ping")])
        self.assertEqual(replies[0]["error"]["code"], -32700)
        self.assertEqual(replies[1]["result"], {})


if __name__ == "__main__":
    unittest.main()
