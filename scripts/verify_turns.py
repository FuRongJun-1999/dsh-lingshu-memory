"""离线合成复验。以路由、完整原件、实际读取量为准，耗时只报告不设门槛。"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from lingshu.adapters.journal import FileStore, MemoryStore
from lingshu.kernel import Change, Engine, Note, Scope
from lingshu.turns import Cooldown, TurnSession
from lingshu.plugins.search import builtins
from lingshu.plugins.turn_signals import interpret

_SCOPE = Scope("sample", "owner")
_AT = datetime(2026, 10, 11, 7, 20, tzinfo=timezone(timedelta(hours=8)))
_EVENT = "外出"
# This set was used while developing the rules. It is a regression set only.
_CASES = {
    "W": [
        "继续",
        "继续吧",
        "继续上次任务",
        "接着干",
        "上次说到哪了？",
        "下一步是什么",
        "我想接着做",
        "麻烦你继续上次的工作",
        "项目进度怎么样",
    ],
    "Q": [
        "继续，换个话题",
        "先不要继续了",
        "换个话题吧",
        "这个话题就到这吧，早安",
        "不提了，去聊其他的",
        "算了先不聊，继续",
        "别再推了，早上好",
        "不要再提醒我",
        "今天免打扰",
        "我们说点别的吧",
        "先不说了，早安",
        "不用管我，别提醒了",
        "取消掉我的约定",
        "早上好，还是换个话题吧",
        "今天日程不用再提",
        "不用提醒我做事，但继续之前的工作",
        "别跟我说这个了",
        "今天能不能先别聊工作",
        "换个话题，继续下雨了吗",
        "我已经出门了，别再说了",
        "早安，不提这个了",
    ],
    "-": [
        "雨还在继续",
        "我们继续吃饭",
        "继续说笑话",
        "雨会继续下吗",
        "明天早上好不好",
        "今天要下雨了",
        "你今天有什么看法",
        "这节课讲的是进度条的实现",
        "我今天没有安排",
    ],
    "C": [
        "早上好啊",
        "别忘了提醒我",
        "别忘记今天的提醒",
        "今天提醒我一下",
        "不用谢，今天有什么安排？",
        "我不想迟到，提醒一下",
        "今天有没有什么要做的？",
        "今天有什么计划？",
        "要不要提醒一下？",
        "要出发了",
        "不要误解，我不是要取消提醒",
    ],
}


_BATCHES = [
    {
        "Q": [
            "已经到此为止，别讲了",
            "好，先换一个新话题",
            "下雨的事先不要说了",
            "日程以后再说，不必通知我",
            "关于发票我们换个话题",
            "不要再给我讲这些，早上好",
            "我说这次就先到这里吧",
            "先别提昨天的事，接着做",
            "今天请勿打扰",
            "我们聊些其他的",
        ],
        "W": [
            "继续完善。",
            "上回做到哪里了？",
            "好的，接着吧",
            "接下来该做些什么？",
            "这件事的进展如何",
            "之前那个项目卡在哪儿了",
            "麻烦你接着工作",
            "还有什么下一步计划",
        ],
        "C": [
            "早安，今天忙什么",
            "提醒我今天要办的事",
            "我准备出发啦",
            "今天有哪些计划",
            "这个月还剩哪些约定？",
            "出门之前看看今天的待办",
            "请不要忘记提醒我带东西",
            "我得起床了",
        ],
        "A": [
            "外面好像在下雨",
            "路上有小雨，怎么准备？",
            "今天降雨量大",
            "公司出差怎么报账",
            "出差的时候应该如何报销",
            "雨天能带些什么东西",
            "听说明天可能下大雨",
            "处理一下出差交通费报销",
            "会不会下雨",
        ],
        "N": [
            "上午晴朗，下午也没雨",
            "下班一路顺风",
            "课上讲到进度条动画",
            "打算继续听书",
            "我今天不需要报销",
            "这周先看看照片",
            "早餐吃了煎蛋",
            "雨已经停了",
            "我正在学怎么安排版面",
            "去年报销过的旧账",
            "今天还想到一些别的做法",
        ],
    },
    {
        "Q": [
            "换个主题，继续吧",
            "今天先不要通知我",
            "提醒的事到此为止",
            "别打扰我，早安",
            "不想聊雨天了",
            "我不想继续之前的工作",
            "上次的安排作废吧",
            "今天先不说出差的事",
        ],
        "W": [
            "我们现在继续开发",
            "上回说到哪里了",
            "之前卡在哪儿了",
            "好的，接着测试",
            "下一步该核对什么？",
            "任务进展怎么样",
            "继续验证吧",
            "接下来呢？",
        ],
        "C": [
            "我正准备动身",
            "刚醒，上午要忙什么",
            "今天的行程怎么样",
            "早上好，先看看今天",
            "今天有几件事？",
            "今天有哪些待办",
            "明早什么安排",
            "别忘了提醒一下",
        ],
        "A": [
            "今天好像会有雨",
            "如果暴雨到来怎么办",
            "听说外面正在下着雨",
            "这次出差的交通费要怎样报销",
            "那就看看出差报账吧",
            "大雨天如何出门？",
            "雨天有啥办法",
            "有小雨的话呢",
        ],
        "N": [
            "这个工具的进度条真长",
            "我打算接着读书",
            "好像不会下雨了",
            "我还没有出差报销",
            "发票没带",
            "午饭去哪儿吃",
            "窗外放晴了",
            "快递到家了",
        ],
    },
    {
        "Q": [
            "换个话题，别再提下雨了",
            "我们换一个话题聊吧",
            "换话题吧",
            "先这样，不提醒我了",
            "先别提醒，继续吧",
            "不想再听到雨天的事情",
            "不要主动提起下雨这件事",
            "先说点别的，等下再聊",
            "接着讲吧，不过别扯昨天的提醒",
        ],
        "W": [
            "继续。",
            "那我们继续吧",
            "请继续。",
            "接着来",
            "继续我们上次的工作",
            "刚才做到哪了",
            "下一步怎么走",
            "继续进行吧",
            "先继续",
            "继续下去吧",
        ],
        "N": [
            "继续吃饭吧",
            "雨还会继续吗",
            "这本书讲继续教育",
            "继续做饭",
            "继续播放音乐",
            "小雨是我的同事",
            "给小雨发个消息",
            "我觉得不会下雨",
            "雨停了",
            "今天不下雨",
            "今天下午没什么安排",
            "影视剧里的提醒机制",
            "识别语音是做什么的",
            "这次出差不需要报销",
        ],
        "C": [
            "早安",
            "早上好",
            "别忘了提醒我",
            "今天有什么安排",
            "今天要干什么",
            "准备出门前先看看今天的约定",
            "早上好，不要取消提醒",
            "提醒我一下",
        ],
        "A": [
            "出差回来再报账",
            "出差如何报销",
            "今天有雨怎么办",
            "雨下得好大",
            "气象台预报有降水",
            "外面开始下雨了",
            "明天可能降雨",
            "下雨天得准备什么",
        ],
    },
]


def controls() -> int:
    """功能名：逐句核对开发期意图样例。
    适用条件：五十句合成输入，事前标注停提、续接、日历或无直接触发。
    子功能：按静默、工作和日历顺序逐句核对，按原顺序检查全部分类。
    不适用条件：这组材料参与了修订，不是盲测准确率。
    """
    for expected, group in _CASES.items():
        for message in group:
            signals = interpret(message)
            actual = (
                "Q"
                if signals.quiet
                else "W"
                if signals.work
                else "C"
                if signals.calendar
                else "-"
            )
            assert actual == expected, (message, expected, actual)
    return sum(map(len, _CASES.values()))


def first_turns() -> list[int]:
    """功能名：复演三批另写的首轮分路样本。
    适用条件：固定两条知识，日历和工作位置留空，各句新建独立会话。
    子功能：逐项区分转题、不触发、日历为空、工作未绑定与实际交付联想。
    不适用条件：不把同批修订后复跑当作首次盲测，不检查生成回答。
    """
    engine = _store(1, None)
    bill = Note(
        "bill", "library", "method", "出差报销", "保留票据", _EVENT, _AT, "expense"
    )
    engine.submit(
        (Change("add", note=bill),),
        expected=engine.store.read().head,
        known=_AT,
        token="add",
    )
    expected = {
        "Q": ("quiet", None),
        "N": ("no_match", None),
        "W": ("unbound", "work"),
        "C": ("no_match", "calendar"),
        "A": ("suggest", "association"),
    }
    sizes = []
    for batch in _BATCHES:
        for category, group in batch.items():
            for phrase in group:
                session = TurnSession(
                    engine,
                    event=_EVENT,
                    channels=("work", "calendar", "association"),
                    authorize=lambda *_: True,
                    permit=lambda *_: True,
                )
                result = session.turn(phrase, now=_AT)
                assert (result.status, result.channel) == expected[category], phrase
                if category == "A":
                    target = "bill" if "出差" in phrase else "rain"
                    assert json.loads(result.payload)["evidence"]["targets"] == [target]
                else:
                    assert result.payload == ""
                session.close()
        sizes.append(sum(map(len, batch.values())))
    return sizes


def _store(size: int, directory: Path | None) -> Engine:
    """功能名：建立可重复的合成历史。
    适用条件：空白内存库或临时文件库，每个规模包含一条有用知识。
    子功能：同一事项提交一批原话及一条知识，使用同一时刻与唯一来源。
    不适用条件：不模拟所有条目均为知识、复杂证明图或并发写入。
    """
    store = (
        MemoryStore(_SCOPE)
        if directory is None
        else FileStore(directory, _SCOPE, create=True)
    )
    engine = Engine(store, _SCOPE, builtins())
    notes = [
        Note(
            f"n{i}",
            "diary",
            "message",
            "日常记录",
            f"合成材料{i}",
            _EVENT,
            _AT,
            f"s{i}",
        )
        for i in range(size - 1)
    ]
    notes.append(
        Note("rain", "library", "claim", "雨天", "取折叠伞", _EVENT, _AT, "weather")
    )
    engine.submit(
        tuple(Change("add", note=n) for n in notes),
        expected=store.read().head,
        token="setup",
        known=_AT,
    )
    return engine


def timings(engine: Engine, size: int) -> dict:
    """功能名：分开测首次建目录、无关消息和正向命中。
    适用条件：可信本机只读会话，不改变账本，不启用展示冷却以反复核对交付。
    子功能：首轮建目录，轮流运行二十对消息，复查全部原件和字节、分位耗时、读取及重算次数。
    不适用条件：不包含打开文件库、首次装载和模型开销，不用延迟评价回答正确率。
    """
    session = TurnSession(
        engine,
        event=_EVENT,
        channels=("work", "calendar", "association"),
        authorize=lambda *_: True,
        permit=lambda *_: True,
        cooldown=Cooldown(shown=timedelta()),
    )
    start = perf_counter()
    cold = session.turn("午饭吃面", now=_AT)
    elapsed = (perf_counter() - start) * 1000
    assert cold.status == "no_match" and session.last_cost.projected == size
    answer = {
        "store": type(engine.store).__name__,
        "size": size,
        "cold_ms": round(elapsed, 3),
        "cold_bytes": session.last_cost.input_bytes,
    }
    readings = {"idle": [], "hit": []}
    counts = {"idle": 0, "hit": 0}
    volumes = {"idle": 0, "hit": 0}
    for turn in range(20):
        for kind, message in (("idle", "午饭吃面"), ("hit", "今天要下雨，怎么办")):
            now = _AT + timedelta(seconds=turn + 1)
            start = perf_counter()
            result = session.turn(message, now=now)
            readings[kind].append((perf_counter() - start) * 1000)
            counts[kind] += session.last_cost.reads
            volumes[kind] += session.last_cost.input_bytes
            assert session.last_cost.projected == 0
            if kind == "idle":
                assert result.status == "no_match" and not result.payload
            else:
                assert result.status == "suggest" and session.last_cost.reused
                data = json.loads(result.payload)
                assert data["evidence"]["targets"] == ["rain"]
                assert data["evidence"]["known_by"] == now.isoformat()
                assert data["evidence"]["sources"][0]["body"] == "取折叠伞"
    assert counts == {"idle": 0, "hit": 40}
    assert volumes["idle"] == 0
    for kind, values in readings.items():
        answer[kind] = dict(
            median_ms=round(median(values), 3),
            p95_ms=round(sorted(values)[18], 3),
            reads=counts[kind],
            input_bytes=volumes[kind],
        )
    session.close()
    return answer


def main() -> None:
    """功能名：逐规模核对两种存储的读取行为。
    适用条件：本地源码或已安装的试测包，允许使用临时目录。
    子功能：输出意图核对数量及各组耗时，失败时终止，不传出原话。
    不适用条件：不访问真实用户目录、网络或外部模型。
    """
    print("intent_controls", controls())
    print("first_turns", first_turns())
    for size in (64, 512, 2048, 4096):
        with TemporaryDirectory() as root:
            for directory in (None, Path(root)):
                print(
                    json.dumps(
                        timings(_store(size, directory), size), ensure_ascii=False
                    )
                )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("验收须启用断言")
    main()
