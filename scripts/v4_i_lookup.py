"""I3 按可见范围查原话、问人物和联想的交叉检查。"""

from lingshu.kernel.ledger import canonical
from scripts.v4_i_contacts import remind


def literal(c):
    """功能名：比较原话与人物结论。适用条件：有原件但无礼物偏好、同名歧义。
    子功能：实际查完整标题、正文、仅人物、核对小预算和私有范围。不适用条件：不以标题代替人物证据。
    """
    title = "给刘佳买生日礼物"
    text = "刘佳是我的大学同学。预算二百元。"
    note = c.write(title, text, matter="校园")
    for query in (title, text, "预算二百元"):
        row = c.one(query=query, matter="校园")
        assert row["id"] == note["id"] and row["content"] == text
        if query == title:
            assert "contact" not in row and row["reference_only"] and "原话" in row["contact_notice"]
    reference = c.one(query="给刘佳准备什么生日礼物？")
    assert reference["reference_only"] and "contact" not in reference
    c.write("单位", "刘佳是我的同事。", matter="校园")
    ambiguous = c.read(query=title)
    assert ambiguous["ambiguous"] and len(ambiguous["contacts"]) == 2
    assert [i["id"] for i in ambiguous["items"]] == [note["id"]]
    assert "contact" not in ambiguous["items"][0]
    who = c.read(query="刘佳是谁？")
    assert who["ambiguous"] and not who["items"]
    budget = c.read(query=title, budget=256)
    assert budget["ambiguous"] and "同名" in budget["hint"] and len(canonical(budget).encode()) <= 256
    c.write("另一项", "红杉田野观察。", matter="植物园")
    hidden = c.read(query=title, matter="植物园")
    assert note["id"] not in str(hidden) and not hidden.get("ambiguous")
    c.send("remember", title="私人记录", content="林州的口味是牛肉面加香菜。", area="session", chat="b")
    request = "请查林舟和林洲、林州的口味"
    checked = c.read(query=request, cross=False)
    assert checked["scope"] == "current" and checked["lookup"]["queries"] == 1
    assert "林州" in checked["lookup"]["missing"] and "加香菜" not in str(checked)
    assert not c.read(query=request, limit=1).get("lookup")
    print("I3.16 literal retained, no unsupported profile, ambiguity at 256 bytes, one scoped supplement")


def other_turn(c):
    """功能名：确认独立的联想轮次。适用条件：两次查询相同原件之间。
    子功能：让宿主实际收到另一条提示，排除相邻轮去重带来的假阴性。不适用条件：不重置宿主去重表。
    """
    assert "美术" in str(remind(c, "给乔希准备一份生日礼物。"))


def portions(c):
    """功能名：分开同份原件内的不同偏好。适用条件：顺序不同的姓名、短名、共同行动和匿名参与者。
    子功能：核对手动检索的分句及自动事件实际附加文字。不适用条件：不将另一人的经历归给主角。
    """
    c.write("独立场合", "我的同事乔希喜欢美术。")
    c.write("两个人", "周扬是我的同事，陈晨是我的同学。周扬喜欢大海，陈晨喜欢网球。")
    for pair in ("周扬和陈晨", "陈晨和周扬"):
        cue = "给" + pair + "准备生日礼物。"
        result = c.one(query=cue)
        expected = {"周扬": "周扬喜欢大海", "陈晨": "陈晨喜欢网球"}
        assert {r["people"][0]["name"]: r["excerpt"] for r in result["contact_fragments"]
                if len(r["people"]) == 1} == expected, result
        actual = remind(c, cue)
        assert {r["title"].split(" · ")[0]: r["content"] for r in actual} == expected, actual
        other_turn(c)
    c.write("共同偏好", "请记住潘芸和黄海。潘芸和黄海都喜欢油画。")
    together = c.one(query="给潘芸和黄海准备生日礼物。")["contact"]
    assert {r["name"] for r in together["people"]} == {"潘芸", "黄海"} and "油画" in together["excerpt"]
    c.write("同事喜好", "请记住Ann。Ann喜欢登山。")
    c.write("朋友来信", "我的同学张伟喜欢露营。")
    for short, long, preference in (("Ann", "Anna", "登山"), ("张伟", "张伟明", "露营")):
        assert preference in str(remind(c, f"给{short}买生日礼物。"))
        cue = f"给{long}买生日礼物。"
        assert not c.read(query=cue)["items"] and not remind(c, cue)
    for name, friend in (("何平", "同行者"), ("刘佳", "Cici"), ("林舟", "孙强")):
        c.write(name + "就餐", f"我的同学{name}和{friend}一起吃饭，{friend}喜欢摄影。")
        cue = f"给{name}买一份生日礼物。"
        assert all(r.get("reference_only") and "contact" not in r for r in c.read(query=cue)["items"])
        assert not remind(c, cue)
    c.write("一件事", "请记住陈红和陈云。陈红和陈云一起吃饭时陈云说喜欢摄影。")
    assert all(r.get("reference_only") and "contact" not in r for r in c.read(query="给陈红准备礼物。")["items"])
    assert not remind(c, "给陈红准备礼物。")
    assert "摄影" in str(remind(c, "给陈云准备礼物。"))
    print("I3.17 per-person excerpts in both orders, shared preference, full boundaries and unnamed companion")


def mixed(c):
    """功能名：分开核对普通提醒和人物片段。适用条件：同名、同题、过期、结案和独立约定。
    子功能：每条单独符合条件才输出，检查已完成和取消的计划保留历史。不适用条件：不扩大本次询问范围。
    """
    c.write("独立场合", "我的同事乔希喜欢美术。")
    meeting = c.write("读书会雨天约定", "读书会明天碰上下雨，所有人在一楼大厅集合。", area="common")
    query = "明天读书会碰上下雨，大家在哪里集合？"
    c.write("同行记录", "我的同事吴倩喜欢画画，周末约好和吴倩见面。")
    c.write("同行记录", "我的老同学韩峰喜欢摄影。")
    for cue in (query, query + "顺便给吴倩准备生日礼物。", "周末和吴倩见面，" + query):
        reply = remind(c, cue)
        assert [r["id"] for r in reply] == [meeting["id"]] and "画画" not in str(reply), reply
        other_turn(c)
    assert not remind(c, "给吴倩买生日礼物。")
    c.write("其他人", "吴倩是我的朋友。")
    assert [r["id"] for r in remind(c, query + "给吴倩买生日礼物。")] == [meeting["id"]]
    assert not remind(c, "给吴倩买生日礼物。")
    for state, name in (("cancelled", "罗明"), ("done", "李欣"), ("expired", "于佳")):
        plan = state != "expired"
        row = c.write("筹备" + state, f"我的同事{name}喜欢露营。", part="plan" if plan else "diary")
        cue = f"给{name}准备礼物。"
        assert "露营" in str(remind(c, cue))
        other_turn(c)
        if plan:
            extra = dict(evidence=[c.note("活动核实")]) if state == "done" else {}
            c.advance(row["id"], state=state, **extra)
            original = c.one(query=cue)
            assert original["state"] == state and "露营" in original["contact"]["excerpt"]
        else:
            c.revise("expire", row["id"])
            assert not c.read(query=cue)["items"]
        assert not remind(c, cue)
    print("I3.18 independent meeting, no ambiguous or expired suggestions, closed plan retained for explicit history")
