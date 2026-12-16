"""Rehearse a closed, single-writer example in an isolated synthetic store."""

import json
import sys
import tempfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from framework.chinese_memory import ask_chinese, topics_chinese
from framework.context_recall_policy import Cue, Permission, Policy, inspect, preview
from framework.memory_view import Horizon, MemoryView, Record, Scope
from shadow_runtime import surface
from shadow_runtime.store import ShadowMarkdownStore

AT = "2026-12-14T10:00:00Z"
SCOPE = Scope("demo", "speaker")


def _day(day):
    return date(2026, 12, day)


def _records():
    def item(key, obj, field, value, day, *, learned=None, **options):
        return Record(
            key,
            SCOPE,
            key,
            obj,
            field,
            value,
            _day(day),
            _day(learned or day),
            **options,
        )

    return (
        item("E1", "咖啡", "甜度", "加糖", 8),
        item("E2", "咖啡", "甜度", "不加糖", 9, action="change", excludes=("拿铁",)),
        item("E3", "拿铁", "甜度", "加糖", 9, learned=10),
        item("E4", "拿铁", "甜度", "不加糖", 11, action="temporary", until=_day(12)),
        item(
            "E5",
            "拿铁",
            "甜度",
            "不加糖",
            9,
            learned=13,
            action="correct",
            replaces="E3",
        ),
        item("M1", "当日", "情绪", "有点着急", 13, kind="emotion", until=_day(14)),
        item(
            "M2",
            "当日",
            "情绪",
            "放松",
            14,
            kind="emotion",
            until=_day(15),
            origin="guess",
        ),
        item("S1", "助手", "表达顺序", "先列依据", 1, kind="self"),
        item("S2", "助手", "表达顺序", "先给结论", 10, kind="self", action="change"),
        item("S3", "助手", "表达顺序", "逐项说明", 13, kind="self", origin="role"),
    )


def _read_cue(store, actor, locator, key, tags, links):
    result = store.execute(surface.get_request(locator["id"], AT), actor, 10)
    if result["outcome"] != "ok" or len(result["records"] or ()) != 1:
        raise RuntimeError("DEMO_READ_UNAVAILABLE")
    record = result["records"][0]
    if record["locator"] != locator or record["body_sha"] != locator["content_sha"]:
        raise RuntimeError("DEMO_REVISION_CHANGED")
    # Labels and graph edges come from the fixture, never from the untrusted body.
    row = Record(
        key, SCOPE, key, key, "经历", record["body"], _day(10), _day(10), kind="episode"
    )
    return Cue(row, tags, links)


def _store_example():
    # Single writer. The owner's private note has no permission to appear in text.
    fixture = (
        ("R1", "雨天改为线上交接。", ("雨天",), ("R2", "private")),
        ("R2", "确认迟到时核对原操作。", ("回执",), ("R3",)),
        ("R3", "再比对报告版本。", ("版本",), ()),
        ("private", "仅供自己查看。", ("雨天",), ("other",)),
        ("other", "不借私人联想绕行。", ("其他",), ()),
    )
    actor = surface.context("reviewer", "demo", 1)
    horizon = Horizon(SCOPE, _day(14), _day(14))
    topics = topics_chinese("又下雨了")
    with tempfile.TemporaryDirectory() as root:
        store = ShadowMarkdownStore(root, synthetic=True)
        locators = {}
        for key, body, _, _ in fixture:
            write = surface.write_request(key, body, AT, ["reviewer"], 1, source_id=key)
            result = store.execute(write, actor, 10)
            if result["outcome"] != "ok":
                raise RuntimeError("DEMO_FIXTURE_FAILED")
            receipt = result["historical_receipt"]
            locators[key] = {
                "id": receipt["node_id"],
                "revision": receipt["revision"],
                "content_sha": receipt["content_sha"],
            }

        def snapshot():
            return tuple(
                _read_cue(store, actor, locators[key], key, tags, links)
                for key, _, tags, links in fixture
            )

        def grant(blocked):
            return Permission(
                True, frozenset(c for c in snapshot() if c.record.key not in blocked)
            )

        authorized = grant({"private"})
        restricted = grant({"private", "R2"})
        return {
            "owner": inspect(snapshot(), horizon, topics, Policy(slots=5)).selected,
            "silent": preview(snapshot(), horizon, topics),
            "permitted": preview(snapshot(), horizon, topics, permission=authorized),
            "revoked_bridge": preview(
                snapshot(), horizon, topics, permission=restricted
            ),
            "one_slot": preview(
                snapshot(), horizon, topics, Policy(slots=1), permission=authorized
            ),
        }


def run():
    def view(at, known):
        return MemoryView(Horizon(SCOPE, _day(at), _day(known)), _records())

    def answer(at, known):
        result = ask_chinese(view(at, known), "拿鐵要不要加糖？")
        return result.value or result.status

    return {
        "as_known": [answer(day, day) for day in range(8, 14)],
        "reassessed": [answer(day, 14) for day in range(8, 14)],
        "emotion_today": view(14, 14).resolve("emotion", "当日", "情绪").status,
        "style": view(14, 14).resolve("self", "助手", "表达顺序").value,
        "recall": _store_example(),
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, ensure_ascii=False))
