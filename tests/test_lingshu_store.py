"""Synthetic process, journal and retry tests in disposable owner directories."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch

from lingshu.adapters import journal
from lingshu.demo import examples
from lingshu.kernel import Change, Ledger, Note, Rejected, Scope
from lingshu.kernel.ledger import canonical, change_from, loads

T = datetime(2026, 11, 11, 12, tzinfo=UTC)
A = Scope("space", "keeper")
ROOT = Path(__file__).resolve().parents[1]


def add(name="a"):
    return Change(
        "add",
        note=Note(name, "diary", "message", "记一件事", "河畔散步", "郊游", T, name),
    )


class StoreTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "日记"
        self.s = journal.FileStore(self.root, A, create=True)
        self.initial = self.s.read().head

    def submit(self, *ops, token="one", clock=T, head=None):
        return self.s.write(
            ops,
            expected=self.initial if head is None else head,
            token=token,
            known=clock,
        )

    def test_create_explicit_and_verify_every_open(self):
        before = self.s.path.read_bytes()
        with self.assertRaisesRegex(Rejected, "already_initialized"):
            journal.FileStore(self.root, A, create=True)
        with self.assertRaisesRegex(Rejected, "scope"):
            journal.FileStore(self.root, Scope("space", "other"))
        self.assertEqual(self.s.path.read_bytes(), before)
        self.s.path.unlink()
        with self.assertRaisesRegex(Rejected, "missing_journal"):
            self.s.read()
        with self.assertRaisesRegex(Rejected, "missing_journal"):
            journal.FileStore(self.root, A)

    def test_no_partial_on_rejected_batch(self):
        for changes, why in [
            ((add(), add()), "duplicate_id"),
            ((add(), Change("withdraw", "unknown")), "missing_target"),
            (
                (
                    add(),
                    Change("add", note=replace(add("next").note, paths=(("no",),))),
                ),
                "missing_reference",
            ),
        ]:
            with self.subTest(reason=why):
                with self.assertRaisesRegex(Rejected, why):
                    self.submit(*changes)
                self.assertEqual(self.s.read().head, self.initial)
        with (
            patch.object(journal, "MAX_BYTES", len(self.s.path.read_bytes()) + 1),
            self.assertRaisesRegex(Rejected, "journal_limit"),
        ):
            self.submit(add())
        self.assertEqual(self.s.read().head, self.initial)

    def test_unknown_commit_resolution_and_token_conflicts(self):
        raw = self.s.path.read_bytes()
        with (
            patch.object(journal, "atomic_write_text", side_effect=OSError("before")),
            self.assertRaises(OSError),
        ):
            self.submit(add())
        self.assertEqual(self.s.path.read_bytes(), raw)
        writer = journal.atomic_write_text

        def write_then_fail(*args, **kwargs):
            writer(*args, **kwargs)
            raise OSError("after")

        with (
            patch.object(journal, "atomic_write_text", side_effect=write_then_fail),
            self.assertRaises(OSError),
        ):
            self.submit(add())
        ack = self.submit(add(), clock=T + timedelta(seconds=5))
        self.assertTrue(ack.duplicate)
        self.assertEqual(ack.revision, 1)
        self.assertEqual(self.s.read().head, ack.digest)
        for op in (
            add("other"),
            Change("add", note=replace(add().note, source="other")),
        ):
            with self.assertRaisesRegex(Rejected, "token_conflict"):
                self.submit(op)
        with self.assertRaisesRegex(Rejected, "clock_regression"):
            self.submit(
                add("b"), token="back", head=ack.digest, clock=T - timedelta(days=1)
            )
        self.submit(add("c"), token="later", head=ack.digest)
        self.assertEqual(self.submit(add()), ack)
        self.assertEqual(len(self.s.read().commits), 2)

    def test_concurrent_snapshot_has_only_one_winner(self):
        handles = [journal.FileStore(self.root, A) for _ in range(6)]
        ready = Barrier(len(handles))

        def race(n):
            store = handles[n]
            ready.wait(timeout=15)
            try:
                return store.write(
                    (add(str(n)),), expected=self.initial, token=str(n), known=T
                ).revision
            except Rejected as e:
                return str(e)

        with ThreadPoolExecutor(max_workers=len(handles)) as pool:
            self.assertCountEqual(
                pool.map(race, range(len(handles))), [1] + ["stale_snapshot"] * 5
            )
        self.assertEqual(len({s.read().head for s in handles}), 1)

    def test_modified_bytes_even_when_length_and_mtime_match(self):
        self.submit(add())
        doc = next((self.s.path.parent / "originals").rglob("*.md"))
        for path in (doc, self.s.path):
            raw = path.read_bytes()
            stat = path.stat()
            swapped = (
                raw.replace("河畔".encode(), "山间".encode())
                if path == doc
                else raw.replace(b'"head"', b'"meta"')
            )
            self.assertEqual(len(raw), len(swapped))
            self.assertNotEqual(raw, swapped)
            for bad in [
                swapped,
                raw[:-13],
                b"\xff",
                b"{}",
                raw + b" ",
                b'{"a":1,"a":2}',
            ]:
                path.write_bytes(bad)
                os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
                with self.assertRaisesRegex(Rejected, "integrity"):
                    self.s.read()
                with self.assertRaisesRegex(Rejected, "integrity"):
                    self.submit(add("x"), token="x")
                self.assertEqual(path.read_bytes(), bad)
            path.write_bytes(raw)
        self.assertEqual(len(self.s.read().commits), 1)

    def test_replay_synthetic_commits(self):
        for clock, changes in examples(T.date()):
            self.submit(
                *changes,
                clock=clock,
                token=str(len(self.s.read().commits)),
                head=self.s.read().head,
            )
        loaded = journal.FileStore(self.root, A).read()
        self.assertEqual(loaded, self.s.read())
        self.assertEqual(Ledger.load(loaded.dump(), A), loaded)
        data = loads(loaded.dump())
        data["commits"][1], data["commits"][2] = data["commits"][2], data["commits"][1]
        with self.assertRaises(Rejected):
            Ledger.load(canonical(data) + "\n", A)

    def test_reject_invalid_types_before_commit(self):
        for value in ["NaN", '{"name":"a","name":"b"}', "[Infinity]"]:
            with self.assertRaises(Rejected):
                loads(value)
        for r in [
            {},
            {"op": "add", "note": False},
            {"op": "close", "target": 3},
            {"op": "other"},
            {**loads(canonical(asdict(add()))), "unused": 0},
        ]:
            with self.assertRaises(Rejected):
                change_from(r)
        self.assertEqual(self.s.read().head, self.initial)

    def cli(self, cmd, *extra, payload=None, success=True):
        call = [
            sys.executable,
            "-X",
            "utf8",
            "-B",
            "-m",
            "lingshu",
            cmd,
            "--workspace",
            str(self.root),
            "--project",
            A.project,
            "--owner",
            A.owner,
            *extra,
        ]
        p = subprocess.run(
            call,
            cwd=ROOT,
            capture_output=True,
            timeout=20,
            check=False,
            input=payload.encode("utf-8") if payload else b"",
        )
        self.assertEqual(
            p.returncode,
            0 if success else 2,
            p.stderr.decode("utf8", errors="replace")[:200],
        )
        self.assertFalse(p.stderr if success else p.stdout)
        return json.loads(p.stdout if success else p.stderr)

    def test_cli_reopen_and_scope(self):
        self.root = self.root.parent / "cli"
        initial = self.cli("init")
        self.assertEqual(initial, self.cli("status"))
        params = ("--token", "batch1", "--expected", initial["head"])
        item = add()
        item = replace(item, note=replace(item.note, occurred=T.replace(year=2001)))
        self.assertFalse(
            self.cli("submit", *params, payload=canonical([asdict(item)]))["duplicate"]
        )
        self.assertTrue(
            self.cli("submit", *params, payload=canonical([asdict(item)]))["duplicate"]
        )
        query = self.cli("find", "河畔", "--part", "diary", "--match", "exact")
        self.assertEqual(query["hits"][0]["document"]["body"], "河畔散步")
        self.assertEqual(self.cli("omit", "a")["impact"]["lost"], ["a"])
        self.assertEqual(self.cli("skills"), [])
        self.assertEqual(self.cli("lookup", "--token", "batch1")["revision"], 1)
        call = ("context", "--event", "郊游", "--require", "a")
        packet = self.cli(*call)
        self.assertEqual(packet["added"], ["a"])
        self.assertEqual(
            self.cli(*call, "--present-stdin", payload=packet["append"])["append"], ""
        )
        self.assertEqual(self.cli("compare", str(self.root))["relation"], "same")
        self.assertEqual(
            self.cli("status", "--checkpoint", initial["head"])["revision"], 1
        )
        self.assertEqual(
            self.cli("status", "--checkpoint", "0" * 64, success=False),
            {"error": "history_changed"},
        )
        self.assertEqual(self.cli("handover", "郊游")["parts"][0]["state"], "blocked")
        self.assertEqual(
            self.cli("submit", *params, payload="{}", success=False),
            {"error": "sequence"},
        )
        self.assertEqual(
            self.cli("status", "--owner", "b", success=False), {"error": "scope"}
        )
