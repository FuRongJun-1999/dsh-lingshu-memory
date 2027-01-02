"""J3 关系与来源保护。"""
from scripts.v4_i_people import relations, suspended
from scripts.v4_i_events import ties


def linked(c, who, label):
    """功能名：取未结束的关系。适用条件：已在临时库创建并看到了当前人物。
    子功能：逐一按类别核对。不适用条件：不丢弃已经结束的历史原件。
    """
    return [r for r in c.one(kind="people", target=who)["entries"]
            if r.get("label") == label and not r.get("ended")]


def native(c):
    """功能名：同段的独立来源。适用条件：两张手动已有档案。
    子功能：登记、正反、换依据、结束重建、图谱和编辑冲突。不适用条件：不强制建立联系人。
    """
    x, y = [c.send("remember", part="person", name=name, caption="学员")["person_id"] for name in ("何宁", "陈晓")]
    a, b, other = [c.write("议程" + str(n), "何宁、陈晓在场。" + str(n), matter="民乐")["id"] for n in range(3)]
    common = dict(part="relation", symmetric=True, origin="user")
    first = c.send("remember", left=x, right=y, label="搭档", basis=[a], **common)
    c.send("remember", left=y, right=x, label="搭档", basis=[a], want="duplicate_relation", **common)
    c.send("remember", left=y, right=x, label="搭档", basis=[b], **common)
    for person in (x, y):
        rel, = linked(c, person, "搭档")
        assert len(rel["support"]) == 2 and {s["id"] for s in rel["sources"]} == {a, b}
    graph = c.owner.local("directory", dict(kind="portrait_map"))
    assert sum(x["label"] == "搭档" for x in graph["links"]) == 1, graph
    row = c.send("remember", left=y, right=x, label="导游", basis=[other], **common)
    c.send("update_memory", operation="correct_relation", target=row["relation_id"], label="搭档",
           origin="user", symmetric=True, reason="同一关系", basis=[other], want="duplicate_relation")
    c.send("update_memory", operation="end_relation", target=first["relation_id"], reason="活动结束")
    assert not linked(c, x, "搭档")
    c.send("remember", left=x, right=y, label="搭档", basis=[other], **common)
    assert len(linked(c, x, "搭档")) == 1
    c.send("remember", left=x, right=y, label="朋友", basis=[a], **common)
    assert not linked(c, y, "朋友")[0]["recognized"]
    assert all(r["label"] != "朋友" for r in c.owner.local("directory", dict(kind="portrait_map"))["links"])
    for ref in (a, b):
        c.send("remember", left=x, right=y, label="联络员", basis=[ref], **common)
    item, = linked(c, x, "联络员")
    c.send("forget", operation="withdraw_relation", target=item["id"], reason="移除关联")
    assert not linked(c, y, "联络员")
    print("native reverse, co-attendance, edit, stage and map checked")


def movement(c):
    """功能名：移动和失效的区别。适用条件：从历史原话自动取得的人物。
    子功能：跟踪多个来源、仅一份有效和全部失效，含同文经历反复撤销。不适用条件：不将恢复过的材料当作新批准。
    """
    a = c.write("同学", "我的同学张伟喜欢书法。", matter="社团")
    b = c.write("同事", "同事陈禾在上海工作。", matter="社团")
    p, q = [r["organization"]["people"][0] for r in (a, b)]
    first = c.write("题外", "大学同学张伟负责联络。", matter="社团")["id"]
    second = c.write("记录", "大学同学张伟参加校庆。", matter="社团")["id"]
    target = c.send("remember", part="matter", name="归档资料")["matter_id"]
    args = dict(part="relation", symmetric=True, origin="user", label="同乡")
    c.send("remember", left=p, right=q, basis=[first], **args)
    c.send("remember", left=q, right=p, basis=[first], want="duplicate_relation", **args)
    moved = c.revise("move", first, matter=target)
    assert len(linked(c, p, "同乡")) == 1
    c.send("remember", left=q, right=p, basis=[second], **args)
    c.revise("undo", moved["arrangement_id"])
    row, = linked(c, p, "同乡")
    assert {r["id"] for r in row["sources"]} == {first, second}
    c.send("remember", left=p, right=q, basis=[first, second], **dict(args, label="校友"))
    c.revise("expire", first)
    for label in ("同乡", "校友"):
        one, = linked(c, p, label)
        assert [s["id"] for s in one["sources"]] == [second]
    c.revise("expire", second)
    assert not linked(c, p, "同乡") and not linked(c, p, "校友")


def undo_missing(c):
    """功能名：两端卡片同时失效时撤销。适用条件：合成原件和独立调整。
    子功能：到期、撤销和恢复，确认无关系回流。不适用条件：不恢复遗忘的正文。
    """
    r = c.write("旧照", "请记住张伟和李四。张伟与李四曾经一起读书。")
    p, q = [row["id"] for row in c.read(kind="people")["items"]]
    a = c.send("remember", part="relation", left=p, right=q, symmetric=True,
               label="故交", origin="user", basis=[r["id"]])
    expired = c.revise("expire", r["id"])
    assert not c.read(kind="people")["items"]
    c.revise("undo_people", a["change_id"])
    c.revise("undo_correction", expired["correction_id"])
    assert len(c.read(kind="people")["items"]) == 2 and not linked(c, p, "故交")


def accepted(c):
    """功能名：原话中的承认。适用条件：本人单向说明和双方明确确认。
    子功能：同场、意愿和转述不能建立双向朋友关系。不适用条件：不认证当事人身份。
    """
    c.write("介绍", "我有个朋友叫刘丽。")
    c.write("见面", "请记住韩宁和李四。韩宁和李四一起开会。")
    c.write("期待", "之前的韩宁希望和李四成为朋友。")
    c.write("转述", "据说之前的韩宁和李四是朋友。")
    first = c.owner.local("directory", dict(kind="portrait_map"))["links"]
    assert not any(r["label"] == "朋友" and r["symmetric"] for r in first)
    assert any(r["right"] == "speaker.user" and not r["symmetric"] for r in first)
    c.write("双方确认", "刚才说的韩宁和李四双方确认是朋友。")
    now = c.owner.local("directory", dict(kind="portrait_map"))["links"]
    assert sum(r["label"] == "朋友" and r["symmetric"] for r in now) == 1, now


CASES = accepted, native, movement, undo_missing, ties, relations, suspended
