"""S4 草稿纠错、审批原位刷新。只在隔离的两个聊天和本机测试窗口执行。"""
from __future__ import annotations

import re
from playwright.sync_api import expect

from lingshu.kernel.model import Rejected
from scripts.v11_client import confirmed
from scripts.v4_s_views import screen


def receipt(c, ref, chat="a"):
    """功能名：按回执取一份待批。适用条件：真实测试聊天已获本申请号。
    子功能：核实状态和历史。不适用条件：不枚举待办。
    """
    return c.send("memory_status",receipt=ref,chat=chat,include_draft=True)["receipt"]


def patch(c, ref, request=None, *, want=None, **changes):
    """功能名：用已知版本修订一笔申请。适用条件：原测试聊天持有原号。
    子功能：从原号跟进当前版本。不适用条件：不替人批准。
    """
    info=receipt(c,ref)
    extra={"request_id":request} if request else {}
    return c.send("update_memory",target=info["id"],operation="draft",version=info["version"],
                  changes=changes,want=want,**extra)


def draft(c):
    """功能名：验证十号决策。适用条件：独立测试人格和两个真实宿主线程。
    子功能：六次修订、终态、断开、改范围、重试和同名点选。不适用条件：不读日常审批列表。
    """
    owner=c.owner
    confirmed(owner)
    source=c.note("确认测试",area="common")
    protected=c.send("reflect",kind="persona",content="写作先给出页码。",basis=[source],
                     reason="方便核对",impact="便于回看")
    c.send("forget",target=protected["id"],pending_only=True,want="not_pending")
    c.send("update_memory",target=protected["id"],operation="draft",version="a"*64,changes={"content":"覆盖"},
           want="not_pending")
    assert receipt(c,protected["id"])["requires_human"]
    owner.switch("ask",1)
    item=c.send("remember",part="plan",title="核查稿样",content="收到原稿")["id"]
    for n in range(6):
        result=patch(c,item,content=f"校对第{n+1}章")
        assert result["id"]==item and result["number"]==n+2 and owner.pending()["count"]==1
    assert len(receipt(c,item)["history"])==7
    second=c.send("remember",part="plan",title="独立任务")["id"]
    assert owner.pending()["count"]==2 and item!=second
    assert not c.read(kind="plans")["items"] and not c.read(query="校对第6章")["items"]
    assert receipt(c,item,"b")=={"status":"unknown"}
    denied=c.send("update_memory",target=item,operation="draft",chat="b",changes={"title":"不应成功"},
                  version=result["version"],want="not_pending")
    assert "current_status" not in denied
    c.send("forget",target=item,pending_only=True,chat="b",want="not_pending")
    _,enabled,version=owner.settings()
    owner.configure(True,enabled,version)
    c.send("forget",target=item,pending_only=True,want="paused")
    c.send("update_memory",target=item,operation="draft",changes={"content":"暂停"},version=result["version"],
           want="paused")
    owner.configure(False,enabled,version+1)
    for _ in range(2):
        assert c.send("forget",target=item,pending_only=True)["status"]=="cancelled"
    another,=owner.pending("")["pending"]
    assert another["id"]==second
    owner.decide(second,another["stamp"],False)
    for ref,state in ((item,"cancelled"),(second,"rejected")):
        assert receipt(c,ref)["status"]==state
        assert patch(c,ref,want="not_pending",title="不应改变")["current_status"]==state
    assert not owner.pending()["count"]
    print("6 amendments = 7 versions, 2 chats and independent task, pause, persona and terminal states PASS",flush=True)
    data=dict(area="common",title="藏书借阅",content="约定每周五归还",request_id="original-location")
    ref=c.send("remember",**data)["id"]
    previous=receipt(c,ref)
    owner.switch("full",2)
    bad=patch(c,ref,area="work",matter="matter.does-not-exist",want="matter_missing")
    assert bad["status"]=="rejected" and receipt(c,ref)==previous
    params=dict(target=ref,operation="draft",version=previous["version"],request_id="fix-route",
                changes=dict(area="work",matter="读书会"))
    moved=c.send("update_memory",**params)
    assert moved==c.send("update_memory",**params) and moved["status"]=="pending"
    assert moved["id"]!=ref and moved["number"]==2
    assert c.send("remember",**data)["id"]==moved["id"]
    assert receipt(c,ref,"b")=={"status":"unknown"}
    c.send("forget",target=ref,pending_only=True,want="not_pending")
    assert not c.read(query="藏书借阅")["items"]
    assert c.note("临时便笺")
    current,=owner.pending("")["pending"]
    assert current["id"]==moved["id"] and current["area"]=="work" and current["data"]["matter"]=="读书会"
    assert current["history"]==receipt(c,ref)["history"]
    assert current["history"][0]["version"]==previous["version"]
    try:
        owner.decide(ref,previous["version"],True)
    except Rejected as exc:
        assert str(exc)=="stale_snapshot"
    else:
        raise AssertionError("superseded")
    saved=owner.decide(moved["id"],moved["version"],True)
    assert saved["status"]=="saved" and receipt(c,ref)["status"]=="saved"
    assert c.send("memory_status",request_id="original-location")["receipt"]["id"]==moved["id"]
    assert c.one(query="藏书借阅",matter="读书会")["area"]=="work"
    assert not c.read(query="藏书借阅",chat="b")["items"]
    assert patch(c,ref,want="not_pending",title="重复修改")["current_status"]=="saved"
    assert c.send("forget",target=moved["id"],pending_only=True,want="not_pending")["current_status"]=="saved"
    assert not owner.pending()["count"]
    print("Changed visibility, old receipt, single approval including switch to full and stale races PASS",flush=True)
    names=[]
    for label in ("东馆","西馆"):
        parent=c.send("remember",part="matter",name=label)["matter_id"]
        names.append(c.send("remember",part="matter",name="馆员",parent=parent)["matter_id"])
    owner.switch("ask",3)
    original=c.send("remember",title="借阅卡",content="七天内归还",area="common")["id"]
    choice=patch(c,original,area="work",matter="馆员")
    assert choice["status"]=="pending" and {row["id"] for row in choice["choices"]}==set(names)|{"separate"}
    with screen(owner) as pg:
        pg.locator("#rail [data-id=inbox]").click()
        expect(pg.get_by_role("radio")).to_have_count(3)
        pg.get_by_role("radio",name="西馆 / 馆员").check()
        pg.locator("[data-v4=accept]").click()
        expect(pg.locator(".pr-card")).to_have_count(0)
    assert c.one(query="借阅卡",matter=names[1])["id"]==choice["id"]
    assert not c.read(query="借阅卡",matter=names[0])["items"]
    print("Ambiguity: real point selection and single final approval PASS",flush=True)


def evidence(c,page,name):
    """功能名：保存测试页面。适用条件：验收运行器明确提供独立证据目录。
    子功能：以合成客户端和场景命名。不适用条件：不保存会话密钥、日常界面或真实内容。
    """
    from pathlib import Path
    import os
    folder=os.getenv("LINGSHU_S_SHOTS")
    if folder:
        path=Path(folder)/("DSH" if c.send("memory_status")["task"].startswith("DSH") else "Codex")
        path.mkdir(exist_ok=True,parents=True)
        page.screenshot(path=path/(name+".png"),full_page=True)


def change_mode(c,mode):
    """功能名：只切换当前测试库。适用条件：模拟两个窗口切换两档。
    子功能：使用真实版本。不适用条件：不替换日常配置。
    """
    state=c.owner.dashboard()
    if state["mode"]!=mode:
        c.owner.switch(mode,state["revision"])


def update_matter(c,page,legacy):
    """功能名：原位核对同名目的地。适用条件：新申请和人为还原的旧版无依赖标记申请。
    子功能：检查实际页面与服务器、过期选择、改名和归档。不适用条件：不把浏览器提交前的页面文字视作已保存。
    """
    from lingshu.adapters.instance_data import catalog
    from lingshu.kernel.ledger import digest,canonical,loads
    owner=c.owner
    name="海盐旧稿" if legacy else "星图新稿"
    change_mode(c,"ask")
    ref=c.send("remember",part="matter",name=name,cross=True,reason="合编同一份稿件，先核对是否已有事项")["id"]
    if legacy:
        with catalog(owner.store,write=True) as db:
            raw,=db.execute("SELECT draft FROM requests WHERE id=?",(ref,)).fetchone()
            data=loads(raw)
            assert data.pop("_guard")
            db.execute("UPDATE requests SET draft=?,stamp=? WHERE id=?",(canonical(data),digest([ref,data]),ref))
    first=owner.pending("")
    before,=first["pending"]
    box=page.locator(f'[data-row="{ref}"]')
    expect(box.locator(".pr-impact")).to_contain_text("新增事项")
    expect(box.locator("[data-v4=accept]")).to_contain_text("批准新建")
    evidence(c,page,"11-before-"+str(legacy))
    box.get_by_role("checkbox").check()
    change_mode(c,"full")
    dest=c.send("remember",part="matter",chat="b",name=name)["matter_id"]
    after=owner.pending(first["version"])
    second,=after["pending"]
    assert before["stamp"]==second["stamp"] and before["context"]!=second["context"]
    assert owner.batch([before],True)[0]["status"]=="blocked"
    expect(box.get_by_role("radio")).to_have_count(2)
    expect(box.get_by_role("checkbox")).not_to_be_checked()
    expect(box.locator("[data-difference]")).to_contain_text("新增事项")
    expect(box.locator("[data-difference]")).to_contain_text("已有同名")
    assert owner.pending()["count"]==1
    evidence(c,page,"11-after-"+str(legacy))
    box.get_by_role("radio",name="沿用").check()
    expect(box.locator("[data-v4=accept]")).to_contain_text("批准并沿用")
    edited=name+"新址"
    c.send("update_memory",chat="b",operation="rename",target=dest,name=edited)
    expect(box.locator("[data-placement]")).to_contain_text(edited)
    expect(box.get_by_role("radio").first).not_to_be_checked()
    assert owner.batch([dict(second,choice=dest)],True)[0]["status"]=="blocked"
    if legacy:
        from scripts.v11_people import preview
        args,_=preview(lambda t,**kw:c.send(t,chat="b",**kw),"archive",dest)
        c.send("update_memory",chat="b",**args)
        expect(box.locator("[data-v4=accept]")).to_be_disabled()
        expect(box.locator("p.pr-problem")).to_contain_text("已归档")
        c.send("forget",target=ref,pending_only=True)
        expect(box).to_have_count(0)
        expect(page.locator("[data-queue-notice]")).to_contain_text("已取消")
    else:
        box.get_by_role("radio",name="沿用").check()
        box.locator("[data-v4=accept]").click()
        expect(box).to_have_count(0)
        info=receipt(c,ref)
        assert info["status"]=="saved" and info["matter_id"]==dest and info["reused"]
    print("Same name, alias and explicit selection, legacy",legacy,"PASS",flush=True)


def separate_only(c, page):
    """功能名：核对同名事项只能另建的实际原因。适用条件：待批期间其他聊天创建同名事项。
    子功能：区分未申请协作和别名不同，核查实际可选项、伪造去向被拒和另建结果。
    不适用条件：不根据事项名称自动认定原申请人允许协作。
    """
    for name, data, cause, absent in (
        ("分开校稿", {}, "没有申请协作", "别名不同"),
        ("旧稿补图", dict(aliases=["另一个图册"], cross=True, reason="核对是否为同一套图册"), "别名不同", "没有申请协作"),
    ):
        change_mode(c, "ask")
        ref = c.send("remember", part="matter", name=name, **data)["id"]
        box = page.locator(f'[data-row="{ref}"]')
        expect(box.locator("[data-v4=accept]")).to_contain_text("批准新建")
        box.get_by_role("checkbox").check()
        change_mode(c, "full")
        dest = c.send("remember", part="matter", name=name, chat="b")["matter_id"]
        expect(box.get_by_role("radio")).to_have_count(1)
        expect(box.get_by_role("checkbox")).not_to_be_checked()
        expect(box.locator("[data-difference]")).to_contain_text(cause)
        expect(box).not_to_contain_text(absent)
        current, = c.owner.dashboard()["pending"]
        assert current["id"] == ref and [r["id"] for r in current["choices"]] == ["separate"]
        assert c.owner.batch([dict(current, choice=dest)], True)[0]["status"] == "blocked"
        box.get_by_role("radio", name="另建").check()
        box.locator("[data-v4=accept]").click()
        expect(box).to_have_count(0)
        info = receipt(c, ref)
        assert info["status"] == "saved" and info["matter_id"] != dest and not info.get("reused")
        print("PASS separate only, true reason on screen, existing destination untouched", cause, flush=True)


def inbox(c):
    """功能名：验收十一号审批联动。适用条件：隔离浏览器持续观察，同一真实助手切换聊天。
    子功能：同名、旧草稿、跨窗口关联、审阅与迟到请求。不适用条件：不由脚本操作日常待批。
    """
    with screen(c.owner) as page:
        page.locator("#rail [data-id=inbox]").click()
        for legacy in (False,True):
            update_matter(c,page,legacy)
        separate_only(c, page)
        exercise_links(c,page)
        for width in (1366,390):
            editing(c,page,width)
        page.set_viewport_size({"width":1366,"height":920})
        who=c.send("memory_status",chat="b")["chat_code"]
        c.send("remember",title="指派取消",content="停用前",chat="b")
        item=next(x for x in c.owner.dashboard()["conversations"] if x["chat_code"]==who)
        expect(page.locator("[data-row]")).to_have_count(1)
        c.owner.local("revoke",dict(sid=item["sid"],expected=item["job"]))
        expect(page.locator("p.pr-problem")).to_contain_text("已停用")
        expect(page.locator("[data-v4=accept]")).to_be_disabled()
        page.locator("[data-v4=deny]").click()
        expect(page.locator("[data-row]")).to_have_count(0)
        page.locator("#rail [data-id=identities]").click()
        box=page.locator("details[data-past]").first
        box.locator("summary").first.click()
        expect(box).to_contain_text("人类修改并批准")
        expect(box).to_contain_text("新正文")
        expect(box).to_contain_text("手写0")
        evidence(c,page,"11-history")


def exercise_links(c,page):
    """功能名：单独改变人物、来源和依据。适用条件：审批窗口一直处于前台。
    子功能：对照不变的申请摘要与已变化的引用、单个和批量点击到达时的再次核验。不适用条件：不模拟 AI 的推理。
    """
    owner=c.owner
    change_mode(c,"full")
    person=c.send("remember",part="person",name="孟夏",caption="校对")["person_id"]
    ref=c.note("原件说明")
    memo=c.note("需要撤回的原件")
    change_mode(c,"ask")
    cid=c.send("remember",part="person_info",person=person,topic="排版",origin="user",basis=[ref])["id"]
    related=c.send("update_memory",target=memo,title="改动正文",content="改动")["id"]
    pending=owner.pending("")
    contact=page.locator(f'[data-row="{cid}"]')
    original=page.locator(f'[data-row="{related}"]')
    expect(contact.locator("[data-placement]")).to_contain_text("孟夏")
    expect(original.locator("[data-before]")).to_contain_text("需要撤回的原件")
    contact.get_by_role("checkbox").check()
    original.get_by_role("checkbox").check()
    change_mode(c,"full")
    c.send("update_memory",operation="rename",target=person,name="孟雨")
    expect(contact.locator("[data-placement]")).to_contain_text("孟雨")
    expect(contact.locator("[data-difference]")).to_contain_text("孟夏")
    expect(contact.get_by_role("checkbox")).not_to_be_checked()
    expect(original.get_by_role("checkbox")).to_be_checked()
    fresh=owner.pending(pending["version"])["pending"]
    assert fresh[0]["stamp"]==pending["pending"][0]["stamp"] and fresh[0]["context"]!=pending["pending"][0]["context"]
    assert owner.batch([pending["pending"][0]],True)[0]["status"]=="blocked"
    c.send("forget",target=memo)
    expect(original.locator("[data-v4=accept]")).to_be_disabled()
    expect(original.locator("[data-before]")).to_be_empty()
    c.send("forget",target=ref)
    expect(contact.locator("[data-sources]")).to_be_empty()
    expect(contact.locator("[data-v4=accept]")).to_be_disabled()
    evidence(c,page,"11-reference-held")
    for item in (cid,related):
        c.send("forget",target=item,pending_only=True)
    expect(page.locator("[data-row]")).to_have_count(0)
    print("Person changed, withdrawn original and basis, only affected selections cleared PASS",flush=True)
    baseline=c.note("撤回依据")
    change_mode(c,"ask")
    first=c.send("remember",title="先提交",content="原文")["id"]
    summary=c.send("reflect",title="提炼",content="根据样例",condition="试用",basis=[baseline])["id"]
    untouched=c.send("remember",title="仍有效",content="正常")["id"]
    change_mode(c,"full")
    snapshot=owner.pending("")["pending"]
    buttons=page.locator("[data-v4=accept]")
    expect(buttons).to_have_count(3)
    receipts=[]
    def late(route):
        """功能名：先改变资料再交付点击。适用条件：仅拦截回环工作台的两次批处理。
        子功能：先后让原稿或引用变化，保存真实服务回执。不适用条件：不修改请求内容或伪造响应。
        """
        body=route.request.post_data_json
        if body.get("command")!="batch":
            return route.continue_()
        if not receipts:
            patch(c,first,content="临时新版本")
        else:
            c.send("forget",target=baseline)
        response=route.fetch()
        receipts.append(response.json())
        route.fulfill(response=response)
    page.route("**/api",late)
    buttons.first.click()
    expect(page.locator(f'[data-row="{first}"]')).to_contain_text("临时新版本")
    assert receipts[0][0]["status"]=="blocked",receipts
    for item in (summary,untouched):
        page.locator(f'[data-row="{item}"]').get_by_role("checkbox").check()
    page.locator("[data-v4=many]").click()
    expect(page.locator(f'[data-row="{untouched}"]')).to_have_count(0)
    page.unroute("**/api",late)
    assert [r["status"] for r in receipts[-1]]==["blocked","saved"],receipts
    assert [receipt(c,item)["status"] for item in [first,summary,untouched]]==["pending","pending","saved"]
    assert owner.batch(snapshot,True)[0]["status"]=="blocked"
    c.send("forget",target=summary,pending_only=True)
    page.locator(f'[data-row="{first}"] [data-v4=accept]').click()
    expect(page.locator("[data-row]")).to_have_count(0)
    assert next(r for r in c.read(query="先提交")["items"] if r["id"]==first)["content"]=="临时新版本"
    print("Single/batch late click rejected, unrelated selected saved, fresh single saved PASS",flush=True)


def editing(c,page,width):
    """功能名：核对编辑期间另一窗口改稿。适用条件：两个可修改的不同申请。
    子功能：验证光标、题文、换行和滚动，保留另一卡选择，核对改范围及取消后的处置。不适用条件：不使用真实浏览器历史。
    """
    owner=c.owner
    change_mode(c,"ask")
    page.set_viewport_size({"width":width,"height":920})
    first,second=[c.send("remember",title=t,content="原文",area="common")["id"] for t in ("第一版","保留原稿")]
    rows=page.locator(".pr-list article")
    expect(rows).to_have_count(2)
    for index in (1,0):
        row=rows.nth(index)
        row.get_by_role("checkbox").check()
        row.locator("summary").filter(has_text="修改后批准").click()
        row.get_by_label("修改标题").fill("手写"+str(index))
        row.get_by_label("修改正文").fill(f"第一行{index}\n\n第三行")
    control=rows.first.get_by_label("修改正文")
    control.evaluate("f=>f.setSelectionRange(1,3)")
    y=control.bounding_box()["y"]
    moved=patch(c,first,content="新正文",area="work",matter="办公室")
    expect(rows.first.locator("[data-draft-conflict]")).to_contain_text("新正文")
    expect(control).to_be_focused()
    assert control.evaluate("f=>[f.selectionStart,f.selectionEnd]")==[1,3]
    assert abs(control.bounding_box()["y"]-y)<5,(y,control.bounding_box()["y"])
    for index in (0,1):
        row=rows.nth(index)
        expect(row.get_by_label("修改标题")).to_have_value("手写"+str(index))
        expect(row.get_by_label("修改正文")).to_have_value(f"第一行{index}\n\n第三行")
    expect(rows.first.get_by_role("checkbox")).not_to_be_checked()
    expect(rows.last.get_by_role("checkbox")).to_be_checked()
    expect(rows.first.locator("[data-v4=accept]")).to_be_disabled()
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    evidence(c,page,"11-editor-"+str(width))
    rows.first.locator("[data-use-latest]").click()
    expect(rows.first.locator("[data-draft-history]")).to_contain_text("新正文")
    rows.first.locator("[data-v4=edit]").click()
    expect(rows).to_have_count(1)
    stored=next(n for n in c.read(query="手写0")["items"] if n["id"]==moved["id"])
    assert stored["content"]=="第一行0\n\n第三行"
    saved=owner.local("draft_history",dict(id=first))
    assert [x["data"]["content"] for x in saved["history"]]==["原文","新正文","第一行0\n\n第三行"]
    assert saved["history"][-1]["actor"]=="edited"
    assert "第三行" not in str(receipt(c,first))
    c.send("forget",target=second,pending_only=True)
    expect(rows).to_have_count(0)
    expect(page.locator("[data-queue-notice]")).to_contain_text("已取消")
    expect(page.locator("[data-unsent] textarea").last).to_have_value(re.compile("手写1"))
    assert not owner.pending()["count"]
    print(width,"cross-window reroute, cursor, retained inputs and final approval PASS",flush=True)
