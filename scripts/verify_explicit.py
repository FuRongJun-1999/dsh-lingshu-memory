"""复演印刷预算的五次查证。仅使用合成的内存账本。"""

import json
from datetime import UTC, datetime, timedelta

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Engine, Horizon, Note, Scope
from lingshu.plugins.search import builtins
from lingshu.plugins.verification import Request, verify


def main():
    """功能名：独立复演一次追溯更正。
    适用条件：从源码运行模块或用安装环境运行本脚本。
    子功能：按已知日、适用日、上一版和原文检查证据，验证只读和整包预算。
    不适用条件：不接收真实资料库或对外发送材料，不代替宿主登录验证。
    """
    mon = datetime(2026, 1, 5, 9, tzinfo=UTC)
    tue, wed = mon + timedelta(days=1), mon + timedelta(days=2)
    scope = Scope("sample", "editor")
    engine = Engine(MemoryStore(scope), scope, builtins("exact"))
    event = "印刷"
    for day, op, target, name, body in (
        (mon, "add", None, "first", "预算 38 元"),
        (wed, "correct", "first", "second", "预算 45 元"),
    ):
        record = Note(name, "diary", "message", "预算", body, event, mon, "msg-" + name)
        engine.submit(
            (Change(op, target, record),),
            expected=engine.store.read().head,
            token="add-" + name,
            known=day,
        )
    head = engine.store.read().head
    current = Horizon(wed, wed)

    def authorize(request, enabled):
        """功能名：给演示编辑授予查证权限。
        适用条件：仅本例印刷事项、内置部件和非争议请求。
        子功能：依据宿主固定配置核对范围、用途和种类。
        不适用条件：不能直接复用为其他项目的权限策略。
        """
        return (
            request.scope == scope
            and request.event == event
            and enabled == builtins("exact").enabled
            and request.mode in ("current", "history", "as_of", "source")
            and not request.review
        )

    for label, mode, when, phrase, want in (
        ("现在的预算", "current", current, "预算", ["预算 45 元"]),
        ("周二当时所知", "as_of", Horizon(tue, tue), "预算", ["预算 38 元"]),
        ("周三回查周二", "as_of", Horizon(tue, wed), "预算", ["预算 45 元"]),
        ("当前与上一版", "history", current, "预算", ["预算 45 元", "预算 38 元"]),
        ("查原话", "source", current, "45 元", ["预算 45 元"]),
    ):
        request = Request(scope, event, phrase, when, mode)
        receipt = verify(engine, request, now=wed, authorize=authorize, expected=head)
        if receipt.status != "found":
            raise AssertionError((label, receipt.status))
        rows = json.loads(receipt.payload)["sources"]
        if [r["body"] for r in rows] != want:
            raise AssertionError(label)
        limited = verify(
            engine,
            request,
            now=wed,
            authorize=authorize,
            expected=head,
            max_bytes=receipt.bytes_used - 1,
        )
        if limited.status != "budget" or limited.payload:
            raise AssertionError("预算边界")
        print(
            label,
            "、".join(f"{r['body']}（第{r['revision']}批）" for r in rows),
            receipt.bytes_used,
            "字节",
        )
    if engine.store.read().head != head:
        raise AssertionError("查证期间账本变化")


if __name__ == "__main__":
    main()
