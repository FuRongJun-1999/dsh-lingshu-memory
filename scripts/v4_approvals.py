"""用隔离实例复验工作台自动待批与保存提示，可选 --bundle 指向本次解压目录。"""
import argparse
import os
from contextlib import ExitStack
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from lingshu.adapters.instance import open_instance
from lingshu.desktop import LocalStudio
from lingshu.kernel import Change, Note, Rejected
from lingshu.persona import Persona
from scripts.v4_qa import CPU_BROWSER, trial_studio


def check_queue(host, who):
    """功能名：检验只读刷新边界。适用条件：空白临时人格和模拟助手。
    子功能：计数不取正文，等量替换可检测，未变化不重读原件，拒绝从助手访问。
    不适用条件：不以界面隐藏代替接口隔离。
    """
    try:
        host.agent("pending", dict(conversation=who))
    except Rejected as exc:
        assert str(exc) == "operation"
    else:
        raise AssertionError("助手不能列出待批")
    version = ""
    for title in ("甲", "乙"):
        host.agent("remember", dict(conversation=who, title=title, content="临时提案"))
        assert host.local("pending", {}) == {"count": 1}
        reply = host.local("pending", {"since": version})
        version = reply["version"]
        proposal, = reply["pending"]
        assert proposal["data"]["title"] == title
        with patch.object(host.engine, "snapshot", side_effect=AssertionError("idle snapshot")):
            assert host.local("pending", {"since": version}) == dict(count=1, version=version)
        assert host.batch([proposal], False)[0]["status"] == "rejected"
    assert host.local("pending", {"since": version})["pending"] == []
    print("PASS pending count only, no idle snapshot, same count replacement, MCP denied", flush=True)


def check_lifecycle(page, host, who):
    """功能名：验证前台恢复与暂停。适用条件：已进入空待批页，另一个连接持有临时人格。
    子功能：模拟浏览器可见性事件，记录实际查询，暂停后核对入口与调用。不适用条件：不代表系统休眠或真实浏览器节流。
    """
    reads = []

    def record(request):
        """功能名：计数后台请求。适用条件：本轮工作台页面。
        子功能：只记录查询类型，不保存会话标记或正文。不适用条件：不改写请求。
        """
        if request.url.endswith("/api") and request.method == "POST":
            if request.post_data_json.get("command") == "pending":
                reads.append(monotonic())

    page.on("request", record)
    page.evaluate("""() => {
        Object.defineProperty(document, 'hidden', {value:true, configurable:true});
        document.dispatchEvent(new Event('visibilitychange'));
    }""")
    result = host.agent("remember", dict(conversation=who, title="切回窗口", content="只等人来处理"))
    assert result["status"] == "pending"
    page.wait_for_timeout(1900)
    assert not reads
    page.evaluate("""() => {
        delete document.hidden;
        document.dispatchEvent(new Event('visibilitychange'));
    }""")
    expect(page.locator(".pr-card")).to_contain_text("切回窗口")
    assert reads
    paused, names, version = host.settings()
    assert not paused
    host.configure(True, names, version)
    expect(page.locator("#rail .workspace small")).to_have_text("记忆已暂停")
    expect(page.locator("#rail [data-id=inbox], .pr-card")).to_have_count(0)
    stop = len(reads)
    page.wait_for_timeout(1900)
    assert len(reads) == stop
    output = page.locator("[data-paused-content]")
    for tab, marker in (("pending", "只等人来处理"), ("profile", "当前人格"), ("records", "只读")):
        page.locator(f"[data-tab={tab}]").click()
        expect(output).to_contain_text(marker)
    page.locator("[data-tab=pending]").click()
    expect(output.locator("summary")).to_have_text("切回窗口")
    output.locator("summary").click()
    expect(output).to_contain_text("只等人来处理")
    expect(page.locator("[data-action=pause]")).to_have_text("恢复记忆")
    page.locator("[data-tab=links]").click()
    expect(output).to_contain_text("Codex")
    expect(page.locator("main [data-v4=accept], main [data-v4=edit], main [data-v4=many]")).to_have_count(0)
    assert len(reads) == stop
    host.configure(False, names, version+1)
    assert host.local("pending", {}) == {"count": 1}
    print("PASS simulated hidden tab quiet, visible resync, pause stops reads, no implicit approval", flush=True)


def exercise(browser, folder, width, bundle, output):
    """功能名：复验两个窗口的待批同步及使用说明。适用条件：独立空白目录、无模型的本机浏览器。
    子功能：模拟新提案、草稿编辑、跨窗拒绝、核准前后比较、反证与失效，按宽度保存截图。
    不适用条件：不能据此宣称真人用时、资料迁移或发布。
    """
    with ExitStack() as stack:
        if bundle:
            url, home = stack.enter_context(trial_studio(bundle / "lingshu-mcp.exe", folder))
        else:
            home = folder
            stack.enter_context(patch.dict(os.environ, dict(DSH_HOME=str(home / ".dsh"),
                                                           CODEX_HOME=str(home / ".codex"))))
            studio = LocalStudio()
            stack.callback(studio.stop)
            url = studio.start("new_instance", home / "Lingshu/default")
        host = Persona(open_instance(home / "Lingshu/default"))
        who = host.agent("identity", {"task": "读书会"})["conversation"]
        check_queue(host, who)
        errors = []
        desk = browser.new_context(viewport={"width": width, "height": 900})
        stack.callback(desk.close)
        desk.set_default_timeout(5500)
        desk.on("weberror", lambda error: errors.append(str(error.error)))
        page = desk.new_page()
        page.goto(url)
        expect(page.locator("[data-v4=ask]")).to_be_disabled()
        items = page.locator(".pr-card")
        badge = page.locator("#rail [data-id=inbox] span")
        count = page.locator(".pr-stats [data-id=inbox] b")
        records = page.locator(".record")
        panel = page.locator("#panel .trust-panel")

        def visit(name, tab=page):
            """功能名：走可见入口。适用条件：本机桌面或窄屏页面。
            子功能：按实际视口展开菜单并进入目标。不适用条件：不刷新页面来等待申请。
            """
            if width < 800:
                tab.locator("#top [data-action=menu]").click()
            tab.locator(f"#rail [data-id={name}]").click()

        def check(name):
            """功能名：留存界面。适用条件：本次浏览器操作稳定后。
            子功能：核对脚本异常与水平溢出，按需保存截图。不适用条件：不记录真实资料。
            """
            assert not errors, errors
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
            if output:
                page.screenshot(path=output / f"{name}-{width}.png", full_page=True, animations="disabled")

        def send(title, text, tool="remember", **extra):
            """功能名：从另一连接提交。适用条件：临时工作身份，默认人类批准。
            子功能：核对回执及旧版可见性。不适用条件：不操作真实人类待办。
            """
            data = dict(conversation=who, title=title, content=text, **extra)
            if tool == "remember":
                data["part"] = "library"
            result = host.agent(tool, data)
            assert result["status"] == "pending"
            assert not any(row["id"] == result["id"] for row in
                           host.agent("recall", dict(conversation=who, query=title))["items"])
            return result["id"]

        def accept(title, text, start):
            """功能名：处理本轮唯一一条合成待批。适用条件：演练实例中预期标题和正文已核对。
            子功能：计时到可见，模拟点击后复查列表与计数。不适用条件：不批准其他提案。
            """
            expect(items).to_have_count(1)
            expect(items).to_contain_text(title)
            expect(items).to_contain_text(text)
            expect(badge).to_have_text("1")
            print(f"{width} {title} visible after {monotonic()-start:.2f}s", flush=True)
            items.locator("[data-v4=accept]").click()
            expect(items).to_have_count(0)
            expect(page.locator(".pr-empty")).to_be_visible()
            expect(badge).to_have_text("")

        expect(count).to_have_text("0")
        send("先到", "第一项")
        expect(count).to_have_text("1")
        expect(badge).to_have_text("1")
        visit("inbox")
        expect(items).to_have_count(1)
        first = items.filter(has_text="先到")
        first.get_by_role("checkbox").check()
        second_id = send("集合地点", "一楼")
        second = items.filter(has_text="集合地点")
        expect(second).to_be_visible()
        expect(first.get_by_role("checkbox")).to_be_checked()
        second.locator("summary").click()
        field = second.locator("textarea")
        field.fill("一楼大厅")
        field.press("ArrowLeft")
        # 模拟本机服务短暂忙碌，原卡片仍能看，恢复时保留草稿。
        def unavailable(route):
            """功能名：模拟一次待批服务临时不可用。适用条件：隔离浏览器已打开编辑框。
            子功能：只让下一次只读待批查询失败。不适用条件：不干预审批请求或返回伪造记忆。
            """
            assert route.request.post_data_json.get("command") == "pending"
            route.fulfill(status=503, json={"error": "unavailable"})

        page.route("**/api", unavailable, times=1)
        expect(page.locator(".pr [role=status]")).to_contain_text("正在重试")
        expect(field).to_have_value("一楼大厅")
        expect(first.get_by_role("checkbox")).to_be_checked()
        send("第三项", "新来的项目 <em>不解析</em>")
        expect(items).to_have_count(3)
        expect(page.locator(".pr [role=status]")).to_be_empty()
        expect(field).to_be_focused()
        assert field.evaluate("el => el.selectionStart") == 3
        expect(field).to_have_value("一楼大厅")
        expect(first.get_by_role("checkbox")).to_be_checked()
        expect(items.locator("em")).to_have_count(0)
        check("edit")
        other = desk.new_page()
        other.goto(url)
        expect(other.locator("[data-v4=ask]")).to_be_disabled()
        visit("inbox", other)
        other.locator(".pr-card").filter(has_text="先到").locator("[data-v4=deny]").click()
        expect(other.locator(".pr-card")).to_have_count(2)
        page.bring_to_front()
        expect(items).to_have_count(2)
        expect(field).to_have_value("一楼大厅")
        expect(items.locator("input:checked")).to_have_count(0)
        expect(items.first.get_by_role("checkbox")).to_have_attribute("aria-label", "选择第 1 项")
        items.last.get_by_role("checkbox").check()
        page.locator("[data-v4=reject]").click()
        expect(items).to_have_count(1)
        expect(field).to_have_value("一楼大厅")
        second.locator("[data-v4=edit]").click()
        expect(items).to_have_count(0)
        other.bring_to_front()
        expect(other.locator(".pr-card")).to_have_count(0)
        other.close()
        page.bring_to_front()
        saved, = host.agent("recall", dict(conversation=who, query="集合地点"))["items"]
        assert saved["id"] == second_id and saved["content"] == "一楼大厅" and saved["use"] != "ready"
        print("PASS live arrival, retry, cursor, edits, selection, cross-window removal and explicit batch", flush=True)

        changed = send("集合地点", "二楼", "update_memory", target=second_id)
        start = monotonic()
        expect(items.locator(".pr-old")).to_contain_text("一楼大厅")
        accept("集合地点", "二楼", start)
        shared = send("集合提醒", "下雨时去室内", "reflect", basis=[changed], condition="读书会下雨时")
        start = monotonic()
        expect(items.locator("summary").last).to_contain_text("集合地点")
        accept("集合提醒", "下雨时去室内", start)
        visit("library")
        expect(records).to_have_count(2)
        expect(records.locator(":scope > .tag")).to_have_text(["已保存 · 待核实"]*2)
        expect(records.filter(has_text="集合地点").locator(".v4-belongs .tag")).to_have_text(["重要知识", "工作范围"])
        expect(records.filter(has_text="集合提醒").locator(".v4-belongs .tag")).to_have_text(["重要知识", "人格共同"])
        check("saved")
        for title in ("集合地点", "集合提醒"):
            records.filter(has_text=title).click()
            expect(panel).to_contain_text("已保存")
            expect(panel).to_contain_text("无需再次批准")
            expect(panel).to_contain_text("核实")
            for misleading in ("依赖未查全", "记录不完整", "受挑战"):
                expect(page.locator("#panel")).not_to_contain_text(misleading)
            check("detail-" + title)
            page.keyboard.press("Escape")
        now = datetime.now(UTC)
        objection = Note("opposed", "library", "claim", "不同说法", "暂不确定", "查证", now, "test", against=(changed,))
        host.engine.submit((Change("add", note=objection),), expected=host.store.read().head, known=now, token="review")
        # 人工补充反证后重开图书馆。待批实测没有重载或点击刷新。
        page.reload()
        expect(page.locator("[data-v4=ask]")).to_be_disabled()
        visit("library")
        expect(records.filter(has_text="集合地点")).to_contain_text("内容有争议")
        expect(records.filter(has_text="集合提醒")).to_contain_text("依据有争议")
        assert not host.agent("recall", dict(conversation=who, query="集合提醒"))["items"]
        check("disputed")
        host.engine.submit((Change("withdraw", "opposed"),), expected=host.store.read().head,
                           known=datetime.now(UTC), token="restore")
        assert any(row["id"] == shared for row in host.agent("recall", dict(conversation=who, query="集合提醒"))["items"])
        visit("inbox")
        expect(page.locator(".pr-empty")).to_be_visible()
        assert host.agent("forget", dict(conversation=who, target=changed))["status"] == "pending"
        accept("集合地点", "二楼", monotonic())
        visit("library")
        expect(records).to_have_count(1)
        expect(records).to_contain_text("缺少可用依据")
        records.click()
        expect(panel).to_contain_text("撤回")
        check("withdrawn")
        assert not host.agent("recall", dict(conversation=who, query="集合提醒"))["items"]
        assert host.agent("memory_status", {})["mode"] == "ask"
        page.keyboard.press("Escape")
        visit("inbox")
        expect(page.locator(".pr-empty")).to_be_visible()
        check_lifecycle(page, host, who)
        assert not errors, errors
        print(f"PASS {width} saved, not verified, disputed and withdrawn, no page errors", flush=True)


def main():
    """功能名：启动隔离浏览器回归。适用条件：本地具备 Playwright 的 CPU 环境。
    子功能：桌面和窄屏逐次复跑，按需指定解压件和截图目录。不适用条件：不读写日常助手配置。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.output:
        args.output.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=CPU_BROWSER)
        try:
            for width in (1366, 390):
                with TemporaryDirectory(prefix="灵枢审批 ") as tmp:
                    exercise(browser, Path(tmp).resolve(), width, args.bundle, args.output)
        finally:
            browser.close()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("验收需要启用断言，请关闭 -O 和 -OO")
    main()
