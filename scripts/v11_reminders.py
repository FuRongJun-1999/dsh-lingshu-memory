"""R8 提醒与续接。隔离实例，真实 Windows 回调和时间推进分别记录。"""

from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from lingshu.reminder_worker import tick
from lingshu.persona import Persona
from lingshu.adapters.instance import open_instance, catalog
from lingshu.kernel import Note, Change
from lingshu.plugins.work_clock import bucket
import sys
from time import monotonic, sleep

from playwright.sync_api import expect
from lingshu.adapters import notifications
from lingshu.plugins.planning_rules import ZONE
from scripts.v11_client import options, isolated
from scripts.v11_ui import desk
from scripts.v11_tasks import task, card, advance


def native_notice(opts):
    """功能名：真实系统回执。适用条件：Windows 交互桌面和独立 DSH。
    子功能：按钮启用、定时唤醒、关闭工作台、接收系统展示回调、关闭与重启去重。不适用条件：不读取用户的任何通知，不代表持有人已阅读。
    """
    with desk(opts, shell=True) as ui:
        pg, call, owner = ui.page, ui.call, ui.owner
        pg.locator("[data-v4=full]").click()
        expect(pg.locator("[data-v4=full]")).to_be_disabled()
        ui.visit("tasks")
        expect(pg.locator("[data-tk-toggle]")).to_contain_text("开启")
        due = datetime.now(ZONE).replace(second=0, microsecond=0) + timedelta(minutes=1)
        if (due - datetime.now(ZONE)).total_seconds() < 9:
            due += timedelta(minutes=1)
        taskid = task(
            call,
            "合成私有题名不出现在通知",
            area="session",
            plan=dict(day=str(due.date()), time=due.strftime("%H:%M")),
        )
        assert card(call, taskid)["time"] == due.strftime("%H:%M")
        assert not notifications.status(owner.store)["enabled"]
        try:
            pg.locator("[data-tk-toggle]").click()
            expect(pg.locator("[data-tk-notifications]")).to_contain_text(
                "后台正在运行", timeout=15000
            )
            assert not notifications.status(owner.store)["recent"]
            pg.close()
            assert ui.stop_studio is not None
            ui.stop_studio()
            print(
                "page closed, Studio stopped",
                bool(ui.stop_studio),
                "due",
                due.isoformat(),
                flush=True,
            )
            assert datetime.now(ZONE) < due
            limit = monotonic() + 100
            while monotonic() < limit:
                status = notifications.status(owner.store)
                data = status["recent"]
                if data and data[0]["result"] != "pending":
                    break
                assert status["running"], status
                sleep(0.6)
            print("Windows callback", data, flush=True)
            assert (
                len(data) == 1
                and data[0]["result"] == "displayed"
                and datetime.fromisoformat(data[0]["at"]) >= due
            )
            with notifications.catalog(owner.store) as db:
                original = notifications.preference(db, owner.store)
            sleep(3)
            notifications.change(
                owner.store, dict(enabled=False, revision=status["revision"])
            )
            limit = monotonic() + 10
            while (
                notifications.windows_notice.running(notifications.name(original))
                and monotonic() < limit
            ):
                sleep(0.3)
            assert not notifications.windows_notice.running(
                notifications.name(original)
            )
            retry = notifications.change(
                owner.store, dict(enabled=True, revision=status["revision"] + 1)
            )
            assert retry["requested"]
            sleep(3)
            latest = notifications.status(owner.store)
            assert latest["running"] and data == latest["recent"], latest
            print(
                "PASS actual displayed and stopped, no repeated delivery on restart",
                flush=True,
            )
        finally:
            with notifications.catalog(owner.store) as db:
                last = notifications.preference(db, owner.store)
            if last["enabled"]:
                notifications.change(
                    owner.store, dict(enabled=False, revision=last["revision"])
                )
            limit = monotonic() + 12
            while (
                notifications.windows_notice.running(notifications.name(last))
                and monotonic() < limit
            ):
                sleep(0.3)
            assert not notifications.windows_notice.running(notifications.name(last))


def advance_time(opts):
    """功能名：推进一个月核对真实 DSH 安排。适用条件：合成实例内的明确时间和模拟通知接收。
    子功能：分组、排期、错过、暂停、断线、改期、完成、取消、重试和未批准事项。不适用条件：系统显示须另跑原生测试。
    """
    with isolated(opts) as (owner, call):
        now = datetime.now(ZONE)
        start = now.replace(hour=7, minute=0, second=0, microsecond=0) + timedelta(
            days=1
        )
        date = str(start.date())
        later = str((start + timedelta(days=2)).date())
        with patch("lingshu.adapters.notifications.start", return_value=True):
            owner.local("notifications", dict(enabled=True, revision=0))
        with catalog(owner.store) as db:
            gen = notifications.preference(db, owner.store)["generation"]
        received = []

        def fake(accept, enabled):
            """功能名：模拟操作系统答复。适用条件：控制测试时刻。
            子功能：要求最后一次许可核对，按预置返回结果。不适用条件：不冒充真正系统显示。
            """
            assert enabled()
            received.append("request")
            accept(outcome)

        outcome = "failed"
        row = call(
            "remember", part="plan", title="未批安排", plan=dict(day=date, time="07:01")
        )
        assert row["status"] == "pending"
        owner.switch("full", 0)
        proof = call("remember", title="已交付", content="原件")["id"]
        todo = task(
            call, "无具体时间", plan=dict(day=date, next="校对", important=True)
        )
        later_id = task(call, "以后处理", plan=dict(day=later, owner="小杨"))
        unscheduled = task(call, "待排")
        old = task(
            call, "已经过期", plan=dict(day=str((now - timedelta(days=3)).date()))
        )
        review = task(call, "复核中", plan=dict(state="review"))
        cancelled = task(call, "取消", plan=dict(day=date, time="07:02"))
        finished = task(call, "做完", plan=dict(day=date, time="07:02"))
        moved = task(call, "改期", plan=dict(day=date, time="07:03"))
        advance(call, moved, dict(time="08:15"))
        advance(call, finished, dict(state="done", evidence=[proof]))
        assert (
            call("forget", operation="cancel", target=cancelled, reason="不再需要")[
                "state"
            ]
            == "cancelled"
        )
        with owner.store.lock:
            board = owner.schedule_at(start)
            assert {
                i: bucket(board.cards[i], start)
                for i in (todo, old, later_id, unscheduled, review, finished, cancelled)
            } == {
                todo: "today",
                old: "overdue",
                later_id: "future",
                unscheduled: "unscheduled",
                review: "review",
                finished: "ended",
                cancelled: "ended",
            }
        tick(owner, gen, start + timedelta(minutes=10), fake)
        assert not received
        assert notifications.status(owner.store)["recent"][0]["result"] == "missed"
        print(
            "PASS five buckets, one missed, pending skipped, old slots suppressed on cancel/finish/reschedule",
            flush=True,
        )
        tick(owner, gen, start + timedelta(minutes=76), fake)
        assert (
            len(received) == 1
            and notifications.status(owner.store)["recent"][0]["result"] == "failed"
        )
        owner = Persona(open_instance(owner.store.path.parent))
        tick(owner, gen, start + timedelta(minutes=80), fake)
        assert len(received) == 1
        _, enabled, version = owner.settings()
        owner.configure(True, enabled, version)
        tick(owner, gen, start + timedelta(hours=3), fake)
        assert len(received) == 1
        owner.configure(False, enabled, version + 1)
        outcome = "unconfirmed"
        tick(owner, gen, start + timedelta(hours=4), fake)
        assert (
            len(received) == 2
            and notifications.status(owner.store)["recent"][0]["result"]
            == "unconfirmed"
        )
        tick(owner, gen, start + timedelta(hours=4), fake)
        assert len(received) == 2
        print(
            "PASS rejected != displayed, paused silent, daytime catch-up once, no resend on restart",
            flush=True,
        )
        advance(
            call,
            later_id,
            dict(state="blocked", blocker="等图纸", next="收到后打样", done=2, total=5),
        )
        moment = datetime.now(UTC)
        duty = Note(
            "meeting",
            "contacts",
            "promise",
            "答复读者",
            "仍需答复",
            "答复",
            moment,
            "pledge",
            role="duty",
            due=moment + timedelta(days=1),
        )
        owner.engine.submit(
            (Change("add", note=duty),),
            expected=owner.store.read().head,
            token="duty",
            known=moment,
        )
        fresh = call("memory_status", chat="b")
        index = fresh["attention"]
        assert {todo, later_id, "meeting"} <= {
            r["id"] for r in index["items"]
        } and "未批安排" not in str(index)
        assert all(r["reference_only"] for r in index["items"])
        assert all(x not in str(index) for x in ("已经完成", cancelled, finished))
        assert "收到后打样" not in owner.context()["instructions"]
        gap = start + timedelta(days=31)
        with owner.store.lock:
            board = owner.schedule_at(gap)
            assert bucket(board.cards[later_id], gap) == "overdue"
        tick(owner, gen, gap, fake)
        assert (
            notifications.status(owner.store)["recent"][0]["result"] == "missed"
            and len(received) == 2
        )
        live = card(call, later_id, chat="b")
        assert live["blocker"] == "等图纸" and live["next"] == "收到后打样"
        assert (
            live["progress"]["total"] - live["progress"]["done"] == 3
            and live["state"] == "blocked"
        )
        with patch("lingshu.adapters.notifications.start", return_value=False):
            owner.local("notifications", dict(enabled=False, revision=1))
        assert tick(owner, gen, gap, fake) is None
        print(
            "PASS new chat gets reference index and promise; simulated 31 days overdue, two of five done, reason, three remaining and next",
            flush=True,
        )


def browser(opts):
    """功能名：工作台跨时间刷新。适用条件：独立 DSH 与临时工作台，源码推进读时钟，解压包改期。
    子功能：检查日期标签、输入保留、另一会话修改、旧版拒绝、开关关闭。不适用条件：不改变 Windows 系统时钟。
    """
    for width in (1366, 390):
        with desk(opts, width=width) as ui:
            pg, call = ui.page, ui.call
            pg.locator("[data-v4=full]").click()
            expect(pg.locator("[data-v4=full]")).to_be_disabled()
            target = task(
                call,
                "早上交接",
                plan=dict(day="tomorrow", time="09:00", next="整理目录"),
            )
            ui.visit("tasks")

            def group(key, n):
                """功能名：核对某一组数量。适用条件：单任务时间推进。
                子功能：等待页面实际更新。不适用条件：不直接写浏览器变量。
                """
                expect(pg.locator(f'[data-tk-bucket="{key}"]')).to_contain_text(
                    str(n), timeout=12000
                )

            group("future", 1)
            pg.locator(f'[data-tk-open="{target}"]').click()
            pg.locator("[data-tk-edit]").click()
            entry = pg.locator("[data-tk-editor] [name=next]")
            entry.fill("还在输入的后续")
            stamp = datetime.now(ZONE).replace(
                hour=8, minute=58, second=0, microsecond=0
            ) + timedelta(days=1)

            class Clock(datetime):
                """只推进工作台的查询时钟。"""

                @classmethod
                def now(cls, tz=None):
                    """功能名：按测试时区返回指定时刻。适用条件：合成日历跨越日期。
                    子功能：保持日期、时区与时点一致。不适用条件：不写真实系统时钟。
                    """
                    return stamp.astimezone(tz)

            if opts.bundle:
                # 独立工作台进程不共享本进程的读时钟。直接通过 DSH 调整这条合成安排。
                now = datetime.now(ZONE)
                midnight = (now + timedelta(days=1)).replace(
                    hour=0, minute=0, second=0, microsecond=0
                )
                if (midnight - now).total_seconds() < 85:
                    sleep((midnight - now).total_seconds() + 1)
                advance(call, target, dict(day="today", time="23:59"))
                group("today", 1)
                earlier = (datetime.now(ZONE) - timedelta(days=1)).date()
                advance(call, target, dict(day=str(earlier), time="09:00"))
                group("overdue", 1)
            else:
                with patch("lingshu.persona.datetime", Clock):
                    group("today", 1)
                    stamp += timedelta(minutes=3)
                    group("overdue", 1)
            expect(entry).to_have_value("还在输入的后续")
            advance(
                call,
                target,
                dict(note="已由另一位更新"),
                chat="b",
                cross=True,
                reason="合作",
            )
            expect(pg.locator("[data-tk-changed]")).to_be_visible(timeout=12000)
            expect(entry).to_have_value("还在输入的后续")
            ui.check("clock")
            pg.locator("[data-tk-commit]").click()
            expect(pg.locator("[data-tk-error]")).to_be_visible()
            expect(entry).to_have_value("还在输入的后续")
            assert card(call, target)["next"] == "整理目录"
            print(
                f"PASS {width}px future > today > overdue, preserved editing, peer update, stale commit blocked",
                "DSH reschedule" if opts.bundle else "simulated clock",
                flush=True,
            )


if __name__ == "__main__":
    mode = sys.argv[3] if len(sys.argv) > 3 else "all"
    opts = options(sys.argv[1:3] + sys.argv[4:])
    if mode in ("all", "native_notice"):
        native_notice(opts)
    if mode in ("all", "advance_time"):
        advance_time(opts)
    if mode in ("all", "browser"):
        browser(opts)
