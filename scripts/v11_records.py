"""R2 的原始记录、稳定编号、审批与中断恢复实测。"""

from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from lingshu.adapters.instance import open_instance
from lingshu.kernel import Rejected
from lingshu.persona import Persona
from lingshu.plugins import contact_example
from scripts.v11_client import approve, client, isolated, options


def check_revisions(opts):
    """功能名：核对单个会话处理多事项。适用条件：独立 DSH 执行器、两个合成实例。
    子功能：实际读写、同名定位、更名、修订、跨事项关联、私有过滤和重开。不适用条件：不按 DSH 进程数推算聊天数。
    """
    with TemporaryDirectory() as tmp:
        root = Path(tmp) / "first"
        host = Persona(open_instance(root, create=True))
        host.switch("full", 0)
        with client(opts, root) as call:
            before = call("memory_status")
            a = call("remember", part="matter", name="海棠")["matter_id"]
            b = call("remember", part="matter", name="校样")["matter_id"]
            note = call(
                "remember",
                title="信纸",
                content="初稿",
                matter=a,
                related=[b],
                reason="整理首稿",
            )
            second = call(
                "update_memory",
                target=note["id"],
                title="信纸",
                content="校订",
                reason="修订日期",
            )
            assert second["record_id"] == note["id"]
            tasks = [
                call("remember", part="plan", title="核查", content="封面", matter=a)[
                    "id"
                ]
                for _ in range(2)
            ]
            people = [
                call("remember", part="person", name="江海", caption=caption, matter=a)[
                    "person_id"
                ]
                for caption in ["排版", "复核"]
            ]
            assert len(set(tasks + people)) == 4
            for target, label in [
                (a, "花信"),
                (tasks[0], "核查封面"),
                (people[0], "江海明"),
            ]:
                result = call(
                    "update_memory",
                    target=target,
                    operation="rename",
                    name=label,
                    reason="按原始资料核对",
                )
                assert result["status"] == "saved", result
            rows = call("recall", kind="records", matter=a)["items"]
            by_id = {r["id"]: r for r in rows}
            assert (
                len(rows) == 5
                and by_id[tasks[0]]["title"] == "核查封面"
                and by_id[tasks[1]]["title"] == "核查"
            )
            assert (
                by_id[people[0]]["name"] == "江海明"
                and by_id[people[1]]["name"] == "江海"
            )
            assert call("recall", kind="records", matter="海棠")["items"] == rows
            (reference,) = call("recall", kind="records", matter=b)["items"]
            assert (
                reference == by_id[note["id"]] and reference["edition"] == second["id"]
            )
            history = call("recall", kind="history", target=second["id"])
            assert [r["edition"] for r in history["editions"]] == [
                note["id"],
                second["id"],
            ]
            assert [r["reason"] for r in history["revisions"]] == [
                "整理首稿",
                "修订日期",
            ]
            assert all(
                r["author"] == before["chat_code"] and r["at"]
                for r in history["revisions"]
            )
            assert len(host.dashboard()["conversations"]) == 1
            private = call(
                "remember",
                title="只读原件",
                content="独有正文",
                area="session",
                matter=a,
                related=[b],
            )
            assert len(call("recall", kind="records", matter=b)["items"]) == 2
            for main in (a, b):
                assert all(
                    i["id"] != private["id"]
                    for i in call("recall", kind="records", matter=main, chat="b")[
                        "items"
                    ]
                )
            assert (
                call("recall", kind="history", target=private["id"], chat="b")["status"]
                == "rejected"
            )
            print(
                "PASS matter and stable IDs, five visible records, two namesakes each, one primary and one related, private isolated"
            )
        with client(opts, root) as call:
            reopened=call("memory_status")
            assert all(before[k]==reopened[k] for k in ("mode","persona","persona_version","chat_code","task","paused"))
            assert call("recall", kind="history", target=note["id"]) == history
        with isolated(opts) as (_, call):
            other = call("memory_status")
            assert (
                before["persona"] != other["persona"]
                and before["persona_version"] != other["persona_version"]
            )
            assert not call("recall", kind="records", target=note["id"])["items"]
        print("PASS two instances and stable chat, persona, version, history")


def check_publication(opts):
    """功能名：中断与重试复核。适用条件：仅在临时持有人端模拟原件提交后的中断。
    子功能：检查冲突请求、依赖变化、审批时效和重开补齐。不适用条件：不破坏真实文件、不启动并发任务。
    """
    with isolated(opts) as (owner, call):
        args = dict(part="matter", name="新活动", request_id="once")
        draft = call("remember", **args)
        assert call("remember", **args) == draft
        assert (
            call("remember", **{**args, "name": "冲突"})["reason"] == "request_conflict"
        )
        result = approve(owner, draft)
        main = result["matter_id"]
        assert call("remember", **args)["matter_id"] == main
        held = call("remember", title="依赖", content="未准", matter=main)
        (row,) = owner.dashboard()["pending"]
        owner.switch("full", 0)
        assert (
            call("update_memory", operation="rename", target=main, name="新活动二")[
                "status"
            ]
            == "saved"
        )
        try:
            owner.decide(row["id"], row["stamp"], True)
            raise AssertionError("stale dependency accepted")
        except Rejected as err:
            assert str(err) == "stale_snapshot"
        assert not call("recall", kind="records", matter=main)["items"]
        assert (
            call("forget", target=held["id"], pending_only=True)["status"]
            == "cancelled"
        )
        owner.switch("ask", 1)
        draft = call(
            "remember",
            title="回执",
            content="已核对",
            matter=main,
            request_id="ordered",
        )
        with patch(
            "lingshu.persona.finish", side_effect=RuntimeError("after native commit")
        ):
            try:
                approve(owner, draft)
                raise AssertionError("interruption not exercised")
            except RuntimeError as err:
                assert str(err) == "after native commit"
        assert (
            call("memory_status", receipt=draft["id"])["receipt"]["status"] == "publishing"
        )
        assert call("recall",kind="records",matter=main)["reason"]=="publishing"
        restored = Persona(open_instance(owner.store.path.parent))
        assert not restored.dashboard()["pending"]
        assert (
            call("memory_status", receipt=draft["id"])["receipt"]["status"] == "saved"
        )
        (item,) = call("recall", kind="records", matter=main)["items"]
        assert item["id"] == draft["id"]
        assert len(call("recall", kind="history", target=item["id"])["revisions"]) == 1
        print(
            "PASS duplicate replay, conflict, stale approval, interruption, exact recovery"
        )


def check_legacy(opts):
    """功能名：保留旧身份和关系。适用条件：由既有流程生成的临时资料。
    子功能：核对真实人物编号、同名、关系、旧版链和无归属私有内容。不适用条件：不借旧名继承他人资料。
    """
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        owner = Persona(open_instance(root, create=True))
        owner.switch("full", 0)
        token = owner.agent("identity", dict(task="校样"))["conversation"]
        first = owner.agent(
            "remember", dict(conversation=token, title="卡片", content="旧文本")
        )
        second = owner.agent(
            "update_memory",
            dict(
                conversation=token, target=first["id"], title="卡片", content="新文本"
            ),
        )
        personal = owner.agent(
            "remember",
            dict(conversation=token, title="原私有", content="隔离", area="session"),
        )
        contact_example.load_example(
            owner.engine,
            expected=owner.store.read().head,
            token="practice",
            now=datetime.now(UTC),
        )
        before = owner.store.read().head
        with client(opts, root) as call:
            rows = call("recall", kind="records", cross=True)["items"]
            assert len([r for r in rows if r["part"] == "person"]) == 6
            assert len([r for r in rows if r["part"] == "relation"]) == 7
            assert personal["id"] not in {r["id"] for r in rows}
            history = call("recall", kind="history", target=second["id"])["editions"]
            assert [r["edition"] for r in history] == [first["id"], second["id"]]
        assert owner.store.read().head == before
        print(
            "PASS legacy 6 people, 7 relationships, exact history, personal withheld, original head unchanged"
        )


if __name__ == "__main__":
    opts = options()
    check_revisions(opts)
    check_publication(opts)
    check_legacy(opts)
