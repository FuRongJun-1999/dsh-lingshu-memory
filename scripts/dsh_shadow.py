"""P5.1 合成试迁对照。仅输出别名、差异和用量，不注册工具或生成回答。"""

import hashlib
import re
from dataclasses import dataclass
from time import perf_counter_ns

from lingshu.adapters.dsh_access import current
from lingshu.dsh_mcp import ManagedChannel
from lingshu.kernel.ledger import digest
from lingshu.kernel.model import check, key, Rejected
from lingshu.plugins.catalog_records import Filing


def preview_filing(item):
    """功能名：预览旧库原件的检索编目。适用条件：宿主已隔离可查原件。
    子功能：只读显式标签、别名和独占一行的功能名，冲突或超限交回核对。
    不适用条件：不认定身份，不把整组标签、会话或未审原件自动写入工作台。
    """
    check(
        type(item) is dict
        and type(item.get("frontmatter")) is dict
        and type(item.get("content")) is str,
        "filing",
    )
    meta = item["frontmatter"]
    tags = meta.get("tags", [])
    check(type(tags) is list and all(type(t) is str for t in tags), "filing")
    values = {"用途": [], "身份": [], "功能名": []}
    for tag in tags:
        match = re.fullmatch(r"(用途|身份|功能名)[:：](.*)", tag)
        if match:
            values[match[1]].append(match[2].strip())
    for line in item["content"].splitlines():
        match = re.fullmatch(r"#{0,6}\s*功能名\s*[:：](.*)", line.strip())
        if match:
            values["功能名"].append(match[1].strip())
    for group in values.values():
        check(all(group), "filing")
    check(len(set(values["身份"])) <= 1 and len(set(values["功能名"])) <= 1, "filing")
    return Filing.from_data(
        {
            "purposes": list(dict.fromkeys(values["用途"])),
            "identity": next(iter(values["身份"]), ""),
            "function_name": next(iter(values["功能名"]), ""),
            "aliases": meta.get("aliases", []),
        }
    )


@dataclass(frozen=True)
class Mapping:
    """独立复核的合成清单。alias 同时是旧引擎中唯一的测试编号。"""

    alias: str
    account: str
    scope: str
    target: str | None
    reference: str | None
    body_sha256: str
    status: str
    legacy_sha256: str | None = None
    edition_sha256: str | None = None


@dataclass(frozen=True)
class Case:
    """封存的查阅任务。expected 仅用于判分，不能拿来筛候选。"""

    label: str
    account: str
    subject: str
    session: str
    revision: int
    query: str
    expected: frozenset[str]
    critical: frozenset[str]
    k: int = 5
    legacy_min_results: int = 1
    indexed: bool = False
    verify_structure: bool = False


def _plan(case, rows, grant):
    """功能名：双端读前限定。适用条件：合成映射、独立预期、实时授权。
    子功能：按账户与范围筛选，排除撤回和依据不足，检查编号一一对应。
    不适用条件：不能从旧库密级推导名单或自动裁定条件真假。
    """
    check(
        all(map(key, (case.label, case.account, case.subject, case.session)))
        and type(case.revision) is int
        and case.revision == grant.revision
        and type(case.query) is str
        and case.query.strip()
        and len(case.query) <= 128
        and type(case.k) is int
        and 1 <= case.k <= 128
        and type(case.legacy_min_results) is int
        and type(case.indexed) is bool
        and type(case.verify_structure) is bool
        and case.legacy_min_results in (0, 1)
        and type(case.expected) is frozenset
        and type(case.critical) is frozenset
        and case.critical <= case.expected
        and len(case.critical) <= case.k
        and 0 < len(rows) <= 128,
        "case",
    )
    pool, excluded = {}, {}
    scopes = {*grant.scopes, "session:" + case.session}
    targets, refs = set(), set()
    for row in rows:
        alias = row.alias
        check(
            key(alias)
            and alias not in pool
            and alias not in excluded
            and key(row.account)
            and row.status
            in (
                "VERIFIED",
                "AUTH_EXCLUDED",
                "UNVERIFIED",
                "WITHDRAWN",
                "EXPIRED",
                "CONDITION_MISMATCH",
            )
            and re.fullmatch(r"[0-9a-f]{64}", row.body_sha256),
            "mapping",
        )
        if row.target is not None:
            target = (row.account, row.scope, row.target)
            check(key(row.target) and target not in targets, "mapping")
            targets.add(target)
        if row.reference is not None:
            check(key(row.reference) and row.reference not in refs, "mapping")
            refs.add(row.reference)
        if row.account != case.account or row.scope not in scopes:
            excluded[alias] = "AUTH_EXCLUDED"
        elif row.target in grant.withdrawn.get(row.scope, ()):
            excluded[alias] = "WITHDRAWN"
        elif row.status != "VERIFIED":
            excluded[alias] = row.status
        elif row.target is None or row.reference is None:
            excluded[alias] = "MAPPING_MISSING"
        else:
            if case.verify_structure:
                check(
                    all(
                        type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value)
                        for value in (row.legacy_sha256, row.edition_sha256)
                    ),
                    "missing_baseline",
                )
            else:
                check(
                    row.legacy_sha256 is row.edition_sha256 is None, "unused_baseline"
                )
            pool[alias] = row
    check(case.expected <= (pool.keys() | excluded.keys()), "unknown_expected")
    return pool, excluded


def _measure(hits, index, k):
    """功能名：逐条比原文。适用条件：已限域的完整结果。子功能：拒绝未知或重复引用，计量正文。不适用条件：字节数不表示模型令牌。"""
    order = []
    changed = []
    sizes = []
    for ref, body in hits:
        check(ref in index and type(body) is str, "outside_pool")
        row = index[ref]
        check(row.alias not in order, "duplicate")
        order.append(row.alias)
        data = body.encode()
        sizes.append(len(data))
        if hashlib.sha256(data).hexdigest() != row.body_sha256:
            changed.append(row.alias)
    return dict(
        order=order, changed=changed, bytes=sum(sizes), top_bytes=sum(sizes[:k])
    )


def _inventory(pool, contents, *, legacy):
    """功能名：核对整批授权原件。适用条件：已冻结的映射和逐条回读结果。
    子功能：逐项区分缺件、正文变化和外部引用错配，返回合成别名。
    不适用条件：不判断旧知识资格，不担保映射之外的记录。
    """
    missing, changed, mismatched, drift = [], [], [], []
    for alias, row in sorted(pool.items()):
        item = contents.get(alias if legacy else (row.scope, row.target))
        if item is None:
            missing.append(alias)
            continue
        ref, body, structure = item
        if ref != (alias if legacy else row.reference):
            mismatched.append(alias)
        if body != row.body_sha256:
            changed.append(alias)
        expected = row.legacy_sha256 if legacy else row.edition_sha256
        if expected is not None and expected != structure:
            drift.append(alias)
    return dict(
        checked=len(pool) - len(missing),
        missing=missing,
        changed=changed,
        reference_mismatch=mismatched,
        structure_changed=drift,
    )


def _legacy(reader, case, pool, recheck):
    """功能名：旧侧检索。适用条件：可信宿主提供已隔离、冻结、只读的合成旧库。
    子功能：先检查身份及整个分片的编号上界，禁用查询记录和模型裁决。
    不适用条件：拒绝含额外候选的库，禁止在用户工作库上运行。
    """
    p = reader.principal
    check(
        (p.tenant, p.actor, p.session) == (case.account, case.subject, case.session)
        and p.can_admin is False
        and p.can_write is False,
        "legacy_binding",
    )
    nodes = frozenset(reader.index["nodes"])
    check(nodes <= pool.keys(), "legacy_scope")
    contents = {}
    for alias in sorted(nodes):
        item = reader.get(alias)
        recheck()
        check(nodes == reader.index["nodes"].keys(), "legacy_scope")
        if item is not None:
            check(item["id"] == alias, "legacy_incomplete")
            if case.verify_structure:
                check(type(item.get("frontmatter")) is dict, "legacy_incomplete")
            contents[alias] = (
                alias,
                hashlib.sha256(item["content"].encode()).hexdigest(),
                digest(item["frontmatter"]) if case.verify_structure else None,
            )
    inventory = _inventory(pool, contents, legacy=True)
    if not nodes:
        return dict(
            _measure((), pool, case.k), elapsed_ns=0, pages=0, unmapped=sorted(pool)
        ), inventory
    start = perf_counter_ns()
    hits, meta = reader.search(
        case.query,
        k=len(pool) + 1,
        record=False,
        judge=False,
        min_results=case.legacy_min_results,
    )
    elapsed = perf_counter_ns() - start
    check(
        nodes == reader.index["nodes"].keys()
        and not meta.get("truncated")
        and meta["pre_cap"] <= meta["cap"],
        "legacy_incomplete",
    )
    result = _measure(
        ((item[0]["id"], item[0]["content"]) for item in hits),
        {key: pool[key] for key in nodes},
        case.k,
    )
    return dict(
        result, elapsed_ns=elapsed, pages=1, unmapped=sorted(pool.keys() - nodes)
    ), inventory


def _shadow(home, case, pool, stamp):
    """功能名：新版影子调阅。适用条件：已限定的当前授权。子功能：专用通道取完全部分页，核对授权摘要与原件。不适用条件：无答复、回写或激活路径。"""
    selection = {}
    for row in pool.values():
        selection.setdefault(row.scope, set()).add(row.target)
    reader = ManagedChannel(
        home,
        case.session,
        case.account,
        case.subject,
        selection=selection,
        indexed=case.indexed,
    )
    check(reader.access.stamp == stamp, "stale_access")
    name, args = "memory_read", {"query": case.query}
    pages = 0
    hits = []
    start = perf_counter_ns()
    while True:
        page = reader.call(name, args, inventory=pages == 0)
        check(
            page["access_stamp"] == stamp and page["use"] == "reference_only",
            "stale_access",
        )
        if pages == 0:
            originals = page["inventory"]
            inventory = _inventory(pool, originals, legacy=False)
            index = {}
            for row in pool.values():
                item = originals.get((row.scope, row.target))
                if item is not None:
                    check(item[0] not in index, "duplicate")
                    index[item[0]] = row
        pages += 1
        hits.extend((item["id"], item["content"]) for item in page["hits"])
        if not page["truncated"]:
            break
        check(len(page["hits"]) == 5 and len(hits) < len(pool), "pagination")
        name, args = "memory_next", {"cursor": page["cursor"]}
    elapsed = perf_counter_ns() - start
    result = _measure(hits, index, case.k)
    return dict(result, elapsed_ns=elapsed, pages=pages), inventory


def _report(case, excluded, legacy, shadow, old_inventory, new_inventory):
    """功能名：独立三方对照。适用条件：两边完整检索结束。
    子功能：先看集合与原件，再查首屏遗漏。两边同错也要保留。
    不适用条件：不将名次差异解释成记忆丢失。
    """
    expected = case.expected
    incomplete = "MAPPING_MISSING" in excluded.values() or any(
        side["missing"] or side["changed"] or side["reference_mismatch"]
        for side in (old_inventory, new_inventory)
    )
    structure = "NOT_CHECKED"
    if case.verify_structure:
        drift = old_inventory["structure_changed"] or new_inventory["structure_changed"]
        structure = "HOLD" if incomplete or drift else "MATCH"
    blocked = bool(expected.intersection(excluded))
    for side in (legacy, shadow):
        full = set(side["order"])
        side["missing"] = sorted(expected - full)
        side["extra"] = sorted(full - expected)
        side["RANK_TRUNCATED"] = sorted(
            (full & expected) - set(side["order"][: case.k])
        )
        side["critical_missing"] = sorted(case.critical - set(side["order"][: case.k]))
        if full != expected or side["changed"] or side["critical_missing"]:
            blocked = True
    a, b = legacy["order"], shadow["order"]
    reasons = dict(excluded)
    for alias in sorted(expected.union(a, b, legacy["unmapped"]) - excluded.keys()):
        if alias in legacy["unmapped"]:
            reasons[alias] = "MAPPING_MISSING"
        elif alias in legacy["changed"] or alias in shadow["changed"]:
            reasons[alias] = "BODY_MISMATCH"
        elif alias not in expected:
            reasons[alias] = (
                "BOTH_EXTRA"
                if alias in a and alias in b
                else "LEGACY_EXTRA"
                if alias in a
                else "NEW_EXTRA"
            )
        elif alias in a and alias in b:
            reasons[alias] = "MATCH"
        else:
            reasons[alias] = "UNEXPLAINED"
    return dict(
        label=case.label,
        account=case.account,
        subject=case.subject,
        session=case.session,
        revision=case.revision,
        legacy_min_results=case.legacy_min_results,
        indexed=case.indexed,
        expected=sorted(expected),
        critical=sorted(case.critical),
        k=case.k,
        legacy=legacy,
        shadow=shadow,
        differences=reasons,
        rank_changes=sorted(i for i in set(a) & set(b) if a.index(i) != b.index(i)),
        inventory=dict(
            legacy=old_inventory,
            shadow=new_inventory,
            verdict="HOLD" if incomplete else "MATCH",
        ),
        query_verdict="HOLD" if blocked else "MATCH",
        structure_verdict=structure,
        verdict="HOLD" if blocked or incomplete or structure == "HOLD" else "MATCH",
    )


def compare(home, case, rows, open_legacy):
    """功能名：执行一轮只读影子对照。适用条件：专用账户目录和只读合成分片工厂。
    子功能：仅向工厂传允许的编号，复核每段的授权，错误不带查询或原文。
    不适用条件：不认证宿主，不接生产资料，不让影子结果进入模型上下文。
    """

    def grant():
        """功能名：重查资格。适用条件：同一任务。子功能：只取当前表。不适用条件：不回退旧授权。"""
        return current(home, case.account, case.subject, case.session)

    def recheck():
        """功能名：核权。适用条件：同轮对照。子功能：授权变化即停止。不适用条件：不跨轮延用。"""
        check(grant().stamp == access.stamp, "stale_access")

    access = grant()
    pool, excluded = _plan(case, rows, access)
    try:
        reader = open_legacy(frozenset(pool))
        recheck()
        legacy, old_inventory = _legacy(reader, case, pool, recheck)
        recheck()
        shadow, new_inventory = _shadow(home, case, pool, access.stamp)
        report = _report(case, excluded, legacy, shadow, old_inventory, new_inventory)
        recheck()
        return report
    except Exception as exc:
        reason = (
            str(exc)
            if isinstance(exc, Rejected)
            and str(exc)
            in (
                "outside_pool",
                "duplicate",
                "legacy_binding",
                "legacy_scope",
                "legacy_incomplete",
                "pagination",
                "stale_access",
                "stale_cursor",
                "stale_snapshot",
            )
            else "comparison_unavailable"
        )
        raise Rejected(reason) from None
