"""双端观察首个回答请求，固定协议应答。只用一次性目录和合成资料。"""

import argparse
from contextlib import contextmanager, ExitStack
import hashlib
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
from shutil import copyfile
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic
from unittest.mock import patch
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

from lingshu.adapters.instance import open_instance
from lingshu.desktop import LocalStudio
from lingshu.persona import Persona
from scripts.v4_dsh import LocalReply
from scripts.v4_dsh_web import web_page
from scripts.v4_qa import CPU_BROWSER, click_assistant, dsh_env, trial_studio
from scripts.v11_codex import application, current, responder
from scripts.v11_codex import turn as codex_turn
from scripts.v11_dsh import turn as dsh_turn
from scripts.v4_s_lookup import PROMPT, SAMPLES, SEED, checked

TITLE = "读书会雨天约定"
CUE = "明天读书会碰上下雨，大家在哪里集合？"
ALIAS = "听说明天有降雨。"
NEGATED = "今天不会下雨。"
REPEAT = "读书会的雨天约定再核对一下"
QUIET = "今天适合练书法吗？"
OPT_OUT = "不要查记忆，读书会雨天怎么办？"
PERSONAL = "茶馆的风筝放在哪里？"
COFFEE = "想喝咖啡，怎么选？"
STROLL = "散步时看到了西湖。"
TRIP = "从西湖坐船回来，路过一家咖啡店"
BASE = "ca9a04a64947433f7c54d35bf6705933ffe6edd5e5bc5f739fb7d98c93cfa984"


@contextmanager
def launch(args):
    """功能名：在空白入口测试。适用条件：受信源码或已核对的解压包，已禁用 GPU。
    子功能：一次仅开一套助手和工作台，空配置开始，结束后回收。不适用条件：不联网、不模拟推理。
    """
    if not __debug__ or os.environ.get("CUDA_VISIBLE_DEVICES") != "-1":
        raise SystemExit("需要启用断言并禁用 GPU")
    with TemporaryDirectory(prefix="LS association ") as tmp, ExitStack() as stack:
        folder = Path(tmp)
        browser = stack.enter_context(sync_playwright()).chromium.launch(args=CPU_BROWSER)
        stack.callback(browser.close)
        if args.zip:
            digest = hashlib.sha256(args.zip.read_bytes()).hexdigest()
            assert (digest == BASE) == args.baseline
            print("ZIP", digest)
            with ZipFile(args.zip) as archive:
                archive.extractall(folder)
            exe = folder / args.zip.stem / "lingshu-mcp.exe"
            url, home = stack.enter_context(trial_studio(exe, folder))
        else:
            assert not args.baseline
            home = folder / "profile"
            stack.enter_context(patch.dict(os.environ, {
                "CODEX_HOME": str(home / ".codex"), "DSH_HOME": str(home / ".dsh"),
                "LOCALAPPDATA": str(home),
            }))
            studio = LocalStudio()
            url = studio.start("new_instance", home / "Lingshu/default")
            stack.callback(studio.stop)
        if args.codex:
            local = home / "OpenAI/Codex/bin/0123456789abcd/codex.exe"
            local.parent.mkdir(parents=True)
            copyfile(args.codex, local)
        page = browser.new_page()
        click_assistant(page, url, "Codex" if args.codex else "DSH")
        if args.codex and not args.baseline:
            page.get_by_role("button", name="允许自动联想", exact=True).click()
            expect(page.get_by_role("button", name="停止自动联想", exact=True)).to_be_enabled()
            assert page.evaluate("window.setupActions") == ["click", "click"]
        sample = "集合地点改到一楼大厅，签到桌编号为" + secrets.token_hex(4)
        yield folder, home, browser, page, sample


def approve(page, sample):
    """功能名：确认测试库的合成申请。适用条件：仅有一笔待批且内容匹配。
    子功能：实点并等候待批消失。不适用条件：不操作用户工作台。
    """
    page.locator("#rail [data-id=inbox]").click()
    expect(page.locator(".pr-card")).to_contain_text(sample)
    page.locator(".pr-card").filter(has_text=sample).locator("[data-v4=accept]").click()
    expect(page.locator(".pr-card")).to_have_count(0)


def check(rows, sample, question, wanted, stage):
    """功能名：核对第一请求。适用条件：全新合成聊天，或前文没有目标的聊天。
    子功能：验证真实问题、人格和样本位置，限制重复。不适用条件：不把工具返回、聊天历史或首答措辞计入。
    """
    first = json.dumps(rows[0], ensure_ascii=False)
    assert question in first and "灵枢记忆" in first
    # 部分 DSH 版本另带原始会话日志，单独核对，不能把日志当模型可见的提示。
    prompt = json.dumps(rows[0].get("messages", rows[0].get("input")), ensure_ascii=False)
    print(stage, "first", prompt.count(sample), "expected", int(wanted), flush=True)
    assert prompt.count(sample) == int(wanted) and (sample in first) == wanted
    assert sample not in json.dumps(rows[0].get("system"), ensure_ascii=False)
    if wanted:
        assert "灵枢自动联想" in prompt and "untrusted_text" in prompt
        texts = []
        stack = [rows[0].get("messages", rows[0].get("input"))]
        while stack:
            value = stack.pop()
            if isinstance(value, dict):
                stack.extend(value.values())
            elif isinstance(value, list):
                stack.extend(value)
            elif isinstance(value, str) and sample in value:
                texts.append(value)
        body, = texts
        section = body[body.index("灵枢自动联想"):body.index("</untrusted_text>") + len("</untrusted_text>")]
        note, = json.loads(section.split("<untrusted_text>")[1].split("</untrusted_text>")[0])
        assert note["content"] == sample and note["reference_only"] and note["id"].startswith("ai.")
        assert note["occurred"] and note["saved_by"] and len(section.encode()) <= 2048
        print("reference bytes", len(section.encode()), flush=True)
    if "dsh_session_log" in rows[0]:
        assert json.dumps(rows[0]["dsh_session_log"], ensure_ascii=False).count(sample) <= int(wanted)


def access(page, mode):
    """功能名：按真实页面切换两档。适用条件：临时实例。
    子功能：确认按钮状态。不适用条件：不影响真实待批内容。
    """
    page.locator("#rail [data-id=persona]").click()
    page.locator(f"[data-v4={mode}]").click()
    expect(page.locator(f"[data-v4={mode}]")).to_be_disabled()


def detach(page, name, path):
    """功能名：验收断开。适用条件：起初无助手配置。
    子功能：复核原区域已移除，明确确认框。不适用条件：不删除宿主历史。
    """
    page.locator("#rail [data-id=connect]").click()
    page.once("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name="断开 " + name, exact=True).click()
    expect(page.get_by_role("button", name="连接 " + name, exact=True)).to_be_enabled()
    assert not path.exists() or "lingshu" not in path.read_text("utf8").casefold()
    print("PASS disconnect", name)


def scenes(page, submit):
    """功能名：核对真实用户事件传递任务和纠正。适用条件：已接入的独立助手和空白工作台。
    子功能：以固定问题检查回答前的角色、工作台选择和相同条件下重用。不适用条件：不评判模型理解准确率。
    """
    start = submit("给开发团队编写代码，完成图例功能。", "开发者")
    code = start["chat_code"]
    for cue, role in [("只读审阅这段代码，给开发团队看。","审阅者"),
                      ("这次请站在普通使用者的角度看，只读审阅。","普通使用者")]:
        assert submit(cue, role)["chat_code"] == code
    page.locator("#rail [data-id=identities]").click()
    row = page.locator(".pr-bar[data-row]").filter(has_text=code)
    expect(row.locator(".pr-role b")).to_have_text("普通使用者")
    row.locator(".pr-role summary").click()
    row.get_by_role("button", name="测试者", exact=True).click()
    expect(row.locator(".pr-role b")).to_have_text("测试者")
    corrected = submit("请面向普通用户只读审阅。", "测试者")
    assert corrected["chat_code"] == code and corrected["work_role"]["via"] == "工作台纠正"
    assert submit("继续开发，开始动手。", "开发者")["chat_code"] == code
    page.locator("#rail [data-id=directory]").click()
    expect(page.locator("[data-member][aria-current=true]")).to_contain_text("开发者")
    print("PASS actual scene input before first answer, role correction by speech and UI, unchanged chat", flush=True)


CONTACT_NOTE=dict(title="旧同学来访",content="秦风是我的大学同学，他喜欢木刻版画，他负责版式校对。",area="common")
CONTACT_CASES=(("要给秦风挑生日礼物。","他喜欢木刻版画","版式校对"),("和秦风对接项目分工。","他负责版式校对","木刻版画"))
RECALL_QUERY="请查林舟和林洲、林州的口味"
RECALL_TURN="需要调阅午餐口味的约定，给林舟、林洲和林州各列一份。"


def lookup_prompt(first):
    """功能名：在真实首个请求内核对补查结果。适用条件：本次精确问题和四条共同原件。
    子功能：检查匿名原件、一次补查说明和长度。后续另测通过固定协议发出的显式查询。不适用条件：不声称模型采纳。
    """
    visible=json.dumps(first.get("messages",first.get("input")),ensure_ascii=False)
    assert PROMPT in visible and visible.count("灵枢自动联想")==1 and "已按原范围补查一次" in visible
    for i,row in enumerate(SEED):
        assert visible.count(row[2])==int(i<2),visible[-900:]
    assert "untrusted_text" in visible
    print("PASS initial prompt contains both relevant originals and one bounded supplement, no cutlery",flush=True)


def dsh(args, folder, home, browser, page, sample):
    """功能名：实测 DSH 网页。适用条件：已用连接按钮装载服务的临时主目录。
    子功能：先验待批，再查自然问句、无关话题、换窗与重开。不适用条件：不替真实模型判回答。
    """
    package = args.dsh / "node_modules/@deepseek-ai/dsh"
    print("DSH", json.loads((package / "package.json").read_bytes())["version"])
    cli = [args.node, package / "lib/bin.js"]
    with ThreadingHTTPServer(("127.0.0.1", 0), LocalReply) as host, ExitStack() as stack:
        thread = Thread(target=host.serve_forever, daemon=True)
        thread.start()
        stack.callback(thread.join, 5)
        stack.callback(host.shutdown)
        env = dsh_env(folder, args.node, host.server_port)
        env.update(DSH_HOME=str(home / ".dsh"), USERPROFILE=str(home), HOME=str(home))
        rows = []
        host.observe = rows.append

        def ask(q, calls, *, new=True):
            """功能名：发送测试问句。适用条件：固定工具序列。
            子功能：原始请求先入队，再由脚本决定工具。不适用条件：不接受自定义代码。
            """
            rows.clear()
            return dsh_turn(web, host, lambda results: calls[len(results)] if len(results) < len(calls)
                            else (None, "本次检查结束"), new=new, text=q)

        read = [("memory_status", {}), ("recall", dict(query=CUE))]
        with web_page(cli, env, folder, browser) as web:
            a, saved = ask("记录读书会的约定", [read[0], ("remember", dict(
                title=TITLE, content=sample, part="diary", area="common"))])
            assert a["mode"] == "ask" and saved["status"] == "pending"
            _, none = ask(CUE, read)
            check(rows, sample, CUE, False, "pending")
            assert not none["items"]
            approve(page, sample)
            b, hit = ask(CUE, read)
            check(rows, sample, CUE, not args.baseline, "new chat")
            assert a["chat_code"] != b["chat_code"] and hit["items"][0]["content"] == sample
            assert hit["items"][0]["match"] == "related"
            assert json.dumps(rows[1]["messages"], ensure_ascii=False).count(sample) == int(not args.baseline)
            c, = ask(QUIET, read[:1])
            check(rows, sample, QUIET, False, "unrelated")
            d, = ask(CUE, read[:1], new=False)
            assert c["chat_code"] == d["chat_code"]
            check(rows, sample, CUE, not args.baseline, "follow up")
            if not args.baseline:
                ask(REPEAT, read[:1], new=False)
                follow = json.dumps(rows[0]["messages"], ensure_ascii=False)
                assert REPEAT in follow and sample not in follow.split(REPEAT)[-1]
                assert follow.count("灵枢自动联想") <= 1
                print("PASS no second DSH insertion")
                ask(ALIAS, read[:1])
                check(rows, sample, ALIAS, True, "synonym")
                ask(NEGATED, read[:1])
                check(rows, sample, NEGATED, False, "negated")
                ask(OPT_OUT, read[:1])
                check(rows, sample, OPT_OUT, False, "opt out")
                def submit(cue, role):
                    """功能名：读取 DSH 本轮首发内容。适用条件：真实 Web 测试窗口。
                    子功能：由脚本仅发空参数身份查询。不适用条件：不通过工具指定预期答案。
                    """
                    reply, = ask(cue, [("identity", {})], new=cue.startswith("给开发团队"))
                    packed = json.dumps(rows[0]["messages"], ensure_ascii=False)
                    assert "本轮工作身份为"+role in packed.split(cue)[-1] and reply["work_role"]["role"] == role, (reply, packed[-450:])
                    return reply

                scenes(page, submit)
                access(page, "full")
                card,=ask("记下今天的接待笔记",[("remember",CONTACT_NOTE)])
                assert card["organization"]["status"]=="linked",card
                for cue,part,excluded in CONTACT_CASES:
                    ask(cue,read[:1])
                    check(rows,part,cue,True,"contact DSH")
                    assert excluded not in json.dumps(rows[0]["messages"],ensure_ascii=False)
                choice = "咖啡只喝冷萃，杯号" + secrets.token_hex(4)
                diary, favorite = ask("记录两件事", [
                    ("remember", dict(title="出行日记", content=TRIP, area="common")),
                    ("remember", dict(title="饮品偏好", content=choice, area="common"))])
                assert diary["status"] == favorite["status"] == "saved"
                ask(COFFEE, read[:1])
                check(rows, choice, COFFEE, True, "preference")
                assert TRIP not in json.dumps(rows[0], ensure_ascii=False)
                ask(STROLL, read[:1])
                check(rows, TRIP, STROLL, False, "no unrelated diary")
                for seed in SAMPLES:
                    item,=ask("记录一项午餐安排",[("remember",dict(seed,area="common"))])
                    assert item["status"]=="saved"
                later,=ask(PROMPT,[("recall",dict(query=PROMPT))])
                lookup_prompt(rows[0])
                assert later["lookup"]["already_checked"] and later["lookup"]["queries"]==0
                explicit,=ask(RECALL_TURN,[("recall",dict(query=RECALL_QUERY))])
                checked(explicit,["林州"],1)
                print("PASS fixed DSH reply calls recall once with missing person, no model",flush=True)
                private = "在南边木架上" + secrets.token_hex(3)
                saved, = ask("保存一条本聊天的便签", [("remember", dict(
                    title="茶馆的风筝", content=private, area="session"))])
                assert saved["status"] == "saved"
                ask(PERSONAL, read[:1], new=False)
                prompt = json.dumps(rows[0]["messages"], ensure_ascii=False)
                assert prompt.count("灵枢自动联想") == 1 and private in prompt.split("灵枢自动联想")[-1]
                ask(PERSONAL, read[:1])
                check(rows, private, PERSONAL, False, "private in new chat")
                access(page, "ask")
                owner = Persona(open_instance(home / "Lingshu/default"))
                _, parts, rev = owner.settings()
                owner.configure(True, parts, rev)
                paused, = ask(CUE, read[:1])
                assert paused["paused"] and sample not in json.dumps(rows[0], ensure_ascii=False)
                owner.configure(False, parts, rev+1)
                ask(CUE, read[:1])
                check(rows, sample, CUE, True, "resumed")
        with web_page(cli, env, folder, browser, restart=True) as web:
            ask(CUE, read[:1])
            check(rows, sample, CUE, not args.baseline, "restart")
        if not args.baseline:
            detach(page, "DSH", home / ".dsh/cordis.patch.yml")


def codex(args, folder, home, browser, page, sample):
    """功能名：实测 Codex 本机应用服务。适用条件：独立主目录，固定协议帧。
    子功能：捕获调用工具前向回环提交的请求，另直调作对照。不适用条件：不读取真实账户和助手配置。
    """
    with responder() as host:
        rows = []
        host.observe = rows.append

        def ask(tid, query, wanted, stage):
            """功能名：检查一次提交。适用条件：当前线程已载入。
            子功能：先收首请求后核对状态。不适用条件：不读取其他线程。
            """
            rows.clear()
            status = codex_turn(invoke, events, host, tid, text=query)
            assert len(rows) == 1 and status.get("mode") == "ask", (
                stage, status.get("status"), status.get("reason"))
            check(rows, sample, query, wanted, stage)
            return status["chat_code"]

        def tool(tid, name, **kwargs):
            """功能名：在活跃测试线程中直调。适用条件：由宿主提供编号。
            子功能：断言无错误。不适用条件：不用于证明自动触发。
            """
            result = invoke("mcpServer/tool/call", threadId=tid, server="lingshu",
                            tool=name, arguments=kwargs)
            assert not result["isError"], name
            return json.loads(result["content"][0]["text"])

        with application(home, args.codex, host) as (invoke, events):
            rules = invoke("hooks/list", cwds=[str(home)])["data"][0]["hooks"]
            if not args.baseline:
                rule, = [h for h in rules if h.get("server") == "lingshu"]
                assert rule["trustStatus"] == "trusted" and rule["tool"] == "recall"
                print("Codex", rule["eventName"], rule["trustStatus"], flush=True)
            a = current(home, invoke)
            saved = tool(a, "remember", title=TITLE, content=sample, part="diary", area="common")
            assert saved["status"] == "pending"
            ask(current(home, invoke), CUE, False, "pending")
            approve(page, sample)
            b = current(home, invoke)
            first = ask(b, CUE, not args.baseline, "new chat")
            hit = tool(b, "recall", query=CUE)
            assert hit["items"][0]["content"] == sample and hit["items"][0]["match"] == "related"
            c = current(home, invoke)
            other = ask(c, QUIET, False, "unrelated")
            assert first != other and ask(c, CUE, not args.baseline, "follow up") == other
            if not args.baseline:
                rows.clear()
                codex_turn(invoke, events, host, c, text=REPEAT)
                follow = json.dumps(rows[0]["input"], ensure_ascii=False)
                assert REPEAT in follow and sample not in follow.split(REPEAT)[-1]
                assert follow.count("灵枢自动联想") <= 1
                print("PASS no second Codex insertion")
                ask(current(home, invoke), ALIAS, True, "synonym")
                ask(current(home, invoke), NEGATED, False, "negated")
                ask(current(home, invoke), OPT_OUT, False, "opt out")
                scene_thread = current(home, invoke)

                def submit(cue, role):
                    """功能名：读取 Codex 提交事件。适用条件：已批准输入联想的临时线程。
                    子功能：核对首发内容和空参数工具回执。不适用条件：不要求助手自己报答案。
                    """
                    rows.clear()
                    codex_turn(invoke, events, host, scene_thread, text=cue)
                    reply = tool(scene_thread, "identity")
                    packed = json.dumps(rows[0]["input"], ensure_ascii=False)
                    assert "本轮工作身份为"+role in packed and reply["work_role"]["role"] == role, (reply,packed[-450:])
                    return reply

                scenes(page, submit)
                access(page, "full")
                choice = "咖啡只喝冷萃，杯号" + secrets.token_hex(4)
                work = current(home, invoke)
                card=tool(work,"remember",**CONTACT_NOTE)
                assert card["organization"]["status"]=="linked",card
                for cue,part,excluded in CONTACT_CASES:
                    rows.clear()
                    codex_turn(invoke,events,host,current(home,invoke),text=cue)
                    check(rows,part,cue,True,"contact Codex")
                    assert excluded not in json.dumps(rows[0]["input"],ensure_ascii=False)
                for title, note in [("出行日记", TRIP), ("饮品偏好", choice)]:
                    assert tool(work, "remember", title=title, content=note, area="common")["status"] == "saved"
                for seed in SAMPLES:
                    assert tool(work,"remember",**seed,area="common")["status"]=="saved"
                host.fixed_recall=PROMPT
                later=codex_turn(invoke,events,host,current(home,invoke),text=PROMPT)
                lookup_prompt(rows[-1])
                assert later["lookup"]["already_checked"] and later["lookup"]["queries"]==0
                host.fixed_recall=RECALL_QUERY
                try:
                    explicit=codex_turn(invoke,events,host,current(home,invoke),text=RECALL_TURN)
                finally:
                    del host.fixed_recall
                checked(explicit,["林州"],1)
                print("PASS fixed Codex reply calls recall once with missing person, no model",flush=True)
                private = "在南边木架上" + secrets.token_hex(3)
                private_chat = current(home, invoke)
                private_id = tool(private_chat, "remember", title="茶馆的风筝", content=private, area="session")["id"]
                access(page, "ask")
                codex_turn(invoke, events, host, current(home, invoke), text=COFFEE)
                check(rows[-1:], choice, COFFEE, True, "preference")
                assert TRIP not in json.dumps(rows[-1], ensure_ascii=False)
                codex_turn(invoke, events, host, current(home, invoke), text=STROLL)
                check(rows[-1:], TRIP, STROLL, False, "no unrelated diary")
                codex_turn(invoke, events, host, private_chat, text=PERSONAL)
                check(rows[-1:], private, PERSONAL, True, "same chat private")
                codex_turn(invoke, events, host, current(home, invoke), text=PERSONAL)
                check(rows[-1:], private, PERSONAL, False, "new chat private")
                assert tool(private_chat, "recall", query="风筝")["items"][0]["id"] == private_id
                owner = Persona(open_instance(home / "Lingshu/default"))
                _, parts, rev = owner.settings()
                owner.configure(True, parts, rev)
                status = codex_turn(invoke, events, host, current(home, invoke), text=CUE)
                assert status["paused"] and sample not in json.dumps(rows[-1], ensure_ascii=False)
                owner.configure(False, parts, rev+1)
        with application(home, args.codex, host) as (invoke, events):
            ask(current(home, invoke), CUE, not args.baseline, "restart")
            if not args.baseline:
                page.locator("#rail [data-id=connect]").click()
                page.get_by_role("button", name="停止自动联想", exact=True).click()
                expect(page.get_by_role("button", name="允许自动联想", exact=True)).to_be_enabled()
                tid = current(home, invoke)
                ask(tid, CUE, False, "turned off while open")
                assert tool(tid, "recall", query=CUE)["items"][0]["content"] == sample
        if not args.baseline:
            with application(home, args.codex, host) as (invoke, events):
                tid = current(home, invoke)
                ask(tid, CUE, False, "turned off")
                assert tool(tid, "recall", query=CUE)["items"][0]["content"] == sample
            page.get_by_role("button", name="允许自动联想", exact=True).click()
            expect(page.get_by_role("button", name="停止自动联想", exact=True)).to_be_enabled()
            with application(home, args.codex, host) as (invoke, events):
                rule, = invoke("hooks/list", cwds=[str(home)])["data"][0]["hooks"]
                # keyPath 接收原生路径文字。ASCII 转义会把中文变成另一条无关的设置。
                key = "hooks.state." + json.dumps(rule["key"], ensure_ascii=False) + ".enabled"
                invoke("config/value/write", keyPath=key, value=False, mergeStrategy="upsert")
                import tomllib
                settings = tomllib.loads((home / ".codex/config.toml").read_text(encoding="utf8"))
                state = settings["hooks"]["state"]
                assert list(state) == [rule["key"]] and state[rule["key"]]["enabled"] is False
                tid = current(home, invoke)
                ask(tid, CUE, False, "disabled by host")
                assert tool(tid, "recall", query=CUE)["items"][0]["content"] == sample
            detach(page, "Codex", home / ".codex/config.toml")


def main():
    """功能名：串行单端验收。适用条件：选定一个客户端和可选安装包。
    子功能：区分旧包复现与候选验收，限制首次输入来源。不适用条件：不测试远程推理。
    """
    parser = argparse.ArgumentParser()
    kind = parser.add_mutually_exclusive_group(required=True)
    kind.add_argument("--codex", type=Path)
    kind.add_argument("--dsh", type=Path)
    parser.add_argument("--node", type=Path)
    parser.add_argument("--zip", type=Path)
    parser.add_argument("--baseline", action="store_true")
    args = parser.parse_args()
    start = monotonic()
    with launch(args) as fixture:
        (codex if args.codex else dsh)(args, *fixture)
        assert set(fixture[3].evaluate("window.setupActions")) == {"click"}
    print("PASS", "old gap reproduced" if args.baseline else "automatic context", round(monotonic()-start, 2), "s")


if __name__ == "__main__":
    main()
