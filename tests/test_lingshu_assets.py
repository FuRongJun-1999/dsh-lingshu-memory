"""Packaging cannot carry an actor, a local success label, or authority across owners."""

import json
import unittest
from dataclasses import replace
from datetime import UTC, datetime

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import (
    Change,
    Engine,
    Horizon,
    Ledger,
    Note,
    Query,
    Rejected,
    Scope,
    Trial,
)
from lingshu.plugins import assets
from lingshu.plugins.search import builtins
from lingshu.workflow import run

T = datetime(2026, 4, 2, tzinfo=UTC)
H = Horizon(T, T)
NAME = "归档核验"
INPUTS = ("能读回", "字节相同")
STEPS = ("请收件方读回。", "按来源核对字节。")
BOUNDARY = "限已约定版本的归档，不承诺掉电安全。"


def engine(owner):
    scope = Scope("local", owner)
    return Engine(MemoryStore(scope), scope, builtins())


def commit(e, *cs):
    log = e.store.read()
    return e.submit(cs, expected=log.head, known=T, token=f"append-{len(log.commits)}")


def populate(e, version="v1", move="none"):
    observations = [
        ("learn", "11", True),
        ("learn", "10", False),
        ("learn", "01", False),
        ("check", "11", True),
        ("check", "01", False),
        ("check", "10", False),
    ]
    if move != "none":
        observations.extend(
            [
                ("transfer", "11", move == "pass"),
                ("transfer", "01", False),
                ("transfer", "10", False),
            ]
        )
    batch = []
    for i, (split, bits, passed) in enumerate(observations):
        k = f"{version}-{i}"
        inputs = tuple(zip(INPUTS, (b == "1" for b in bits), strict=True))
        n = Note(
            k,
            "diary",
            "trial",
            "试验",
            "只在当地出现的正文",
            "归档",
            T,
            e.scope.owner + "-" + k,
            origin="observed",
            trial=Trial(NAME, version, split, inputs, passed),
        )
        batch.append(Change("add", note=n))
    return commit(e, *batch)


def build(e, version="v1"):
    return assets.extract(
        e.snapshot(H), name=NAME, version=version, steps=STEPS, boundary=BOUNDARY
    )


def pin(e, r, mode="local", previous=None):
    v = e.snapshot(H)
    report = assets.audit(v, r, mode=mode)
    return assets.pin(
        e,
        r,
        expected=v.head,
        token="pin-" + r.version,
        now=T,
        previous=previous,
        mode=mode,
        fingerprint=report.fingerprint,
    )


class AssetTests(unittest.TestCase):
    def setUp(self):
        self.e = engine("sender")
        populate(self.e, move="fail")
        self.r = build(self.e)

    def test_independent_replay_requires_negative_cases_and_success(self):
        positive = ("case-1", {"能读回": True, "字节相同": True}, True)
        no_read = ("case-2", {"能读回": False, "字节相同": True}, False)
        mismatch = ("case-3", {"能读回": True, "字节相同": False}, False)
        self.assertEqual(
            assets.replay(self.r, (positive, no_read)).missing, ("字节相同",)
        )
        self.assertEqual(
            assets.replay(self.r, (positive, no_read, mismatch)).status, "covered"
        )
        bad = ("case-4", positive[1], False)
        self.assertEqual(assets.replay(self.r, (positive, bad)).failures, ("case-4",))
        with self.assertRaisesRegex(Rejected, "same_source"):
            assets.replay(self.r, (positive, positive))
        with self.assertRaisesRegex(Rejected, "schema"):
            assets.replay(self.r, (("invalid", {"能读回": 1}, True),))

    def test_cross_owner_transfer_needs_local_independent_splits(self):
        pin(self.e, self.r)
        item = assets.catalog(self.e.snapshot(H))[0]
        self.assertEqual(
            (item.status, item.audit.local.status, item.audit.transfer.status),
            ("ready", "covered", "counterexample"),
        )
        wire = run(
            self.e,
            {"action": "export_skill", "id": item.id},
            expected=self.e.store.read().head,
            now=T,
        )["package"]
        for secret in (
            "sender",
            "当地",
            "v1-1",
            "scope",
            "basis",
            "approved",
            "transfer",
        ):
            self.assertNotIn(secret, wire)
        target = engine("receiver")
        r = assets.unpack(wire)
        self.assertEqual(
            assets.audit(target.snapshot(H), r, mode="transfer").status, "need_examples"
        )
        populate(target, move="pass")
        v = target.snapshot(H)
        with self.assertRaisesRegex(Rejected, "unreviewed"):
            assets.pin(
                target,
                r,
                expected=v.head,
                token="wrong",
                now=T,
                previous=None,
                mode="transfer",
                fingerprint=item.audit.fingerprint,
            )
        args = {"action": "review_transfer", "package": wire}
        result = run(target, args, expected=v.head, now=T)
        self.assertEqual(result["audit"]["transfer"]["status"], "covered")
        receipt = run(
            target,
            args
            | {
                "action": "pin_skill",
                "mode": "transfer",
                "token": "import",
                "previous": None,
                "fingerprint": result["audit"]["fingerprint"],
            },
            expected=v.head,
            now=T,
        )
        show = run(target, {"action": "catalog"}, expected=receipt["digest"], now=T)
        self.assertEqual(show["assets"][0]["mode"], "transfer")
        self.assertEqual(show["assets"][0]["status"], "ready")

    def test_local_candidate_cannot_be_used_for_transfer_after_bad_or_missing_trial(
        self,
    ):
        for setting in ("fail", "none"):
            e = engine("receiver")
            populate(e, move=setting)
            self.assertEqual(
                assets.audit(e.snapshot(H), self.r, mode="transfer").status,
                "need_transfer",
            )
            with self.assertRaisesRegex(Rejected, "unreviewed"):
                pin(e, self.r, "transfer")

    def test_asset_never_becomes_a_fact_or_executes(self):
        pin(self.e, self.r)
        v = self.e.snapshot(H)
        self.assertNotIn(self.r.id, v.live)
        self.assertNotIn(self.r.id, v.positive)
        self.assertEqual(
            self.e.search("library", Query("归档", inspect=True), H).hits, ()
        )
        for values, status in (
            ({}, "unknown"),
            ({"能读回": False}, "missing"),
            (dict.fromkeys(INPUTS, True), "conditions_met"),
        ):
            check = assets.inspect(v, self.r.id, version="v1", values=values)
            self.assertFalse(check["executed"])
            self.assertEqual(check["status"], status)
            self.assertEqual(
                check["steps"], STEPS if status == "conditions_met" else ()
            )
        with self.assertRaisesRegex(Rejected, "version"):
            assets.inspect(v, self.r.id, version="v2", values={})
        with self.assertRaisesRegex(Rejected, "inputs"):
            assets.inspect(v, self.r.id, version="v1", values={"能读回": 1})
        self.assertEqual(
            Ledger.load(self.e.store.read().dump(), self.e.scope), self.e.store.read()
        )

    def test_new_version_and_archived_trials_require_recheck(self):
        pin(self.e, self.r)
        v2 = replace(self.r, version="v2")
        self.assertEqual(
            assets.audit(self.e.snapshot(H), v2, mode="local").status, "need_examples"
        )
        populate(self.e, version="v2")
        with self.assertRaisesRegex(Rejected, "stale_target"):
            pin(self.e, v2)
        pin(self.e, v2, previous=self.r.id)
        v = self.e.snapshot(H)
        new, old = assets.catalog(v)
        self.assertEqual((new.previous, old.status), (old.id, "superseded"))
        with self.assertRaisesRegex(Rejected, "recheck"):
            assets.active(v, self.r.id)
        commit(self.e, Change("archive", "v2-4"))
        self.assertEqual(assets.catalog(self.e.snapshot(H))[0].status, "recheck")
        commit(self.e, Change("restore", "v2-4"))
        self.assertEqual(assets.catalog(self.e.snapshot(H))[0].status, "ready")
        replaced = replace(self.e.snapshot(H).live["v2-4"], id="other")
        commit(self.e, Change("correct", "v2-4", replaced))
        item = assets.catalog(self.e.snapshot(H))[0]
        self.assertEqual(item.audit.local.status, "covered")
        self.assertEqual(item.status, "recheck")
        with self.assertRaisesRegex(Rejected, "new_version_required"):
            pin(self.e, replace(v2, steps=("换一套做法",)), previous=item.id)
        ack = assets.pin(
            self.e,
            v2,
            expected=self.e.store.read().head,
            now=T,
            previous=item.id,
            mode="local",
            fingerprint=item.audit.fingerprint,
            token="fresh",
        )
        self.assertNotEqual(ack.ids[0], item.id)
        updated = assets.active(self.e.snapshot(H), ack.ids[0])
        self.assertEqual(
            (updated.status, updated.version, updated.previous),
            ("ready", "v2", item.id),
        )

    def test_strict_import_and_declared_conditions(self):
        data = json.loads(self.r.pack())
        for invalid in (
            self.r.pack().replace("核对", "替换"),
            json.dumps(data | {"trusted": True}),
            json.dumps(data | {"recipe": data["recipe"] | {"name": "\ud801"}}),
            "{}",
        ):
            with self.assertRaises(Rejected):
                assets.unpack(invalid)
        other = replace(self.r, required=("能读回",))
        self.assertEqual(
            assets.audit(self.e.snapshot(H), other, mode="local").status, "rule_changed"
        )
        with self.assertRaisesRegex(Rejected, "control"):
            Note("bad", "library", "asset", "标题", "内容", NAME, T, "here")

    def test_followup_reports_only_active_edition_and_clears_on_restore(self):
        pin(self.e, self.r)

        def inspect_queue():
            log = self.e.store.read()
            result = run(
                self.e, {"action": "followups"}, expected=log.head, now=H.valid_at
            )
            self.assertEqual(self.e.store.read().head, log.head)
            self.assertNotIn("steps", str(result))
            return result["skills"]

        self.assertFalse(inspect_queue())
        commit(self.e, Change("archive", "v1-4"))
        self.assertEqual(
            inspect_queue(),
            [
                {
                    "id": self.r.id,
                    "name": self.r.name,
                    "version": "v1",
                    "reason": "disputed",
                }
            ],
        )
        commit(self.e, Change("restore", "v1-4"))
        self.assertFalse(inspect_queue())

    def test_same_evidence_can_be_revisited_without_reusing_an_approval(self):
        current = pin(self.e, self.r).ids[0]
        positive = self.e.snapshot(H).live["v1-3"]
        seen = [current]
        bases = []
        # A -> A+B -> A+B+C -> A+B. C is withdrawn. The last decision is
        # supported by a familiar set of observations, but is a new approval.
        for k in ("B", "C", None):
            change = (
                Change("add", note=replace(positive, id=k, source=k))
                if k
                else Change("withdraw", "C")
            )
            commit(self.e, change)
            view = self.e.snapshot(H)
            now = assets.catalog(view)[0]
            self.assertEqual(now.status, "recheck")
            bases.append(now.audit.basis)
            receipt = assets.pin(
                self.e,
                self.r,
                mode="local",
                previous=current,
                fingerprint=now.audit.fingerprint,
                expected=view.head,
                token=f"review-{len(seen)}",
                now=T,
            )
            current = receipt.ids[0]
            self.assertNotIn(current, seen)
            seen.append(current)
        self.assertEqual(bases[0], bases[2])
        self.assertNotEqual(bases[1], bases[2])
        self.assertEqual(
            [r.status for r in assets.catalog(self.e.snapshot(H))],
            ["ready", "superseded", "superseded", "superseded"],
        )
        self.assertEqual(assets.active(self.e.snapshot(H), current).recipe, self.r)
