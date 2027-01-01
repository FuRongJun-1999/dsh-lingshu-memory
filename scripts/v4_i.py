"""I 轮隔离宿主回归。只调用临时实例工具，禁止启动推理。"""
from __future__ import annotations

from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import os

from lingshu.adapters import portrait_index
from lingshu.adapters.instance import open_instance
from lingshu.persona import Persona
from lingshu.plugins import portraits
from lingshu.studio.session import Session
from scripts.v4_feedback import Checks, tools
from scripts import v4_i_connection, v4_i_contacts, v4_i_events, v4_i_forms, v4_i_guard, v4_i_lookup, v4_i_people
from scripts.v4_s_drafts import patch as revise


def interrupted(c, location, position):
    """功能名：分开审批的存储中断。适用条件：隔离申请，按顺序审批三条，留一条未勾选。
    子功能：在提交之前或之后模拟异常并逐一查证。不适用条件：不模拟真实断电。
    """
    owner = c.owner
    for k in range(4):
        name = f"{location}-{position}-{k}"
        c.send("remember", title=name, content="读书会报名 " + name)
    items = owner.dashboard()["pending"]
    assert len(items) == 4
    original = owner.engine.submit
    start = len(owner.store.read().commits)
    calls = []

    def submit(*args, **kwargs):
        """功能名：在指定位置中断。适用条件：临时引擎。子功能：按次序放行真提交。不适用条件：不能替换实库写入。"""
        calls.append(1)
        if len(calls) == position and location == "before":
            raise OSError("synthetic")
        result = original(*args, **kwargs)
        if len(calls) == position:
            raise OSError("synthetic")
        return result

    with patch.object(owner.engine, "submit", submit):
        answer = owner.batch(items[:3], True)
    known = position if location == "after" else position - 1
    assert [v["status"] for v in answer] == (
        ["saved"] * known + (["pending"] if location == "before" else []) + ["unprocessed"] * (3 - position)
    ), answer
    assert len(owner.store.read().commits) == start + known
    for k, row in enumerate(items):
        state = c.send("memory_status", receipt=row["id"])["receipt"]["status"]
        assert state == ("saved" if k < known else "pending")
    assert all(v["status"] == "saved" for v in owner.batch(items[:3], True))
    assert len(owner.store.read().commits) == start + 3
    assert owner.batch(items[3:], False)[0]["status"] == "rejected"


def submission(c):
    """功能名：两端逐项核对保存与审批。适用条件：新建测试实例。
    子功能：演练中断、待批、纠正、重试、统计异常、暂停和撤权。不适用条件：不替持有人操作真实资料。
    """
    owner = c.owner
    owner.switch("ask", owner.dashboard()["revision"])
    for location in ("before", "after"):
        for position in (1, 2, 3):
            interrupted(c, location, position)
    first = c.send("remember", title="纠正", content="我的同事方华喜欢摄影。", request_id="initial")
    assert first["status"] == "pending"
    assert revise(c, first["id"], content="我的同事江帆喜欢摄影。")["status"] == "pending"
    c.send("remember", title="不通过", content="我的同事刘红喜欢茶。")
    pending = owner.dashboard()["pending"]
    assert len(pending) == 2
    assert not c.read(kind="people")["items"]
    with patch.object(portraits, "Portraits", side_effect=TypeError("optional")):
        committed = owner.batch(pending[:1], True)[0]
        assert committed["status"] == "saved" and committed["organization"]["retry"]
    assert owner.batch(pending[1:], False)[0]["status"] == "rejected"
    assert [i["name"] for i in c.read(kind="people")["items"]] == ["江帆"]
    paused, names, rev = owner.settings()
    owner.configure(True, names, rev)
    assert c.send("memory_status")["paused"]
    assert c.call("recall", kind="people")["status"] != "found"
    with patch.object(portrait_index, "start", side_effect=TypeError("optional")):
        assert owner.configure(False, names, rev + 1) == rev + 2
    assert c.send("memory_status")["paused"] is False
    desk = Session(owner.store, persona=owner)
    try:
        with patch.object(portraits, "Portraits", side_effect=KeyError("optional")):
            state = desk.request(dict(op="state"))
            assert state["contact_count"] == "暂时无法统计"
        assert desk.request(dict(op="state"))["contact_count"] == 1
    finally:
        desk.close_background()
    c.send("remember", title="待核对", content="周六下午核对进度。")
    pending = owner.dashboard()["pending"]
    with patch.object(owner, "_reconcile", side_effect=OSError("synthetic")):
        assert owner.batch(pending, True)[0]["status"] == "unknown"
    assert c.send("memory_status", receipt=pending[0]["id"])["receipt"]["status"] == "pending"
    identity = c.send("identity")["chat_code"]
    chat = next(x for x in owner.dashboard()["conversations"] if x["chat_code"] == identity)
    owner.local("revoke", dict(sid=chat["sid"], expected=chat["job"]))
    assert owner.batch(pending, True)[0]["status"] == "blocked"
    assert c.call("recall", kind="people", cross=True)["status"] != "found"
    print("I0 six interruptions, 18 committed, 6 unselected, 1 unknown, final draft, pause, revoke and count checked")


def scope(c):
    """功能名：原生卡片与自动联系人只在自己的可见范围消歧。适用条件：独立两窗、真实助手。
    子功能：对比新增前后、同名、窄预算、作者、时间、撤权和第二实例。不适用条件：不证明未发送的聊天内容。
    """
    from lingshu.kernel.ledger import canonical

    c.write("校内", "图书馆一楼集合。", matter="校内活动")
    query = dict(query="陈禾是谁？")
    before = c.read(**query, matter="校内活动")
    for label in ("美术老师", "造型师"):
        c.send("remember", part="person", name="陈禾", caption=label, matter="校外观察")
    assert before == c.read(**query, matter="校内活动")
    assert not c.read(kind="people", query="陈禾", matter="校内活动")["items"]
    assert not c.read(**query, chat="b", cross=False).get("contacts")
    author = c.send("identity", chat="b")["chat_code"]
    assert not c.read(**query, author=author).get("contacts")
    scoped = c.read(**query, matter="校外观察")
    assert {r["caption"] for r in scoped["contacts"]} == {"美术老师", "造型师"}
    small = c.read(**query, matter="校外观察", budget=256)
    assert small.get("ambiguous") and "同名" in small["hint"] and len(canonical(small).encode()) <= 256
    assert "造型师" not in canonical(c.read(kind="associate", cue="陈禾喜欢什么礼物？"))
    c.write("过去的同学", "郑欣是我的大学同学。", matter="校内活动")
    work = c.write("有效期变化", "郑欣是我的同事。", matter="校内活动")
    assert c.read(query="郑欣是谁？", matter="校内活动")["ambiguous"]
    c.revise("expire", work["id"])
    current = c.read(query="郑欣是谁？", matter="校内活动")
    assert not current.get("ambiguous") and "同事" not in canonical(current)
    with TemporaryDirectory(prefix="separate-i-") as second:
        another = Persona(open_instance(Path(second) / "empty", create=True))
        assert not another.local("directory", dict(kind="people"))["items"]
    identity = c.send("identity")["chat_code"]
    chat = next(row for row in c.owner.dashboard()["conversations"] if row["chat_code"] == identity)
    c.owner.local("revoke", dict(sid=chat["sid"], expected=chat["job"]))
    assert not c.call("recall", **query).get("contacts")
    print("I1.1–2 no outside names, two local choices, small budget, alternate author and revoked chat")


def collaboration(c):
    """功能名：核对来源、去向及维护者。适用条件：两个宿主聊天有不同来源，使用同一测试人格。
    子功能：验证两档、跨会话声明、角色、空改名合并、失效的预览和私有范围。不适用条件：不复用日常凭据。
    """
    from scripts.v4_s_roles import role
    from scripts.v4_s_drafts import receipt

    author = role(c, "请编写代码", "开发者")
    editor = c.send("identity", chat="b")["chat_code"]
    assert editor != author
    item = c.note("本次交接", area="common", matter="校内活动")
    assert role(c, "请审阅刚才的代码", "审阅者") == author
    own = c.revise("correct", item, content="下午交接")
    assert own["status"] == "saved"
    ctx = dict(chat="b", cross=True, reason="根据会场通知更新交接记录")
    for op, fields in (
        ("correct", dict(content="订正日期")),
        ("change", dict(content="改到下午")),
        ("expire", {}),
        ("reclassify", dict(part="library")),
        ("split_record", dict(pieces=[dict(part="diary", title=k, content=k+"校对") for k in ("上篇", "下篇")])),
        ("deduplicate", dict(items=[c.note("校对deduplicate", area="common", matter="校内活动")])),
        ("dispute", dict(items=[c.note("异议来源", area="common", matter="校内活动")])),
    ):
        target = c.note("校对"+op, area="common", matter="校内活动")
        request = dict(operation=op, target=target, **fields)
        c.send("update_memory", **request, chat="b", reason="请检查日期", want="collaboration")
        c.send("update_memory", **request, chat="b", cross=True, want="reason")
        result = c.revise(op, target, **fields, chat="b", cross=True)
        if op == "reclassify":
            case = result["correction_id"]
            c.send("update_memory", operation="undo_correction", target=case, reason="分类无误", want="collaboration")
            c.revise("undo_correction", case, cross=True)
    first = c.send("remember", part="matter", name="校内活动", separate=True, aliases=["读书社"])["matter_id"]
    c.send("remember", title="归属", content="交接", chat="b", related=[first], want="collaboration")
    c.send("remember", title="归属", content="交接", chat="b", matter="读书社", want="collaboration")
    c.send("remember", part="matter", name="校阅组", parent=first, chat="b", want="collaboration")
    c.send("remember", part="matter", name="校阅组", parent=first, **ctx)
    c.write("读书报告", "第一章", matter="读书社", **ctx)
    for name in ("读书社", "校内活动", "另一个社团"):
        child = c.send("remember", part="matter", name=name, separate=True, chat="b")["matter_id"]
        transfer = dict(operation="merge_matter", target=child, into=first)
        c.send("update_memory", **transfer, chat="b", reason="整理社团", want="collaboration")
        assert c.send("update_memory", **transfer, **ctx)["status"] == "preview"
    secret = c.note("独立聊天自用", area="session")
    sibling = c.note("复核已经存在的词条", area="common")
    guard = dict(operation="correct", target=sibling, content="这一版应丢弃", **ctx)
    preview = c.send("update_memory", **guard)["review"]
    c.revise("correct", sibling, content="新版优先")
    assert c.call("update_memory", **guard, review=preview)["status"] == "rejected"
    assert not c.read(query="这一版应丢弃")["items"]
    with TemporaryDirectory(prefix="second-author-") as wd:
        other = Persona(open_instance(Path(wd) / "other", create=True))
        other.switch("full", 0)
        conversation = other.agent("identity", dict(task="另一人格"))["conversation"]
        foreign = other.agent("remember", dict(conversation=conversation, title="第二个空间", content="不同人格"))["id"]
    for mode in ("full", "ask"):
        if mode == "ask":
            c.owner.switch("ask", c.owner.dashboard()["revision"])
        c.send("update_memory", operation="correct", target=foreign, content="不许外传", **ctx, want="stale_target")
        c.send("update_memory", operation="correct", target=secret, content="不许外传", **ctx, want="stale_target")
        assert not c.read(query="独立聊天自用", chat="b", cross=True)["items"]
    original = c.send("remember", part="matter", name="新春活动")
    c.owner.switch("full", c.owner.dashboard()["revision"])
    alternative = c.send("remember", part="matter", name="新春活动", chat="b")
    c.owner.switch("ask", c.owner.dashboard()["revision"])
    choice = next(i for i in c.owner.dashboard()["pending"] if i["id"] == original["id"])
    assert [r["id"] for r in choice["choices"]] == ["separate"]
    assert c.owner.batch([dict(choice, choice=alternative["matter_id"])], True)[0]["status"] == "blocked"
    saved = c.owner.batch([dict(choice, choice="separate")], True)[0]
    assert saved["status"] == "saved" and saved["matter_id"] != alternative["matter_id"]
    pending = c.send("remember", title="我的原稿", content="保留初稿")
    draft = receipt(c, pending["id"])
    assert c.call("update_memory", operation="draft", target=pending["id"], changes={"content": "替换"},
                  version=draft["version"], **ctx)["status"] == "rejected"
    assert receipt(c, pending["id"])["version"] == draft["version"]
    assert c.send("remember", title="交流", content="最终稿", chat="b", matter=first,
                  want="collaboration")["reason"] == "collaboration"
    accepted = c.send("remember", title="交流", content="最终稿", matter=first, **ctx)
    assert accepted["status"] == "pending" and not c.read(query="最终稿", cross=True)["items"]
    request = next(i for i in c.owner.dashboard()["pending"] if i["id"] == accepted["id"])
    assert request["chat_code"] == editor and request["data"]["reason"] == ctx["reason"]
    assert c.owner.decide(request["id"], request["stamp"], True)["status"] == "saved"
    assert c.read(query="最终稿", cross=True)["items"]
    check = dict(operation="change", target=item, content="试图复用过期预览", **ctx)
    stamp = c.send("update_memory", **check)["review"]
    _, names, rev = c.owner.settings()
    c.owner.configure(True, names, rev)
    assert c.call("update_memory", **check, review=stamp)["status"] != "saved"
    c.owner.configure(False, names, rev + 1)
    row = next(r for r in c.owner.dashboard()["conversations"] if r["chat_code"] == editor)
    c.owner.local("revoke", dict(sid=row["sid"], expected=row["job"]))
    assert c.call("update_memory", **check, review=stamp)["status"] not in ("saved", "pending")
    assert not c.read(query="试图复用过期预览")["items"]
    print("I1.3–7 attribution, scope, dual consent modes, destination and revoked replay")


CASES = {"I0": submission, "persons": v4_i_forms.persons, "matters": v4_i_forms.matters, "plans": v4_i_contacts.plans, "names": v4_i_contacts.names, "scope": scope, "collab": collaboration,
         "bounds": v4_i_guard.boundaries, "receipts": v4_i_forms.receipts, "link": v4_i_connection.connection,
         "literal": v4_i_lookup.literal, "portions": v4_i_lookup.portions, "mixed": v4_i_lookup.mixed,
         "events": v4_i_events.events, "ties": v4_i_events.ties,
         "undo": v4_i_people.undo, "split": v4_i_people.split, "suspended": v4_i_people.suspended, "relations": v4_i_people.relations}


def main():
    """功能名：运行指定阶段。适用条件：已禁止设备推理，提供单个宿主。
    子功能：分组逐次建立临时资料和连接，输出真实调用数。不适用条件：不发送模型请求或迁入个人资料。
    """
    parser = ArgumentParser()
    host = parser.add_mutually_exclusive_group(required=True)
    host.add_argument("--dsh", type=Path)
    host.add_argument("--codex", type=Path)
    parser.add_argument("--node", type=Path)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--only", choices=list(CASES), nargs="+")
    args = parser.parse_args()
    if not __debug__ or os.environ.get("CUDA_VISIBLE_DEVICES") != "-1" or (args.dsh and not args.node):
        parser.error("请使用非优化模式、原有设备屏蔽并为 DSH 提供 Node")
    for name in args.only or CASES:
        with TemporaryDirectory(prefix="ls-i-") as temp:
            if name == "link":
                v4_i_connection.connection(args, Path(temp))
                continue
            root = Path(temp) / "instance"
            owner = Persona(open_instance(root, create=True))
            with tools(args, root, association=name in ('scope', 'plans', 'names', 'literal', 'portions', 'mixed')) as send:
                c = Checks(owner, send)
                after = CASES[name](c)
                print("PASS", name, "DSH" if args.dsh else "Codex", c.calls, "checked calls", flush=True)
            if name == "names":
                v4_i_contacts.history(owner, after)
                for _ in range(2):
                    with tools(args, root, association=True) as send:
                        v4_i_contacts.history_after(send, after)
            if name == "plans":
                with tools(args, root, association=True) as send:
                    v4_i_contacts.reopened(send, after)


if __name__ == "__main__":
    main()
