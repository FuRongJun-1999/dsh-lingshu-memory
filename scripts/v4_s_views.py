"""S3 本机界面与旧受管只读入口。使用临时人造数据，不使用任何外部网站。"""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

from playwright.sync_api import sync_playwright, expect

from lingshu.adapters.journal import FileStore
from lingshu.adapters.local_authority import LocalAuthority
from lingshu.adapters.records import Records
from lingshu.kernel import Scope
from lingshu.studio.server import Studio
from lingshu.studio.session import Session
from lingshu.studio.unified import UnifiedDesk
from scripts.v4_qa import CPU_BROWSER


@contextmanager
def screen(item, *, backup_request=None):
    """功能名：只打开临时工作台。适用条件：验收脚本创建的测试实例或旧版原入口。
    子功能：使用产品 HTTP 服务、回环浏览器和临时助手位置。不适用条件：不打开用户主页或写入日常配置。
    """
    with TemporaryDirectory() as tmp, ExitStack() as stack:
        home=Path(tmp)
        binary = os.environ.get("PLAYWRIGHT_BROWSERS_PATH",str(Path(os.environ["LOCALAPPDATA"])/"ms-playwright"))
        stack.enter_context(patch.dict(os.environ,{"PLAYWRIGHT_BROWSERS_PATH":binary,"LOCALAPPDATA":tmp,"USERPROFILE":tmp,"HOME":tmp,
            "CODEX_HOME":str(home/".codex"),"DSH_HOME":str(home/".dsh")}))
        session=item if isinstance(item,UnifiedDesk) else Session(item.store,persona=item)
        if backup_request is not None:
            session.backup_request=backup_request
        server=stack.enter_context(Studio(session))
        thread=Thread(target=server.serve_forever,daemon=True)
        thread.start()
        stack.callback(thread.join,6)
        stack.callback(server.shutdown)
        browser=stack.enter_context(sync_playwright()).chromium.launch(args=CPU_BROWSER)
        stack.callback(browser.close)
        page=browser.new_page(viewport={"width":1360,"height":920},locale="zh-CN")
        errors=[]
        page.on("pageerror",lambda err:(errors.append(str(err)), print("SCRIPT",err,err.stack[:390],flush=True)))
        page.route("**/*",lambda route:route.continue_() if route.request.url.startswith(server.origin+"/") else route.abort())
        page.set_default_timeout(9500)
        page.goto(server.origin+"/"+("#"+server.secret if isinstance(item,UnifiedDesk) else ""))
        yield page
        assert not errors,errors


def legacy(base):
    """功能名：实测旧版已授权 AI 原件。适用条件：旧工作台的合成持有人、独立 AI 主体及本人授权会话。
    子功能：测试未授权、已授权、换版撤销和清屏，拒绝越界或写入。不适用条件：不更换当前用户的授权。
    """
    home,key=base/"account",base/"holder.key"
    home.mkdir()
    holder=LocalAuthority(home,"demo","lin",key,mode="new")
    rows=[]
    for sid,subject,actor in (("desk","lin","lin"),("agent","fin","fin"),("other","private","private"),
                              ("owner-read","fin","lin")):
        rows.append(dict(session=sid,subject=subject,operator=actor,subject_kind="human" if subject=="lin" else "ai",
            operator_kind="human" if actor=="lin" else "ai",maintain=False,
            grants={"session:"+sid:["write"],"self:"+subject:["write"] if actor==subject else []}))
    holder.confirm(holder.preview(None,dict(rows=rows[:3],retire=[]))[0],None)
    session=Session(FileStore(base/"journal", Scope("personal","lin"),create=True))

    def desk():
        """功能名：重新绑定已授权人。适用条件：当前权限版本。
        子功能：使用旧版同一持有人入口。不适用条件：不复用旧窗口票据。
        """
        return UnifiedDesk(session,Records(home,"demo","lin","desk"),key,edit=True)

    def request(window,**body):
        """功能名：直接核验授权拒绝。适用条件：临时工作台测试。
        子功能：检查服务端只返回空白错误。不适用条件：不伪造授权。
        """
        return window.request_json(json.dumps(body).encode())

    for sid,subject,name in (("agent","fin","可查看展馆"),("other","private","不可查看展馆")):
        Records(home,"demo",subject,sid).submit("add",scope="self:"+subject,token="demo",
                                              title=name,content="合成资料",part="diary")
    before=desk()
    err,raw=request(before,op="open",source="ai")
    assert err is None and json.loads(raw)["unavailable"] and b"fin" not in raw and b"count" not in raw
    stamp=holder.state()["stamp"]
    holder.confirm(holder.preview(stamp,dict(rows=rows,retire=[]))[0],stamp)
    assert not request(before,op="open",source="ai")[1]
    chosen=desk()
    for action,args in (("search",dict(query="展馆",scope="self:private")),("propose",{}),("decide",{})):
        err,data=request(chosen,op="open",source="ai")
        assert not err,err
        ticket=json.loads(data)["ticket"]
        reason,data=request(chosen,op=action,ticket=ticket,source="ai",params=args)
        assert reason=="access" and not data
    with screen(chosen) as page:
        page.get_by_role("button",name="查看已授权的 AI 记录",exact=True).click()
        expect(page.locator("#identity")).to_contain_text("fin")
        expect(page.locator("#create")).to_be_hidden()
        page.get_by_label("检索词").fill("展馆")
        page.get_by_role("button",name="查找",exact=True).click()
        page.locator("#hits .row").click()
        expect(page.locator("#detail")).to_contain_text("合成资料")
        assert "不可查看展馆" not in page.locator("body").inner_text()
        stamp=holder.state()["stamp"]
        holder.confirm(holder.preview(stamp,dict(rows=rows[:3],retire=["owner-read"]))[0],stamp)
        expect(page.locator("#status")).to_contain_text("授权已失效")
        assert "合成资料" not in page.locator("body").inner_text() and not page.locator("#hits .row").count()
    err,raw=request(desk(),op="open",source="ai")
    assert not err and json.loads(raw)["unavailable"] and b"count" not in raw
    print("Legacy assigned human reader only, no count or title on revoke, no write PASS",flush=True)


def views(c):
    """功能名：从真实助手写入后按三个维度查看。适用条件：两聊天和两个事项的新测试人格。
    子功能：按原作者、聊天、事项筛选，原工作台核实只读范围与撤权。不适用条件：不扩大跨会话自动联想。
    """
    c.write("北馆日程","周一见",matter="展览")
    c.write("书架摆放","门口",matter="读书会")
    shared = dict(chat="b", matter="展览", title="新展说明", content="周三")
    c.send("remember", **shared, want="collaboration")
    c.send("remember", **shared, cross=True, want="reason")
    assert c.send("remember", **shared, cross=True, reason="补充策展聊天的展览日期")["status"] == "saved"
    a=c.send("memory_status")["chat_code"]
    b=c.send("memory_status",chat="b")["chat_code"]
    assert a!=b
    with screen(c.owner) as page:
        page.locator("#rail [data-id=identities]").click()
        pick=page.get_by_label("按会话筛选")
        box=page.locator(".pr-history")
        pick.select_option(a)
        expect(box).to_contain_text("北馆日程")
        expect(box).not_to_contain_text("新展说明")
        page.get_by_label("按事项筛选").select_option(label="读书会")
        expect(box).to_contain_text("书架摆放")
        expect(box).not_to_contain_text("北馆日程")
        pick.select_option(b)
        expect(page.locator("[data-selected-scope]")).to_contain_text("0 条")
        page.get_by_role("button",name="清除筛选").click()
        expect(box).to_contain_text("新展说明")
        data=c.owner.dashboard()
        job=next(row["job"] for row in data["conversations"] if row["chat_code"]==a)
        page.get_by_label("按工作筛选").select_option(job)
        expect(box).to_contain_text("书架摆放")
        expect(box).not_to_contain_text("新展说明")
    with TemporaryDirectory() as tmp:
        legacy(Path(tmp))
    assert c.send("memory_status")["mode"]=="full"
    assert not c.read(query="不可查看展馆",cross=True)["items"]
    print("Current work, chat, matter, empty intersection, same permissions PASS",flush=True)
