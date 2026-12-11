"""Opt-in term boundaries over authorized bodies (#72 G)."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

from scripts import lingshu_mcp as mcp
from shadow_runtime import surface, word_boundary
from shadow_runtime.host_session import Grant, HostReader
from test_cli import invoke

AT, NOW = surface.parse_instant("2026-01-01T12:00:00Z")
HAS_WORDS = importlib.util.find_spec("jieba") is not None
TEXT = "今天天气很好我们出去走走"


class WordBoundaryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        surface.write_marker(self.root, "local")
        self.store = surface.open_store(self.root)
        self.server = mcp.Server(self.root, "local", "bob", 0, "fixture")
        grant = Grant("fixture", "local", "bob", 0, 1, 1, NOW + 60)
        self.host = mcp.HostedServer(HostReader(self.root, resolve=lambda: grant, clock=lambda: NOW))
        self.count = 0

    def seed(self, text, *, hidden=False):
        self.count += 1
        readers = ["alice"] if hidden else ["alice", "bob"]
        request = surface.write_request(str(self.count), text, AT, readers, 0, principal="alice")
        result = self.store.execute(request, surface.context("alice", "local", 3), NOW,
                                    trusted_session_id="fixture")
        self.assertEqual(result["outcome"], "ok")

    def read(self, query, *, server=None, mode="words", **kwargs):
        args = dict(query=query, at=AT, **kwargs)
        if mode is not None:
            args["match_mode"] = mode
        failed, page = (server or self.host).call("memory_read", args)
        self.assertFalse(failed, page)
        return [h["body"] for h in page["hits"]]

    def test_legacy_stays_available_and_missing_extra_cannot_widen_results(self):
        self.seed(TEXT)
        word_boundary.tokenizer.cache_clear()
        self.addCleanup(word_boundary.tokenizer.cache_clear)
        with mock.patch.dict(sys.modules, {"jieba": None}):
            self.assertEqual(self.read("好我", mode=None), [TEXT])
            self.assertEqual(self.read("好我", mode="legacy"), [TEXT])
            with self.assertRaisesRegex(ValueError, "word-search extra"):
                self.read("好我")

    def test_invalid_mode_rejected_by_cli_and_both_mcp_ports(self):
        proc = invoke("read", "--root", str(self.root), "--query", "好我", "--match-mode", "guess")
        self.assertEqual(proc.returncode, 2)
        for server in (self.host, self.server):
            message = dict(jsonrpc="2.0", id=1, method="tools/call",
                           params=dict(name="memory_read", arguments=dict(query="好我", match_mode="guess")))
            self.assertEqual(mcp.handle(server, message)["error"]["code"], -32602)
            with self.assertRaisesRegex(ValueError, "Han or ASCII"):
                self.read("!!!", server=server)

    @unittest.skipUnless(HAS_WORDS, "requires word-search")
    def test_cross_word_and_partial_matches_excluded_before_limit(self):
        for text in (TEXT, "天气好", "我们出发", "她说好我再确认"):
            self.seed(text)
        self.seed("好我 单独标注")
        for server in (self.server, self.host):
            self.assertIn(TEXT, self.read("好我", mode=None, server=server))
            self.assertEqual(self.read("好我", server=server, limit=1), ["好我 单独标注"])
            self.assertEqual(self.read("好我", server=server), ["好我 单独标注"])
            self.assertIn(TEXT, self.read("天气", server=server))
            self.assertIn(TEXT, self.read("我们", server=server))
            self.assertEqual(self.read("走走", server=server), [TEXT])

    @unittest.skipUnless(HAS_WORDS, "requires word-search")
    def test_mixed_terms_are_all_required_and_only_in_body(self):
        self.seed("Codex天气预报 API_v2")
        self.seed("Code天气预报 API_v2")
        self.seed("Codex插件 API_v2")
        for server in (self.server, self.host):
            self.assertEqual(self.read("CODEX 天气 api_V2", server=server), ["Codex天气预报 API_v2"])
            self.assertEqual(self.read("Codex天气", server=server), ["Codex天气预报 API_v2"])
            self.assertEqual(self.read("node-1", server=server), [])
            self.assertEqual(self.read("api", server=server), [])

    @unittest.skipUnless(HAS_WORDS, "requires word-search")
    def test_no_bucket_fill_or_hidden_body_enters_word_filter(self):
        self.seed("好我 隐藏", hidden=True)
        self.seed(TEXT)
        observed = []
        original = word_boundary.word_filter

        def traced(query):
            check = original(query)
            def matches(body):
                observed.append(body)
                return check(body)
            return matches

        with mock.patch.object(word_boundary, "word_filter", traced):
            for server in (self.server, self.host):
                for query in ("好我", "最早 好我", "2026-01-01 好我"):
                    self.assertEqual(self.read(query, server=server), [])
        self.assertIn(TEXT, observed)
        self.assertNotIn("好我 隐藏", observed)

    @unittest.skipUnless(HAS_WORDS, "requires word-search")
    def test_mode_bound_to_cursor_in_both_directions(self):
        self.seed("天气 甲")
        self.seed("天气 乙")
        for server in (self.server, self.host):
            for mode, other in (("legacy", "words"), ("words", "legacy")):
                args = dict(query="天气", limit=1, at=AT, match_mode=mode)
                failed, first = server.call("memory_read", args)
                self.assertFalse(failed)
                self.assertTrue(first["next_cursor"])
                args.update(cursor=first["next_cursor"])
                failed, changed = server.call("memory_read", dict(args, match_mode=other))
                self.assertTrue(failed)
                self.assertEqual(changed["error_code"], "POLICY_CHANGED")
                failed, last = server.call("memory_read", args)
                self.assertFalse(failed)
                self.assertNotEqual(first["hits"][0]["body"], last["hits"][0]["body"])
                self.assertIsNone(last["next_cursor"])

    @unittest.skipUnless(HAS_WORDS, "requires word-search")
    def test_cli_reads_existing_index_without_rebuilding(self):
        self.seed(TEXT)
        path = self.store._index_path()
        raw = path.read_bytes()
        for query, expected in (("好我", 0), ("我们", 1)):
            proc = invoke("read", "--root", str(self.root), "--as-principal", "bob",
                          "--query", query, "--at", AT, "--match-mode", "words")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertEqual(json.loads(proc.stdout)["records"], expected)
        self.assertEqual(path.read_bytes(), raw)

    @unittest.skipUnless(HAS_WORDS, "requires word-search")
    def test_no_shared_model_cache_and_no_cross_query_state(self):
        import jieba
        word_boundary.tokenizer.cache_clear()
        with mock.patch.object(jieba.Tokenizer, "initialize", side_effect=AssertionError):
            positive = word_boundary.word_filter("天气")
            negative = word_boundary.word_filter("好我")
            self.assertTrue(positive(TEXT))
            self.assertFalse(negative(TEXT))
            self.assertTrue(negative("好我"))
            self.assertFalse(positive("好我"))

    @unittest.skipUnless(HAS_WORDS, "requires word-search")
    def test_mutation_accepting_substrings_restores_bad_match(self):
        self.seed(TEXT)
        self.assertEqual(self.read("好我"), [])
        with mock.patch.object(word_boundary, "word_filter", lambda query: lambda body: query in body):
            self.assertEqual(self.read("好我"), [TEXT])
