"""只在临时目录演练试迁和中断恢复。"""

import hashlib
import json
import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from lingshu.adapters import graph_stage as disk
from lingshu.desktop import session_for
from lingshu.graph_stage import run
from lingshu.kernel import Horizon


class GraphStage(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "source"
        self.vault = Path(tmp.name) / "vault"
        for path in (self.root, self.vault):
            path.mkdir(mode=0o700)
        self.plan = self.root / "plan.json"
        self.rows = []
        self.audit = []
        self.data = dict(
            format="graph-trial/1",
            batch="one",
            domain="team",
            reviewed=True,
            captured="2025-05-01T00:00:00Z",
            approved={},
            snapshots=[],
            deletions=[],
        )
        self.node("a", "public")
        self.node("b", "project:p", edges=[{"relation_type": "tension", "target": "a"}])
        self.save()

    def file(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data.encode())
        return {"file": name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}

    def node(self, id, scope, edges=None, layer="knowledge"):
        body = "正文 " + id + "\n---\n后半段\n"
        fields = dict(
            id=id,
            layer=layer,
            sensitivity="public",
            created_at=1,
            edges=edges or [],
            condition_space={"time_window": [1, 22]},
            verification_basis="manual",
            tags=[],
            non_applicable_conditions=[],
        )
        header = (
            "---\n"
            + "".join(k + ": " + json.dumps(v) + "\n" for k, v in fields.items())
            + 'lifecycle_state: "active"\n---\n'
        )
        self.data["approved"][id] = dict(
            node=self.file(id + ".md", header + body), scope=scope, versions=[]
        )
        self.rows.append(dict(fields, protected=False, content=body))
        fingerprint = hashlib.sha1(
            body.strip().encode(), usedforsecurity=False
        ).hexdigest()[:12]
        self.audit.append(
            dict(id=id, t=1, op="add", actor="owner", payload_hash=fingerprint)
        )

    def save(self, filename="plan.json"):
        self.data["catalog"] = self.file(
            "rows.jsonl", "\n".join(map(json.dumps, self.rows))
        )
        self.data["audits"] = [
            self.file("audit.jsonl", "\n".join(map(json.dumps, self.audit)))
        ]
        self.file(filename, json.dumps(self.data))
        return self.root / filename

    def stage(self):
        return run(self.plan, "stage", self.vault)

    def test_plan_replay_verify_retire(self):
        before = {p: p.read_bytes() for p in self.root.iterdir()}
        plan = run(self.plan)
        self.assertEqual(list(self.vault.iterdir()), [])
        receipt = self.stage()
        self.assertEqual(receipt["receipt_sha256"], plan["receipt_sha256"])
        self.assertEqual(receipt, self.stage())
        self.assertEqual(receipt, run(self.plan, "verify", self.vault))
        self.assertEqual(receipt["edges"], {"external": 1})
        folder = next(self.vault.glob("*.ready"))
        idx = json.loads((folder / "index.json").read_bytes())
        edge = idx["edges"][0]
        self.assertEqual(idx["incoming"][edge["to"]], [0])
        self.assertEqual(edge["attributes"]["relation_type"], "tension")
        self.assertEqual(
            idx["entries"][edge["to"]]["metadata"]["condition_space"],
            {"time_window": [1, 22]},
        )
        for f in folder.glob("s-*"):
            studio = session_for("open", f)
            t = datetime.now(timezone.utc)
            view = studio.engine().snapshot(Horizon(t, t))
            self.assertFalse(view.readable())
            self.assertEqual(len(view.editions), 1)
            row = next(iter(view.editions.values()))
            self.assertTrue(row.note.archive_only)
            self.assertIn("---\n后半段", row.note.body)
        for _ in range(2):
            self.assertEqual(run(self.plan, "rollback", self.vault)["state"], "retired")
        self.assertFalse(folder.exists())
        with self.assertRaises(ValueError):
            self.stage()
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.iterdir()})

    def test_exclusions_and_historical_files(self):
        self.node("selfnode", "project:p", layer="self")
        self.node("hidden", "session:a")
        self.rows[-1]["protected"] = True
        self.node("private", "self:owner")
        self.data["deletions"] = [
            self.file("deleted", json.dumps({"id": "a", "t": 2, "hash": "old"}))
        ]
        name = "_protected_history/b/v1.md"
        self.data["snapshots"] = [
            self.file(
                "history",
                json.dumps(dict(t=3, node_id="b", action="preimage", snapshot=name)),
            )
        ]
        self.data["approved"]["b"]["versions"] = [
            self.file(name, '---\nid: "b"\n---\nold-body')
        ]
        self.save()
        report = self.stage()
        self.assertEqual(report["archived"], 1)
        self.assertEqual(
            report["held"], dict(withdrawal=1, reserved_layer=1, restricted=1, scope=1)
        )
        folder = next(self.vault.glob("*.ready"))
        idx = json.loads((folder / "index.json").read_bytes())
        evidence = next(iter(idx["entries"].values()))["evidence"]
        self.assertEqual(evidence["snapshots"][0]["at"], 3)
        self.assertNotIn("old-body", str(idx))
        self.assertEqual(report["edges"], {"unresolved": 1})

    def test_resume_after_interruption(self):
        write = disk.atomic_write_text

        def interrupted(path, *args, **kw):
            write(path, *args, **kw)
            if '"format":"lingshu/1"' in args[0]:
                raise OSError

        with patch.object(disk, "atomic_write_text", interrupted):
            with self.assertRaises(OSError):
                self.stage()
        self.assertFalse(list(self.vault.glob("*.ready")))
        with self.assertRaises(ValueError):
            run(self.plan, "verify", self.vault)
        self.assertEqual(self.stage()["archived"], 2)
        self.assertEqual(len(list(self.vault.glob("*.ready"))), 1)

    def test_changed_inputs_or_approval_rejected(self):
        self.data["reviewed"] = False
        self.save()
        with self.assertRaises(ValueError):
            self.stage()
        self.data["reviewed"] = True
        self.audit[0]["payload_hash"] = "mismatch"
        self.save()
        with self.assertRaises(ValueError):
            self.stage()
        (self.root / "a.md").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.stage()
        self.assertFalse(list(self.vault.iterdir()))

    def test_edited_target_not_overwritten(self):
        self.stage()
        p = next(self.vault.glob("*.ready/s-*/journal.json"))
        p.write_bytes(b"edited")
        for action in ("stage", "verify", "rollback"):
            with self.assertRaises(ValueError):
                run(self.plan, action, self.vault)
        self.assertEqual(p.read_bytes(), b"edited")

    def test_batch_collision_and_overlap(self):
        with self.assertRaises(ValueError):
            run(self.plan, "stage", self.root)
        self.stage()
        self.data["captured"] = "2025-06-01T00:00:00Z"
        self.save()
        with self.assertRaises(ValueError):
            self.stage()

    def test_join_requires_verified_disjoint_batches(self):
        one = self.data["approved"].pop("a")
        self.save()
        self.stage()
        self.data.update(approved={"a": one}, batch="two")
        other = self.save("other.json")
        run(other, "stage", self.vault)
        self.assertEqual(
            run(self.plan, "verify", self.vault, [other])["linked_elsewhere"], 1
        )
        with self.assertRaises(ValueError):
            run(self.plan, "verify", self.vault, [self.plan])
        run(other, "rollback", self.vault)
        with self.assertRaises(ValueError):
            run(self.plan, "verify", self.vault, [other])

    def test_join_respects_deletion_in_other_batch(self):
        one = self.data["approved"].pop("a")
        self.save()
        self.stage()
        self.data.update(
            approved={"a": one},
            batch="two",
            deletions=[
                self.file("deleted", json.dumps({"id": "b", "t": 2, "hash": "old"}))
            ],
        )
        other = self.save("later.json")
        run(other, "stage", self.vault)
        with self.assertRaisesRegex(ValueError, "withdrawal_conflict"):
            run(self.plan, "verify", self.vault, [other])

    def test_no_live_workspace(self):
        session_for("create", self.vault)
        before = {p: p.read_bytes() for p in self.vault.iterdir()}
        with self.assertRaises(ValueError):
            self.stage()
        self.assertEqual(before, {p: p.read_bytes() for p in self.vault.iterdir()})

    def test_no_external_input(self):
        self.data["approved"]["a"]["node"]["file"] = "../a.md"
        self.save()
        with self.assertRaises(ValueError):
            self.stage()
