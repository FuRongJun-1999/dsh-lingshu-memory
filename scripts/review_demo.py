"""Synthetic handoff. Only this demo's temporary directory receives fixture writes."""

import json
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from framework.evidence_review import Claim, Rule
from framework.review_bundle import Budget, Node
from shadow_runtime import surface
from shadow_runtime.review_port import Request, confirm_file, review_file
from shadow_runtime.store import ShadowMarkdownStore

EARLY = "2026-05-28T10:00:00Z"
LATE = "2026-06-02T10:00:00Z"
SCOPE = {
    "project": "demo",
    "subject": "receiver",
    "object": "report",
    "audience": "team",
    "purpose": "handoff",
}
PROCEDURE = Claim("library", "procedure")
READBACK = Claim("diary", "readback")
MATCH = Claim("diary", "digest-match")
GOAL = Claim("diary", "delivered")
PLAN = (
    Node("handoff", "group"),
    Node("review", "group", "handoff"),
    Node("method", "library", "review"),
    Node("results", "diary", "review"),
    Node("owner", "contacts", "handoff", required=False),
)


def run():
    actor = surface.context("reviewer", "demo", 1)
    scope = surface.condition_space()
    scope["attributes"] = SCOPE
    request = Request(
        event="delivery",
        version=7,
        condition=scope,
        valid_at=EARLY,
        known_at=EARLY,
        units=("library", "diary", "contacts"),
        nodes=PLAN,
        goal=GOAL,
        rules=(Rule("receipt", (PROCEDURE, READBACK, MATCH)),),
        limit=4,
        complete=True,
    )
    with tempfile.TemporaryDirectory() as root:
        store = ShadowMarkdownStore(root, synthetic=True)
        options = {"binding_provider": lambda: (actor, request), "clock": lambda: 20}

        def save(token, text, claim, *, learned=EARLY, stance="support"):
            row = surface.write_request(token, text, EARLY, ["reviewer"], 1, source_id=token)
            labels = {
                "review.event": "delivery",
                "review.version": "7",
                "review.unit": claim.unit,
                "review.claim": claim.name,
                "review.stance": stance,
                "review.clock": "learned",
            }
            row["condition_space"]["attributes"] = [
                {"key": k, "value": v} for k, v in sorted((SCOPE | labels).items())
            ]
            row["bitemporal"]["observed"] = surface.interval(learned, surface.FAR)
            if store.execute(row, actor, 10)["outcome"] != "ok":
                raise RuntimeError("DEMO_FIXTURE_FAILED")

        def read(allowance=3):
            return review_file(store, **options, budget=Budget(allowance, 4, 1, 2))

        save("method", "交付需要接收方读回报告并比对摘要。", PROCEDURE)
        save("queue", "报告已入队。", Claim("diary", "queued"))
        save("contact", "接收方负责比对。", Claim("contacts", "owner"))
        queued = read()
        save("receipt", "接收方读回了报告。", READBACK)
        save("compare", "摘要相符。", MATCH)
        save("correction", "后来收到报告未交付的直接反证。", GOAL, learned=LATE, stance="refute")
        budgets = [read(n) for n in range(4)]
        original = budgets[-1]
        approved = confirm_file(store, original, **options, budget=Budget(3, 4, 1, 2))
        request = replace(request, known_at=LATE)
        current = read()
        stale = confirm_file(store, original, **options, budget=Budget(3, 4, 1, 2))
        return {
            "queue_only": {
                "materials": queued.parts[0].state,
                "belief": queued.assessment.belief,
                "missing": [c.name for c in queued.assessment.paths[0].missing],
            },
            "budgets": [{"reads": d.reads, "materials": d.parts[0].state} for d in budgets],
            "as_known": {"belief": original.assessment.belief, "decision": approved.status},
            "reassessed": {
                "belief": current.assessment.belief,
                "status": current.assessment.status,
                "old_draft": stale.status,
            },
        }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
