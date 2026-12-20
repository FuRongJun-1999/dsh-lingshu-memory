"""在一份合成资料上逐句试用连续想起。无需连接真实用户的聊天或资料库。"""

import argparse
import json
from datetime import datetime, timedelta

from .adapters.journal import MemoryStore
from .kernel import Change, Engine, Note, Rejected, Scope
from .plugins.planning_rules import ZONE
from .turns import TurnSession
from .plugins.search import builtins
from .workflow import run

_START = datetime(2026, 11, 3, 8, tzinfo=ZONE)
_EXAMPLE = (
    "今天要下雨，怎么办",
    "外面有降雨",
    "/采用",
    "换个话题",
    "继续",
    "早上好",
    "早安",
    "中午吃什么",
    "/明天",
    "出门遇到雨天怎么办",
)
_CONTROLS = {"/采用": "adopted", "/忽略": "dismissed", "/恢复": "release"}
_SKIP = {
    "no_match": "没有找到适合这句话的提醒。",
    "duplicate": "最近已经提过，先不重复。",
    "quiet": "听到暂停或转题，本轮不打扰。",
    "ambiguous": "线索指向多项记忆，暂不选择。",
    "blocked": "依据不齐，先不建议。",
}


def _practice():
    """功能名：准备一份供手工试用的送样日记。
    适用条件：练习者从命令行进入，使用固定时钟和合成记录。
    子功能：确认空库后加载约定、工作目标和跨事项知识，将任务固定在等待清单阶段。
    不适用条件：不打开文件库，不接受外来身份和权限配置。
    """
    scope = Scope("example", "owner")
    at = _START - timedelta(hours=17)
    engine = Engine(MemoryStore(scope), scope, builtins())
    notes = (
        Note(
            "line",
            "diary",
            "message",
            "原话",
            "约好明天上午九点半在东门见面",
            "送样",
            at,
            "letter",
        ),
        Note(
            "goal",
            "library",
            "goal",
            "送样",
            "先等印厂清单",
            "送样",
            at,
            "brief",
            tags=("包装",),
        ),
        Note(
            "bag",
            "library",
            "claim",
            "雨天",
            "给样品套上防水袋。",
            "包装",
            at,
            "manual",
        ),
        Note(
            "meet",
            "contacts",
            "promise",
            "东门见面",
            "东门见面",
            "送样",
            at,
            "schedule",
            role="duty",
            due=_START.replace(hour=9, minute=30),
            paths=(("line",),),
        ),
    )
    receipt = engine.submit(
        tuple(Change("add", note=n) for n in notes),
        expected=engine.empty_head(),
        known=at,
        token="load",
    )
    run(
        engine,
        {
            "action": "pin_work",
            "event": "送样",
            "target": "goal",
            "previous": None,
            "brief": {
                "purpose": "防止漏发",
                "next": "交给印厂",
                "wait": "等印厂清单",
                "needs": [],
                "candidates": [],
            },
            "token": "pin",
        },
        expected=receipt.digest,
        now=at,
    )
    return TurnSession(
        engine,
        event="送样",
        related=("包装",),
        channels=("work", "calendar", "association"),
        authorize=lambda cue, parts: (
            cue.scope == scope and parts == engine.registry.enabled
        ),
        permit=lambda cue, channel, refs: channel in cue.channels and bool(refs),
    )


def _summary(result):
    """功能名：给练习者转述一条建议。
    适用条件：输入来自内存练习的真实预览结果。
    子功能：显示原件出处、等待条件或约定时刻，未交付时仅说明原因。
    不适用条件：不把联想当事实结论，不生成新行动或提供通用回答。
    """
    if result.status != "suggest":
        return _SKIP.get(result.status, "暂不提供材料。")
    body = json.loads(result.payload)
    detail, evidence = body["detail"], body["evidence"]
    source = evidence["sources"][-1]
    if result.channel == "calendar":
        when = datetime.fromisoformat(detail["at"]).strftime("%H:%M")
        text = f"日历 · {when}，原话「{source['body']}」"
    elif result.channel == "work":
        text = f"工作 · {detail['wait'] or detail['next']}"
    else:
        text = f"联想 · 送样 → 包装 → {detail['topic']}，原文「{source['body']}」"
    ref = detail.get("pin", source["id"])
    return f"{text}  〔来源 {ref}〕"


def main():
    """功能名：运行逐句输入的本地练习。
    适用条件：从源码或安装包运行，使用交互输入或指定示范回放。
    子功能：每句话自动选通道，提供采用、忽略、恢复和推进时钟的练习，附本轮读取量。
    不适用条件：不保存会话，不调用模型，不从本人真实资料中取材。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--example", action="store_true", help="播放固定十步，结束后退出"
    )
    args = parser.parse_args()
    session = _practice()
    now, last = _START, None
    print("灵枢 · 送样练习  11 月 3 日 08:00  仅用虚构资料，退出即清空")
    print("试着说「今天要下雨，怎么办」「继续」「早安」「换个话题」")
    print("对上次建议可用 /采用 /忽略 /恢复    时间可选 /十分钟后 /明天    /退出")
    samples = iter(_EXAMPLE)
    try:
        while True:
            if args.example:
                line = next(samples, None)
                if line is None:
                    break
                print("你说 ›", line)
            else:
                try:
                    line = input("你说 › ").strip()
                except EOFError:
                    break
            if line == "/退出":
                break
            if not line:
                continue
            if line in ("/十分钟后", "/明天"):
                now += (
                    timedelta(minutes=10) if line == "/十分钟后" else timedelta(days=1)
                )
                print("练习时间", now.strftime("%m-%d %H:%M"))
            elif line in _CONTROLS:
                ok = last and session.feedback(last, _CONTROLS[line], now=now)
                print("已调整本次提醒。" if ok else "没有可调整的近期建议。")
            else:
                try:
                    result = session.turn(line, now=now)
                except Rejected as exc:
                    if str(exc) != "cue":
                        raise
                    print("请用一条不超过四千字的简短消息重试。")
                    continue
                if result.marker:
                    last = result.marker
                print(_summary(result), f"〔账本读取 {session.last_cost.reads} 次〕")
    finally:
        session.close()


if __name__ == "__main__":
    main()
