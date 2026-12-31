"""S5.2 两个会话完成同一份工作。跨用户入口复开在 v4_s_first 和 v4_s_resume 核实。"""
from __future__ import annotations

from playwright.sync_api import expect

from scripts.v4_association import access
from scripts.v4_s_drafts import patch, receipt
from scripts.v4_s_lookup import ASK, PROMPT, SAMPLES, SEED, automatic, checked
from scripts.v4_s_views import screen


def journey(c):
    """功能名：串起计划、待批修改、核实、联想、协作、暂停和撤回。适用条件：临时双聊天按顺序调用。
    子功能：对照实时工作台和原聊天回执，七工具按同一读书会活动复核。不适用条件：不以模拟点击替代正式人格确认。
    """
    who=c.send("identity",scene="开始编写文档")["chat_code"]
    other=c.send("identity",chat="b",scene="核对文档")["chat_code"]
    assert who!=other
    task=c.write("印制菜单","核对来宾忌口",part="plan",matter="印刷")["id"]
    update=dict(operation="rename",target=task,name="制作双份菜单",cross=True,reason="两位同名来宾的要求不同")
    assert c.send("update_memory",chat="b",**update)["status"]=="saved"
    assert c.advance(task,next="核对第一份")["status"]=="saved"
    history=c.read(kind="history",target=task)["revisions"]
    assert [r["author"] for r in history]==[who,other] and history[1]["reason"]==update["reason"],(history,who,other)
    schedule=c.card(task)
    assert schedule["next"]=="核对第一份" and schedule["history"][-1]["reason"]=="本次进度"
    assert schedule["history"][0]["author"]==schedule["history"][-1]["author"]
    with screen(c.owner) as page:
        access(page,"ask")
        page.locator("#rail [data-id=inbox]").click()
        body=dict(title="送餐安排",content="请送到二楼",matter="接待",request_id="meal.same")
        ref=c.send("remember",**body)["id"]
        assert c.send("remember",**body)["id"]==ref
        card=page.locator(".pr-card")
        expect(card).to_have_count(1)
        expect(card).to_contain_text("请送到二楼")
        newer=patch(c,ref,content="请送到一楼大厅")
        assert newer["status"]=="pending" and newer["number"]==2
        expect(card.locator("[data-draft-history]")).to_contain_text("请送到二楼")
        expect(card).to_contain_text("请送到一楼大厅")
        assert not c.read(query="送餐安排")["items"]
        assert receipt(c,ref,"b")=={"status":"unknown"}
        card.locator("[data-v4=accept]").click()
        expect(card).to_have_count(0)
        assert receipt(c,ref)["status"]=="saved"
        item=c.one(query="送餐安排")
        assert item["content"]=="请送到一楼大厅"
        page.locator("#rail [data-id=persona]").click()
        page.locator(f'[data-action=verify-local][data-id="{item["id"]}"]:visible').first.click()
        expect(page.locator("#evidence")).to_contain_text("请送到一楼大厅")
        page.locator("#evidence input").check()
        page.locator("#save").click()
        expect(page.locator(".pr-row").filter(has_text="送餐安排")).to_contain_text("已核实")
        current=c.one(query="送餐安排")
        assert current["id"]!=item["id"] and current["content"]==item["content"]
        cancel=c.send("remember",title="错单",content="不用送餐")["id"]
        assert c.send("forget",target=cancel,pending_only=True)["status"]=="cancelled"
        assert not c.read(query="错单")["items"]
        access(page,"full")
        assert c.lesson("送餐小结",current["id"])
        tmp=c.note("个人试菜稿",area="session")
        assert not c.read(query="个人试菜稿",chat="b",cross=True)["items"]
        assert c.send("forget",target=tmp)["status"]=="saved"
        assert not c.read(query="个人试菜稿")["items"]
        for sample in SAMPLES:
            assert c.send("remember",**sample)["status"]=="saved"
        automatic(c.read(kind="associate",cue=PROMPT),[s[2] for s in SEED[:2]])
        checked(c.read(query="请查林舟和林洲、林州的口味"),["林州"],1)
        page.locator("#rail [data-desk=more]").click()
        page.locator("#desk-more [data-id=plugin]").click()
        page.get_by_role("button",name="暂停记忆",exact=True).click()
        page.locator("[data-tab=records]").click()
        expect(page.locator("[data-paused-content]")).to_contain_text("请送到一楼大厅")
        for chat in ("a","b"):
            assert c.send("memory_status",chat=chat)["paused"]
            c.send("remember",title="漏单",content="不保存",chat=chat,want="paused")
            c.send("recall",query=ASK,chat=chat,want="paused")
        page.get_by_role("button",name="恢复记忆",exact=True).click()
        expect(page.get_by_role("button",name="暂停记忆",exact=True)).to_be_visible()
        assert c.send("identity")["chat_code"]==who
        assert c.send("memory_status",chat="b")["chat_code"]==other
        assert not c.read(query="漏单")["items"]
        assert c.read(kind="history",target=task)["revisions"]==history
        assert c.card(task)["history"]==schedule["history"]
        checked(c.read(query=ASK),[],0)
        assert [n["id"] for n in c.read(query="送餐安排")["items"] if n["title"]=="送餐安排"]==[current["id"]]
        access(page,"ask")
        assert c.send("memory_status")["mode"]=="ask"
    print("PASS seven tools: one shared activity, 2 chats, 2 matters, original author, one approval, verified, full, paused, resumed")
