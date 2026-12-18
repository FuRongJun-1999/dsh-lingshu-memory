"""在合成内存账本上复演一次跨消息约定及后来的调整。"""

import json
from datetime import datetime, timedelta

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Engine, Note, Scope
from lingshu.plugins.planning_rules import ZONE
from lingshu.plugins.search import builtins
from lingshu.workflow import run


def main():
    """功能名：从五条原话复演一件约定的变化。
    适用条件：从源码运行或在隔离安装环境下复演。
    子功能：逐次比较候选、持有人确认、旧提醒暂停及当前日历证据。
    不适用条件：不访问真实资料，不调用模型，不计实际对话质量。
    """
    scope = Scope("trial", "editor")
    engine = Engine(MemoryStore(scope), scope, builtins())
    event = "周间约定"
    monday = datetime(2026, 11, 2, 9, tzinfo=ZONE)
    tue = monday.replace(day=3, hour=8)
    wed = monday.replace(day=4, hour=8)

    def invoke(action, when, **args):
        """功能名：按最新账本版本提交持有人请求。
        适用条件：复演在一个独立引擎内顺序执行。
        子功能：固定事项和模拟时钟。
        不适用条件：不授予外部请求权限。
        """
        return run(
            engine,
            {"action": action, "event": event, **args},
            expected=engine.store.read().head,
            now=when,
        )

    def morning(at):
        """功能名：观察当天的问候预览。
        适用条件：持有人只开启日历。
        子功能：确认预览不会写账，返回整包或缺口。
        不适用条件：不模拟对外发送。
        """
        before = engine.store.read().head
        r = invoke("preview_turn", at, message="早上好", channels=["calendar"])
        assert engine.store.read().head == before
        return json.loads(r["payload"]) if r["payload"] else r["status"]

    lines = (
        "约好和小岚去书展",
        "书展明天上午九点集合",
        "书展集合地点是北门",
        "书展改到后天上午十点见面",
        "书展活动取消",
    )
    args = {"message_id": "t2"}
    for index, body in enumerate(lines, 1):
        now = monday + timedelta(minutes=index - 1)
        note = Note(
            f"t{index}",
            "diary",
            "message",
            "本人原话",
            body,
            event,
            now,
            f"source{index}",
        )
        engine.submit(
            (Change("add", note=note),),
            expected=engine.store.read().head,
            known=now,
            token=f"msg{index}",
        )
        if index < 3:
            continue
        candidate = invoke("reconstruct_event", now, **args)
        assert candidate["operation"] == ("add", "change", "close")[index - 3]
        assert candidate["person"] == "小岚" and candidate["place"] == "北门"
        before = morning(wed if index == 5 else tue)
        assert before == ("no_match" if index == 3 else "blocked")
        receipt = invoke(
            "confirm_event",
            now,
            **args,
            token=f"review{index}",
            fingerprint=candidate["fingerprint"],
        )
        if index < 5:
            args["replace_id"] = receipt["ids"][0]
            after = morning(tue if index == 3 else wed)
            assert after["detail"]["at"] == (
                "2026-11-03T09:00:00+08:00"
                if index == 3
                else "2026-11-04T10:00:00+08:00"
            )
            originals = {
                s["id"] for s in after["evidence"]["sources"] if s["kind"] == "message"
            }
            assert originals == {f"t{i}" for i in range(1, index + 1)}
            if index == 4:
                assert morning(tue) == "no_match"
        else:
            assert morning(tue) == morning(wed) == "no_match"
        print(
            candidate["activity"],
            candidate["person"],
            candidate["place"],
            candidate["state"],
            candidate["due"] or "已取消",
            "依据",
            candidate["sources"]["state"],
            "确认版本",
            receipt["revision"],
        )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("验收需要启用断言，请关闭 -O、-OO 和 PYTHONOPTIMIZE")
    main()
