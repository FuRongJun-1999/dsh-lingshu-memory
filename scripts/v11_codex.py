"""Codex 真实线程和协议回环。仅合成测试，不访问模型。"""

from contextlib import contextmanager, ExitStack
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic

from unittest.mock import patch

from playwright.sync_api import sync_playwright
from lingshu.adapters.instance import open_instance
from lingshu.desktop import LocalStudio
from lingshu.persona import Persona
from scripts.v4_qa import CPU_BROWSER, click_assistant
from scripts.v4_codex import offline
from scripts.v11_probe import MARKER


class Reply(BaseHTTPRequestHandler):
    """回环固定应答。"""

    def log_message(self, *args):
        """功能名：禁用请求日志。适用条件：临时协议应答。
        子功能：不保存宿主输入。不适用条件：不提供诊断日志。
        """

    def do_POST(self):
        """功能名：测试真实聊天工具与首轮指令。适用条件：临时线程向本机脚本发送合成请求。
        子功能：核对服务说明位置，发出工具调用并提取结果。不适用条件：不调用模型、不评估模型行为。
        """
        host = self.server
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        i = host.i
        if i == 0:
            (namespace,) = [t for t in data["tools"] if t.get("name") == "mcp__lingshu"]
            host.context = namespace.get("description", "")
            if hasattr(host, "observe"):
                host.observe(data)
        elif i == 1:
            host.output = data["input"][-1]["output"]
        frames = []

        def frame(event, **d):
            """功能名：编码固定事件。适用条件：单轮测试应答。
            子功能：按顺序追加流式结果。不适用条件：不转发其他请求。
            """
            obj = {"type": "response." + event, "sequence_number": len(frames), **d}
            frames.append(
                "event: " + obj["type"] + "\ndata: " + json.dumps(obj) + "\n\n"
            )

        res = dict(
            id="resp_" + str(host.turn) + "_" + str(i),
            object="response",
            created_at=1770000000,
            model="no-inference",
        )
        frame("created", response=dict(**res, status="in_progress", output=[]))
        if i == 0:
            # 测试仅可指定普通只读查询。默认仍由固定的状态查询核对连接。
            query = getattr(host,"fixed_recall",None)
            params = json.dumps({"query":query},ensure_ascii=False) if query else "{}"
            item = dict(
                type="function_call",
                id="fc_" + str(host.turn),
                namespace="mcp__lingshu",
                name="recall" if query else "memory_status",
                call_id="call_" + str(host.turn),
                arguments=params,
            )
            frame(
                "output_item.added",
                item=dict(item, arguments="", status="in_progress"),
                output_index=0,
            )
            frame(
                "function_call_arguments.delta",
                delta=params,
                item_id="fc_" + str(host.turn),
                output_index=0,
            )
            frame(
                "function_call_arguments.done",
                arguments=params,
                item_id="fc_" + str(host.turn),
                output_index=0,
            )
        else:
            item = dict(
                type="message",
                role="assistant",
                id="msg_" + str(host.turn),
                content=[dict(type="output_text", text="OK", annotations=[])],
            )
            frame(
                "output_item.added",
                item=dict(item, content=[], status="in_progress"),
                output_index=0,
            )
            frame(
                "output_text.delta",
                delta="OK",
                content_index=0,
                item_id="msg_" + str(host.turn),
                output_index=0,
            )
        frame("output_item.done", item=dict(item, status="completed"), output_index=0)
        frame(
            "completed",
            response=dict(
                **res,
                status="completed",
                output=[item],
                usage=dict(input_tokens=13, output_tokens=3, total_tokens=16),
            ),
        )
        payload = "".join(frames).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        host.i += 1
        self.wfile.write(payload)


@contextmanager
def application(tmp, executable, host):
    """功能名：启动隔离应用服务器。适用条件：临时 Codex 主目录和回环应答。
    子功能：无外部鉴权、无自动批准，验证版本、握手和响应编号。不适用条件：不启动用户服务。
    """
    env = offline(tmp)
    options = [
        "-c",
        'model_provider="offline"',
        "-c",
        'model="no-inference"',
        "-c",
        "analytics.enabled=false",
        "-c",
        'model_providers.offline={name="offline",base_url="http://127.0.0.1:PORT/v1",wire_api="responses"}',
    ]
    options[-1] = options[-1].replace("PORT", str(host.server_port))
    messages = queue.Queue()
    proc = subprocess.Popen(
        [executable, "app-server", *options],
        cwd=tmp,
        env=env,
        text=True,
        encoding="utf8",
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )

    def collect():
        """功能名：收取应用服务回复。适用条件：已启动隔离进程。
        子功能：按行解码并投递到队列，结束发送标记。不适用条件：不写入真实对话。
        """
        for line in proc.stdout:
            messages.put(json.loads(line))
        messages.put(None)

    collector = Thread(target=collect, daemon=True)
    collector.start()
    serial = 0

    def invoke(method, **params):
        """功能名：对应请求和响应。适用条件：临时应用协议连接。
        子功能：按序号等待并限时拦截未预期反向请求。不适用条件：不自动批准宿主请求。
        """
        nonlocal serial
        serial += 1
        request = dict(method=method, params=params)
        if method != "initialized":
            request["id"] = serial
        print(json.dumps(request), file=proc.stdin, flush=True)
        deadline = monotonic() + 30
        while "id" in request:
            if monotonic() >= deadline:
                raise TimeoutError(method)
            item = messages.get(timeout=max(1, deadline - monotonic()))
            assert item is not None, "process stopped"
            if item.get("id") == serial and "method" not in item:
                assert "error" not in item, (method, item.get("error"))
                return item["result"]
            if "method" in item and "id" in item:
                raise RuntimeError("Unexpected server request " + item["method"])

    try:
        invoke(
            "initialize",
            clientInfo=dict(name="v4_qa", title="Test", version="1"),
            capabilities=dict(experimentalApi=True),
        )
        invoke("initialized")
        yield invoke, messages
    finally:
        proc.stdin.close()
        try:
            proc.wait(6)
        except subprocess.TimeoutExpired:
            proc.terminate()
            proc.wait(6)
        collector.join(timeout=4)


def current(tmp, invoke, thread=None):
    """功能名：建立或恢复测试线程。适用条件：临时配置下的真实应用服务。
    子功能：核对线程号与七个工具。不适用条件：不读取日常会话。
    """
    opts = dict(cwd=str(tmp), approvalPolicy="never", sandbox="read-only")
    if thread:
        a = invoke("thread/resume", threadId=thread, **opts)
    else:
        a = invoke("thread/start", ephemeral=False, **opts)
    tid = a["thread"]["id"]
    assert not thread or thread == tid
    st = invoke(
        "mcpServerStatus/list", threadId=tid, serverName="lingshu", detail="full"
    )["data"]
    assert len(st) == 1 and len(st[0]["tools"]) == 7
    return tid


def turn(invoke, messages, host, tid, *, text="核对本周的计划"):
    """功能名：跑一轮真实 Codex 协议。适用条件：合成开头、固定命名空间调用。
    子功能：核对发出的上下文和实际返回的工具值，意外审批中止。不适用条件：不代用户同意任何请求。
    """
    host.i, host.output, host.context = 0, None, None
    host.turn += 1
    invoke(
        "turn/start",
        threadId=tid,
        input=[dict(type="text", text=text, text_elements=[])],
    )
    end = monotonic() + 25
    while monotonic() < end:
        row = messages.get(timeout=15)
        method = row.get("method")
        if "id" in row:
            raise ValueError("request " + method)
        if method == "turn/completed" and row["params"]["threadId"] == tid:
            assert row["params"]["turn"]["status"] == "completed"
            break
    else:
        raise TimeoutError("turn")
    assert host.i == 2 and isinstance(host.output, list)
    return json.loads(host.output[-1]["text"])


def exercise(tmp, executable, host):
    """功能名：对照直调与聊天内调用。适用条件：独立的合成配置与测试服务。
    子功能：验证工具元数据、首轮说明、双线程与重启恢复。不适用条件：不以应用直调代替聊天内调用。
    """
    home = Path(offline(tmp)["CODEX_HOME"])
    home.mkdir()
    config = (
        "[mcp_servers.lingshu]\ncommand = "
        + json.dumps(sys.executable)
        + "\nargs = "
        + json.dumps(
            ["-X", "utf8", "-I", "-B", str(Path(__file__).with_name("v11_probe.py"))],
            ensure_ascii=False,
        )
        + "\n"
    )
    (home / "config.toml").write_text(config, encoding="utf8")

    def check(tid):
        """功能名：验证同一聊天的实收证据。适用条件：知道合成线程编号。
        子功能：对比直调与实际聊天派发的宿主字段和摘要。不适用条件：不依赖当前窗口或临时会话编号。
        """
        direct = invoke(
            "mcpServer/tool/call",
            threadId=tid,
            server="lingshu",
            tool="memory_status",
            arguments={},
        )
        first = json.loads(direct["content"][0]["text"])
        reply = turn(invoke, messages, host, tid)
        key = sha256(("codex/" + tid).encode()).hexdigest()
        assert (
            first["proof"] == reply["proof"] == sha256((key + key).encode()).hexdigest()
        )
        assert first["host"] == reply["host"] == "codex"
        assert "threadId" in first["keys"] and {"threadId", "sessionId"} <= set(
            reply["keys"]
        )
        assert host.context.count(MARKER) == 1
        return reply["proof"]

    with application(tmp, executable, host) as (invoke, messages):
        a = current(tmp, invoke)
        one = check(a)
        b = current(tmp, invoke)
        two = check(b)
        assert one != two and check(a) == one
        print(
            "PASS two real threads A-B-A, direct threadId, chat sessionId and threadId, first namespace description",
            flush=True,
        )
    with application(tmp, executable, host) as (invoke, messages):
        assert check(current(tmp, invoke, b)) == two
        assert check(current(tmp, invoke, a)) == one
        print("PASS restart B-A, restored and checked original thread identities")


@contextmanager
def responder():
    """功能名：回收标准协议测试进程。适用条件：本地 CPU 隔离测试。
    子功能：仅绑定回环单端口，退出即停止。不适用条件：不充当模型服务。
    """
    if not __debug__ or os.environ.get("CUDA_VISIBLE_DEVICES") != "-1":
        raise SystemExit("请在隔离 CPU 验收环境中运行")
    with ThreadingHTTPServer(("127.0.0.1", 0), Reply) as host:
        host.turn = 0
        Thread(target=host.serve_forever, daemon=True).start()
        try:
            yield host
        finally:
            host.shutdown()


def connect(tmp, executable, host):
    """功能名：真实 Codex 一键接入。适用条件：临时工作台和临时 Codex 空配置。
    子功能：重开前后核对两聊天、私有记录、首轮说明和无输入接入。不适用条件：不使用真实账户和用户资料。
    """
    env = offline(tmp)
    root = tmp / "Lingshu/default"

    def tool(tid, name, **kwargs):
        """功能名：同线程直调。适用条件：已启动应用服务器且返回线程编号。
        子功能：检查临时线程作用域和结果。不适用条件：不通过应用服务器批准持久化申请。
        """
        result = invoke(
            "mcpServer/tool/call",
            threadId=tid,
            server="lingshu",
            tool=name,
            arguments=kwargs,
        )
        assert not result["isError"], name
        return json.loads(result["content"][0]["text"])

    with ExitStack() as stack:
        stack.enter_context(
            patch.dict(os.environ, {k: env[k] for k in ("DSH_HOME", "CODEX_HOME")})
        )
        browser = stack.enter_context(sync_playwright()).chromium.launch(
            args=CPU_BROWSER
        )
        stack.callback(browser.close)
        studio = LocalStudio()
        url = studio.start("new_instance", root)
        stack.callback(studio.stop)
        click_assistant(browser.new_page(), url, "Codex")
        owner = Persona(open_instance(root))
        path = Path(env["CODEX_HOME"]) / "config.toml"
        raw = path.read_bytes()
        state = owner.local("assistant", dict(host="codex", action="connect"))
        assert state["state"] == "ready" and path.read_bytes() == raw
        with application(tmp, executable, host) as (invoke, messages):
            a = current(tmp, invoke)
            first = turn(invoke, messages, host, a)
            assert first["mode"] == "ask" and "灵枢记忆" in host.context
            assert first["chat_code"] == tool(a, "identity")["chat_code"]
            owner.switch("full", 0)
            saved = tool(
                a, "remember", title="合成便签", content="私人信纸", area="session"
            )
            assert saved["status"] == "saved"
            b = current(tmp, invoke)
            second = turn(invoke, messages, host, b)
            assert (
                second["chat_code"] != first["chat_code"]
                and "conversation" not in second
            )
            assert not tool(b, "recall", query="私人信纸", cross=True)["items"]
            assert tool(a, "recall", query="私人信纸")["items"][0]["id"] == saved["id"]
        with application(tmp, executable, host) as (invoke, messages):
            for tid, row in ((b, second), (a, first)):
                assert (
                    turn(invoke, messages, host, current(tmp, invoke, tid))["chat_code"]
                    == row["chat_code"]
                )
                notes = tool(tid, "recall", query="私人信纸", cross=True)["items"]
                assert [n["id"] for n in notes] == ([saved["id"]] if tid == a else [])
        assert len(owner.dashboard()["conversations"]) == 2
        assert (
            owner.local(
                "assistant",
                dict(host="codex", action="disconnect", stamp=state["stamp"]),
            )["state"]
            == "available"
        )
        assert not path.exists()
        print(
            "PASS Codex default ask, repeated click idempotent, two chats, restart B-A, private scope, restored"
        )


if __name__ == "__main__":
    with TemporaryDirectory(prefix="lingshu-codex-") as tmp, responder() as host:
        (connect if "connect" in sys.argv else exercise)(Path(tmp), sys.argv[1], host)
