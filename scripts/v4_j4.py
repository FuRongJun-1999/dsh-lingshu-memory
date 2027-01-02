"""J4 两段聊天，不改变人格和权限档位。"""
from scripts.v4_i import collaboration
from scripts.v4_s_drafts import draft

SHARE = dict(cross=True, reason="把已经共同核对过的装订记录归回原事项")


def routes(c):
    """功能名：共有位置和同名选择。适用条件：只有临时聊天登录的测试人格。
    子功能：模拟自建同名、共有收件、跨任务引用、点选与另建。不适用条件：不按程序名推定来源。
    """
    for name, extra in (("待整理", {}), ("自我", {"part": "self"})):
        own = c.send("remember", part="matter", name=name)["matter_id"]
        a = c.write("样张" + name, "甲样张", **extra)
        b = c.write("丙样张" + name, "乙样张", chat="b", **extra)
        assert own != a["matter_id"] == b["matter_id"]
        c.send("remember", chat="b", matter=own, title="不会保存", content="未协作", want="collaboration")
        assert c.write("有号", "明确选中共有位置", chat="b", matter=a["matter_id"])
    cards = [c.send("remember", part="person", name=name, chat=chat) for name, chat in (("叶松", "a"), ("陈禾", "b"))]
    assert cards[0]["matter_id"] == cards[1]["matter_id"]
    target = c.send("remember", part="matter", name="装订")["matter_id"]
    ref = c.write("装订现场", "封面选用米白纸。", area="common", matter=target)["id"]
    other = c.note("裁切现场", area="common")
    first = c.send("reflect", title="汇总", content="按样书处理", condition="本批次", basis=[ref, other])
    second = c.send("reflect", title="检查", content="按样书抽查", condition="本批次", basis=[ref, other], chat="b")
    assert first["matter_id"] == second["matter_id"]
    note = dict(part="person_info", person=cards[1]["person_id"], topic="选材", basis=[ref], origin="user")
    assert c.send("remember", chat="b", **note)["matter_id"] == cards[1]["matter_id"]
    c.send("remember", **dict(note, topic="封面"), matter=target, chat="b", want="collaboration")
    assert c.send("remember", **dict(note, topic="纸张"), matter=target, chat="b", **SHARE)["matter_id"] == target
    for choice in ("here", "separate"):
        name = "装订" if choice == "here" else "校对"
        if choice != "here":
            c.send("remember", part="matter", name=name)
        personal = c.send("remember", part="matter", name=name, chat="b", separate=True)["matter_id"]
        args = dict(chat="b", title="我的工作", content="已送审", matter=name)
        proposed = c.send("remember", **args)
        assert {r["id"] for r in proposed["choices"]} == {personal, "separate"}
        item, = c.owner.dashboard()["pending"]
        chosen = personal if choice == "here" else "separate"
        saved = c.owner.batch([dict(item, choice=chosen)], True)[0]
        assert saved["status"] == "saved" and (saved["matter_id"] == personal) == (choice == "here"), saved
        again = c.send("remember", **dict(args, title="同一位置"))
        assert again["status"] == "saved" and again["matter_id"] == saved["matter_id"], again


def indirect(c):
    """功能名：审批前核实实际去向。适用条件：两档测试数据。
    子功能：恢复主项和次关联、改变父任务、拒绝私有和未批引用。不适用条件：不按共同可读推断共同修改。
    """
    other = c.send("remember", part="matter", name="原作者")["matter_id"]
    own = c.send("remember", chat="b", part="matter", name="整理人")["matter_id"]
    for kwargs in (dict(matter=other), dict(matter=own, related=[other])):
        original = c.write("初稿", "待审核", area="common", chat="b", **SHARE, **kwargs)["id"]
        classified = c.revise("reclassify", original, chat="b", part="library", cross=True)
        target = classified["correction_id"]
        c.send("update_memory", operation="undo_correction", target=target, chat="b", reason="复原", want="collaboration")
        c.revise("undo_correction", target, chat="b", cross=True)
    options = dict(part="plan", area="common", matter=own)
    parent = c.write("交付计划", "本月交付", plan={}, **options, **SHARE)["id"]
    child = c.write("排期", "校订", chat="b", plan={}, **options)["id"]
    assign = dict(chat="b", plan={"parent": parent})
    c.send("remember", title="新排期", **options, **assign, want="collaboration")
    assert c.send("remember", title="共同排期", **options, **assign, **SHARE)["status"] == "saved"
    progress = dict(operation="progress", target=child, **assign)
    c.send("update_memory", **progress, want="collaboration")
    secret = c.write("个人日程", "独立准备", part="plan", area="session", plan={})["id"]
    c.send("update_memory", **dict(progress, plan=dict(parent=secret)), **SHARE, want="plan_parent")
    c.owner.switch("ask", c.owner.dashboard()["revision"])
    c.send("update_memory", **progress, want="collaboration")
    assert not c.owner.dashboard()["pending"]
    row = c.send("update_memory", **progress, **SHARE)
    assert row["status"] == "pending"
    assert c.send("memory_status", receipt=row["id"])["receipt"]["status"] == "unknown"
    assert not c.one(kind="plans", target=child, chat="b").get("parent")
    item, = c.owner.dashboard()["pending"]
    assert c.owner.batch([item], True)[0]["status"] == "saved"
    assert c.one(kind="plans", target=child, chat="b")["parent"] == parent


CASES = routes, indirect, collaboration, draft
