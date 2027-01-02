"""1.1.4 逐阶段回归。真实 MCP 客户端，固定协议，不进行模型推理。"""

from argparse import ArgumentParser
from contextlib import ExitStack, contextmanager
from pathlib import Path
import os
from tempfile import TemporaryDirectory

from playwright.sync_api import expect

from lingshu.persona import Persona
from lingshu.adapters.instance import open_instance
from scripts.v4_feedback import tools
from scripts.v4_s_views import screen


def t1(owner, send):
    """功能名：核对联系人统一入口。适用条件：空白实例。子功能：比较五张卡及私有原件。不适用条件：不读取日常资料。"""
    people = []
    for name in ["沈青", "周扬", "李明", "王华", "林风"]:
        result = send("remember", part="person", name=name, caption="布展人员")
        assert result["status"] == "saved", result
        people.append(result["person_id"])
    listed = send("recall", kind="people")["items"]
    assert {r["id"] for r in listed} == set(people)
    for row in listed:
        suffix = row["id"][-6:]
        assert row["code"] == (
            suffix if sum(key.endswith(suffix) for key in people) == 1 else row["id"]
        )
    with screen(owner) as page:
        expect(page.locator("#rail [data-id=people]")).to_have_count(0)
        cell = page.locator("#rail [data-id=contacts]")
        expect(cell.locator("span")).to_have_text("5")
        cell.click()
        expect(page.locator("[data-pc-list] [data-pc-person]")).to_have_count(5)
        page.get_by_role("button", name="原始记录", exact=True).click()
        expect(page.locator("#main")).to_contain_text("0 条记录")
        page.get_by_role("button", name="联系人名录", exact=True).click()
        expect(page.locator("[data-pc-list] [data-pc-person]")).to_have_count(5)
    src = send("remember", title="古籍印刷", content="线装旧书的补页", matter="古籍")
    row = send(
        "remember",
        part="person_info",
        person=people[0],
        topic="职业",
        origin="user",
        basis=[src["id"]],
    )
    assert row["status"] == "saved", row
    detail = send("recall", kind="people", target=people[0])["items"][0]
    assert detail["entries"][0]["sources"][0]["id"] == src["id"]
    private = send("remember", title="私有练习", content="临时绘本", area="session")[
        "id"
    ]
    assert (
        send(
            "remember",
            part="person_info",
            person=people[0],
            topic="私有练习",
            origin="user",
            basis=[private],
        )["status"]
        == "rejected"
    )
    assert "私有练习" not in str(
        send("recall", kind="people", target=people[0], chat="b", cross=True)
    )
    print(
        "PASS T1 one entry; 5 cards 0 notes; exact IDs & source; private basis rejected"
    )


def t2(owner, send):
    """功能名：区分姓名和人物。适用条件：只保存普通原话。子功能：检查阈值、明确指向、同名和私有反例。不适用条件：不测模型。"""

    def add(body, **params):
        """功能名：记录合成原话。适用条件：测试已启用写入。子功能：检查保存状态。不适用条件：不代批。"""
        r = send("remember", title="来访", content=body, **params)
        assert r["status"] == "saved", r
        return r["id"]

    def who(q="", **extra):
        """功能名：按当前聊天查人。适用条件：已有实例。子功能：检查查询结构。不适用条件：不视作正式证据。"""
        r = send("recall", kind="people", query=q, **extra)
        assert "items" in r, r
        return r["items"]

    add("昨天和林舟吃饭。")
    assert not who("林舟")
    add("昨天和林舟吃饭。")
    assert not who("林舟")
    add("上次那位林舟今天去开会。")
    assert len(who("林舟")) == 1
    assert not send("recall", kind="people", query="林舟").get("clues")
    add("张伟是我的大学同学，他喜欢摄影。")
    (a,) = who("张伟")
    add("老张就是我的大学同学张伟。")
    assert who("老张")[0]["id"] == a["id"]
    add("我的同事张伟在北京工作。")
    assert len(who("张伟")) == 2
    add("张伟在深圳工作。")
    two = who("张伟")
    assert [s["count"] for s in two] == [2, 1], two
    add("我妈妈今天去医院复查，她恢复得不错。")
    add("王医生答应周五复诊。")
    add("请记住小雨，她喜欢打球。")
    for term in ("妈妈", "王医生", "小雨"):
        assert len(who(term)) == 1
    add("陈明和赵红谈了合作，他明天要去北京。")
    add("举例，李明和赵红是朋友。")
    add("我认为李明和赵红可能是朋友。")
    assert not who("赵红")
    add("我的好朋友沈青在杭州工作。", area="session")
    assert who("沈青")
    assert not who("沈青", chat="b", cross=True)
    assert not any("沈青" in str(x) for x in who(chat="b", cross=True))
    add("之前的老张再次担任工程师。")
    assert who("老张")[0]["count"] == 3
    add("我妈说王老师给小雨介绍了一份工作。")
    assert any(
        x["name"] == "王老师"
        for x in send("recall", kind="people", query="王老师")["clues"]
    )
    assert any("他" in x["name"] for x in send("recall", kind="people")["clues"])
    add("公司采购负责人答应周五送来样品。")
    (boss,) = who("公司采购负责人")
    add("公司采购负责人就是王敏。")
    assert who("王敏")[0]["id"] == boss["id"]
    assert who("公司采购负责人")[0]["id"] == boss["id"]
    add("招聘部门经理，所有项目负责人都要参加。")
    assert not who("部门经理") and not who("项目负责人")
    add("我的导师答应看论文。")
    assert len(who("导师")) == 1
    add("请记住丁宁。丁宁正在上海开会。何平是我的同事，住在北京。", matter="上海例会")
    graph = owner.local("directory", dict(kind="portrait_map"))
    ids = {r["name"]: r["id"] for r in graph["nodes"]}
    assert not any(
        {ids["丁宁"], ids["何平"]} <= set(r["people"]) for r in graph["events"]
    )
    add("我的大学同学苏琳负责美术。", matter="甲展")
    add("我的大学同学苏琳喜欢花卉。", matter="乙展")
    (common,) = who("苏琳")
    assert common["count"] == 2
    for matter, omit in (("甲展", "花卉"), ("乙展", "美术")):
        (match,) = who("苏琳", matter=matter)
        assert match["id"] == common["id"] and match["count"] == 1
        data = send("recall", kind="people", matter=matter, target=match["id"])
        assert len(data["items"]) == 1 and omit not in str(data)
        assert data["organizing"]["total"] == 1, data
    add("请记住合同，周一和老板谈。")
    assert not who("合同")
    add("我和刘洋是大学同学。")
    (liu,) = who("刘洋")
    add("我妈妈叫刘佳。")
    (mother,) = who("刘佳")
    assert mother["id"] == who("妈妈")[0]["id"] and mother["count"] == 2
    add("这是示例。石头是我的大学同学。")
    add("我叫叶可，刘敏是我的好朋友。")
    assert not who("石头") and not who("叶可") and who("刘敏")
    add("我的同事韩梅和另一位也叫韩梅的人见面了。")
    clues = send("recall", kind="people", query="韩梅")
    assert not clues["items"] and not clues["clues"][0]["assignable"], clues
    links = owner.local("directory", dict(kind="portrait_map"))["links"]
    assert any(
        row["left"] == liu["id"]
        and row["right"] == "speaker.user"
        and row["label"] == "大学同学"
        and row["symmetric"]
        for row in links
    ), links
    assert any(
        row["left"] == mother["id"]
        and row["right"] == "speaker.user"
        and row["label"] == "妈妈"
        for row in links
    )
    print(
        "PASS T2 reciprocal speaker and family name, concrete surname, example heading, one source with two namesakes"
    )
    print(
        "PASS T2 roles without names, scope by matter, separate events, duplicate, explicit continuity, exact alias, 2 namesakes, private scope, ambiguous pronoun"
    )


def t3(owner, send):
    """功能名：核对经历、时间和关系。适用条件：合成多人事项。子功能：逐份取回核对分工、方向和结束状态。不适用条件：不评价模型。"""

    def add(body, title="展览"):
        """功能名：写入事件样本。适用条件：同一合成事项。子功能：核对成功。不适用条件：不模拟正式资料。"""
        out = send("remember", title=title, content=body, matter="星河")
        assert out["status"] == "saved", out
        return out["id"]

    def entries(name, kind):
        """功能名：取指定类型的条目。适用条件：样本唯一姓名。子功能：查回原件核对编号。不适用条件：不按同名写入。"""
        (card,) = send("recall", kind="people", query=name)["items"]
        (got,) = send("recall", kind="people", target=card["id"])["items"]
        return [r for r in got["entries"] if r["kind"] == kind]

    add("苏晴是我的好朋友，她毕业于南方大学，她喜欢摄影，她擅长素描。")
    topics = {i["topic"] for i in entries("苏晴", "person_info")}
    assert {"教育背景", "兴趣与习惯", "能力与特长"} <= topics, topics
    add("周扬是我的大学同学。2014年周扬在北京工作，2025年周扬调到上海工作。")
    moves = entries("周扬", "person_info")
    assert {r["place"] for r in moves} == {"上海", "北京"}, moves
    assert next(r for r in moves if r["place"] == "北京")["historical"]
    mid = add(
        "请记住张伟、李明和王华。2026年12月20日，张伟、李明和王华在上海讨论开发方案，张伟负责后端，李明负责前端，王华负责测试。"
    )
    codes = set()
    for name, role in zip(["张伟", "李明", "王华"], ["后端", "前端", "测试"]):
        one = next(r for r in entries(name, "experience") if r["when"] == "2026-12-20")
        assert (
            one["place"] == "上海"
            and one["role"] == "负责" + role
            and one["edition"] == mid
        ), one
        codes.add(one["event_id"])
    assert len(codes) == 1
    add("请记住陈海，他答应周五完成设计。", "布展计划")
    add("上次那位陈海把原定的设计延期到下周一。", "布展计划")
    add("上次那位陈海最终完成了设计。", "布展计划")
    event = entries("陈海", "experience")
    assert len({row["series"] for row in event}) == 1 and {
        row["state"] for row in event
    } == {"已约定", "已延期", "已完成"}, event
    add("灵枢认为上次那位陈海比较谨慎。")
    add("我认为上次那位陈海很可靠。")
    add("上次那位陈海说自己擅长设计。")
    assert {"self_report", "user", "inference"} <= {
        r["origin"] for r in entries("陈海", "person_info")
    }
    add("秦风是叶宁的爸爸。")
    (family,) = entries("叶宁", "relation")
    assert (
        family["label"] == "爸爸"
        and family["reverse"] == "子女"
        and not family["symmetric"]
    )
    add("许青是林岚的老师。")
    assert entries("林岚", "relation")[0]["reverse"] == "学生"
    add("请记住赵红和沈青，赵红和沈青共同完成展览。")
    add("之前的赵红和上次的沈青是朋友。")
    add("之前的赵红和上次的沈青结束了合作。")
    links = entries("赵红", "relation")
    assert {r["label"]: bool(r["ended"]) for r in links} == {
        "协作": True,
        "朋友": False,
    }, links
    add("请记住陈明和郑华，我认为陈明和郑华是好朋友。")
    assert not entries("陈明", "relation")
    add("十年前我的老师陈娟在成都工作。")
    back = entries("陈娟", "experience")[0]
    from datetime import datetime

    assert back["when"] == str(
        datetime.fromisoformat(back["at"]).astimezone().year - 10
    )
    assert back["time_label"] == "十年前"
    add("请记住魏安和林琴，魏安说林琴是自己的朋友。")
    (oneway,) = entries("魏安", "relation")
    assert oneway["left_label"] == "林琴" and oneway["right_label"] == "魏安"
    assert not oneway["symmetric"]
    source = add("张三是我的好友。李四是我的同学。张三和李四都喜欢喝茶。张三喜欢摄影且擅长书法。李四毕业于海湾大学。", "雅集")
    left, right = [entries(n, "person_info") for n in ("张三", "李四")]
    shared = next(r for r in right if "喝茶" in r["statement"])
    assert any(r["id"] == shared["id"] for r in left)
    topics = [r for r in left if "摄影" in r["statement"]]
    assert len({r["topic"] for r in topics}) == 2 and len({r["id"] for r in topics}) == 1
    for item in (shared, topics[-1]):
        for version in ({}, {"version": item["version"]}):
            refused = send("forget", operation="remove_person_info", target=item["id"], reason="核对归属", **version)
            assert refused.get("reason") == "ambiguous_target" and "没有改动" in refused["hint"], refused
    assert [entries(n, "person_info") for n in ("张三", "李四")] == [left, right]
    single = next(r for r in right if "海湾大学" in r["statement"])
    done = send("forget", operation="remove_person_info", target=single["id"], reason="只解除这条关联")
    assert done["status"] == "saved" and entries("李四", "person_info") == [shared]
    assert source in {r["edition"] for r in send("recall", kind="records")["items"]}
    print("PASS ambiguous person / topic refused, distinct association removed, source kept")
    check_source_matter(send, source)
    add("请记住徐静，她尚未完成验收。")
    assert entries("徐静", "experience")[0]["state"] != "已完成"
    print(
        "PASS T3 past decade, directional recognition, incomplete, named sources, 3 roles / event, 3 stages, 3 perspectives, dated places, parent, teacher, collaboration ended, subjective excluded"
    )


def check_source_matter(send, source):
    """功能名：核对联系人资料的事项。适用条件：同一助手的两人及共享原件。
    子功能：三类自动条目都拒绝另指定事项，保留独立资料正常归置。不适用条件：不改变依据或跨会话授权。
    """
    a, b = [send("recall", kind="people", query=n)["items"][0]["id"] for n in ("张三", "李四")]
    for fields in (
        dict(part="person_info", person=a, topic="分工", statement="负责装裱"),
        dict(part="experience", person=a, role="联络员", statement="负责对接场地"),
        dict(part="relation", left=a, right=b, label="搭档", symmetric=True),
    ):
        payload = dict(fields, origin="observed", basis=[source])
        refused = send("remember", **payload, matter="另一个事项")
        assert refused.get("reason") == "arguments" and "依据原件" in refused["hint"], refused
        done = send("remember", **payload)
        assert done["status"] == "saved", done
        entries = send("recall", kind="people", target=a)["items"][0]["entries"]
        (row,) = [r for r in entries if r["id"] == done["entry_id"]]
        assert "星河" in row["path"] and "另一个事项" not in row["path"]
    person = send("remember", part="person", name="沈青", caption="修复师")["person_id"]
    manual = send("remember", part="person_info", person=person, topic="包装", statement="已联络",
                  origin="observed", basis=[source], matter="专项说明")
    entries = send("recall", kind="people", target=person)["items"][0]["entries"]
    (row,) = [r for r in entries if r["id"] == manual["entry_id"]]
    assert "专项说明" in row["path"]
    print("PASS automatic contact sources retained, native entry supports explicit placement")


def t4(owner, send):
    """功能名：验收历史整理与来源失效。适用条件：独立会话。子功能：中断恢复、优先级、纠正、撤回。不适用条件：不操作日常库。"""
    from unittest.mock import patch
    from lingshu.adapters.instance import catalog
    from lingshu.adapters import portrait_index as cache
    from lingshu.adapters.personas import Directory
    from lingshu.adapters.persona_backups import request

    def write(text):
        """功能名：构造可回溯笔记。适用条件：合成库。子功能：返回稳定编号。不适用条件：不处理日常资料。"""
        r = send("remember", title="本周小记", content=text)
        assert r["status"] == "saved", r
        return r["id"]

    store = owner.store
    one = write("大学同学张伟答应交图。")
    overall = send("recall", kind="people")
    assert overall["organizing"] == dict(total=1, done=1, pending=0), overall
    two = write("我的大学同学张伟喜欢摄影。")
    three = write("林舟是我的邻居。")
    with catalog(store, write=True) as db:
        db.execute("DROP TABLE contact_ranges")
    prev = store.read().head
    with patch.object(cache, "encode", side_effect=OSError("simulated")):
        try:
            cache.batch(owner)
            raise AssertionError("missing error")
        except OSError:
            pass
    vault = request(Directory(store, Persona), store, dict(action="history"))
    assert len(vault["items"]) == 1 and store.read().head == prev
    assert cache.batch(owner, "交图", limit=1) == 2
    assert set(cache.read_cache(store)) == {one}
    reopened = Persona(open_instance(store.path.parent))
    assert cache.batch(reopened, limit=1) == 1
    assert set(cache.read_cache(store)) == {one, three}
    paused, enabled, rev = owner.settings()
    owner.configure(True, enabled, rev)
    assert cache.batch(reopened) == 0 and len(cache.read_cache(store)) == 2
    assert send("memory_status")["paused"]
    owner.configure(False, enabled, rev + 1)
    owner._contact_worker.join(5)
    assert not owner._contact_worker.is_alive() and len(cache.read_cache(store)) == 3
    with catalog(store, write=True) as db:
        db.execute("UPDATE contact_ranges SET ranges='broken' WHERE edition=?", (two,))
    rows = send("recall", kind="people", query="张伟")
    assert len(rows["items"]) == 1 and rows["organizing"]["pending"] == 1, rows
    r = send(
        "update_memory", target=two, title="纠正", content="大学同学张伟喜欢素描。"
    )
    assert r["status"] == "saved", r
    got = send("recall", kind="people", target=rows["items"][0]["id"])
    assert "摄影" not in str(got) and "素描" in str(got), got
    assert send("forget", target=one)["status"] == "saved"
    assert len(send("recall", kind="people", query="张伟")["items"]) == 1
    assert send("forget", target=r["id"])["status"] == "saved"
    assert not send("recall", kind="people", query="张伟")["items"]
    assert set(cache.read_cache(store)) == {three}
    assert cache.batch(owner) == cache.batch(owner) == 0
    from lingshu.adapters.host_chat import session

    with (
        patch.object(cache, "encode", side_effect=OSError("磁盘写入失败")),
        patch.object(cache, "start"),
    ):
        extra = owner.agent(
            "remember",
            dict(title="重试", content="朱明是我的大学同学。"),
            source=session({"lingshu/thread": "index.test"}),
        )
        assert extra["status"] == "saved" and extra["id"] not in cache.read_cache(store)
    during = write("我的朋友张琦在广州工作。")
    assert cache.batch(reopened, limit=1) == 0
    assert set(cache.read_cache(store)) == {extra["id"], three, during}
    assert len(send("recall", kind="people", query="朱明", cross=True)["items"]) == 1
    print(
        "PASS T4 recovery point, priority, 1/3 + 2/3 + paused + 3/3, corrupted index, correction, independent basis then withdrawal"
    )


def t5(owner, send):
    """功能名：审批与隔离验收。适用条件：合成材料。子功能：待批、改错、撤销、保护、跨会话和撤权。不适用条件：不代批日常申请。"""
    from scripts.v11_client import approve
    from scripts.v11_drafts import amend

    def people(**opts):
        """功能名：请求可见联系人。适用条件：隔离宿主。子功能：按编号或名字核对。不适用条件：不查询日常库。"""
        got = send("recall", kind="people", **opts)
        assert "items" in got, got
        return got["items"]

    def get(i):
        """功能名：取一人。适用条件：固定编号。子功能：验证唯一。不适用条件：不猜同名。"""
        (item,) = people(target=i)
        return item

    def adjust(op, target, **opts):
        """功能名：预览和提交。适用条件：假资料。子功能：复核影响与令牌。不适用条件：不绕过人类批准。"""
        data = dict(operation=op, target=target, reason="合成归属核对", **opts)
        preview = send("update_memory", **data)
        assert preview["status"] == "preview" and preview["impact"], preview
        result = send("update_memory", **data, review=preview["review"])
        assert result["status"] == "saved", result
        return result

    owner.switch("ask", 1)
    first = send("remember", title="大学", content="我的大学同学张伟喜欢摄影。")
    assert first["status"] == "pending" and not people()
    (row,) = owner.dashboard()["pending"]
    assert "张伟" in str(row["preview"]), row
    amended = amend(send, first, content="我的大学同学张伟喜欢素描。")
    assert not people() and len(owner.dashboard()["pending"]) == 1
    approved = approve(owner, amended)
    a = people(query="张伟")[0]["id"]
    assert "素描" in str(get(a)) and "摄影" not in str(get(a))
    reject = send("remember", title="错误", content="沈青是我的好友。")
    (row,) = owner.dashboard()["pending"]
    owner.decide(reject["id"], row["stamp"], False)
    assert not people(query="沈青")
    thought = send(
        "remember",
        part="person_info",
        origin="inference",
        person=a,
        topic="判断",
        statement="也许能做设计",
        basis=[approved["id"]],
    )
    assert thought["status"] == "pending" and "也许能做设计" not in str(get(a)), thought
    owner.switch("full", 2)
    assert "也许能做设计" not in str(get(a))
    approve(owner, thought)
    assert "也许能做设计" in str(get(a))
    correction = send(
        "update_memory",
        operation="edit_person",
        target=a,
        caption="大学同学，设计方向",
        correction=True,
        reason="更正备注",
    )
    assert correction["status"] == "saved", correction
    assert get(a)["caption"] == "大学同学，设计方向"
    b_ref = send("remember", title="工作", content="同事张伟在上海工作。")["id"]
    b = next(x["id"] for x in people(query="张伟") if x["id"] != a)
    claim = send(
        "remember",
        part="relation",
        left=a,
        right=b,
        label="朋友",
        basis=[b_ref],
        origin="inference",
    )
    assert claim["status"] == "rejected", claim
    clue = send("remember", title="来访", content="张伟来过北京。")["id"]
    assert all(clue not in str(get(k)) for k in (a, b))
    assigned = adjust("assign_contact", a, basis=[clue], name="张伟")
    assert clue in str(get(a)) and clue not in str(get(b))
    adjust("undo_people", assigned["change_id"])
    assert clue not in str(get(a)["entries"]) and clue not in str(
        get(a)["cards"][0]["basis"]
    )
    assert get(a)["changes"][-1]["reversed"]
    mid = send("remember", title="散记", content="大学同学张伟喜欢喝茶。")["id"]
    moved = adjust("split_person", a, into=b, items=[mid], basis=[mid])
    assert "喝茶" not in str(get(a)) and "喝茶" in str(get(b))
    adjust("undo_people", moved["change_id"])
    assert "喝茶" in str(get(a)) and "喝茶" not in str(get(b))
    merged = adjust("merge_people", a, into=b, basis=[b_ref])
    assert len(people(query="张伟")) == 1 and "喝茶" in str(get(b))
    last = send("remember", title="后续", content="同事张伟喜欢跑步。")["id"]
    assert send("forget", target=mid)["status"] == "saved"
    adjust("undo_people", merged["change_id"])
    assert (
        len(people(query="张伟")) == 2
        and last in str(get(b))
        and "喝茶" not in str(get(a))
    )
    assert "更正备注" in str(get(a)["cards"])
    from scripts.v4_s_protection import mark

    assert send("memory_status", receipt=thought["id"])["receipt"]["status"] == "saved"
    mark(owner, last, "immutable")
    assert (
        send("update_memory", target=last, title="跑步", content="同事张伟喜欢击剑。")[
            "status"
        ]
        == "rejected"
    )
    assert "跑步" in str(get(b)) and "击剑" not in str(get(b))
    mark(owner, last, "immutable", False)
    corrected = send(
        "update_memory", target=last, title="更正", content="同事张伟喜欢击剑。"
    )
    assert (
        corrected["status"] == "saved"
        and "跑步" not in str(get(b))
        and "击剑" in str(get(b))
    )
    known = send(
        "remember",
        part="relation",
        left=a,
        right=b,
        label="校友",
        basis=[b_ref],
        origin="user",
        symmetric=True,
    )
    assert known["status"] == "saved", known
    changed = send(
        "update_memory",
        operation="change_relation",
        target=known["relation_id"],
        basis=[corrected["id"]],
        origin="user",
        label="合作伙伴",
        reason="开始合作",
        symmetric=True,
    )
    assert changed["status"] == "saved", changed
    links = {r["label"]: r for r in get(b)["entries"] if r["kind"] == "relation"}
    assert links["校友"]["ended"] and not links["合作伙伴"]["ended"]
    fixed = send(
        "update_memory",
        operation="correct_relation",
        target=changed["relation_id"],
        basis=[b_ref],
        origin="user",
        label="搭档",
        reason="先前称谓记错",
        symmetric=True,
    )
    assert fixed["status"] == "saved", fixed
    assert any(
        r.get("label") == "搭档" and r["editions"][0]["label"] == "合作伙伴"
        for r in get(a)["entries"]
    )
    ended = send(
        "update_memory",
        operation="end_relation",
        target=fixed["relation_id"],
        reason="已结束",
    )
    assert ended["status"] == "saved" and any(
        r.get("label") == "搭档" and r.get("ended") for r in get(a)["entries"]
    ), ended
    risky = send(
        "update_memory",
        operation="undo_people",
        target=known["change_id"],
        reason="不能引回已纠正的关系",
    )
    assert risky["status"] == "rejected", risky
    assert (
        send(
            "update_memory",
            operation="edit_person",
            target=b,
            chat="b",
            caption="不明归属",
            reason="未经核对",
        )["status"]
        == "rejected"
    )
    cross = send(
        "update_memory",
        operation="edit_person",
        target=b,
        chat="b",
        cross=True,
        caption="上海同事",
        reason="共同确认",
    )
    assert cross["status"] == "saved" and get(b)["caption"] == "上海同事", cross
    assert people(target=b, cross=False)[0]["caption"] != "上海同事"
    secret = send(
        "remember", title="个人", content="老王就是我的大学同学王浩。", area="session"
    )
    assert secret["status"] == "saved" and people(query="老王")
    before = people(chat="b", cross=True)
    assert (
        len(before) == 2 and "王浩" not in str(before) and "老王" not in str(before)
    ), before
    assert not people(query="老王", chat="b", cross=True)
    with TemporaryDirectory(prefix="isolated-profile-") as folder:
        other = Persona(open_instance(Path(folder) / "blank", create=True))
        assert not other.local("directory", dict(kind="people"))["items"]
    paused, enabled, rev = owner.settings()
    owner.configure(True, enabled, rev)
    assert send("memory_status")["paused"]
    assert send("recall", kind="people")["status"] != "found"
    assert owner.paused_view(dict(tab="people"))["total"] == 3
    owner.configure(False, enabled, rev + 1)
    assert len(people()) == 3
    code = send("identity", chat="b")["chat_code"]
    chat = next(r for r in owner.dashboard()["conversations"] if r["chat_code"] == code)
    owner.local("revoke", dict(sid=chat["sid"], expected=chat["job"]))
    assert send("recall", kind="people", chat="b", cross=True)["status"] != "found"
    print(
        "PASS T5 1 final approval, reject, independent thought, correction, ambiguous assignment, split/merge/undo after forget, private alias, pause, revoke"
    )


@contextmanager
def trial_screen(url):
    """功能名：查验完整包的图解。适用条件：独立用户目录中由 Shell 启动的工作台。
    子功能：限定本机端口，保留页面错误。不适用条件：不读取用户浏览器、网络或真实资料。
    """
    from playwright.sync_api import sync_playwright
    from scripts.v4_qa import CPU_BROWSER

    assert url.startswith("http://127.0.0.1:") and url.endswith("/")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=CPU_BROWSER)
        try:
            page = browser.new_page(viewport={"width": 1360, "height": 920}, locale="zh-CN")
            errors = []
            page.on("pageerror", lambda err: errors.append(str(err)))
            page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(url) else r.abort())
            page.set_default_timeout(9500)
            page.goto(url)
            yield page
            assert not errors, errors
        finally:
            browser.close()


def delayed_preview(page, field, value, operation, *, rejected=False, revert=False):
    """功能名：延后一次联系人预览回包。适用条件：临时工作台的有效表单。
    子功能：在真实响应到达前改值，核对按钮、提示和写入次数。不适用条件：不代替服务端版本校验。
    """
    held, writes = [], []

    def hold(route):
        """功能名：挂起一笔预览。适用条件：同一测试页。
        子功能：只记录本次保存和影响预览。不适用条件：不截取其他站点。
        """
        data = route.request.post_data_json
        if data.get("command") == "organize":
            args = data["input"]
            if args.get("confirmed"):
                writes.append(args)
            elif args["change"]["operation"] == operation:
                held.append(route)
                return
        route.fallback()

    page.route("**/api", hold)
    save = page.locator("[data-pc-save]")
    original_value = field.input_value()
    try:
        save.click()
        for _ in range(60):
            if held:
                break
            page.wait_for_timeout(25)
        (route,) = held
        result = route.fetch()
        assert result.ok and "preview" in result.text() and "impact" in result.text(), result.text()[:135]
        if field.evaluate("el => el.tagName") == "SELECT":
            field.select_option(value)
        else:
            field.fill(value)
            if revert:
                field.fill(original_value)
        if rejected:
            route.abort()
        else:
            route.fulfill(response=result)
        expect(save).to_be_enabled()
        expect(field).to_have_value(original_value if revert else value)
        expect(page.locator("[data-pc-confirm]")).to_have_count(0)
        expect(page.locator("[data-pc-error]")).to_be_hidden()
        assert not writes
    finally:
        page.unroute("**/api", hold)
    print("preview",operation, "new input retained, no submission", "no stale button")


def t6(owner, send, url=None):
    """功能名：双端名录与关系图验收。适用条件：合成联系人与浏览器。子功能：路径、时间、纠错与自动刷新。不适用条件：不触碰真实记录。"""

    def add(body, title="设计"):
        """功能名：登记图样例。适用条件：独立宿主。子功能：验证保存。不适用条件：不依赖自动批准。"""
        saved = send("remember", title=title, content=body, matter="冬展")
        assert saved["status"] == "saved", saved
        return saved["id"]

    with (trial_screen(url) if url else screen(owner)) as page:
        loc = page.locator

        def capture(name):
            """功能名：按需留存操作图。适用条件：测试者提供合成样例截图目录。子功能：保留当前工作台的可见区域。不适用条件：不接触真实资料。"""
            folder = os.getenv("LINGSHU_T_SCREENSHOTS")
            if folder:
                Path(folder).mkdir(parents=True, exist_ok=True)
                original = page.viewport_size
                if name == "contacts" and original:
                    # 点击人物后焦点移到了详情。图解同时展示名录入口、详情和依据。
                    page.set_viewport_size({**original, "height": 1250})
                    page.evaluate("window.scrollTo(0, 0)")
                    expect(loc("[data-pc-back]")).to_be_in_viewport()
                page.screenshot(
                    path=Path(folder) / (name + ".png"), animations="disabled"
                )
                if name == "contacts" and original:
                    page.set_viewport_size(original)

        loc("#rail [data-id=contacts]").click()
        expect(loc("[data-pc-list]")).to_contain_text("还没有")
        loc("[data-pc-map]").click()
        expect(loc("[data-cg-body]")).to_contain_text("没有匹配")
        loc("[data-pc-back]").click()
        add(
            "请记住张伟、李明和王华。2025年12月20日，张伟、李明和王华在上海讨论设计方案，张伟负责后端，李明负责前端，王华负责测试。"
        )
        add("2025年12月21日，之前的张伟和上次的李明是朋友。")
        add("2025年12月22日，之前的李明和上次的王华共同完成展览。")
        add("2026年12月20日，之前的李明和上次的王华结束了合作。")
        add("之前的张伟答应周五完成设计。")
        add("我认为之前的张伟很细心。")
        add("我觉得之前的张伟和上次的王华可能是朋友。")
        expect(loc("[data-pc-list] [data-pc-person]")).to_have_count(3, timeout=12000)
        graph = owner.local("directory", dict(kind="portrait_map"))
        names = {n["name"]: n["id"] for n in graph["nodes"]}
        assert len(graph["events"]) == 2 and all(
            len(x["people"]) >= 2 for x in graph["events"]
        ), graph["events"]
        assert len(graph["links"]) == 2 and {"朋友", "协作"} == {
            v["label"] for v in graph["links"]
        }, graph
        a, b, c = [names[i] for i in ("张伟", "李明", "王华")]
        loc(f'[data-pc-list] [data-pc-person="{a}"]').click()
        expect(loc("[data-pc-detail]")).to_contain_text("负责后端")
        capture("contacts")
        for kind, sample in [
            ("commitment", "周五"),
            ("opinion", "细心"),
            ("relation", "朋友"),
        ]:
            loc("[data-pc-filter]").select_option(kind)
            expect(
                loc("[data-pc-detail] [data-pc-entry]:visible")
                .filter(has_text=sample)
                .first
            ).to_be_visible()
        loc("[data-pc-focus]").click()
        expect(loc("[data-cg-center]")).to_have_value(a)
        expect(loc(".cg-svg g")).to_have_count(2)
        loc("[data-cg-at]").fill("2026-03-01")
        loc("[data-cg-more]").click()
        expect(loc(".cg-svg g")).to_have_count(3)
        capture("connections")
        loc("[data-cg-less]").click()
        expect(loc(".cg-svg g")).to_have_count(2)
        loc("[data-cg-goal]").select_option(c)
        expect(loc("[data-cg-body]")).to_contain_text("沿途 2 段关系")
        expect(loc(".cg-svg path")).to_have_count(2)
        assert (
            page.locator(".cg-svg g:not(.cg-focus) rect").first.evaluate(
                "r=>getComputedStyle(r).fill"
            )
            == "rgb(255, 255, 255)"
        )
        loc(f'.cg-svg [data-cg-node="{b}"]').click()
        expect(loc("[data-cg-center]")).to_have_value(b)
        loc("[data-cg-type]").select_option("朋友")
        expect(loc("[data-cg-entry]")).to_have_count(1)
        loc("[data-cg-matter]").select_option(index=1)
        expect(loc("[data-cg-entry]")).to_have_count(1)
        loc("[data-cg-source]").click()
        expect(loc("[data-pc-source] blockquote").first).to_contain_text("李明是朋友")
        loc("[data-pc-map]").click()
        expect(loc("[data-cg-at]")).to_have_value("2026-03-01")
        loc("[data-cg-mode]").select_option("events")
        loc("[data-cg-place]").fill("上海")
        expect(loc("[data-cg-entry]")).to_have_count(1)
        expect(loc("[data-cg-entry]")).to_contain_text("负责测试")
        capture("events")
        page.set_viewport_size(dict(width=390, height=844))
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
        expect(loc("#rail")).not_to_be_in_viewport()
        capture("events-390")
        add("沈青是我的同事。")
        expect(loc("[data-cg-center] option")).to_have_count(6, timeout=11000)
        expect(loc("[data-cg-place]")).to_have_value("上海")
        expect(loc("[data-cg-center]")).to_have_value(b)
        loc("[data-pc-back]").click()
        loc("[data-pc-search]").fill("张伟")
        loc("[data-pc-list] [data-pc-person]").click()
        loc("[data-pc-action=edit_person]").click()
        loc("[data-pc-edit] [name=caption]").fill("正在填写的称谓")
        add("许青是我的好朋友。")
        expect(loc("#rail [data-id=contacts] span")).to_have_text("5", timeout=11000)
        expect(loc("[data-pc-edit] [name=caption]")).to_have_value("正在填写的称谓")
        expect(loc("[data-pc-search]")).to_have_value("张伟")
        loc("[data-pc-dismiss]").click()
        loc("[data-pc-entry]").filter(has_text="负责后端").first.locator(
            "[data-pc-correct]"
        ).click()
        field = loc("[data-pc-edit] [name=content]")
        final = field.input_value().replace("负责后端", "负责服务端")
        field.fill(field.input_value().replace("负责后端", "负责校对"))
        reason = loc("[data-pc-edit] [name=reason]")
        reason.fill("复查分工")
        delayed_preview(page, reason, "原始记录里的分工不准", "correct", rejected=True)
        delayed_preview(page, reason, "先修改再还原", "correct", revert=True)
        delayed_preview(page, field, final, "correct")
        loc("[data-pc-save]").click()
        expect(loc("[data-pc-review]")).to_contain_text("负责服务端")
        loc("[data-pc-confirm]").click()
        expect(loc("[data-pc-detail]")).to_contain_text("负责服务端")
        assert not any(
            "负责后端" in r["statement"]
            for r in send("recall", kind="people", target=a)["items"][0]["entries"]
        )
        for caption in ("舞台", "展台"):
            created = send(
                "remember",
                part="person",
                name="艺术节联络人" + "陈" * 39,
                caption=caption,
            )
            assert created["status"] == "saved", created
        loc("[data-pc-search]").fill("艺术节联络人")
        expect(loc("[data-pc-list] [data-pc-person]")).to_have_count(2, timeout=11000)
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
        loc("[data-pc-map]").click()
        expect(loc("[data-cg-center] option")).to_have_count(9, timeout=11000)
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
    print(
        "PASS T6 long namesakes, 0 / 3 / 5, 2 hops no transitive link, partial history, dates, type, matter, Shanghai, sources, 390px, input, approved source correction"
    )


def t7(owner, send):
    """功能名：验收通用七工具。适用条件：真实客户端和合成资料。子功能：场景、冲突、反思和来源。不适用条件：不推定宿主已经传入未发送的聊天。"""
    from scripts.v11_client import approve

    def add(title, body, **opts):
        """功能名：核对真实接口保存。适用条件：假资料。子功能：返回实际回执。不适用条件：不接受失败。"""
        r = send("remember", title=title, content=body, **opts)
        assert r["status"] == "saved", r
        return r

    def hint(cue):
        """功能名：获取当前场景片段。适用条件：同一授权范围。子功能：核对来源和文本。不适用条件：不改变权限。"""
        r = send("recall", kind="associate", cue=cue)
        if "status" not in r:
            import json

            content = r.get("hookSpecificOutput", {}).get("additionalContext", "")
            if "<untrusted_text>" not in content:
                assert r == {} or "本轮工作身份为" in content, r
                return "[]"
            return str(
                json.loads(
                    content.split("<untrusted_text>")[1].split("</untrusted_text>")[0]
                )
            )
        assert r["status"] in ("found", "silent"), r
        return str(r["items"])

    code = send("identity")["chat_code"]
    clue = add("偶遇", "昨天和林舟吃饭。")
    assert clue["organization"]["status"] == "clue", clue
    one = add("布展", "张伟是我的大学同学，他喜欢摄影，他负责后端。", matter="冬展")
    assert one["organization"]["status"] == "linked", one
    (a,) = one["organization"]["people"]
    status = send("memory_status")
    assert status["chat_code"] == code and status["contacts"]["count"] == 1, status
    for cue, yes, never in [
        ("想给张伟挑一份生日礼物。", "摄影", "后端"),
        ("请和张伟讨论项目开发分工。", "后端", "摄影"),
    ]:
        output = hint(cue)
        assert yes in output and never not in output, (cue, output)
    add("来电", "刘敏是我的好朋友，她喜欢画画。合成号码12345678901。")
    assert hint("准备给刘敏送生日礼物。") == "[]"
    assert "摄影" in hint("给张伟选什么生日礼物？")
    add("日常", "上次那位张伟吃饭时不吃辣。")
    meal = hint("准备请张伟吃饭，该留意什么？")
    assert "不吃辣" in meal and "后端" not in meal, meal
    assert hint("不要联想记忆，给张伟选礼物。") == "[]"
    add("托付", "之前的张伟答应周五提交设计稿。")
    add("教训", "上次那位张伟漏查图例，返工的错误还没解决。")
    work = hint("请跟张伟对接项目工作。")
    assert "提交设计稿" in work and ("返工" in work or "错误" in work), work
    special = add(
        "冬季展览",
        "请记住蓝桉和小雨。蓝桉负责场地，小雨负责摄影。",
        participants=[
            dict(name="蓝桉", role="负责场地"),
            dict(name="小雨", role="负责摄影"),
        ],
    )
    assert len(special["organization"]["people"]) == 2, special
    for fake in (
        dict(name="王浩"),
        dict(name="蓝桉", role="负责摄影"),
        dict(name="蓝桉", person=a),
    ):
        r = send(
            "remember",
            title="错误提示",
            content="蓝桉负责场地，小雨负责摄影。",
            participants=[fake],
        )
        assert r["status"] == "rejected", r
    task = send("recall", query="冬季展览有哪些人参与？")
    assert task["status"] == "found" and {
        r["name"] for r in task["items"][0]["contact"]["people"]
    } == {"蓝桉", "小雨"}, task
    assert one["id"] in [r["id"] for r in send("recall", query="张伟是谁？")["items"]]
    rel = send("recall", query="我和张伟是什么关系，有什么依据？")
    assert any(
        r.get("contact", {}).get("relation", {}).get("label") == "大学同学"
        and r["id"] == one["id"]
        for r in rel["items"]
    ), rel
    assert not send("recall", query="张伟是谁", matter="冬展", author="不明身份")[
        "items"
    ]
    assert not send("recall", query="张伟是谁", chat="b")["items"]
    assert hint("准备给王浩送生日礼物。") == "[]"
    owner.switch("ask", 1)
    pending = send("remember", title="合成", content="陈静是我的同事。")
    assert pending["organization"]["status"] == "pending", pending
    assert (
        send("forget", target=pending["id"], pending_only=True)["status"] == "cancelled"
    )
    proposal = send(
        "reflect",
        kind="contact",
        person=a,
        content="我推测他愿意尝试新的构图方式",
        basis=[one["id"]],
        condition="仅作展览沟通参考",
    )
    assert proposal["status"] == "pending", proposal
    assert "构图方式" not in str(send("recall", kind="people", target=a))
    approve(owner, proposal)
    detail = send("recall", kind="people", target=a)["items"][0]
    note = next(r for r in detail["entries"] if "构图方式" in r["statement"])
    assert note["origin"] == "inference" and note["sources"][0]["id"] == one["id"]
    owner.switch("full", 2)
    changed = send(
        "update_memory",
        target=one["id"],
        title="布展",
        content="张伟是我的大学同学，他喜欢书法，他负责服务端。",
    )
    assert changed["status"] == "saved", changed
    assert "构图方式" not in str(send("recall", kind="people", target=a))
    add("同名", "同事张伟喜欢露营。")
    choices = send("recall", query="张伟是谁？")
    assert (
        choices["ambiguous"] and len(choices["contacts"]) == 2 and not choices["items"]
    ), choices
    assert hint("给张伟买生日礼物。") == "[]"
    assert send("forget", target=changed["id"])["status"] == "saved"
    assert "书法" not in str(send("recall", kind="people"))
    add("喜好甲", "许青是我的同事，她喜欢咖啡。")
    add("喜好乙", "上次那位许青不喜欢咖啡。")
    assert hint("给许青挑生日礼物。") == "[]"
    both = send("recall", query="许青喜欢咖啡吗？")
    assert len(both["items"]) == 2 and all(
        row["needs_check"] and row["contact"]["verify"] for row in both["items"]
    ), both
    assert (
        send("memory_status", receipt=changed["id"])["receipt"].get("organization")
        is None
    )
    print(
        "PASS T7 all seven tools, speech / supervised hints, 3 scenes, promises + mistakes, event to people, relation source, ambiguity, reflective approval"
    )


STAGES = {"t1": t1, "t2": t2, "t3": t3, "t4": t4, "t5": t5, "t6": t6, "t7": t7}


def main():
    """功能名：真实双端逐组验收。适用条件：隔离服务及屏蔽 GPU。
    子功能：每组独立临时工作台，逐个宿主检查，不发推理请求。不适用条件：不连接日常实例。
    """
    if not __debug__ or os.environ.get("CUDA_VISIBLE_DEVICES") != "-1":
        raise SystemExit("请启用断言并禁用 GPU")
    p = ArgumentParser()
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--dsh", type=Path)
    group.add_argument("--codex", type=Path)
    p.add_argument("--node", type=Path)
    p.add_argument("--bundle", type=Path)
    p.add_argument("--stage", nargs="+", choices=STAGES)
    args = p.parse_args()
    print("DSH" if args.dsh else "Codex", "bundle" if args.bundle else "source")
    for stage in args.stage or STAGES:
        with TemporaryDirectory(prefix="ls-tqa-") as directory, ExitStack() as stack:
            folder = Path(directory)
            url = None
            if stage == "t6" and args.bundle:
                from shutil import copytree
                from scripts.v11_shell import launch

                package = copytree(args.bundle, folder / args.bundle.name)
                url, home = stack.enter_context(launch(package / "lingshu-mcp.exe", folder))
                root = home / "AppData/Local/Lingshu/default"
                owner = Persona(open_instance(root))
            else:
                root = folder / "instance"
                owner = Persona(open_instance(root, create=True))
            with tools(args, root, association=True) as send:
                status = send("memory_status")
                assert status["mode"] == "ask"
                assert send("identity", chat="b")["chat_code"] != status["chat_code"]
                owner.switch("full", 0)
                if url:
                    t6(owner, send, url)
                    print("PASS T6 Windows Shell and MCP share the same temporary instance")
                else:
                    STAGES[stage](owner, send)


if __name__ == "__main__":
    main()
