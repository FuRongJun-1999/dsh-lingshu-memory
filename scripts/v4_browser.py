"""单人格工作台浏览器回归。仅使用隔离实例，模拟本机人类和助手。"""
import argparse
import json
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from lingshu.adapters.instance import open_instance
from lingshu.desktop import LocalStudio
from lingshu.persona import Persona

if __package__:
    from .v4_qa import CPU_BROWSER
else:
    from v4_qa import CPU_BROWSER

def exercise(browser, root, width, output):
    """功能名：检查统一工作台。适用条件：隔离实例及指定视口。
    子功能：打开浏览器、逐步操作并核对实际记忆。不适用条件：不访问外部页面。
    """
    studio = LocalStudio()
    url = studio.start("new_instance", root)
    page = browser.new_page(viewport={"width": width, "height": 900})
    page.set_default_timeout(4500)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def visit(name):
        """功能名：打开工作台功能。适用条件：已加载本机页面。
        子功能：按宽度展开侧栏并查找更多功能。不适用条件：不直接调用页面内部函数。
        """
        if width < 800:
            page.locator("#top [data-action=menu]").click()
        target = page.locator(f"#rail [data-id={name}]")
        if not target.count():
            page.locator("#rail [data-desk=more]").click()
            target = page.locator(f"#desk-more [data-id={name}], #desk-more [data-action={name}]")
        target.click()

    def check_view(label):
        """功能名：核对布局和错误。适用条件：浏览器处于待测页面。
        子功能：按需截图并核对视口宽度及脚本异常。不适用条件：不取代人工检查可读性。
        """
        if output:
            page.screenshot(path=output / f"{label}-{width}.png", full_page=True, animations="disabled")
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), label
        assert not errors, errors

    try:
        page.goto(url)
        expect(page.locator("[data-v4=ask]")).to_be_disabled()
        dsh = Path(os.environ["DSH_HOME"]) / "cordis.patch.yml"
        codex = Path(os.environ["CODEX_HOME"]) / "config.toml"
        expect(page.get_by_role("button", name="连接 Codex", exact=True)).to_be_enabled()
        expect(page.locator(".pr :is(input, textarea, select):visible")).to_have_count(0)
        assert not dsh.parent.exists() and not codex.parent.exists()
        check_view("start")
        for name, path in (("DSH", dsh), ("Codex", codex)):
            page.get_by_role("button", name="连接 " + name, exact=True).click()
            expect(page.locator(f"[data-assistant={name.lower()}]")).to_have_attribute("data-state", "ready")
            assert path.is_file() and (name == "Codex" or not codex.exists())
        expect(page.locator("[data-v4=ask]")).to_be_disabled()
        check_view("ready")
        app = Persona(open_instance(root))
        a = app.agent("identity", {"task": "读书会"})["conversation"]
        b = app.agent("identity", {"task": "庭院"})["conversation"]
        for title, content, handle in (("雨天见面", "三点", a), ("别处", "四点", b), ("旧说法", "<em>内容</em>", b)):
            result = app.agent("remember", dict(conversation=handle, title=title, content=content))
            assert result["status"] == "pending"
        visit("inbox")
        expect(page.locator(".pr-card")).to_have_count(3)
        assert not page.locator(".pr-card em").count()
        check_view("inbox")
        card = page.locator(".pr-card").first
        card.locator("summary").click()
        card.locator("textarea").fill("四点在大厅")
        card.locator("[data-v4=edit]").click()
        expect(page.locator(".pr-card")).to_have_count(2)
        assert app.agent("recall", dict(conversation=a, query="雨天见面"))["items"][0]["content"] == "四点在大厅"
        page.locator("input[type=checkbox]").first.check()
        page.locator("[data-v4=many]").click()
        expect(page.locator(".pr-card")).to_have_count(1)
        page.locator(".pr-card [data-v4=deny]").click()
        expect(page.locator(".pr-card")).to_have_count(0)
        visit("persona")
        expect(page.locator(".pr-row")).to_have_count(2)
        page.locator("[data-v4=full]").click()
        expect(page.locator("[data-v4=full]")).to_be_disabled()
        assert app.agent("memory_status", {})["mode"] == "full"
        page.locator("[data-v4=ask]").click()
        expect(page.locator("[data-v4=ask]")).to_be_disabled()
        check_view("home")
        page.locator(".pr-row").filter(has_text="雨天见面").click()
        expect(page.locator("#panel .original")).to_contain_text("四点在大厅")
        expect(page.locator("#panel .trust-panel")).to_be_visible()
        check_view("detail")
        page.keyboard.press("Escape")
        visit("identities")
        page.get_by_label("按工作筛选", exact=True).select_option(label="读书会")
        expect(page.locator(".pr-row")).to_have_count(1)
        page.locator('.pr details > summary:has-text("会话与匹配依据")').click()
        page.get_by_label("调整工作", exact=True).first.fill("日常")
        page.locator("[data-v4=correct]").first.click()
        expect(page.get_by_label("按工作筛选", exact=True)).to_contain_text("日常")
        assert app.agent("identity", dict(conversation=b))["task"] == "日常"
        check_view("jobs")
        page.locator('.pr details > summary:has-text("会话与匹配依据")').click()
        stop = page.get_by_role("button", name="停用会话").first
        page.once("dialog", lambda dialog: dialog.dismiss())
        stop.click()
        assert len(app.dashboard()["conversations"]) == 2
        page.once("dialog", lambda dialog: dialog.accept())
        stop.click()
        expect(page.locator("[data-v4=revoke]")).to_have_count(1)
        assert app.dashboard()["conversations"][0]["name"] == "读书会"
        separate = app.agent("identity", {"task": "读书会"})
        ambiguous = app.agent("identity", {"task": "继续读书会"})
        assert separate["reason"] == "separate" and ambiguous["reason"] == "ambiguous"
        ask = {"conversation": ambiguous["conversation"], "query": "雨天见面"}
        assert not app.agent("recall", ask)["items"]
        visit("persona")
        visit("identities")
        row = page.locator(".pr-bar[data-row]").filter(has_text="请点选要继续的工作")
        row.get_by_role("button", name="选择已有工作").click()
        picker = row.get_by_role("combobox", name="要继续的工作")
        target = next(c for c in app.dashboard()["choices"] if c["name"] == "读书会")
        picker.select_option(target["job"])
        check_view("choice")
        row.get_by_role("button", name="继续这项工作").click()
        expect(row).to_have_count(0)
        assert app.agent("recall", ask)["items"][0]["content"] == "四点在大厅"
        assert not app.agent("recall", dict(ask, conversation=separate["conversation"]))["items"]
        visit("connect")
        expect(page.get_by_role("button", name="断开 Codex")).to_be_enabled()
        expect(page.locator(".pr :is(input, textarea, select):visible")).to_have_count(0)
        check_view("manage")
        before = codex.read_bytes()
        page.once("dialog", lambda dialog: dialog.dismiss())
        page.get_by_role("button", name="断开 Codex").click()
        assert codex.read_bytes() == before
        page.once("dialog", lambda dialog: dialog.accept())
        page.get_by_role("button", name="断开 Codex").click()
        expect(page.get_by_role("button", name="连接 Codex")).to_be_enabled()
        assert not codex.exists() and dsh.is_file()
        other = Persona(open_instance(root.with_name(root.name + "-other"), create=True))
        assert other.local("assistant", dict(host="codex", action="connect"))["state"] == "ready"
        visit("persona")
        before = codex.read_bytes()
        page.once("dialog", lambda dialog: dialog.dismiss())
        page.get_by_role("button", name="切换 Codex 连接").click()
        assert codex.read_bytes() == before
        page.once("dialog", lambda dialog: dialog.accept())
        page.get_by_role("button", name="切换 Codex 连接").click()
        expect(page.locator("[data-assistant=codex]")).to_have_attribute("data-state", "ready")
        assert codex.read_bytes() != before
        visit("connect")
        page.locator(".pr-advanced summary").click()
        config_text = page.locator(".pr textarea")
        expect(config_text).to_have_value(re.compile(r'"mcpServers"'))
        entry = json.loads(config_text.input_value())["mcpServers"]["lingshu"]
        page.locator(".pr select").select_option("fields")
        expect(config_text).to_be_hidden()
        fields = page.locator(".pr-field input")
        values = ["lingshu", entry["command"], *entry["args"]]
        expect(fields).to_have_count(len(values))
        for row, value in enumerate(values):
            expect(fields.nth(row)).to_have_value(value)
            assert not fields.nth(row).is_editable()
        check_view("fields")
        page.locator(".pr select").select_option("toml")
        expect(fields).to_have_count(0)
        expect(config_text).to_be_visible()
        expect(page.locator(".pr textarea")).to_have_value(re.compile(r"\[mcp_servers\.lingshu\]"))
        check_view("connect")
        for name in ("atlas", "diary", "library", "contacts", "search", "planner", "episodes", "life",
                     "self-view", "experience", "evolution", "skills", "handover"):
            visit(name)
            if name in ("self-view", "experience"):
                expect(page.locator("dialog[open]")).to_be_visible()
                check_view(name)
                page.keyboard.press("Escape")
                expect(page.locator("dialog[open]")).to_have_count(0)
                continue
            expect(page.locator("#rail .selected")).to_have_attribute("data-id", name)
            check_view(name)
        if width < 800:
            page.locator("#top [data-action=menu]").click()
        page.locator("#rail [data-desk=settings]").click()
        expect(page.locator("#desk-settings")).to_be_visible()
        check_view("settings")
        page.keyboard.press("Escape")
        if width < 800:
            page.keyboard.press("Escape")
        visit("persona")
        page.locator(".pr-row").filter(has_text="雨天见面").click()
        page.locator("#panel [data-action=correct]").click()
        page.locator("#panel [name=body]").fill("傍晚在大厅")
        page.locator("#panel button[type=submit]").last.click()
        expect(page.locator("#panel")).not_to_be_visible()
        expect(page.locator(".pr-row").filter(has_text="本机人工")).to_have_count(1)
        assert app.agent("recall", dict(conversation=a, query="雨天见面"))["items"][0]["content"] == "傍晚在大厅"
        visit("search")
        picker = page.locator("#work-filter")
        picker.select_option(label="读书会")
        expect(page.locator(".record")).to_have_count(1)
        expect(page.locator(".record").first).to_contain_text("雨天见面")
        page.locator("#history").check()
        expect(page.locator(".record")).to_have_count(2)
        check_view("history")
        page.locator("#history").uncheck()
        expect(page.locator(".record")).to_have_count(1)
        page.locator(".record").click()
        page.locator("#panel [data-action=archive]").click()
        page.locator("#confirm [value=yes]").click()
        expect(page.locator("#panel")).not_to_be_visible()
        assert not app.agent("recall", dict(conversation=a, query="雨天见面"))["items"]
        page.locator("#history").check()
        page.locator(".record").filter(has_text="归档").first.click()
        page.locator("#panel [data-action=restore]").click()
        page.locator("#confirm [value=yes]").click()
        expect(page.locator("#panel")).not_to_be_visible()
        assert app.agent("recall", dict(conversation=a, query="雨天见面"))["items"]
        visit("persona")
        page.locator(".pr-row").filter(has_text="雨天见面").click()
        page.locator("#panel [data-action=withdraw]").click()
        page.locator("#confirm [value=yes]").click()
        expect(page.locator("#panel")).not_to_be_visible()
        assert not app.agent("recall", dict(conversation=a, query="雨天见面"))["items"]
        assert not errors, errors
        print(json.dumps({"width": width, "approved": 2, "rejected": 1, "task": "corrected",
                          "mode": "ask", "errors": errors}))
    except Exception:
        if output:
            page.screenshot(path=output / f"failure-{width}.png", full_page=True)
        print(page.locator("body").inner_text()[:500], errors)
        raise
    finally:
        page.close()
        studio.stop()


def main():
    """功能名：运行双宽度浏览器验收。适用条件：已安装 Chromium 测试环境。
    子功能：各建临时实例，检查后关闭浏览器。不适用条件：不测试真实手机。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    out = parser.parse_args().output
    with sync_playwright() as pw, TemporaryDirectory() as tmp:
        browser = pw.chromium.launch(args=CPU_BROWSER)
        try:
            for width in (1366, 390):
                root = Path(tmp).resolve() / str(width)
                with patch.dict(os.environ, {"DSH_HOME": str(root.with_name(f"dsh-{width}")),
                                             "CODEX_HOME": str(root.with_name(f"codex-{width}"))}):
                    exercise(browser, root, width, out)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
