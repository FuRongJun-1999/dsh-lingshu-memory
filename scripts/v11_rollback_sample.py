"""在旧候选中保留排期、工作身份和待批内容，回退不触碰原始资料。"""

from pathlib import Path
import os
import sys, json
from datetime import UTC, datetime
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from scripts.v4_daily_dsh import (
    local_store,
    Note,
    Change,
    quick_upgrade,
    transition,
    connector,
    open_instance,
    Persona,
    Rejected,
)
from lingshu.plugins import planner


def verify():
    """功能名：核验回退样本。适用条件：指定隔离 DSH 与旧候选。
    子功能：核对排期、历史、待批和过期预览。不适用条件：不切换真实库，不调用模型。
    """
    if not __debug__ or os.environ.get("CUDA_VISIBLE_DEVICES") != "-1":
        raise SystemExit("需要隔离 CPU 环境")
    args = SimpleNamespace(
        node=Path(sys.argv[1]), client=Path(sys.argv[2]), bundle=Path(sys.argv[3])
    )
    print(
        "DSH client",
        json.loads(
            (
                args.client / "node_modules/@deepseek-ai/dsh-mcp-client/package.json"
            ).read_bytes()
        )["version"],
    )
    with TemporaryDirectory(prefix="plan-return-") as tmp:
        old, dest = Path(tmp) / "old", Path(tmp) / "migrated"
        old.mkdir(mode=0o700)
        src = local_store(old, create=True)
        now = datetime.now(UTC)
        orig = Note(
            "first", "diary", "message", "开会前", "打印校样", "校样", now, "test"
        )
        src.write(
            (Change("add", note=orig),),
            expected=src.read().head,
            known=now,
            token="one",
        )
        head = src.read().head
        first = transition._fingerprint(old)
        quick_upgrade.prepare(old, dest, quick_upgrade.review(old))
        active = transition.activate(old, dest)["path"]
        owner = Persona(open_instance(active))
        with connector(args, active) as call:
            i = call("identity", task="校样")
            j = call("identity", task="发行")
            assert j["new_conversation"] and "沿用" in j["hint"]
            status = call("memory_status", conversation=i["conversation"])
            assert status["task"] == "校样" and i["chat_code"] == status["chat_code"]
            req = call(
                "remember",
                conversation=i["conversation"],
                area="session",
                part="plan",
                title="确认纸张",
                content="合成底样",
                request_id="a",
            )
            assert req["status"] == "pending"
            (card,) = owner.dashboard()["pending"]
            assert card["id"] == req["id"] and card["chat_code"] == i["chat_code"]
            assert owner.decide(card["id"], card["stamp"], True)["status"] == "saved"
            preview = transition.rollback_preview(old, dest)
            assert preview["preserved"] == 1 and preview["pending"] == 0
            planner.run(
                owner.engine,
                "save_plan",
                dict(
                    target=req["id"],
                    previous=None,
                    settings={"day": "2032-03-05", "owner": "合成甲"},
                    token="schedule",
                ),
                expected=owner.store.read().head,
                now=datetime.now(UTC),
            )
            hold = call(
                "remember",
                conversation=i["conversation"],
                part="plan",
                title="核对封底",
                content="留作申请",
                request_id="b",
            )
            assert hold["status"] == "pending"
        try:
            transition.rollback(old, dest, expected=preview["stamp"])
        except Rejected as err:
            assert str(err) == "preview_changed"
        else:
            raise AssertionError("old preview incorrectly switched")
        revised = transition.rollback_preview(old, dest)
        assert (revised["replayed"], revised["preserved"], revised["pending"]) == (
            0,
            2,
            1,
        )
        assert [(row["title"], row["destination"]) for row in revised["items"]] == [
            ("确认纸张", "preserved"),
            ("日期规划", "preserved"),
            ("核对封底", "pending"),
        ]
        result = transition.rollback(old, dest, expected=revised["stamp"])
        assert transition._fingerprint(old) == first and result["pending"] == 1
        assert head == local_store(dest / "return/previous").read().head
        full = dest / "return/complete"
        holder = Persona(open_instance(full))
        with connector(args, full) as call:
            state = call("memory_status", conversation=i["conversation"])
            assert (
                state == status
                and call("memory_status", conversation=j["conversation"])["task"]
                == "发行"
            )
            (got,) = call("recall", conversation=i["conversation"], query="确认纸张")[
                "items"
            ]
            assert (
                got["id"] == req["id"]
                and got["part"] == "plan"
                and got["content"] == "合成底样"
            )
            assert req["id"] not in {
                m["id"]
                for m in call(
                    "recall",
                    conversation=j["conversation"],
                    query="确认纸张",
                    cross=True,
                )["items"]
            }
            assert (
                call(
                    "memory_status", conversation=i["conversation"], receipt=hold["id"]
                )["receipt"]["status"]
                == "pending"
            )
            assert call(
                "memory_status", conversation=j["conversation"], receipt=hold["id"]
            )["receipt"] == {"status": "unknown"}
            schedule = planner.run(
                holder.engine,
                "planner",
                {},
                expected=holder.store.read().head,
                now=datetime.now(UTC),
            )
            (row,) = schedule["items"]
            assert (
                row["id"] == req["id"]
                and row["settings"]["day"] == "2032-03-05"
                and row["settings"]["owner"] == "合成甲"
            )
        print(
            "PASS old 1 unchanged; complete 1 + goal + schedule; pending 1, cross-session isolation, exact work labels, stale preview blocked"
        )


if __name__ == "__main__":
    verify()
