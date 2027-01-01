"""本轮联系人复现与反例。运行入口见 scripts.v4_i。"""

from playwright.sync_api import expect

from lingshu.adapters.instance import open_instance
from lingshu.persona import Persona
from scripts.v4_s_views import screen


def pair(c):
    """功能名：准备两人和独立资料。适用条件：隔离测试库。
    子功能：核对同名没有误合并。不适用条件：不取真实通讯录。
    """
    first = c.write("大学", "张伟是我的大学同学。")
    second = c.write("工作", "同事张伟在上海工作。")
    p, q = [r["organization"]["people"][0] for r in (first, second)]
    assert p != q
    paper = c.write("活动", "大学同学张伟喜欢喝茶。")["id"]
    return p, q, first["id"], second["id"], paper


def undo(c):
    """功能名：核对撤销依赖和人类页面。适用条件：合并后有一个可独立移除的条目。
    子功能：模拟预览变化、后续移除、工作台可见变更、完整撤销和撤权。不适用条件：不操作日常工作台。
    """
    p, q, a, b, paper = pair(c)
    merged = c.revise("merge_people", p, into=q, basis=[b])
    undo = dict(operation="undo_people", target=merged["change_id"], reason="核对合并前的两份资料")
    preview = c.send("update_memory", **undo)
    assert preview["status"] == "preview"
    row = next(r for r in c.one(kind="people", target=q)["entries"] if r["edition"] == paper and r["kind"] == "person_info")
    removed = c.send("forget", operation="remove_person_info", target=row["id"], reason="不再展示这条偏好")
    assert removed["status"] == "saved"
    assert c.call("update_memory", **undo, review=preview["review"])["status"] == "rejected"
    c.send("update_memory", **undo, want="person_undo")
    assert all(e["id"] != row["id"] for e in c.one(kind="people", target=q)["entries"])
    assert c.read(query="喜欢喝茶")["items"]
    with screen(c.owner) as page:
        page.locator("#rail [data-id=contacts]").click()
        page.locator(f'[data-pc-list] [data-pc-person="{q}"]').click()
        expect(page.locator("[data-pc-detail]")).to_contain_text("移除关联")
        panel = page.locator("[data-pc-detail] details").filter(has=page.get_by_text("查看关联变更")).first
        expect(panel).to_contain_text("移除关联")
        panel.locator("summary").first.click()
        expect(panel.get_by_text("移除关联", exact=False)).to_be_visible()
    c.revise("undo_people", removed["change_id"])
    c.revise("undo_people", merged["change_id"])
    assert paper in str(c.one(kind="people", target=p)["entries"]) and paper not in str(c.one(kind="people", target=q)["entries"])
    split = dict(operation="split_person", target=p, into=q, items=[paper], basis=[a], reason="核对归属")
    preview = c.send("update_memory", **split)
    code = c.send("identity")["chat_code"]
    row = next(r for r in c.owner.dashboard()["conversations"] if r["chat_code"] == code)
    c.owner.local("revoke", dict(sid=row["sid"], expected=row["job"]))
    refused = c.call("update_memory", **split, review=preview["review"])
    assert refused["status"] not in ("saved", "pending") and paper not in str(refused)
    print("I1.8,12 stale preview, UI linked changes, controlled undo and revoke")


def suspended(c):
    """功能名：试验依据恢复的边界。适用条件：一个独立合并决定和两份仍有效的原件。
    子功能：依次过期、恢复、重新提议、撤销、重启和遗忘。不适用条件：不使原件的恢复自动成为合并批准。
    """
    p, q, a, b, paper = pair(c)
    tile = c.note("地砖颜色")
    change = dict(operation="merge_people", target=p, into=q)
    c.send("update_memory", **change, basis=[tile], reason="尝试错误依据", want="unrelated_basis")
    change_id = c.revise(**change, basis=[paper])["change_id"]
    expired = c.revise("expire", paper)["correction_id"]
    assert any(x.get("suspended") for x in c.one(kind="people", target=q)["changes"])
    assert b in str(c.one(kind="people", target=q)["entries"]) and a in str(c.one(kind="people", target=p)["entries"])
    c.revise("undo_correction", expired)
    assert len(c.read(kind="people", query="张伟")["items"]) == 2
    assert c.one(kind="people", target=q)["changes"][-1]["suspended"]
    restarted = Persona(open_instance(c.owner.store.path.parent))
    restored = restarted.local("directory", dict(kind="people", target=q))["items"][0]
    assert restored["changes"][-1]["suspended"] and paper not in str(restored["entries"])
    with screen(c.owner) as page:
        page.locator("#rail [data-id=contacts]").click()
        page.locator(f'[data-pc-list] [data-pc-person="{q}"]').click()
        expect(page.locator("[data-pc-detail]")).to_contain_text("依据已变化，暂未采用")
    c.revise("undo_people", change_id)
    c.owner.switch("ask", c.owner.dashboard()["revision"])
    proposal = c.revise(**change, basis=[paper], want="pending")
    assert len(c.read(kind="people", query="张伟")["items"]) == 2
    item, = c.owner.dashboard()["pending"]
    assert item["id"] == proposal["id"]
    result = c.owner.decide(item["id"], item["stamp"], True)
    assert result["status"] == "saved" and len(c.read(kind="people", query="张伟")["items"]) == 1
    c.owner.switch("full", c.owner.dashboard()["revision"])
    assert c.send("forget", target=paper)["status"] == "saved"
    assert "喝茶" not in str(c.one(kind="people", target=p)) and "喝茶" not in str(c.one(kind="people", target=q))
    c.revise("undo_people", result["change_id"])
    print("I1.10 reinstated source held for review, restart, new proposal and forgotten text")


def relations(c):
    """功能名：核对方向、范围和重建关系。适用条件：合成的两人。
    子功能：交换人员顺序与原件顺序、不同事项、同名类别和已结束阶段。不适用条件：不推定现实关系。
    """
    p, q, a, b, paper = pair(c)
    ctx = dict(part="relation", origin="user", basis=[a], symmetric=True)
    first = c.send("remember", **ctx, left=p, right=q, label="朋友")
    c.send("remember", **ctx, left=q, right=p, label="朋友", want="duplicate_relation")
    c.send("remember", **ctx, left=p, right=q, label="校友")
    for op in ("correct_relation", "change_relation"):
        c.send("update_memory", operation=op, target=first["relation_id"], label="校友",
               origin="user", basis=[b], symmetric=True, reason="核对", want="duplicate_relation")
    for x, y in ((p, q), (q, p)):
        c.send("remember", **dict(ctx, symmetric=False), left=x, right=y, label="指导")
    other = c.write("春游", "大学同学张伟在书店集合。", matter="远足")["id"]
    for source in (paper, other):
        c.send("remember", **dict(ctx, basis=[source]), left=p, right=q, label="协作")
    end = c.send("update_memory", operation="end_relation", target=first["relation_id"], reason="核对结束")
    c.send("remember", **ctx, left=p, right=q, label="朋友")
    c.send("update_memory", operation="undo_people", target=end["change_id"], reason="核对", want="person_undo")
    info = dict(part="person_info", person=p, topic="评价", origin="user", statement="资料齐全")
    c.send("remember", **info, basis=[a, b])
    c.send("remember", **info, basis=[b, a], want="duplicate_item")
    labels = [r.get("label") for r in c.one(kind="people", target=p)["entries"] if not r.get("ended")]
    assert [labels.count(s) for s in ("朋友", "校友", "指导", "协作")] == [1, 1, 2, 2]
    print("I1.11 symmetric and directed links, independent projects, duplicate prevention")


def split(c):
    """功能名：核对整批拆分的一致性。适用条件：两份同人的原件尚可独立核实。
    子功能：只纠正其中一份，重开检查两份都没有被一半迁走。不适用条件：不修改原件归属来凑结果。
    """
    p, q, a, b, first = pair(c)
    second = c.write("活动二", "大学同学张伟喜欢滑雪。")["id"]
    split = c.revise("split_person", p, into=q, basis=[a, first], items=[first, second])
    assert all(r in str(c.one(kind="people", target=q)["entries"]) for r in (first, second))
    c.revise("correct", first, content="大学同学张伟喜欢红茶。")
    restored = Persona(open_instance(c.owner.store.path.parent))
    original, moved = [restored.local("directory", dict(kind="people", target=k))["items"][0] for k in (p, q)]
    assert b in str(moved["entries"]) and second not in str(moved["entries"])
    assert "红茶" in str(original["entries"]) and second in str(original["entries"])
    assert original["changes"][-1]["suspended"]
    c.revise("undo_people", split["change_id"])
    assert c.one(kind="people", target=q)["changes"][-1]["reversed"]
    print("I1.9 atomic split after a source revision and restart")
