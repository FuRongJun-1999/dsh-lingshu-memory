"""R7 演练真实 DSH 工具、既有计划日历和工作记忆。只用临时合成资料。"""

from datetime import UTC, datetime, timedelta
import os
import sys

from lingshu.plugins import planner, working
from scripts.v11_client import isolated, options, approve
from lingshu.kernel import Change, Note, Rejected
from scripts.v11_ui import desk
from playwright.sync_api import expect


def native(owner, action="planner", **args):
    """功能名：核对既有计划入口。适用条件：日历、工作树、排期和验收。
    子功能：按当前快照调用实际处理器。不适用条件：不接触日常工作台。
    """
    handler = planner if action in planner.ACTIONS else working
    return handler.run(
        owner.engine,
        action,
        args,
        expected=owner.store.read().head,
        now=datetime.now(UTC),
    )


def probe(opts):
    """功能名：复现 R7 前的差异。适用条件：同一原生任务。
    子功能：检查工作树及日历是否都收到已保存的计划。不适用条件：不修改旧知识。
    """
    with isolated(opts, full=True) as (owner, call):
        entry = call(
            "remember", part="plan", title="备课", content="备课", matter="课务"
        )
        print(
            "calendar",
            [(item["title"], item["gaps"]) for item in native(owner)["items"]],
        )
        active = native(owner, "work_tree", event="课务")
        print("tree", len(active["items"]))
        one = call("remember", part="plan", title="问进展")
        print("one line", one["status"], one.get("reason"))
        assert (
            any(r["id"] == entry["id"] for r in active["items"])
            and one["status"] == "saved"
        )


def card(call, target, **args):
    """功能名：查单条任务。适用条件：已确认真实工作会话。
    子功能：同一目标只命中一次，返回完整可读进展。不适用条件：不拿回执当查询结果。
    """
    found = call("recall", kind="plans", target=target, **args)
    assert len(found.get("items", [])) == 1, found
    return found["items"][0]


def task(call, title, **params):
    """功能名：创建一条计划。适用条件：隔离实例全权限。
    子功能：核对目标与任务编号一致。不适用条件：不绕过正式工具入口。
    """
    got = call("remember", part="plan", title=title, **params)
    assert got["status"] == "saved" and got["id"] == got["task_id"], got
    return got["id"]


def advance(call, target, plan, *, want="saved", **params):
    """功能名：提交一次进展。适用条件：已保存的目标。
    子功能：同时验成功及预期拒绝原因。不适用条件：不把待批计为已生效。
    """
    got = call(
        "update_memory", operation="progress", target=target, plan=plan, **params
    )
    assert got.get("reason", got["status"]) == want, (plan, got, want)
    return got


def sequence(opts):
    """功能名：从一句话到多层任务。适用条件：隔离 DSH、工作记忆和计划日历。
    子功能：核对分工、进度算法、状态与恢复、交叉依赖、协作、取消和旧版操作。不适用条件：不代填实测值。
    """
    with isolated(opts, full=True) as (owner, call):
        root = task(
            call,
            "展览",
            matter="书展",
            plan=dict(
                day="tomorrow",
                time="09:12",
                owner="小王",
                important=True,
                urgent=True,
                purpose="让读者了解新书",
                next="筹备",
                pin=True,
                candidates=[{"kind": "person", "name": "小何", "skill": "装帧"}],
            ),
        )
        read = card(call, root)
        assert read["progress"]["percent"] is None and read["state"] == "todo", read
        here = native(owner, "work_tree", event="书展")
        assert here["active"] == root and here["detail"]["brief"]["next"] == "筹备", (
            here
        )
        assert here["detail"]["brief"]["candidates"][0]["name"] == "小何"
        calendar = native(owner)["items"][0]
        assert calendar["id"] == root and calendar["quadrant"] == 1
        assert (
            calendar["settings"]["day"] == read["day"]
            and calendar["settings"]["time"] == "09:12"
        )
        a = task(call, "清点", plan=dict(parent=root, owner="小王", day="today"))
        b = task(call, "布置", plan=dict(parent=root, depends=[a]))
        assert card(call, b)["not_ready"] == [a]
        assert set(card(call, root)["children"]) == {a, b}
        assert card(call, root)["progress"] == dict(
            method="children", done=0, total=2, percent=0
        )
        advance(call, a, dict(depends=[b]), want="plan_cycle")
        advance(call, root, dict(parent=b), want="plan_cycle")
        advance(call, b, dict(depends=[b]), want="plan_cycle")
        advance(call, b, dict(depends=[root]), want="plan_cycle")
        print(
            "PASS matching working task + agenda, assignments, branch and prerequisite, four cycle rejections",
            flush=True,
        )
        advance(call, a, dict(state="active", estimate=35, next="看样书"))
        snapshot = card(call, a)
        assert snapshot["progress"] == dict(method="estimate", percent=35)
        advance(
            call,
            a,
            dict(done=1, total=4, unit="件", note="已做一件"),
            version=snapshot["task_version"],
        )
        advance(
            call,
            a,
            dict(done=2),
            version=snapshot["task_version"],
            want="stale_snapshot",
        )
        advance(call, a, dict(done=7), want="plan_quantity")
        assert card(call, a)["progress"]["percent"] == 25
        advance(call, a, dict(state="waiting"), want="plan_wait")
        advance(call, a, dict(state="waiting", wait="等收据"))
        assert card(call, a)["wait"] == "等收据"
        advance(call, a, dict(state="blocked"), want="plan_blocker")
        advance(call, a, dict(state="blocked", blocker="缺两张单", next="请补单"))
        assert not card(call, a)["wait"] and card(call, a)["blocker"] == "缺两张单"
        advance(call, a, dict(state="paused"))
        assert card(call, a, chat="b")["state"] == "paused"
        advance(call, a, dict(state="active"), chat="b", want="plan_target")
        advance(call, a, dict(state="active"), chat="b", cross=True, want="reason")
        advance(
            call,
            a,
            dict(state="active", done=4, next="交付"),
            chat="b",
            cross=True,
            reason="接手清点",
        )
        new = card(call, a)
        assert (
            not new["blocker"] and new["next"] == "交付" and len(new["history"]) == 7
        ), new
        assert new["history"][0]["author"] != new["history"][-1]["author"]
        assert new["history"][-1]["reason"] == "接手清点"
        print(
            "PASS quantity, estimate, wait, blocked, paused, resumed by B, stale rejected, seven snapshots one task",
            flush=True,
        )
        proof = call("remember", title="装箱单", content="已收到四份", matter="书展")
        advance(call, a, dict(state="done"), want="plan_evidence")
        advance(
            call, b, dict(state="done", evidence=[proof["id"]]), want="plan_dependency"
        )
        advance(
            call, a, dict(state="done", deliverables=[proof["id"]], tests=[proof["id"]])
        )
        assert card(call, a)["state"] == "done", card(call, a)
        assert card(call, root)["progress"]["percent"] == 50
        assert not card(call, b)["not_ready"]
        advance(
            call,
            root,
            dict(state="done", evidence=[proof["id"]]),
            want="plan_dependency",
        )
        advance(call, b, dict(state="review", note="已交付"))
        assert card(call, b)["state"] == "review"
        void = call("forget", operation="cancel", target=b, reason="另办")
        assert void.get("state") == "cancelled", void
        assert card(call, b)["state"] == "cancelled"
        advance(call, b, dict(state="todo"), want="plan_reopen")
        advance(call, b, dict(state="todo"), reason="再次安排")
        assert card(call, b)["state"] == "todo"
        call("forget", target=proof["id"])
        assert card(call, a)["state"] == "review" and not card(call, a)["deliverables"]
        assert card(call, b)["not_ready"] == [a]
        assert card(call, root)["progress"]["percent"] == 0
        here = native(owner, "work_tree", event="书展")
        native(owner, "unpin_work", event="书展", token="unpin", pin=here["pin"])
        assert (
            card(call, root)["state"] == "todo"
            and not native(owner, "work_tree", event="书展")["pin"]
        )
        print(
            "PASS delivered proof, 50% by children, no automatic completion, cancellation vs unpin, reopen and withdrawn evidence",
            flush=True,
        )


def folding(opts):
    """功能名：一张进度卡同步多个上报。适用条件：人类批准及两个原生聊天隔离。
    子功能：核对实际界面、上次所见版本、审批前后、同日记录、不同任务和跨工作身份。不适用条件：不人工操作日常实例。
    """
    with desk(opts) as ui:
        pg, call, owner = ui.page, ui.call, ui.owner
        first = call("remember", part="plan", title="计划校对")
        k = first["id"]
        assert first["status"] == "pending"
        patch = advance(call, k, dict(day="tomorrow", owner="小杨"), want="pending")
        assert patch["id"] == k
        assert not native(owner)["items"]
        ui.visit("inbox")
        expect(pg.locator(".pr-card")).to_have_count(1)
        pg.locator("[data-v4=accept]").click()
        expect(pg.locator(".pr-card")).to_have_count(0)
        assert card(call, k)["owner"] == "小杨"
        one = advance(
            call,
            k,
            dict(state="active", done=1, total=12, note="第一份"),
            want="pending",
        )
        expect(pg.locator(".pr-card")).to_have_count(1)
        prev = owner.dashboard()["pending"][0]
        for i in range(2, 13):
            req = advance(
                call,
                k,
                dict(done=i, note=f"已校对第{i}份"),
                request_id="note." + str(i),
                want="pending",
            )
            assert req["id"] == one["id"]
        expect(pg.locator("[data-task-steps] summary")).to_contain_text("11 条")
        expect(pg.locator(".pr-card")).to_have_count(1)
        pg.locator("[data-task-steps] summary").click()
        expect(pg.locator("[data-task-steps]")).to_contain_text("第一份")
        ui.check("folded")
        try:
            owner.decide(one["id"], prev["stamp"], True)
        except Rejected as exc:
            assert str(exc) == "stale_snapshot"
        else:
            raise AssertionError("stale approval")
        assert not card(call, k)["progress"]["percent"]
        pg.locator("[data-v4=accept]").click()
        expect(pg.locator(".pr-card")).to_have_count(0)
        latest = card(call, k)
        assert latest["progress"]["percent"] == 100 and latest["state"] == "active", (
            latest
        )
        assert [i["done"] for i in latest["history"][-1]["steps"]] == list(range(1, 12))
        print(
            "PASS 12 reports, one live card, 11 earlier steps retained, stale approval rejected, 100% not automatic acceptance",
            flush=True,
        )
        another = call("remember", part="plan", title="另一个项目")
        approve(owner, another)
        a = advance(call, k, dict(note="A接手"), want="pending")
        b = advance(
            call,
            k,
            dict(note="B接手"),
            want="pending",
            chat="b",
            cross=True,
            reason="分工",
        )
        c = advance(call, another["id"], dict(note="其他任务"), want="pending")
        assert {r["id"] for r in owner.dashboard()["pending"]} == {
            x["id"] for x in (a, b, c)
        }
        approve(owner, a)
        assert next(r for r in owner.dashboard()["pending"] if r["id"] == b["id"])[
            "unavailable"
        ]
        assert (
            call("forget", pending_only=True, target=b["id"], chat="b")["status"]
            == "cancelled"
        )
        approve(owner, c)
        assert (
            card(call, k)["note"] == "A接手"
            and card(call, another["id"])["note"] == "其他任务"
        )
        print(
            "PASS two chats and two tasks, separate approvals, stale pending blocked, own cancellation",
            flush=True,
        )


def evidence(opts):
    """功能名：独立验收、额外条件与旧版日历。适用条件：真实排期、证据迁移、交接场景。
    子功能：准备旧目标、直接观察、方法、承诺和普通旧知识；验缺证、失败、替换、重验与原有任务。不适用条件：不从标题判断是否完成。
    """
    with isolated(opts, full=True) as (owner, call):
        now = datetime.now(UTC)
        event = "夜间清点"
        samples = [
            Note(
                "target",
                "library",
                "goal",
                "核对装箱",
                "验收装箱",
                event,
                now,
                "original",
            ),
            Note(
                "count",
                "diary",
                "event",
                "现场清点",
                "观察到十二件",
                event,
                now,
                "direct",
                origin="observed",
            ),
            Note(
                "rule",
                "library",
                "method",
                "清点规则",
                "二人核对件数",
                event,
                now,
                "manual",
            ),
            Note(
                "promised",
                "contacts",
                "promise",
                "交给读者",
                "待履约",
                event,
                now,
                "reader",
                role="duty",
                due=now + timedelta(days=10),
            ),
            Note(
                "old",
                "library",
                "claim",
                "明日待办",
                "旧知识不能变成任务",
                event,
                now,
                "old",
            ),
        ]
        owner.engine.submit(
            tuple(Change("add", note=n) for n in samples),
            expected=owner.store.read().head,
            token="before",
            known=now,
        )
        check = dict(fact="count", rule="rule", value=12, unit="件")
        settings = dict(day="2031-04-12", owner="甲", check=check)
        version = native(
            owner,
            "save_plan",
            target="target",
            token="schedule",
            previous=None,
            settings=settings,
        )["ids"][0]
        first = card(call, "target")
        assert (
            first["schedule_version"] == version
            and first["check"] == check
            and first["owner"] == "甲"
        ), first
        assert not call("recall", kind="plans", target="old")["items"]
        assert card(call, "promised")["state"] == "todo"
        done = dict(state="done", evidence=["count"])
        advance(call, "target", done, want="plan_assessment")
        advance(call, "target", dict(assessment="passed"), want="plan_fields")
        advance(call, "target", dict(check=None, **done), want="plan_assessment")

        def measure(token, value, prior=None):
            """功能名：模拟独立验收人登记实测。适用条件：当前准确排期。
            子功能：按原生日历入口另交读数，不允许 MCP 自填结论。不适用条件：不代表实际人工复核。
            """
            revision = card(call, "target")["schedule_version"]
            return native(
                owner,
                "assess_plan",
                token=token,
                target="target",
                version=revision,
                previous=prior,
                result=dict(reviewer="乙", source="checker", value=value, unit="件"),
            )["ids"][0]

        bad = measure("short", 11)
        assert card(call, "target")["assessment"] == "mismatch"
        advance(call, "target", done, want="plan_assessment")
        good = measure("full", 12, bad)
        ok = card(call, "target")
        assert ok["assessment"] == "matched" and ok["state"] != "done"
        advance(call, "target", dict(day="2031-05-10", **done), want="plan_assessment")
        advance(call, "target", dict(urgent=True))
        assert card(call, "target")["review_id"] == good
        advance(call, "target", done)
        assert card(call, "target")["state"] == "done", card(call, "target")
        assert card(call, "promised")["state"] == "todo"
        print(
            "PASS legacy schedule, exact sources, ordinary knowledge excluded, promise separate, missing and 11/12 refused, independent 12/12",
            flush=True,
        )
        saved = card(call, "target")
        native(
            owner,
            "save_plan",
            token="reschedule",
            previous=saved["schedule_version"],
            target="target",
            settings=dict(settings, day="2031-05-10", handled=True),
        )
        changed = card(call, "target")
        assert changed["state"] == "review" and changed["assessment"] == "awaiting", (
            changed
        )
        advance(call, "target", done, want="plan_assessment")
        measure("verify", 12)
        advance(call, "target", done)
        assert card(call, "target")["state"] == "done"
        dest = call("remember", part="matter", name="库房")["matter_id"]
        move = dict(operation="move", target="count", matter=dest)
        deps = call("update_memory", **move)
        assert deps.get("reason") == "dependencies" and any(
            i["id"] == "target" for i in deps["related"]
        ), deps
        seen = call("update_memory", include_dependencies=True, **move)
        assert seen["status"] == "preview" and "验收" in str(seen["impact"]), seen
        result = call(
            "update_memory", include_dependencies=True, review=seen["review"], **move
        )
        assert result["status"] == "saved", result
        assert (
            card(call, "target")["state"] == "done"
            and card(call, "target")["matter"] == dest
        )
        owner.engine.submit(
            (Change("withdraw", "count"),),
            expected=owner.store.read().head,
            token="withdraw",
            known=datetime.now(UTC),
        )
        after = card(call, "target")
        assert (
            after["state"] == "review"
            and not after["evidence"]
            and after["assessment"] == "blocked"
        ), after
        print(
            "PASS changed date reopens assessment, re-verified, linked move, withdrawn source blocks original outcome",
            flush=True,
        )


def web(opts):
    """功能名：真实浏览器操作任务页和既有工作台。适用条件：临时 Studio 及真实 DSH 七工具。
    子功能：新建、编辑、再打开、双向同步、日历五视图、固定位置、单独作废和恢复。不适用条件：不依赖真实资料。
    """
    for width in (1366, 390):
        with desk(opts, width=width) as ui:
            pg, call = ui.page, ui.call
            pg.locator("[data-v4=full]").click()
            expect(pg.locator("[data-v4=full]")).to_be_disabled()
            target = task(
                call,
                "排版检查",
                matter="印刷",
                plan=dict(
                    day="today", time="13:20", owner="编辑", next="校对目录", pin=True
                ),
            )
            ui.visit("tasks")
            row = pg.locator(f'[data-tk-open="{target}"]')
            expect(row).to_contain_text("校对目录")
            row.click()
            expect(pg.locator("[data-tk-detail] h2")).to_have_text("排版检查")
            pg.locator("[data-tk-edit]").click()
            pg.locator("[data-tk-editor] select[name=state]").select_option("blocked")
            pg.locator("[data-tk-editor] input[name=blocker]").fill("等回函")
            pg.locator("[data-tk-editor] input[name=next]").fill("明天追询")
            ui.check("task-editor", os.environ.get("LINGSHU_V11_SHOTS"))
            pg.locator("[data-tk-commit]").click()
            expect(row).to_contain_text("受阻")
            assert card(call, target)["blocker"] == "等回函"
            ui.check("task-status", os.environ.get("LINGSHU_V11_SHOTS"))
            pg.locator("[data-tk-new] input[name=title]").fill("问定稿日期")
            pg.locator("[data-tk-new] [type=submit]").click()
            expect(pg.locator("[data-tk-detail] h2")).to_have_text("问定稿日期")
            assert len(call("recall", kind="plans", query="问定稿")["items"]) == 1
            ui.check("one line")
            ui.visit("planner")
            for view in ("month", "agenda", "matrix", "tree", "handoff"):
                pg.locator(f'[data-tab="{view}"]').click()
                expect(pg.locator(f'[data-edit="{target}"]').first).to_contain_text(
                    "排版检查"
                )
                ui.check("planner " + view)
            ui.visit("working")
            expect(pg.locator(".wm-focus h2")).to_contain_text("排版检查")
            expect(pg.locator("[data-unpin]")).to_be_visible()
            pg.locator("[data-task-cancel]").click()
            pg.locator("#wm-reason").fill("本轮取消")
            pg.locator("#wm-task-stop").click()
            expect(pg.locator("[data-task-cancel]")).to_have_count(0)
            assert card(call, target)["state"] == "cancelled"
            assert not pg.locator(f'[data-view="{target}"]').count()
            ui.visit("planner")
            pg.locator('[data-tab="agenda"]').click()
            expect(pg.locator(f'[data-edit="{target}"]')).to_have_count(0)
            ui.visit("tasks")
            pg.locator("[data-tk-past]").click()
            row.click()
            pg.locator("[data-tk-log] summary").click()
            expect(pg.locator("[data-tk-log]")).to_contain_text("本轮取消")
            pg.locator("[data-tk-reopen]").click()
            pg.locator("[data-tk-confirm]").click()
            expect(row).to_contain_text("待办")
            assert card(call, target)["state"] == "todo"
            ui.check("reopen")
            print(
                f"PASS {width}px task, quick add, calendar/agenda/matrix/tree/handoff, working cancel independent of pin, reopen",
                flush=True,
            )


def boundary(opts):
    """功能名：隔离材料及旧预览。适用条件：同一服务两个受信会话。
    子功能：检查不可见任务、私有进展、公开用途引用、纯进度修改致旧预览过期和新建前置的恢复。不适用条件：不调用模型。
    """
    with isolated(opts, full=True) as (owner, call):
        a = task(
            call,
            "私有任务",
            area="session",
            matter="仅自己",
            plan=dict(owner="甲", day="today", next="非公开下一步"),
        )
        doc = call(
            "remember",
            area="session",
            title="私有凭据",
            content="合成",
            matter="仅自己",
        )["id"]
        public = task(call, "共同事项", matter="交流")
        for method, args in (
            ("recall", dict(kind="plans", target=a, cross=True)),
            ("recall", dict(query="私有任务", cross=True)),
            ("memory_status", {}),
        ):
            result = call(method, chat="b", **args)
            assert "私有" not in str(result) and "非公开" not in str(result), result
        advance(
            call,
            a,
            dict(note="越界"),
            want="plan_target",
            chat="b",
            cross=True,
            reason="协作",
        )
        advance(call, public, dict(state="done", evidence=[doc]), want="plan_evidence")
        advance(call, public, dict(depends=[a]), want="plan_evidence")
        secret = call("remember", part="plan", title="尝试公开", plan=dict(parent=a))
        assert secret["status"] == "rejected"
        dest = call("remember", part="matter", name="其他事项")["matter_id"]
        args = dict(operation="move", target=public, matter=dest)
        preview = call("update_memory", **args)
        assert preview["status"] == "preview", preview
        advance(call, public, dict(note="只新增一条进展"))
        assert (
            call("update_memory", review=preview["review"], **args)["reason"]
            == "stale_snapshot"
        )
        assert card(call, public)["matter"] != dest
        proof = call("remember", title="交付", content="证明")["id"]
        advance(call, public, dict(state="done", evidence=[proof]))
        call("forget", target=proof)
        assert card(call, public)["state"] == "review"
        stopped = call(
            "forget", operation="cancel", target=public, reason="取消失效任务"
        )
        assert (
            stopped["state"] == "cancelled"
            and card(call, public)["state"] == "cancelled"
        ), stopped
        print(
            "PASS private details withheld, publication refused, progress invalidates old preview, stale evidence permits cancellation only",
            flush=True,
        )


if __name__ == "__main__":
    mode = sys.argv[3] if len(sys.argv) > 3 else "all"
    opts = options(sys.argv[1:3] + sys.argv[4:])
    if mode in ("all", "probe"):
        probe(opts)
    if mode in ("all", "sequence"):
        sequence(opts)
    if mode in ("all", "folding"):
        folding(opts)
    if mode in ("all", "evidence"):
        evidence(opts)
    if mode in ("all", "web"):
        web(opts)
    if mode in ("all", "boundary"):
        boundary(opts)
