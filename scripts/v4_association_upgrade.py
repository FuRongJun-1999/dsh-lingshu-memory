"""已用 1.1.0 的用户只点按钮更新，两端保留同一个人格，实测新聊天首请求。"""

import argparse
from contextlib import ExitStack
from hashlib import sha256
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
from secrets import token_hex
from shutil import copyfile
from tempfile import TemporaryDirectory
from threading import Thread
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

from lingshu.adapters.release import VERSION
from scripts.v4_association import BASE, CUE, TITLE, approve, check
from scripts.v4_dsh import LocalReply
from scripts.v4_dsh_web import web_page
from scripts.v4_qa import CPU_BROWSER, click_assistant, dsh_env
from scripts.v11_codex import application, current, responder
from scripts.v11_codex import turn as codex_turn
from scripts.v11_dsh import turn as dsh_turn
from scripts.v11_shell import _window


def codex(home, binary, page, sample, *, updated):
    """功能名：旧包保存，更新后复查。适用条件：本次合成工作台和实际应用服务。
    子功能：核对两端可用的共同记忆与拒收记录。不适用条件：不使用登录、用户目录或推理。
    """
    with responder() as host, application(home, binary, host) as (invoke, events):
        rows = []
        host.observe = rows.append
        tid = current(home, invoke)
        if not updated:
            result = invoke("mcpServer/tool/call", threadId=tid, server="lingshu", tool="remember",
                            arguments=dict(title=TITLE, content=sample, part="diary", area="common"))
            assert json.loads(result["content"][0]["text"])["status"] == "pending"
            approve(page, sample)
            tid = current(home, invoke)
        status = codex_turn(invoke, events, host, tid, text=CUE)
        check(rows, sample, CUE, updated, "Codex")
        assert status["mode"] == "ask" and not status["paused"]
        if updated:
            bad = "读书会雨天留在旧址" + token_hex(5)
            result = invoke("mcpServer/tool/call", threadId=tid, server="lingshu", tool="remember",
                            arguments=dict(title=TITLE, content=bad, part="diary", area="common"))
            assert json.loads(result["content"][0]["text"])["status"] == "pending"
            page.locator("#top [data-action=menu]").click()
            page.locator("#rail [data-id=inbox]").click()
            card = page.locator(".pr-card")
            expect(card).to_contain_text(bad)
            card.get_by_role("button", name="拒绝", exact=True).click()
            expect(card).to_have_count(0)
            rows.clear()
            after = codex_turn(invoke, events, host, current(home, invoke), text=CUE)
            check(rows, sample, CUE, True, "Codex after rejection")
            assert bad not in json.dumps(rows, ensure_ascii=False)
            assert after["mode"] == "ask"
            expect(card).to_have_count(0)
        return status["persona"], status["persona_version"]


def dsh(folder, home, node, client, browser, sample, *, updated):
    """功能名：重开后不提示查库，核对另一助手保存的原件。适用条件：临时 DSH 网页。
    子功能：同时看首请求和后续普通查询。不适用条件：不共享旧对话或真实工作区。
    """
    cli = [node, client / "node_modules/@deepseek-ai/dsh/lib/bin.js"]
    with ThreadingHTTPServer(("127.0.0.1", 0), LocalReply) as host, ExitStack() as stack:
        thread = Thread(target=host.serve_forever, daemon=True)
        thread.start()
        stack.callback(thread.join, 5)
        stack.callback(host.shutdown)
        gate = folder / ("second-fixture" if updated else "first-fixture")
        gate.mkdir()
        env = dsh_env(gate, node, host.server_port)
        env.update(DSH_HOME=str(home / ".dsh"), USERPROFILE=str(home), HOME=str(home))
        rows = []
        host.observe = rows.append
        steps = [("memory_status", {}), ("recall", dict(query=CUE)), (None, "本轮结束")]
        with web_page(cli, env, folder, browser, restart=updated) as web:
            status, found = dsh_turn(web, host, lambda results: steps[len(results)], new=True, text=CUE)
            check(rows, sample, CUE, updated, "DSH")
            assert status["mode"] == "ask" and not status["paused"]
            hit, = found["items"]
            assert hit["content"] == sample
            return status["persona"], status["persona_version"]


def update(page, url, *, output=None):
    """功能名：不手改旧配置。适用条件：实际入口对应相同实例、不同程序路径。
    子功能：点击更新、独立允许自动联想，核对窄屏和普通桌面。不适用条件：不得代用户切到不同实例。
    """
    page.add_init_script("""Object.defineProperty(navigator, 'clipboard', {value: undefined});
        window.actions = [];
        for (const type of ['input', 'change', 'paste', 'copy', 'click'])
          document.addEventListener(type, () => window.actions.push(type), true);
    """)
    page.goto(url)
    expect(page.locator("[data-v4=ask]")).to_be_disabled()
    for name in ("DSH", "Codex"):
        page.once("dialog", lambda dialog: dialog.accept())
        page.get_by_role("button", name="更新 " + name + " 连接", exact=True).click()
        expect(page.locator(f"[data-assistant={name.lower()}]")).to_have_attribute("data-state", "ready")
    for width, height in ((1366, 768), (390, 844)):
        page.set_viewport_size(dict(width=width, height=height))
        if width < 800:
            expect(page.locator("#rail [data-id=inbox]")).to_be_hidden()
        button = page.get_by_role("button", name="允许自动联想", exact=True)
        button.scroll_into_view_if_needed()
        expect(button).to_be_in_viewport()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        box = button.bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= width
        if output:
            page.screenshot(path=output / f"allow-{width}.png", animations="disabled")
    page.get_by_role("button", name="允许自动联想", exact=True).click()
    expect(page.get_by_role("button", name="停止自动联想", exact=True)).to_be_enabled()
    assert page.evaluate("window.actions") == ["click"] * 3
    print("PASS DSH and Codex update, separate consent, 3 clicks, 0 edits, width 1366 and 390")


def main():
    """功能名：在两次真实 Windows Shell 启动间保留空白测试用户的资料。
    适用条件：可信的已发布 1.1.0 ZIP 与另行验证的新包。子功能：旧客户端断开后再换包。
    不适用条件：不复用个人目录，不并行、不启用 GPU 或模型。
    """
    if not __debug__ or os.environ.get("CUDA_VISIBLE_DEVICES") != "-1":
        raise SystemExit("请启用断言并禁用 GPU")
    parser = argparse.ArgumentParser()
    for name in ("previous", "candidate", "node", "dsh", "codex"):
        parser.add_argument(name, type=lambda p: Path(p).resolve())
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.output:
        args.output.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory(prefix="LS-Upgrade-") as tmp, sync_playwright() as pw:
        folder = Path(tmp)
        home = folder / "空白测试"
        binary = home / "AppData/Local/OpenAI/Codex/bin/0123456789abcd/codex.exe"
        binary.parent.mkdir(parents=True)
        copyfile(args.codex, binary)
        sample = "集合地点在大厅，编号" + token_hex(5)
        browser = pw.chromium.launch(args=CPU_BROWSER)
        original = None
        for updated, package in ((False, args.previous), (True, args.candidate)):
            digest = sha256(package.read_bytes()).hexdigest()
            assert (digest != BASE) == updated
            print("ZIP", digest)
            target = folder / ("new" if updated else "old")
            with ZipFile(package) as zipped:
                zipped.extractall(target)
            exe = target / package.stem / "lingshu-mcp.exe"
            with _window(exe, home, updated, version=VERSION if updated else "1.1.0") as (url, _, stop):
                page = browser.new_page()
                if not updated:
                    click_assistant(page, url, "DSH")
                    page.close()
                    page = browser.new_page()
                    click_assistant(page, url, "Codex")
                else:
                    update(page, url, output=args.output)
                person = codex(home, args.codex, page, sample, updated=updated)
                assert person == dsh(folder, home, args.node, args.dsh, browser, sample, updated=updated)
                if not updated:
                    original = person
                assert original == person
                page.close()
        browser.close()
        print("PASS old and new ZIP, one persona, old note, rejected copy excluded, ask, two hosts")


if __name__ == "__main__":
    main()
