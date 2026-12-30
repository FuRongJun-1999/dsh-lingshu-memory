"""在独立助手、工作台与 DSH 之间实测版本、归属、任务现名和历史提示。"""

import hashlib
import os
from pathlib import Path

from playwright.sync_api import expect

from lingshu.adapters.release import VERSION
from .v11_client import options
from .v11_ui import desk
from .v4_feedback_cases import Checks


def check_ui(opts, width):
    """功能名：双尺寸核对试用反馈。适用条件：隔离的 DSH 与源码或解压后的工作台。
    子功能：从聊天登记、改名、更换依据，在工作台核对当前显示、旧总结和构建号。
    不适用条件：不接触日常助手、用户资料、模型或真实审批队列。
    """
    output = os.environ.get("PERSONA_UI_OUTPUT")
    if output:
        Path(output).mkdir(parents=True, exist_ok=True)
    build = "Python 版"
    if opts.bundle:
        manifest = (opts.bundle / "_internal/bundle.json").read_bytes()
        build = "构建 " + hashlib.sha256(manifest).hexdigest()[:12]
    with desk(opts, width) as ui:
        pg = ui.page
        c = Checks(ui.owner, ui.call)
        article = c.note("征稿公告", matter="地理组")
        matter = c.send(
            "remember", part="matter", name="报刊社", aliases=["窗台编辑部"]
        )["matter_id"]
        c.revise("move", article, matter=matter)
        task = c.task("海棠校务")
        c.send(
            "update_memory",
            operation="rename",
            target=task,
            name="紫荆编校",
            reason="改名",
        )
        c.send("forget", operation="cancel", target=task, reason="本期取消")
        old = c.lesson("送样提示", article)
        c.revise("change", article, content="西山路三号")
        c.revise("change", article, content="九柳街")
        pg.reload()
        expect(pg.locator(".pr-switch")).to_be_visible()
        dashboard = pg.locator(f'.pr-row[data-id="{task}"]')
        expect(dashboard).to_contain_text("紫荆编校")
        expect(dashboard).to_contain_text("已取消")
        expect(pg.locator(f'.pr-row[data-id="{old}"]')).to_have_count(0)
        if width < 800:
            pg.locator("#top [data-action=menu]").click()
        about = pg.locator(".about-build")
        expect(about.locator("summary")).to_contain_text(VERSION)
        about.locator("summary").click()
        expect(about.locator("b")).to_have_text(build)
        ui.check("feedback-build", output)
        about.locator("summary").click()
        if width < 800:
            pg.locator("#rail [data-action=menu]").click()
        ui.visit("matters")
        pg.locator("[data-mt-hints]").click()
        hint = pg.locator(f'[data-mt-read="{old}"][data-known]')
        expect(hint).to_have_text("回看当时原文")
        editor = pg.locator("[data-mt-editor]")
        expect(editor).not_to_contain_text("合成小结")
        hint.click()
        expect(editor.locator(".mt-source")).to_contain_text("合成小结")
        ui.check("feedback-history", output)
        field = pg.locator("#find input")
        field.fill("窗台编辑部")
        field.press("Enter")
        hit = pg.locator("#main .record")
        expect(hit).to_have_count(1)
        expect(hit).to_contain_text("报刊社")
        expect(hit).to_contain_text("征稿公告")
        expect(hit).not_to_contain_text("地理组")
        field.fill("紫荆编校")
        field.press("Enter")
        expect(hit).to_contain_text("紫荆编校")
        expect(hit).to_contain_text("已取消")
        hit.click()
        detail = pg.locator("#panel")
        expect(detail.locator("h1")).to_have_text("紫荆编校")
        expect(detail.locator(".v4-belongs")).to_contain_text("海棠校务")
        expect(detail.locator(".v4-belongs")).to_contain_text("已取消")
        ui.check("feedback-task", output)
        print(
            "PASS",
            width,
            build,
            "history, moved alias, cancelled renamed task",
            flush=True,
        )


if __name__ == "__main__":
    args = options()
    for viewport in (1366, 390):
        check_ui(args, viewport)
