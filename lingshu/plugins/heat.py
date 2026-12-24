"""持有人使用热度。只在既有可见窗口内调序，永不产生新的事实或授权。"""

from collections import defaultdict
from datetime import timedelta

from ..kernel import Query
from ..kernel.ledger import canonical, digest
from ..kernel.model import check, control_kind, key, parse_time
from .catalog import checked
from .importance import assess, message_floor
from .matching import MATCH_MODES, clean

CAPACITY = 256
KEEP = timedelta(days=90)
BURST = 600
WEIGHT = {
    "exact": 0.5,
    "open": 1.0,
    "mention": 1.5,
    "associate": 0.1,
    "used": 3.0,
    "wrong": -2.0,
}
OUTCOMES = {"miss", "review", "found", "limited", "ambiguous", "direct"}
DAYS = (0, 1, 3, 7, 14, 30)


def recipe(raw):
    """功能名：固定一次主动搜索的条件。
    适用条件：持有人在当前视图输入了非空搜索词。
    子功能：保留筛选条件、模式、原排序、预算，规范化无顺序的多选项。
    不适用条件：不接受历史回看、人物授权或待执行指令。
    """
    check(
        type(raw) is dict
        and set(raw) == {"phrase", "filters", "limit", "bytes", "mode", "order"},
        "heat_query",
    )
    check(
        raw["mode"] in MATCH_MODES and raw["order"] in ("all", "verified", "attention"),
        "heat_query",
    )
    q = Query(raw["phrase"], raw["limit"], raw["bytes"])
    check(bool(clean(q.phrase)), "heat_query")
    fields = checked(raw["filters"])
    for side in ("include", "exclude"):
        fields[side] = {name: sorted(items) for name, items in fields[side].items()}
    fields["all"].sort()
    result = {**raw, "filters": fields}
    check(len(canonical(result).encode("utf8")) <= 12288, "heat_query")
    return result


def context(query):
    """功能名：标识搜索需求。
    适用条件：筛选条件已经过核对。
    子功能：同词同筛选合并频次，允许改变排序、模式和预算。
    不适用条件：不将同词异事项合为同一反馈。
    """
    return digest([clean(query["phrase"]), query["filters"]]) if query else None


def audience(view):
    """功能名：限制使用记录的可见范围。
    适用条件：当前持有人已绑定工作区。
    子功能：精确匹配启用的部件与种类。
    不适用条件：不把不同部件组合的历史互相转借。
    """
    return digest(sorted(view.enabled))


def validate(rows):
    """功能名：检查整份使用记录。
    适用条件：读取或准备保存一份独立热层。
    子功能：核对标识、条件、结果、时间与反馈上限。
    不适用条件：不证明搜索结果仍然可用。
    """
    check(type(rows) is list and len(rows) <= CAPACITY, "heat_data")
    seen = set()
    for row in rows:
        check(
            type(row) is dict
            and set(row)
            == {"id", "at", "parts", "query", "result", "marks", "unresolved"},
            "heat_data",
        )
        check(
            key(row["id"])
            and row["id"] not in seen
            and key(row["parts"])
            and type(row["unresolved"]) is bool,
            "heat_data",
        )
        seen.add(row["id"])
        at = parse_time(row["at"])
        check(
            type(row["result"]) is str
            and row["result"] in OUTCOMES
            and type(row["marks"]) is dict
            and len(row["marks"]) <= 16,
            "heat_data",
        )
        if row["result"] == "direct":
            check(row["query"] is None and len(row["marks"]) == 1, "heat_data")
        else:
            check(recipe(row["query"]) == row["query"], "heat_data")
        for target, mark in row["marks"].items():
            check(
                key(target)
                and type(mark) is dict
                and set(mark) == {"kind", "at", "importance"}
                and type(mark["kind"]) is str
                and mark["kind"] in WEIGHT
                and at <= parse_time(mark["at"])
                and (
                    mark["importance"] is None
                    or type(mark["importance"]) in (int, float)
                    and 0 <= mark["importance"] <= 1
                ),
                "heat_data",
            )


def visible(view, rows, now):
    """功能名：只取当前仍有资格使用的记录。
    适用条件：当前时点的完整视图。
    子功能：按原件版本、范围、保存期和时间检查，失效时整次使用退出展示。
    不适用条件：不追随换版，不凭热度补回争议或不可读材料。
    """
    part = audience(view)
    usable = view.readable()
    return [
        row
        for row in rows
        if row["parts"] == part
        and timedelta(0) <= now - parse_time(row["at"]) < KEEP
        and row["marks"].keys() <= usable
        and all(parse_time(m["at"]) <= now for m in row["marks"].values())
    ]


def classify(result, query, view):
    """功能名：区分未找到、检索受限和待核。
    适用条件：当前查询已有服务器侧返回结果。
    子功能：优先保留预算不足、消歧和部件故障，再看实际可用情况。
    不适用条件：查询失败不证明知识缺失，找到原件也不代表问题解决。
    """
    if result["ambiguous"]:
        return "ambiguous"
    includes = query["filters"]["include"]
    excludes = query["filters"]["exclude"]
    parts, kinds = set(includes.get("part", ())), set(includes.get("kind", ()))
    search_scope = {
        (p, k)
        for p, k in view.enabled
        if not control_kind(p, k)
        and (not parts or p in parts)
        and (not kinds or k in kinds)
        and p not in excludes.get("part", ())
        and k not in excludes.get("kind", ())
    }
    if (
        not search_scope
        or not parts <= {p for p, _ in search_scope}
        or not kinds <= {k for _, k in search_scope}
        or not query["limit"]
        or not query["bytes"]
        or any(
            result[k] for k in ("failed", "omitted", "review_limited", "review_outside")
        )
    ):
        return "limited"
    if any(f["readable"] for f in result["flags"].values()):
        return "found"
    return (
        "review" if result["matched"] or result["ids"] or result["disputed"] else "miss"
    )


def signal(view, target, kind, now):
    """功能名：记录一项真实使用行为。
    适用条件：入口已验证目标和使用来源，目标仍可读。
    子功能：保存反馈当时的印象下界与重建收益参考值，仅供回顾，不参与热度。
    不适用条件：不把缺失情绪视为强烈情绪，不把自报复用升级为独立验证。
    """
    check(
        key(target)
        and target in view.readable()
        and type(kind) is str
        and kind in WEIGHT,
        "heat_target",
    )
    n = view.live[target]
    floor = message_floor(view, target)
    importance = None if floor is None else floor / 100
    c = n.cost
    if None not in (c.rebuild, c.verify, c.chance):
        minutes = max(0, c.chance * (c.rebuild - c.verify) - c.maintenance)
        importance = max(importance or 0, minutes / (60 + minutes))
    return {
        "at": now.isoformat(),
        "kind": kind,
        "importance": None if importance is None else round(importance, 5),
    }


def _buckets(rows, query):
    """功能名：合并短时间内的重复使用。
    适用条件：已按当前范围过滤，若调整搜索顺序则传入该次需求。
    子功能：同一原件每十分钟最多计一个最强正向信号，错配只在原条件下扣分。
    不适用条件：不向其他问题扩散负反馈，也不因页面刷新额外增加热度。
    """
    group = defaultdict(dict)
    demand = context(query)
    decisions = {}
    if demand is not None:
        for row in rows:
            if context(row["query"]) != demand:
                continue
            for k, m in row["marks"].items():
                if m["kind"] in ("wrong", "used"):
                    t = parse_time(m["at"])
                    if k not in decisions or t >= decisions[k][0]:
                        decisions[k] = (t, m["kind"])
    for row in rows:
        same = demand is not None and context(row["query"]) == demand
        for k, m in row["marks"].items():
            when = parse_time(m["at"])
            kind = m["kind"]
            blocked = k in decisions and decisions[k][1] == "wrong"
            if (kind == "wrong" and (not same or not blocked)) or (
                kind != "wrong" and blocked
            ):
                continue
            bucket = (int(when.timestamp()) // BURST, kind == "wrong")
            old = group[k].get(bucket)
            if not old or (abs(WEIGHT[kind]), when) >= (
                abs(WEIGHT[old["kind"]]),
                parse_time(old["at"]),
            ):
                group[k][bucket] = {**m, "start": row["at"]}
    return {k: tuple(b.values()) for k, b in group.items()}


def _level(marks, now):
    """功能名：计算多时间尺度的当前热度。
    适用条件：同一原件的使用已按时间去重。
    子功能：只按触达类型和时间，以半小时、三天、三十天分别衰减，联想累计有上限，九十天后退出。
    不适用条件：不改变原件重要度，冷却不撤回原件。
    """
    net = weak = 0.0
    for m in marks:
        seconds = (now - parse_time(m["at"])).total_seconds()
        if (
            not 0 <= seconds < KEEP.total_seconds()
            or now - parse_time(m.get("start", m["at"])) >= KEEP
        ):
            continue
        kind = m["kind"]
        value = WEIGHT[kind] * (
            0.5 * 2 ** (-seconds / 1800)
            + 0.32 * 2 ** (-seconds / (259200))
            + 0.18 * 2 ** (-seconds / (2592000))
        )
        if kind == "associate":
            weak += value
        else:
            net += value
    x = net + min(0.1, weak)
    return x / (abs(x) + 2)


def bounded(segment):
    """功能名：限制热门条目集体挤占原来的结果。
    适用条件：连续的可移动区间内，输入原顺序、调后分数和是否被明确降权。
    子功能：第 j 位先看原第 j−1 位是否仍待展示，否则取最高分的剩余项。
    不适用条件：同问题明确错配的原件放弃这一名次保护，不能跨越固定项。
    """
    priority = iter(sorted(segment, key=lambda r: -r[1]))
    seen = set()
    for j in range(len(segment)):
        if j:
            k, _, negative = segment[j - 1]
            if not negative and k not in seen:
                seen.add(k)
                yield k
                continue
        for k, _, _ in priority:
            if k not in seen:
                seen.add(k)
                yield k
                break


def rank(view, rows, query, ordered, hits, now):
    """功能名：只在当前已取回的候选中使用热度。
    适用条件：基础检索已完成授权、筛选、预算、去重和争议分组。
    子功能：以原始次序为基准，限制调整幅度，固定职责、准确标题和待核材料。
    不适用条件：不突破基础窗口，不改变分数和证据资格，不覆盖人工关注排序。
    """
    if query["order"] == "attention":
        return ordered, {}
    heat = _buckets(rows, query)
    lookup = {h.document.id: h for h in hits}
    output = []
    movable = []
    info = {}

    def flush():
        """功能名：对可移动的连续片段排序。
        适用条件：片段中每个版本均已获准。
        子功能：同分维持原顺序，未明确降权的条目最多退一位。
        不适用条件：不跨过保护边界。
        """
        output.extend(bounded(movable))
        movable.clear()

    usable = view.readable()
    for k in ordered:
        h = lookup[k]
        n = view.live.get(k)
        if (
            k not in usable
            or n is None
            or h.use != "ready"
            or k in view.disputes
            or n.role == "duty"
            or clean(n.title) == clean(query["phrase"])
        ):
            flush()
            output.append(k)
            continue
        level = _level(heat.get(k, ()), now)
        if abs(level) < 0.025:
            level = 0.0
        factor = 1 + level * 0.30
        movable.append((k, h.score * factor, level < 0))
        if level:
            info[k] = {"level": round(level, 5), "factor": round(factor, 5)}
    flush()
    places = {k: i for i, k in enumerate(output, 1)}
    for j, k in enumerate(ordered, 1):
        if k in info:
            info[k].update(before=j, after=places[k])
    return output, info


def report(view, rows, now):
    """功能名：汇总最近、常用、仍未解决的需求和活跃原件。
    适用条件：只使用当前可见的使用记录。
    子功能：按相同需求归并，重查原件，分开展示事项内等级、近七日实际使用与无新使用时的衰减估计。
    不适用条件：排除未完成检索，不把用户没有反馈计为未解决。
    """
    searches = []
    grouped = defaultdict(list)
    for r in reversed(rows):
        if not r["query"]:
            continue
        result = r["result"]
        if r["unresolved"]:
            result = "unsolved"
        elif any(m["kind"] == "used" for m in r["marks"].values()):
            result = "solved"
        item = {"id": r["id"], "at": r["at"], "query": r["query"], "result": result}
        searches.append(item)
        grouped[context(r["query"])].append(item)
    frequent = []
    gaps = []
    for entries in grouped.values():
        if len(entries) < 2:
            continue
        frequent.append({**entries[0], "count": len(entries)})
        missed = 0
        for item in entries:
            if item["result"] == "solved":
                break
            if item["result"] in ("unsolved", "miss"):
                missed += 1
        if missed >= 2:
            gaps.append({**entries[0], "count": missed})
    frequent.sort(key=lambda r: -r["count"])
    gaps.sort(key=lambda r: -r["count"])
    grades = {}
    active = []
    for k, marks in _buckets(rows, None).items():
        level = _level(marks, now)
        latest = max(marks, key=lambda m: parse_time(m["at"]))
        bins = [0] * 7
        for m in marks:
            days = (now.date() - parse_time(m["at"]).astimezone(now.tzinfo).date()).days
            if 0 <= days < 7:
                bins[6 - days] += 1
        active.append(
            {
                "id": k,
                "at": latest["at"],
                "kind": latest["kind"],
                "uses": len(marks),
                "importance": latest["importance"],
                "level": round(level, 5),
                "layer": "hot" if level >= 0.5 else "warm" if level >= 0.06 else "cool",
                "counts": bins,
                "forecast": [
                    round(_level(marks, now + timedelta(days=d)), 5) for d in DAYS
                ],
            }
        )
    active.sort(key=lambda r: (-r["level"], r["id"]))
    for item in active[:60]:
        k = item["id"]
        event = view.live[k].event
        if event not in grades:
            grades[event] = assess(view, event)
        value = grades[event].get(k)
        item["grade"] = value.grade if value else "unknown"
    return {
        "recent": searches,
        "frequent": frequent[:12],
        "gaps": gaps[:24],
        "active": active[:60],
        "days": list(DAYS),
    }
