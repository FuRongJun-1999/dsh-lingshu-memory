"""在实际 Windows 包和 DSH 中升级正式版的合成个人资料，回退后让正式版读回。"""
import argparse
from datetime import UTC, datetime
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
from queue import Queue
import re
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic


def legacy(action, path):
    """功能名：核对原程序的数据兼容性。适用条件：已在独立虚拟环境安装正式 1.0.9。
    子功能：用同一旧 wheel 产生并重新读取合成记录。不适用条件：不能由候选实现模拟旧写入。
    """
    from importlib.metadata import version
    import lingshu
    from lingshu.adapters.journal import local_store
    from lingshu.kernel import Change, Note

    assert Path(lingshu.__file__).is_relative_to(sys.prefix)
    assert version("lingshu-memory") == "1.0.9" and not (Path(lingshu.__file__).parent / "persona.py").exists()
    if action == "create":
        path.mkdir()
        store = local_store(path, create=True)
        when = datetime(2026, 12, 1, tzinfo=UTC)
        note = Note("meeting", "diary", "message", "雨天约定", "一楼大厅", "读书会", when, "meeting")
        store.write((Change("add", note=note, utterance="下雨时在一楼大厅等"),), token="old-1",
                    expected=store.read().head, known=when)
        assert len(store.read().commits) == 1
        print("PASS official 1.0.9 wrote the fixture")
    else:
        assert action == "read"
        log = local_store(path).read()
        data = log.dump()
        assert len(log.commits) == 2 and "一楼大厅" in data and "下雨时在一楼大厅等" in data and "新公告" in data
        assert all(key not in data for key in ("青牌", "黄牌", "签到地点"))
        print("PASS official 1.0.9 reopened the original and one representable public change only")


DISCONNECT_CHECK = "核对回退后的工具"


def select_original(web, prompts, target, *, separate_home):
    """功能名：定位原有会话。适用条件：升级前后的四个合成聊天，独立主目录另有一次断开检查。
    子功能：标题可能在重开后异步生成。逐个核对真实首句和断开回执，再重选私有记录所在聊天。
    不适用条件：不按同名标题推断工作身份，不读取会话文件或伪造聊天编号。
    """
    from playwright.sync_api import expect

    remaining = set(prompts)
    assert len(remaining) == 4 and target in remaining
    if separate_home:
        remaining.add(DISCONNECT_CHECK)
    # 断开核对的标题会从首句变为与前四个相同的合成标题。两种显示都只计一次。
    rows = web.get_by_role("treeitem").filter(has_text=re.compile("合成会场测试|" + DISCONNECT_CHECK))
    count = len(remaining)
    expect(rows).to_have_count(count)
    outside_tree = web.locator(":not([role=treeitem], [role=treeitem] *)")
    selected = None
    for index in range(count):
        row = rows.nth(index)
        row.click()
        expect(row).to_have_attribute("aria-selected", "true")
        unseen = re.compile("^(?:" + "|".join(map(re.escape, sorted(remaining))) + ")$")
        message = web.get_by_text(unseen).and_(outside_tree).last
        expect(message).to_be_visible()
        first = message.inner_text()
        remaining.remove(first)
        if first == DISCONNECT_CHECK:
            expect(web.get_by_text("已断开", exact=True).last).to_be_visible()
        elif first == target:
            selected = index
    assert not remaining and selected is not None
    rows.nth(selected).click()
    expect(rows.nth(selected)).to_have_attribute("aria-selected", "true")
    expect(web.get_by_text(target, exact=True).and_(outside_tree).last).to_be_visible()
    print("PASS distinct first messages", count, "including disconnected check", int(separate_home))


def chat(web, host, prompt, calls, *, new=True):
    """功能名：通过全新 DSH 聊天访问已接入的记忆。适用条件：仅限预定的合成对话。
    子功能：检查服务工具和工作身份，按真实回执传入下一步。不适用条件：不触发任何推理。
    """
    from .v4_dsh_web import submit

    def next_call(results):
        """功能名：生成下一步请求。适用条件：单轮连续操作。
        子功能：不在消息里指定会话标识。不适用条件：不评价语言理解。
        """
        if not results:
            return "identity", {}
        if len(results) > len(calls):
            return None, "查验完毕"
        name, args = calls[len(results)-1]
        assert results[0]["reason"] == "host" and "conversation" not in results[0]
        return name, dict(args, matter="读书会") if name=="remember" else args

    host.replies, host.plan, host.error, host.finished = [], next_call, "", Queue()
    assert submit(web, prompt, host, new_chat=new) == "查验完毕"
    assert len(host.replies) == len(calls) + 1 and all(host.replies)
    return host.replies


def exercise(page, web, host):
    """功能名：查回原记忆并验证新版的可见范围。适用条件：已实际运行 DSH 网页。
    子功能：批准、换窗、完全访问、会话私有及恢复待审。不适用条件：不需要助手设置表单。
    """
    from playwright.sync_api import expect

    sample = "东门" + secrets.token_hex(4)
    prompts = ("读书会，查雨天约定，并记住签到地点是" + sample, "继续读书会，核对签到地点。",
               "继续读书会，青牌只在这次会话使用。", "继续读书会，查青牌并记住黄牌。")
    a = chat(web, host, prompts[0], [
        ("recall", dict(query="雨天约定")), ("remember", dict(title="签到地点", content=sample)),
        ("recall", dict(query="签到地点"))])
    assert a[1]["items"][0]["content"] == "一楼大厅" and a[2]["status"] == "pending" and not a[3]["items"]
    page.locator("#rail [data-id=inbox]").click()
    expect(page.locator(".pr-card")).to_contain_text(sample)
    page.locator(".pr-card").filter(has_text=sample).locator("[data-v4=accept]").click()
    expect(page.locator(".pr-card")).to_have_count(0)
    b = chat(web, host, prompts[1], [("recall", dict(query="签到地点", cross=True))])
    assert a[0]["chat_code"] != b[0]["chat_code"] and b[1]["items"][0]["content"] == sample
    page.locator("#rail [data-id=persona]").click()
    page.locator("[data-v4=full]").click()
    expect(page.locator("[data-v4=full]")).to_be_disabled()
    c = chat(web, host, prompts[2], [
        ("remember", dict(title="青牌", content="会话专属青牌", area="session"))])
    assert c[1]["status"] == "saved"
    page.locator("[data-v4=ask]").click()
    expect(page.locator("[data-v4=ask]")).to_be_disabled()
    d = chat(web, host, prompts[3], [
        ("recall", dict(query="青牌", cross=True)), ("remember", dict(title="黄牌", content="审批排队黄牌"))])
    assert not d[1]["items"] and d[2]["status"] == "pending"
    assert set(page.evaluate("window.setupActions")) == {"click"}
    print("PASS DSH 7 tools; imported recall; approval, cross-chat, private and pending; zero setup edits")
    codes = {result[0]["chat_code"] for result in (a, b, c, d)}
    assert len(codes) == 4
    return c[0]["chat_code"], sample, prompts, codes


def run(args, root, host, app, browser):
    """功能名：从空白配置走完带数据的升级与回退。适用条件：隔离的 Windows 实测。
    子功能：验证旧程序、真实按钮、原件和回退两份资料以及默认或独立 DSH 重开后的服务清单。
    不适用条件：只用临时文件，不读取已有助手资料，不测试真实审批人或签名。
    """
    from playwright.sync_api import expect
    from lingshu.adapters.instance import open_instance
    from lingshu.adapters.transition import _read
    from lingshu.adapters.upgrade import _fingerprint
    from lingshu.kernel import Change, Note, Rejected
    from lingshu.persona import Persona
    from .v4_qa import click_assistant, dsh_env, sandbox
    from .v4_dsh_web import web_page

    home = Path(json.loads(app.stdout.readline())).resolve()
    assert home.parent == root.resolve() and not any(home.iterdir())
    old = home / "旧个人记忆"
    dest = home / "Lingshu/upgrade-109/1"
    active = dest / "instance"
    result = dest / "return"
    options = dict(cwd=root, creationflags=subprocess.CREATE_NO_WINDOW)

    def use_old(action, path):
        """功能名：启动隔离的老程序。适用条件：只对本次样本操作。
        子功能：强制独立解释器和旧安装目录，核对并保留旧进程的写入和读回结果。
        不适用条件：不替用户安装依赖，单看进程退出码不算读回成功。
        """
        done = subprocess.run(
            [args.previous_python, "-I", "-X", "utf8", "-B", Path(__file__).resolve(), "--fixture", action, path],
            env=sandbox(root), timeout=45, check=True, stdout=subprocess.PIPE, encoding="utf8", **options)
        signal = "wrote" if action == "create" else "reopened"
        assert done.stdout.startswith(f"PASS official 1.0.9 {signal} ")
        print(done.stdout.strip(), flush=True)

    def respond(step):
        """功能名：触发进程内的按钮步骤。适用条件：只接受自身生成的临时主目录。
        子功能：取得新打开的工作台地址。不适用条件：没有配置或连接信息传入。
        """
        app.stdin.write(step + "\n")
        app.stdin.flush()
        url = app.stdout.readline().strip()
        assert url.startswith("http://127.0.0.1:"), (step, app.poll())
        return url

    use_old("create", old)
    before = _fingerprint(old)
    upgraded = respond("ready")
    assert _fingerprint(dest / "original") == before and not (home / ".dsh").exists()
    print("PASS selected once, backup, cancelled switch, resume and restart")
    store = open_instance(active)
    # 用工作台原有的公共写接口生成可由旧格式完整表达的一条增量，和 DSH 专属写入分别核对。
    when = datetime(2026, 12, 2, tzinfo=UTC)
    note = Note("notice", "diary", "message", "公告", "新公告", "同事", when, "review")
    store.write((Change("add", note=note),), token="new-1", known=when, expected=store.read().head)
    page = browser.new_page()
    selected = home / ("dsh-home" if args.separate_home else ".dsh")
    env = dsh_env(root, args.node, host.server_port)
    env.update(DSH_HOME=str(selected), USERPROFILE=str(home), HOME=str(home))
    cli = [args.node, args.dsh / "node_modules/@deepseek-ai/dsh/lib/bin.js"]
    if args.separate_home:
        with web_page(cli, env, root, browser):
            assert (selected / "profiles/web/package.json").is_file()
            assert not (selected / "cordis.patch.yml").exists()
    if args.separate_home:
        previous_web = (selected / "profiles/web/cordis.patch.yml").read_bytes()
    click_assistant(page, upgraded, "DSH", label="（用户目录网页版）" if args.separate_home else "")
    web_config = selected / "profiles/web/cordis.patch.yml"
    if args.separate_home:
        assert not (selected / "cordis.patch.yml").exists()
        assert not (home / ".dsh/cordis.patch.yml").exists()
        assert b"lingshu-mcp" in web_config.read_bytes()
    else:
        assert (selected / "cordis.patch.yml").is_file()
    with web_page(cli, env, root, browser, restart=args.separate_home) as web:
        code, sample, prompts, codes = exercise(page, web, host)
    snapshot = store.read().dump()
    assert sample in snapshot and "会话专属青牌" in snapshot
    page.close()
    page = browser.new_page()
    page.goto(respond("return"))
    expect(page.locator("#rail [data-id=diary]")).to_be_visible()
    page.close()
    assert not (selected / "cordis.patch.yml").exists() and not (home / ".codex").exists()
    if args.separate_home:
        assert web_config.read_bytes() == previous_web
    assert not (home / ".dsh/cordis.patch.yml").exists()
    report = _read(result / "result.json")
    print("replayed, preserved, pending", report["replayed"], report["preserved"], report["pending"])
    assert (report["replayed"], report["preserved"], report["pending"]) == (1, 2, 1)
    use_old("read", result / "previous")
    full = Persona(open_instance(result / "complete"))
    assert full.store.read().dump() == snapshot and len(full.dashboard()["pending"]) == 1
    assert {row["chat_code"] for row in full.dashboard()["conversations"]} == codes
    assert all(_fingerprint(path) == before for path in (old, dest / "original"))
    try:
        open_instance(active)
    except Rejected as exc:
        assert str(exc) == "upgrade_frozen"
    else:
        raise AssertionError("reopened frozen instance")
    print("PASS cancelled then confirmed rollback, reopened old view, original intact, full snapshot and visibility")
    host.replies, host.error, host.finished, host.disconnected = [], "", Queue(), True
    host.plan = lambda _: (None, "已断开")
    if args.separate_home:
        from .v4_dsh_web import submit
        with web_page(cli, env, root, browser, restart=True) as web:
            assert submit(web, DISCONNECT_CHECK, host) == "已断开"
        print("PASS independent DSH Web restarted after rollback, zero Lingshu tools")
        host.finished = Queue()
    p = subprocess.run([*cli, "--profile", "headless", "--approval-policy", "never", "检查助手工具"],
                       env=env, capture_output=True, encoding="utf8", errors="replace", timeout=65, **options)
    assert p.returncode == 0 and not host.error and not host.finished.empty(), (p.returncode, host.error)
    assert host.finished.get_nowait() == p.stdout.strip() == "已断开"
    print("PASS DSH restarted after rollback, zero Lingshu tools")
    # 断开后的独立 DSH 客户端只加载合成完整副本。按按钮再升级必须明确保留两侧。
    # 回退副本不重新颁发原聊天凭据。后台重开原聊天，通过 DSH 提供的真实上下文调阅。
    from unittest.mock import patch
    from lingshu.adapters import assistant
    from lingshu.desktop import LocalStudio

    title = "回退后新约定"
    studio = LocalStudio()
    folder = result / "complete"
    host.disconnected = False
    with (patch.dict(os.environ, {"DSH_HOME": str(selected), "CODEX_HOME": str(home / ".codex")}),
          patch.object(sys, "frozen", True, create=True),
          patch.object(sys, "executable", str(args.bundle / "灵枢.exe")),
          patch.object(assistant, "__file__", str(args.bundle / "_internal/lingshu/adapters/assistant.py"))):
        view = browser.new_page()
        try:
            prior_web = web_config.read_bytes()
            click_assistant(view, studio.start("open_instance", folder), "DSH", label="（网页版）")
            assert b"lingshu-mcp" in web_config.read_bytes() and not (selected / "cordis.patch.yml").exists()
            with web_page(cli, env, root, browser, restart=True) as web:
                select_original(web, prompts, prompts[2], separate_home=args.separate_home)
                assert {row["chat_code"] for row in full.dashboard()["conversations"]} == codes
                print("PASS four original identities unchanged after rollback and disconnect")
                original, private, fresh = chat(web, host, "核对刚才的私有约定并发起新申请", [
                    ("recall", dict(query="青牌")),
                    ("remember", dict(title=title, content="合成测试", area="common"))], new=False)
                assert original["chat_code"] == code and private["items"][0]["content"] == "会话专属青牌"
                assert fresh["status"] == "pending"
                added, = [row for row in full.dashboard()["pending"] if row["id"] == fresh["id"]]
                assert full.batch([added], True)[0]["status"] == "saved"
                another, shared, confidential, queued, latest = chat(web, host, "另一个聊天核对可见性", [
                    ("recall", dict(query="签到地点", cross=True)),
                    ("recall", dict(query="青牌", cross=True)),
                    ("recall", dict(query="黄牌", cross=True)),
                    ("recall", dict(query=title))])
                assert another["chat_code"] != code and shared["items"][0]["content"] == sample
                assert not confidential["items"] and not queued["items"]
                assert latest["items"][0]["title"] == title
            status = assistant.setup(folder, dict(host="dsh", action="status"))
            assert status["state"] == "choose"
            web_choice, = [item for item in status["choices"] if item["label"] == "网页版"]
            assert web_choice["state"] == "ready"
            request = dict(host="dsh", action="disconnect", target=web_choice["target"], stamp=web_choice["stamp"])
            disconnected = assistant.setup(folder, request)
            assert disconnected == {"state":"available"}
            results = assistant.setup(folder, dict(host="dsh", action="status"))
            assert any(item["state"] == "available" and item["label"] == "网页版" for item in results["choices"])
            assert web_config.read_bytes() == prior_web
            assert not (selected / "cordis.patch.yml").exists()
            print("PASS DSH resumed original chat on complete copy, private, pending, shared and disconnect")
        finally:
            view.close()
            studio.stop()
    updated = full.store.read().dump()
    assert title in updated and _fingerprint(result / "complete") != report["snapshot"]
    previous = _fingerprint(result / "previous")
    respond("repeat")
    again = dest.with_name("2")
    assert _fingerprint(result / "previous") == previous == _fingerprint(again / "original")
    assert title not in open_instance(again / "instance").read().dump()
    assert full.store.read().dump() == updated and len(full.dashboard()["pending"]) == 1
    assert _fingerprint(old) == before and not (selected / "cordis.patch.yml").exists()
    print("PASS #310 DSH post-return write, cancel, full, retry, previous-only activation, reopen full and pending")


def main():
    """功能名：用同源独立启动器与实包服务执行升级实测。适用条件：验证过来源的旧版 Python 环境、当前包及 DSH。
    子功能：支持独立 DSH 网页版，限制测试目录、浏览器和子进程，结束后回收。不适用条件：不能指向真实记忆或连接配置。
    """
    from playwright.sync_api import sync_playwright
    from .v4_dsh import LocalReply
    from .v4_qa import CPU_BROWSER, qa_command, sandbox

    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("node", "dsh", "bundle", "previous_python"):
        parser.add_argument(name, type=lambda p: Path(p).resolve())
    parser.add_argument("--separate-home", action="store_true", help="从独立主目录打开 DSH 并在回退后复核断开")
    args = parser.parse_args()
    start = monotonic()
    with (TemporaryDirectory(prefix="灵枢 版本联调 ") as tmp,
          ThreadingHTTPServer(("127.0.0.1", 0), LocalReply) as host, sync_playwright() as pw):
        root = Path(tmp)
        Thread(target=host.serve_forever, daemon=True).start()
        app = subprocess.Popen(qa_command(args.bundle / "lingshu-mcp.exe", "upgrade"), cwd=root,
                               env=sandbox(root), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               encoding="utf8", creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            browser = pw.chromium.launch(args=CPU_BROWSER)
            try:
                run(args, root, host, app, browser)
            finally:
                browser.close()
        finally:
            host.shutdown()
            app.stdin.close()
            try:
                app.wait(timeout=15)
            except subprocess.TimeoutExpired:
                app.terminate()
                app.wait(timeout=5)
                raise
            finally:
                app.stdout.close()
        assert app.returncode == 0
    print("PASS isolated upgrade and rollback in", round(monotonic() - start, 2), "s (automation)")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("验收需要启用断言")
    if sys.argv[1:2] == ["--fixture"]:
        legacy(sys.argv[2], Path(sys.argv[3]))
    else:
        main()
