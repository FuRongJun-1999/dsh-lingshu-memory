"""个人工作台的引用清单与周报。只读，不记录搜索历史或草拟的答复。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from ..kernel import Engine
from ..kernel.ledger import digest, loads
from ..kernel.model import check, keys, text
from . import verification
from .experience import Experience
from .experience_records import citation
from .rule_usage import COLD, WARM, Rules


def originals(book: Experience, selected: list) -> list[dict]:
    """功能名：按明确选择取齐本次引用的原件。
    适用条件：持有人选择本事项内一至八份当前可读的原件。
    子功能：按用户给定的顺序复用证据包装配，缺一件则不交付其余部分。
    不适用条件：自动引用候选、旧版、争议项或派生猜测。
    """
    check(
        type(selected) is list
        and selected
        and keys(tuple(selected), 8)
        and all(k in book.sources for k in selected),
        "citation",
    )
    view = book.view
    query = verification.Request(view.scope, book.event, "本次引用", view.horizon)
    raw = verification._assemble(view, query, "found", selected, [], {}, 131072)
    check(raw is not None, "citation_budget")
    rows = loads(raw)["sources"]
    check([r["id"] for r in rows] == selected, "citation")
    return rows


def attach(book: Experience, selected: list, response: str) -> dict:
    """功能名：把实际引用的来源清单附到一份答复。
    适用条件：提供答复与明确选择的原件版本。
    子功能：重新组包，输出带编号的出处、回复正文和合并后的纯文本，便于宿主显示。
    不适用条件：证明每个断言正确、推断模型内部注意力、外发消息或持久化答卷。
    """
    check(text(response, 4000), "reply")
    rows = originals(book, selected)
    refs = [citation(book.sources[row["id"]]) for row in rows]
    names = {"diary": "日记", "library": "图书馆", "contacts": "联系人"}
    lines = [
        f"[{i}] {' '.join(r['title'].split())} · {names.get(r['part'], r['part'])} · {r['id']} · 第 {r['revision']} 版 · 来源 {r['source']}"
        for i, r in enumerate(refs, 1)
    ]
    return dict(
        response=response,
        references=refs,
        rendered=response + "\n\n本次引用\n" + "\n".join(lines),
        fingerprint=digest([book.view.head, book.event, response, refs]),
    )


def week_start(now: datetime) -> datetime:
    """功能名：定位本周一零点。
    适用条件：时区由工作台时钟决定。
    子功能：周一为首日，包含当日已发生的操作。
    不适用条件：把滚动七天当成本地日历周。
    """
    return now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(
        days=now.weekday()
    )


def weekly(engine: Engine, event: str, now: datetime) -> tuple[Experience, Rules, dict]:
    """功能名：按当前可核对的历史重算本周变化。
    适用条件：同一事项、持有人和时区，保留原件和明确使用记录。
    子功能：分开人工归档与参考规则自动分层。按跨越边界次数统计，重复查询不增加读数。
    不适用条件：当期库存、后台日志、对已撤回内容的永久计数。
    """
    start = week_start(now)
    view, counts = engine.activity_view(event, start, now)
    book = Experience(view, event)
    rules = Rules(book)
    downgrades = soft = uses = 0
    for line in rules.lines.values():
        times = [t.astimezone(UTC) for t in line.times]
        uses += sum(t >= start for t in times[1:])
        for index, t in enumerate(times):
            next_use = times[index + 1] if index + 1 < len(times) else None
            for duration in (WARM, COLD):
                move = t + duration
                if start <= move <= now and (next_use is None or move < next_use):
                    if duration == WARM:
                        downgrades += 1
                    else:
                        soft += 1
    return (
        book,
        rules,
        dict(
            start=start.isoformat(),
            end=now.isoformat(),
            added=counts["added"],
            corrected=counts["corrected"],
            downgraded=downgrades,
            archived=counts["archived"] + soft,
            manual_archives=counts["archived"],
            rule_archives=soft,
            uses=uses,
        ),
    )
