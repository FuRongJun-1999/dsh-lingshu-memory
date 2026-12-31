"""S3 资源管理器无参数启动到真实宿主回执。只使用临时 Windows 个人目录和空白客户端。"""
from __future__ import annotations

from argparse import ArgumentParser, Namespace
import asyncio
from contextlib import ExitStack
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from playwright.sync_api import sync_playwright, expect

from scripts.v11_codex import application, current, responder, turn
from scripts.v11_shell import launch
from scripts.v4_qa import CPU_BROWSER
from scripts.v4_s_registry import Host, NAME, serve
from scripts.v4_s_plugins import START, fixture, invoke, operation


def screen(browser,url):
    """功能名：验证首次打开。适用条件：发行程序实际发出的回环地址。
    子功能：屏蔽剪贴板、记录点击与输入次数，核对初始批准模式。不适用条件：不使用真实默认浏览器或注入产品配置。
    """
    page=browser.new_page()
    page.set_default_timeout(18000)
    page.add_init_script("""Object.defineProperty(navigator,'clipboard',{value:undefined});
       window.activity=[];
       for(const name of ['input','change','paste','copy','click'])
         document.addEventListener(name,()=>window.activity.push(name),true);
    """)
    page.goto(url)
    expect(page.locator('[data-v4=ask]')).to_be_disabled()
    return page


def initialize(ctx,folder):
    """功能名：通过宿主自建新 profile。适用条件：Windows Shell 刚刚生成的测试目录。
    子功能：只在命名的空白目录加入独立无关条目，不预置灵枢。不适用条件：不接收外部环境。
    """
    ctx.home=folder
    ctx.env.update(DSH_HOME=str(folder))
    ctx.directory=folder/"profiles"/ctx.profile
    ctx.folder=ctx.directory/"node_modules"/NAME
    assert not ctx.directory.exists()
    ctx.run(["--input-type=module","-e","""
import {createRequire} from 'node:module'
const load=createRequire(process.argv[1]);
load('@deepseek-ai/dsh-app-boot').initProfile(process.argv[2],[]);
""",ctx.cli,ctx.directory])
    ctx.original=(ctx.directory/"cordis.patch.yml").read_bytes()
    fixture(ctx)


def connect(page,name,title):
    """功能名：从界面点选唯一入口。适用条件：已核对初始状态。
    子功能：两次连续点击不得挂载两次，接入前不能显示已连接。不适用条件：不替用户填参数或授权。
    """
    key=page.get_by_role("button",name="连接 "+name+title,exact=True)
    key.evaluate("el=>{el.click();el.click()}")
    expect(page.get_by_role("button",name="✓ "+name+" 已设置"+title,exact=True)).to_be_disabled()
    assert page.evaluate("window.activity")==["click"]
    assert not page.get_by_role("button",name="✓ "+name+" 已连接"+title,exact=True).count()


def detach(page,name,title,patch,original):
    """功能名：从同一工作台断开。适用条件：对应目标已实际成功回应。
    子功能：确认自动刷新、单次断开并比较原文件字节。不适用条件：不移除宿主其他入口。
    """
    expect(page.get_by_role("button",name="✓ "+name+" 已连接"+title,exact=True)).to_be_disabled()
    page.locator("#rail [data-id=connect]").click()
    page.once("dialog", lambda dialog:dialog.accept())
    page.get_by_role("button", name="断开 "+name+title,exact=True).click()
    expect(page.get_by_role("button",name="连接 "+name+title,exact=True)).to_be_enabled()
    assert (patch.read_bytes() if patch.exists() else b"")==original
    page.close()


def desktop_approval(ctx,browser,url):
    """功能名：核对桌面版的联系人写入和本机审批。适用条件：空白隔离实例与桌面直连。
    子功能：从宿主发起原件，核对批准前后的人物和出处。不适用条件：不代批任何真实资料，不操作旧版插件的审批页。
    """
    from scripts.v4_association import approve

    assert ctx.profile=="desktop" and url.startswith("http://127.0.0.1:")
    sample="张伟是我的大学同学，他喜欢摄影。"
    row=invoke(ctx,"remember",title="同学爱好",content=sample,area="common")
    assert row["status"]=="pending"
    assert not invoke(ctx,"recall",kind="people")["items"]
    review=screen(browser,url)
    approve(review,sample)
    review.close()
    people=invoke(ctx,"recall",kind="people",query="张伟")["items"]
    assert len(people)==1 and "张伟" in json.dumps(people,ensure_ascii=False)
    item,=invoke(ctx,"recall",query="同学爱好")["items"]
    assert item["content"]==sample and invoke(ctx,"memory_status")["mode"]=="ask"
    print("PASS desktop direct, loopback approval once, one person, exact original, ask",flush=True)


def dsh(args,folder,home,url,browser,profile,alternate=False,multiple=False,registry=None):
    """功能名：直接接入 DSH。适用条件：桌面、网页、自定义或同目录多入口。
    子功能：对比未选 profile、受管段和重开后的工具状态。不适用条件：不调用 DSH 模型或使用版本豁免。
    """
    work=folder/("cli"+profile)
    work.mkdir()
    ctx=Host(work,args.node,args.dsh,args.pnpm,registry or Namespace(server_port=0),profile)
    place=home/("dsh-home" if alternate else ".dsh")
    initialize(ctx,place)
    if registry:
        operation(ctx,"add",START)
        manifest=ctx.directory/"package.json"
        maintained=manifest.read_bytes()
    other=None
    if multiple:
        additional=work/"second"
        additional.mkdir()
        sibling=Host(additional,args.node,args.dsh,args.pnpm,Namespace(server_port=0),"web")
        initialize(sibling,place)
        other=sibling.directory/"cordis.patch.yml"
    label=("用户目录" if alternate else "")+{"web":"网页版","desktop":"桌面版"}.get(profile,"独立入口 "+profile)
    title="（"+label+"）"
    page=screen(browser,url)
    if other:
        expect(page.get_by_role("button",name="连接 DSH（网页版）",exact=True)).to_be_enabled()
    patch=ctx.directory/"cordis.patch.yml"
    if registry:
        expect(page.locator("[data-assistant=dsh]")).to_contain_text("保留原插件和资料")
        assert manifest.read_bytes()==maintained
    connect(page,"DSH",title)
    saved=patch.read_bytes()
    assert saved.count(b'lingshu-mcp"')==1 and b's111-existing-service' in saved
    assert not (place/"cordis.patch.yml").exists()
    if other:
        assert other.read_bytes()==sibling.original
    status=invoke(ctx,"memory_status")
    assert status["mode"]=="ask" and status["task"].startswith("DSH") and not status["paused"]
    if multiple:
        desktop_approval(ctx,browser,url)
    assert patch.read_bytes()==saved
    detach(page,"DSH",title,patch,ctx.original)
    assert not (place/"cordis.patch.yml").exists()
    if registry:
        assert manifest.read_bytes()==maintained and ctx.installed()==START
        print("Original plugin", START, "declaration, explicit alternative and reversible direct link PASS",flush=True)
    if other:
        assert other.read_bytes()==sibling.original
    print(ctx.version,label,"multi" if multiple else "single","Shell, 1 click, response, disconnect PASS",flush=True)


async def standard(exe,root,persona):
    """功能名：通用 stdio 重连。适用条件：空白 Codex 已断开，使用测试人格。
    子功能：独立标准客户端验证七工具和同一权限。不适用条件：不导入旧内容或模拟专用宿主。
    """
    from mcp.client.session import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client
    params=StdioServerParameters(command=str(exe),args=["--instance",str(root)])
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        names={tool.name for tool in (await client.list_tools()).tools}
        assert names=={"identity","memory_status","recall","reflect","remember","update_memory","forget"}
        result=await client.call_tool("memory_status",{})
        state=json.loads(result.content[0].text)
        assert not result.is_error and state["mode"]=="ask" and state["persona"]==persona
    print("Generic stdio seven tools PASS",flush=True)


def codex(args,home,url,browser):
    """功能名：独立 Codex 用户接入。适用条件：没有灵枢配置且有其他已禁用服务。
    子功能：检查一次点击、真实线程状态和可逆原文。不适用条件：不读取本机登录或启动模型。
    """
    path=home/".codex/config.toml"
    path.parent.mkdir()
    original=b'[mcp_servers.other]\nenabled = false\ncommand = "synthetic-never-run"\n'
    path.write_bytes(original)
    page=screen(browser,url)
    connect(page,"Codex","")
    with responder() as local:
        with application(home,args.codex,local) as (call,events):
            tid=current(home,call)
            status=turn(call,events,local,tid)
            assert status["mode"]=="ask" and not status["paused"]
            result=call("mcpServer/tool/call",threadId=tid,server="lingshu",tool="remember",
                        arguments=dict(title="我的工作",content="原聊天保留草稿",area="session"))
            draft=json.loads(result["content"][0]["text"])
            assert draft["status"]=="pending", draft
        with application(home,args.codex,local) as (call,events):
            again=turn(call,events,local,current(home,call,tid))
            assert all(again[k]==status[k] for k in ("persona","chat_code","mode","task","paused"))
            reply=call("mcpServer/tool/call",threadId=tid,server="lingshu",
                       tool="memory_status",arguments={"receipt":draft["id"]})
            assert not reply.get("isError") and "pending" in reply["content"][0]["text"]
            second=turn(call,events,local,current(home,call))
            assert second["chat_code"]!=status["chat_code"]
        detach(page,"Codex","",path,original)
        with application(home,args.codex,local) as (call,_):
            reopened=call("thread/resume", threadId=tid, cwd=str(home),approvalPolicy="never",sandbox="read-only")
            assert reopened["thread"]["id"]==tid
            tools=call("mcpServerStatus/list",threadId=tid,detail="full")["data"]
            assert not [row for row in tools if row["name"]=="lingshu"]
        print("Codex resume, same prompt distinct new thread, pending retained, no access after disconnect PASS",flush=True)
    print("Codex Shell 1 click -> 7 -> status -> disconnect PASS",flush=True)
    return status["persona"]


def main():
    """功能名：顺序运行 Windows 接入。适用条件：维护者提供同一份已校验的本机交付包。
    子功能：每条路径独立 Shell 进程和用户目录。不适用条件：不打开现有用户配置或联机。
    """
    parser=ArgumentParser(description=__doc__)
    for name in ("node","dsh","pnpm","prior","candidate","codex","bundle"):
        parser.add_argument("--"+name,required=True,type=Path)
    args=parser.parse_args()
    with TemporaryDirectory(prefix="S direct ") as tmp:
        folder=Path(tmp)
        with ZipFile(args.bundle.parent/(args.bundle.name+".zip")) as z:
            z.extractall(folder)
        exe=folder/args.bundle.name/"lingshu-mcp.exe"
        with ExitStack() as stack:
            browser=stack.enter_context(sync_playwright()).chromium.launch(args=CPU_BROWSER)
            stack.callback(browser.close)
            version=json.loads((args.dsh/"node_modules/@deepseek-ai/dsh/package.json").read_bytes())["version"]
            with launch(exe,folder) as (url,home):
                if version=="0.4.0-rc.2":
                    dsh(args,folder,home,url,browser,"desktop",multiple=True)
                else:
                    dsh(args,folder,home,url,browser,"web",alternate=version.startswith("0.3."))
            if version=="0.3.0-rc.5":
                with serve(args.prior,args.candidate) as registry,launch(exe,folder) as (url,home):
                    dsh(args,folder,home,url,browser,"desktop",registry=registry)
            if version=="0.4.1-alpha.1":
                with launch(exe,folder) as (url,home):
                    dsh(args,folder,home,url,browser,"custom-1",alternate=True)
                with launch(exe,folder) as (url,home):
                    dsh(args,folder,home,url,browser,"desktop")
                with launch(exe,folder) as (url,home):
                    person=codex(args,home,url,browser)
                    # 同步浏览器事件循环退出后才能启动标准异步 stdio。
                    stack.close()
                    asyncio.run(standard(exe,home/"AppData/Local/Lingshu/default",person))


if __name__=="__main__":
    main()
