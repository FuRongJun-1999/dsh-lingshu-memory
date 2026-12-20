"""The owner's filing and reusable search commands. No browser or disk storage."""

from __future__ import annotations

from dataclasses import asdict

from ..kernel import Change, Query
from ..kernel.ledger import canonical, sequence
from ..kernel.model import check, key, keys
from .catalog import checked
from .catalog_records import (
    Files,
    Filing,
    annotation,
    check_headings,
    decode,
    file_change,
)
from .contact_records import short
from .matching import clean
from .search import MATCH_MODES


def _recipe(raw):
    """功能名：核对可保存的检索条件。
    适用条件：持有人同时提供过滤条件、词句、模式、次序和历史开关。
    子功能：按查询与目录规则校验，拒绝全空搜索，检查规范化结果的字符上限。
    不适用条件：不执行检索，不能把未知的模式换成默认值。
    """
    check(
        type(raw) is dict
        and set(raw) == {"filters", "phrase", "mode", "order", "history"}
        and raw["mode"] in MATCH_MODES
        and raw["order"] in ("all", "verified", "attention"),
        "filters",
    )
    query = Query(raw["phrase"], inspect=raw["order"] == "all", history=raw["history"])
    filters = checked(raw["filters"])
    check(
        query.phrase
        or filters["include"]
        or filters["exclude"]
        or "since" in filters
        or "through" in filters,
        "empty_search",
    )
    result = {**raw, "filters": filters}
    check(len(canonical(result)) <= 14000, "filters")
    return result


def saved(view):
    """功能名：列出当前可复用的常用搜索。
    适用条件：给定持有人视图和本次启用的部件。
    子功能：从未归档的有效控制记录还原语句，只保留部件集合与本次相同的保存项。
    不适用条件：不恢复停用范围，不表示旧结果今天仍然可读。
    """
    current = {p for p, _ in view.enabled}
    result = []
    for row in view.controls:
        n = row.note
        if (
            (n.part, n.kind) != ("library", "saved_search")
            or row.archived
            or row.state != "live"
        ):
            continue
        data = decode(view.scope, row)
        check(type(data) is dict and set(data) == {"parts", "recipe"}, "filters")
        parts = sequence(data["parts"])
        check(keys(parts) and "library" in parts and short(n.title, 48), "filters")
        if set(parts) == current:
            result.append({"id": n.id, "name": n.title, **_recipe(data["recipe"])})
    return result


def _edit(view, token, data, log):
    """功能名：依持有人指令生成一项目录变更。
    适用条件：已有提交前视图、原账本、操作令牌和明确动作。
    子功能：重编时核对原件及分类编号，保存搜索时检查名称和范围，撤下时只处理可见的保存项。
    不适用条件：不自行提交，不修改原件，不把移除搜索解释为撤回其中的记忆。
    """
    check(type(data) is dict and "action" in data, "request")
    action = data["action"]
    if action == "refile":
        check(set(data) == {"action", "id", "filing"}, "request")
        k = data["id"]
        check(
            key(k) and k in view.live and not view.editions[k].archived,
            "missing_target",
        )
        files = Files(view, only=k)
        entry = Filing.from_data(data["filing"])
        check_headings(log, entry)
        check(entry != files.items.get(k, Filing()), "filing_unchanged")
        return file_change(
            view.scope, token, view.live[k], entry, prior=files.previous.get(k)
        )
    check(("library", "saved_search") in view.enabled, "unavailable")
    if action == "forget":
        check(
            set(data) == {"action", "id"}
            and key(data["id"])
            and any(s["id"] == data["id"] for s in saved(view)),
            "missing_target",
        )
        return Change("withdraw", data["id"])
    check(
        action == "remember"
        and set(data) == {"action", "name", "recipe"}
        and short(data["name"], 48),
        "request",
    )
    name = data["name"]
    check(all(clean(s["name"]) != clean(name) for s in saved(view)), "search_name")
    recipe = _recipe(data["recipe"])
    parts = sorted({p for p, _ in view.enabled})
    return annotation(
        view.scope,
        token,
        "library",
        "saved_search",
        name,
        "saved_search",
        view.horizon.valid_at,
        {"parts": parts, "recipe": recipe},
    )


def edit(engine, *, token, data, now, expected):
    """功能名：原子提交编目或常用搜索变更。
    适用条件：持有人提供预期账本版本、令牌、请求和登记时间。
    子功能：由内核复原提交前状态，重建变更，再由存储端核对整批内容并交付回执。
    不适用条件：不把同一令牌视为相同意图，不向查询者返回重试用的历史。
    """
    return asdict(
        engine.submit_edit(
            lambda base: (_edit(base.view, token, data, base.ledger),),
            expected=expected,
            token=token,
            known=now,
        )
    )
