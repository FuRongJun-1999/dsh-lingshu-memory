"""区分人格自带位置、用户事项和人类已核实的选择。"""
from __future__ import annotations

from ..kernel import Rejected
from ..kernel.ledger import digest
from ..kernel.model import check

BUILTINS = ("待整理", "人物", "共同经验", "自我")


def builtin(d, name, private):
    """功能名：取得人格的默认收件位置。适用条件：助手没有指定事项。
    子功能：以人格、用途和私有聊天区分编号，保留用户的同名事项。不适用条件：不按显示名称认领旧目录。
    """
    serial = 0
    while True:
        ident = "matter." + digest([d.view.scope.owner, "builtin", name, private, serial])[:32]
        row = d.matters.get(ident)
        if not row:
            check(d.book.current("matter", ident) is None, "matter_missing")
            row = dict(name=name, aliases=[], archived=False, parent=None, private=private, system=name)
            d.matters[ident] = row
            d.book.put("matter", ident, row)
            break
        if row.get("system") == name and row.get("private") == private and not d.inactive(ident):
            break
        serial += 1
    d.book.pin("destination", ident, digest(row))
    return ident


def permitted(d, params, candidates):
    """功能名：逐项检查候选。适用条件：多个有效同名位置。
    子功能：保留可用的本人位置、共有位置和声明协作后的候选。不适用条件：不替助手编造协作原因。
    """
    visible = []
    for ident in sorted(candidates):
        try:
            d.collaborate(params, matters=[ident])
        except Rejected as error:
            if str(error) != "collaboration":
                raise
        else:
            visible.append(ident)
    return visible


def choose(d, item, name, private, candidates, params, related):
    """功能名：同名去向点选。适用条件：用户明确要求按名称保存且存在歧义。
    子功能：只在同一聊天、名称与可选集合保持一致时沿用本人的选择。不适用条件：不让过期选择覆盖授权变化。
    """
    from .work_catalog import normalized

    options = permitted(d, params, candidates)
    check(len(options) <= 99, "matter_ambiguous")
    identity = digest([d.who.sid if d.who else None, normalized(name), private])
    seen = digest([(k, d.matters[k]) for k in options])
    last = d.book.get("matter_selection", identity)
    if d.selection is not None:
        if d.selection == "separate":
            dest = d.lookup(name, create=True, rid=item, private=private, explicit=True)
            seen = digest([(k, d.matters[k]) for k in sorted([*options, dest])])
        else:
            check(d.selection in options and d.selection not in related, "stale_snapshot")
            dest = d.selection
        d.book.put("matter_selection", identity, dict(target=dest, options=seen))
        return dest
    if last and last.get("options") == seen and last.get("target") in options:
        return last["target"]
    for other in related:
        d.lookup(other, private=private)
    for ident in options:
        if ident in related:
            continue
        d.lookup(ident, private=private)
        d.book.choices.append(dict(id=ident, label=d.path(ident) + " · " + ident[-6:]))
    d.book.choices.append(dict(id="separate", label="另建独立事项「" + name + "」"))
    d.book.pin("candidates", item, digest(d.book.choices))
    d.book.preview.append("有同名事项，请选择保存位置。可以另建，原有资料不会移动。")
    return None
