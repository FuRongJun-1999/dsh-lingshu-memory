"""J2 同范围原话和个人分工。"""
from unittest.mock import patch

from lingshu.adapters.host_chat import session
from lingshu.adapters import portrait_index
from lingshu.plugins import portrait_names
from scripts.v4_i_contacts import details, plans, remind
from scripts.v4_i_lookup import literal, mixed, portions


def gift(c):
    """功能名：追溯礼物问题。适用条件：有人名但偏好无凭据。
    子功能：先查普通原话，检查个人边界、独立提醒和歧义。不适用条件：不作送礼推断。
    """
    q = "给张伟送什么礼物"
    a = c.write("同桌", "张伟和李四一起吃饭。", area="common")
    c.send("remember", title="宴会", content="张伟喜欢喝特别的抹茶。", area="session", chat="b")
    for more in (False, True):
        if more:
            c.write("结识", "我的同事张伟；我的同学李四。", area="common")
        result = c.read(query=q, channel="raw")
        assert any(i["id"] == a["id"] for i in result["items"])
        assert all(i["reference_only"] and not i.get("contact") for i in result["items"])
        assert "抹茶" not in str(result) and not remind(c, q)
    c.write("同名", "张伟是我的大学同学。", area="common")
    assert c.read(query=q)["ambiguous"]
    c.write("交稿", "我的同事乔希答应明天交付印样。", area="common")
    c.write("雨天", "读书会明天下雨就在议事大厅集合。", area="common")
    items = remind(c, q + "，乔希答应交付什么？明天读书会下雨在哪里集合？")
    assert "印样" in str(items) and "议事大厅" in str(items) and "张伟" not in str(items), items


def assignments(c):
    """功能名：核实分工的时态和说话人。适用条件：已存在的联系人。
    子功能：逐次核对非现职、在职、改派、不同职责和待批辅助姓名。不适用条件：不跨聊天纠正他人私有资料。
    """
    ident = c.send("remember", part="person", name="张三", caption="组员", matter="项目甲")["person_id"]
    params = dict(matter="项目甲", participants=[dict(name="张三", role="负责设计", person=ident)])
    for i, line in enumerate(("张三负责设计不是他的工作。", "张三以前负责设计。", "张三有能力负责设计。",
                              "张三愿意负责设计。", "张三可能负责设计。", "张三拒绝负责设计。", "听说张三负责设计。")):
        r = c.write("原话" + str(i), line, **params)
        assert r["participant_review"][0]["role_used"] is False, (line, r)
        assert all(e.get("role") != "负责设计" for e in details(c, "张三")["entries"] if e.get("edition") == r["id"])
    old = c.write("第一次安排", "张三负责设计。", **params)
    retain = c.write("会议", "张三负责校对。", matter="项目甲",
                     participants=[dict(name="张三", person=ident, role="负责校对")])
    other = c.send("remember", part="person", name="李四", caption="组员", matter="项目甲")["person_id"]
    c.write("改派", "后来改由李四负责设计。", matter="项目甲",
            participants=[dict(name="李四", role="负责设计", person=other)])
    history = details(c, "张三")["entries"]
    assert any(e.get("historical") and e.get("edition") == old["id"] for e in history), history
    assert any(e.get("role") == "负责校对" and not e.get("historical")
               and e.get("edition") == retain["id"] for e in history)
    assert any(e.get("role") == "负责设计" for e in details(c, "李四")["entries"])
    c.send("remember", title="错配", content="我的同事张三丰负责设计。", want="contact_hint", **params)
    c.owner.switch("ask", c.owner.dashboard()["revision"])
    candidate = c.send("remember", title="同台", content="我的同事张三丰负责设计。李四负责校对。",
                       participants=[dict(name="张三", role="负责设计"), dict(name="李四", role="负责校对")])
    short, correct = candidate["participant_review"]
    assert short["original"] == ["张三丰"] and not short["used"] and correct["role_used"]
    assert candidate["status"] == "pending" and "张三丰" not in str(c.read(kind="people"))
    pending, = c.owner.dashboard()["pending"]
    assert c.owner.batch([pending], True)[0]["status"] == "saved"
    assert details(c, "张三丰") and not c.owner.dashboard()["pending"]


def prior_material(c):
    """功能名：旧规则误识别的在库分工。适用条件：同一临时库从独立写入端构造带错误提示的历史原件。
    子功能：按旧词位缓存和旧分工判定写入，再由真实宿主跨聊天明确查阅。不适用条件：不改动历史记录。
    """
    owner = c.owner
    source = session({"lingshu/thread": "before"})
    card = owner.agent("remember", dict(part="person", name="陈清", caption="同学"), source=source)
    with patch.object(portrait_index, "VERSION", "112.5"), patch.object(portrait_names, "supported_role", return_value=True):
        row = owner.agent("remember", dict(title="旧分工", content="陈清负责设计不是他的工作。",
                          participants=[dict(name="陈清", role="负责设计", person=card["person_id"])]), source=source)
        assert row["participant_review"][0]["role_used"]
    before = owner.store.read().head
    assert not c.read(kind="people", cross=False)["items"]
    entries = c.one(kind="people", target=card["person_id"], cross=True)["entries"]
    assert any(e.get("role") == "原文提及" and e["edition"] == row["id"] for e in entries), entries
    assert not any(e.get("role") == "负责设计" for e in entries)
    assert owner.store.read().head == before


CASES = prior_material, gift, assignments, plans, literal, mixed, portions
