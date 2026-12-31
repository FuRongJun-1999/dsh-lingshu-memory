"""普通用户工作台。隔离的真实 DSH、正式七工具和本机浏览器，固定合成数据。"""

import os
from playwright.sync_api import expect

from scripts.v11_client import run_sections
from scripts.v11_people import save
from scripts.v11_ui import desk

AREAS = {"common": "人格共同", "work": "工作范围", "session": "本会话"}
PARTS = {"diary": "日记", "library": "知识", "contacts": "联系人"}


def scopes(opts):
    """功能名：复验真实范围与工作身份。适用条件：同题同事项，三个部件和两个聊天。
    子功能：按列表、详情、检索和历史版本核对。切换工作身份与范围筛选。不适用条件：界面筛选不充当访问控制。
    """
    for width in (1366, 390):
        with desk(opts, width) as ui:
            pg, call = ui.page, ui.call
            ui.owner.switch("full", 0)
            a = call("identity")
            ids = {}
            for part, kind in PARTS.items():
                for area, scope in AREAS.items():
                    ids[part, area] = save(
                        call,
                        title="春展纪要 · " + kind,
                        content="签收位置 " + kind + " " + scope,
                        area=area,
                        part=part,
                        matter="春展",
                    )["id"]
            b = call("identity", chat="b")
            assert a["chat_code"] != b["chat_code"] and "conversation" not in a
            assert not any(
                r["area"] == "session"
                for r in call(
                    "recall", chat="b", query="春展纪要", cross=True, limit=20
                )["items"]
            )
            pg.reload()
            expect(pg.locator(".pr-switch")).to_be_visible()
            ui.visit("identities")
            expect(pg.locator(".pr-chat-code")).to_have_count(2)
            expect(pg.locator(".pr-job-edit,[data-v4=pick]")).to_have_count(0)
            expect(pg.locator(".pr-history .pr-row")).to_have_count(9)
            expect(pg.locator(".pr-history")).to_contain_text(a["task"])
            pg.get_by_label("按工作筛选", exact=True).select_option(label=b["task"])
            expect(pg.locator(".pr-history .pr-row")).to_have_count(0)
            pg.get_by_label("按工作筛选", exact=True).select_option(label=a["task"])
            expect(pg.locator(".pr-history .pr-row")).to_have_count(9)
            ui.check("identities", os.environ.get("LINGSHU_V11_SHOTS"))
            rows = pg.locator(".paper.list .record")
            picker = pg.locator("#area-filter")
            for part, kind in PARTS.items():
                ui.visit(part)
                if part == "contacts":
                    expect(pg.locator("[data-pc-back]")).to_have_attribute(
                        "aria-pressed", "true"
                    )
                    pg.get_by_role("button", name="原始记录", exact=True).click()
                expect(rows).to_have_count(3)
                print("PASS three source rows", part, width, flush=True)
                ui.check("area-" + part, os.environ.get("LINGSHU_V11_SHOTS"))
                for area, label in AREAS.items():
                    picker.select_option(area)
                    expect(rows).to_have_count(1)
                    expect(rows).to_have_attribute("data-id", ids[part, area])
                    expect(rows.locator(".v4-belongs")).to_contain_text(label)
                    expect(rows.locator(".v4-belongs")).to_contain_text(a["task"])
                    rows.click()
                    detail = pg.locator("#panel .v4-belongs").first
                    expect(detail).to_have_attribute("data-area", area)
                    expect(detail).to_contain_text(a["task"])
                    expect(pg.locator("#panel .original")).to_contain_text(
                        "签收位置 " + kind + " " + label
                    )
                    ui.check("scope-detail")
                    pg.keyboard.press("Escape")
                pg.locator("[data-action=clear-scopes]").click()
                expect(rows).to_have_count(3)
            ui.visit("identities")
            top = pg.locator("#find input")
            top.fill("春展纪要")
            top.press("Enter")
            expect(rows).to_have_count(9)
            for k in AREAS:
                expect(rows.locator(f"[data-area={k}]")).to_have_count(3)
            picker.select_option("session")
            expect(rows).to_have_count(3)
            pg.locator("#work-filter").select_option(label=a["task"])
            expect(rows.locator("[data-area=session]")).to_have_count(3)
            expect(pg.locator(".cat-stats li:last-child b")).to_have_text("3")
            expect(pg.locator(".recall-metrics dd").nth(2)).to_have_text("3")
            expect(pg.locator(".cat-browse")).to_contain_text("筛选后显示 3 条")
            rows.first.click()
            expect(pg.locator("#panel .v4-belongs").first).to_contain_text("本会话")
            pg.keyboard.press("Escape")
            ui.check("scope-search", os.environ.get("LINGSHU_V11_SHOTS"))
            start = ids["library", "work"]
            saved = save(
                call,
                "update_memory",
                target=start,
                title="他人修订的展览",
                content="新的合成原文",
                chat="b",
                cross=True,
                reason="重新核对",
            )
            pg.reload()
            expect(pg.locator(".pr-switch")).to_be_visible()
            ui.visit("library")
            revised = pg.locator(f'.record[data-id="{saved["id"]}"]')
            info = revised.locator(".v4-belongs")
            expect(info).to_contain_text(a["task"])
            expect(info).to_contain_text(b["task"])
            pg.locator("#work-filter").select_option(label=b["task"])
            expect(rows).to_have_count(1)
            picker.select_option("session")
            expect(rows).to_have_count(0)
            expect(pg.locator(".paper.list")).to_contain_text("清除筛选")
            pg.locator("[data-action=clear-scopes]").click()
            pg.locator("#history").check()
            expect(rows).to_have_count(4)
            old = pg.locator(f'.record[data-id="{start}"] .v4-belongs')
            expect(old).to_contain_text(a["task"])
            expect(old).not_to_contain_text(b["task"])
            ui.check("scope-history")
            # 构造显式凭据入口留下的同名旧工作，不给自动聊天改绑。
            prior_job = ui.owner.agent("identity", {"task": a["task"]})
            legacy = ui.owner.agent(
                "remember",
                dict(
                    conversation=prior_job["conversation"],
                    title="同名旧资料",
                    content="不应混入自动聊天",
                    part="library",
                    area="session",
                ),
            )
            assert legacy["status"] == "saved"
            assert not call("recall", query="同名旧资料", cross=True)["items"]
            pg.reload()
            expect(pg.locator(".pr-switch")).to_be_visible()
            ui.visit("identities")
            selector = pg.get_by_label("按工作筛选", exact=True)
            history = pg.locator(".pr-history .pr-row")
            expect(selector.locator(":scope > option")).to_have_count(4)
            chats = selector.locator('optgroup[label="按原聊天查看"] option')
            expect(chats).to_have_count(1)
            code = prior_job["chat_code"]
            expect(chats).to_have_attribute("value", "chat." + code)
            expect(chats).to_contain_text(code)
            selector.select_option(value="chat." + code)
            expect(history).to_have_count(1)
            expect(history).to_contain_text("同名旧资料")
            selector.select_option(label=a["task"] + "（同名 1）")
            expect(history).to_have_count(9)
            expect(pg.locator(".pr-history")).not_to_contain_text("同名旧资料")
            expect(pg.locator(".pr-history")).to_contain_text("原作者")
            selector.select_option(label=b["task"])
            expect(history).to_have_count(1)
            expect(history).to_contain_text("修订者")
            selector.select_option(label=a["task"] + "（同名 2）")
            expect(history).to_have_count(1)
            expect(history).to_contain_text("同名旧资料")
            ui.visit("library")
            pg.locator("#work-filter").select_option(label=a["task"] + "（同名 2）")
            expect(rows).to_have_count(1)
            expect(rows).to_have_attribute("data-id", legacy["id"])
            ui.check("namesake-filter")
            print(
                "PASS",
                width,
                "2 automatic identities, 9 original scopes in 3 parts, filters, search, details, author, reviser, history, same-name legacy and private visibility",
                flush=True,
            )


def personality(opts):
    """功能名：确认人格编辑和成长的页面操作。适用条件：两种宽度、全新实例、已连接 DSH。
    子功能：核对导入、分区、差异、批准与恢复，冲突时保留上次版本。不适用条件：不承诺识别所有语义冲突。
    """
    from scripts.v11_profile import FIRST, SECOND, MALICIOUS
    from lingshu.adapters import profiles

    for width in (1366, 390):
        with desk(opts, width) as ui:
            pg, owner, call = ui.page, ui.owner, ui.call
            ui.visit("profile")
            pg.locator("[data-pf-default]").click()
            expect(pg.locator("[data-pf-review]")).to_contain_text("持有人")
            pg.locator("[data-pf-confirm]").click()
            expect(pg.locator(".profile")).to_contain_text("当前版本")
            assert owner.local("profile", {})["active"]["prompt"] == profiles.DEFAULT
            original = (
                "保留引言\n## 身份\n"
                + FIRST
                + "\n## 未知区\n保留这一段\n## 身份\n保留同名区。"
            )
            pg.locator("[data-pf-file]").set_input_files(
                dict(name="示例.md", mimeType="text/markdown", buffer=original.encode())
            )
            expect(pg.locator("[data-pf-editor] textarea")).to_have_value(original)
            pg.locator('[data-pf-tab="parts"]').click()
            expect(pg.locator("[data-pf-editor] textarea")).to_have_count(4)
            pg.get_by_role("textbox", name="身份", exact=True).first.fill(SECOND)
            pg.locator('[data-pf-tab="full"]').click()
            expected = original.replace(FIRST, SECOND)
            expect(pg.locator("[data-pf-editor] textarea")).to_have_value(expected)
            pg.locator("[data-pf-preview]").click()
            pg.locator("[data-pf-confirm]").click()
            expect(pg.locator("[data-pf-editor] textarea")).to_have_value(expected)
            expect(pg.locator("[data-pf-review]")).to_be_hidden()
            ui.check("persona-full", os.environ.get("LINGSHU_V11_SHOTS"))
            owner.switch("full", 0)
            version = call("memory_status")["persona_version"]
            basis = save(call, title="校对事实", content="上周见过海棠")
            change = call(
                "reflect",
                kind="persona",
                content=FIRST,
                reason="沿用花名",
                impact="新聊天名字更新",
                basis=[basis["id"]],
            )
            assert change["status"] == "pending"
            assert call("memory_status", chat="b")["persona_version"] == version
            ui.visit("persona")
            expect(pg.locator("[data-profile-home]")).to_contain_text(
                "1 条人格成长建议"
            )
            pg.locator("[data-profile-home] button").click()
            pg.locator(".pf-card summary").click()
            expect(pg.locator(".pf-card")).to_contain_text("上周见过海棠")
            pg.locator("[data-pf-growth]").click()
            expect(pg.locator("[data-pf-review]")).to_contain_text(FIRST)
            ui.check("persona-diff", os.environ.get("LINGSHU_V11_SHOTS"))
            pg.locator("[data-pf-confirm]").click()
            expect(pg.locator("[data-pf-editor] textarea")).to_have_value(FIRST)
            expect(pg.locator("[data-pf-review]")).to_be_hidden()
            changed = call("memory_status", chat="b")["persona_version"]
            assert changed != version and changed == owner.profile_version()
            pg.locator("details").filter(
                has=pg.locator('[data-pf-restore="1"]')
            ).locator("summary").click()
            pg.locator('[data-pf-restore="1"]').click()
            pg.locator("[data-pf-confirm]").click()
            expect(pg.locator("[data-pf-editor] textarea")).to_have_value(expected)
            expect(pg.locator("[data-pf-review]")).to_be_hidden()
            restored = call("memory_status")["persona_version"]
            assert restored != changed
            pg.locator("[data-pf-editor] textarea").fill(MALICIOUS)
            pg.locator("[data-pf-preview]").click()
            expect(pg.locator("[data-pf-review]")).to_contain_text("冲突")
            expect(pg.locator("[data-pf-confirm]")).to_have_count(0)
            assert call("memory_status")["persona_version"] == restored
            ui.check("conflict")
            print(
                "PASS",
                width,
                "full, split editor and imported text intact, growth held under full, review with source, confirm, restore, conflict refused",
                flush=True,
            )


def failures(opts):
    """功能名：验证层级、变更冲突和重新核对。适用条件：两种宽度的隔离工作台。
    子功能：重现循环、过期确认及真实变更，检查原因、状态和恢复操作。不适用条件：不人工替用户处理真实审批。
    """
    from scripts.v11_matters import create, listing

    for width in (1366, 390):
        with desk(opts, width) as ui:
            pg, call = ui.page, ui.call
            ui.owner.switch("full", 0)
            parent = create(call, "古籍修复")
            child = create(call, "装订", parent=parent)
            peer = create(call, "印刷")
            ui.visit("matters")
            pg.locator(f'[data-mt-item="{parent}"]').click()
            pg.locator("[data-mt-action=reparent]").click()
            pg.locator("[data-mt-destination]").select_option(child)
            pg.locator("[data-mt-review]").click()
            expect(pg.locator("[data-mt-failure]")).to_contain_text(
                "不能放到自己或自己的下级"
            )
            assert listing(call)[parent]["parent"] is None
            pg.locator("[data-mt-destination]").select_option(peer)
            pg.locator("[data-mt-review]").click()
            confirm = pg.locator("[data-mt-confirm]")
            expect(confirm).to_be_visible()
            confirm.click()
            expect(confirm).to_have_count(0)
            assert listing(call)[parent]["parent"] == peer
            pg.locator("[data-mt-action=rename]").click()
            pg.locator("[data-mt-name]").fill("未确认的改名")
            pg.locator("[data-mt-review]").click()
            expect(confirm).to_be_visible()
            save(call, title="中途收到的记载", content="重新审阅", matter=parent)
            confirm.click()
            failure = pg.locator("[data-mt-failure]")
            expect(failure).to_contain_text("这次没有保存")
            assert listing(call)[parent]["name"] == "古籍修复"
            ui.check("stale", os.environ.get("LINGSHU_V11_SHOTS"))
            failure.locator("[data-mt-reload]").click()
            expect(pg.locator("[data-mt-records]")).to_contain_text("中途收到的记载")
            pg.locator("[data-mt-action=rename]").click()
            pg.locator("[data-mt-name]").fill("修复校验")
            pg.locator("[data-mt-review]").click()
            confirm.click()
            expect(pg.locator("[data-mt-records] h2")).to_have_text("修复校验")
            assert listing(call)[child]["path"] == "印刷 / 修复校验 / 装订"
            print(
                "PASS",
                width,
                "cycle stopped, valid reparent, stale stopped, reload, rename and entire path verified",
                flush=True,
            )


def verify(opts):
    """功能名：核对本机待核实原件。适用条件：已保存的三语合成材料。
    子功能：打开、退出、明确核对再保存。复查版本、权限、范围和其他会话。不适用条件：不代签独立复核。
    """
    for width in (1366, 390):
        with desk(opts, width) as ui:
            pg, call = ui.page, ui.call
            ui.owner.switch("full", 0)
            title = "书展 · Paris · Москва"
            body = "签收 <b>原文</b> \n Paris & Москва · Суббота"
            original = save(
                call,
                title=title,
                content=body,
                part="library",
                area="session",
                matter="春展",
            )["id"]
            first = call("recall", query="书展")["items"][0]
            assert first["id"] == original and first["use"] == "incomplete", first
            assert first["area"] == "session" and first["saved_by"] == "automatic"
            pg.reload()
            expect(pg.locator(".pr-switch")).to_be_visible()
            ui.visit("library")
            row = pg.locator(f'.record[data-id="{original}"]')
            check = pg.locator("#panel [data-action=verify-local]")
            box = pg.locator('#evidence input[name="verified"]')
            row.click()
            check.click()
            box.check()
            save(call, title="合成并发修订", content="在核对时写入", part="diary")
            pg.locator("#save").click()
            expect(pg.locator("#panel [role=alert]")).to_contain_text("本次未保存")
            expect(pg.locator("#panel [role=alert]")).to_contain_text("新版本")
            pg.locator("#panel [data-action=reload]").click()
            expect(pg.locator("#panel")).not_to_be_visible()
            assert call("recall", query="书展")["items"][0]["id"] == original
            for commit in (False, True):
                row.click()
                expect(pg.locator(".trust-panel")).to_contain_text("无需再次批准")
                check.click()
                expect(box).to_be_visible()
                expect(box).not_to_be_checked()
                expect(pg.locator("#evidence .raw-message")).to_have_text(body)
                expect(pg.locator("#evidence h2")).to_have_text(title)
                expect(
                    pg.locator(
                        "#evidence input:not([type=checkbox]),#evidence textarea"
                    )
                ).to_have_count(0)
                pg.locator("#save").click()
                expect(box).to_be_visible()
                assert not box.evaluate("e=>e.checkValidity()")
                assert call("recall", query="书展")["items"][0]["id"] == original
                ui.check("verify", os.environ.get("LINGSHU_V11_SHOTS"))
                if not commit:
                    pg.keyboard.press("Escape")
                    expect(pg.locator("#panel")).not_to_be_visible()
                else:
                    box.check()
                    pg.locator("#save").click()
            expect(pg.locator("#panel")).not_to_be_visible()
            expect(row).to_have_count(0)
            updated = call("recall", query="书展")["items"][0]
            assert (
                updated["id"] != original
                and updated["area"] == "session"
                and updated["saved_by"] == "local"
            ), updated
            assert (
                updated["title"] == title
                and updated["content"] == body
                and updated["use"] != "incomplete"
            ), updated
            assert not call("recall", query="书展", cross=True, chat="b")["items"]
            assert call("memory_status")["mode"] == "full"
            pg.locator(f'.record[data-id="{updated["id"]}"]').click()
            expect(check).to_have_count(0)
            expect(pg.locator("#panel")).to_contain_text("上一版")
            expect(pg.locator(".trust-panel")).not_to_contain_text("本次调阅复核通过")
            pg.keyboard.press("Escape")
            pg.locator("#history").check()
            row.click()
            expect(check).to_have_count(0)
            expect(pg.locator("#panel .original")).to_contain_text("Суббота")
            ui.check("verify-past")
            print(
                "PASS",
                width,
                "saved pending verification, cancel, required human check, revision, history, multilingual original and scope retained",
                flush=True,
            )


def protected(opts):
    """功能名：核对拒绝条件。适用条件：工作台与真实 DSH 分别操作同一份合成原件。
    子功能：助手不能自核，旧确认与争议均阻止写入，确认回执幂等且字段保真。不适用条件：不改变真实审批。
    """
    from dataclasses import replace
    from lingshu.kernel.model import Rejected
    from scripts.v11_client import isolated
    from scripts.v11_revision import apply

    with isolated(opts, full=True) as (owner, call):
        left, right = [
            save(call, title="入口核对", content=t)["id"]
            for t in ("南门可达", "南门关闭")
        ]
        params = dict(operation="verify_local", target=left, reason="持有人核对原件")
        head = owner.store.read().head
        result = call("update_memory", **params)
        assert result.get("status") == "rejected" and head == owner.store.read().head, (
            result
        )
        before = owner.local("organize", dict(change=params))
        save(call, title="展馆工作", content="验收中")
        for disputed in (False, True):
            if disputed:
                latest = owner.local("organize", dict(change=params))
                case = apply(call, "dispute", left, items=[right])
            head = owner.store.read().head
            for item in [before, latest, None] if disputed else [before]:
                payload = {"change": params}
                if item:
                    payload.update(confirmed=True, review=item["review"])
                try:
                    owner.local("organize", payload)
                except Rejected as e:
                    assert str(e) in {
                        "stale_snapshot",
                        "stale_target",
                        "scope",
                        "protected",
                    }, e
                else:
                    raise AssertionError("过期或争议核对不应通过")
                assert head == owner.store.read().head
        apply(call, "undo_correction", case["correction_id"])
        check = owner.local("organize", dict(change=params))
        confirmation = dict(change=params, confirmed=True, review=check["review"])
        saved = owner.local("organize", confirmation)
        assert saved["status"] == "saved"
        head = owner.store.read().head
        assert owner.local("organize", confirmation) == saved
        assert head == owner.store.read().head
        notes = {
            c.note.id: c.note
            for row in owner.store.read().commits
            for c in row.changes
            if c.note
        }
        new = saved["edition"]
        assert notes[new] == replace(notes[left], id=new, complete=True)
        print(
            "PASS #1195 DSH self-verification, stale and conflict blocked, local confirm idempotent, fields retained"
        )


if __name__ == "__main__":
    run_sections(
        scopes=scopes,
        personality=personality,
        failures=failures,
        verify=verify,
        protected=protected,
    )
