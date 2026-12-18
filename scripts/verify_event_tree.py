"""离线复演一场出行及分支，不依赖浏览器、模型或真实资料。"""

from datetime import datetime

from lingshu.kernel.ledger import canonical
from lingshu.plugins.event_example import ANCHOR, EVENT, PHASES
from lingshu.plugins.planning_rules import ZONE
from lingshu.studio.session import Session


def main():
    """功能名：复演主约定、归属和日历的关系。
    适用条件：从源码或安装包运行，使用独立练习空间。
    子功能：核对完整和按需查阅的差异，逐步确认登记、改期、取消。
    不适用条件：不修改持有人账本，不将示例外推为通用理解能力。
    """
    now = datetime(2026, 11, 2, 22, 30, tzinfo=ZONE)
    session = Session.practice(clock=lambda: now)

    def request(op, **options):
        """功能名：按工作台实际入口装配请求。
        适用条件：单个练习会话。
        子功能：为每次请求提供最新配置和账本版本。
        不适用条件：不接受外部调用者自报的身份或版本。
        """
        return session.request(
            dict(
                op=op, config=session.config, head=session.store.read().head, **options
            )
        )

    def work(action, **kwargs):
        """功能名：执行一次持有人选择。
        适用条件：合成的周末看展事项。
        子功能：固定事项和输入形状。
        不适用条件：不替真实用户确认。
        """
        return request("work", input=dict(action=action, event=EVENT, **kwargs))

    def inspect(**kwargs):
        """功能名：复核本次只读事件关系。
        适用条件：示例已经载入。
        子功能：确认不写账，收集各字段的状态。
        不适用条件：示例中只有一个随行对象，不适合用来汇总多对象。
        """
        head = session.store.read().head
        t = work("event_tree", message_id=ANCHOR, **kwargs)
        assert t["status"] == "ok" and session.store.read().head == head
        return t, {f["field"]: f for b in t["branches"] for f in b["items"]}

    for phase, op, effect in zip(
        PHASES,
        ("add", "change", "close"),
        ("none", "recheck", "check_refund"),
        strict=True,
    ):
        request("event_example", phase=phase, token="load-" + phase)
        t, f = inspect()
        if phase == "start":
            assert f["price"]["status"] == "unknown" and len(t["pending"]) == 1
            assert [r["depth"] for r in t["links"]] == [1, 2]
            assert {r["id"] for r in t["pending"][0]} == {"outing-price"}
            print("确认前，两层关系，票价待核，已有独立购票原话。")
            work(
                "save_event_link",
                source=ANCHOR,
                target="outing-price",
                relation="contains",
                previous=None,
                token="file",
            )
            t, f = inspect()
        assert f["ride"]["status"] == "arranged" and f["fare"]["status"] == "split"
        assert f["bring"]["status"] == "leave" and f["bring"]["value"] == "团子"
        assert f["order"]["status"] == "purchased" and f["order"]["impact"] == effect
        assert f["price"]["value"] == "三十元" and f["offer"]["status"] == "offered"
        assert not t["pending"] and "六十元" not in canonical(t)
        a = t["appointment"]
        assert a["operation"] == op
        focused, selected = inspect(question="门票买了吗")
        assert set(selected) == {"order", "offer", "price"}
        assert all(
            s not in canonical(focused) for s in ("团子", "车费", "南门", "六十元")
        )
        receipt = work(
            "confirm_event",
            message_id=ANCHOR,
            replace_id=a.get("replace_id"),
            max_bytes=262144,
            fingerprint=a["fingerprint"],
            token="ok-" + phase,
        )
        verified, _ = inspect()
        assert verified["appointment"]["registration"] == (
            "closed" if op == "close" else "current"
        )
        print(
            f"第 {receipt['revision']} 版 · {a['state']} · 票务 {effect} · 全图 {len(canonical(t).encode())} 字节 · 票务 {len(canonical(focused).encode())} 字节"
        )
    print("已核对三次日历确认。取消后保留购票原话，退款仍待核。")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("验收需要启用断言，请关闭 -O、-OO 和 PYTHONOPTIMIZE")
    main()
