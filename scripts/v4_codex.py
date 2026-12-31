"""仅在临时 CODEX_HOME 内用 Codex 应用服务直调七个工具。无模型请求。"""
import argparse
from contextlib import ExitStack
import os
import sys
from pathlib import Path
import json
import queue
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
import tomllib
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright
import psutil

from lingshu.adapters.assistant import setup
from lingshu.adapters.connection import configuration
from lingshu.adapters.instance import open_instance
from lingshu.desktop import LocalStudio
from lingshu.persona import Persona

if __package__:
    from .v4_qa import CPU_BROWSER, click_assistant, sandbox, service_cycle, trial_studio
else:
    from v4_qa import CPU_BROWSER, click_assistant, sandbox, service_cycle, trial_studio

def offline(home):
    """功能名：隔离 Codex 验收。适用条件：本次生成的 Windows 临时目录。
    子功能：限制插件目录同步和交互，隔离凭据、缓存和工作目录。不适用条件：不修改本机全局设置。
    """
    env = sandbox(home)
    env.update(GIT_ALLOW_PROTOCOL="file", GIT_TERMINAL_PROMPT="0", GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=str(home / ".gitconfig"), HTTP_PROXY="http://127.0.0.1:1",
               HTTPS_PROXY="http://127.0.0.1:1", ALL_PROXY="http://127.0.0.1:1", NO_PROXY="127.0.0.1,localhost")
    return env


def native_edits(executable, tmp):
    """功能名：验证宿主自己编辑设置后仍能管理连接。适用条件：独立的合成设置，另行验证首次接入。
    子功能：用 Codex 新建、移除其他条目和灵枢本身，核对复连和保留。不适用条件：不操作用户的服务或运行新增的命令。
    """
    samples = ("", "# hello\n[features]\nplugins = false", "mcp_servers = {}\n", "[mcp_servers]\n",
               "# keep\r\n[features]\r\nplugins = false\r\n", 'mcp_servers = { old = {command="old"} } # keep\n')
    for i, sample in enumerate(samples):
        home = tmp.resolve() / str(i)
        env = offline(home)
        path = home / ".codex/config.toml"
        path.parent.mkdir(parents=True)
        path.write_bytes(sample.encode())
        root = home / "instance"
        open_instance(root, create=True)
        with patch.dict(os.environ, env):
            assert setup(root, dict(host="codex", action="connect"))["state"] == "ready"
            for *command, expected in (("add", "another", "--", "example-tool", "--hello", "ready"),
                                       ("remove", "another", "ready"), ("remove", "lingshu", "available")):
                subprocess.run([executable, "mcp", *command], cwd=home, env=env, capture_output=True,
                               check=True, timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                assert setup(root, dict(host="codex", action="status"))["state"] == expected
            ready = setup(root, dict(host="codex", action="connect"))
            assert ready["state"] == "ready"
            assert setup(root, dict(host="codex", action="disconnect", stamp=ready["stamp"]))["state"] == "available"
            after = tomllib.loads(path.read_text(encoding="utf8")) if path.exists() else {}
            before = tomllib.loads(sample)
            after.setdefault("mcp_servers", {})
            before.setdefault("mcp_servers", {})
            assert before == after
    print("PASS native Codex settings edits, reconnect and disconnect x6")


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
        connect(executable, url, home, bundle, fresh)


def probe_config(home):
    """功能名：提供无人格的既有服务。适用条件：隔离 Codex 和带 MCP 库的验收解释器。
    子功能：只回显合成只读状态，验证其他服务可与七工具同时调用。不适用条件：不读取或执行任何用户配置。
    """
    probe = home / "probe.py"
    probe.write_text(
        'from mcp.server.mcpserver import MCPServer\n'
        'app = MCPServer("probe")\n'
        '@app.tool()\n'
        'def check():\n'
        '    return \'{"fixture":true}\'\n'
        'app.run(transport="stdio")\n', encoding="utf8"
    )
    return ("[mcp_servers.probe]\ncommand = " + json.dumps(sys.executable)
            + "\nargs = " + json.dumps(["-I", "-B", "-X", "utf8", str(probe)]) + "\n").encode()


def two_personas(executable, home, env, owner, page, path, exe, previous):
    """功能名：已有第二人格时不能把两份身份交给同一聊天。适用条件：临时服务已完成一次七工具及断开验收。
    子功能：验证受管连接暂停、既有服务仍可用、跨库读不到原件和断开逐字恢复。不适用条件：不接管手工连接。
    """
    from scripts.v11_profile import confirmed
    secondary = home / "另一人格"
    confirmed(owner, "edit", prompt="蓝本整理员，按顺序核对。")
    confirmed(Persona(open_instance(secondary, create=True)), "edit", prompt="青叶校对员，先查原稿。")
    if exe:
        other = subprocess.check_output([exe, "--instance", secondary, "--print-config", "toml"],
                                        cwd=home, env=env, encoding="utf8", timeout=15,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    else:
        other = configuration(secondary, "toml")
    prior = path.read_bytes() + other.replace("[mcp_servers.lingshu]", "[mcp_servers.second]").encode()
    path.write_bytes(prior)
    page.get_by_role("button", name="连接 Codex", exact=True).click()
    expect(page.get_by_role("button", name="断开 Codex", exact=True)).to_be_enabled()
    assert path.read_bytes().startswith(prior)
    assert set(tomllib.loads(path.read_text(encoding="utf8"))["mcp_servers"]) == {"lingshu", "second", "probe"}
    expect(page.locator("[data-held=true]")).to_contain_text("人格冲突", timeout=10000)
    page.locator("[data-choice=review]").click()
    modal = page.get_by_role("dialog", name="选择助手人格")
    expect(modal).to_contain_text("另一个灵枢服务")
    expect(modal).to_contain_text("蓝本整理员")
    expect(modal.locator("[data-pick=independent]")).to_be_visible()
    expect(modal.locator("[data-pick=use]")).to_have_count(0)
    modal.locator("[data-pick=close]").click()
    before = owner.dashboard()["revision"]
    verify(executable, home, env, owner, False, None, page, previous=previous)
    assert before == owner.dashboard()["revision"]
    page.once("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name="断开 Codex", exact=True).click()
    expect(page.get_by_role("button", name="连接 Codex", exact=True)).to_be_enabled()
    assert path.read_bytes() == prior
    print("PASS Codex pre-existing persona and ordinary service both restored byte-for-byte")


def connect(executable, url, home, bundle, fresh, shared=None, *, separate_home=False):
    """功能名：点击接入后运行客户端。适用条件：隔离的工作台已启动。
    子功能：复用同一工作台核对默认或独立 DSH 的已批记忆，检查断开后其余设置。不适用条件：不复用助手会话。
    """
    exe = bundle.resolve() / "lingshu-mcp.exe" if bundle else None
    dsh = home / ("dsh-home/profiles/web" if separate_home else ".dsh") / "cordis.patch.yml"
    label = "（用户目录网页版）" if separate_home else ""
    original = dsh.read_bytes() if shared else None
    if separate_home:
        from lingshu.adapters.assistant_document import inspect
        document = inspect("dsh", original.decode("utf8"))
        assert document.managed and document.entry is not None
        before = document.base.encode("utf8")
    env = offline(home)
    path = home / ".codex/config.toml"
    assert not path.exists()
    if not fresh:
        prior = probe_config(home)
        path.parent.mkdir()
        path.write_bytes(prior)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=CPU_BROWSER)
        try:
            page = browser.new_page()
            click_assistant(page, url, "Codex")
            assert fresh or path.read_bytes().startswith(prior)
            servers = tomllib.loads(path.read_text(encoding="utf-8"))["mcp_servers"]
            assert set(servers) == ({"lingshu"} if fresh else {"lingshu", "probe"})
            root = home / "Lingshu/default"
            if shared and (home/"AppData/Local/Lingshu/default").is_dir():
                root=home/"AppData/Local/Lingshu/default"
            assert "--codex" in servers["lingshu"]["args"]
            assert servers["lingshu"]["args"][-2:] == ["--instance", str(root)]
            if bundle:
                assert Path(servers["lingshu"]["command"]) == exe
            owner = Persona(open_instance(root))
            previous = verify(executable, home, env, owner, fresh, shared, page)
            page.locator("#rail [data-id=connect]").click()
            page.once("dialog", lambda dialog: dialog.accept())
            page.get_by_role("button", name="断开 Codex", exact=True).click()
            expect(page.get_by_role("button", name="连接 Codex", exact=True)).to_be_enabled()
            assert not path.exists() if fresh else path.read_bytes() == prior
            assert dsh.read_bytes() == original if shared else not dsh.parent.exists()
            if shared:
                page.once("dialog", lambda dialog: dialog.accept())
                page.get_by_role("button", name="断开 DSH" + label, exact=True).click()
                expect(page.get_by_role("button", name="连接 DSH" + label, exact=True)).to_be_enabled()
                if separate_home:
                    assert dsh.read_bytes() == before and not (home / "dsh-home/cordis.patch.yml").exists()
                else:
                    assert not dsh.exists()
            print("PASS disconnect restored original settings", flush=True)
            if not fresh:
                two_personas(executable, home, env, owner, page, path, exe, previous)
        finally:
            browser.close()


def verify(executable, tmp, env, owner, fresh, shared, page, *, previous=None):
    """功能名：通过 Codex 核对工具。适用条件：临时用户已从工作台点击连接。
    子功能：仅在离线进程直调工具，通过已打开的工作台核对自动待批和保存提示，复查双线程与第二人格。不适用条件：不发起模型轮次。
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
        assert not reply.get("isError"), (method, reply.get('content'))
        return json.loads(reply["content"][0]["text"])
    try:
        invoke("initialize", clientInfo=dict(name="v4_qa", title="Test", version="1"),
               capabilities=dict(experimentalApi=True))
        invoke("initialized")
        first = start()
        print("PASS Codex discovery", flush=True)
        if not fresh:
            assert tool(first, "check", server="probe") == {"fixture": True}
        if previous:
            for method in ("identity", "memory_status", "remember", "recall", "update_memory", "reflect", "forget"):
                reply = invoke("mcpServer/tool/call", threadId=first, server="lingshu", tool=method, arguments={})
                denied = json.loads(reply["content"][0]["text"])
                assert reply.get("isError") and denied["reason"] == "persona_conflict", (method, denied)
                assert "人格管理" in denied["hint"] and "庭院" not in str(denied)
            other = tool(first, "identity", server="second")
            assert other["chat_code"] != previous["chat_code"] and "conversation" not in other
            assert not tool(first, "recall", query="庭院安排", cross=True, server="second")["items"]
            assert tool(first, "memory_status", server="second")["persona"] != owner.store.scope.owner
            invoke("thread/unsubscribe", threadId=first)
            print("PASS persona_conflict for all seven, second MCP isolated, ordinary probe unaffected")
            return
        if shared:
            proof = tool(first, "identity")
            assert proof["reason"]=="host" and "conversation" not in proof
            assert not tool(first, "recall", query="雨天")["items"]
            assert tool(first, "recall", query="雨天",cross=True)["items"][0]["content"] == shared
            assert not tool(first, "recall", query="通行凭证", cross=True)["items"]
            assert tool(first,"identity")["chat_code"]==proof["chat_code"]
            print("PASS explicit DSH to Codex resume, private note withheld, same thread preserved", flush=True)
        a = tool(first, "identity")
        assert a["reason"]=="host" and "conversation" not in a
        page.locator("#rail [data-id=inbox]").click()
        expect(page.locator(".pr-empty")).to_be_visible()
        assert tool(first, "remember", matter="庭院", title="庭院安排", part="library", content="改到大厅")["status"] == "pending"
        assert not tool(first, "recall", query="庭院安排")["items"]
        expect(page.locator(".pr-card")).to_contain_text("庭院安排")
        page.locator(".pr-card [data-v4=accept]").click()
        expect(page.locator(".pr-empty")).to_be_visible()
        page.locator("#rail [data-id=library]").click()
        saved = page.locator(".record").filter(has_text="庭院安排")
        expect(saved).to_contain_text("已保存 · 待核实")
        saved.click()
        expect(page.locator("#panel .trust-panel")).to_contain_text("已保存")
        page.keyboard.press("Escape")
        print("PASS Codex live inbox, one approval, saved but not verified", flush=True)
        owner.switch("full", owner.dashboard()["revision"])
        replies = []
        while True:
            op, data = service_cycle(replies, "Codex")
            if not op:
                break
            replies.append(tool(first, op, **data))
        print("PASS Codex all seven tools called, updated text, reflection and withdrawal", flush=True)
        assert tool(first, "remember", title="仅本次", content="私有", area="session")["status"] == "saved"
        second = start()
        b = tool(second, "identity")
        assert b["chat_code"]!=a["chat_code"] and "conversation" not in b
        assert tool(second, "recall", cross=True, query="庭院安排")["items"][0]["content"] == "改到大厅"
        assert not tool(second, "recall", query="仅本次", cross=True)["items"]
        c = tool(second, "identity")
        assert c["chat_code"]==b["chat_code"]
        assert not tool(second, "recall", query="庭院安排")["items"]
        assert tool(second, "recall", query="庭院安排", cross=True)["items"][0]["task"] == a["task"]
        owner.switch("ask", owner.dashboard()["revision"])
        assert tool(first, "memory_status")["mode"] == "ask"
        assert tool(first, "remember", title="权限收回后", content="仅为待办")["status"] == "pending"
        assert not tool(second, "recall", cross=True, query="权限收回后")["items"]
        if not fresh:
            assert tool(second, "check", server="probe") == {"fixture": True}
        for thread in (first, second):
            invoke("thread/unsubscribe", threadId=thread)
        print("PASS Codex temporary threads x2, approval, switch, scoped recall and cross-read")
        return b
    finally:
        try:
            children = psutil.Process(proc.pid).children(recursive=True)
        except psutil.NoSuchProcess:
            children = []
        proc.stdin.close()
        try:
            proc.wait(timeout=7)
        except subprocess.TimeoutExpired:
            proc.terminate()
            proc.wait(timeout=5)
        _, live = psutil.wait_procs(children, timeout=30)
        assert not live, "Codex test subprocess still running"
        collector.join(timeout=2)
        if not collector.is_alive():
            proc.stdout.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("codex", type=Path)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--fresh", action="store_true", help="无旧文件、无第二服务")
    parser.add_argument("--edits", action="store_true", help="另用合成设置回归 Codex 自身的配置写入")
    args = parser.parse_args()
    tmp = TemporaryDirectory(prefix="灵枢 Codex ")
    try:
        exercise(args.codex, Path(tmp.name), args.bundle, args.fresh)
        if args.edits:
            native_edits(args.codex, Path(tmp.name))
    finally:
        for attempt in range(81):
            try:
                tmp.cleanup()
                break
            except PermissionError:
                if attempt == 80:
                    raise
                sleep(0.25)
