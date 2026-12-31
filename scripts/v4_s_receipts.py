"""S4 保存与刷新。拦截真实回环 HTTP 应答来断线；不重复投递成功写入。"""
from __future__ import annotations

import os
from playwright.sync_api import expect
from scripts.v4_s_drafts import change_mode, evidence
from scripts.v4_s_views import screen

PAGES={
    "tasks":("task","plans","task_id","[data-tk-detail] h2","[data-tk-new] input[name=title]"),
    "people":("contact","people","person_id","[data-pc-detail] h2","[data-pc-edit] [name=name]"),
    "matters":("organize","matters","matter_id","[data-mt-records] h2","[data-mt-name]"),
}


class Cut:
    def __init__(self, page, section):
        """功能名：设置独立故障点。适用条件：脚本临时浏览器。
        子功能：只截取合成的工作台数据。不适用条件：不访问真实配置和用户资料。
        """
        self.section=section
        self.calls=[]
        self.writes=[]
        self.drop=""
        self.block=False
        self.failures=0
        self.lost=[]
        self.transport=False
        page.route("**/api",self.route)

    def route(self,route):
        """功能名：模拟断线或列表失败。适用条件：仅测试中已打开的回环页面。
        子功能：统计实际写操作，分别在写入前、写入后和重新读取时截断。不适用条件：不伪造成功。
        """
        data=route.request.post_data_json
        name,params=data.get("command"),data.get("input",{})
        if data.get("op")!="instance":
            return route.continue_()
        self.calls.append(name)
        if name==PAGES[self.section][0] and "_send" in params:
            self.writes.append(params["_send"]["ref"])
            fault,self.drop=self.drop,""
            if fault=="before":
                return route.abort()
            if fault=="after":
                response=route.fetch()
                self.lost.append(response.json())
                if self.transport:
                    self.block=True
                return route.abort()
        if self.block and name=="save_status":
            return route.abort()
        if self.failures>0 and self.writes and (name=="agenda" and "since" not in params or name=="directory"
                and params["kind"] in ("people","tree","plans")):
            self.failures-=1
            return route.abort()
        route.continue_()


def fill(pg,section,name,*,save=True):
    """功能名：从实际页面发起或继续编辑新表单。适用条件：合成任务、人物和事项。
    子功能：输入并点到保存前。不适用条件：不通过接口代替页面写入。
    """
    if section=="people":
        pg.locator("[data-pc-new]").click()
        pg.locator("[data-pc-edit] [name=caption]").fill("第二版备注")
        pg.locator("[data-pc-edit] [name=aliases]").fill("夏末\n秋初")
    if section=="matters":
        pg.locator("[data-mt-action=create]").click()
    field=pg.locator(PAGES[section][-1])
    field.fill(name)
    if not save:
        return field
    if section=="matters":
        pg.locator("[data-mt-review]").click()
    selector={"tasks":"[data-tk-new] [type=submit]","people":"[data-pc-save]","matters":"[data-mt-confirm]"}[section]
    button=pg.locator(selector)
    expect(button).to_be_visible()
    return button


def verify(c,section,ref,name,count):
    """功能名：交叉核对唯一保存结果。适用条件：真实宿主已连接测试实例。
    子功能：先按提交号读回执，再从宿主工具逐一查目标和同名数量。不适用条件：不靠页面文字认定已落盘。
    """
    _,kind,field,*_=PAGES[section]
    row=c.owner.local("save_status",dict(page=section,ref=ref))
    assert row["status"]=="saved" and "body" not in row,row
    key=row["result"][field]
    items=c.read(kind=kind,query=name)["items"]
    found=[v["id"] for v in items if v.get("name",v.get("title"))==name]
    assert len(found)==count and key in found,(section,count,key,items)
    return key


def run(c,pg,section):
    """功能名：覆盖三页写入与故障恢复。适用条件：工作台和已连接宿主共享同一个合成人格。
    子功能：重读失败、双击、关窗重开、输入保持、迟到回执、单次重试和同名资料。不适用条件：不使用日常窗口。
    """
    pg.locator("#rail [data-id="+("contacts" if section=="people" else section)+"]").click()
    detail=pg.locator(PAGES[section][3])
    status=pg.locator("[data-save-status]")
    action=Cut(pg,section)
    title,short,another="北窗核对","蓝帆试用","秋天试用"
    button=fill(pg,section,title)
    action.failures=3
    button.evaluate("el=>{el.click();el.click()}")
    expect(status).to_contain_text("已保存。列表还没更新")
    assert len(action.writes)==1
    expect(status.get_by_role("button",name="刷新列表")).to_be_visible()
    assert not status.get_by_text("重试保存").count()
    key=verify(c,section,action.writes[0],title,1)
    evidence(c,pg,"12-"+section+"-confirmed")
    status.get_by_role("button",name="刷新列表").click()
    expect(detail).to_have_text(title)
    assert len(action.writes)==1
    print(section,"double click / saved with 3 failed reads / locate",key[-6:],"PASS",flush=True)
    if section=="tasks":
        pg.locator("[data-tk-stop]").click()
        pg.locator("[data-tk-why]").fill("原安排已撤销")
        action.failures=1
        pg.locator("[data-tk-confirm]").click()
        expect(status).to_contain_text("已取消")
        expect(pg.locator("[data-tk-reopen]")).to_be_visible()
        assert "已保存" not in status.inner_text()
        assert c.read(kind="plans",target=key)["items"][0]["state"]=="cancelled"
    # 用户确实主动再建一条同名资料，按原有规则辨认。
    next_button=fill(pg,section,title)
    prior=len(action.writes)
    action.drop="after"
    next_button.click()
    expect(status).to_contain_text("已保存")
    expect(detail).to_have_text(title)
    assert len(action.writes)==prior+1 and action.lost[-1]["status"]=="saved"
    same=verify(c,section,action.writes[-1],title,1 if section=="matters" else 2)
    assert (key==same)==(section=="matters")
    print(section,"post-commit reply lost, same names compared by actual IDs PASS",flush=True)
    # 服务端明确拒绝保存，三种表单都必须说明未保存并保留可重试内容。
    from unittest.mock import patch
    from lingshu.kernel import Rejected
    failure="拒绝后重试"
    button=fill(pg,section,failure)
    prior=len(action.writes)
    method="_organize" if section=="matters" else "_desk_entry"
    with patch.object(c.owner,method,side_effect=Rejected("busy")):
        button.click()
        expect(status.get_by_role("button",name="重试保存")).to_be_visible()
    expect(status).to_contain_text("这次没有保存")
    msg=action.writes[-1]
    assert c.owner.local("save_status",dict(page=section,ref=msg))["reason"]=="busy"
    assert not c.read(kind=PAGES[section][1],query=failure)["items"]
    status.get_by_role("button",name="重试保存").click()
    expect(detail).to_have_text(failure)
    assert len(action.writes)==prior+2 and action.writes[-2:]==[msg,msg]
    verify(c,section,msg,failure,1)
    print(section,"explicit rejection, input and real receipt reused PASS",flush=True)
    # 原请求在传输途中停止。重开同一工作台，恢复同一次输入与明确的未保存状态。
    button=fill(pg,section,short)
    prior=len(action.writes)
    action.drop="before"
    button.click()
    expect(status).to_contain_text("正在核对保存结果")
    assert len(action.writes)==prior+1
    ref=action.writes[-1]
    pg.reload()
    pg.locator("#rail [data-id="+("contacts" if section=="people" else section)+"]").click()
    retry=status.get_by_role("button",name="重试保存")
    expect(retry).to_be_visible(timeout=13500)
    expect(pg.locator(PAGES[section][-1])).to_have_value(short)
    assert not c.read(kind=PAGES[section][1],query=short)["items"]
    assert c.owner.local("save_status",dict(page=section,ref=ref))["status"]=="not_saved"
    evidence(c,pg,"12-"+section+"-retry")
    retry.click()
    expect(detail).to_have_text(short)
    assert action.writes[-2:]==[ref,ref] and prior+2==len(action.writes)
    verify(c,section,ref,short,1)
    print(section,"interrupted before delivery, reopened form, one explicit retry, same ID",ref[-6:],"PASS",flush=True)
    # 收到成功回执后自动刷新期间，用户写入另一条，不可丢失。
    button=fill(pg,section,another)
    action.failures=2
    button.click()
    expect(status).to_contain_text("正在自动刷新")
    field=fill(pg,section,"下一条仍在编辑",save=False)
    expect(status).to_contain_text("继续编辑的内容已保留")
    expect(field).to_have_value("下一条仍在编辑")
    verify(c,section,action.writes[-1],another,1)
    assert not c.read(kind=PAGES[section][1],query="下一条仍在编辑")["items"]
    print(section,"automatic reload preserves later input PASS",flush=True)


def receipts(c):
    """功能名：两端验收本机保存与核对。适用条件：正在使用临时助手与独立工作台。
    子功能：逐页故障注入、核对原操作号与助手工具读取结果。不适用条件：不执行日常窗口裁决。
    """
    for section in os.getenv("LINGSHU_S_PAGES","tasks people matters").split():
        if not os.getenv("LINGSHU_S_ONLY_GUARD"):
            with screen(c.owner) as pg:
                run(c,pg,section)
        invalidated(c,section)
    if not os.getenv("LINGSHU_S_ONLY_GUARD"):
        position(c)
        offline(c)
    host_receipts(c)


def host_receipts(c):
    """功能名：区分待批、取消和已保存。适用条件：两个真实宿主工具和对应工作台。
    子功能：重放同一请求号与重新查询都不会增加待批，三类各从用户界面确认一项，另取消一项。
    不适用条件：不把持有人保存说成助手提交待批。
    """
    forms={
        "tasks":dict(title="暂列",content="通过后再执行",part="plan",plan={}),
        "people":dict(part="person",name="夏影"),
        "matters":dict(part="matter",name="新草稿"),
    }
    change_mode(c,"ask")
    with screen(c.owner) as pg:
        pg.locator("#rail [data-id=inbox]").click()
        rows=pg.locator(".pr-list article")
        for page,form in forms.items():
            for cancel in (True,False):
                req=page+("-stop" if cancel else "-keep")
                params=dict(form,request_id=req)
                item=c.send("remember",**params)
                ref=item["id"]
                expect(rows).to_have_count(1)
                assert c.send("remember",**params)["id"]==ref
                info=c.send("memory_status",request_id=req)["receipt"]
                assert info["id"]==ref and info["status"]=="pending"
                check="async row=>(await import('/save.js')).outcome(row)"
                assert pg.evaluate(check,info)=="已提交，等待批准。"
                assert c.owner.pending()["count"]==1
                if cancel:
                    c.send("forget",target=ref,pending_only=True)
                    expect(pg.locator("[data-queue-notice]")).to_contain_text("已取消")
                else:
                    rows.locator("[data-v4=accept]").click()
                expect(rows).to_have_count(0)
                status="cancelled" if cancel else "saved"
                after=c.send("memory_status",receipt=ref)["receipt"]
                assert after["status"]==status
                assert pg.evaluate(check,after).startswith("已取消" if cancel else "已保存")
                assert c.send("memory_status",request_id=req)["receipt"]["status"]==status
            print(page,"host replay, one pending, cancel and approve once PASS",flush=True)


def invalidated(c,section):
    """功能名：旧表单因权限变化被拒绝。适用条件：测试中由第二个窗口切换两档。
    子功能：验证保留输入、明确核对新版后再保存一次。不适用条件：不代改日常模式或配置。
    """
    change_mode(c,"full")
    name="校验权限变化"
    with screen(c.owner) as pg:
        pg.locator("#rail [data-id="+("contacts" if section=="people" else section)+"]").click()
        cut=Cut(pg,section)
        submit=fill(pg,section,name)
        pg.wait_for_load_state("networkidle")
        change_mode(c,"ask")
        submit.click()
        panel=pg.locator("[data-save-status]")
        expect(panel).to_contain_text("权限或开关已变化")
        expect(panel).to_contain_text("人类批准")
        assert not cut.writes
        assert not c.read(kind=PAGES[section][1],query=name)["items"]
        panel.get_by_role("button",name="重新核对").click()
        expect(panel).to_contain_text("已核对最新内容")
        field=pg.locator(PAGES[section][-1])
        expect(field).to_have_value(name)
        if section=="matters":
            pg.locator("[data-mt-review]").click()
        submit.click()
        expect(pg.locator(PAGES[section][3])).to_have_text(name)
        assert len(cut.writes)==1
        verify(c,section,cut.writes[0],name,1)
        print(section,"permission changed, draft restored, explicit click only PASS",flush=True)


def position(c):
    """功能名：点按前保存位置已变。适用条件：任务选择已有事项后助手修改了路径。
    子功能：显示旧位置、保留输入并点选核对最新名称，首次提交不写入。不适用条件：不静默改投同名事项。
    """
    change_mode(c,"full")
    key=c.send("remember",part="matter",name="夏日外出")["matter_id"]
    with screen(c.owner) as pg:
        pg.locator("#rail [data-id=tasks]").click()
        btn=fill(pg,"tasks","确认行程")
        pg.locator("[data-tk-new] summary").click()
        pg.locator("[data-tk-new] [name=matter]").select_option(key)
        c.send("update_memory",operation="rename",target=key,name="秋日外出")
        btn.click()
        status=pg.locator("[data-save-status]")
        expect(status).to_contain_text("夏日外出")
        assert not c.read(kind="plans",query="确认行程")["items"]
        status.get_by_role("button",name="重新核对").click()
        expect(status).to_contain_text("已核对最新内容")
        expect(pg.locator("[data-tk-new] [name=matter] option:checked")).to_have_text("秋日外出")
        expect(pg.locator("[data-tk-new] [name=title]")).to_have_value("确认行程")
        btn.click()
        expect(pg.locator("[data-tk-detail]")).to_contain_text("秋日外出")
        assert len(c.read(kind="plans",query="确认行程")["items"])==1
    print("changed location, previous and current labels, confirm once PASS",flush=True)


def offline(c):
    """功能名：核对中连接持续不可用。适用条件：本机写入已确认后暂时不能读取回执。
    子功能：等待自动检查结束，手动只读检查和重启服务均不产生第二条。不适用条件：不篡改正式保存响应内容。
    """
    section="tasks"
    name="长时间核对"
    with screen(c.owner) as pg:
        pg.locator("#rail [data-id=tasks]").click()
        cut=Cut(pg,section)
        button=fill(pg,section,name)
        cut.drop="after"
        cut.transport=True
        button.click()
        panel=pg.locator("[data-save-status]")
        expect(panel).to_contain_text("暂时无法核对",timeout=14500)
        expect(button).to_be_disabled()
        assert not panel.get_by_text("重试保存").count() and len(cut.writes)==1
        expect(pg.locator(PAGES[section][-1])).to_have_value(name)
        evidence(c,pg,"12-delayed")
        cut.block=False
        panel.get_by_role("button",name="重新核对").click()
        expect(pg.locator(PAGES[section][3])).to_have_text(name)
        assert len(cut.writes)==1
        ref=cut.writes[-1]
    with screen(c.owner) as pg:
        pg.locator("#rail [data-id=tasks]").click()
        expect(pg.locator("[data-save-status]")).to_contain_text("上次操作已保存")
        pg.locator("[data-save-status]").get_by_role("button",name="查看结果").click()
        expect(pg.locator(PAGES[section][3])).to_have_text(name)
        verify(c,section,ref,name,1)
    print("lost response + long unavailability + fresh browser checks same receipt PASS",flush=True)
