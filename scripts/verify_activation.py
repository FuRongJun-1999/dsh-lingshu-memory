"""本机复演。只使用合成账本，不读写个人资料。"""

import json
from datetime import datetime

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Engine, Note, Scope
from lingshu.plugins.planning_rules import ZONE
from lingshu.plugins.search import builtins
from lingshu.workflow import run


def main():
    """功能名：复演问候、续接、联想与取消。
    适用条件：从源码或隔离安装环境运行。
    子功能：用同一份日记验证手动与候选确认两条路径，检查原件、回执、等待和线索。
    不适用条件：不接外部模型，不以预览代替真实对话验收。
    """
    scope = Scope("example", "editor")
    event = "送样"
    start = datetime(2026, 11, 2, 15, tzinfo=ZONE)
    now = datetime(2026, 11, 3, 8, tzinfo=ZONE)
    due = now.replace(hour=9, minute=30)
    text = "约好明天上午九点半在东门见面"
    agenda = {"event": event, "title": "东门见面", "message_id": "line"}
    for mode in ("手工登记", "候选确认"):
        e = Engine(MemoryStore(scope), scope, builtins())
        notes = (
            Note("line", "diary", "message", "本人原话", text, event, start, "letter"),
            Note(
                "goal",
                "library",
                "goal",
                "送样",
                "确认清单",
                event,
                start,
                "brief",
                tags=("包装",),
            ),
            Note(
                "paper",
                "library",
                "claim",
                "雨天",
                "雨天使用防水袋",
                "包装",
                start,
                "bill",
            ),
        )
        e.submit(
            tuple(Change("add", note=n) for n in notes),
            expected=e.store.read().head,
            known=start,
            token="load",
        )

        def call(action, *, e=e, **args):
            """功能名：调用持有人接口。
            适用条件：演示已固定时间。
            子功能：写入绑定已知版本，预览使用次日时钟。
            不适用条件：不模拟远程授权。
            """
            return run(
                e,
                {"action": action, **args},
                expected=e.store.read().head,
                now=now if action == "preview_turn" else start,
            )

        def preview(message, *, e=e, call=call, **kwargs):
            """功能名：检查本轮建议。
            适用条件：持有人明确允许三个通道。
            子功能：声明可用话题和关联范围，检查没有写入。
            不适用条件：不发送提示。
            """
            before = e.store.read().head
            result = call(
                "preview_turn",
                event=event,
                message=message,
                channels=["calendar", "work", "association"],
                topics=["雨天"],
                related=["包装"],
                **kwargs,
            )
            assert before == e.store.read().head
            return result

        assert preview("早上好")["status"] == "no_match"
        if mode == "手工登记":
            promise = Note(
                "manual",
                "contacts",
                "promise",
                "东门见面",
                "东门见面",
                event,
                start,
                "letter",
                role="duty",
                due=due,
                paths=(("line",),),
            )
            ident = e.submit(
                (Change("add", note=promise),),
                expected=e.store.read().head,
                known=start,
                token="save",
            ).ids[0]
        else:
            candidate = call("propose_appointment", **agenda)
            assert candidate["due"] == due.isoformat()
            assert preview("早上好")["status"] == "no_match"
            ident = call(
                "confirm_appointment",
                **agenda,
                token="save",
                fingerprint=candidate["fingerprint"],
            )["ids"][0]
        morning = preview("早上好")
        body = json.loads(morning["payload"])
        assert body["channel"] == "calendar" and body["detail"]["at"] == due.isoformat()
        assert body["evidence"]["sources"][-1]["body"] == text
        assert preview("早上好", seen=[morning["marker"]])["status"] == "duplicate"
        assert preview("早上好，先别提醒")["status"] == "quiet"
        call(
            "save_plan",
            target="goal",
            previous=None,
            settings={"day": "2026-11-04", "owner": "校对"},
            token="plan",
        )
        call(
            "pin_work",
            event=event,
            target="goal",
            previous=None,
            brief={
                "purpose": "防止漏发",
                "next": "交给印厂",
                "needs": [],
                "wait": "等清单",
                "candidates": [],
            },
            token="pin",
        )
        work = json.loads(preview("早上好，继续")["payload"])
        assert (
            work["channel"] == "work"
            and work["detail"]["wait"] == "等清单"
            and work["detail"]["next"] is None
        )
        lead = json.loads(preview("雨天怎么办")["payload"])
        assert lead["detail"]["via"] == ["goal"] and lead["detail"]["lead_only"]
        assert lead["evidence"]["targets"] == ["paper"]
        e.submit(
            (Change("withdraw", ident),),
            expected=e.store.read().head,
            known=now,
            token="cancel",
        )
        assert preview("早上好")["status"] == "no_match"
        print(
            mode,
            "09:30 东门见面，采用后去重，等待时不派工，关联包装，撤回后静默",
            morning["bytes_used"],
            "字节",
        )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("验收需要启用断言，请关闭 -O、-OO 和 PYTHONOPTIMIZE")
    main()
