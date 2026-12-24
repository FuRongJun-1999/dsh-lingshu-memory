"""Independent oracles for the cost of a complete local review, including cycles."""

import unittest
from datetime import datetime
from itertools import combinations
from random import Random
from unittest.mock import patch

from lingshu.adapters.journal import MemoryStore
from lingshu.demo import ZONE
from lingshu.kernel import Change, Engine, Horizon, Note, Rejected, Scope
from lingshu.plugins.reading import Request, plan, read
from lingshu.plugins.search import builtins
from lingshu.studio.session import Session

NOW = datetime(2026, 12, 15, 22, 45, tzinfo=ZONE)
H = Horizon(NOW, NOW)
S = Scope("x", "a")


def note(k, body, *paths, **options):
    values = {
        "id": k,
        "kind": "claim",
        "part": "library",
        "title": k,
        "event": "核对",
        "occurred": NOW,
        "source": k,
    }
    return Note(**(values | options), body=body, paths=paths)


def engine(*notes):
    e = Engine(MemoryStore(S), S, builtins())
    e.submit(
        tuple(Change("add", note=n) for n in notes),
        expected=e.store.read().head,
        known=NOW,
        token="create",
    )
    return e


def brute(items, targets, limit, cap):
    """Enumerate subsets, repeatedly scan every included rule. No kernel proof calls."""
    best = None
    for n in range(1, min(len(items), limit) + 1):
        for group in combinations(items, n):
            total = sum(len(d.body.encode("utf8")) for d in group)
            if total > cap:
                continue
            proven = set()
            for _ in range(n):
                for row in group:
                    if not row.paths or any(set(path) <= proven for path in row.paths):
                        proven.add(row.id)
            if set(targets) <= proven and (best is None or (total, n) < best):
                best = total, n
    return best


class ReadingPlanTests(unittest.TestCase):
    def test_joint_goal_beats_two_individually_cheapest_paths(self):
        e = engine(
            note("a", "1234"),
            note("b", "abcd"),
            note("s", "共同"),
            note("g", "x", ("a",), ("s",)),
            note("h", "y", ("b",), ("s",)),
        )
        for k in ("g", "h"):
            self.assertEqual(plan(e, Request((k,)), H).body_bytes, 5)
        r = Request(("g", "h"), max_items=3, max_bytes=8)
        p = plan(e, r, H)
        self.assertEqual((p.status, p.body_bytes), ("ready", 8))
        self.assertEqual(p.ids, ("s", "g", "h"))
        self.assertEqual(p.steps[-1].via, ("s",))
        self.assertEqual([t.body for t in read(e, r, p, H)], ["共同", "x", "y"])
        self.assertEqual(plan(e, Request(("g", "h"), max_bytes=7), H).status, "budget")
        self.assertEqual(plan(e, Request(("g", "h"), max_items=2), H).status, "budget")

    def test_small_cyclic_graphs_match_all_subsets(self):
        gen = Random(930113)
        ids = tuple("abcdefg")
        for _ in range(40):
            notes = []
            for k in ids:
                options = [q for q in ids if q != k]
                paths = set()
                if k not in ("a", "b"):
                    for _ in range(gen.randint(1, 3)):
                        paths.add(tuple(sorted(gen.sample(options, gen.randint(1, 3)))))
                notes.append(note(k, "字" * gen.randint(1, 3), *sorted(paths)))
            e = engine(*notes)
            for wanted in [("g",), ("c", "d")]:
                for count, cap in [(7, 99), (4, 99), (7, 15), (3, 12)]:
                    goal = brute(notes, wanted, count, cap)
                    got = plan(e, Request(wanted, max_items=count, max_bytes=cap), H)
                    self.assertNotEqual(got.status, "limit")
                    if goal is None:
                        self.assertIn(got.status, ("budget", "blocked"))
                        self.assertFalse(got.steps)
                        continue
                    self.assertEqual(got.status, "ready")
                    self.assertEqual((got.body_bytes, len(got.steps)), goal)
                    seen = set()
                    for step in got.steps:
                        self.assertNotIn(step.id, seen)
                        self.assertTrue(set(step.via) <= seen)
                        n = notes[ids.index(step.id)]
                        if n.paths:
                            self.assertIn(step.via, n.paths)
                        else:
                            self.assertFalse(step.via)
                        seen.add(step.id)
                    self.assertTrue(set(wanted) <= seen)

    def test_deadline_and_capacity_have_distinct_reasons(self):
        e = engine(note("x", "1"), note("y", "2"), note("g", "3", ("x",), ("y",)))
        p = plan(e, Request(("g",), max_states=1), H)
        self.assertEqual(p.status, "limit")
        self.assertEqual(p.examined, 1)
        self.assertFalse(p.steps)
        with patch.object(e.store, "read", side_effect=AssertionError):
            for kwargs, reason in [
                ({"max_states": 0}, "limit"),
                ({"max_bytes": 0}, "budget"),
                ({"max_items": 0}, "budget"),
            ]:
                self.assertEqual(plan(e, Request(("g",), **kwargs), H).status, reason)
            self.assertEqual(
                plan(
                    Engine(e.store, S, e.registry, paused=True), Request(("g",)), H
                ).status,
                "paused",
            )
        for args in [
            {"targets": ()},
            {"targets": ("g", "g")},
            {"targets": ("x",), "max_states": True},
            {"targets": ("x",), "max_bytes": -1},
            {"targets": ("x",), "max_items": 1000},
        ]:
            with self.assertRaises(Rejected):
                Request(**args)

    def test_a_shorter_grounded_cycle_cannot_stand_in_for_a_root(self):
        e = engine(
            note("a", "a", ("b",)), note("b", "b", ("a",), ("c",)), note("c", "real")
        )
        self.assertEqual(plan(e, Request(("a",)), H).ids, ("c", "b", "a"))
        self.assertEqual(plan(e, Request(("a",), max_items=2), H).status, "budget")
        self.assertEqual(plan(e, Request(("a", "b")), H).ids, ("c", "b", "a"))

    def test_use_policy_is_a_hard_constraint_even_for_a_disabled_challenge(self):
        e = engine(
            note("a", "1"),
            note("b", "完整证据"),
            note("c", "C", ("a",), ("b",)),
            note("d", "反证", part="diary", kind="event", against=("a",)),
        )
        e = Engine(e.store, S, e.registry.subset(("library",)))
        r = Request(("c",))
        p = plan(e, r, H)
        self.assertEqual(p.ids, ("b", "c"))
        self.assertEqual(plan(e, Request(("d",)), H).status, "blocked")
        e.submit((Change("archive", "b"),), expected=p.head, known=NOW, token="archive")
        with self.assertRaises(Rejected):
            read(e, r, p, H)
        self.assertEqual(plan(e, r, H).status, "blocked")
        self.assertEqual(plan(e, Request(("a",)), H).status, "blocked")

    def test_draft_must_match_head_and_constraints(self):
        from dataclasses import replace

        e = engine(note("a", "public"), note("b", "not requested"))
        r = Request(("a",))
        p = plan(e, r, H)
        with self.assertRaises(Rejected):
            read(e, r, replace(p, body_bytes=0), H)
        with self.assertRaises(Rejected):
            read(e, Request(("b",)), p, H)
        with self.assertRaises(Rejected):
            read(e, replace(r, max_bytes=0), p, H)
        e.submit(
            (Change("withdraw", "a"),), expected=p.head, known=NOW, token="withdraw"
        )
        with self.assertRaises(Rejected):
            read(e, r, p, H)

    def test_many_disjoint_goals_do_not_expand_every_equivalent_solution(self):
        goals = tuple(f"g{i}" for i in range(16))
        groups = []
        for i, k in enumerate(goals):
            a, b = f"x{i}", f"y{i}"
            groups.extend((note(k, "G", (a,), (b,)), note(a, "X"), note(b, "Y")))
        e = engine(*groups)
        found = plan(e, Request(goals, 32, 32, 17), H)
        self.assertEqual((found.status, found.body_bytes), ("ready", 32))
        self.assertEqual(found.examined, 17)
        self.assertEqual(plan(e, Request(goals, 32, 31, 17), H).status, "budget")

    def test_cli_reading_after_preflight(self):
        """功能名：核对门户 #1156 的正预算阅读请求。
        适用条件：临时工作区已提交一条多字节消息，未提供工作流输入。
        子功能：从真实命令行复核默认计划、字节边界和账本不变。
        不适用条件：验证外部宿主、原文交付或跨会话身份。
        """
        import json
        import subprocess
        import sys
        from pathlib import Path
        from tempfile import TemporaryDirectory

        def cli(command, *args, payload=None):
            """功能名：调用个人工作台命令。适用条件：隔离合成库。
            子功能：检查退出码和标准输出。不适用条件：操作用户资料。
            """
            result = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    "-B",
                    "-m",
                    "lingshu",
                    command,
                    "--workspace",
                    workspace,
                    *args,
                ],
                input=json.dumps(payload).encode() if payload is not None else b"",
                capture_output=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

        with TemporaryDirectory() as directory:
            workspace = str(Path(directory) / "reading")
            head = cli("init")["head"]
            body = "复核记录"
            item = dict(
                id="sample",
                part="diary",
                kind="message",
                title="合成记录",
                body=body,
                event="复核",
                occurred="2001-01-01T00:00:00+08:00",
                source="review",
            )
            cli(
                "submit",
                "--expected",
                head,
                "--token",
                "test-reading",
                payload=[dict(op="add", note=item)],
            )
            before = cli("status")
            size = len(body.encode("utf8"))
            for flags in ([], ["--bytes", str(size)]):
                result = cli("reading", *flags, "sample")
                self.assertEqual(result["status"], "ready")
                self.assertEqual(result["body_bytes"], size)
                self.assertEqual(
                    result["steps"], [dict(id="sample", via=[], body_bytes=size)]
                )
                self.assertNotIn(body, str(result))
            limited = cli("reading", "--bytes", str(size - 1), "sample")
            self.assertEqual(limited["status"], "budget")
            self.assertEqual(cli("status"), before)

    def test_cli_veto_happens_before_open(self):
        from lingshu.__main__ import parser, run

        with patch("lingshu.__main__.FileStore", side_effect=AssertionError):
            for flag, status in [
                ("--states", "limit"),
                ("--items", "budget"),
                ("--bytes", "budget"),
            ]:
                parsed = parser().parse_args(
                    ["reading", "--workspace", "unused", flag, "0", "x"]
                )
                result = run(parsed)
                self.assertEqual(
                    (result["status"], result["examined"], result["head"]),
                    (status, 0, None),
                )

    def test_studio_pick_then_confirm(self):
        s = Session.practice(clock=lambda: NOW)
        d = s.request({"op": "state"})
        q = {k: d[k] for k in ("config", "at", "known", "head")}
        q.update(op="reading", targets=["delivery"], items=3, capacity=4096)
        for count in [0, 1]:
            short = s.request(dict(q, states=count))
            self.assertEqual((short["status"], short["examined"]), ("limit", count))
            self.assertFalse(short["steps"])
        p = s.request(q)
        self.assertEqual(p["status"], "ready")
        self.assertTrue(
            all(set(step) == {"id", "via", "body_bytes"} for step in p["steps"])
        )
        self.assertNotIn("originals", p)
        picked = [x["id"] for x in p["steps"]]
        self.assertEqual(set(picked), {"rule", "signed", "delivery"})
        with self.assertRaises(Rejected):
            s.request(dict(q, picked=["sky"]))
        result = s.request(dict(q, picked=picked))
        self.assertEqual(
            sum(len(n["body"].encode("utf8")) for n in result["originals"]),
            p["body_bytes"],
        )
        self.assertEqual(s.request(dict(q, items=2))["status"], "budget")
        self.assertEqual(s.store.read().head, d["head"])
