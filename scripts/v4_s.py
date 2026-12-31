"""1.1.1 双端逐项验收。只在空白临时实例上直调真实宿主，不访问模型。"""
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


CASES = {"04": collaboration}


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
            with tools(args, root) as send:
                case = Checks(owner, send)
                CASES[label](case)
                print("PASS", label, "DSH" if args.dsh else "Codex", case.calls, flush=True)


if __name__ == "__main__":
    main()
