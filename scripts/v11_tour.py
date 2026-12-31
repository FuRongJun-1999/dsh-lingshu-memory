"""在空白工作台和 DSH 中复演四步指南、原聊天修改、换窗续接和核实原件。"""

import os

from playwright.sync_api import expect

from lingshu.adapters import profiles
from scripts.v11_client import options
from scripts.v11_drafts import amend, inspect
from scripts.v11_tasks import card
from scripts.v11_ui import desk


def walkthrough(opts, width):
    """功能名：按指南核对点击和实际结果。适用条件：全新隔离 DSH、虚构读书会和本机测试页面。
    子功能：用七工具处理器提交、原聊天修订、页面审批、跨聊天查回和继续待办，核对两档及私有范围。
    不适用条件：不连接日常助理、上传文字、改真实权限或测量模型回答。
    """
    output = os.environ.get("LINGSHU_V11_SHOTS")
    with desk(opts, width=width) as ui:
        pg, call = ui.page, ui.call
        if output:
            ui.check("tour-home", output)
        assert call("memory_status")["mode"] == "ask"
        first = call("identity", scene="规划读书会活动")
        assert first["work_role"]["role"] == "规划者"
        assert "conversation" not in first
        ui.visit("profile")
        pg.locator("[data-pf-default]").click()
        expect(pg.locator("[data-pf-review]")).to_contain_text("持有人")
        if output:
            pg.evaluate("window.scrollTo(0, 0)")
        ui.check("tour-persona", output)
        pg.locator("[data-pf-confirm]").click()
        expect(pg.locator(".profile")).to_contain_text("当前版本")
        assert ui.owner.local("profile", {})["active"]["prompt"] == profiles.DEFAULT

        ui.visit("inbox")
        pending = pg.locator(".pr-card")
        expect(pending).to_have_count(0)
        meeting = call(
            "remember",
            title="雨天约定",
            content="下雨时在二楼等。",
            part="diary",
            area="work",
            matter="读书会",
        )
        assert meeting["status"] == "pending"
        expect(pending).to_contain_text("下雨时在二楼等。")
        amend(call, meeting, content="下雨时在一楼大厅等。")
        expect(pending).to_contain_text("下雨时在一楼大厅等。")
        expect(pending).to_have_count(1)
        expect(pending.locator("[data-draft-history] summary")).to_have_text("查看 2 版申请")
        expect(pending.locator("[data-v4=accept]")).to_have_text("批准保存到工作")
        pending.locator("[data-draft-history] summary").click()
        expect(pending).to_contain_text("下雨时在二楼等。")
        if output:
            # 上一步确认人格的浮层自然退出后再拍图，不能覆盖正在核对的申请。
            pg.locator("#notice.show").wait_for(state="detached", timeout=6500)
        ui.check("tour-draft", output)
        peer = call("identity", chat="b", scene="审阅读书会约定")
        assert peer["work_role"]["role"] == "审阅者"
        assert peer["chat_code"] != first["chat_code"]
        assert inspect(call, meeting, "b")["status"] == "unknown"
        assert not call("recall", query="雨天约定", chat="b", cross=True)["items"]
        pending.locator("[data-v4=accept]").click()
        expect(pending).to_have_count(0)
        saved = call("recall", query="雨天约定", chat="b", cross=True)["items"]
        assert len(saved) == 1 and saved[0]["content"] == "下雨时在一楼大厅等。"
        assert call("identity", chat="b")["chat_code"] == peer["chat_code"]

        example = dict(
            part="plan",
            title="检查目录",
            plan={"next": "对照页码"},
            request_id="sample-plan-01",
        )
        todo = call("remember", **example)
        assert todo["status"] == "pending"
        assert call("remember", **example)["id"] == todo["id"]
        receipt = call(
            "memory_status", request_id="sample-plan-01", include_draft=True
        )["receipt"]
        assert receipt["status"] == "pending" and receipt["editable"]
        expect(pending).to_have_count(1)
        expect(pending).to_contain_text("检查目录")
        pending.locator("[data-v4=accept]").click()
        expect(pending).to_have_count(0)
        target = todo["id"]
        assert card(call, target)["next"] == "对照页码"
        progress = call(
            "update_memory",
            target=target,
            operation="progress",
            plan={"state": "blocked", "blocker": "等待样稿", "next": "明天询问"},
        )
        assert progress["status"] == "pending"
        expect(pending).to_contain_text("等待样稿")
        pending.locator("[data-v4=accept]").click()
        expect(pending).to_have_count(0)
        assert card(call, target, chat="b", cross=True)["next"] == "明天询问"
        assert call("identity")["chat_code"] == first["chat_code"]
        ui.visit("tasks")
        pg.locator(f'[data-tk-open="{target}"]').click()
        expect(pg.locator("[data-tk-detail]")).to_contain_text("明天询问")
        if output:
            expect(pg.locator("#notice")).to_have_css("opacity", "0")
        ui.check("tour-task", output)
        ui.visit("identities")
        expect(pg.locator(".pr-chat-code")).to_have_count(2)
        matches = pg.locator('.pr details:has(> summary:has-text("会话与匹配依据"))')
        expect(matches).to_contain_text("会话与匹配依据 · 2")
        expect(matches).not_to_contain_text("一个窗口可能误开多个会话")
        expect(matches).to_contain_text("规划者")
        expect(matches).to_contain_text("审阅者")
        ui.check("tour-chats", output)

        ui.visit("persona")
        pg.locator("[data-v4=full]").click()
        expect(pg.locator("[data-v4=full]")).to_be_disabled()
        result = call(
            "remember",
            title="场地安排",
            content="一楼大厅设有无障碍入口。",
            part="library",
            matter="读书会",
            area="session",
        )
        assert result["status"] == "saved"
        assert not call("recall", query="场地安排", chat="b", cross=True)["items"]
        ui.visit("library")
        pg.locator(f'.record[data-id="{result["id"]}"]').click()
        pg.locator("#panel [data-action=verify-local]").click()
        box = pg.locator('#evidence input[name="verified"]')
        expect(box).not_to_be_checked()
        expect(pg.locator("#evidence .raw-message")).to_have_text(
            "一楼大厅设有无障碍入口。"
        )
        ui.check("tour-verify", output)
        box.check()
        pg.locator("#save").click()
        expect(pg.locator("#panel")).not_to_be_visible()
        item = call("recall", query="场地安排")["items"][0]
        assert (
            item["id"] != result["id"] and item["content"] == "一楼大厅设有无障碍入口。"
        )
        assert not call("recall", query="场地安排", chat="b", cross=True)["items"]
        ui.visit("persona")
        pg.locator("[data-v4=ask]").click()
        expect(pg.locator("[data-v4=ask]")).to_be_disabled()
        assert call("memory_status")["mode"] == "ask"
        _, names, rev = ui.owner.settings()
        ui.owner.configure(True, names, rev)
        expect(pg.locator("#rail .workspace small")).to_have_text("记忆已暂停")
        expect(pg.locator("#rail [data-id=connect]")).to_have_count(0)
        assert call("memory_status")["paused"]
        with pg.expect_response(
            lambda r: (
                r.url.endswith("/api")
                and r.request.method == "POST"
                and r.request.post_data_json.get("op") == "pause_status"
            ),
            timeout=8000,
        ) as paused:
            pass
        assert paused.value.json() == {"paused": True}
        ui.owner.configure(False, names, rev + 1)
        expect(pg.locator("#rail [data-id=connect]")).to_have_count(1, timeout=8000)
        assert not call("memory_status")["paused"]
        ui.check("tour-finished")
        print(
            "PASS",
            width,
            "guide, default persona, own draft, real approval, other chat, progress, verification, restored ask and external resume",
            flush=True,
        )


if __name__ == "__main__":
    args = options()
    for size in (1366, 390):
        walkthrough(args, size)
