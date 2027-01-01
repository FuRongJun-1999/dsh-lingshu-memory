"""Independent checks for the 1.0 trial's visible data and distribution boundary."""

from __future__ import annotations

import io
import tempfile
import tomllib
import unittest
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from lingshu.demo import ZONE
from lingshu.studio.server import ACCESS_ASSETS, ASSETS, READ_ASSETS
from lingshu.studio.session import Session
from scripts import public_guard

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 15, 22, 30, tzinfo=ZONE)


class TrialTests(unittest.TestCase):
    def setUp(self):
        self.s = Session.practice(clock=lambda: NOW)

    def state(self, **kw):
        return self.s.request({"op": "state", **kw})

    def archive(self, target):
        self.s.request(
            {
                "op": "write",
                "config": self.s.config,
                "token": "file-" + target,
                "expected": self.s.store.read().head,
                "change": {"op": "archive", "target": target},
            }
        )

    def proof(self):
        state = self.state()
        record = next(r for r in state["records"] if r["id"] == "delivery")
        self.assertNotIn("body", record)
        self.assertEqual(record["use"], "ready")
        self.assertEqual(record["belief"], "supported")
        self.assertEqual([r["state"] for r in record["paths"]], ["clear", "clear"])
        return record["readable"], [r["readable"] for r in record["paths"]]

    def test_proof_readability_must_not_leak_between_routes(self):
        self.assertEqual(self.proof(), (True, [True, True]))
        self.archive("same")
        self.assertEqual(self.proof(), (True, [False, True]))
        self.archive("signed")
        self.assertEqual(self.proof(), (False, [False, False]))

    def test_shared_archived_material_blocks_every_route(self):
        self.archive("rule")
        self.assertEqual(self.proof(), (False, [False, False]))

    def test_unavailable_reader_cannot_leave_a_positive_route(self):
        self.s.request(
            {
                "op": "configure",
                "config": self.s.config,
                "paused": False,
                "enabled": ["library"],
            }
        )
        records = self.state()["records"]
        self.assertEqual({r["part"] for r in records}, {"library"})
        all_paths = [p for row in records for p in row["paths"]]
        self.assertTrue(all_paths)
        self.assertFalse(any(p["readable"] for p in all_paths))
        self.assertNotIn("readback", str(all_paths))

    def test_day_watermark_is_the_actual_snapshot_instant(self):
        self.assertEqual(self.state()["valid_at"], NOW.isoformat())
        past = self.state(at="2026-12-14")
        self.assertEqual(past["valid_at"], "2026-12-14T23:59:59.999999+08:00")
        self.assertEqual(past["known"], "2026-12-15")
        self.assertNotIn("今天的报平安", str(past["records"]))

    def test_desktop_packaging_and_resource_scopes_are_exact(self):
        meta = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf8"))
        self.assertEqual(meta["project"]["version"],"1.1.3")
        self.assertEqual(
            meta["project"]["gui-scripts"]["lingshu-desktop"], "lingshu.desktop:main"
        )
        dist = meta["tool"]["setuptools"]
        self.assertFalse(dist["include-package-data"])
        self.assertEqual(
            set(dist["packages"]),
            {
                "lingshu",
                "lingshu.kernel",
                "lingshu.adapters",
                "lingshu.plugins",
                "lingshu.studio",
            },
        )
        self.assertEqual(
            set(dist["py-modules"]),
            {
                "framework.review_bundle",
                "framework.date_hint",
                "framework.scalars",
                "framework.attestation",
                "framework.evidence_delivery",
                "framework.protection_flags",
            },
        )
        self.assertNotIn("data-files", dist)
        assets = set(ASSETS) | set(ACCESS_ASSETS) | set(READ_ASSETS)
        self.assertEqual(set(READ_ASSETS), {"unified.html", "unified.css", "unified.js"})
        self.assertTrue(set(READ_ASSETS).isdisjoint(set(ASSETS) | set(ACCESS_ASSETS)))
        self.assertEqual(assets, set(dist["package-data"]["lingshu.studio"]))
        self.assertEqual(
            {"lingshu/studio/" + n for n in assets}, public_guard.STUDIO_FILES
        )
        published = {
            p.name
            for p in (ROOT / "lingshu/studio").iterdir()
            if p.suffix in (".html", ".js", ".css")
        }
        self.assertEqual(published, assets)
        self.assertTrue(
            {"atlas.js", "atlas.css", "rhythm.js", "rhythm.css"} <= published
        )

    def test_new_asset_registry_rejects_patterns_nested_or_non_ui_files(self):
        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(public_guard, "ROOT", Path(root)),
        ):
            for value in (
                '"*.js"',
                '"other.html"',
                '"subdir/hidden.js"',
                '"secret.py"',
                '"a.js","a.js"',
                '"../app.css"',
                "",
            ):
                with self.subTest(value=value):
                    Path(root, "pyproject.toml").write_text(
                        '[tool.setuptools.package-data]\n"lingshu.studio" = ['
                        + value
                        + "]\n",
                        encoding="utf8",
                    )
                    with self.assertRaises(ValueError):
                        public_guard.studio_files()

    def test_only_the_reviewed_synthetic_screenshot_can_be_published(self):
        source = ROOT / "docs/memory-atlas.png"
        approved = source.read_bytes()
        self.assertTrue(approved.startswith(b"\x89PNG\r\n\x1a\n"))
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "docs").mkdir()
            path = root / "docs/memory-atlas.png"
            with (
                patch.object(public_guard, "ROOT", root),
                redirect_stdout(io.StringIO()) as log,
            ):
                path.write_bytes(approved)
                self.assertFalse(public_guard.main())
                path.write_bytes(approved + b"different")
                self.assertTrue(public_guard.main())
                self.assertIn("unreviewed_capture", log.getvalue())
                path.write_bytes(approved)
                (root / "docs/extra.png").write_bytes(approved)
                self.assertTrue(public_guard.main())
                self.assertIn("unapproved_file_type", log.getvalue())

    def test_shared_count_boundary_stays_exact_without_contract_tools(self):
        from framework import scalars, security
        from framework.review_bundle import Budget

        self.assertIs(security.integer, scalars.integer)
        self.assertEqual(security.MAX, 9007199254740991)
        for value in (0, 1, 9007199254740991):
            self.assertEqual(Budget(value, value, 0, 1).available, value)
        for invalid in (-1, 9007199254740992, True, 1.0, None, "10"):
            with self.subTest(value=invalid), self.assertRaises(ValueError):
                Budget(invalid, 10, 0, 1)

    def test_one_clock_read_for_the_entire_state_even_at_midnight(self):
        from datetime import timedelta

        start = NOW.replace(hour=23, minute=59, second=59)
        with patch.object(
            self.s, "clock", side_effect=[start, start + timedelta(seconds=1)]
        ) as clock:
            state = self.state()
        self.assertEqual(state["at"], "2026-12-15")
        self.assertEqual(state["valid_at"], start.isoformat())
        self.assertEqual(state["now"], state["valid_at"])
        self.assertEqual(clock.call_count, 1)
