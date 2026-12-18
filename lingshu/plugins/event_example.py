"""仅供示例工作台按步骤载入的合成出行。"""

from datetime import timedelta

from ..kernel import Change, Note
from ..kernel.ledger import digest
from ..kernel.model import check, key
from .catalog_records import annotation
from .event_links import KIND

EVENT = "周末看展"
ANCHOR = "outing-meet"
PHASES = ("start", "change", "cancel")


def load_example(engine, *, expected, token, now, phase):
    """功能名：在示例空间逐段演示一场出行。
    适用条件：已经由工作台检查示例空间、时点、阶段和部件。
    子功能：放入同日两项活动、交通、票务、随行决定和两层登记关系，追加改期与取消原话。
    不适用条件：不操作正式账本，不模拟真实付款和日历确认。
    """
    check(
        engine.scope.project == "example" and key(token) and phase in PHASES, "request"
    )
    log = engine._load()
    prior = log.lookup(token)
    if prior["status"] == "committed":
        now = log.commits[prior["revision"] - 1].known
    start = now - timedelta(minutes=12)
    items = []
    if phase == "start":
        for i, (ident, title, body) in enumerate(
            (
                (ANCHOR, "明早在南门碰头", "明天上午九点在南门碰头"),
                (
                    "outing-ride",
                    "约好一起去植物展",
                    "我跟林禾约好拼车去植物展，上午九点在南门碰头",
                ),
                (
                    "outing-price",
                    "聊到门票和团子",
                    "门票三十元一张林禾说她请，团子就不带了",
                ),
                ("outing-fare", "怎么分车费", "植物展的车费对半分"),
                ("outing-ticket", "门票进展", "植物展门票已经买好了"),
                ("outing-other", "另一个展览", "摄影展门票六十元一张"),
                ("outing-print", "带上入场凭证", "出门前把入场凭证装进包里"),
                ("outing-code", "核对预约编号", "向主办方核对预约编号"),
            )
        ):
            part, kind = ("library", "goal") if i >= 6 else ("diary", "message")
            note = Note(
                ident,
                part,
                kind,
                title,
                body,
                EVENT,
                start + timedelta(seconds=45 * i),
                ident,
            )
            items.append(Change("add", note=note))
        for source, target, relation in (
            (ANCHOR, "outing-print", "contains"),
            ("outing-print", "outing-code", "requires"),
        ):
            items.append(
                annotation(
                    engine.scope,
                    digest([token, target]),
                    *KIND,
                    "事件关系",
                    EVENT,
                    now,
                    {"source": source, "target": target, "relation": relation},
                )
            )
    else:
        change = phase == "change"
        ident = "outing-" + phase
        text = "植物展改到后天上午十点集合" if change else "植物展活动取消了"
        at = now - timedelta(minutes=2 if change else 1)
        items.append(
            Change(
                "add",
                note=Note(
                    ident,
                    "diary",
                    "message",
                    "改期" if change else "取消",
                    text,
                    EVENT,
                    at,
                    ident,
                ),
            )
        )
    return engine.submit(tuple(items), expected=expected, known=now, token=token)
