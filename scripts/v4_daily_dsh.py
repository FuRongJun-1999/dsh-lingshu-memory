"""通过 DSH 标准客户端串行验收日常操作，仅使用新建的临时人格和合成数据。"""
from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from lingshu.adapters import quick_upgrade, transition
from lingshu.adapters.instance import open_instance
from lingshu.adapters.journal import local_store
from lingshu.desktop import _return_details
from lingshu.kernel import Change, Horizon, Note, Rejected
from lingshu.persona import Persona
from lingshu.plugins.network import Network
from scripts.v4_safety_dsh import connector


def current_chat(args, root: Path) -> None:
    """功能名：在一条真实 DSH 连接上核对两份会话。适用条件：临时实例和虚构任务。
    子功能：逐次检查新开提醒与只读查验，拒绝借标记或改绑，验证待批归属、重连、停用和另一聊天。
    不适用条件：不从连接数推测窗口数，不打印凭据或使用真实资料。
    """
    owner = Persona(open_instance(root, create=True))
    with connector(args, root) as call:
        one = call("identity", task="试印合样")
        two = call("identity", task="纸面修整")
        assert one["conversation"] != two["conversation"] and one["chat_code"] != two["chat_code"]
        for result in (one, two):
            assert result["new_conversation"] and all(x in result["hint"] for x in ("新会话", "沿用", "memory_status"))
        assert one["conversation"] not in str(two) and one["task"] not in str(two)
        state = call("memory_status")
        assert set(state) == {"persona", "mode", "paused"} and state["mode"] == "ask"
        for chat in (one, two):
            token = chat["conversation"]
            assert call("memory_status", conversation=token) == dict(state, task=chat["task"], chat_code=chat["chat_code"])
            wrong = call("identity", task="另一工作", conversation=token)
            assert wrong["reason"] == "conversation" and token not in str(wrong)
            assert call("memory_status", conversation=chat["chat_code"])["reason"] == "conversation"
        # 在原聊天改换话题后，仍使用原来的值。
        a = call("remember", conversation=one["conversation"], title="封面排版", content="合成印张", area="work")
        assert a["status"] == "pending"
        assert call("memory_status", conversation=two["conversation"], receipt=a["id"])["receipt"] == {"status": "unknown"}
        desk = owner.dashboard()
        assert len(desk["conversations"]) == 2
        only, = desk["pending"]
        assert only["id"] == a["id"] and only["chat_code"] == one["chat_code"] and only["task"] == one["task"]
        owner.decide(a["id"], only["stamp"], True)
    with connector(args, root) as call:
        read = call("identity", conversation=one["conversation"])
        assert read["new_conversation"] is False and read["task"] == one["task"]
        assert call("recall", conversation=one["conversation"], query="合成印张")["items"][0]["id"] == a["id"]
        assert not call("recall", conversation=two["conversation"], query="合成印张")["items"]
        unused, = (c for c in desk["conversations"] if c["chat_code"] == two["chat_code"])
        owner.local("revoke", {"sid": unused["sid"], "expected": unused["job"]})
        assert call("memory_status", conversation=two["conversation"])["reason"] == "conversation"
        assert call("memory_status", conversation=one["conversation"])["chat_code"] == one["chat_code"]
    print("PASS portal #1183 new chat notice, current task, separate receipts, reconnect, revoke, original unchanged")


def plans(args, root: Path) -> None:
    """功能名：从标准 MCP 将计划放进工作台。适用条件：DSH 客户端与新建的合成实例。
    子功能：区分待批、取消、批准、同题知识和计划，复验重试、换窗、完全访问、禁用和私有范围。
    不适用条件：不发送通知，不借助任一模型或对真实资料排期。
    """
    owner = Persona(open_instance(root, create=True))
    with connector(args, root) as call:
        first = call("identity", task="图册")
        token = first["conversation"]
        sample = dict(conversation=token, part="plan", title="封底清样", content="核对合成色标", request_id="print")
        for invalid in (dict(source_date="2032-06-03"), dict(title="两\n行"), dict(due="2032-06-03")):
            err = call("remember", **dict(sample, **invalid))
            assert err["status"] == "rejected" and "计划日历" in err["hint"] and token not in str(err)
        assert call("remember", **dict(sample, content=token))["reason"] == "private_value"
        assert owner.pending()["count"] == 0
        old = call("remember", **dict(sample, request_id="wrong"))
        assert call("forget", conversation=token, target=old["id"], pending_only=True)["status"] == "cancelled"
        draft = call("remember", **sample)
        assert draft["status"] == "pending" and draft["part"] == "plan" and call("remember", **sample) == draft
        assert call("recall", conversation=token, query=sample["title"])["items"] == []
        item, = owner.dashboard()["pending"]
        assert item["id"] == draft["id"] and item["data"]["part"] == "plan" and item["area"] == "work"
        approved = owner.decide(item["id"], item["stamp"], True, {"content": "按页对色"})
        assert approved == {"status": "saved", "part": "plan", "id": draft["id"]}
        assert draft["request_id"] == sample["request_id"]
        assert call("remember", **sample) == dict(approved, request_id=sample["request_id"])
        assert call("memory_status", conversation=token, receipt=draft["id"])["receipt"]["status"] == "saved"
        peer = call("identity", task="图册", resume=True)["conversation"]
        found, = call("recall", conversation=peer, query=sample["title"])["items"]
        assert found["part"] == "plan" and found["content"] == "按页对色" and found["id"] == draft["id"]
        assert found["saved_by"] == "edited" and found["use"] == "incomplete"
        later = call("identity", task="图册")["conversation"]
        assert not call("recall", conversation=later, query=sample["title"])["items"]
        owner.switch("full", 0)
        private = call("remember", **dict(sample, request_id="own", area="session"))
        assert private["status"] == "saved" and private["part"] == "plan"
        assert private["id"] not in {i["id"] for i in call("recall", conversation=peer,
                                                           query=sample["title"], cross=True)["items"]}
        note = call("remember", **dict(sample, part="library", request_id="note"))
        results = call("recall", conversation=token, query=sample["title"])["items"]
        assert {i["id"]: i["part"] for i in results} == {note["id"]: "library", private["id"]: "plan",
                                                           draft["id"]: "plan"}
        protected = call("forget", conversation=token, target=draft["id"])
        assert protected["reason"] == "protected" and "计划日历" in protected["hint"]
        _, enabled, revision = owner.settings()
        revision = owner.configure(False, ("diary",), revision)
        disabled = call("remember", **dict(sample, request_id="paused"))
        assert disabled["reason"] == "disabled" and "图书馆" in disabled["hint"]
        assert not call("recall", conversation=token, query=sample["title"])["items"]
        owner.configure(False, enabled, revision)
        owner.switch("ask", 1)
        assert call("memory_status")["mode"] == "ask" and not owner.pending()["count"]
    print("PASS portal #1182 plan, cancel, edit, retry, resume or isolate, private, note, protected, disabled, ask")


def discovery(args, root: Path) -> None:
    """功能名：通过实际 DSH 检查漏传必填字段的纠正路径。适用条件：一次性合成资料库。
    子功能：按返回字段从本聊天匹配值，验证错误不复述、待批不增加、补一次可找回。
    不适用条件：不要求用户提供会话值，不模拟模型推理。
    """
    owner = Persona(open_instance(root, create=True))
    with connector(args, root) as call:
        assert call("memory_status")["mode"] == "ask"
        identity = call("identity", task="合成校对")
        handle = identity["conversation"]
        sample = "天青色纸签"
        for name in ("recall", "remember", "update_memory", "forget", "reflect"):
            err = call(name)
            assert err["status"] == "rejected" and err["reason"] == "arguments"
            assert err.get("missing", [])[:1] == ["conversation"]
            assert all(word in err["hint"] for word in ("identity", "conversation", "task"))
        assert not owner.dashboard()["pending"]
        draft = call("remember", conversation=handle, title="索引", content=sample)
        assert draft["status"] == "pending"
        assert call("recall", conversation=handle, query=sample)["items"] == []
        owner.batch(owner.dashboard()["pending"], True)
        for args_in in ({"query": sample}, {"query": sample, "limit": 10},
                        {"query": sample, "cross": False, "budget": 2048}):
            err = call("recall", **args_in)
            assert err["missing"] == ["conversation"] and "identity" in err["hint"]
            assert handle not in str(err) and sample not in str(err)
            field, = err["missing"]
            reply = call("recall", **args_in, **{field: identity[field]})
            assert reply["status"] == "found" and reply["items"][0]["content"] == sample
        err = call("recall", conversation=handle)
        assert err["missing"] == ["query"] and "query" in err["hint"] and handle not in str(err)
        assert not owner.dashboard()["pending"] and call("memory_status")["mode"] == "ask"
    print("PASS portal #1181 five tools, no argument echo, original chat recovery on one retry, ask unchanged")


def cancel(args, root: Path) -> None:
    """功能名：撤销错放的待批后只批准一次。适用条件：全新临时实例和实际 DSH 客户端。
    子功能：区分只查当前工作和回执查询，核对跨聊天、重提、人工抢先批准、普通撤回和完全访问。不适用条件：不操作日常待办或模型。
    """
    owner = Persona(open_instance(root, create=True))
    with connector(args, root) as call:
        assert call("memory_status")["mode"] == "ask"
        who = call("identity", task="修补班")["conversation"]
        other = call("identity", task="修补班", resume=True)["conversation"]
        note = dict(conversation=who, title="修补班集合", content="古籍室北门", area="common", request_id="first")
        a = call("remember", **note)
        assert a["status"] == "pending"
        old, = owner.pending("")["pending"]
        assert old["id"] == a["id"] and old["area"] == "common"
        pending = dict(id=a["id"], status="pending", action="remember", can_cancel=True)
        assert call("memory_status", conversation=who, receipt=a["id"])["receipt"] == pending
        assert call("memory_status", conversation=who, request_id="first")["receipt"] == pending
        for key in (dict(receipt=a["id"]), dict(receipt="absent"), dict(request_id="first")):
            assert call("memory_status", conversation=other, **key)["receipt"] == {"status": "unknown"}
        current = call("memory_status", conversation=who)
        assert set(current) == {"mode", "persona", "paused", "task", "chat_code"}
        assert current["task"] == old["task"] and current["chat_code"] == old["chat_code"]
        for wrong in (dict(receipt=a["id"]), dict(conversation=who, receipt=""),
                      dict(conversation=who, receipt=a["id"], request_id="first")):
            assert call("memory_status", **wrong)["reason"] == "arguments"
        assert "pending_only" in call("forget", conversation=who, target=a["id"])["hint"]
        undo = dict(conversation=who, target=a["id"], pending_only=True, request_id="undo")
        assert call("forget", **dict(undo, conversation=other))["reason"] == "not_pending"
        expected = dict(status="cancelled", id=a["id"])
        assert call("forget", **undo) == call("forget", **undo) == dict(expected, request_id=undo["request_id"])
        assert call("remember", **note) == dict(expected, request_id=note["request_id"])
        assert owner.decide(old["id"], old["stamp"], True) == expected
        for req in ("first", "undo"):
            assert call("memory_status", conversation=who, request_id=req)["receipt"] == dict(
                pending, status="cancelled", can_cancel=False)
        assert owner.pending()["count"] == 0
        assert call("recall", conversation=who, query=note["title"])["status"] == "unknown"
        b = call("remember", **dict(note, area="work", request_id="second"))
        current, = owner.pending("")["pending"]
        assert current["id"] == b["id"] != a["id"] and current["area"] == "work"
        assert owner.decide(current["id"], current["stamp"], True)["status"] == "saved"
        assert call("memory_status", conversation=who, receipt=b["id"])["receipt"] == dict(
            pending, status="saved", id=b["id"], can_cancel=False)
        old_cancel = dict(conversation=who, target=b["id"], pending_only=True)
        assert call("forget", **old_cancel)["reason"] == "not_pending"
        attempt = call("forget", conversation=who, target=b["id"])
        assert attempt["status"] == "pending"
        owner.switch("full", 0)
        assert call("forget", **old_cancel)["reason"] == "not_pending"
        assert call("forget", **dict(old_cancel, target=attempt["id"]))["status"] == "cancelled"
        item, = call("recall", conversation=who, query=note["title"])["items"]
        assert item["id"] == b["id"] and item["area"] == "work"
        assert owner.pending()["count"] == 0
    with connector(args, root) as call:
        receipt = call("memory_status", conversation=who, request_id="second")["receipt"]
        assert receipt["id"] == b["id"] and receipt["status"] == "saved"
        assert owner.pending()["count"] == 0
    print("PASS portal #1179 exact receipts, reconnect, seven tools, cancel/replay, peer denied, approve only B, both decision orders, full guard")


def person(args, root: Path) -> None:
    """功能名：申请真正的人物卡。适用条件：有联系人部件的新实例。
    子功能：校验审批前后、同名、单次回执、重试、联系人记录和停用状态。不适用条件：不创建人物关系、不提供查卡权限。
    """
    owner = Persona(open_instance(root, create=True))

    def people():
        """功能名：读取合成人物页。适用条件：仅当前测试实例。
        子功能：核对正式卡号和字段。不适用条件：不从待批数据推断保存结果。
        """
        now = datetime.now(UTC)
        return Network(owner.engine.snapshot(Horizon(now, now))).people

    with connector(args, root) as call:
        who = call("identity", task="装裱")["conversation"]
        data = dict(conversation=who, part="person", name="沈青", caption="古籍修复师", aliases=["青师傅"])
        assert call("remember", **dict(data, aliases=["沈青"]))["reason"] == "aliases"
        assert call("remember", **dict(data, caption=who))["reason"] == "private_value"
        assert call("remember", **dict(data, part="contacts"))["reason"] == "arguments"
        a = call("remember", **data, request_id="card1")
        assert a["part"] == "person" and a["status"] == "pending" and not people()
        row, = owner.pending("")["pending"]
        assert row["id"] == a["id"] and row["data"]["name"] == "沈青"
        assert owner.decide(row["id"], row["stamp"], True)["status"] == "saved"
        exact = call("memory_status", conversation=who, receipt=a["id"])["receipt"]
        assert exact["status"] == "saved" and exact["person_id"] in people()
        assert not any(v in str(exact) for v in ("沈青", "青师傅", "古籍修复师"))
        receipt = call("remember", **data, request_id="card1")
        assert receipt["person_id"] == exact["person_id"]
        assert receipt["status"] == "saved" and receipt["id"] == a["id"]
        card = people()[receipt["person_id"]]
        assert card["name"] == "沈青" and card["caption"] == "古籍修复师" and card["aliases"] == ("青师傅",)
        assert not owner.dashboard()["records"] and not call("recall", conversation=who, query="沈青")["items"]
        owner.switch("full", 0)
        b = call("remember", **dict(data, caption="装订师"), request_id="card2")
        assert b["status"] == "saved" and b["person_id"] != receipt["person_id"] and len(people()) == 2
        assert call("memory_status", conversation=who, request_id="card2")["receipt"]["person_id"] == b["person_id"]
        contact = call("remember", conversation=who, part="contacts", title="沈青", content="古籍修复师")
        assert contact["part"] == "contacts" and "person_id" not in contact and len(people()) == 2
        assert len(owner.dashboard()["records"]) == 1
        _, enabled, version = owner.settings()
        version = owner.configure(False, ("diary",), version)
        assert "person_id" not in call("memory_status", conversation=who, receipt=a["id"])["receipt"]
        assert "person_id" not in call("remember", **data, request_id="card1")
        failure = call("remember", **data)
        assert failure["reason"] == "disabled" and "联系人" in failure["hint"]
        owner.configure(False, enabled, version)
        assert call("memory_status", conversation=who, receipt=a["id"])["receipt"] == exact
        assert call("remember", **data, request_id="card1") == receipt
        assert len(people()) == 2
    print("PASS portal #1178 card receipts, real cards, aliases, credentials, approval/replay, same name, contacts separate, disabled")


def feedback(args, root: Path) -> None:
    """功能名：核对暂停状态和交付说明。适用条件：独立合成实例，两个会话。
    子功能：跨进程暂停、恢复、单笔回执，核对相关题文不会被当作私有原文。不适用条件：不比较检索性能或排名。
    """
    owner = Persona(open_instance(root, create=True))
    with connector(args, root) as call:
        status = call("memory_status")
        assert status["paused"] is False and status["mode"] == "ask"
        who = call("identity", task="修补班")["conversation"]
        pending = call("remember", conversation=who, title="待审核", content="保持原样")
        _, names, version = owner.settings()
        version = owner.configure(True, names, version)
        assert call("memory_status") == dict(status, paused=True)
        query = dict(conversation=who, receipt=pending["id"])
        assert call("memory_status", **query) == dict(status, paused=True, receipt={"status": "paused"})
        for tool, fields in (("identity", dict(task="新聊天")),
                             ("recall", dict(conversation=who, query="修复")),
                             ("remember", dict(conversation=who, title="暂停", content="未提交")),
                             ("forget", dict(conversation=who, target=pending["id"], pending_only=True))):
            result = call(tool, **fields)
            assert result["reason"] == "paused" and "暂停" in result["hint"]
        try:
            owner.switch("full", 0)
        except Rejected as exc:
            assert str(exc) == "paused"
        else:
            raise AssertionError("changed permission while paused")
        assert call("memory_status") == dict(status, paused=True)
        version = owner.configure(False, names, version)
        assert call("memory_status") == status
        owner.switch("full", 0)
        version = owner.configure(True, names, version)
        assert call("memory_status") == dict(status, paused=True, mode="full")
        assert call("memory_status", **query)["receipt"] == {"status": "paused"}
        assert call("recall", conversation=who, query="修复")["reason"] == "paused"
        owner.configure(False, names, version)
        assert call("memory_status") == dict(status, paused=False, mode="full")
        assert call("memory_status", **query)["receipt"] == dict(
            status="pending", id=pending["id"], action="remember", can_cancel=True)
        assert owner.pending()["count"] == 1
        two = call("identity", task="修补班", resume=True)["conversation"]
        private = call("remember", conversation=who, area="session", title="古籍修复周一", content="私有样本")
        public = call("remember", conversation=who, area="common", title="借阅登记", content="古籍修复")
        literal, = call("recall", conversation=two, query="古籍修复")["items"]
        assert literal["match"] == "literal" and literal["id"] == public["id"]
        result = call("recall", conversation=two, query="古籍修复周一", cross=True)
        item, = result["items"]
        assert item["match"] == "related" and item["id"] == public["id"]
        assert private["id"] not in str(result) and "私有样本" not in str(result) and "仅供参考" in result["reading_policy"]
    print("PASS engine #308 receipt paused ask/full, resume, pending retained, literal vs related, no private result")


def returning(args, root: Path) -> None:
    """功能名：通过 DSH 复现已批准的共同和工作两条增量。适用条件：合成的旧个人库。
    子功能：逐项核对去向、待批变化、过期预览、原目录和两个可读副本。不适用条件：不操作实际助手连接。
    """
    old, dest = root.parent / "original", root.parent / "upgrade"
    old.mkdir(mode=0o700)
    store = local_store(old, create=True)
    now = datetime.now(UTC)
    note = Note("earlier", "diary", "message", "原约定", "周三", "读书会", now, "test")
    store.write((Change("add", note=note),), expected=store.read().head, known=now, token="before")
    initial = transition._fingerprint(old)
    quick_upgrade.prepare(old, dest, quick_upgrade.review(old))
    active = transition.activate(old, dest)["path"]
    owner = Persona(open_instance(active))
    with connector(args, active) as call:
        who = call("identity", task="读书会")["conversation"]
        for area, title in (("common", "共同约定"), ("work", "工作约定")):
            assert call("remember", conversation=who, title=title, content="周四", area=area)["status"] == "pending"
        approved = owner.batch(owner.dashboard()["pending"], True)
        assert len(approved) == 2 and all(r["status"] == "saved" for r in approved)
        first = transition.rollback_preview(old, dest)
        assert (first["replayed"], first["preserved"], first["pending"]) == (0, 2, 0)
        assert [i["title"] for i in first["items"]] == ["共同约定", "工作约定"]
        assert all(i["destination"] == "preserved" for i in first["items"])
        draft = call("remember", conversation=who, title="临时补充", content="晚些再审")
        assert draft["status"] == "pending"
        try:
            transition.rollback(old, dest, expected=first["stamp"])
        except Rejected as exc:
            assert str(exc) == "preview_changed"
        else:
            raise AssertionError("accepted stale preview")
        assert quick_upgrade.phase(dest) == "active"
        revised = transition.rollback_preview(old, dest)
        assert revised["pending"] == 1 and "临时补充" in _return_details(revised)
        assert call("forget", conversation=who, target=draft["id"], pending_only=True)["status"] == "cancelled"
    preview = transition.rollback_preview(old, dest)
    assert preview["items"] == first["items"] and preview["pending"] == 0
    result = transition.rollback(old, dest, expected=preview["stamp"])
    assert all(result[k] == preview[k] for k in result)
    assert transition._fingerprint(old) == initial
    assert len(local_store(dest / "return/previous").read().commits) == 1
    full = dest / "return/complete"
    assert len(open_instance(full).read().commits) == 3
    with connector(args, full) as call:
        for title in ("原约定", "共同约定", "工作约定"):
            assert title in {i["title"] for i in call("recall", conversation=who, query=title)["items"]}
    print("PASS engine #308 rollback 0/2/0, per-item preview, stale approval blocked, previous 1, complete 3 via DSH")


def main():
    """功能名：选择日常复验场景。适用条件：本机已有 Node、DSH 和可选的解压包。
    子功能：逐项新建合成目录，逐个释放客户端。不适用条件：不加载真实助手配置、模型或外部资料。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("node", type=Path)
    parser.add_argument("client", type=Path)
    parser.add_argument("--bundle", type=Path)
    cases = {"1183": current_chat, "1182": plans, "1181": discovery, "1179": cancel, "1178": person, "308": feedback}
    parser.add_argument("--issue", choices=cases)
    args = parser.parse_args()
    args.node, args.client = args.node.resolve(strict=True), args.client.resolve(strict=True)
    if args.bundle:
        args.bundle = args.bundle.resolve(strict=True)
    manifest = args.client / "node_modules/@deepseek-ai/dsh-mcp-client/package.json"
    print("DSH client", json.loads(manifest.read_text(encoding="utf8"))["version"],
          "bundle" if args.bundle else "source", flush=True)
    for issue, run in cases.items():
        if args.issue in (None, issue):
            with TemporaryDirectory(prefix="daily-") as folder:
                run(args, Path(folder) / "instance")
    if args.issue in (None, "308"):
        with TemporaryDirectory(prefix="daily-return-") as folder:
            returning(args, Path(folder) / "instance")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("验收需要启用断言，请关闭 -O 和 -OO")
    main()
