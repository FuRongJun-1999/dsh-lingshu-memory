"""R5 原申请原位修改、两档、真页面刷新及并发编辑。"""

import sys
from playwright.sync_api import expect
from lingshu.kernel import Rejected
from scripts.v11_client import approve, isolated, options
from scripts.v11_profile import confirmed
from scripts.v11_ui import desk


def inspect(call, proposal, chat="a"):
    """功能名：查看本聊天的一笔申请。适用条件：临时聊天。
    子功能：只读指定编号的最新版本及历史。不适用条件：不读取其他真实会话信息。
    """
    return call("memory_status", receipt=proposal["id"], include_draft=True, chat=chat)[
        "receipt"
    ]


def amend(call, proposal, **changes):
    """功能名：修改单项普通草稿。适用条件：已取得本聊天的临时回执。
    子功能：每次先查询当前版本再提交修改。不适用条件：不替持有人批准。
    """
    receipt = inspect(call, proposal)
    assert receipt["editable"], receipt
    result = call(
        "update_memory",
        operation="draft",
        target=proposal["id"],
        version=receipt["version"],
        changes=changes,
    )
    assert result["status"] == "pending" and result["id"] == proposal["id"], result
    return result


def run(opts):
    """功能名：逐项修改所有现有普通申请。适用条件：三版 DSH 的原生会话。
    子功能：普通记录、人物、计划、事项、修订、撤回、提炼、跨聊天拒绝和申请终态重放。
    不适用条件：不使用真实资料或自动审批正式库。
    """
    with isolated(opts) as (owner, call):
        assert call("memory_status")["mode"] == "ask"
        confirmed(owner)
        source = dict(part="person", name="改为任务", request_id="change-part")
        change = call("remember", **source)
        new = amend(
            call, change, part="plan", name=None, title="先核对", content="清点"
        )
        assert call("remember", **source)["part"] == "plan"
        newer = amend(call, new, part="diary", title="清点", content="已经核对")
        approve(owner, newer)
        retry = call("remember", **source)
        assert (
            retry["status"] == "saved"
            and retry["id"] == change["id"]
            and not retry.get("person_id")
            and not retry.get("part")
        )
        assert (
            not call("recall", kind="people")["items"]
            and not call("recall", kind="plans")["items"]
        )
        print(
            "PASS retries after person to plan to diary, one record and no false person_id",
            flush=True,
        )
        first = call("remember", title="修正", content="一", request_id="first")
        origin = inspect(call, first)
        assert origin["draft"]["content"] == "一" and len(origin["history"]) == 1
        assert "draft" not in call("memory_status", receipt=first["id"])["receipt"]
        assert inspect(call, first, "b") == {"status": "unknown"}
        base = dict(
            operation="draft",
            target=first["id"],
            version=origin["version"],
            changes={"content": "二"},
            request_id="second",
        )
        assert call("update_memory", **base, chat="b")["reason"] == "not_pending"
        assert (
            call("forget", target=first["id"], pending_only=True, chat="b")["status"]
            == "rejected"
        )
        for invalid in (
            "confirmed",
            "approved",
            "status",
            "_guard",
            "_previous",
            "target",
            "operation",
            "area",
            "conversation",
            "persona",
        ):
            bad = dict(base, changes={invalid: "冒充"}, request_id="x" + invalid)
            assert call("update_memory", **bad)["status"] == "rejected", invalid
        result = call("update_memory", **base)
        assert result["status"] == "pending" and result["number"] == 2, result
        assert result == call("update_memory", **base)
        assert (
            call("update_memory", **dict(base, request_id="different"))["reason"]
            == "stale_snapshot"
        )
        back = amend(call, first, content="一")
        assert back["version"] != origin["version"]
        try:
            owner.decide(first["id"], origin["version"], True)
            raise AssertionError("old version accepted")
        except Rejected as exc:
            assert str(exc) == "stale_snapshot"
        assert len(owner.dashboard()["pending"]) == 1
        assert len(owner.dashboard()["records"]) == 1
        owner.switch("full", 0)
        amend(call, first, part="library", matter="会议", title="地点", content="南楼")
        assert len(owner.dashboard()["pending"]) == 1
        assert not call("recall", query="南楼")["items"]
        saved = call("remember", title="有依据", content="已经完成")
        assert saved["status"] == "saved"
        growth = call(
            "reflect",
            kind="persona",
            content="我是一名校对。",
            basis=[saved["id"]],
            reason="便于核对",
            impact="新称呼",
        )
        assert growth["status"] == "pending" and growth["requires_human"]
        assert (
            call(
                "update_memory",
                **dict(base, target=growth["id"], request_id="bad-growth"),
            )["reason"]
            == "not_pending"
        )
        # B08 只向原提交聊天开放流程回执。即使要求草稿，也不能读取建议正文、依据或修改入口。
        state = inspect(call, growth)
        assert set(state) == {
            "status", "id", "action", "kind", "can_cancel", "requires_human", "hint"
        }, state
        assert state["status"] == "pending" and state["id"] == growth["id"]
        assert state["action"] == "reflect" and state["kind"] == "persona"
        assert state["requires_human"] is True and state["can_cancel"] is False
        assert "我是一名校对" not in str(state) and saved["id"] not in str(state)
        assert inspect(call, growth, chat="b") == {"status": "unknown"}
        owner.switch("ask", 1)
        info = inspect(call, first)
        assert [v["data"]["content"] for v in info["history"]] == [
            "一",
            "二",
            "一",
            "南楼",
        ]
        assert owner.dashboard()["pending"][0]["history"] == info["history"]
        outcome = approve(owner, first)
        assert (
            outcome["status"] == "saved"
            and call("recall", query="南楼")["items"][0]["part"] == "library"
        )
        assert "draft" not in inspect(call, first)
        assert not any("data" in h for h in inspect(call, first)["history"])
        print(
            "PASS both modes, ask default, pending after full, person growth separate, no peer access, edit-revert, idempotent retry",
            flush=True,
        )

        def check_change(request, fields):
            """功能名：核对修改与确认。适用条件：当前真实 DSH 工具提交的合成申请。
            子功能：逐字段核对页面和回执，确认前后历史保留。不适用条件：不批准其他事项。
            """
            assert request["status"] == "pending", request
            revised = amend(call, request, **fields)
            details = inspect(call, revised)
            assert owner.pending()["count"] == 1 and all(
                details["draft"][k] == v for k, v in fields.items()
            )
            result = approve(owner, revised)
            assert (
                len(owner.local("draft_history", dict(id=request["id"]))["history"])
                == 2
            )
            assert (
                call(
                    "update_memory",
                    target=request["id"],
                    operation="draft",
                    changes=fields,
                    version=revised["version"],
                )["reason"]
                == "not_pending"
            )
            return result

        for part in ("diary", "library", "contacts", "self"):
            check_change(
                call("remember", part=part, title="题目", content="需要修改"),
                dict(content="已改" + part),
            )
        person = check_change(
            call("remember", part="person", name="同名"),
            dict(name="甲方", caption="负责核对", aliases=["甲"]),
        )
        assert (
            call("recall", kind="people", target=person["person_id"])["items"][0][
                "name"
            ]
            == "甲方"
        )
        matter = check_change(
            call("remember", part="matter", name="初始"), dict(name="校对")
        )
        check_change(
            call(
                "update_memory",
                operation="rename",
                target=matter["matter_id"],
                name="新版",
            ),
            dict(name="档案校对"),
        )
        check_change(
            call(
                "reflect",
                basis=[saved["id"]],
                title="校对方法",
                content="核对底本",
                condition="旧稿",
            ),
            dict(condition="初稿"),
        )
        corrected = check_change(
            call("update_memory", target=first["id"], title="地点", content="西楼"),
            dict(content="北楼"),
        )
        assert any(
            "北楼" == r["content"] for r in call("recall", query="北楼")["items"]
        )
        check_change(
            call("forget", target=corrected["id"]), dict(reason="临时通知已经结束")
        )
        assert not call("recall", query="北楼")["items"]
        print(
            "PASS 10 forms: diary, library, contacts, self, person, matter, rename, reflect, update and withdrawal",
            flush=True,
        )
        plan = call("remember", part="plan", title="交付", content="准备")
        for n in range(6):
            progress = amend(call, plan, content=f"完成第{n + 1}步")
            assert progress["number"] == n + 2 and owner.pending()["count"] == 1
        hist = inspect(call, plan)
        assert len(hist["history"]) == 7
        _, names, revision = owner.settings()
        owner.configure(True, names, revision)
        assert call("memory_status")["paused"]
        for action, params in [
            (
                "update_memory",
                dict(
                    operation="draft",
                    target=plan["id"],
                    changes={"content": "覆盖"},
                    version=hist["version"],
                ),
            ),
            ("remember", dict(title="停", content="不写")),
            ("forget", dict(target=plan["id"], pending_only=True)),
            ("identity", {}),
            ("recall", dict(query="交付")),
            (
                "reflect",
                dict(title="停", content="不写", basis=[saved["id"]], condition="不写"),
            ),
        ]:
            assert call(action, **params)["reason"] == "paused", action
        owner.configure(False, names, revision + 1)
        assert hist == inspect(call, plan)
        approve(owner, plan)
        assert len(call("recall", kind="plans")["items"]) == 1
        for state in ("cancelled", "rejected"):
            bad = call("remember", part="plan", title="临时", content="改")
            amended = amend(call, bad, content="不要保存")
            if state == "cancelled":
                for _ in range(2):
                    assert (
                        call("forget", target=bad["id"], pending_only=True)["status"]
                        == "cancelled"
                    )
            else:
                owner.decide(bad["id"], amended["version"], False)
            info = inspect(call, bad)
            assert (
                info["status"] == state and not info["editable"] and "draft" not in info
            )
            assert (
                call(
                    "update_memory",
                    operation="draft",
                    target=bad["id"],
                    version=info["version"],
                    changes={"content": "错误"},
                )["reason"]
                == "not_pending"
            )
        assert not owner.dashboard()["pending"]
        assert not call("recall", query="不要保存")["items"]
        print(
            "PASS one card, 6 updates, pause and restore, 7 versions, cancellation, rejection, no changes to final states",
            flush=True,
        )


def browser(opts, width):
    """功能名：核对普通用户的待批页。适用条件：隔离 DSH、独立持有人浏览器。
    子功能：真实按钮切换、两项编辑、输入光标、远端修订及取消、合成进展、批准与拒绝。
    不适用条件：不按刷新键，不访问非合成资料。
    """
    with desk(opts, width) as ui:
        call, owner, pg = ui.call, ui.owner, ui.page
        expect(pg.locator("[data-v4=ask]")).to_be_disabled()
        assert pg.locator(".pr-switch button").count() == 2
        a = call("remember", title="原订地点", content="寻找位置")
        pg.locator("[data-v4=full]").click()
        expect(pg.locator("[data-v4=full]")).to_be_disabled()
        assert call("memory_status")["mode"] == "full" and owner.pending()["count"] == 1
        pg.locator("[data-v4=ask]").click()
        expect(pg.locator("[data-v4=ask]")).to_be_disabled()
        ui.visit("inbox")
        cards = pg.locator(".pr-card")
        expect(cards).to_have_count(1)
        b = call("remember", title="不用改动", content="另一份")
        expect(cards).to_have_count(2)
        for i in (1, 0):
            row = cards.nth(i)
            row.get_by_text("修改后批准", exact=True).click()
            row.get_by_role("checkbox").check()
            row.get_by_label("修改正文").fill("保留我正在输入" + str(i))
        focus = cards.first.get_by_label("修改正文")
        focus.press("ArrowLeft")
        pos = focus.evaluate("f=>f.selectionStart")
        old = owner.dashboard()["pending"][0]
        amend(call, a, title="会议新地点", content="移到了礼堂")
        expect(cards.first.locator("[data-draft-conflict]")).to_contain_text(
            "移到了礼堂"
        )
        expect(focus).to_have_value("保留我正在输入0")
        expect(focus).to_be_focused()
        assert pos == focus.evaluate("f=>f.selectionStart")
        expect(cards.last.get_by_label("修改正文")).to_have_value("保留我正在输入1")
        expect(cards.first.locator("[data-v4=accept]")).to_be_disabled()
        assert owner.batch([old], True)[0]["reason"] == "stale_snapshot"
        pg.locator("[data-v4=many]").click()
        assert owner.pending()["count"] == 2 and not owner.dashboard()["records"]
        cards.first.locator("[data-use-latest]").click()
        expect(cards.first.locator("h3")).to_have_text("会议新地点")
        expect(cards.first.get_by_label("修改正文")).to_have_value("保留我正在输入0")
        expect(cards.first.get_by_role("checkbox")).not_to_be_checked()
        expect(cards.last.get_by_role("checkbox")).to_be_checked()
        cards.first.locator("[data-draft-history] summary").click()
        expect(cards.first.locator("[data-draft-history]")).to_contain_text("原订地点")
        expect(cards.first.locator("[data-draft-history]")).to_contain_text(
            "移到了礼堂"
        )
        ui.check("draft-changed")
        cards.first.locator("[data-v4=edit]").click()
        expect(cards).to_have_count(1)
        actual = owner.store.read().commits[-1].changes[0].note
        assert actual.title == "会议新地点" and actual.body == "保留我正在输入0"
        assert (
            call("forget", target=b["id"], pending_only=True)["status"] == "cancelled"
        )
        expect(cards).to_have_count(0)
        expect(pg.locator("[data-queue-notice]")).to_be_visible()
        pg.locator("[data-ack-change]").click()
        task = call("remember", part="plan", title="同一项任务", content="0")
        expect(cards).to_have_count(1)
        for i in range(6):
            amend(call, task, content="第" + str(i + 1) + "次进展")
        expect(cards.locator("[data-draft-history] summary")).to_contain_text(
            "7 版申请"
        )
        expect(cards).to_have_count(1)
        expect(cards).to_contain_text("第6次进展")
        ui.check("seven-editions")
        cards.locator("[data-v4=deny]").click()
        expect(cards).to_have_count(0)
        assert inspect(call, task)["status"] == "rejected"
        ui.visit("identities")
        expect(pg.locator("[data-v4=correct]")).to_have_count(0)
        expect(pg.locator("[data-v4=pick]")).to_have_count(0)
        expect(pg.locator("[data-v4=revoke]")).to_have_count(1)
        ui.check("identity")
        print(
            "PASS",
            width,
            "switch, live edits, retained input and cursor, stale approval blocked, cancel, seven versions, no identity rebind",
            flush=True,
        )


if __name__ == "__main__":
    opts = options([v for v in sys.argv[1:] if v != "web"])
    if "web" in sys.argv:
        for width in (1366, 390):
            browser(opts, width)
    else:
        run(opts)
