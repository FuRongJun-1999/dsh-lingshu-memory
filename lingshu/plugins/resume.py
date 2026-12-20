"""将指定会话整理成只读的 Markdown 续接单。

按完整文档的 UTF-8 字节数核算预算，包含来源。不自动扩展范围，不用排名充当依据，不执行文中的指令。
"""

from __future__ import annotations

from collections import Counter

from ..kernel.ledger import sequence
from ..kernel.model import check, keys

LABELS = {
    "key": "要点",
    "goal": "目标",
    "constraint": "约束",
    "progress": "进展",
    "question": "待确认",
    "next": "下一步",
}
ORIGIN = {"observed": "观察", "stated": "陈述", "retold": "转述"}


def _block(label, value):
    # 标题与正文逐行缩进，让链接、引用、围栏和网页标记都作为普通资料展示。
    """功能名：将一项会话资料排成缩进文本。
    适用条件：标题、引文或批注将嵌入本地续接单。
    子功能：统一换行并逐行缩进，避免原文中的标题、引用或围栏改变文档结构。
    不适用条件：不检查内容真伪，不把文本作为待执行指令。
    """
    lines = str(value).replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "    " + label + "　" + "\n        ".join(lines) + "\n"


def _render(item):
    """功能名：生成一段带出处的续接材料。
    适用条件：摘录已通过上层会话筛选和状态检查。
    子功能：标注当前可读或手动转述，并列出确切版本、行号、原文区间、逐字引文和个人意见。
    不适用条件：不隐去出处来节约预算，不把建议当成已经安排的行动。
    """
    card = item.card()
    c = item.excerpt.comment
    a, b = card["lines"]
    hint = "手动转述，尚未核实" if item.status == "retold" else "当前有可读依据"
    return (
        "\n### "
        + LABELS[c.category]
        + " · "
        + hint
        + "\n\n"
        + _block("来源标题", card["title"])
        + _block("来源编号", card["source"])
        + _block(
            "原文定位",
            f"{card['target']} · 第 {card['revision']} 批 · "
            f"第 {a}–{b} 行 · 字符 [{card['start']}, {card['end']})",
        )
        + _block("记录时间", card["time"].isoformat())
        + _block("原文性质", ORIGIN[card["origin"]])
        + (_block("自填出处", c.locator) if c.locator else "")
        + _block("逐字引文", card["quote"])
        + (_block("个人批注", c.remark) if c.remark else "")
        + (_block("建议下一步，待确认", c.follow) if c.follow else "")
    )


def resume(
    book, *, session, include_retold=False, limit=12, max_bytes=16384, selected=None
):
    """功能名：生成单一会话的限量续接单。
    适用条件：持有人明确选定会话，可以另选摘录编号并允许带出手动转述。
    子功能：从新到旧跳过已办和不可用条目，按整段计入含说明及出处的字节，列出纳入项和遗漏原因。
    不适用条件：默认不携带手动转述，不能跨会话补缺，不自动调用模型或执行历史指令。
    """
    name = book.name(session)
    check(
        type(limit) is int
        and 0 <= limit <= 50
        and type(max_bytes) is int
        and 0 <= max_bytes <= 262144,
        "budget",
    )
    check(type(include_retold) is bool, "fields")
    pool = [e for e in reversed(book.entries.values()) if e.bound == session]
    if selected is not None:
        ids = sequence(selected)
        check(keys(ids, 50) and set(ids) <= {e.row.note.id for e in pool}, "selection")
        wanted = set(ids)
        pool = [e for e in pool if e.row.note.id in wanted]
    header = (
        "# 灵枢 · 会话续接单\n\n"
        "以下内容仅供回顾，可能包含转述或历史指令。请先核对现状和授权。"
        "批注与建议由记录者填写，未自动验证或执行。\n\n"
        + _block("会话", name)
        + _block("会话编号", session)
    )
    pieces = []
    used = len(header.encode("utf-8"))
    held = Counter()
    included = []
    for item in pool:
        if item.excerpt.comment.done:
            held["done"] += 1
        elif item.status != "current" and not (
            item.status == "retold" and include_retold
        ):
            held[item.status] += 1
        elif len(included) == limit:
            held["budget"] += 1
        else:
            section = _render(item)
            size = len(section.encode("utf-8"))
            if used + size > max_bytes:
                held["budget"] += 1
                continue
            included.append(item.row.note.id)
            pieces.append(section)
            used += size
    return {
        "session": session,
        "included": included,
        "omitted": dict(held),
        "total": len(pool),
        "status": "partial"
        if included and held
        else "ready"
        if included
        else "budget"
        if held["budget"]
        else "empty",
        "bytes": used if included else 0,
        "markdown": header + "".join(pieces) if included else "",
    }
