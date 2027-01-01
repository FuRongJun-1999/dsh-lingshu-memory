"""I3 核对日期、说话人、经历状态和关系变动。只用各自的临时实例。"""

from scripts.v4_i_contacts import details


def events(c):
    """功能名：从两端写入并读回经历。适用条件：合成的原话和独立实例。
    子功能：观察时间、证据、进展、分工、共同经历。不适用条件：不推测日历中没有发生的事实。
    """

    def record(name, text, *others):
        """功能名：选出本次原件对应的记录。适用条件：姓名不与其他样本重复。
        子功能：核对同一原件产生的条目。不适用条件：不读取既有资料。
        """
        who = "和".join((name, *others))
        source = c.write("记录" + name, "请记住" + who + "。" + text)
        return [e for e in details(c, name)["entries"] if e["edition"] == source["id"]
                and not e["statement"].startswith("请记住")]

    def single(name, text, kind="experience"):
        """功能名：限定单事件。适用条件：唯一的时段或个人资料。
        子功能：排除建档语句并验证数量。不适用条件：不用首条代替全部。
        """
        items = [r for r in record(name, text) if r["kind"] == kind]
        assert len(items) == 1, (name, items)
        return items[0]

    day = single("张三", "最近张三在 2026-01-01 完成交付。")
    assert day["when"] == day["time_label"] == "2026-01-01"
    c.send("remember", title="日期", content="陈欢今天复诊。", source_date="2026-13-01", want="source_date")
    assert not single("刘佳", "刘佳在2026-13-09完成交付。")["when"]
    first = record("王雷", "王雷参加会议，杜鹏在2026-03-21完成报告。", "杜鹏")
    assert first and not any(e["when"] or "报告" in e["statement"] for e in first), first
    assert any("报告" in e["statement"] and e["when"] == "2026-03-21" for e in details(c, "杜鹏")["entries"])
    for person, sentence, expected, uncertain in (
        ("周扬", "据说，周扬喜欢茶。", "third_party", False),
        ("贺明", "贺明说，他喜欢茶。", "self_report", False),
        ("陈海", "可能陈海自述喜欢茶。", "self_report", True),
        ("刘晴", "刘晴喜欢茶。", "observed", False),
    ):
        row = single(person, sentence, "person_info")
        assert row["origin"] == expected and "茶" in row["statement"], row
        assert ("存疑" in (row["check"] or "")) == uncertain, row
        if expected == "third_party":
            assert row["check"]
    pair = record("何花", "据说，何花喜欢咖啡，王松喜欢绘画。", "王松")
    assert any(r["origin"] == "third_party" and "咖啡" in r["statement"] for r in pair)
    art, = [e for e in details(c, "王松")["entries"] if e["kind"] == "person_info"]
    assert art["origin"] == "observed" and "绘画" in art["statement"]
    print("I3.11–12 exact date, unrelated date, invalid month, reported, self, uncertain, observed and speaker change")

    meeting = single("李芳", "李芳的会议未取消。")
    assert meeting["state"] != "已取消" and not meeting["commitment"]
    assert single("高杰", "高杰的计划已完成。")["state"] == "已完成"
    late = single("顾城", "顾城延期后已完成。")
    assert late["state"] == "已完成" and late["stages"] == ["已延期", "已完成"]
    assert single("孙青", "孙青未完成设计。")["state"] == "未完成"
    assert single("陈禾", "陈禾没有负责设计。")["role"] == "原文提及"
    mixed = single("秦飞", "秦飞没有负责设计，但秦飞答应验收。")
    assert mixed["role"] == "答应验收" and mixed["commitment"], mixed
    switched = single("许青", "许青参加会议。王五完成了报告。")
    assert "报告" not in switched["statement"] and switched["state"] != "已完成"
    for left, right, action, joint in (("陈冬", "余光", "疑似共同参加展会", False),
                                       ("张伟", "李四", "未共同参加会议", False),
                                       ("周雄", "黄鹂", "共同参加书展", True)):
        entries = record(left, left + "和" + right + action + "。", right)
        assert any(r.get("joint") for r in entries) == joint, entries
        if not joint:
            assert not any(r.get("commitment") or r["kind"] == "relation" for r in entries)
    print("I3.13 negation, final progress, switch of subject and shared event checked")


def ties(c):
    """功能名：逐项核实人物关系及结束。适用条件：同一对人物可以有多种关系和不同事项。
    子功能：确定关系、间接称谓、单向看法、否定、独立合作、未匹配与历史。不适用条件：不据路径或同场建立关系。
    """
    def links(name):
        """功能名：取一人的有效与已结束关系。适用条件：合成个案。
        子功能：检验所有关联而非第一条。不适用条件：不猜测单向关系的反向含义。
        """
        return [e for e in details(c, name)["entries"] if e["kind"] == "relation"]

    for x, y, statement, expected in (
        ("张三", "李四", "是李四的朋友的哥哥", None), ("韩峰", "王兴", "是王兴的朋友", "朋友"),
        ("陈明", "刘军", "和刘军不是朋友", None), ("钱平", "郑亮", "认为郑亮是好朋友", None),
        ("林平", "张浩", "和张浩没有共同完成展览", None),
    ):
        c.write("关系" + x, f"请记住{x}和{y}。{x}{statement}。")
        got = links(x)
        assert [v["label"] for v in got] == ([expected] if expected else []), got
    print("I3.14 only a direct, affirmative relation is recorded")

    c.write("同事关系", "请记住周扬和陈晨。周扬和陈晨是同事。")
    for text in ("周扬和陈晨是朋友。", "据说，刚才说的周扬和陈晨是朋友。", "同学说刚才说的周扬和陈晨是朋友。"):
        source = c.write("待核对", text)["id"]
        current = [(x["label"], bool(x["ended"])) for x in links("周扬")]
        assert current == [("同事", False)], (text, current)
        assert any(v["id"] == source and v["content"] == text for v in c.read(query=text)["items"])
    c.write("朋友关系", "刚才说的周扬和陈晨是朋友。")
    end_ref = c.write("换工作", "刚才说的周扬和陈晨不再是同事。")["id"]
    for name in ("周扬", "陈晨"):
        tied = links(name)
        current = sorted((x["label"], bool(x["ended"])) for x in tied)
        assert current == [("同事", True), ("朋友", False)], (name, current)
        assert [x["end_source"] for x in tied if x["ended"]] == [end_ref]
    print("I3.15 explicit reference after names-only and attributed claims, both sides checked")

    def change(statement, matter="校园"):
        """功能名：登记另一条有归属的原话。适用条件：唯一的原有两人和事项名称。
        子功能：保留独立依据和有效阶段。不适用条件：不把测试用户当作关系当事人。
        """
        row = c.write(statement, "之前的赵红和上次的沈青" + statement + "。", matter=matter)
        return row["id"]

    c.write("同事", "请记住赵红和沈青。赵红和沈青是同事。", matter="校园")
    change("是朋友")
    school = change("共同完成展览")
    club = change("共同完成展览", "读书会")
    assert len(links("赵红")) == 4, links("赵红")
    end = change("不再是同事")
    rows = links("赵红")
    assert len(rows) == 4 and [r["label"] for r in rows if r["ended"]] == ["同事"], rows
    assert [r["end_source"] for r in rows if r["ended"]] == [end]
    stop = change("结束合作伙伴关系")
    rows = links("赵红")
    assert len(rows) == 4
    for row in rows:
        assert bool(row["ended"]) == (row["label"] == "同事" or row["edition"] == school), row
        if row["edition"] == school:
            assert row["end_source"] == stop
    change("结束了合作", "另一项目")
    assert links("赵红") == rows
    assert any(v["edition"] == club and not v["ended"] for v in rows)
    assert any(v["edition"] == school and v["kind"] == "experience" for v in details(c, "赵红")["entries"])
    print("I3.15 colleague ended, friend active, partner ends only one project, unmatched end creates no relation")
