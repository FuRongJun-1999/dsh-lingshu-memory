"""Synthetic handover. Run from the checkout, no account or store needed."""

import hashlib
import json
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from framework.contracts import extract_condition_space
from framework.evidence_pack import EvidenceView
from framework.model import Edge, Model, Node
from framework.read_get import ReadSnapshot

QUERY = {
    "condition_query": {
        "carrier": {"state": "declared", "text": "周报"},
        "method": {"state": "declared", "text": "签收"},
        "existence": {"state": "declared", "text": "现行"},
        "attributes": [],
    },
    "time_axis": "effective",
    "time_point": "2026-12-16T03:00:00Z",
}
ACTOR = {
    "tenant": "sample",
    "principal": "reader",
    "clearance": 1,
    "auth_epoch": 1,
    "policy_generation": 1,
    "expires_at": 200,
}


def example():
    window = {
        "start": {"state": "instant", "value": "2026-12-15T00:00:00Z"},
        "end": {"state": "instant", "value": "2026-12-17T00:00:00Z"},
    }
    readers = frozenset({"reader"})
    nodes, metadata = {}, {}
    bodies = {"receipt": "我已签收。", "abstract": "报告已签收。", "objection": "尚未签收。"}
    for key, body in bodies.items():
        sha = hashlib.sha256(body.encode()).hexdigest()
        summary = key == "abstract"
        edges = (Edge("receipt", "derived", 1, nodes["receipt"].content_sha),) if summary else ()
        nodes[key] = Node("sample", 1, sha, 1, readers, readers, edges)
        metadata[key] = {
            "domain": "public",
            "condition_space": extract_condition_space(QUERY["condition_query"]),
            "bitemporal": {"effective": window, "observed": window},
            "source_attribution": {"source_kind": "agent" if summary else "human", "source_id": key},
            "evidence": {
                "locator": {"node_id": key, "revision": 1, "content_sha": sha},
                "source_id": key,
                "source_kind": "derived" if summary else "raw",
                "derived_from": [
                    {"node_id": e.target, "revision": e.revision, "content_sha": e.content_sha} for e in edges
                ],
                "anchor": "签收",
                "role": "assistant" if summary else "user",
                "speech": "summary" if summary else "statement",
                "position": "deny" if key == "objection" else "affirm",
            },
        }
    return ReadSnapshot(3, 1, nodes, metadata), bodies


def run():
    view, bodies = example()
    evidence = EvidenceView(
        QUERY, context=ACTOR, now=100, view=view, model=Model(), body=lambda key, revision: bodies[key]
    )
    result = {}
    for name, scores, derived_limit in (
        ("原件与摘要", {"receipt": 1, "abstract": 100}, 1024),
        ("只带摘要", {"abstract": 100}, 1024),
        ("出现反证", {"receipt": 1, "abstract": 100, "objection": 2}, 1024),
        ("原件在包内但摘要超额", {"receipt": 1, "abstract": 100}, 0),
    ):
        result[name] = evidence.pack(
            ("签收",), scores, complete=True, total_bytes=4096, raw_bytes=2048, derived_bytes=derived_limit
        )
    return result


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
