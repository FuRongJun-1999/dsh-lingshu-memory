"""仅在临时 CODEX_HOME 内用 Codex 应用服务直调七个工具。无模型请求。"""
import argparse
from contextlib import ExitStack
import os
from pathlib import Path
import json
import queue
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
import tomllib
from unittest.mock import patch

from playwright.sync_api import sync_playwright

from lingshu.adapters.connection import configuration
from lingshu.adapters.instance import open_instance
from lingshu.desktop import LocalStudio
from lingshu.persona import Persona

if __package__:
    from .v4_qa import CPU_BROWSER, click_assistant, sandbox, trial_studio
else:
    from v4_qa import CPU_BROWSER, click_assistant, sandbox, trial_studio

def exercise(executable, tmp, bundle=None, fresh=False):
    """功能名：验证 Codex 实际接入。适用条件：已安装可执行程序。
    子功能：从空白设置或已有其他服务起步，只用首页按钮安装。不适用条件：不使用日常登录或访问外部模型。
    """
    with ExitStack() as stack:
        if bundle:
            exe = bundle.resolve() / "lingshu-mcp.exe"
            url, home = stack.enter_context(trial_studio(exe, tmp))
        else:
            home = tmp.resolve()
            stack.enter_context(patch.dict(os.environ, dict(CODEX_HOME=str(home / ".codex"),
                                                         DSH_HOME=str(home / ".dsh"))))
            studio = LocalStudio()
            url = studio.start("new_instance", home / "Lingshu/default")
            stack.callback(studio.stop)
        env = sandbox(home)
        path = home / ".codex/config.toml"
        assert not path.exists()
        if not fresh:
            secondary = home / "另一人格"
            open_instance(secondary, create=True)
            if bundle:
                other = subprocess.check_output([exe, "--instance", secondary, "--print-config", "toml"],
                                                cwd=home, env=env, encoding="utf8", timeout=15,
                                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            else:
                other = configuration(secondary, "toml")
            prior = other.replace("[mcp_servers.lingshu]", "[mcp_servers.second]").encode()
            path.parent.mkdir()
            path.write_bytes(prior)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=CPU_BROWSER)
            try:
                click_assistant(browser.new_page(), url, "Codex")
            finally:
                browser.close()
        assert not (home / ".dsh").exists()
        assert fresh or path.read_bytes().startswith(prior)
        servers = tomllib.loads(path.read_text(encoding="utf-8"))["mcp_servers"]
        assert set(servers) == ({"lingshu"} if fresh else {"lingshu", "second"})
        root = home / "Lingshu/default"
        assert servers["lingshu"]["args"][-2:] == ["--instance", str(root)]
        if bundle:
            assert Path(servers["lingshu"]["command"]) == exe
        verify(executable, home, env, Persona(open_instance(root)), fresh)


def verify(executable, tmp, env, owner, fresh):
    """功能名：通过 Codex 核对工具。适用条件：临时用户已从工作台点击连接。
    子功能：仅对当前进程关闭遥测并指向不可用的应答地址，核对双线程和可选第二人格。不适用条件：不发起模型轮次。
    """
    options = ["-c", 'model_provider="offline"', "-c", 'model="no-inference"', "-c", "analytics.enabled=false",
               "-c", 'model_providers.offline={name="offline",base_url="http://127.0.0.1:1/v1",wire_api="responses"}']
    messages = queue.Queue()
    proc = subprocess.Popen([executable, "app-server", *options], cwd=tmp, env=env, text=True, encoding="utf8",
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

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
            item = messages.get(timeout=max(1, deadline-monotonic()))
            assert item is not None, "process stopped"
            if item.get("id") == serial and "method" not in item:
                assert "error" not in item, (method, item.get("error"))
                return item["result"]
            if "method" in item and "id" in item:
                raise RuntimeError("Unexpected server request " + item["method"])

    def start():
        """功能名：新开测试线程。适用条件：本机应用服务已握手。
        子功能：使用临时线程发现唯一服务及七个工具。不适用条件：不发起模型轮次。
        """
        result = invoke("thread/start", ephemeral=True, cwd=str(tmp))
        thread = result["thread"]["id"]
        rows = invoke("mcpServerStatus/list", threadId=thread, serverName="lingshu", detail="full")["data"]
        assert len(rows) == 1 and len(rows[0]["tools"]) == 7, [(r["name"], len(r["tools"])) for r in rows]
        return thread

    def tool(thread, method, *, server="lingshu", **kwargs):
        """功能名：调用实际助手工具。适用条件：已知临时线程及工具参数。
        子功能：核对失败标记并读取返回文本。不适用条件：不通过应用服务器修改开关。
        """
        print("calling", method, flush=True)
        reply = invoke("mcpServer/tool/call", threadId=thread, server=server, tool=method, arguments=kwargs)
        assert not reply.get("isError"), method
        return json.loads(reply["content"][0]["text"])
    try:
        invoke("initialize", clientInfo=dict(name="v4_qa", title="Test", version="1"),
               capabilities=dict(experimentalApi=True))
        invoke("initialized")
        first = start()
        print("PASS Codex discovery", flush=True)
        a = tool(first, "identity", task="庭院")["conversation"]
        assert tool(first, "remember", conversation=a, title="雨天", content="改到大厅")["status"] == "pending"
        assert not tool(first, "recall", conversation=a, query="雨天")["items"]
        owner.batch(owner.dashboard()["pending"], True)
        owner.switch("full", 0)
        assert tool(first, "remember", conversation=a, title="仅本次", content="私有", area="session")["status"] == "saved"
        second = start()
        b = tool(second, "identity", task="庭院")["conversation"]
        assert tool(second, "recall", conversation=b, query="雨天")["items"][0]["content"] == "改到大厅"
        assert not tool(second, "recall", conversation=b, query="仅本次", cross=True)["items"]
        c = tool(second, "identity", task="展览")["conversation"]
        assert not tool(second, "recall", conversation=c, query="雨天")["items"]
        assert tool(second, "recall", conversation=c, query="雨天", cross=True)["items"][0]["task"] == "庭院"
        owner.switch("ask", 1)
        assert tool(first, "memory_status")["mode"] == "ask"
        assert tool(first, "remember", conversation=a, title="权限收回后", content="仅为待办")["status"] == "pending"
        assert not tool(second, "recall", conversation=b, query="权限收回后")["items"]
        if not fresh:
            other = tool(second, "identity", task="庭院", server="second")["conversation"]
            assert not tool(second, "recall", conversation=other, query="雨天", cross=True, server="second")["items"]
            assert tool(second, "memory_status", server="second")["persona"] != owner.store.scope.owner
            print("PASS independent persona on second MCP server", flush=True)
        for thread in (first, second):
            invoke("thread/unsubscribe", threadId=thread)
        print("PASS Codex temporary threads x2, approval, switch, scoped recall and cross-read")
    finally:
        proc.stdin.close()
        try:
            proc.wait(timeout=7)
        except subprocess.TimeoutExpired:
            proc.terminate()
            proc.wait(timeout=5)
        collector.join(timeout=2)
        if not collector.is_alive():
            proc.stdout.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("codex", type=Path)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--fresh", action="store_true", help="无旧文件、无第二服务")
    args = parser.parse_args()
    tmp = TemporaryDirectory(prefix="灵枢 Codex ")
    try:
        exercise(args.codex, Path(tmp.name), args.bundle, args.fresh)
    finally:
        for attempt in range(81):
            try:
                tmp.cleanup()
                break
            except PermissionError:
                if attempt == 80:
                    raise
                sleep(0.25)
