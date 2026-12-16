"""Try one reviewed request in a fresh local synthetic store. No outbound action."""

import json
import sys
import tempfile
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from framework.evidence_review import Ref
from framework.memory_use import Field, Permit, Request, Snapshot, Support
from framework.memory_view import Record, Scope
from shadow_runtime import surface
from shadow_runtime.memory_use_port import Sources, release_file, review_file
from shadow_runtime.store import ShadowMarkdownStore


def run():
    scope = Scope("demo", "owner")
    audience = frozenset({"owner", "visitor"})
    today = date(2026, 12, 15)
    at = "2026-12-15T10:00:00Z"
    now = int(datetime(2026, 12, 15, 10, tzinfo=UTC).timestamp())
    actor = surface.context("owner", "demo", 1)
    location = Record("A", scope, "note", "展板", "位置", "东厅", today, today)
    private = Record("B", scope, "memo", "展板", "用途", "给同事的惊喜", today, today)
    permit = Permit(
        "guide",
        "report",
        audience,
        "展板在东厅。",
        (Support(Field("展板", "位置"), frozenset({location})),),
        today,
        today + timedelta(days=1),
    )
    request = Request(scope, today, "guide", "report", audience)
    snapshot = Snapshot((location, private), (permit,), complete=True)

    with tempfile.TemporaryDirectory() as root:
        store = ShadowMarkdownStore(root, synthetic=True)
        pins = []
        for row in snapshot.records:
            write = surface.write_request(
                row.key, row.value, at, ["owner"], 1, source_id=row.source
            )
            receipt = store.execute(write, actor, now)["historical_receipt"]
            pins.append(
                (
                    row.source,
                    Ref(
                        receipt["node_id"], receipt["revision"], receipt["content_sha"]
                    ),
                )
            )
        version = store.execute(surface.get_request(pins[0][1].id, at), actor, now)[
            "snapshot_ref"
        ]
        bundle = Sources(request, snapshot, version, tuple(pins))

        def provider():
            return actor, bundle

        options = {"binding_provider": provider, "clock": lambda: now, "max_reads": 2}
        draft = review_file(store, **options)
        if not draft.text:
            raise RuntimeError("DEMO_NOT_READY")
        allowed = release_file(store, draft.text, **options)
        extended = release_file(store, draft.text + private.value, **options)
        original = bundle
        bundle = replace(original, request=replace(request, audience=None))
        unknown = release_file(store, draft.text, **options)
        bundle = replace(original, snapshot=replace(snapshot, permits=()))
        revoked = release_file(store, draft.text, **options)
        return {
            "approved": allowed,
            "extended": extended,
            "unknown": unknown,
            "revoked": revoked,
        }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False))
