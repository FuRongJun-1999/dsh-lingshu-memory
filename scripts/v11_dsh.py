"""隔离 DSH 实测。程序化回环协议，宿主启动前阻断其他 TCP，浏览器禁用 GPU。"""

from contextlib import contextmanager, ExitStack
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
from queue import Queue
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from lingshu.adapters import assistant
from lingshu.adapters.instance import open_instance
from lingshu.desktop import LocalStudio
from lingshu.persona import Persona
from scripts.v4_dsh import LocalReply, headless_directory
from scripts.v4_dsh_web import web_page, submit
from scripts.v4_qa import CPU_BROWSER, click_assistant, dsh_env
from scripts.v11_probe import MARKER


@contextmanager
def isolated(node, directory):
    """功能名：每次创建独立 DSH 与 CPU 浏览器。适用条件：已安装受验版本与本地工具依赖。
    子功能：从空目录启动，固定模拟应答、限制网络和进程，完成后回收。不适用条件：不读取日常配置、不登录、不调用模型。
    """
    if not __debug__ or os.environ.get("CUDA_VISIBLE_DEVICES") != "-1":
        raise SystemExit("请在隔离 CPU 验收环境中运行")
    package = directory / "node_modules/@deepseek-ai/dsh"
    print(
        "DSH",
        json.loads((package / "package.json").read_bytes())["version"],
        flush=True,
    )
    with TemporaryDirectory(prefix="lingshu-chat-") as tmp, ExitStack() as stack:
        folder = Path(tmp)
        host = stack.enter_context(ThreadingHTTPServer(("127.0.0.1", 0), LocalReply))
        thread = Thread(target=host.serve_forever, daemon=True)
        thread.start()
        stack.callback(thread.join, 5)
        stack.callback(host.shutdown)
        env = dsh_env(folder, node, host.server_port)
        stack.enter_context(
            patch.dict(
                os.environ,
                {"DSH_HOME": env["DSH_HOME"], "CODEX_HOME": env["CODEX_HOME"]},
            )
        )
        browser = stack.enter_context(sync_playwright()).chromium.launch(
            args=CPU_BROWSER
        )
        stack.callback(browser.close)
        cli = [node, package / "lib/bin.js"]
        yield folder, host, env, browser, cli


def turn(page, host, plan, *, new=True, text="核对本周的计划"):
    """功能名：发一轮合成对话。适用条件：已进入隔离 DSH 网页。
    子功能：允许同页新建和恢复聊天，核对真实页面收到结果。不适用条件：不使用自然语言推理。
    """
    host.replies, host.plan, host.error, host.finished = [], plan, "", Queue()
    submit(page, text, host, new_chat=new)
    assert host.replies and all(host.replies)
    return list(host.replies)


def select(page, answer):
    """功能名：重新选择已有聊天。适用条件：隔离宿主内存在两条标题相同的合成聊天。
    子功能：依靠界面已显示的历史应答核对目标，重复打开不新增聊天。不适用条件：不按标题推断实际工作身份。
    """
    choices = page.get_by_role("treeitem").filter(has_text="合成会场测试")
    expect(choices).to_have_count(2)
    for i in range(2):
        choices.nth(i).click()
        expect(choices.nth(i)).to_have_attribute("aria-selected", "true")
        try:
            expect(page.get_by_text(answer, exact=True).last).to_be_visible(
                timeout=2400
            )
            return
        except AssertionError:
            pass
    raise AssertionError("没有找到指定的合成聊天")


def probe(node, directory, *, stock=False):
    """功能名：实收宿主来源和首轮说明。适用条件：全新 DSH、隔离测试标记和空参数工具。
    子功能：对比原生与接入后的单进程双聊天，重启后重选，核对真实调用来源与首次请求。
    不适用条件：不把标记测试当作人格确认和实际内容隔离的最终验收。
    """
    with isolated(node, directory) as (folder, host, env, browser, cli):
        config = dict(
            command=sys.executable,
            args=[
                "-X",
                "utf8",
                "-I",
                "-B",
                str(Path(__file__).with_name("v11_probe.py")),
            ],
            serverName="lingshu",
            transport="stdio",
        )
        name = (
            "@deepseek-ai/dsh-mcp-client"
            if stock
            else Path(assistant.__file__).with_name("dsh_chat.mjs").resolve().as_uri()
        )
        path = Path(env["DSH_HOME"]) / "cordis.patch.yml"
        path.write_text(
            json.dumps(
                [dict(insert=[dict(id="lingshu-mcp", name=name, config=config)])]
            ),
            encoding="utf8",
        )
        seen = []

        def observe(data):
            """功能名：核对第一轮上下文。适用条件：本夹具的合成应答。
            子功能：在工具执行前检查系统区中有且只有一份人格标记。不适用条件：不留存请求。
            """
            if not host.replies:
                seen.append(
                    json.dumps(data.get("system"), ensure_ascii=False).count(MARKER)
                )

        host.observe = observe

        def plan(results):
            """功能名：同一轮重复实调。适用条件：固定回环应答。
            子功能：两次请求身份，仅按次数回复。不适用条件：不传工作名和会话参数。
            """
            return (
                ("identity", {})
                if len(results) < 2
                else (None, "已核对合成会话" + str(len(seen)))
            )

        if stock:
            workspace = headless_directory(folder, env)
            host.replies, host.plan, host.error, host.finished = [], plan, "", Queue()
            p = subprocess.run(
                [
                    *cli,
                    "--profile",
                    "headless",
                    "--approval-policy",
                    "never",
                    "合成会话",
                ],
                env=env,
                cwd=workspace,
                timeout=40,
                capture_output=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            assert not p.returncode and not host.error and seen == [1]
            assert len(host.replies) == 2 and not any(a["proof"] for a in host.replies)
            print(
                "stock first prompt delivered, no thread. Fields",
                host.replies[0]["keys"],
            )
            return

        def check(pg, new=True):
            """功能名：验证主机编号。适用条件：已经建立或重开合成聊天。
            子功能：检查两次调用得到完全一致且非空的绑定摘要。不适用条件：不收集聊天文本。
            """
            first, second = turn(pg, host, plan, new=new)
            assert first == second and first["host"] == "dsh" and first["proof"]
            return first

        with web_page(cli, env, folder, browser) as pg:
            a, b = check(pg), check(pg)
            assert a["proc"] == b["proc"] and a["proof"] != b["proof"]
            select(pg, "已核对合成会话1")
            assert check(pg, False) == a
        with web_page(cli, env, folder, browser, restart=True) as pg:
            select(pg, "已核对合成会话2")
            reopened = check(pg, False)
            assert reopened["proc"] != b["proc"] and reopened["proof"] == b["proof"]
            select(pg, "已核对合成会话1")
            assert check(pg, False)["proof"] == a["proof"]
        assert seen[:2] == [1, 1]
        print(
            "PASS real Web A-B-A, restart B-A, same opener and title, one connection, 10 real calls, first prompts",
            seen,
        )


def connect(node, directory):
    """功能名：真实服务一键接入。适用条件：合成工作台、临时 DSH。
    子功能：重复连接校验字节不变，核对首次状态并断开还原。不适用条件：不修改用户服务。
    """
    with (
        isolated(node, directory) as (folder, host, env, browser, cli),
        ExitStack() as stack,
    ):
        studio = LocalStudio()
        root = folder / "Lingshu/default"
        url = studio.start("new_instance", root)
        stack.callback(studio.stop)
        page = browser.new_page()
        click_assistant(page, url, "DSH")
        owner = Persona(open_instance(root))
        path = Path(env["DSH_HOME"]) / "cordis.patch.yml"
        raw = path.read_bytes()
        state = owner.local("assistant", dict(host="dsh", action="connect"))
        assert state["state"] == "ready" and path.read_bytes() == raw
        seen = []
        host.observe = lambda data: seen.append(
            "灵枢记忆" in json.dumps(data.get("system"), ensure_ascii=False)
        )

        def exchange(pg, plan, label, *, new=True):
            """功能名：发送数个固定工具名。适用条件：只在合成聊天内核对接入状态和私有原件。
            子功能：按工具返回次数前进，不把上次凭据传给下一次。不适用条件：不读真实资料。
            """
            return turn(
                pg,
                host,
                lambda results: (
                    plan[len(results)] if len(results) < len(plan) else (None, label)
                ),
                new=new,
            )

        read = [("identity", {}), ("recall", dict(query="内页标记", cross=True))]
        with web_page(cli, env, folder, browser) as pg:
            (result,) = turn(
                pg,
                host,
                lambda results: (
                    ("memory_status", {}) if not results else (None, "已确认临时接入")
                ),
            )
            assert (
                result["mode"] == "ask" and "conversation" not in result and all(seen)
            )
            owner.switch("full", 0)
            a, saved = exchange(
                pg,
                [
                    ("identity", {}),
                    (
                        "remember",
                        dict(title="内页标记", content="不外借", area="session"),
                    ),
                ],
                "已写合成笔记",
                new=False,
            )
            assert a["chat_code"] == result["chat_code"] and saved["status"] == "saved"
            b, other = exchange(pg, read, "另一合成聊天")
            assert a["chat_code"] != b["chat_code"] and not other["items"]
            select(pg, "已写合成笔记")
            restored, notes = exchange(pg, read, "已回到原聊天", new=False)
            assert (
                restored["chat_code"] == a["chat_code"]
                and notes["items"][0]["content"] == "不外借"
            )
        with web_page(cli, env, folder, browser, restart=True) as pg:
            select(pg, "另一合成聊天")
            other, notes = exchange(pg, read, "已重开另一聊天", new=False)
            assert other["chat_code"] == b["chat_code"] and not notes["items"]
            select(pg, "已写合成笔记")
            first, notes = exchange(pg, read, "重开后找到原件", new=False)
            assert (
                first["chat_code"] == a["chat_code"]
                and notes["items"][0]["id"] == saved["id"]
            )
        assert len(owner.dashboard()["conversations"]) == 2
        print(
            "PASS actual service A-B-A, restart B-A, 2 identities, one private original only for A"
        )
        assert (
            owner.local(
                "assistant", dict(host="dsh", action="disconnect", stamp=state["stamp"])
            )["state"]
            == "available"
        )
        assert not path.exists()
        print("PASS real service, repeat, ask, restored")


if __name__ == "__main__":
    args = tuple(map(Path, sys.argv[1:3]))
    if "stock" in sys.argv:
        probe(*args, stock=True)
    elif "connect" in sys.argv:
        connect(*args)
    else:
        probe(*args)
