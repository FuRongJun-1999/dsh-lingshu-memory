"""1.1.4 双端逐项验收。只在空白临时实例上直调真实宿主，不访问模型。"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from lingshu.adapters.instance import open_instance
from lingshu.kernel.model import Rejected
from lingshu.persona import Persona
from scripts.v4_feedback import tools
from scripts.v4_feedback_cases import Checks
from scripts.v4_s_drafts import draft, inbox
from scripts.v4_s_receipts import receipts
from scripts.v4_s_lookup import lookup
from scripts.v4_s_flow import journey
from scripts.v4_s_protection import protection, check_copy
from scripts.v4_s_roles import person, scene, isolate, exchange, attribution


def collaboration(c):
    """功能名：04 异窗协作与作者保留。适用条件：两个独立聊天和临时持有人。
    子功能：用任务、整理、人物和私有原件验证两档、失效快照和历史。不适用条件：不代表允许修改其他人格。
    """
    first = c.send("identity")["chat_code"]
    second = c.send("identity", chat="b")["chat_code"]
    assert first != second
    target = c.task("周六校稿", next="排版")
    rename = dict(chat="b", operation="rename", target=target, name="周日校稿")
    c.send("update_memory", want="collaboration", **rename)
    c.send("update_memory", want="reason", cross=True, **rename)
    ctx = dict(cross=True, reason="交付日调整到周日")
    assert c.send("update_memory", **ctx, **rename)["status"] == "saved"
    history = c.send("recall", kind="history", target=target)["revisions"]
    assert [h["author"] for h in history] == [first, second], history
    assert history[-1]["reason"] == ctx["reason"] and history[-1]["at"]
    assert history[-1]["previous"] == history[0]["version"]
    c.send("update_memory", **rename, **ctx, version=history[0]["version"], want="stale_snapshot")
    # 每次关联都须覆盖两端人物和来源。不能只校验第一张卡。
    a, b = [c.send("remember", part="person", name=x, caption="合成")["person_id"] for x in ("甲禾", "乙禾")]
    basis = c.note("校稿交接")
    for attrs in (
        dict(part="person_info", person=a, topic="交接"),
        dict(part="experience", person=a, topic="排版", role="编辑"),
        dict(part="relation", left=b, right=a, label="协作"),
    ):
        attach = dict(chat="b", basis=[basis], origin="user", **attrs)
        c.send("remember", want="collaboration", **attach)
        c.send("remember", want="reason", cross=True, **attach)
        assert c.send("remember", **attach, **ctx)["status"] == "saved"
    note = c.write("归档副本", "归档核查", matter="原分组")
    m = note["matter_id"]
    other = c.send("remember", part="matter", name="新分组")["matter_id"]
    for op, subject, changes in (
        ("archive", m, {}), ("reparent", m, {"parent":other}),
        ("move", note["id"], {"matter":other}), ("merge_matter", m, {"into":other}),
    ):
        data = dict(chat="b", operation=op, target=subject, **changes)
        c.send("update_memory", want="collaboration", **data)
        preview = c.send("update_memory", **data, **ctx)
        assert preview["status"] == "preview"
        result = c.send("update_memory", review=preview["review"], **data, **ctx)
        assert result["status"] == "saved"
        undo = dict(operation="undo", target=result["arrangement_id"])
        c.send("update_memory", **undo, want="collaboration")
        c.revise(**undo, cross=True)
    private = c.write("私有单", "仅限甲的校验码", area="session")
    c.send("update_memory", target=private["id"], title="其他", content="不可", chat="b",
           want="stale_target", **ctx)
    assert "仅限甲" not in str(c.read(query="私有单", cross=True, chat="b"))
    c.owner.switch("ask", 1)
    rename["name"] = "周一正式交付"
    draft = c.send("update_memory", **ctx, **rename)
    assert draft["status"] == "pending"
    item = c.owner.dashboard()["pending"][0]
    assert item["data"]["reason"] == ctx["reason"] and item["chat_code"] == second
    assert c.owner.decide(item["id"], item["stamp"], False)["status"] == "rejected"
    assert len(c.read(kind="history", target=target)["revisions"]) == 2
    c.send("update_memory", **ctx, **rename)
    item = c.owner.dashboard()["pending"][0]
    for _ in range(2):
        assert c.owner.decide(item["id"], item["stamp"], True)["status"] == "saved"
    assert len(c.read(kind="history", target=target)["revisions"]) == 3
    rename["name"] = "误覆盖"
    c.send("update_memory", **ctx, **rename)
    stale = c.owner.dashboard()["pending"][0]
    c.owner.switch("full", 2)
    c.send("update_memory", operation="rename", target=target, name="保留此版")
    try:
        c.owner.decide(stale["id"], stale["stamp"], True)
    except Rejected as error:
        assert str(error) == "stale_snapshot", error
    else:
        raise AssertionError("旧批准覆盖了新版本")
    assert "保留此版" in str(c.read(query="保留此版"))
    assert c.owner.dashboard()["pending"][0]["data"]["name"] == "误覆盖"
    print("04: original+editor, 3 attachments, 4 arrangements+undo, private, reject, retry, stale")


def pause(c):
    """功能名：05 暂停记忆保留人格。适用条件：临时工作台与同一宿主新旧聊天。
    子功能：先建立待批和独立目标，在两档检查旧页、双向分享、只读查看与恢复。不适用条件：不清除助手已有历史。
    """
    from lingshu.studio.session import Session

    owner = c.owner
    studio = Session(owner.store, persona=owner)
    prompt = "我是云雀校稿员，核对纸样。"
    note = c.note("停用前合成标记")
    c.write("读书会雨天约定", "集合地点改到一楼大厅，签到桌编号为松枝。", area="common")
    cue = "明天读书会碰上下雨，大家在哪里集合？"
    assert "松枝" in str(c.read(kind="associate", cue=cue))
    owner.switch("ask", 1)
    pending = c.send("remember", title="等待校稿", content="没有批准")
    old_stamp = owner.dashboard()["pending"][0]["stamp"]

    def visit(command, data, *, config=None, error=None):
        """功能名：按页面版本访问当前实例。适用条件：本机隔离会话。
        子功能：明确核对每种暂停拒绝。不适用条件：不代持有人处理任何实际申请。
        """
        try:
            reply = studio.request(dict(op="instance", config=config or (studio._selected or studio).config, command=command, input=data))
        except Rejected as exc:
            assert error == str(exc), (command, data, error, exc)
            return
        assert not error, (error, reply)
        return reply

    opts = dict(name="目标", prompt="我是独立的教师。")
    offer = visit("personas", dict(action="create_preview", **opts))
    other = visit("personas", dict(action="create", stamp=offer["stamp"], confirmed=True, **opts))["open"]
    visit("personas", dict(action="open", id=owner.store.scope.owner))
    studio_config = studio._selected.config
    target = Persona(studio._personas.get(other))
    fields = dict(ids=[note], target=other)
    before = target.store.read().head
    preview = visit("personas", dict(action="share_preview", **fields), config=studio_config)
    share = dict(action="share", stamp=preview["stamp"], confirmed=True, **fields)
    _, names, ver = target.settings()
    target.configure(True, names, ver)
    visit("personas", share, config=studio_config, error="paused")
    visit("personas", dict(action="share_preview", **fields), config=studio_config, error="paused")
    target.configure(False, names, ver+1)
    profile_before = c.send("memory_status")["persona_version"]
    for i, mode in enumerate(("ask", "full")):
        if i:
            owner.switch("full", 2)
        stale = studio._selected.config
        _, enabled, revision = owner.settings()
        owner.configure(True, enabled, revision)
        visit("personas", dict(action="create_preview", **opts), config=stale, error="stale_settings")
        current = studio._selected.config
        context = owner.context()
        assert prompt in context["instructions"] and context["version"] == profile_before
        assert not context["recent"] and "停用前" not in str(context)
        for chat in ("a", "fresh"):
            stat = c.send("memory_status", chat=chat)
            assert stat["paused"] and stat["mode"] == mode and not stat.get("recent") and not stat.get("attention")
            for name, params in [
                ("recall", dict(query="合成")), ("remember", dict(title="漏写", content="漏写")),
                ("update_memory", dict(target=note, title="误改", content="误改")),
                ("forget", dict(target=note)),
                ("reflect", dict(title="暂停", content="误提炼", basis=[note], condition="示例")),
            ]:
                c.send(name, chat=chat, want="paused", **params)
            # Codex 的输入事件应无附加内容。显式调用则返回暂停拒绝。
            auto = c.call("recall", chat=chat, kind="associate", cue=cue)
            c.calls += 1
            assert auto == {} or (auto.get("reason") == "paused" and not auto.get("items")), auto
        for tab, marker in (("records", "停用前合成标记"), ("pending", "没有批准"), ("profile", prompt)):
            result = visit("paused_view", dict(tab=tab), config=current)
            assert marker in str(result) and "stamp" not in str(result), result
        for op in ("batch", "switch", "profile_confirm", "task", "organize"):
            visit(op, {}, config=current, error="paused")
        for op in ("create", "import", "restore", "backup", "use", "associate", "inherit"):
            visit("personas", dict(action=op), config=current, error="paused")
        visit("personas", share, config=current, error="paused")
        assert target.store.read().head == before and not target.settings()[0]
        owner.configure(False, enabled, revision+1)
        studio.request({"op":"state"})
        assert c.send("memory_status")["mode"] == mode
        assert c.one(query="停用前合成标记")
        assert "松枝" in str(c.read(kind="associate", chat="after-" + mode, cue=cue))
        assert "没有批准" not in str(c.read(kind="associate", cue="等待校稿"))
        assert not c.read(query="漏写")["items"]
        assert [(x["id"],x["stamp"]) for x in owner.dashboard()["pending"]] == [(pending["id"],old_stamp)]
    assert c.note("恢复写入")
    print("05: 2 modes / old+new / both share directions / 3 read-only tabs / no replay")


def views(c):
    """功能名：验收授权原件和工作筛选。适用条件：隔离用户与浏览器。
    子功能：两端独立运行。不适用条件：不导入日常工作台。
    """
    from scripts.v4_s_views import views as examine
    examine(c)


CASES = {"flow": journey, "14": attribution, "13": lookup, "12": receipts, "11": inbox, "10": draft, "09": protection, "08": views, "04": collaboration, "05": pause, "01": person, "02": scene, "03": isolate}


def main():
    """功能名：一次选一个真实宿主。适用条件：禁用本机推理和 GPU，未使用优化模式。
    子功能：每项独立建库，核对工具调用数并保留出错位置。不适用条件：不替代浏览器、安装、模型行为与真人实测。
    """
    if not __debug__ or os.environ.get("CUDA_VISIBLE_DEVICES") != "-1":
        raise SystemExit("保留 GPU 屏蔽和 Python 断言")
    parser = argparse.ArgumentParser(description=__doc__)
    hosts = parser.add_mutually_exclusive_group(required=True)
    hosts.add_argument("--dsh", type=Path)
    hosts.add_argument("--codex", type=Path)
    parser.add_argument("--node", type=Path)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--only", nargs="+", choices=CASES)
    args = parser.parse_args()
    if args.dsh and not args.node:
        parser.error("需指定匹配的 Node")
    for label in args.only or CASES:
        with TemporaryDirectory(prefix="lingshu-s-") as folder:
            root = Path(folder) / "instance"
            owner = Persona(open_instance(root, create=True))
            if label == "05":
                from scripts.v11_client import confirmed
                confirmed(owner, "edit", prompt="我是云雀校稿员，核对纸样。")
            with tools(args, root, association=label in ("05","13","flow")) as send:
                case = Checks(owner, send)
                result = CASES[label](case)
                if label == "09":
                    check_copy(case, result, args)
                if label == "03":
                    exchange(case, result, args)
                print("PASS", label, "DSH" if args.dsh else "Codex", case.calls, flush=True)


if __name__ == "__main__":
    main()
