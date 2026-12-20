"""Local-only session contract and real loopback service, with an injected clock."""

from __future__ import annotations

import http.client
import json
import threading
import unittest
from datetime import datetime
from unittest.mock import patch

from lingshu.adapters.journal import MemoryStore
from lingshu.demo import ZONE
from lingshu.kernel import Rejected, Scope
from lingshu.studio.server import ASSETS, Studio
from lingshu.studio.session import Session

NOW = datetime(2026, 12, 15, 22, 30, tzinfo=ZONE)
TODAY = "2026-12-15"
YESTERDAY = "2026-12-14"


def note(k, **kw):
    return {
        "id": k,
        "title": "留下一小段原话",
        "part": "diary",
        "kind": "message",
        "body": "第一次画小船。",
        "source": "me",
        "event": "画画",
        "occurred": "2026-12-14T19:12:00+08:00",
        **kw,
    }


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.s = Session.practice(clock=lambda: NOW)
        self.state = self.s.request({"op": "state"})
        self.context = {k: self.state[k] for k in ("head", "config", "at", "known")}

    def inspect(self, op, **kw):
        return self.s.request({**self.context, "op": op, **kw})

    def write(self, token, data):
        return self.s.request(
            {
                "op": "write",
                "expected": self.context["head"],
                "config": self.context["config"],
                "token": token,
                "change": data,
            }
        )

    def configure(self, enabled, paused=False):
        return self.s.request(
            {
                "op": "configure",
                "config": self.s.config,
                "paused": paused,
                "enabled": enabled,
            }
        )

    def test_summary_does_not_disclose_body_or_mutate(self):
        self.assertNotIn("我到家了。", json.dumps(self.state, ensure_ascii=False))
        self.assertTrue(all("body" not in row for row in self.state["records"]))
        self.assertEqual(
            self.inspect("detail", id="sky")["body"], "云朵变成了一头紫色鲸鱼！"
        )
        self.assertEqual(self.inspect("hint", phrase="明天")["options"], ["2026-12-16"])
        self.assertEqual(self.inspect("state")["head"], self.context["head"])
        with self.assertRaises(Rejected):
            self.inspect("state", at="2026-12-20")

    def test_current_and_as_known_corrections_and_overriding_withdrawal(self):
        s = Session(MemoryStore(Scope("empty", "me")), clock=lambda: NOW)
        self.assertEqual(s.request({"op": "state"})["records"], [])

        def apply(op, token):
            return s.request(
                {
                    "op": "write",
                    "config": s.config,
                    "token": token,
                    "expected": s.store.read().head,
                    "change": op,
                }
            )

        apply({"op": "add", "note": note("first")}, "t")
        apply(
            {
                "op": "correct",
                "target": "first",
                "note": note("second", body="改正内容"),
            },
            "u",
        )
        old = s.request({"op": "state", "at": YESTERDAY, "known": YESTERDAY})
        self.assertEqual(old["records"], [])
        current = s.request({"op": "state", "at": YESTERDAY})["records"]
        self.assertEqual(
            [(x["id"], x["state"]) for x in current],
            [("second", "live"), ("first", "superseded")],
        )
        apply({"op": "withdraw", "target": "second"}, "w")
        left = s.request({"op": "state"})["records"]
        self.assertEqual(
            [(x["id"], x["state"]) for x in left], [("first", "superseded")]
        )

    def test_filed_note_and_reference_share_one_clock_and_precheck(self):
        """功能名：核对原件、引用和分类的共同提交时刻。
        适用条件：当前会话在原有日记上追加带有依据和会话名的记录。
        子功能：确认只有一次读取、一次取时，账本上两项变动同批出现。
        不适用条件：计数仅限会话预检，不省略存储端提交时的独立复核。
        """
        store = self.s.store
        args = {
            "op": "write",
            "expected": self.context["head"],
            "config": self.context["config"],
            "token": "whole",
            "change": {"op": "add", "note": note("river", paths=[["sky"]])},
            "filing": {"session": {"id": "room", "name": "河边"}},
        }
        with (
            patch.object(store, "read", wraps=store.read) as read,
            patch.object(self.s, "now", wraps=self.s.now) as clock,
        ):
            receipt = self.s.request(args)
            read.assert_called_once_with()
            clock.assert_called_once_with()
        commit = store.read().commits[-1]
        self.assertEqual((commit.known, commit.digest), (NOW, receipt["digest"]))
        self.assertEqual(len(commit.changes), 2)
        self.assertEqual(commit.changes[0].note.id, "river")
        self.assertEqual(commit.changes[1].note.kind, "filing")

    def test_stale_edits_observations_and_duplicate_ack(self):
        c = {"op": "add", "note": note("one")}
        ack = self.write("one", c)
        self.assertFalse(ack["duplicate"])
        self.assertTrue(self.write("one", c)["duplicate"])
        with self.assertRaisesRegex(Rejected, "token_conflict"):
            self.write("one", {"op": "add", "note": note("another")})
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.write("another", {"op": "add", "note": note("another")})
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.inspect("bundle", reads=2, bytes=4096, phrase="周报交接", signed=False)
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.inspect("detail", id="home")

    def test_handover_first_checks_the_whole_plan_and_body_budget(self):
        def report(reads=3, size=4096, **other):
            return self.inspect(
                "bundle",
                reads=reads,
                bytes=size,
                phrase="周报交接",
                signed=True,
                **other,
            )

        self.assertEqual(report()["nodes"][2]["hits"], ["rule"])
        self.assertEqual(report()["nodes"][4]["hits"], ["owner"])
        self.assertEqual(report(reads=2)["nodes"][0]["state"], "blocked")
        for cap in range(0, 220, 5):
            r = report(size=cap)
            self.assertLessEqual(sum(x["cost"] for x in r["receipts"]), cap)
        with patch.object(self.s.store, "read", side_effect=AssertionError):
            self.assertEqual(report(reads=0)["nodes"][0]["reads"], 0)
            self.assertEqual(report(size=0)["nodes"][0]["state"], "blocked")

    def test_closed_branch_is_optional_and_no_hidden_body(self):
        self.write("case", {"op": "close", "target": "owner"})
        self.context["head"] = self.s.store.read().head
        self.assertEqual(
            self.inspect(
                "bundle", reads=3, bytes=4096, phrase="周报交接", signed=False
            )["nodes"][0]["state"],
            "partial",
        )
        live = self.inspect("find", phrase="小满", history=False)
        self.assertNotIn("owner", live["ids"])
        self.assertIn("owner", self.inspect("find", phrase="小满", history=True)["ids"])

    def test_pause_is_immediate_and_session_local(self):
        all_enabled = list(self.s.enabled)
        self.configure(all_enabled, True)
        with patch.object(self.s.store, "read", side_effect=AssertionError):
            self.assertNotIn("records", self.inspect("state"))
            for op in ("skill", "find", "bundle", "write", "detail", "hint", "omit"):
                with self.assertRaisesRegex(Rejected, "paused"):
                    self.inspect(op)
        self.configure(all_enabled)
        with self.assertRaisesRegex(Rejected, "stale_settings"):
            self.inspect("detail", id="home")
        self.assertEqual(self.s.store.read().head, self.context["head"])

    def test_part_off_no_body_no_rebinding(self):
        fresh = self.configure(["library"])
        self.context["config"] = fresh["config"]
        result = self.inspect("state")
        self.assertTrue(all(r["part"] == "library" for r in result["records"]))
        self.assertNotIn("小满", json.dumps(result, ensure_ascii=False))
        self.assertEqual(result["skills"], [])
        self.assertEqual(
            self.inspect("detail", id="delivery")["card"]["use"], "missing"
        )
        with self.assertRaisesRegex(Rejected, "missing_target"):
            self.inspect("detail", id="readback")
        with self.assertRaisesRegex(Rejected, "missing_reference"):
            self.write(
                "x",
                {
                    "op": "add",
                    "note": note(
                        "x", part="library", kind="claim", paths=[["readback"]]
                    ),
                },
            )
        with self.assertRaisesRegex(Rejected, "missing_target"):
            self.write("hide", {"op": "withdraw", "target": "home"})
        self.configure([])
        self.assertEqual(self.inspect("state")["records"], [])

    def test_timezoned_record_and_day(self):
        self.write(
            "date",
            {"op": "add", "note": note("u", occurred="2026-12-14T18:30:00+00:00")},
        )
        latest = self.inspect("state")
        self.assertIn("u", latest["day"]["keys"])
        self.assertTrue(latest["records"][0]["time"].startswith("2026-12-15T02:30"))

    def test_history_skill_and_transfer(self):
        skill = self.state["skills"][0]
        self.assertEqual(skill["alternatives"], (7, 7, 3, 2, 1))
        self.assertAlmostEqual(skill["reduction_bits"], 2.807355)
        test = {
            "name": skill["name"],
            "version": skill["version"],
            "values": dict.fromkeys(skill["conditions"], True),
        }
        self.assertEqual(self.inspect("skill", **test)["status"], "conditions_met")
        for k in ("known", "at"):
            with self.assertRaisesRegex(Rejected, "historical"):
                self.inspect("skill", **{**test, k: YESTERDAY})

    def test_packet_does_not_promote_partial_or_read_at_zero_capacity(self):
        opts = {"phrase": "周报交接", "reads": 2, "bytes": 4096, "signed": False}
        items = self.inspect("bundle", **opts)
        picked = [id for r in items["nodes"] for id in r["hits"]]
        with patch.object(self.s.store, "read", side_effect=AssertionError):
            response = self.inspect("packet", capacity=0, picked=picked, **opts)
            self.assertEqual(response["source_state"], "not_read")
        packet = self.inspect("packet", capacity=4096, picked=picked, **opts)
        self.assertEqual(
            (packet["status"], packet["source_state"]), ("ready", "partial")
        )
        self.assertEqual(packet["unfilled"], ["responsible"])
        with self.assertRaisesRegex(Rejected, "selection"):
            self.inspect("packet", capacity=4096, picked=["sky"], **opts)
        with self.assertRaisesRegex(Rejected, "historical"):
            self.inspect("packet", at=YESTERDAY, capacity=4096, picked=picked, **opts)

    def test_simulation_does_not_mutate(self):
        for ids, lost, minutes in (
            (["same"], ["same"], 0),
            (["same", "signed"], ["delivery", "same", "signed"], 15),
        ):
            impact = self.inspect("omit", ids=ids)["impact"]
            self.assertEqual(impact["lost"], lost)
            self.assertEqual(impact["minutes"], minutes)
        self.assertEqual(self.s.store.read().head, self.context["head"])

    def test_search_modes_recover_different_matches(self):
        def search(q, mode):
            return self.inspect("find", phrase=q, history=False, mode=mode)["ids"]

        self.assertEqual(search("这次的鲸鱼是什么样子", "exact"), [])
        self.assertIn("sky", search("这次的鲸鱼是什么样子", "related"))
        self.assertNotIn("sky", search("鲸落", "related"))
        self.assertIn("sky", search("鲸落", "broad"))
        self.assertEqual(search("鲸", "exact"), ["sky"])
        with self.assertRaisesRegex(Rejected, "match_mode"):
            search("云", "arbitrary")


class ServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http = Studio(Session.practice(clock=lambda: NOW))
        cls.addClassCleanup(cls.http.server_close)
        reader = threading.Thread(target=cls.http.serve_forever, daemon=True)
        reader.start()
        cls.addClassCleanup(reader.join, 5)
        cls.addClassCleanup(cls.http.shutdown)

    def send(self, verb, path, body=None, **headers):
        conn = http.client.HTTPConnection(*self.http.server_address, timeout=5)
        try:
            conn.request(verb, path, body, headers)
            resp = conn.getresponse()
            self.assertEqual(resp.getheader("Cache-Control"), "no-store")
            return (
                resp.status,
                resp.getheader("Content-Type").split(";")[0],
                resp.read(),
            )
        finally:
            conn.close()

    def test_unavailable_asset_does_not_interrupt_other_pages(self):
        """功能名：检验单个页面脚本缺失或不可读取。
        适用条件：工作台已启动，临时模拟包内资源读取失败。
        子功能：核对明确的状态码和固定错误，恢复后另一个脚本仍能正常取得。
        不适用条件：不删除实际文件，不把包装错误当作记忆库损坏。
        """
        for failure, status in ((FileNotFoundError, 404), (PermissionError, 503)):
            with self.subTest(failure=failure), patch("lingshu.studio.server.files") as files:
                asset = files.return_value.joinpath.return_value
                asset.read_bytes.side_effect = failure("不应进入响应的本机信息")
                code, kind, raw = self.send("GET", "/planner.js")
                self.assertEqual((code, kind), (status, "application/json"))
                self.assertEqual(json.loads(raw), {"error": "asset_unavailable"})
            self.assertEqual(self.send("GET", "/app.js")[:2], (200, "text/javascript"))

    def test_studio_assets(self):
        self.assertEqual(self.http.server_address[0], "127.0.0.1")
        for name, mime in ASSETS.items():
            code, kind, raw = self.send("GET", "/" + name)
            self.assertEqual((code, kind), (200, mime))
            self.assertTrue(raw.decode("utf8").strip())
        html = self.send("GET", "/")[2]
        self.assertIn(self.http.secret.encode(), html)
        self.assertNotIn(b"__SESSION_KEY__", html)
        self.assertEqual(self.send("GET", "/journal.json")[0], 404)

    def test_session_requests_are_json_and_local(self):
        headers = {
            "Origin": self.http.origin,
            "X-Lingshu": self.http.secret,
            "Content-Type": "application/json",
        }
        msg = b'{"op":"state"}'
        for k in headers:
            self.assertEqual(
                self.send("POST", "/api", msg, **{**headers, k: ""})[0], 403
            )
        status, kind, payload = self.send("POST", "/api", msg, **headers)
        self.assertEqual((status, kind), (200, "application/json"))
        self.assertTrue(json.loads(payload)["demo"])
        for data, want in (
            (b"{", 400),
            (b'{"op":"state","op":"write"}', 400),
            (b"a" * 262145, 413),
        ):
            code, _, error = self.send("POST", "/api", data, **headers)
            self.assertEqual(code, want)
            self.assertEqual(set(json.loads(error)), {"error"})
        command = {
            "op": "detail",
            "config": self.http.session.config,
            "id": "sky",
            "head": "stale",
        }
        code, _, payload = self.send("POST", "/api", json.dumps(command), **headers)
        self.assertEqual(
            (code, json.loads(payload)), (409, {"error": "stale_snapshot"})
        )
