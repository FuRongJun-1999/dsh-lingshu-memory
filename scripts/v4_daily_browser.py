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
from scripts.v4_plan_browser import plan_changes
from scripts.v4_qa import CPU_BROWSER, trial_studio
from scripts.v4_safety_dsh import connector


def pending_changes(page, call, owner, width):
    """功能名：在打开的审批页核对换行、原件变化和申请移除。适用条件：空的本机实例和隔离 DSH。
    子功能：逐字段保存、还原、取消、停用、同条申请的依据变动与批量拦截。
    不适用条件：不代为处理真实申请，不重载页面获取最新状态。
    """
    rows = page.locator(".pr-card")
    banner = page.locator("[data-queue-notice]")
    who = call("identity", task="合成校对")["conversation"]
    title, body = "一行\r\n二行", "\n第一段\r\n下一段\r末段"
    for mode in ("plain", "restore", "title", "body"):
        proposed = call("remember", conversation=who, title=title, content=body)
        assert proposed["status"] == "pending"
        expect(rows).to_have_count(1)
        if mode == "plain":
            rows.locator("[data-v4=accept]").click()
        else:
            rows.get_by_text("修改后批准", exact=True).click()
            first, second = rows.get_by_label("修改标题"), rows.get_by_label("修改正文")
            expect(first).to_have_value("一行\n二行")
            expect(second).to_have_value("\n第一段\n下一段\n末段")
            expect(rows.locator("[data-restore-draft]")).to_be_hidden()
            if mode in ("restore", "title"):
                first.fill("只改标题")
            if mode in ("restore", "body"):
                second.fill("只改正文")
            if mode == "restore":
                rows.locator("[data-restore-draft]").click()
                expect(first).to_have_value("一行\n二行")
                expect(second).to_have_value("\n第一段\n下一段\n末段")
                expect(rows.locator("[data-restore-draft]")).to_be_hidden()
            rows.locator("[data-v4=edit]").click()
        expect(rows).to_have_count(0)
        saved = owner.store.read().commits[-1].changes[0].note
        assert saved.id == proposed["id"]
        assert saved.title == ("只改标题" if mode == "title" else title)
        assert saved.body == ("只改正文" if mode == "body" else body)
        expect(banner).to_be_hidden()
    print("PASS", width, "#311 raw line breaks, direct and restored approval, only title or body changed", flush=True)

    victim = call("identity", task="临时校对")["conversation"]
    for chat, name in [(victim, "先申请"), (who, "保留"), (who, "待取消")]:
        last = call("remember", conversation=chat, title=name, content="演练")
        assert last["status"] == "pending"
    expect(rows).to_have_count(3)
    for row, value in zip((rows.first, rows.nth(1), rows.last), ("保留甲", "保留乙", "未提交的临时内容")):
        row.get_by_role("checkbox").check()
        row.get_by_text("修改后批准", exact=True).click()
        row.get_by_label("修改正文").fill(value)
    assert call("forget", conversation=who, target=last["id"], pending_only=True)["status"] == "cancelled"
    expect(rows).to_have_count(2)
    expect(banner).to_be_visible()
    expect(banner).to_contain_text("助手已取消")
    expect(banner).to_contain_text("不能继续提交")
    local = page.get_by_label("只保留本页未提交的修改")
    expect(local).to_be_visible()
    assert local.get_attribute("readonly") is not None and "未提交的临时内容" in local.input_value()
    assert "演练" not in local.input_value()
    expect(banner).not_to_contain_text("未提交的临时内容")
    banner.get_by_role("button", name="知道了").click()
    chat = next(r for r in owner.dashboard()["conversations"] if r["name"] == "临时校对")
    field = rows.first.get_by_label("修改正文")
    field.focus()
    field.press("ArrowLeft")
    owner.local("revoke", dict(sid=chat["sid"], expected=chat["job"]))
    expect(rows.first).to_contain_text("不能再批准")
    expect(rows.first.locator("[data-v4=accept]")).to_be_disabled()
    expect(rows.first.locator("[data-v4=edit]")).to_be_disabled()
    expect(rows.first.get_by_role("checkbox")).not_to_be_checked()
    expect(rows.first.locator("[data-difference]")).to_be_visible()
    expect(rows.nth(1).get_by_role("checkbox")).to_be_checked()
    expect(field).to_be_focused()
    expect(field).to_have_value("保留甲")
    assert field.evaluate("el=>el.selectionStart") == 2
    expect(rows.nth(1).get_by_label("修改正文")).to_have_value("保留乙")
    rows.first.get_by_role("checkbox").check()
    page.locator("[data-v4=many]").click()
    assert owner.pending()["count"] == 2
    rows.first.locator("[data-v4=deny]").click()
    expect(rows).to_have_count(1)
    expect(banner).to_be_hidden()
    expect(rows.get_by_label("修改正文")).to_have_value("保留乙")
    rows.locator("[data-v4=edit]").click()
    expect(rows).to_have_count(0)
    expect(banner).to_be_hidden()
    print("PASS", width, "#311 external cancel warns, inactive clears affected selection only, keeps order, edit and focus", flush=True)

    target = owner.store.read().commits[-1].changes[0].note.id
    for tool, extra in [("update_memory", {"target": target}), ("reflect", {"basis": [target], "condition": "展览"})]:
        request = call(tool, conversation=who, title="合成提案", content="请核对", **extra)
        assert request["status"] == "pending"
    expect(rows).to_have_count(2)
    expect(rows.first.locator(".pr-old")).to_contain_text("保留乙")
    expect(rows.last.locator("[data-sources]")).to_contain_text("保留乙")
    rows.first.get_by_text("修改后批准", exact=True).click()
    rows.first.get_by_label("修改正文").fill("原位保留")
    rows.first.get_by_role("checkbox").check()
    before = owner.pending("")
    owner.switch("full", 0)
    assert call("forget", conversation=who, target=target)["status"] == "saved"
    owner.switch("ask", 1)
    after = owner.pending(before["version"])
    assert before["version"] != after["version"] and len(after["pending"]) == 2
    expect(rows.locator("[data-v4=accept]:disabled")).to_have_count(2)
    expect(rows.locator(".pr-old")).to_have_count(0)
    expect(rows.locator("[data-sources] details")).to_have_count(0)
    expect(rows.first.get_by_role("checkbox")).not_to_be_checked()
    expect(rows.first.locator("[data-difference]")).to_be_visible()
    expect(rows.first.get_by_label("修改正文")).to_have_value("原位保留")
    page.locator("[data-refresh]").click()
    expect(rows.first).to_contain_text("原文或依据")
    assert owner.pending()["count"] == 2
    rows.first.get_by_role("checkbox").check()
    rows.last.get_by_role("checkbox").check()
    page.locator("[data-v4=reject]").click()
    expect(rows).to_have_count(0)
    expect(banner).to_be_hidden()
    assert owner.pending()["count"] == 0 and owner.dashboard()["mode"] == "ask"
    print("PASS", width, "#311 live original and source invalidation, unrelated edits retained, reject and ask")


def exercise(args, browser, folder, width, *, refresh_only=False, plan_only=False):
    """功能名：联动 DSH 与工作台。适用条件：每次运行新建专用目录和两端连接。
    子功能：核对计划排期、聊天标记、停用目标、取消后的刷新、编辑提示和还原、同名卡逐张与批量批准，以及从联系人页找回人物卡。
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
        if plan_only:
            with connector(args, root) as call:
                plan_changes(page, call, width, visit, capture)
            return
        if refresh_only:
            with connector(args, root) as call:
                pending_changes(page, call, owner, width)
            capture("pending-changes")
            return
        cards = page.locator(".pr-card")
        badge = page.locator("#rail [data-id=inbox] span")
        with connector(args, root) as call:
            chat = call("identity", task="修补班")
            who = chat["conversation"]
            others = [call("identity", task="修补班", resume=True) for _ in range(2)]
            visit("identities")
            matches = page.locator('.pr details:has(> summary:has-text("会话与匹配依据"))')
            matches.locator(":scope > summary").click()
            expect(matches).to_contain_text("一个窗口可能误开多个会话")
            labels = page.locator(".pr [data-row] .pr-chat-code")
            expect(labels).to_have_count(3)
            assert len(set(labels.all_text_contents())) == 3
            for item in [chat, *others]:
                status = call("memory_status", conversation=item["conversation"])
                assert status["task"] == item["task"] and status["chat_code"] == item["chat_code"]
                expect(labels.filter(has_text=status["chat_code"])).to_have_count(1)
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
            print("PASS", width, "#303 #306 #1183 same work, chat labels, private check, correct revoke confirmation")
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
            expect(cards).to_contain_text("保存原件后会自动整理联系人")
            cards.locator("[data-v4=deny]").click()
            expect(cards).to_have_count(0)
        page.get_by_role("button", name="查看联系人 · 沈青", exact=True).click()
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
        expect(page.locator("#rail [data-id=contacts] span")).to_have_text("5")
        expect(page.locator("[data-pc-list] [data-pc-person]")).to_have_count(5)
        expect(page.locator("#rail [data-id=people]")).to_have_count(0)
        page.get_by_role("button", name="打开关系网", exact=True).click()
        expect(page.locator("[data-cg-center] option[value]:not([value=''])")).to_have_count(5)
        page.get_by_role("button", name="核实关系与原始登记", exact=True).click()
        expect(selection.locator("option")).to_have_count(5)
        assert set(selection.locator("option").evaluate_all("options => options.map(o => o.value)")) == (
            ids | {latest["person_id"]})
        print("PASS", width, "#1178 five contacts match five approved cards in the network")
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
    parser.add_argument("--issue", choices=["311", "1182"], help="只复验待批刷新，或计划与日历")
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
                if not args.issue:
                    with TemporaryDirectory(prefix="日常申请 ") as folder:
                        exercise(args, browser, Path(folder).resolve(), width)
                if args.issue in (None, "311"):
                    with TemporaryDirectory(prefix="自动刷新 ") as folder:
                        exercise(args, browser, Path(folder).resolve(), width, refresh_only=True)
                if args.issue in (None, "1182"):
                    with TemporaryDirectory(prefix="计划待办 ") as folder:
                        exercise(args, browser, Path(folder).resolve(), width, plan_only=True)
        finally:
            browser.close()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("验收需要启用断言，请关闭 -O 和 -OO")
    main()
