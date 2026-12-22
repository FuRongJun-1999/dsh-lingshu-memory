"""旧图对照只使用临时合成副本。"""

import hashlib
import json
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from lingshu.graph_review import inspect
from lingshu.kernel import Change, Ledger, Note, Scope
from lingshu.plugins.graph_format import finite_number


def digest(data):
    return hashlib.sha256(data).hexdigest()


class GraphReview(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.rows, self.journal, self.case, self.extra = [
            root / k for k in ("source", "journal", "case", "copy")
        ]
        self.row = dict(
            id="old-private",
            content="private-body",
            layer="contextual",
            path="never-open.md",
            tags=[],
            protected=True,
            sensitivity="internal",
            created_at=10,
            verification_basis="probe",
            condition_space=dict(
                observation_position="desk",
                time_window=[1, 20],
                observation_tool="probe",
                existence_constraint="test",
            ),
            non_applicable_conditions=["skip"],
            edges=[dict(target="outside", relation_type="depends_on")],
        )
        self.rows.write_bytes(json.dumps(self.row).encode())
        self.time = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.log = Ledger(Scope("local", "owner"))
        self.add("new", "private-body")
        context = dict(
            domain="team",
            session="sess",
            reader="reader",
            scope="project:p",
            valid_at=self.time.isoformat(),
            known_by=self.time.isoformat(),
        )
        self.old = dict(
            **context,
            results={
                self.row["id"]: dict(
                    state="readable", body_sha256=digest(b"private-body")
                )
            },
        )
        self.new = dict(**context, granted=True, mapping={self.row["id"]: "new"})
        self.manifest = dict(
            export_sha256=digest(self.rows.read_bytes()),
            written=1,
            skipped_unreadable=0,
            legacy=self.old,
            target=self.new,
        )

    def add(self, id, body):
        note = Note(id, "library", "claim", "title", body, "topic", self.time, "source")
        self.commit(Change("add", note=note), id, self.time)

    def commit(self, change, token, stamp):
        self.log, _ = self.log.append(
            (change,), expected=self.log.head, known=stamp, token=token
        )
        self.journal.write_bytes(self.log.dump().encode())

    def run_case(self):
        self.new["journal_sha256"] = digest(self.journal.read_bytes())
        self.case.write_bytes(json.dumps(self.manifest).encode())
        files = [self.rows, self.journal, self.case]
        before = [p.read_bytes() for p in files]
        result = inspect(self.rows, case=self.case, journal=self.journal)
        self.assertEqual(before, [p.read_bytes() for p in files])
        self.assertEqual(result["migration"], "blocked")
        return result

    def test_finite_number_rejects_huge_int_without_raising(self):
        """功能名：超大整数只判为非有限。适用条件：旧图时间或权重字段。子功能：逐行核对不被溢出打断。不适用条件：不判断数值语义范围。"""
        self.assertFalse(finite_number(10**400))
        self.assertTrue(finite_number(10**30))
        self.assertFalse(finite_number(float("inf")))
        self.assertFalse(finite_number(True))

    def test_oversize_timestamp_keeps_next_line(self):
        """功能名：逐行隔离越界数字。适用条件：旧图时间及时间窗包含过大整数。
        子功能：核对第一行待审字段和第二行正常时间，不改变来源。
        不适用条件：不接受无法解码的 JSON。
        """
        first = dict(
            self.row,
            created_at=10**400,
            condition_space=dict(self.row["condition_space"], time_window=[1, 10**400]),
        )
        raw = "\n".join(map(json.dumps, [first, dict(self.row, id="second")])).encode()
        self.rows.write_bytes(raw)
        a, b = inspect(self.rows)["nodes"]
        self.assertEqual((a["line"], b["line"]), (1, 2))
        for flag in ("missing_created_at", "review_time_window"):
            self.assertIn(flag, a["review"])
            self.assertNotIn(flag, b["review"])
        self.assertEqual(self.rows.read_bytes(), raw)

    def test_no_payload_and_no_implicit_permission(self):
        result = self.run_case()
        self.assertEqual(result["comparison"], {"same_text": 1})
        self.assertEqual(result["nodes"][0]["lineage_review"], ["unknown"])
        for value in ("private-body", "old-private", "never-open", "outside", "reader"):
            self.assertNotIn(value, json.dumps(result))
        self.old["results"] = {}
        self.assertEqual(self.run_case()["comparison"], {"unverified_exposure": 1})
        self.old["results"] = {"old-private": {"state": "denied"}}
        self.assertEqual(self.run_case()["comparison"], {"widened": 1})
        self.new["granted"] = False
        self.assertEqual(self.run_case()["comparison"], {"both_hidden": 1})

    def test_both_time_cutoffs(self):
        for field in ("known_by", "valid_at"):
            for side in (self.old, self.new):
                side[field] = (self.time - timedelta(seconds=1)).isoformat()
            self.assertEqual(self.run_case()["comparison"], {"lost": 1})
            self.old[field] = self.new[field] = self.time.isoformat()

    def test_lineage_and_later_withdrawal(self):
        stamp = self.time.isoformat()
        meta = dict(
            previous=None,
            occurred=stamp,
            known=stamp,
            withdrawn_at=None,
            source="source",
        )
        self.old["results"]["old-private"]["lineage"] = meta
        self.assertEqual(self.run_case()["nodes"][0]["lineage_review"], [])
        self.commit(
            Change("withdraw", target="new"), "withdraw", self.time + timedelta(hours=1)
        )
        meta.update(source="other", previous="missing")
        report = self.run_case()
        self.assertEqual(report["comparison"], {"lost": 1})
        self.assertEqual(
            report["nodes"][0]["lineage_review"], ["source", "previous", "withdrawn_at"]
        )

    def test_stale_or_mismatched_case(self):
        for field in ("session", "domain", "scope", "reader", "known_by", "valid_at"):
            self.new[field] = "other"
            with self.assertRaises(ValueError):
                self.run_case()
            self.new[field] = self.old[field]
        self.manifest["export_sha256"] = "stale"
        with self.assertRaises(ValueError):
            self.run_case()
        self.manifest["export_sha256"] = digest(self.rows.read_bytes())
        self.old["results"]["old-private"]["body_sha256"] = "stale"
        with self.assertRaises(ValueError):
            self.run_case()

    def test_unmapped_and_changed(self):
        self.add("another", "changed")
        self.new["mapping"]["old-private"] = "another"
        report = self.run_case()
        self.assertEqual(report["unmapped_visible"], 1)
        self.assertEqual(report["comparison"], {"changed": 1})
        self.new["mapping"] = {}
        self.assertEqual(self.run_case()["comparison"], {"unmapped": 1})

    def test_graph_partition_and_field_loss(self):
        self.assertIn("unresolved_target", inspect(self.rows)["nodes"][0]["review"])
        self.extra.write_bytes(
            self.rows.read_bytes()
            + b"\n"
            + json.dumps(dict(self.row, id="outside", edges=[])).encode()
        )
        node = inspect(self.rows, catalog=self.extra)["nodes"][0]
        self.assertEqual(node["edges"][0]["external_line"], 2)
        self.assertIn("external_target", node["review"])
        self.assertIn("protected_or_unknown", node["review"])
        self.extra.write_bytes(
            json.dumps(
                dict(self.row, condition_space={}, edges=[], protected=1)
            ).encode()
        )
        self.assertEqual(
            inspect(self.rows, retained=self.extra)["nodes"][0]["differences"],
            ["condition_space", "edges", "protected"],
        )
        with self.assertRaises(ValueError):
            inspect(self.rows, catalog=self.extra)

    def test_reject_ambiguous_input(self):
        raw = self.rows.read_bytes()
        for data in (
            b'{"id":"one","id":"two"}',
            raw + b"\n" + raw,
            b'{"id":"one","confidence":NaN}',
            b"\xff",
            b" ",
        ):
            self.rows.write_bytes(data)
            with self.assertRaises(ValueError):
                inspect(self.rows)
