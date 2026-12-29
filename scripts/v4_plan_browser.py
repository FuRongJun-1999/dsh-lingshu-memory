"""用隔离 DSH 逐个核对计划提交、审批、安排与再次打开。"""
from playwright.sync_api import expect


def plan_changes(page, call, width, visit, capture):
    """功能名：实点审批后进入日历的路径。适用条件：空的临时人格和真实 DSH 客户端。
    子功能：申请未批不入日历，改题后按编号直达，保存日期并重开，拒绝与同名批量批准互不混淆。
    不适用条件：不填日常工作台，不验证通知投递，不自动决定真实申请。
    """
    chat = call("identity", task="书稿装订")
    who = chat["conversation"]
    rows = page.locator(".pr-card")
    links = page.locator(".pr-plan-links button")
    note = dict(conversation=who, part="plan", title="检查样稿", content="检查页码\n复查目录")
    first = call("remember", **note)
    assert first["status"] == "pending" and first["part"] == "plan"
    expect(rows).to_have_count(1)
    expect(rows).to_contain_text("新增计划 · 书稿装订 · 工作")
    expect(rows).to_contain_text("计划日历")
    expect(rows).to_contain_text("不会自动提醒")
    expect(links).to_have_count(0)
    capture("plan-pending")
    visit("planner")
    expect(page.locator("#planner")).to_be_visible()
    expect(page.locator("#planner [data-edit]")).to_have_count(0)
    visit("inbox")
    title = "检查样稿 <初校>"
    rows.get_by_text("修改后批准", exact=True).click()
    rows.get_by_label("修改标题").fill(title)
    rows.locator("[data-v4=edit]").click()
    expect(rows).to_have_count(0)
    expect(links).to_have_count(1)
    expect(links).to_have_attribute("data-id", first["id"])
    expect(links).to_contain_text(title)
    capture("plan-approved")
    links.click()
    form = page.locator("#plan-editor")
    expect(form.locator("h2")).to_have_text(title)
    expect(form).to_contain_text("任务已保存，可以安排日期")
    expect(form.locator('[name="day"]')).to_have_value("")
    day = "2032-06-03"
    form.locator('[name="day"]').fill(day)
    form.locator('[name="owner"]').fill("合成甲")
    form.get_by_role("button", name="保存安排").click()
    expect(form).not_to_be_visible()
    again = page.locator(f'#planner [data-edit="{first["id"]}"]')
    expect(again.first).to_be_visible()
    again.first.click()
    expect(form.locator('[name="day"]')).to_have_value(day)
    expect(form.locator('[name="owner"]')).to_have_value("合成甲")
    capture("plan-scheduled")
    page.keyboard.press("Escape")
    expect(form).not_to_be_visible()
    result, = call("recall", conversation=who, query=title)["items"]
    assert result["part"] == "plan" and result["id"] == first["id"] and result["content"] == note["content"]
    visit("inbox")
    expect(links).to_have_count(1)
    denied = call("remember", **note)
    rows.locator("[data-v4=deny]").click()
    expect(rows).to_have_count(0)
    expect(links).to_have_count(1)
    assert call("memory_status", conversation=who, receipt=denied["id"])["receipt"]["status"] == "rejected"
    twins = [call("remember", **dict(note, request_id=f"t{i}", content=f"校样{i}")) for i in (1, 2)]
    expect(rows).to_have_count(2)
    for box in rows.locator("input[type=checkbox]").all():
        box.check()
    page.locator("[data-v4=many]").click()
    expect(rows).to_have_count(0)
    expect(links).to_have_count(3)
    assert len(set(links.all_text_contents())) == 3
    for twin in twins:
        expect(page.locator(f'.pr-plan-links button[data-id="{twin["id"]}"]')).to_have_count(1)
    capture("plan-twins")
    print("PASS", width, "#1182 real plan, pending hidden, edit, direct link, schedule, recall original, deny and twins")
