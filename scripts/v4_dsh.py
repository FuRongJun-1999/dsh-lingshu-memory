"""用 DSH 的真实 Web 或 headless 会话和本机脚本应答器复验解压包。只使用临时目录。"""
import argparse
from contextlib import ExitStack
from queue import Queue
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic
from zipfile import ZipFile

from playwright.sync_api import sync_playwright, expect

if __package__:
    from .v4_qa import CPU_BROWSER, dsh_env, sandbox
else:
    from v4_qa import CPU_BROWSER, dsh_env, sandbox

class LocalReply(BaseHTTPRequestHandler):
    """只在回环提供合成工具调用。拒绝没有所需工具的会话。"""

    def log_message(self, *_):
        """功能名：省略调试输出。适用条件：合成会话。
        子功能：不记请求及头部。不适用条件：不采集用户诊断。
        """

    def do_POST(self):
        """功能名：生成确定性的模型协议应答。适用条件：本次 DSH 运行。
        子功能：解析宿主回送的工具原文，按顺序发送下一步或结束。不适用条件：不测模型智能。
        """
        host = self.server
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        try:
            tools = {t["name"] for t in data.get("tools", [])}
            if tools:
                assert {t.removeprefix("mcp__lingshu__") for t in tools if t.startswith("mcp__lingshu__")} == {
                    "identity", "recall", "remember", "memory_status", "forget", "reflect", "update_memory"}
            step = len(host.replies) if tools else 0
            if step:
                block = data["messages"][-1]["content"][-1]
                assert block["type"] == "tool_result" and not block.get("is_error"), str(block)[:220]
                result = block["content"]
                if isinstance(result, list):
                    result = result[0]["text"]
                host.replies[step-1] = json.loads(result)
            command, args = host.plan(host.replies) if tools else (None, "合成会场测试")
            frames = []
            if command:
                host.replies.append(None)
                block = dict(type="tool_use", id="call_"+str(step), name="mcp__lingshu__"+command, input={})
                delta = dict(type="input_json_delta", partial_json=json.dumps(args))
            else:
                block = dict(type="text", text="")
                delta = dict(type="text_delta", text=args)
            msg = dict(id="msg_"+str(step), type="message", role="assistant", model=data["model"],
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
                return "identity", dict(task=task)
            if len(results) > len(calls):
                return None, "已检查" + str(len(calls)) + "项"
            name, args = calls[len(results)-1]
            return name, dict(args, conversation=results[0]["conversation"])
        return next_call

    page.locator("#rail [data-id=persona]").click()
    page.locator("[data-v4=full]").click()
    expect(page.locator("[data-v4=full]")).to_be_disabled()
    _, private = chat("会场工作。这条只在当前会话记录，值为蓝牌。", steps("会场", [
        ("remember", dict(title="通行凭证", content="蓝牌", area="session")),
        ("recall", dict(query="通行凭证"))]))
    assert private[1]["status"] == "saved" and private[2]["items"][0]["content"] == "蓝牌"
    _, checks = chat("接待工作。先查本工作雨天约定，再明确跨工作查雨天和通行凭证。", steps("接待", [
        ("recall", dict(query="雨天")), ("recall", dict(query="雨天", cross=True)),
        ("recall", dict(query="通行凭证", cross=True))]))
    assert not checks[1]["items"] and not checks[3]["items"]
    item, = checks[2]["items"]
    assert item["content"] == sample and item["task"] == "会场"
    checkpoint("full access, scoped read, explicit cross-work with source, private note withheld")
    page.locator("[data-v4=ask]").click()
    expect(page.locator("[data-v4=ask]")).to_be_disabled()
    _, after = chat("会场工作。请记住设备交接需要复核。", steps("会场", [
        ("remember", dict(title="设备交接", content="需复核")), ("recall", dict(query="设备交接"))]))
    assert after[1]["status"] == "pending" and not after[2]["items"]
    page.locator("[data-v4=full]").click()
    expect(page.locator("[data-v4=full]")).to_be_disabled()
    page.locator("#rail [data-id=inbox]").click()
    expect(page.locator(".pr-card")).to_contain_text("设备交接")
    page.locator("[data-v4=deny]").click()
    expect(page.locator(".pr-card")).to_have_count(0)
    _, denied = chat("会场工作。核对被拒的设备交接事项。", steps("会场", [
        ("recall", dict(query="设备交接"))]))
    assert not denied[1]["items"]
    page.locator("#rail [data-id=persona]").click()
    page.locator("[data-v4=ask]").click()
    expect(page.locator("[data-v4=ask]")).to_be_disabled()
    checkpoint("revoked, no back approval, denial confirmed in sixth chat")


def drive(args, folder, host):
    """功能名：创建一次性真实宿主。适用条件：本机已安装 DSH、Node 和浏览器。
    子功能：由试用包复制单份服务配置，启动各个全新会话。不适用条件：不读取日常配置和凭据。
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
    exe = folder / "灵枢V4试用/lingshu-mcp.exe"
    env = sandbox(folder)
    options = dict(cwd=folder, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    studio = subprocess.Popen([exe, "--v4-test-studio"], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, env=env, **options)
    try:
        url = studio.stdout.readline().decode().strip()
        assert url.startswith("http://127.0.0.1:")
        checkpoint("Tk start, default instance")
        with sync_playwright() as pw, ExitStack() as stack:
            browser = pw.chromium.launch(args=CPU_BROWSER)
            stack.callback(browser.close)
            page = browser.new_page()
            page.set_default_timeout(8000)
            page.add_init_script("""Object.defineProperty(navigator, 'clipboard', {
                value: { writeText: async text => { window.copied = text; } }
            });""")
            page.goto(url)
            expect(page.locator("[data-v4=ask]")).to_be_disabled()
            page.locator("#rail [data-id=connect]").click()
            page.wait_for_function("document.querySelector('.pr textarea')?.value")
            expect(page.locator(".pr input:visible, .pr textarea:visible:not([readonly])")).to_have_count(0)
            page.locator(".pr-card button").click()
            services = json.loads(page.evaluate("window.copied"))["mcpServers"]
            assert list(services) == ["lingshu"] and set(services["lingshu"]) == {"command", "args"}
            assert Path(services["lingshu"]["command"]) == exe
            assert len(services["lingshu"]["args"]) == 2
            env = dsh_env(folder, args.node, host.server_port)
            cli = [args.node, args.dsh/"node_modules/@deepseek-ai/dsh/lib/bin.js"]
            if args.web:
                if __package__:
                    from .v4_dsh_web import connect, submit, web_page
                else:
                    from v4_dsh_web import connect, submit, web_page
                web = stack.enter_context(web_page(cli, env, folder, browser))
                checkpoint("blank DSH Web workspace")
                connect(web, page, services["lingshu"])
                checkpoint("four copy buttons, host form, seven tools confirmed")
            else:
                patch = folder/"client.yml"
                patch.write_text(json.dumps([dict(insert=[dict(id="mcp-"+name, name="@deepseek-ai/dsh-mcp-client",
                                      config=dict(serverName=name, transport="stdio", **entry))
                                      for name, entry in services.items()])]), encoding="utf8")
                checkpoint("copied single connection, automated host import")
            sample = "西门"+secrets.token_hex(4)
            def chat(prompt, plan):
                """功能名：跑一个新会话。适用条件：仅含本轮测试数据。
                子功能：等待真实工具结果与最终文本。不适用条件：不接用户会话。
                """
                host.replies, host.plan, host.error, host.finished = [], plan, "", Queue()
                if args.web:
                    answer = submit(web, prompt, host)
                else:
                    p = subprocess.run([*cli, "--profile", "headless", "--patch", patch,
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
                    return "identity", dict(task="会场")
                handle = results[0]["conversation"]
                if len(results) == 1:
                    return "remember", dict(conversation=handle, title="雨天", content=sample)
                if len(results) == 2:
                    return "recall", dict(conversation=handle, query="雨天")
                return None, results[1]["status"]

            def again(results):
                """功能名：另窗找回。适用条件：已批准。
                子功能：只从工具响应产生复述。不适用条件：不利用上一窗历史。
                """
                if not results:
                    return "identity", dict(task="会场")
                if len(results) == 1:
                    return "recall", dict(conversation=results[0]["conversation"], query="雨天")
                return None, results[1]["items"][0]["content"]

            answer, a = chat("请记住会场雨天在"+sample+"集合", first)
            assert answer == "pending" and a[2]["items"] == []
            checkpoint("first DSH chat, pending and invisible")
            page.locator("#rail [data-id=inbox]").click()
            page.locator("[data-v4=accept]").click()
            expect(page.locator(".pr-card")).to_have_count(0)
            checkpoint("approval click")
            answer, b = chat("会场雨天在哪里集合？", again)
            assert answer == sample and b[0]["conversation"] != a[0]["conversation"]
            checkpoint("new chat retrieved the random value")
            elapsed = monotonic()-start
            assert elapsed < 300
            print("PASS DSH", "Web" if args.web else "headless", "2 sessions, first recall in",
                  round(elapsed, 2), "s, synthetic responder")
            if args.extended:
                extended(page, chat, checkpoint, sample)
    finally:
        studio.stdin.close()
        assert studio.wait(timeout=15) == 0


def main():
    """功能名：运行离线联调。适用条件：同版压缩包。
    子功能：临时启动回环测试端。不适用条件：不访问远端模型。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("node", "dsh", "zip"):
        parser.add_argument(key, type=lambda p: Path(p).resolve())
    parser.add_argument("--web", action="store_true", help="通过空白 DSH 网页实际添加服务并发送对话")
    parser.add_argument("--extended", action="store_true", help="接着复核跨工作、私有记忆和撤权")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="灵枢 DSH ") as tmp, ThreadingHTTPServer(("127.0.0.1", 0), LocalReply) as host:
        Thread(target=host.serve_forever, daemon=True).start()
        try:
            host.finished = Queue()
            drive(args, Path(tmp), host)
        finally:
            host.shutdown()


if __name__ == "__main__":
    main()
