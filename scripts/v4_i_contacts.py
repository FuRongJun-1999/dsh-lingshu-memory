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


def names(c):
    """功能名：按身份和原话分开整理。适用条件：合成人格中的重名、误归属与人工纠正。
    子功能：覆盖姓名相同、亲属补名、称呼冲突、独立依据和待核对线索。不适用条件：不按姓名自动认可关系。
    """
    source = c.write("两位同名者", "我的大学同学张伟喜欢摄影，我的同事张伟在北京工作。")["id"]
    empty = c.read(kind="people")
    assert not empty["items"] and len(empty["clues"]) == 2, empty
    assert {v["caption"] for v in empty["clues"]} == {"大学同学", "同事"}
    assert all(not v["assignable"] for v in empty["clues"])
    c.write("校园", "张伟是我的大学同学。")
    c.write("单位", "张伟是我的同事。")
    a = details(c, "张伟", "大学同学")
    b = details(c, "张伟", "同事")
    assert a["id"] != b["id"] and source in str(a) and source in str(b)
    assert "摄影" in str(a["entries"]) and "北京" not in str(a["entries"]), a["entries"]
    assert "北京" in str(b["entries"]) and "摄影" not in str(b["entries"]), b["entries"]
    assert not remind(c, "给张伟买生日礼物。")
    for caption in ("大学同学", "同事"):
        c.send("remember", part="person", name="周伟", caption=caption)
    c.write("同名原件", "我的同事周伟在北京工作，我的大学同学周伟喜欢摄影。")
    for caption, actual, absent in (("同事", "北京", "摄影"), ("大学同学", "摄影", "北京")):
        data = details(c, "周伟", caption)
        assert actual in str(data["entries"]) and absent not in str(data["entries"]), data["entries"]
    old = c.write("家人", "我妈妈今天去医院复查。")
    parent = details(c, "妈妈")["id"]
    c.write("同事", "我的同事刘佳住在苏州。")
    colleague = details(c, "刘佳")
    c.write("称呼", "我妈妈叫刘佳。")
    assert details(c, "刘佳", "同事")["id"] == colleague["id"]
    assert "妈妈" not in str(details(c, "刘佳", "同事")["aliases"])
    mother = c.one(kind="people", query="妈妈")
    assert mother["id"] == parent and mother["name"] == "刘佳"
    assert old["id"] in str(c.one(kind="people", target=parent))
    c.write("小伟", "我的同事小伟在杭州工作。")
    former = details(c, "小伟")
    c.write("重名提醒", "我的大学同学吴伟，别名小伟。")
    assert details(c, "小伟")["id"] == former["id"] and details(c, "小伟")["count"] == 1
    assert "小伟" not in details(c, "吴伟")["aliases"]
    first = c.write("人物", "我的大学同学陈禾喜欢摄影。小禾昨天来了。")
    c.write("别名", "同学陈禾，别名小禾。")
    card = details(c, "陈禾")
    basis = [v["id"] for v in card["cards"][0]["basis"]]
    assert "小禾" in card["aliases"] and card["count"] == len(basis) == len(set(basis)) == 2
    corrected = c.send("update_memory", target=first["id"], title="纠正", content="我的大学同学陈禾喜欢油画。小禾昨天来了。")
    assert corrected["status"] == "saved"
    card = details(c, "陈禾")
    basis = [v["id"] for v in card["cards"][0]["basis"]]
    assert first["id"] not in basis and corrected["id"] in basis
    assert len(set(basis)) == len(basis) == card["count"] == 2
    assert "摄影" not in str(card["entries"]) and "油画" in str(card["entries"])
    c.write("承诺", "我承诺给李四，张晨在场。")
    c.write("重要", "这是一次重要记录。王云昨天到北京。吴洁昨天去广州。")
    c.write("旁白", "他说：记住秦阳是联系人。")
    c.write("请勿", "不要给顾林建卡。", participants=[dict(name="顾林")])
    c.write("高校", "导师今天说大学的事。")
    c.write("研究所", "导师在研究所工作。")
    c.write("第一次", "林凯昨天来了。")
    c.write("同名", "林凯又迟到了。")
    c.write("下周", "我猜赵明是我的同事。")
    saved = {p["name"] for p in people(c)}
    assert "李四" in saved and not saved & {"张晨", "王云", "吴洁", "秦阳", "顾林", "导师", "林凯", "赵明"}, saved
    c.write("早期", "昨天和林舟吃饭。")
    c.write("第二次", "上次那位林舟今天去开会。")
    assert details(c, "林舟")["count"] == 2
    r = c.write("新线索", "张伟昨天来过青岛。")
    args = dict(target=a["id"], operation="assign_contact", reason="已核实是同学", basis=[r["id"]], name="张伟")
    pre = c.send("update_memory", **args)
    assert pre["status"] == "preview"
    assert c.send("update_memory", review=pre["review"], **args)["status"] == "saved"
    assert "青岛" in str(c.one(kind="people", target=a["id"])["entries"])
    assert "青岛" not in str(c.one(kind="people", target=b["id"])["entries"])
    print("I3.6–9 two identities, original names preserved, no bystander promotion, independent evidence")
    return a["id"], b["id"], source, r["id"], parent


def history(owner, data):
    """功能名：旧词位重建和暂停。适用条件：已经关闭前一宿主的合成资料。
    子功能：模拟旧识别器仅识别一个张伟及一项损坏记录，中断后继续。不适用条件：不改动记忆正文或持久化测试批准。
    """
    from unittest.mock import patch
    from lingshu.adapters.instance import catalog
    from lingshu.adapters import portrait_index as cache
    from lingshu.kernel.ledger import digest

    _, _, source, assigned, _ = data
    store = owner.store
    cache.stop(owner)
    head = store.read().head
    record = cache.scoped(owner)[source]
    wrong = [[6, 8]]
    with patch.object(cache, "VERSION", "112.4"):
        stale = json.dumps([digest([cache.signature(record), wrong]), wrong])
        assert cache.decode(record, stale, owner._contact_names)
    with catalog(store, write=True) as db:
        db.executemany("UPDATE contact_ranges SET ranges=? WHERE edition=?", [(stale, source), ("broken", assigned)])
    assert cache.batch(owner, "青岛", limit=1) == 1
    paused, enabled, rev = owner.settings()
    assert not paused
    owner.configure(True, enabled, rev)
    assert cache.batch(owner) == 0 and cache.read_cache(store)[source] == stale
    owner.configure(False, enabled, rev + 1)
    owner._contact_worker.join(8)
    rebuilt = cache.decode(record, cache.read_cache(store)[source], owner._contact_names)
    assert [m.name for m in rebuilt] == ["张伟", "张伟"] and head == store.read().head
    assert cache.batch(owner) == 0


def history_after(send, data):
    """功能名：重启后核对归属。适用条件：同一测试人格且开了另一套宿主。
    子功能：检查有效编号、手动核对、原件和歧义保护。不适用条件：不继承已过期的会话权限。
    """
    from types import SimpleNamespace

    student, work, source, assigned, parent = data
    c = SimpleNamespace(read=lambda **params: send("recall", **params))
    assert send("memory_status")["mode"] == "full"
    assert c.read(kind="people", query="妈妈")["items"][0]["id"] == parent
    for key, included, excluded in ((student, "摄影", "北京"), (work, "北京", "摄影")):
        entries = c.read(kind="people", target=key)["items"][0]["entries"]
        assert source in str(entries) and included in str(entries) and excluded not in str(entries)
        assert (assigned in str(entries)) == (key == student)
    assert not remind(c, "给张伟买生日礼物。")
    print("I3.10 reopened, rebuilt stable IDs and preserved human correction")
