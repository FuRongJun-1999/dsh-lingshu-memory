"""R4 实际 DSH 版本的原生会话。合成同秒、同名、同首句，顺序调用。"""

from pathlib import Path
from tempfile import TemporaryDirectory
from lingshu.adapters.instance import catalog, open_instance
from lingshu.kernel import Rejected
from lingshu.persona import Persona
from scripts.v11_client import approve, client, options


def identities(opts):
    """功能名：核实单聊天归属。适用条件：隔离的真实 DSH 会话类及已安装工具执行器。
    子功能：同秒同开头、重复一百次、换话题、标题变更、历史中断、来源冲突与停用。不适用条件：不写真实 DSH 聊天。
    """
    with TemporaryDirectory(prefix="v11-identity-") as tmp:
        root = Path(tmp)
        owner = Persona(open_instance(root, create=True))
        with client(opts, root) as call:
            for variant in ("incomplete", "truncated"):
                failure = call(
                    "remember",
                    chat="a",
                    title="禁止误写",
                    content="隔离测试",
                    variant=variant,
                )
                assert failure["reason"] == "host_chat" and "原来的记忆已保留" in failure["hint"], failure
            assert (
                not owner.dashboard()["pending"]
                and not owner.dashboard()["conversations"]
            )
            first = call("memory_status", variant="prefixed")
            assert first["mode"] == "ask" and first["chat_code"]
            for i in range(100):
                row = call("identity")
                assert (
                    first["chat_code"] == row["chat_code"]
                    and not row["new_conversation"] and "已接回原聊天" in row["hint"]
                )
                assert "conversation" not in row
                with catalog(owner.store) as db:
                    assert db.execute("SELECT count(*) FROM jobs").fetchone() == (1,)
                    assert db.execute(
                        "SELECT count(*) FROM conversations"
                    ).fetchone() == (1,)
            for work in ("日常聊天", "换个工作", "继续日常聊天"):
                blocked = call("identity", task=work)
                assert (
                    blocked["status"] == "rejected" and "空参数" in blocked["hint"]
                ), blocked
            assert call("identity", variant="rename")["chat_code"] == first["chat_code"]
            assert call("identity", variant="different")["reason"] == "host_chat"
            assert call("identity")["chat_code"] == first["chat_code"]
            assert len(owner.dashboard()["conversations"]) == 1
            print(
                "PASS prefix skipped, missing/truncated blocked, retry, 100 calls, task rejected, title changed and conflict rejected",
                flush=True,
            )
            owner.switch("full", 0)
            saved = []
            for i in range(5):
                result = call(
                    "remember",
                    matter="项目" + str(i),
                    title="成果" + str(i),
                    content="初稿" + str(i),
                )
                assert result["status"] == "saved", result
                saved.append(result)
                assert call("identity")["chat_code"] == first["chat_code"]
            assert len({x["matter_id"] for x in saved}) == 5
            assert len(owner.dashboard()["conversations"]) == 1
            for i, r in enumerate(saved):
                items = call("recall", kind="records", matter=r["matter_id"])["items"]
                assert (
                    len(items) == 1
                    and items[0]["creator"] == first["chat_code"]
                    and items[0]["title"] == "成果" + str(i)
                )
            private = call(
                "remember",
                area="session",
                matter="隐私事项",
                title="只在甲聊",
                content="隐私便签",
            )
            other = call("identity", chat="b")
            assert (
                other["new_conversation"] and first["chat_code"] != other["chat_code"]
            )
            assert len(owner.dashboard()["conversations"]) == 2
            assert (
                len(
                    call("recall", kind="records", author=first["chat_code"], chat="b")[
                        "items"
                    ]
                )
                == 5
            )
            assert not call("recall", kind="records", cross=False, chat="b")["items"]
            assert not call("recall", query="隐私便签", cross=True, chat="b")["items"]
            assert "隐私事项" not in str(call("recall", kind="matters", chat="b"))
            assert (
                call("recall", kind="history", target=private["id"], chat="b")["status"]
                == "rejected"
            )
            assert (
                call(
                    "update_memory",
                    target=private["id"],
                    title="窜改",
                    content="错误",
                    chat="b",
                    cross=True,
                    reason="无权操作",
                )["status"]
                == "rejected"
            )
            assert (
                call(
                    "forget",
                    target=private["id"],
                    chat="b",
                    cross=True,
                    reason="无权操作",
                )["status"]
                == "rejected"
            )
            assert (
                call(
                    "reflect",
                    chat="b",
                    title="不能提炼",
                    content="不能提炼",
                    basis=[private["id"]],
                    condition="不能提炼",
                    cross=True,
                    reason="无权操作",
                )["status"]
                == "rejected"
            )
            assert call("recall", query="隐私便签")["items"][0]["id"] == private["id"]
            assert call("identity", chat="b")["chat_code"] == other["chat_code"]
            print(
                "PASS same host time, first message and workspace, 5 matters, A-B-A-B, private omitted from all 7 tools",
                flush=True,
            )
            old = owner.agent("identity", {"task": "历史合成凭据"})["conversation"]
            for name, params in [
                ("identity", {}),
                ("memory_status", {}),
                ("remember", dict(title="代写", content="禁止")),
                ("recall", dict(query="隐私便签")),
                (
                    "update_memory",
                    dict(target=saved[0]["id"], title="代写", content="禁止"),
                ),
                (
                    "reflect",
                    dict(
                        title="代写",
                        content="禁止",
                        basis=[saved[0]["id"]],
                        condition="禁止",
                    ),
                ),
                ("forget", dict(target=saved[1]["id"])),
            ]:
                rejected = call(name, conversation=old, **params)
                assert rejected["status"] == "rejected" and old not in str(rejected), (
                    name
                )
            assert (
                call("remember", title="旧版凭据", content=old, chat="b")["reason"]
                == "private_value"
            )
            assert (
                call("remember", matter=old, title="尝试写入", content="组别")["reason"]
                == "private_value"
            )
            owner.switch("ask", 1)
            wait = call(
                "remember", title="申请草稿", content="待我批准", matter="项目1"
            )
            assert wait["status"] == "pending"
            assert (
                call("memory_status", receipt=wait["id"], chat="b")["receipt"]["status"]
                == "unknown"
            )
            assert not call("recall", query="申请草稿", cross=True, chat="b")["items"]
            assert (
                call("forget", pending_only=True, target=wait["id"], chat="b")["status"]
                == "rejected"
            )
            assert (
                call("forget", pending_only=True, target=wait["id"])["status"]
                == "cancelled"
            )
            print(
                "PASS explicit legacy credentials rejected on all 7 tools, no credential writes, no peer draft",
                flush=True,
            )
            for n, expected in enumerate(("pending", "saved")):
                if n:
                    owner.switch("full", 2)
                record = saved[n]
                opts2 = dict(
                    target=record["id"],
                    title="成果" + str(n),
                    content="修订成果" + str(n),
                    chat="b",
                )
                assert call("update_memory", **opts2)["status"] == "rejected"
                assert call("update_memory", **opts2, cross=True)["reason"] == "reason"
                change = call(
                    "update_memory",
                    **opts2,
                    cross=True,
                    reason="订正第" + str(n) + "份",
                )
                assert change["status"] == expected, change
                if not n:
                    assert (
                        call("recall", kind="records", target=record["id"])["items"][0][
                            "edition"
                        ]
                        == record["id"]
                    )
                    approve(owner, change)
                for chat in ("a", "b"):
                    packet = call(
                        "recall", kind="records", target=record["id"], chat=chat
                    )
                    (now,) = packet["items"]
                    assert (
                        now["creator"] == first["chat_code"]
                        and now["editor"] == other["chat_code"]
                    )
                    assert (
                        now["edition"] == change["id"]
                        and now["matter"] == record["matter_id"]
                    )
                    words = call("recall", query=opts2["content"], chat=chat)["items"]
                    assert any(
                        row["id"] == change["id"]
                        and row["creator"] == first["chat_code"]
                        for row in words
                    )
                histories = call(
                    "recall", kind="history", target=record["id"], chat="b"
                )
                codes = [first["chat_code"], other["chat_code"]]
                assert [e["author"] for e in histories["editions"]] == codes
                assert [r["author"] for r in histories["revisions"]] == codes
                assert histories["revisions"][-1]["reason"] == "订正第" + str(n) + "份"
                assert histories["revisions"][-1]["actor"] == (
                    "automatic" if n else "approved"
                )
            assert call("identity", chat="b")["chat_code"] == other["chat_code"]
            outcome = call(
                "reflect",
                title="校核方法",
                content="先验收一份",
                condition="合成校对",
                basis=[saved[2]["id"]],
                cross=True,
                reason="参考完成记录",
                chat="b",
            )
            assert outcome["status"] == "saved", outcome
            assert (
                saved[2]["id"]
                in call("recall", query="校核方法", cross=True)["items"][0]["basis"]
            )
            print(
                "PASS collaboration in ask and full, retained creator and editor, original scope and traceable evidence",
                flush=True,
            )
        with client(opts, root) as call:
            assert call("identity", chat="b")["chat_code"] == other["chat_code"]
            assert call("identity")["chat_code"] == first["chat_code"]
            (chat,) = [
                r
                for r in owner.dashboard()["conversations"]
                if r["chat_code"] == first["chat_code"]
            ]
            try:
                owner.local(
                    "correct",
                    dict(sid=chat["sid"], expected=chat["job"], task="改到别处"),
                )
                raise AssertionError("reassigned")
            except Rejected as exc:
                assert str(exc) == "host_chat"
            head = owner.store.read().head
            owner.local("revoke", dict(sid=chat["sid"], expected=chat["job"]))
            assert call("identity")["reason"] == "chat_disabled"
            assert (
                call("remember", title="不能写", content="不能写")["reason"]
                == "chat_disabled"
            )
            assert call("memory_status")["reason"] == "chat_disabled"
            assert call("identity", chat="b")["chat_code"] == other["chat_code"]
            assert owner.store.read().head == head
        with client(opts, root) as call:
            assert call("identity")["reason"] == "chat_disabled"
            assert call("recall", kind="records", target=saved[0]["id"], chat="b")[
                "items"
            ]
            assert not call("recall", kind="records", target=private["id"], chat="b")[
                "items"
            ]
            assert owner.store.read().head == head
        print(
            "PASS two reopens, no rebind, disable survives restart, retained originals unchanged"
        )


if __name__ == "__main__":
    identities(options())
