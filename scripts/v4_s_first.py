"""S5.1 从无参数完整包开始，空白 DSH 与 Codex 按钮接入、交接和隔离。"""
from __future__ import annotations

import argparse
import json
import os
from contextlib import ExitStack
from hashlib import sha256
from http.server import ThreadingHTTPServer
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory
from threading import Thread
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

from scripts.persona_ui import navigate
from scripts.v4_association import CUE, TITLE, approve, check
from scripts.v4_dsh import LocalReply
from scripts.v4_dsh_web import web_page
from scripts.v4_qa import CPU_BROWSER, click_assistant, dsh_env
from scripts.v11_codex import application, current, responder, turn as codex_turn
from scripts.v11_dsh import turn
from scripts.v11_shell import shell_pair


def dsh(opts, folder, browser, home, sample, phase):
    """功能名：在 DSH 网页保存或重查。适用条件：由工作台完成连接的合成用户。
    子功能：首轮记录，重开按原文核对，确认新人格没有旧原件或自动联想。不适用条件：不以问句推断模型会采纳。
    """
    launch = [opts.node, opts.dsh / "node_modules/@deepseek-ai/dsh/lib/bin.js"]
    with ThreadingHTTPServer(("127.0.0.1", 0), LocalReply) as host, ExitStack() as stack:
        thread = Thread(target=host.serve_forever, daemon=True)
        thread.start()
        stack.callback(thread.join, 5)
        stack.callback(host.shutdown)
        place = folder / ("dsh-" + phase)
        place.mkdir()
        env = dsh_env(place, opts.node, host.server_port)
        env.update(DSH_HOME=str(home / ".dsh"), USERPROFILE=str(home), HOME=str(home))
        results = []
        host.observe = results.append
        operation = (("remember", dict(title=TITLE, content=sample, part="diary", area="common"))
                     if phase=="new" else ("recall", dict(query=CUE,cross=True)))
        steps = [("memory_status", {}), operation, (None, "完成交接检查")]
        with web_page(launch,env,folder,browser,restart=phase!="new") as page:
            status, row = turn(page,host,lambda replies:steps[len(replies)],text=CUE)
            assert status["mode"]=="ask" and not status["paused"]
            if phase=="new":
                assert row["status"]=="pending"
            else:
                check(results,sample,CUE,phase=="resume","DSH "+phase)
                assert [item["content"] for item in row["items"]]==([sample] if phase=="resume" else [])
            return status


def codex(opts, home, sample, phase):
    """功能名：在真实 Codex 读取前一端的成果。适用条件：空白配置由同一工作台生成。
    子功能：核对加载的七工具、状态、同库原件和新库隔离。不适用条件：不持有实际用户线程或配置。
    """
    with responder() as host, application(home,opts.codex,host) as (invoke,messages):
        thread=current(home,invoke)
        status=codex_turn(invoke,messages,host,thread,text=CUE)
        assert status["mode"]=="ask" and not status["paused"]
        response=invoke("mcpServer/tool/call",threadId=thread,server="lingshu",tool="recall",
                        arguments=dict(query=CUE,cross=True))
        assert not response["isError"]
        rows=json.loads(response["content"][0]["text"])["items"]
        assert [e["content"] for e in rows]==([] if phase=="separate" else [sample])
        return status


def separate(page):
    """功能名：按目录新建独立人格并切换两个助手。适用条件：唯一用户输入是合成人格名。
    子功能：预览、确认、核对窗口编号和两个切换确认。不适用条件：不把助手配置从其他目录复制过来。
    """
    held=[]

    def defer_list(route):
        """功能名：延迟第一次目录响应。适用条件：临时工作台刚打开管理页。
        子功能：复现列表尚未显示时已能点击新建的场景。不适用条件：不改变接口结果。
        """
        call=route.request.post_data_json
        if call.get("command")=="personas" and call.get("input",{}).get("action")=="list" and not held:
            held.append(route)
        else:
            route.continue_()

    page.route("**/api",defer_list)
    with page.expect_request(lambda r:r.method=="POST" and r.url.endswith("/api") and
                             r.post_data_json.get("command")=="personas" and
                             r.post_data_json.get("input",{}).get("action")=="list"):
        navigate(page,"directory")
    page.locator("[data-pm=new]").click()
    assert len(held)==1
    held[0].continue_()
    page.unroute("**/api",defer_list)
    field=page.locator("[data-pm-name]")
    expect(field).to_be_visible(timeout=5200)
    field.fill("临时小舟")
    print("PASS first click on create while the directory was still loading",flush=True)
    page.locator("[data-pm=preview]").click()
    expect(page.locator("[data-pm-review]")).to_contain_text("我是临时小舟")
    page.locator("[data-pm=create]").click()
    rows=page.locator(".pm-table tr[data-member]")
    expect(rows).to_have_count(2)
    active=page.locator(".pm-table tr[aria-current=true]")
    expect(active).to_contain_text("临时小舟")
    target=active.get_attribute("data-member")
    expect(page.locator("#rail .workspace")).to_contain_text(target[-6:])
    active.locator("[data-id=connect]").click()
    for title in ("DSH","Codex"):
        page.once("dialog",lambda d:d.accept())
        page.get_by_role("button",name="切换 "+title+" 连接",exact=True).click()
        expect(page.locator("[data-assistant="+title.lower()+"]")).to_have_attribute("data-state","ready")
    return target


def feedback_build(page, exe, host):
    """功能名：从接入后的工作台核对版本。适用条件：已收到相应助手的状态回执。
    子功能：与独立解压的清单摘要和当前版本逐字比对，确认反馈入口提醒脱敏。不适用条件：不向外部发送反馈。
    """
    from lingshu.adapters.release import VERSION
    build = sha256((exe.parent / "_internal/bundle.json").read_bytes()).hexdigest()[:12]
    output = os.getenv("PERSONA_UI_OUTPUT")
    if output and host == "Codex":
        page.set_viewport_size(dict(width=1366, height=1180))
    about = page.locator(".about-build")
    expect(about.locator("summary")).to_contain_text(VERSION)
    about.locator("summary").click()
    expect(about.locator("b")).to_have_text("构建 " + build)
    expect(about.locator("p")).to_contain_text("不要附上个人资料或连接信息")
    expect(about.locator("b")).to_be_visible()
    if output and host == "Codex":
        expect(page.locator("#rail .brand")).to_be_in_viewport(ratio=1)
        expect(page.locator("[data-v4=ask]")).to_be_disabled()
        expect(about.locator("b")).to_be_in_viewport()
        page.screenshot(path=str(Path(output) / "first-build-1366.png"))
    about.locator("summary").click()
    print("PASS", host, "feedback", VERSION, build, "with privacy prompt", flush=True)


def execute(opts,folder,browser,exe):
    """功能名：串联两个宿主和两次启动。适用条件：临时目录刚解压的 Windows 正式候选。
    子功能：剪贴板不可用时接入，记录实际输入次数及工作台发出的反馈。不适用条件：不作为真人操作时间。
    """
    sample="读书会下雨改在一楼大厅集合，桌号"+token_hex(4)
    with shell_pair(exe,folder) as start:
        with start() as (url,home,_):
            assert not (home/".dsh").exists() and not (home/".codex").exists()
            page=browser.new_page()
            click_assistant(page,url,"DSH")
            state=dsh(opts,folder,browser,home,sample,"new")
            who=state["persona"]
            expect(page.locator("#rail .workspace")).to_contain_text(who[-6:])
            expect(page.locator("[data-assistant=dsh]")).to_contain_text("已连接")
            feedback_build(page, exe, "DSH")
            approve(page,sample)
            page.close()
            page=browser.new_page()
            click_assistant(page,url,"Codex")
            seen=codex(opts,home,sample,"new")
            assert seen["persona"]==who and seen["chat_code"]!=state["chat_code"]
            expect(page.locator("[data-assistant=codex]")).to_contain_text("已连接")
            feedback_build(page, exe, "Codex")
            page.close()
            print("PASS original: DSH first request, one approval, Codex same instance, different chats",flush=True)
        with start() as (url,home,_):
            page=browser.new_page()
            page.goto(url)
            expect(page.locator("#rail .workspace")).to_contain_text(who[-6:])
            assert dsh(opts,folder,browser,home,sample,"resume")["persona"]==who
            assert codex(opts,home,sample,"resume")["persona"]==who
            other=separate(page)
            assert who!=other
            assert dsh(opts,folder,browser,home,sample,"separate")["persona"]==other
            assert codex(opts,home,sample,"separate")["persona"]==other
            page.close()
        print("PASS restart, shared original, second persona created and both hosts switched via UI, no prior data",flush=True)


def main():
    """功能名：启动首次使用全流程验收。适用条件：提供已校验包和三个外部宿主程序路径。
    子功能：隔离启动器、助手和浏览器。不适用条件：不下载程序或写入默认用户资料。
    """
    if not __debug__ or os.environ.get("CUDA_VISIBLE_DEVICES")!="-1":
        raise SystemExit("保留 GPU 屏蔽和断言")
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("zip","node","dsh","codex"):
        parser.add_argument(name,type=Path)
    opts=parser.parse_args()
    print("First-run ZIP",sha256(opts.zip.read_bytes()).hexdigest())
    with TemporaryDirectory(prefix="S5 First ") as tmp, sync_playwright() as pw:
        folder=Path(tmp)
        with ZipFile(opts.zip) as archive:
            archive.extractall(folder)
        guide = (folder/opts.zip.stem/"先读我.txt").read_text("utf-8-sig")
        for cue in ("进入练习", "创建新人格", "打开新聊天", "连接 DSH", "连接 Codex",
                    "旧勾选会清除", "当前页面", "只批准最终版一次", "恢复完整程序"):
            assert cue in guide, cue
        assert "修改和勾选仍留在原处" not in guide
        print("PASS offline first steps, isolated assistant, stale selection, pending edits and repair",flush=True)
        browser=pw.chromium.launch(args=CPU_BROWSER)
        try:
            execute(opts,folder,browser,folder/opts.zip.stem/"lingshu-mcp.exe")
        finally:
            browser.close()


if __name__=="__main__":
    main()
