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

from lingshu.desktop import LocalStudio
from scripts.v4_dsh import LocalReply
from scripts.v4_dsh_web import web_page
from scripts.v4_qa import CPU_BROWSER, click_assistant, dsh_env, trial_studio
from scripts.v11_codex import application, current, responder
from scripts.v11_codex import turn as codex_turn
from scripts.v11_dsh import turn as dsh_turn

TITLE = "读书会雨天约定"
CUE = "明天读书会碰上下雨，大家在哪里集合？"
QUIET = "今天适合练书法吗？"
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
        browser = stack.enter_context(sync_playwright()).chromium.launch(args=CPU_BROWSER)
        stack.callback(browser.close)
        page = browser.new_page()
        click_assistant(page, url, "Codex" if args.codex else "DSH")
        sample = "集合地点改到一楼大厅，签到暗号为" + secrets.token_hex(4)
        yield folder, home, browser, page, sample


def approve(page, sample):
    """功能名：确认测试库的合成申请。适用条件：仅有一笔待批且内容匹配。
    子功能：实点并等候待批消失。不适用条件：不操作用户工作台。
    """
    page.locator("#rail [data-id=inbox]").click()
    expect(page.locator(".pr-card")).to_contain_text(sample)
    page.get_by_role("button", name="批准", exact=True).click()
    expect(page.locator(".pr-card")).to_have_count(0)


def check(rows, sample, question, wanted, stage):
    """功能名：核对第一请求。适用条件：全新合成聊天，或前文没有目标的聊天。
    子功能：验证真实问题、人格和样本位置，限制重复。不适用条件：不把工具返回、聊天历史或首答措辞计入。
    """
    first = json.dumps(rows[0], ensure_ascii=False)
    assert question in first and "灵枢记忆" in first
    print(stage, "first", first.count(sample), "expected", int(wanted), flush=True)
    assert first.count(sample) == int(wanted)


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
            assert json.dumps(rows[1], ensure_ascii=False).count(sample) == int(not args.baseline)
            c, = ask(QUIET, read[:1])
            check(rows, sample, QUIET, False, "unrelated")
            d, = ask(CUE, read[:1], new=False)
            assert c["chat_code"] == d["chat_code"]
            check(rows, sample, CUE, not args.baseline, "follow up")
        with web_page(cli, env, folder, browser, restart=True) as web:
            ask(CUE, read[:1])
            check(rows, sample, CUE, not args.baseline, "restart")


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
            assert len(rows) == 1 and status["mode"] == "ask"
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
        with application(home, args.codex, host) as (invoke, events):
            ask(current(home, invoke), CUE, not args.baseline, "restart")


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
