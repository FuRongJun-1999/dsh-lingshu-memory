"""用 DSH 的真实 Web 或 headless 会话和本机脚本应答器复验解压包。只使用临时目录。"""
import argparse
from contextlib import ExitStack
from queue import Queue
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
from pathlib import Path
import secrets
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic
from zipfile import ZipFile

from playwright.sync_api import sync_playwright, expect

if __package__:
    from .v4_qa import CPU_BROWSER, click_assistant, dsh_env, service_cycle, trial_studio
else:
    from v4_qa import CPU_BROWSER, click_assistant, dsh_env, service_cycle, trial_studio

def headless_directory(folder, env):
    """功能名：隔离命令行的工作区和临时目录。适用条件：全新 DSH 测试目录。
    子功能：在同一份临时环境下使用独立的平级目录，保留 Windows 沙箱的原生访问检查。
    不适用条件：不修改用户目录或系统变量，不关闭宿主安全限制。
    """
    work, scratch = folder / "chat-workspace", folder / "chat-temp"
    work.mkdir()
    scratch.mkdir()
    assert not scratch.resolve().is_relative_to(work.resolve())
    env.update(TEMP=str(scratch), TMP=str(scratch))
    return work


def declared_tools(data):
    """功能名：核对真实工具入口。适用条件：DSH 直接列出工具或通过 run_code 宣告。
    子功能：仅从系统说明中读取宿主生成的签名与对应描述。不适用条件：不从对话或描述中构造调用代码。
    """
    direct = data.get("tools", [])
    if [t["name"] for t in direct] != ["run_code"]:
        return direct, False
    system = data.get("system", "")
    text = system if isinstance(system, str) else "\n".join(t.get("text","") for t in system)
    matches = re.findall(
        r"^Available `run_code` tool `(mcp__lingshu__\w+)`:\s*\n([^\x60]*?)\n```ts\s+tools\.\1:",
        text, re.M)
    assert len({m[0] for m in matches}) == len(matches)
    return [dict(name=name, description=doc) for name,doc in matches], True


def ptc_input(command, args):
    """功能名：调用隔离的 DSH 宿主接口。适用条件：合成步骤固定，仅有七个已知名称。
    子功能：只传固定的工具名和 JSON 参数，回传本次文本块。不适用条件：不执行声明、聊天或返回值中的代码。
    """
    assert command in {"identity","recall","remember","memory_status","forget","reflect","update_memory"}
    code = ("const r = await tools.mcp__lingshu__" + command + "(" + json.dumps(args) + "); "
            "inspect(r.content[0].text)")
    return dict(description="验收灵枢 " + command, code=code)


def check_discovery(tools):
    """功能名：检查宿主实际交给应答端的文字。适用条件：DSH 聊天协议和单人格七个工具。
    子功能：不依赖参数表也能看到必填字段。另记宿主是否传了表。不适用条件：不推断终端或模型的实际展示。
    """
    catalog = {item["name"].removeprefix("mcp__lingshu__"): item for item in tools
               if item["name"].startswith("mcp__lingshu__")}
    assert len(catalog)==7
    assert "空参数" in catalog["identity"]["description"] and "工作身份" in catalog["memory_status"]["description"]
    for name,item in catalog.items():
        assert "conversation" not in item.get("input_schema",{}).get("properties",{})
        if name not in ("identity","memory_status"):
            assert "自动识别" in item["description"]
    assert "query" in catalog["recall"]["description"] and "part=plan" in catalog["remember"]["description"]
    form = catalog["identity"].get("input_schema")
    assert "scene" in catalog["identity"]["description"], "missing optional scene description"
    if form is not None:
        fields = form.get("properties", {})
        assert set(fields) == {"scene"} and not form.get("required"), ("unexpected identity fields", sorted(fields))
        assert fields["scene"]["type"] == "string"
    print("DSH #1181 managed seven tools, automatic chat, optional scene",
          "schema" if form is not None else "description", flush=True)


def retry_query(results):
    """功能名：从一次漏参回执补回检索关键词。适用条件：已批准合成约定，明确续接的聊天。
    子功能：只依据公开回执的缺失字段补值，不改变检索范围或申请权限。不适用条件：不推断模型自行纠正的概率。
    """
    if not results:
        return "identity", {}
    if len(results) == 1:
        return "recall", dict(cross=True, limit=10)
    if len(results) == 2:
        identity, error = results
        assert error["status"] == "rejected" and error["reason"] == "arguments"
        field, = error["missing"]
        assert field == "query" and field in error["hint"] and "conversation" not in identity
        return "recall", {"cross":True, "limit": 10, field: "雨天"}
    assert len(results) == 3 and results[2]["status"] == "found"
    return None, results[2]["items"][0]["content"]


class LocalReply(BaseHTTPRequestHandler):
    """只在回环提供合成工具调用。拒绝没有所需工具的会话。"""

    def log_message(self, *_):
        """功能名：省略调试输出。适用条件：合成会话。
        子功能：不记请求及头部。不适用条件：不采集用户诊断。
        """

    def do_POST(self):
        """功能名：生成确定性的模型协议应答。适用条件：本次 DSH 运行。
        子功能：核对接入或退回后的工具清单，按顺序处理宿主回执。不适用条件：不测模型智能。
        """
        host = self.server
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        try:
            declared, ptc = declared_tools(data)
            tools = {t["name"] for t in data.get("tools", [])}
            if tools and hasattr(host, "observe"):
                host.observe(data)
            if tools:
                expected = set() if getattr(host, "disconnected", False) else {
                    "identity", "recall", "remember", "memory_status", "forget", "reflect", "update_memory"}
                actual = {t["name"].removeprefix("mcp__lingshu__") for t in declared
                          if t["name"].startswith("mcp__lingshu__")}
                assert actual == expected, ("unexpected number of tools",len(actual),len(expected))
            step = len(host.replies) if tools else 0
            if tools and not step and host.plan is retry_query:
                check_discovery(declared)
            if step:
                # DSH 可把上下文更新提醒追加在工具结果后面。仅取本次调用的唯一回执。
                blocks = []
                for msg in reversed(data["messages"]):
                    if msg["role"] == "assistant":
                        break
                    if isinstance(msg["content"], list):
                        blocks.extend(msg["content"])
                matches = [b for b in blocks if b["type"] == "tool_result" and b.get("tool_use_id") == host.last_call]
                assert len(matches) == 1, ("unmatched reply",step,[b["type"] for b in blocks])
                block = matches[0]
                expected_error = (host.plan is retry_query and step == 2) or step in getattr(host.plan, "expected_errors", ())
                if not expected_error and block.get("is_error") and (
                    "temp root must be outside the workspace" in str(block["content"])
                ):
                    raise AssertionError("DSH 要求临时目录位于测试工作区外，工具尚未执行")
                assert bool(block.get("is_error")) == expected_error, ("unexpected result at step",step)
                result = block["content"]
                if isinstance(result, list):
                    result = result[0]["text"]
                if expected_error:
                    assert "conversation" not in result and "雨天" not in result
                    if ptc:
                        result = result.removeprefix("Error: code run failed (exception): ").splitlines()[0]
                    result = result.removeprefix("ToolCallError: ").removeprefix("Error: ")
                # 断开后旧聊天可能保留静态声明。只接受当前调用对应的宿主注销错误，其余仍需解析服务回执。
                removed = getattr(host.plan, "removed_tools", {}).get(step)
                missing = (f"TypeError: tools.mcp__lingshu__{removed} is not a function"
                           if ptc else f'unknown tool "mcp__lingshu__{removed}"')
                if expected_error and removed and result == missing:
                    host.replies[step-1] = result
                else:
                    host.replies[step-1] = json.loads(result)
            command, args = host.plan(host.replies) if tools else (None, "合成会场测试")
            frames = []
            if command:
                host.replies.append(None)
                # 同一聊天多轮问答时也必须唯一。DSH 重读 PTC 会话会校验子调用的编号。
                host.last_call = "call_" + secrets.token_hex(12)
                block = dict(type="tool_use", id=host.last_call, name="mcp__lingshu__"+command, input={})
                if ptc:
                    block["name"] = "run_code"
                    args = ptc_input(command,args)
                delta = dict(type="input_json_delta", partial_json=json.dumps(args))
            else:
                block = dict(type="text", text="")
                delta = dict(type="text_delta", text=args)
            msg = dict(id="msg_"+secrets.token_hex(12), type="message", role="assistant", model=data["model"],
                       content=[], usage=dict(input_tokens=80, output_tokens=0), stop_reason=None, stop_sequence=None)
            frames.extend([dict(type="message_start", message=msg),
                           dict(type="content_block_start", index=0, content_block=block),
                           dict(type="content_block_delta", index=0, delta=delta),
                           dict(type="content_block_stop", index=0),
                           dict(type="message_delta", delta=dict(stop_reason="tool_use" if command else "end_turn",
                                                                stop_sequence=None), usage=dict(output_tokens=20)),
                           dict(type="message_stop")])
            payload = "".join("event: "+f["type"]+"\ndata: "+json.dumps(f)+"\n\n" for f in frames).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            if tools and not command:
                host.finished.put(args)
        except Exception as exc:
            host.error = str(exc) or "unexpected message "+str(list(data))+" "+str(data.get("tools", [{}])[-1])[:130]
            host.finished.put(None)
            self.send_error(400)


def extended(page, chat, checkpoint, sample):
    """功能名：复核真实宿主的工作边界和撤权。适用条件：同一测试实例首条已批准。
    子功能：跨工作显式取证、私有记录隔离、旧待办不自动批准。不适用条件：不访问历史窗口或切换日常设置。
    """
    def steps(task, calls):
        """功能名：组织固定协议回合。适用条件：所有参数属于本次合成聊天。
        子功能：仅用本会话返回值传递身份。不适用条件：不将标识输入宿主消息。
        """
        def next_call(results):
            """功能名：响应当前一步。适用条件：单一顺序回话。
            子功能：用真实工具回执连接后续操作。不适用条件：不推断模型决策。
            """
            if not results:
                return "identity", {}
            if len(results) > len(calls):
                return None, "已检查" + str(len(calls)) + "项"
            name, args = calls[len(results)-1]
            return name, dict(args,matter=task) if name=="remember" else args
        return next_call

    page.locator("#rail [data-id=persona]").click()
    page.locator("[data-v4=full]").click()
    expect(page.locator("[data-v4=full]")).to_be_disabled()
    _, private = chat("继续会场工作。这条只在当前会话记录，值为蓝牌。", steps("继续会场", [
        ("remember", dict(title="通行凭证", content="蓝牌", area="session")),
        ("recall", dict(query="通行凭证"))]))
    assert private[1]["status"] == "saved" and private[2]["items"][0]["content"] == "蓝牌"
    _, checks = chat("接待工作。先查本工作雨天约定，再明确跨工作查雨天和通行凭证。", steps("接待", [
        ("recall", dict(query="雨天")), ("recall", dict(query="雨天", cross=True)),
        ("recall", dict(query="通行凭证", cross=True))]))
    assert not checks[1]["items"] and not checks[3]["items"]
    item, = checks[2]["items"]
    assert item["content"] == sample and item["task"] != checks[0]["task"] and item["area"]=="work"
    checkpoint("full access, scoped read, explicit cross-work with source, private note withheld")
    page.locator("[data-v4=ask]").click()
    expect(page.locator("[data-v4=ask]")).to_be_disabled()
    _, after = chat("继续会场工作。请记住设备交接需要复核。", steps("继续会场", [
        ("remember", dict(title="设备交接", content="需复核")), ("recall", dict(query="设备交接"))]))
    assert after[1]["status"] == "pending" and not after[2]["items"]
    page.locator("[data-v4=full]").click()
    expect(page.locator("[data-v4=full]")).to_be_disabled()
    page.locator("#rail [data-id=inbox]").click()
    expect(page.locator(".pr-card")).to_contain_text("设备交接")
    page.locator("[data-v4=deny]").click()
    expect(page.locator(".pr-card")).to_have_count(0)
    _, denied = chat("继续会场工作。核对被拒的设备交接事项。", steps("继续会场", [
        ("recall", dict(query="设备交接",cross=True))]))
    assert not denied[1]["items"]
    checkpoint("revoked, no back approval, denial confirmed in sixth chat")
    answer, replies = chat("交接演练，登记柜台再订正。提炼复核办法后撤回临时记录。",
                           lambda results: service_cycle(results, "DSH"))
    assert answer == "七项工具均已实调" and len(replies) == 8
    page.locator("#rail [data-id=persona]").click()
    page.locator("[data-v4=ask]").click()
    expect(page.locator("[data-v4=ask]")).to_be_disabled()
    checkpoint("PASS DSH all seven tools called, updated text, reflection, withdrawal and ask restored")


def daily(page, chat):
    """功能名：让 DSH 真实聊天执行申请修正和建卡。适用条件：解压包首次接入已通过，仍为人类批准。
    子功能：对照聊天标记，凭申请号取消错放项，跨窗口查回原件并验证回执隔离，随后建卡。
    不适用条件：协议使用固定应答，不测模型能否自行辨别用户意图。
    """
    def adjust(results):
        """功能名：在同一聊天修正位置。适用条件：顺序执行本次的合成请求。
        子功能：绑定会话和申请号，分别查待批和取消回执，再提交正确申请。不适用条件：不自行审批。
        """
        if not results:
            return "memory_status", {}
        if len(results) == 1:
            assert results[0]["mode"] == "ask" and results[0]["paused"] is False
            return "identity", {}
        note = dict(matter="书籍修补",title="签到约定", content="到古籍室登记")
        if len(results) == 2:
            return "remember", dict(note, area="common", request_id="wrong")
        if len(results) == 3:
            assert results[2]["status"] == "pending" and results[2]["request_id"] == "wrong"
            return "memory_status", dict(receipt=results[2]["id"])
        if len(results) == 4:
            expected = dict(id=results[2]["id"], action="remember", status="pending", can_cancel=True)
            assert results[3]["receipt"] == expected
            return "forget", dict(target=results[2]["id"], pending_only=True)
        if len(results) == 5:
            request = results[4]["request_id"]
            assert re.fullmatch(r"(?:op\.[0-9a-f]{32}|call\.[0-9a-f]{64})", request)
            assert results[4] == dict(status="cancelled", id=results[2]["id"], request_id=request)
            return "memory_status", dict(request_id="wrong")
        if len(results) == 6:
            expected = dict(id=results[2]["id"], action="remember", status="cancelled", can_cancel=False)
            assert results[5]["receipt"] == expected
            return "remember", dict(note, area="work", request_id="right")
        assert results[6]["status"] == "pending" and results[6]["id"] != results[2]["id"]
        assert results[6]["request_id"] == "right"
        return None, "已取消旧申请，请核对工作范围的新申请。"

    def create(results):
        """功能名：续接任务并新建卡片。适用条件：主持人已经批准正确位置的申请。
        子功能：同一工作换聊天可查原件，不能查上个聊天的申请回执。传递三个建卡字段。不适用条件：不假定审批结果。
        """
        if not results:
            return "identity", {}
        if len(results) == 1:
            assert results[0]["chat_code"] != receipts[1]["chat_code"]
            return "memory_status", dict(receipt=corrected["id"])
        if len(results) == 2:
            assert results[1]["receipt"] == {"status": "unknown"}
            return "recall", dict(query="签到约定",cross=True)
        if len(results) == 3:
            item, = results[2]["items"]
            assert item["area"] == "work" and item["match"] == "literal" and item["id"] == corrected["id"]
            return "remember", dict(part="person", name="沈青", caption="古籍修复师", aliases=["青师傅"])
        assert results[3]["part"] == "person" and results[3]["status"] == "pending"
        return None, "人物卡已提交，等待批准。"

    cards = page.locator(".pr-card")
    page.locator("#rail [data-id=inbox]").click()
    expect(page.locator(".pr-empty")).to_be_visible()
    _, receipts = chat("模拟签到约定放错位置，取消共同申请后只提交到书籍修补。", adjust)
    expect(cards).to_have_count(1)
    corrected = receipts[-1]
    expect(cards).to_have_attribute("data-row", corrected["id"])
    expect(cards.locator(".pr-chat-code")).to_contain_text(receipts[1]["chat_code"])
    expect(cards).to_contain_text(receipts[1]["task"]+" · 工作")
    cards.locator("[data-v4=accept]").click()
    expect(cards).to_have_count(0)
    _, creation = chat("继续书籍修补，核对签到约定。请新建人物卡沈青，备注古籍修复师，别名青师傅。", create)
    expect(cards).to_have_count(1)
    expect(cards.locator(".pr-chat-code")).to_contain_text(creation[0]["chat_code"])
    expect(cards).to_contain_text("将新建人物卡")
    cards.locator("[data-v4=accept]").click()
    page.get_by_role("button", name="查看联系人 · 沈青", exact=True).click()
    expect(page.locator("#net-inspector h2")).to_have_text("沈青")
    expect(page.locator("#net-inspector")).to_contain_text("青师傅")
    print("PASS DSH chat #303 #306 matching labels, pending and cancelled receipts, no access from another chat")
    print("PASS DSH chat #1179 only corrected proposal approved, #1178 actual card, #308 status and literal label")


def plan_after_topic(page, chat):
    """功能名：同一聊天换话题后核实原工作并提交计划。适用条件：临时宿主已经接入，权限为人类批准。
    子功能：实际重复识别，按回执核对同一标记，批准前后分别查找，另窗明确继续后核对原件。
    不适用条件：固定应答只验证工具合同，不能据此断言模型必定采用建议。
    """
    task, title, body = "印刷交接", "检查合成色标", "准备两张校样"

    def propose(results):
        """功能名：核对当前工作的计划申请。适用条件：新建的合成聊天。
        子功能：重复请求核对同一标记，只提交一份草稿。不适用条件：不推断连接对应唯一聊天。
        """
        if not results:
            return "identity", {}
        original = results[0]
        assert original["reason"]=="host" and "conversation" not in original
        if len(results) == 1:
            return "identity", {}
        if len(results) == 2:
            other = results[1]
            assert not other["new_conversation"] and other["chat_code"]==original["chat_code"]
            assert "conversation" not in other and other["task"]==original["task"]
            return "memory_status", {}
        if len(results) == 3:
            current = results[2]
            assert current["task"] == original["task"] and current["chat_code"] == original["chat_code"] and "conversation" not in current
            return "remember", dict(matter=task, part="plan", title=title, content=body)
        if len(results) == 4:
            assert results[3]["status"] == "pending" and results[3]["part"] == "plan"
            return "recall", dict(query=title)
        assert not results[4]["items"] and results[4]["status"] == "pending"
        return None, "计划已提交，请核对原工作。"

    def read(results):
        """功能名：在新窗口按工作找回计划。适用条件：已批准，任务唯一。
        子功能：核对编号和计划类型，按原件回应。不适用条件：不推断日历进度或提醒。
        """
        if not results:
            return "identity", {}
        if len(results) == 1:
            return "recall", dict(query=title,cross=True)
        item, = results[1]["items"]
        assert item["part"] == "plan" and item["id"] == proposed[3]["id"]
        return None, item["content"]

    page.locator("#rail [data-id=inbox]").click()
    _, proposed = chat("核对印刷交接，讨论材料只是换话题，请把检查合成色标列为原工作的待办。", propose)
    row = page.locator(".pr-card")
    expect(row).to_contain_text("新增计划 · " + proposed[0]["task"])
    expect(row).to_contain_text(proposed[0]["chat_code"])
    row.locator("[data-v4=accept]").click()
    expect(page.locator(".pr-plan-links button")).to_have_attribute("data-id", proposed[3]["id"])
    answer, _ = chat("继续印刷交接，核对检查合成色标的计划。", read)
    assert answer == body
    print("PASS DSH chat #1183 one identity after repeated calls and #1182 one plan approved then retrieved")


def drive(args, folder, host):
    """功能名：创建一次性真实宿主。适用条件：本机已安装 DSH、Node 和浏览器。
    子功能：从首页连接实际助手，先打开空待批页，再由新会话提交，核对自动出现与批准后找回。不适用条件：不读取日常配置和凭据。
    """
    start = monotonic()

    def checkpoint(step):
        """功能名：记录阶段用时。适用条件：同一次解压计时。
        子功能：即使失败也保留最后完成的一步。不适用条件：不推断人工耗时。
        """
        print(f"{monotonic()-start:.2f}s {step}", flush=True)

    assert not any(folder.iterdir())
    with ZipFile(args.zip) as archive:
        archive.extractall(folder)
    checkpoint("fresh profile, extracted")
    exe = folder / args.zip.stem / "lingshu-mcp.exe"
    options = dict(creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if args.shell:
        from scripts.v11_shell import launch
    else:
        launch = trial_studio
    with launch(exe, folder) as (url, home):
        checkpoint("Tk start, default instance")
        with sync_playwright() as pw, ExitStack() as stack:
            browser = pw.chromium.launch(args=CPU_BROWSER)
            stack.callback(browser.close)
            page = browser.new_page()
            env = dsh_env(folder, args.node, host.server_port)
            if not args.web:
                options["cwd"] = headless_directory(folder, env)
            selected = home / ("dsh-home" if args.separate_home else ".dsh")
            env.update(DSH_HOME=str(selected), USERPROFILE=str(home), HOME=str(home))
            cli = [args.node, args.dsh/"node_modules/@deepseek-ai/dsh/lib/bin.js"]
            if args.web:
                if __package__:
                    from .v4_dsh_web import submit, web_page
                else:
                    from v4_dsh_web import submit, web_page
            if args.repair:
                click_assistant(page, url, "DSH")
                page.close()
                page = browser.new_page()
                assert (home / ".dsh/cordis.patch.yml").is_file()
                checkpoint("pre-existing default connection created by the UI")
            if args.separate_home:
                with web_page(cli, env, folder, browser):
                    assert (selected / "profiles/web/package.json").is_file()
                    assert not (selected / "cordis.patch.yml").exists()
                checkpoint("separate DSH_HOME, initialized Web and exited")
            click_assistant(page, url, "DSH", label="（用户目录网页版）" if args.separate_home else "",
                            repair=args.repair)
            config = selected / ("profiles/web/cordis.patch.yml" if args.separate_home else "cordis.patch.yml")
            assert b"lingshu-mcp" in config.read_bytes() and not (home / ".codex").exists()
            if args.separate_home:
                assert not (selected / "cordis.patch.yml").exists()
                assert not (home / ".dsh/cordis.patch.yml").exists()
            checkpoint("one click, only selected DSH settings created")
            if args.web:
                web = stack.enter_context(web_page(cli, env, folder, browser, restart=args.separate_home))
                checkpoint("blank DSH Web workspace, no connector form")
            sample = "西门"+secrets.token_hex(4)
            def chat(prompt, plan):
                """功能名：跑一个新会话。适用条件：仅含本轮测试数据。
                子功能：等待真实工具结果与最终文本。不适用条件：不接用户会话。
                """
                host.replies, host.plan, host.error, host.finished = [], plan, "", Queue()
                if args.web:
                    answer = submit(web, prompt, host)
                else:
                    p = subprocess.run([*cli, "--profile", "headless",
                                        "--approval-policy", "never", prompt], env=env, capture_output=True,
                                       encoding="utf8", errors="replace", timeout=90, **options)
                    assert not host.error and p.returncode == 0, (host.error, p.stderr[-950:], p.stdout[-220:])
                    answer = p.stdout.strip()
                assert host.replies and all(host.replies)
                return answer, host.replies

            def first(results):
                """功能名：首次提交约定。适用条件：合成的首次聊天。
                子功能：自动拿到工作标识，提交后查询可见性。不适用条件：不接受人工输入标识。
                """
                if not results:
                    return "identity", {}
                assert "conversation" not in results[0] and results[0]["reason"]=="host"
                if len(results) == 1:
                    return "remember", dict(matter="会场", title="雨天", content=sample)
                if len(results) == 2:
                    return "recall", dict(query="雨天")
                return None, results[1]["status"]

            def again(results):
                """功能名：另窗找回。适用条件：已批准。
                子功能：只从工具响应产生复述。不适用条件：不利用上一窗历史。
                """
                if not results:
                    return "identity", {}
                if len(results) == 1:
                    return "recall", dict(cross=True, query="雨天")
                return None, results[1]["items"][0]["content"]

            page.locator("#rail [data-id=inbox]").click()
            expect(page.locator(".pr-empty")).to_be_visible()
            answer, a = chat("请记住会场雨天在"+sample+"集合", first)
            assert answer == "pending" and a[2]["items"] == []
            checkpoint("first DSH chat, pending and invisible")
            expect(page.locator(".pr-card")).to_contain_text(sample)
            expect(page.locator("#rail [data-id=inbox] span")).to_have_text("1")
            checkpoint("DSH proposal appeared in already-open inbox without refresh")
            page.locator("[data-v4=accept]").click()
            expect(page.locator(".pr-card")).to_have_count(0)
            expect(page.locator(".pr-empty")).to_be_visible()
            checkpoint("approval click")
            answer, b = chat("继续会场工作。雨天在哪里集合？", again)
            assert answer == sample and b[0]["chat_code"] != a[0]["chat_code"]
            checkpoint("new chat retrieved the random value")
            elapsed = monotonic()-start
            assert elapsed < 300
            print("PASS DSH", "Web" if args.web else "headless", "2 sessions, first recall in",
                  round(elapsed, 2), "s, synthetic responder")
            if args.extended:
                extended(page, chat, checkpoint, sample)
            if args.daily:
                answer, retry = chat("继续会场工作。请核对已批准的雨天约定。", retry_query)
                assert answer == sample and len(retry) == 3
                print("PASS DSH chat #1181 recover once using the missing field from the original error")
                plan_after_topic(page, chat)
                daily(page, chat)
        if args.codex:
            if __package__:
                from .v4_codex import connect
            else:
                from v4_codex import connect
            connect(args.codex.resolve(), url, home, exe.parent, True, sample, separate_home=args.separate_home)


def main():
    """功能名：运行离线联调。适用条件：同版压缩包。
    子功能：核对独立启动和旧连接复验参数，临时启动回环测试端。不适用条件：不访问远端模型。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("node", "dsh", "zip"):
        parser.add_argument(key, type=lambda p: Path(p).resolve())
    parser.add_argument("--shell", action="store_true", help="从 Windows Shell 无参数打开本次解压的程序，需要 pywin32")
    parser.add_argument("--web", action="store_true", help="用空白 DSH 网页确认服务自动加载并发送对话")
    parser.add_argument("--separate-home", action="store_true", help="先用独立主目录启动 DSH 网页版，退出后接入并重开")
    parser.add_argument("--repair", action="store_true", help="先在默认目录用按钮连接，再确认修复到独立网页版")
    parser.add_argument("--extended", action="store_true", help="接着复核跨工作、私有记忆和撤权")
    parser.add_argument("--daily", action="store_true", help="在真实 DSH 聊天里验证身份核对、计划、取消待批、建卡和状态提示")
    parser.add_argument("--codex", type=Path, help="关闭 DSH 后，用同一实例验证 Codex 接入、共享与断开")
    args = parser.parse_args()
    package = args.dsh / "node_modules/@deepseek-ai/dsh/package.json"
    version = json.loads(package.read_bytes())["version"]
    print("DSH", version, "Web" if args.web else "CLI", flush=True)
    if args.repair and not args.separate_home:
        parser.error("--repair requires --separate-home")
    if args.separate_home and not args.web:
        parser.error("--separate-home requires --web")
    if args.codex and not args.extended:
        parser.error("--codex requires --extended to create a session-only control")
    with TemporaryDirectory(prefix="灵枢 DSH ") as tmp, ThreadingHTTPServer(("127.0.0.1", 0), LocalReply) as host:
        Thread(target=host.serve_forever, daemon=True).start()
        try:
            host.finished = Queue()
            drive(args, Path(tmp), host)
        finally:
            host.shutdown()


if __name__ == "__main__":
    main()
