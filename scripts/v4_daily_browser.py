"""使用隔离的 DSH 工具和本机临时工作台，实际操作日常申请和人物页。"""
from __future__ import annotations

import argparse
import os
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from lingshu.adapters.instance import open_instance
from lingshu.desktop import LocalStudio
from lingshu.persona import Persona
from scripts.v4_qa import CPU_BROWSER, trial_studio
from scripts.v4_safety_dsh import connector


def exercise(args, browser, folder, width):
    """功能名：联动 DSH 与工作台。适用条件：每次运行新建专用目录和两端连接。
    子功能：核对聊天标记、停用目标、取消后的刷新、编辑提示和还原、同名卡逐张与批量批准，以及从联系人页找回人物卡。
    不适用条件：只操作本进程创建的合成申请，不读取个人工作台或启动模型。
    """
    with ExitStack() as stack:
        if args.bundle:
            url, home = stack.enter_context(trial_studio(args.bundle / "lingshu-mcp.exe", folder))
        else:
            home = folder
            stack.enter_context(patch.dict(os.environ, dict(DSH_HOME=str(home / ".dsh"),
                                                           CODEX_HOME=str(home / ".codex"))))
            studio = LocalStudio()
            stack.callback(studio.stop)
            url = studio.start("new_instance", home / "Lingshu/default")
        root = home / "Lingshu/default"
        owner = Persona(open_instance(root))
        assert not owner.dashboard()["pending"] and not owner.dashboard()["records"]
        errors = []
        desk = browser.new_context(viewport={"width": width, "height": 900})
        stack.callback(desk.close)
        desk.set_default_timeout(7500)
        desk.on("weberror", lambda err: errors.append(str(err.error)))
        page = desk.new_page()
        page.goto(url)
        expect(page.locator("[data-v4=ask]")).to_be_disabled()

        def visit(name):
            """功能名：用导航进入指定页。适用条件：桌面或手机宽度。
            子功能：窄屏展开侧栏。不适用条件：不用刷新或隐藏命令代替点击。
            """
            if width < 800:
                page.locator("#top [data-action=menu]").click()
            page.locator(f"#rail [data-id={name}]").click()

        def capture(name):
            """功能名：检查待批和人物页。适用条件：本次合成内容已显示。
            子功能：核对脚本异常和溢出，可选保存截图。不适用条件：不截取真实数据。
            """
            assert not errors, errors
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
            if args.output:
                page.evaluate("window.scrollTo(0, 0)")
                page.screenshot(path=args.output / f"{name}-{width}.png", full_page=True, animations="disabled")

        visit("inbox")
        expect(page.locator(".pr-empty")).to_be_visible()
        cards = page.locator(".pr-card")
        badge = page.locator("#rail [data-id=inbox] span")
        with connector(args, root) as call:
            chat = call("identity", task="修补班")
            who = chat["conversation"]
            others = [call("identity", task="修补班", resume=True) for _ in range(2)]
            visit("identities")
            page.locator(".pr details summary").click()
            labels = page.locator(".pr [data-row] .pr-chat-code")
            expect(labels).to_have_count(3)
            assert len(set(labels.all_text_contents())) == 3
            for item in [chat, *others]:
                expect(labels.filter(has_text=item["chat_code"])).to_have_count(1)
                assert item["conversation"] not in page.locator(".pr").inner_text()
            capture("chat-labels")
            stopping, other = others
            line = page.locator(".pr [data-row]").filter(has_text=stopping["chat_code"])
            confirmations = []

            def accept_test(dialog):
                """功能名：核对停用对象。适用条件：临时实例的指定合成聊天。
                子功能：只在标记完全一致时确认测试弹窗。不适用条件：不处理其他对话框或批准申请。
                """
                confirmations.append(dialog.message)
                if dialog.type == "confirm" and stopping["chat_code"] in dialog.message:
                    dialog.accept()
                else:
                    dialog.dismiss()

            page.once("dialog", accept_test)
            line.locator("[data-v4=revoke]").click()
            expect(labels).to_have_count(2)
            assert len(confirmations) == 1 and stopping["chat_code"] in confirmations[0]
            assert call("identity", conversation=stopping["conversation"])["reason"] == "conversation"
            assert call("identity", conversation=other["conversation"])["chat_code"] == other["chat_code"]
            print("PASS", width, "#303 #306 same work, chat labels, correct revoke confirmation")
            visit("inbox")
            wrong = dict(conversation=who, title="集合点", content="古籍室北门", area="common")
            a = call("remember", **wrong)
            assert a["status"] == "pending"
            expect(cards).to_have_count(1)
            expect(cards).to_contain_text("人格共同")
            expect(cards.locator(".pr-chat-code")).to_contain_text(chat["chat_code"])
            people = dict(conversation=who, part="person", name="沈青", caption="古籍修复师",
                          aliases=["青师傅", "小沈"], request_id="p")
            person = call("remember", **people)
            assert person["status"] == "pending"
            expect(cards).to_have_count(2)
            expect(badge).to_have_text("2")
            draft = cards.filter(has_text="将新建人物卡")
            for name in ("沈青", "古籍修复师", "青师傅、小沈"):
                expect(draft).to_contain_text(name)
            draft.locator("summary").click()
            reset = draft.get_by_role("button", name="还原修改", exact=True)
            hint_card = draft.locator(".pr-edit-help")
            expect(reset).to_be_hidden()
            expect(hint_card).to_be_hidden()
            draft.locator("[name=name]").fill("误填姓名")
            draft.locator("[name=caption]").fill("误填备注")
            draft.locator("[name=aliases]").fill("误填别名")
            draft.locator("input[type=checkbox]").check()
            note = cards.filter(has_text="集合点")
            note.locator("summary").click()
            note.get_by_label("修改标题").fill("仅供检验")
            note.get_by_label("修改正文").fill("本项不能被别的按钮覆盖")
            expect(reset).to_be_visible()
            expect(hint_card).to_be_visible()
            expect(hint_card).to_contain_text("还原修改")
            expect(note.locator(".pr-edit-help")).to_be_visible()
            reset.click()
            expect(reset).to_be_hidden()
            expect(hint_card).to_be_hidden()
            expect(note.locator(".pr-edit-help")).to_be_visible()
            expect(draft.locator("[name=name]")).to_have_value("沈青")
            expect(draft.locator("[name=caption]")).to_have_value("古籍修复师")
            expect(draft.locator("[name=aliases]")).to_have_value("青师傅\n小沈")
            expect(draft.locator("input[type=checkbox]")).to_be_checked()
            expect(note.get_by_label("修改正文")).to_have_value("本项不能被别的按钮覆盖")
            draft.locator("[name=caption]").fill("古籍修复与装帧")
            note.get_by_role("button", name="还原修改", exact=True).click()
            expect(note.locator(".pr-edit-help")).to_be_hidden()
            expect(hint_card).to_be_visible()
            expect(note.get_by_label("修改标题")).to_have_value(wrong["title"])
            expect(note.get_by_label("修改正文")).to_have_value(wrong["content"])
            expect(draft.locator("[name=caption]")).to_have_value("古籍修复与装帧")
            assert owner.pending()["count"] == 2 and not owner.dashboard()["records"]
            print("PASS", width, "reset one edit, original fields restored, other draft and selection preserved, no decision")
            draft.locator("[name=aliases]").fill("青师傅\n装帧师")
            expect(reset).to_be_visible()
            assert call("forget", conversation=who, target=a["id"], pending_only=True)["status"] == "cancelled"
            expect(cards).to_have_count(1)
            expect(badge).to_have_text("1")
            expect(draft.locator("[name=caption]")).to_have_value("古籍修复与装帧")
            expect(draft.locator("input[type=checkbox]")).to_be_checked()
            draft.locator("[data-v4=accept]").click()
            expect(draft.locator("[data-v4=edit]")).to_be_focused()
            assert owner.pending()["count"] == 1
            page.locator("[data-v4=many]").click()
            expect(draft.locator("[data-v4=edit]")).to_be_focused()
            assert owner.pending()["count"] == 1
            expect(draft.get_by_role("button", name="还原修改", exact=True)).to_be_visible()
            expect(hint_card).to_contain_text("保存修改并批准")
            expect(page.locator("#notice.show")).to_have_count(0)
            aliases = draft.locator("[name=aliases]").bounding_box()
            assert hint_card.bounding_box()["y"] >= aliases["y"] + aliases["height"]
            capture("person-edit")
            draft.locator("[data-v4=edit]").click()
            expect(cards).to_have_count(0)
            assert not owner.dashboard()["records"]
            assert call("remember", **people)["person_id"].startswith("person-")
            assert call("remember", **dict(wrong, area="work"))["status"] == "pending"
            expect(cards).to_have_count(1)
            expect(cards).to_contain_text("工作")
            expect(cards).not_to_contain_text("人格共同")
            cards.locator("[data-v4=accept]").click()
            expect(cards).to_have_count(0)
            item, = call("recall", conversation=who, query="集合点")["items"]
            assert item["area"] == "work"
            assert call("remember", conversation=who, part="contacts", title="沈青", content="周五到访")["status"] == "pending"
            expect(cards).to_contain_text("不会新建人物卡")
            cards.locator("[data-v4=deny]").click()
            expect(cards).to_have_count(0)
        page.get_by_role("button", name="查看人物卡 · 沈青", exact=True).click()
        expect(page.locator("#net-inspector h2")).to_have_text("沈青")
        expect(page.locator("#net-inspector")).to_contain_text("古籍修复与装帧")
        expect(page.locator("#net-inspector")).to_contain_text("青师傅、装帧师")
        expect(page.locator("#net-controls [name=start] option")).to_have_count(1)
        capture("person-network")
        visit("inbox")
        with connector(args, root) as call:
            another = call("remember", **dict(people, caption="第二位修复师", request_id="p2"))
            assert another["status"] == "pending"
            expect(cards).to_have_count(1)
            cards.locator("[data-v4=accept]").click()
            expect(cards).to_have_count(0)
            links = page.locator(".pr-person-links button")
            expect(links).to_have_count(2)
            capture("approved-pair")
            selection = page.locator("#net-controls [name=start]")
            ids = set()
            for request, caption in ((another, "第二位修复师"), (person, "古籍修复与装帧")):
                ticket = call("memory_status", conversation=who, receipt=request["id"])["receipt"]
                assert ticket["status"] == "saved"
                key = ticket["person_id"]
                ids.add(key)
                link = links.filter(has_text=caption)
                expect(link).to_contain_text("沈青 · " + caption + " · #")
                expect(link).to_have_attribute("data-id", key)
                link.click()
                expect(selection.locator("option")).to_have_count(2)
                expect(selection).to_have_value(key)
                expect(page.locator("#net-inspector")).to_contain_text(caption)
                visit("inbox")
                expect(links).to_have_count(2)
            twins = [call("remember", **dict(people, caption="同名<校对>", request_id=f"p{i}")) for i in (3, 4)]
            expect(cards).to_have_count(2)
            for box in cards.locator("input[type=checkbox]").all():
                box.check()
            page.locator("[data-v4=many]").click()
            expect(cards).to_have_count(0)
            expect(links).to_have_count(4)
            expect(links.filter(has_text="同名<校对>")).to_have_count(2)
            assert len(set(links.all_text_contents())) == 4
            assert links.first.evaluate("b => b.parentNode.scrollHeight <= b.parentNode.clientHeight")
            capture("card-links")
            for twin in twins:
                receipt = call("memory_status", conversation=who, receipt=twin["id"])["receipt"]
                key = receipt["person_id"]
                assert key not in ids
                ids.add(key)
                page.locator(f'.pr-person-links button[data-id="{key}"]').click()
                expect(selection).to_have_value(key)
                expect(page.locator("#net-inspector")).to_contain_text("同名<校对>")
                visit("inbox")
            expect(links).to_have_count(4)
            assert len(ids) == 4 and not any(key in page.locator(".pr").inner_text() for key in ids)
            print("PASS", width, "#1178 four distinct approved links, edits, identical names and captions, exact targets")
        visit("contacts")
        page.locator("[data-action=new]").click()
        page.locator("#write [name=part]").select_option("contacts")
        page.locator("#write [name=kind]").select_option("promise")
        phrase = page.locator("#write [name=phrase]")
        hint = page.locator("#hint")
        due = page.locator("#write [name=due]")
        for text, example in (("今天", "超出试算范围"), ("本周一", "366 天"), ("367天后", "超出试算范围"),
                              ("改天吧", "没能识别日期"), ("", "请填写"), ("明天", "候选日期")):
            phrase.fill(text)
            page.locator("#calc-day").click()
            expect(hint).to_contain_text(example)
            expect(due).to_have_value("")
        day = hint.locator("button").inner_text()
        hint.locator("button").click()
        expect(due).to_have_value(day + "T09:00")
        phrase.fill("有空再约")
        page.locator("#calc-day").click()
        expect(hint).to_contain_text("下周五")
        expect(due).to_have_value(day + "T09:00")
        capture("date-help")
        page.keyboard.press("Escape")
        if width < 800:
            page.locator("#top [data-action=menu]").click()
        page.locator("#rail [data-desk=more]").click()
        page.locator("#desk-more [data-id=plugin]").click()
        with connector(args, root) as call:
            assert call("memory_status")["paused"] is False
            page.get_by_role("button", name="暂停记忆", exact=True).click()
            restore = page.get_by_role("button", name="恢复记忆", exact=True)
            expect(restore).to_be_visible()
            assert call("memory_status")["paused"] is True
            restore.click()
            expect(page.get_by_role("button", name="暂停记忆", exact=True)).to_be_visible()
            assert call("memory_status")["paused"] is False
        visit("inbox")
        expect(page.locator(".pr-empty")).to_be_visible()
        expect(page.locator(".pr-person-links")).to_be_hidden()
        expect(links).to_have_count(0)
        with connector(args, root) as call:
            new_card = call("remember", **dict(people, caption="新学员", request_id="p5"))
            expect(cards).to_have_count(1)
            cards.locator("[data-v4=accept]").click()
            expect(links).to_have_count(1)
            expect(links).to_contain_text("沈青 · 新学员 · #")
            latest = call("memory_status", conversation=who, receipt=new_card["id"])["receipt"]
            expect(links).to_have_attribute("data-id", latest["person_id"])
        visit("contacts")
        expect(page.locator("#rail [data-id=contacts] span")).to_have_text("0")
        expect(page.locator("#main")).to_contain_text("人物卡不计入记录数")
        page.get_by_role("button", name="打开关系网", exact=True).click()
        expect(selection.locator("option")).to_have_count(5)
        assert set(selection.locator("option").evaluate_all("options => options.map(o => o.value)")) == (
            ids | {latest["person_id"]})
        print("PASS", width, "#1178 contacts count zero, five approved cards accessible in the network")
        assert not errors, errors
        print(f"PASS {width} #308 date hints, manual confirmation, pause and resume via DSH")
        print(f"PASS {width} #1179 live removal, preserve edits, approve corrected once, #1178 person page and contacts")


def main():
    """功能名：按宽度依次跑日常验收。适用条件：已有 Playwright 和 DSH 客户端。
    子功能：支持源码或解压候选与独立验收驱动。不适用条件：不用日常宿主或推理服务。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("node", type=Path)
    parser.add_argument("client", type=Path)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    args.node, args.client = args.node.resolve(strict=True), args.client.resolve(strict=True)
    if args.bundle:
        args.bundle = args.bundle.resolve(strict=True)
    if args.output:
        args.output.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=CPU_BROWSER)
        try:
            for width in (1366, 390):
                with TemporaryDirectory(prefix="日常申请 ") as folder:
                    exercise(args, browser, Path(folder).resolve(), width)
        finally:
            browser.close()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("验收需要启用断言，请关闭 -O 和 -OO")
    main()
