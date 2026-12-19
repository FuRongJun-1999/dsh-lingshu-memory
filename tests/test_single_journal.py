"""Single-journal cutover, using disposable local records only."""

import contextlib
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from lingshu.adapters import durability
from lingshu.adapters.journal import FileStore
from lingshu.kernel import Change, Horizon, Note, Scope
from lingshu.plugins.project_recall import recall
from lingshu.studio.session import Session
from scripts.import_shadow import transfer
from scripts.lingshu_cli import main
from shadow_runtime import durability as legacy
from shadow_runtime import surface


class SingleJournal(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.src, self.dst = (Path(tmp.name) / n for n in ("old", "new"))
        self.store = FileStore(self.dst, Scope("local", "owner"), create=True)
        self.now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        clock = patch("scripts.import_shadow.datetime")
        clock.start().now.return_value = self.now
        self.addCleanup(clock.stop)
        with contextlib.redirect_stdout(io.StringIO()):
            main(["init", "--root", str(self.src)])
        self.add("first")

    def add(self, token, *opts):
        with contextlib.redirect_stdout(io.StringIO()):
            main(
                [
                    "write",
                    "--root",
                    str(self.src),
                    "--content",
                    "原件 " + token,
                    "--token",
                    token,
                    "--at",
                    "2025-01-01T00:00:00Z",
                    *opts,
                ]
            )

    def files(self, root):
        return {
            f.relative_to(root): f.read_bytes() for f in root.rglob("*") if f.is_file()
        }

    def test_one_receipt_across_entries(self):
        old, new = self.files(self.src), self.files(self.dst)
        plan = transfer(self.src, self.dst)["plan"]
        self.assertEqual(new, self.files(self.dst))
        head = transfer(self.src, self.dst, confirm=plan)["receipt"]
        saved = self.files(self.dst)
        self.assertEqual(
            transfer(self.src, self.dst, confirm=plan)["status"], "already_imported"
        )
        self.assertEqual(saved, self.files(self.dst))
        self.assertEqual(old, self.files(self.src))
        ui = Session(self.store, clock=lambda: self.now)
        self.assertEqual(ui.request({"op": "state"})["head"], head)
        pack = recall(
            ui.engine(),
            event="旧库导入",
            queries=["旧库原件 · node-1 · v1"],
            now=self.now,
        )
        self.assertEqual(pack["head"], head)
        self.assertEqual(pack["sources"], [])
        self.assertEqual(pack["results"][0]["status"], "review")
        self.assertEqual(pack["results"][0]["excerpt"]["origin"], "archive_excerpt")
        self.assertEqual(pack["results"][0]["excerpt"]["body"], "原件 first")
        self.assertEqual(
            pack["results"][0]["excerpt"]["until"], "2030-01-01T00:00:00+00:00"
        )
        cli = subprocess.check_output(
            [
                sys.executable,
                "-X",
                "utf8",
                "-B",
                str(Path(__file__).resolve().parents[1] / "scripts/lingshu_cli.py"),
                "status",
                "--workspace",
                str(self.dst),
            ]
        )
        self.assertEqual(json.loads(cli)["head"], head)

    def test_excerpt_cannot_ground_claim_or_objection(self):
        transfer(self.src, self.dst, confirm=transfer(self.src, self.dst)["plan"])
        ui = Session(self.store, clock=lambda: self.now)
        engine = ui.engine()
        view = engine.snapshot(Horizon(self.now, self.now))
        old = next(iter(view.live))
        self.assertNotIn(old, view.positive)
        self.assertNotIn(old, view.readable())
        self.assertEqual(view.proofs[old].use, "review")
        self.assertTrue(ui.request({"op": "state"})["records"][0]["archive_only"])

        def add(key, paths=(), against=()):
            return Change(
                "add",
                note=Note(
                    key,
                    "diary",
                    "event",
                    key,
                    key,
                    "旧库导入",
                    self.now,
                    key,
                    paths=paths,
                    against=against,
                ),
            )

        engine.submit(
            (
                add("direct"),
                add("unsupported", ((old,),)),
                add("challenge", ((old,),), ("direct",)),
                add("independent", ((old,), ("direct",))),
            ),
            expected=view.head,
            token="trust",
            known=self.now,
        )
        view = engine.snapshot(Horizon(self.now, self.now))
        self.assertEqual(view.readable(), {"direct", "independent"})
        self.assertEqual(view.witnesses["independent"], ("direct",))
        self.assertFalse(view.disputes)

    def test_excerpt_respects_limits_and_withdrawal(self):
        transfer(self.src, self.dst, confirm=transfer(self.src, self.dst)["plan"])
        engine = Session(self.store, clock=lambda: self.now).engine()
        view = engine.snapshot(Horizon(self.now, self.now))
        old = next(iter(view.live))
        title = view.live[old].title

        def query(event="旧库导入", phrase=title, at=self.now, limit=8192):
            result = recall(
                engine, event=event, queries=[phrase], now=at, max_bytes=limit
            )
            self.assertNotIn("原件 first", str(result))
            return result

        self.assertIn("budget", str(query(limit=256)))
        query(event="其他")
        query(phrase="旧库原件")
        query(at=view.live[old].until)
        for op in ("archive", "restore", "withdraw"):
            engine.submit(
                (Change(op, target=old),),
                expected=self.store.read().head,
                token=op,
                known=self.now,
            )
            if op != "restore":
                query()

    def test_stale_plan(self):
        plan = transfer(self.src, self.dst)["plan"]
        self.add("second")
        before = self.files(self.dst)
        with self.assertRaisesRegex(ValueError, "plan_changed"):
            transfer(self.src, self.dst, confirm=plan)
        self.assertEqual(before, self.files(self.dst))

    def test_extra_files_and_replay(self):
        """功能名：旧库完整性。适用条件：首次导入或复跑。子功能：额外修订与确认码。不适用条件：不改写源库。"""
        plan = transfer(self.src, self.dst)["plan"]
        transfer(self.src, self.dst, confirm=plan)
        before = self.files(self.dst)
        with self.assertRaisesRegex(ValueError, "plan_changed"):
            transfer(self.src, self.dst, confirm="0" * 64)
        first = next(self.src.rglob("rev_000001.md"))
        first.with_name("rev_000002.md").write_bytes(first.read_bytes())
        with self.assertRaisesRegex(ValueError, "unexpected_revision|integrity"):
            transfer(self.src, self.dst)
        self.assertEqual(before, self.files(self.dst))

    def test_unknown_node(self):
        """功能名：无主修订。适用条件：源库混有未知目录。子功能：预检终止。不适用条件：不尝试恢复。"""
        folder = self.src / "nodes" / "foreign"
        folder.mkdir()
        (folder / "rev_000001.md").write_bytes(b"unclaimed")
        with self.assertRaises(ValueError):
            transfer(self.src, self.dst)

    def test_no_partial_import(self):
        self.add("second", "--session", "private")
        before = self.files(self.dst)
        with self.assertRaisesRegex(ValueError, "unsupported_policy"):
            transfer(self.src, self.dst)
        self.assertEqual(before, self.files(self.dst))

    def test_damaged_original(self):
        next(self.src.rglob("*.md")).write_bytes(b"changed")
        before = self.files(self.dst)
        with self.assertRaises(ValueError):
            transfer(self.src, self.dst)
        self.assertEqual(before, self.files(self.dst))

    def test_no_mixed_layout(self):
        self.assertIs(legacy, durability)
        old, new = self.files(self.src), self.files(self.dst)
        with self.assertRaises(ValueError):
            surface.open_store(self.dst)
        with self.assertRaises(ValueError):
            FileStore(self.src, Scope("local", "owner"), create=True)
        self.assertEqual(old, self.files(self.src))
        self.assertEqual(new, self.files(self.dst))
