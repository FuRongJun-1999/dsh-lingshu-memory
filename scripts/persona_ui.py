"""在独立 DSH 网页和工作台检查人格管理。只点合成库，无模型请求。"""

from contextlib import ExitStack
from pathlib import Path
import os
from playwright.sync_api import expect

from lingshu.adapters.instance import open_instance
from lingshu.adapters.personas import Directory
from lingshu.adapters.release import VERSION
from lingshu.persona import Persona
from scripts.v4_dsh_web import web_page
from scripts.v11_client import options
from scripts.v11_profile import start_studio
from scripts.v11_dsh import isolated, turn
from scripts.persona_directory import add


def navigate(page, name):
    """功能名：通过本机目录导航。适用条件：正式临时库的工作台页面。
    子功能：等待点击生效。不适用条件：不操作任何已有窗口。
    """
    page.locator(f"#rail [data-id={name}]").click()


def check(opts):
    """功能名：模拟第一次创建并接入。适用条件：全新 DSH 及工作台。
    子功能：核对列表、预览、版本、刷新、窄屏和首轮交付。不适用条件：无模型或真人首答。
    """
    with (
        isolated(opts.node, opts.client) as (folder, host, env, browser, cli),
        ExitStack() as stack,
    ):
        url, real = start_studio(stack, folder, opts.bundle)
        if opts.bundle:
            env["DSH_HOME"] = str(real / ".dsh")
        pg = browser.new_page(viewport={"width": 1366, "height": 864})
        pg.set_default_timeout(9500)
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(url)
        navigate(pg, "directory")
        rows = pg.locator(".pm-table tbody tr")
        expect(rows).to_have_count(1)

        def button(what):
            """功能名：容器内按钮。适用条件：只有一个当前工作台。
            子功能：按固定数据标签选择。不适用条件：不匹配其他应用。
            """
            return pg.locator(f"[data-pm={what}]")

        button("new").click()
        pg.locator("[data-pm-name]").fill("练习蓝湾")
        prompt = pg.locator("[data-pm-prompt]")
        assert "我是练习蓝湾" in prompt.input_value()
        button("preview").click()
        expect(pg.locator("[data-pm-review]")).to_contain_text("我是练习蓝湾")
        prompt.fill(prompt.input_value() + "\n仅作临时练习。")
        expect(button("create")).to_have_count(0)
        button("preview").click()
        button("create").click()
        expect(rows).to_have_count(2)
        current = pg.locator(".pm-table tr[aria-current=true]")
        expect(current).to_contain_text("练习蓝湾")
        selected = current.get_attribute("data-member")
        expect(pg.locator("#rail .workspace")).to_contain_text("练习蓝湾")
        expect(pg.locator("#rail .workspace")).to_contain_text(selected[-6:])
        assert VERSION in pg.title()
        current.locator("[data-pm=info]").click()
        expect(pg.locator("[data-pm-active]")).to_contain_text("我是练习蓝湾")
        button("history").click()
        button("backup").click()
        expect(pg.locator(".pm-snapshot")).to_have_count(1)
        button("restore_preview").click()
        expect(pg.locator("[data-pm-area]")).to_contain_text("仅作临时练习")
        button("cancel").click()
        navigate(pg, "profile")
        expect(pg.locator(".profile")).to_contain_text("当前版本")
        pg.locator("[data-pf-editor] textarea").fill("我是练习蓝湾，第二版。")
        pg.locator("[data-pf-preview]").click()
        pg.locator("[data-pf-confirm]").click()
        expect(pg.locator(".profile details")).to_have_count(3)
        pg.locator(".profile details").filter(
            has=pg.locator("[data-pf-restore]")
        ).first.locator("summary").click()
        pg.locator("[data-pf-restore]").first.click()
        expect(pg.locator("[data-pf-review]")).to_contain_text("仅作临时练习")
        navigate(pg, "directory")
        expect(current).to_contain_text("练习蓝湾")
        current.locator("[data-id=connect]").click()
        pg.get_by_role("button", name="连接 DSH", exact=True).click()
        expect(pg.locator("[data-assistant=dsh]")).to_have_attribute(
            "data-state", "ready"
        )
        navigate(pg, "directory")
        expect(current).to_contain_text("DSH")
        root = real / "Lingshu/default"
        main = open_instance(root)
        group = Directory(main, Persona)
        blue = group.get(selected)
        assert main.scope != blue.scope
        button("new").click()
        pg.locator("[data-pm-name]").fill("正在编辑")
        add(group, main, name="参考册", prompt="我是参考册。")
        expect(rows).to_have_count(3, timeout=9000)
        expect(pg.locator("[data-pm-name]")).to_have_value("正在编辑")
        button("cancel").click()
        for width in (1366, 390):
            pg.set_viewport_size({"width": width, "height": 864})
            if width == 390:
                expect(pg.locator('#rail [data-id=directory]')).not_to_be_in_viewport()
                current.locator("[data-pm=info]").click()
                expect(pg.locator("[data-pm-active]")).to_have_text(
                    "我是练习蓝湾，第二版。"
                )
                button("cancel").click()
                pg.evaluate("window.scrollTo(0,0)")
            assert pg.evaluate("document.documentElement.scrollWidth<=innerWidth"), (
                width
            )
            if os.getenv("PERSONA_UI_OUTPUT"):
                pg.screenshot(
                    path=str(
                        Path(os.environ["PERSONA_UI_OUTPUT"]) / f"directory-{width}.png"
                    ),
                    full_page=True,
                )
        pg.set_viewport_size({"width": 1366, "height": 864})
        seen = []
        host.observe = lambda d: seen.append(
            "我是练习蓝湾，第二版。" in str(d.get("system"))
        )
        with web_page(cli, env, folder, browser) as page:
            (status,) = turn(
                page,
                host,
                lambda r: ("memory_status", {}) if not r else (None, "完成蓝湾检查"),
            )
            assert (
                status["persona"] == selected
                and status["mode"] == "ask"
                and all(seen)
                and seen
            )
            assert status["persona_version"] == Persona(blue).profile_version()
        rows.first.locator("[data-pm=open]").click()
        expect(current).to_have_attribute("data-member", main.scope.owner)
        assert not errors, errors[:2]
        print(
            "PASS M2 desktop/mobile create/preview/edit/backups/history; automatic refresh, DSH same selected persona/version, no settings typed"
        )


if __name__ == "__main__":
    check(options())
