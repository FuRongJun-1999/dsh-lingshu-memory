"""用 DSH 的真实 headless 会话和本机脚本应答器复验解压包。只使用临时目录。"""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic
from zipfile import ZipFile

from playwright.sync_api import sync_playwright, expect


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
        except Exception as exc:
            host.error = str(exc) or "unexpected message "+str(list(data))+" "+str(data.get("tools", [{}])[-1])[:130]
            self.send_error(400)


def drive(args, folder, host):
    """功能名：创建一次性真实宿主。适用条件：本机已安装 DSH、Node 和浏览器。
    子功能：由试用包复制单份服务配置，启动各个全新会话。不适用条件：不读取日常配置和凭据。
    """
    start = monotonic()
    with ZipFile(args.zip) as archive:
        archive.extractall(folder)
    exe = folder / "灵枢V4试用/lingshu-mcp.exe"
    env = {k: v for k, v in os.environ.items() if k.upper() in
           {"SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "PATHEXT", "COMSPEC"}}
    env.update(PATH=str(Path(env["SYSTEMROOT"])/"System32"), TEMP=str(folder), TMP=str(folder),
               HOME=str(folder), USERPROFILE=str(folder), LOCALAPPDATA=str(folder), APPDATA=str(folder))
    options = dict(cwd=folder, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    studio = subprocess.Popen([exe, "--v4-test-studio"], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, env=env, **options)
    try:
        url = studio.stdout.readline().decode().strip()
        assert url.startswith("http://127.0.0.1:")
        with sync_playwright() as browser:
            page = browser.chromium.launch().new_page()
            page.set_default_timeout(8000)
            page.add_init_script("""Object.defineProperty(navigator, 'clipboard', {
                value: { writeText: async text => { window.copied = text; } }
            });""")
            page.goto(url)
            page.locator("#rail [data-id=connect]").click()
            page.wait_for_function("document.querySelector('.pr textarea')?.value")
            page.locator(".pr-card button").click()
            services = json.loads(page.evaluate("window.copied"))["mcpServers"]
            assert list(services) == ["lingshu"] and set(services["lingshu"]) == {"command", "args"}
            assert Path(services["lingshu"]["command"]) == exe
            assert len(services["lingshu"]["args"]) == 2
            env.update(PATH=str(args.node.parent)+os.pathsep+env["PATH"], DSH_HOME=str(folder/"sandbox"),
                       DEEPSEEK_API_KEY="fixture", DO_NOT_TRACK="1", DSH_TELEMETRY="0",
                       DEEPSEEK_BASE_URL="http://127.0.0.1:"+str(host.server_port))
            cli = [args.node, args.dsh/"node_modules/@deepseek-ai/dsh/lib/bin.js", "--profile", "headless"]
            patch = folder/"client.yml"
            patch.write_text(json.dumps([dict(insert=[dict(id="mcp-"+name, name="@deepseek-ai/dsh-mcp-client",
                                  config=dict(serverName=name, transport="stdio", **entry))
                                  for name, entry in services.items()])]), encoding="utf8")
            sample = "西门"+secrets.token_hex(4)
            def chat(prompt, plan):
                """功能名：跑一个新会话。适用条件：仅含本轮测试数据。
                子功能：等待真实工具结果与最终文本。不适用条件：不接用户会话。
                """
                host.replies, host.plan, host.error = [], plan, ""
                p = subprocess.run([*cli, "--patch", patch, "--approval-policy", "never", prompt],
                                   env=env, capture_output=True, encoding="utf8", errors="replace",
                                   timeout=45, **options)
                assert not host.error and p.returncode == 0, (host.error, p.stderr[-950:], p.stdout[-220:])
                assert host.replies and all(host.replies)
                return p.stdout.strip(), host.replies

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
            page.locator("#rail [data-id=inbox]").click()
            page.locator("[data-v4=accept]").click()
            expect(page.locator(".pr-card")).to_have_count(0)
            answer, b = chat("会场雨天在哪里集合？", again)
            assert answer == sample and b[0]["conversation"] != a[0]["conversation"]
            elapsed = monotonic()-start
            print("PASS DSH headless 2 sessions, first recall in", round(elapsed, 2), "s, synthetic responder")
            assert elapsed < 300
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
    args = parser.parse_args()
    with TemporaryDirectory(prefix="灵枢 DSH ") as tmp, ThreadingHTTPServer(("127.0.0.1", 0), LocalReply) as host:
        Thread(target=host.serve_forever, daemon=True).start()
        try:
            drive(args, Path(tmp), host)
        finally:
            host.shutdown()


if __name__ == "__main__":
    main()
