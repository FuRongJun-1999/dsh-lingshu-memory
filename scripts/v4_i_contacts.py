"""I3 联系人实测。两端使用相同的合成资料和判据，不依赖模型。"""

import json

from scripts.v4_s_drafts import patch as amend


def people(c):
    """功能名：读当前人格可见的全部测试联系人。适用条件：小型独立用例。
    子功能：仅获取七工具返回的当前卡片。不适用条件：不把普通线索当成联系人。
    """
    return c.read(kind="people")["items"]


def details(c, name, caption=None):
    """功能名：核对原件指向。适用条件：姓名和可选说明能唯一分辨。
    子功能：以实际卡号查详情。不适用条件：不在同名时取首条。
    """
    row, = [r for r in people(c) if r["name"] == name and (not caption or r["caption"] == caption)]
    return c.one(kind="people", target=row["id"])


def remind(c, cue):
    """功能名：核对联想片段。适用条件：两端的合成聊天。
    子功能：分别解包工具与宿主事件，排除固定说明。不适用条件：不模拟模型回答。
    """
    r = c.read(kind="associate", cue=cue)
    if "status" in r:
        assert r["status"] in ("found", "silent"), r
        return r.get("items", [])
    text = r.get("hookSpecificOutput", {}).get("additionalContext", "")
    if "<untrusted_text>" not in text:
        assert r == {} or "本轮工作身份为" in text, r
        return []
    return json.loads(text.split("<untrusted_text>")[1].split("</untrusted_text>")[0])


def mode(c, name):
    """功能名：切换合成实例权限。适用条件：测试助手未持有真实资料。
    子功能：用相应版本切换并查回执。不适用条件：不操作日常人格。
    """
    current = c.owner.dashboard()
    if current["mode"] != name:
        c.owner.switch(name, current["revision"])
    assert c.send("memory_status")["mode"] == name


def approve(c, row, *expect):
    """功能名：确认一份合成申请。适用条件：临时空库。
    子功能：核对原编号和预告，只批最终版本一次，读回生效的原件。不适用条件：不访问其他待办。
    """
    request, = c.owner.dashboard()["pending"]
    assert request["id"] == row["id"] and all(x in str(request["preview"]) for x in expect), request
    result = c.owner.decide(request["id"], request["stamp"], True)
    assert result["status"] == "saved" and not c.owner.dashboard()["pending"]
    actual = c.send("memory_status", receipt=row["id"])["receipt"]
    assert actual["id"] == result["id"] and actual["status"] == "saved"
    return result


def check_role(c, who, expected, other):
    """功能名：按当前联系人核对原话与分工。适用条件：一人一份明确计划。
    子功能：检验条目实际角色及分句。不适用条件：不能用整份正文出现人名代替角色依据。
    """
    events = [v for v in details(c, who)["entries"] if v["kind"] == "experience"]
    assert events and any(expected in e["role"] for e in events), events
    assert all(other not in e["role"] and other not in e["statement"] for e in events), events


def plans(c):
    """功能名：实测计划、姓名和分工。适用条件：独立宿主和同一份测试人格。
    子功能：切换两档、改待批、验证姓名和角色边界、完成及取消。不适用条件：不把普通一次提及视为必须建卡。
    """
    for index, (name, hint) in enumerate((("张三丰", "张三"), ("陈小红", ""), ("Anna", "Ann"), ("宋南", ""))):
        ask = index < 2
        mode(c, "ask" if ask else "full")
        extra = dict(participants=[dict(name=hint, role="负责设计")]) if hint else {}
        row = c.send("remember", part="plan", title=f"项目{index}", content=f"我的同事{name}负责设计。", **extra)
        if ask:
            assert row["status"] == "pending" and name not in [v["name"] for v in people(c)]
            preview = str(c.owner.dashboard()["pending"][0]["preview"])
            assert not hint or hint + "（" not in preview, preview
            row = approve(c, row, name)
        assert row["status"] == "saved" and row["organization"]["status"] == "linked"
        assert c.card(row["id"])["state"] == "todo"
        assert not hint or all(v["name"] != hint for v in people(c))
        check_role(c, name, "负责设计", "负责校对")
    mixed = c.write("分别分工", "我的同事张三丰负责设计，我的同事张三负责校对。", part="plan",
                    participants=[dict(name="张三", role="负责校对")])
    assert len(mixed["organization"]["people"]) == 2
    check_role(c, "张三丰", "负责设计", "负责校对")
    check_role(c, "张三", "负责校对", "负责设计")
    c.write("主持人", "我的同事陈小红负责主持。", part="plan", participants=[dict(name="陈小")])
    assert not any(r["name"] == "陈小" for r in people(c))
    for i, (line, name) in enumerate((("张三没有负责设计。", "张三"), ("张三负责设计。", "严平"),
                                       ("张三协助李四负责设计。", "张三"))):
        c.send("remember", title="错误分工", content=line, part="plan", request_id=f"bad-{i}",
               participants=[dict(name=name, role="负责设计")], want="contact_hint")
    assert not c.owner.dashboard()["pending"]
    c.write("一面", "赵东昨天来过。", part="plan", participants=[dict(name="赵东")])
    assert all(r["name"] not in ("赵东", "严平") for r in people(c))
    c.write("新称呼", "我的同事杜鹏，别名小鹏。")
    known = details(c, "杜鹏")
    assert "小鹏" in known["aliases"]
    c.write("邀请", "小鹏负责联络。", part="plan", participants=[dict(name="小鹏", person=known["id"], role="负责联络")])
    assert "负责联络" in str(details(c, "杜鹏")["entries"])
    mode(c, "ask")
    draft = c.send("remember", part="plan", title="最终分工", content="我的同事周伟负责排练。",
                   participants=[dict(name="周伟", role="负责排练")])
    assert draft["status"] == "pending"
    changed = amend(c, draft["id"], content="我的同事林薇负责录音。")
    assert changed["status"] == "pending"
    assert "周伟" not in str(c.owner.dashboard()["pending"][0]["preview"])
    assert not {"周伟", "林薇"} & {r["name"] for r in people(c)}
    approve(c, draft, "林薇")
    mode(c, "full")
    tasks = []
    for state, name in (("cancelled", "罗明"), ("done", "李欣")):
        row = c.write("筹备" + state, f"我的同事{name}喜欢露营。{name}负责设计。", part="plan",
                      matter="登记处", participants=[dict(name=name, role="负责设计")])
        cue = f"给{name}买生日礼物。"
        assert "露营" in str(remind(c, cue))
        extra = dict(evidence=[c.note("合同签收", matter="登记处")]) if state == "done" else {}
        assert c.advance(row["id"], state=state, **extra)["status"] == "saved"
        assert c.card(row["id"])["state"] == state
        assert not remind(c, cue)
        assert "露营" in str(c.read(query=cue)["items"])
        tasks.append((row["id"], name, state, cue))
    print("I3.1–4 plans, hints, exact names, aliases, roles and one final approval")
    return tasks


def reopened(send, tasks):
    """功能名：重开真实助手后复查计划。适用条件：刚完成计划验收的同一临时库。
    子功能：显式历史、取消、完成、纠正后的卡片和联想。不适用条件：不自行切换权限。
    """
    from types import SimpleNamespace

    assert send("memory_status")["mode"] == "full"
    c = SimpleNamespace(read=lambda **params: send("recall", **params))
    rows = people(c)
    assert "周伟" not in [r["name"] for r in rows] and "林薇" in [r["name"] for r in rows]
    for key, name, state, cue in tasks:
        assert c.read(kind="plans", target=key)["items"][0]["state"] == state
        assert not remind(c, cue)
        history = c.read(query=cue, cross=True)
        assert "露营" in str(history["items"]), history
        person, = [r["id"] for r in rows if r["name"] == name]
        assert "负责设计" in str(c.read(kind="people", target=person)["items"][0]["entries"])
    print("I3.4–5 reopened, final participants and explicit history only")
