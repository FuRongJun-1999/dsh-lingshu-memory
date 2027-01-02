"""纠错、变化和可撤销的资料整理。身份与权限由调用层提供。"""

from __future__ import annotations

from dataclasses import replace

from ..kernel import Change, Note
from ..kernel.ledger import digest
from ..kernel.model import check, key, parse_time, text
from .work_catalog import Directory, strings
from .work_sources import self_pins
from .work_review import NAMES, TYPES, part
from . import work_progress, work_tasks, planning_rules, work_sharing

REVISE = ("correct", "change")
ARRANGE = (
    "reclassify",
    "split_record",
    "deduplicate",
    "expire",
    "dispute",
    "undo_correction",
)
OPERATIONS = REVISE + ARRANGE
COMMON = {"operation", "target", "reason", "cross", "version"}
TITLES = {
    "correct": "订正原记载",
    "change": "登记现实变化",
    "reclassify": "订正分类",
    "split_record": "拆出多种用途",
    "deduplicate": "归并重复资料",
    "expire": "移入过期资料",
    "dispute": "登记明确反证",
    "undo_correction": "撤销整理",
}


def original(d, params):
    """功能名：定位当前对象。适用条件：原件号、现行版号或整理回执。
    子功能：确定所属范围并核对原始作者或明确协作授权。不适用条件：不用整理编号取得其他聊天的私有资料。
    """
    request = params.get("target")
    check(key(request), "target")
    if params.get("operation") == "undo_correction":
        case = d.book.get("corrections", request, watch=True)
        check(case and not case.get("reversed"), "correction_undo")
        request = case["items"][0]
    i = d.roots.get(request, request)
    check(
        i in d.versions
        and d.allows(i, params.get("cross", False))
        and d.versions[i][-1].note.role == "normal",
        "stale_target",
    )
    check(request in (i, d.versions[i][-1].note.id), "stale_snapshot")
    return i


def incoming(d, items):
    """功能名：检查依赖原件的材料。适用条件：改版、归档和恢复之前。
    子功能：检查不可见、失效或无法解析的关联，收集跨层影响。不适用条件：不能按当前界面显示条数推定没有依赖。
    """
    check(not d.opaque, "dependency_unknown")
    seen = set(items)
    results = set()
    while True:
        parents = {i for i, deps in d.refs.items() if i not in seen and deps & seen}
        if not parents:
            break
        for i in parents:
            if i in d.versions and d.versions[i][-1].archived:
                continue
            if i in d.live and not d.valid(i):
                # 仍能确认每一版、且有读权的过时引用需要复核，不能拿它替换或删除未知依赖。
                linked = d.live[i].note
                check(linked.references and d.known_chain(linked.id) and i not in d.disputed,
                      "dependency_unknown")
                message = "有引用仍指向旧版。保留原有依据和历史，需要重新核对。"
                if message not in d.book.preview:
                    d.book.preview.append(message)
            else:
                check(i not in d.blocked and (i in d.live or i in d.facets), "dependency_unknown")
            results.add(i)
        seen.update(parents)
    return results


def freeze(d, items):
    """功能名：固定所见依赖。适用条件：已核对可见性的有效条目。
    子功能：标注类型、当前版本、归属、任务和关联，不把敏感内容拼入摘要。不适用条件：不作为事实核准。
    """
    proof = []
    for i in sorted(items):
        row = d.live.get(i) or d.facets.get(i)
        check(row, "dependency_unknown")
        tag = []
        for group in ("record", "task", "person_map", "person_slot", "contact_detail"):
            tag.append((d.book.current(group, i) or {}).get("version"))
        proof.append([i, row.note.id, tag])
    return digest(proof)


def describe(d, items):
    """功能名：显示实际受影响的材料。适用条件：预览和审批重新核对。
    子功能：列出任务、依据、关系、经历和六问。不适用条件：不替代最终确认。
    """
    grouped = {}
    for i in sorted(items):
        n = (d.live.get(i) or d.facets[i]).note
        label = {
            "schedule": "排期或验收",
            "workpoint": "工作安排",
            "self_pin": "自我六问",
            "relation": "关系",
            "experience": "经历",
            "contact_item": "人物资料",
            "person": "人物卡",
            "goal": "任务",
        }.get(n.kind, "相关记录")
        grouped[label] = grouped.get(label, 0) + 1
    if grouped:
        d.book.preview.append(
            "涉及 "
            + "、".join(k + " " + str(v) + " 项" for k, v in grouped.items())
            + "。原来的核对结果不会自动移到新内容上。"
        )
        if "任务" in grouped:
            d.book.preview.append("来源变化后，相关任务可能需要重新核对。未处理的子任务仍会阻止上级和后续任务结案。")


class Revision:
    """一次操作的原生变动与版本登记。"""

    def __init__(self, d, rid, route, now):
        """功能名：准备本批整理。适用条件：固定实例、身份、当前时间和原件。
        子功能：在内存收集全部变动。不适用条件：不直接提交数据或审批。
        """
        self.d, self.b, self.rid, self.route, self.now = d, d.book, rid, route, now
        self.changes = []
        self.before = {}
        self.created = []
        self.archived = []
        self.originals = []
        self.slot = {}

    def read(self, i, data):
        """功能名：核对原件资格。适用条件：未封存的普通日记、知识、联系人记录和任务。
        子功能：拒绝越权、错版、争议、人格及受保护的派生链。不适用条件：不修改受管证据。
        """
        d = self.d
        check(
            i in d.live
            and d.valid(i)
            and d.allows(i, data.get("cross", False))
            and d.assigned[i].area == self.route.area
            and (self.route.area != "session" or d.assigned[i].sid == self.route.sid),
            "scope",
        )
        d.collaborate(data, records=[i])
        n = d.live[i].note
        check(
            n.role == "normal"
            and not n.trial
            and not n.against
            and not n.archive_only
            and n.kind in ("claim", "message", "event", "profile", "goal")
            and "自我" not in n.tags
            and (
                (data.get("operation") in REVISE and not n.paths and n.origin in ("retold", "stated"))
                if work_sharing.secondary(n)
                else n.root and n.origin in ("stated", "observed")
            ),
            "protected",
        )
        slot = d.placement(i, watch=True)
        check(
            not d.inactive(slot["matter"])
            and not slot.get("reference_for")
            and not slot.get("conflict"),
            "stale_target",
        )
        check(not n.until or n.until > self.now, "stale_target")
        self.b.pin("edition", i, n.id)
        self.b.pin(
            "ownership",
            i,
            digest([d.matters[k] for k in [slot["matter"], *slot["related"]]]),
        )
        self.b.get("task", i, watch=True)
        self.originals.append(i)
        self.before[i] = slot
        self.slot[i] = dict(slot, correction=self.rid)
        return n

    def verify_local(self, params):
        """功能名：人工核对普通原件。适用条件：持有人在工作台查阅确定的版本并核对。
        子功能：保留全部原字段和分类，只改核对状态。列出引用影响。不适用条件：不授予独立凭据、任务验收或争议裁决。
        """
        from .catalog_records import Files, Filing, file_change

        check(
            self.d.who is None
            and self.rid.startswith("desk.review.")
            and params.keys() == {"operation", "target", "reason"}
            and text(params["reason"], 512),
            "protected",
        )
        i = original(self.d, params)
        n = self.read(i, params)
        view = self.d.view
        proof = view.proofs.get(n.id)
        check(
            n.id == params["target"]
            and not n.complete
            and n.kind != "goal"
            and not n.paths
            and n.id not in view.disputes
            and proof
            and proof.use == "incomplete"
            and not proof.objections
            and proof.belief not in ("conflict", "refuted"),
            "protected",
        )
        linked = incoming(self.d, {i})
        self.b.pin("affected", i, freeze(self.d, linked))
        self.b.preview.extend(
            [n.title, n.body, "所属事项 · " + self.d.path(self.before[i]["matter"])]
        )
        source = "直接观察" if n.origin == "observed" else "直接陈述"
        self.b.preview.extend([
            f"来源 · {source}，{n.occurred.astimezone():%Y-%m-%d %H:%M}",
            "核对依据是上面的原文，没有附加引用。当前未登记反证或争议。",
        ])
        describe(self.d, linked)
        if linked or self_pins(self.d, {i}):
            self.b.preview.append("已有引用仍指向原版本，请逐项复查。")
        updated = replace(n, id=self.rid, complete=True)
        changes = [Change("correct", n.id, updated)]
        filing = Files(view, only=n.id).items.get(n.id, Filing())
        if filing != Filing():
            changes.append(file_change(view.scope, self.rid, updated, filing))
        self.b.put("record", i, dict(self.slot[i], edition=self.rid))
        self.b.receipt.update(
            record_id=i, matter_id=self.slot[i]["matter"], edition=self.rid
        )
        return tuple(changes)

    def revise(self, i, n, params, linked):
        """功能名：订正或登记变化。适用条件：有理由、可核对的普通原件。
        子功能：订正沿原时间，变化登记生效时间与新来源。保留旧版和受影响列表。不适用条件：不重新认证旧结论。
        """
        op = params["operation"]
        change = op == "change"
        check(
            params.keys()
            <= COMMON | {"title", "content"} | ({"effective"} if change else set())
            and "content" in params
            and text(params["content"], 16000)
            and text(params.get("title", n.title), 96),
            "correction_fields",
        )
        check(
            n.kind != "goal" and not n.paths and (not n.until or n.until > self.now),
            "protected",
        )
        at = (
            (parse_time(params["effective"]) if "effective" in params else self.now)
            if change
            else n.occurred
        )
        check(
            n.occurred <= at <= self.now and (not change or n.occurred < at),
            "effective_time",
        )
        updated = replace(
            n,
            id=self.rid,
            title=params.get("title", n.title),
            body=params["content"],
            occurred=at,
            source=self.rid if change else n.source,
            tags=tuple(t for t in n.tags if not change or not t.startswith("资料标注日期 ")),
            origin="stated",
            complete=False,
        )
        check((n.title, n.body) != (updated.title, updated.body), "draft_unchanged")
        self.b.preview.extend(
            ["原文 · " + n.body, "新内容 · " + updated.title + "\n" + updated.body]
        )
        self.changes.append(Change(op, n.id, updated))
        self.b.put("record", i, dict(self.slot[i], edition=self.rid))
        self.b.receipt.update(
            record_id=i, matter_id=self.slot[i]["matter"], edition=self.rid
        )
        self.b.preview.append(
            "登记新的生效时间，原先的情况保留在过去。"
            if change
            else "沿用原发生时间，旧记载只作历史查证。"
        )
        if linked:
            self.b.preview.append(
                "关联仍指向所引用的旧版。变更后将要求重新核对，不会替换证据。"
            )

    def add(self, i, n, fields, *, separate, reference):
        """功能名：创建新用途。适用条件：改错类别或从经历拆分有明确来源的内容。
        子功能：保留相同来源、时间、事项和可见范围，任务进入原日历。不适用条件：不把同源拆分当作独立证明。
        """
        check(
            type(fields) is dict
            and fields.keys() <= {"part", "title", "content", "plan"},
            "correction_fields",
        )
        kind = fields.get("part")
        check(
            type(kind) is str
            and kind in TYPES
            and ("plan" not in fields or kind == "plan"),
            "correction_fields",
        )
        if not separate:
            check(kind != part(n), "draft_unchanged")
        title = fields.get("title", self.before[i].get("display_title", n.title))
        body = fields.get("content", n.body)
        check(
            text(title, 96)
            and text(body, 16000)
            and (not separate or {"title", "content"} <= fields.keys()),
            "correction_fields",
        )
        target = "piece." + digest([self.rid, len(self.changes)])[:40]
        data = Note(
            target,
            *TYPES[kind],
            title,
            body,
            n.event,
            n.occurred,
            n.source,
            origin="stated",
            paths=((n.id,),) if reference else (),
            complete=False,
            until=n.until,
            tags=n.tags,
        )
        self.changes.append(Change("add", note=data))
        self.created.append(target)
        old = self.before[i]
        dest = dict(
            matter=old["matter"],
            related=old["related"],
            derived_from=i,
            basis_edition=n.id,
            correction=self.rid,
            edition=target,
        )
        self.b.put("record", target, dest)
        self.b.preview.append(
            NAMES[kind] + " · " + title + "。来源与原件相同。\n" + body
        )
        if kind == "plan":
            check(planning_rules.label(title, 96) and not n.until, "plan_fields")
            args = work_progress.dated({"plan": fields.get("plan", {})}, self.now)
            self.changes.extend(
                work_progress.Update(
                    self.d, self.now, target, target, note=data, route=self.route
                ).apply(args)
            )

    def archive(self, i):
        """功能名：收起旧记录。适用条件：已核对受影响范围。
        子功能：保留历史版和原件供恢复。不适用条件：不撤回内容、不清空依据。
        """
        self.changes.append(Change("archive", self.d.live[i].note.id))
        self.archived.append(i)

    def guard_goal(self, i, linked):
        """功能名：防止分类改动丢失任务责任。适用条件：已有工作任务。
        子功能：要求先处理验收、依赖、分工或子任务，允许单项待办恢复原安排。不适用条件：不擅自结案。
        """
        agenda = work_tasks.Agenda(self.d, self.now)
        c = agenda.cards.get(i)
        check(
            c
            and not any(
                (
                    c["check"],
                    c["children"],
                    c["job"],
                    c["parent"],
                    c["depends"],
                    c["deliverables"],
                    c["tests"],
                    c["evidence"],
                )
            )
            and c["state"] in ("todo", "cancelled")
            and all(
                k in self.d.facets
                and self.d.facets[k].note.kind in ("schedule", "workpoint")
                for k in linked
            ),
            "correction_dependency",
        )
        self.b.pin("task_state", i, c["task_version"])
        self.b.preview.append(
            "该任务原有排期和进展会保留，改类后不再提醒。撤销可恢复原安排。"
        )

    def restore(self, params):
        """功能名：撤销整批整理。适用条件：按整理回执定位，参与版本和归属仍然一致。
        子功能：重新检查工作范围、成员、任务更新、引用和新增依赖。不适用条件：不抹去后来另做的工作。
        """
        d, b = self.d, self.b
        case_id = params["target"]
        check(params.keys() <= COMMON - {"version"}, "arguments")
        case = b.get("corrections", case_id, watch=True)
        check(case and not case.get("reversed"), "correction_undo")
        originals = set(case["before"])
        generated = set(case["generated"])
        all_ids = originals | generated
        destinations = {m for row in case["before"].values() for m in (row["matter"], *row["related"])}
        for dest in sorted(destinations):
            check(dest in d.matters and not d.inactive(dest), "correction_undo")
            b.pin("restore_place", dest, digest(d.matters[dest]))
        d.collaborate(params, records=all_ids, matters=destinations, operations=[("corrections", case_id)])
        for i in sorted(all_ids):
            current = b.current("record", i)
            rows = d.versions.get(i)
            check(
                rows
                and rows[-1].state == "live"
                and current
                and current["request"] == case_id,
                "correction_undo",
            )
            n = rows[-1].note
            check(
                n.id == case["editions"][i]
                and n.id not in d.view.disputes
                and rows[-1].archived == (i in case["archived"])
                and d.allows(i, params.get("cross", False))
                and d.assigned[i].area == self.route.area
                and (
                    self.route.area != "session" or d.assigned[i].sid == self.route.sid
                ),
                "correction_undo",
            )
            record = b.get("record", i, watch=True)
            for dest in [record["matter"], *record["related"]]:
                check(dest in d.matters and not d.inactive(dest), "correction_undo")
                b.pin("restore_place", dest, digest(d.matters[dest]))
            b.pin("edition", i, n.id)
            if i in generated:
                state = b.current("task", i)
                check(not state or state["request"] == case_id, "correction_undo")
                check(not self_pins(d, {i}), "correction_dependency")
                if n.kind == "goal":
                    self.guard_goal(i, incoming(d, {i}))
                else:
                    check(
                        not incoming(d, {i}) and not self_pins(d, {i}),
                        "correction_dependency",
                    )
                self.archive(i)
            elif i in case["archived"]:
                self.changes.append(Change("restore", n.id))
            if i in originals:
                b.put("record", i, case["before"][i])
        restored = (
            Directory(d.view, d.assigned, d.who, b, cross=d.cross)
            if case["operation"] == "dispute"
            else d
        )
        impacted = incoming(restored, originals) - generated
        describe(restored, impacted)
        b.pin("restore_dependencies", case_id, freeze(restored, impacted))
        b.put("corrections", case_id, dict(case, reversed=True))
        b.receipt.update(correction_id=case_id, record_id=case["items"][0])
        b.preview.append(
            "恢复原件和原归属，保留这次整理的历史。撤销不自动核准任何材料。"
        )

    def apply(self, params):
        """功能名：按所见原件和范围准备一次整理。适用条件：已校验单人格、身份和权限。
        子功能：核对依赖、预览、分型、记录映射和同源编号。不适用条件：不改动审批或人格设置。
        """
        d, b = self.d, self.b
        op = params["operation"]
        check(text(params.get("reason"), 512), "reason")
        check(op in OPERATIONS, "arguments")
        b.preview.append(TITLES[op] + " · " + params["reason"])
        ident = original(d, params)
        if op == "undo_correction":
            self.restore(params)
            return tuple(self.changes)
        n = self.read(ident, params)
        b.preview.append(
            "原件 · " + n.title + " · " + d.path(self.before[ident]["matter"])
        )
        if "version" in params:
            check(
                params["version"]
                in (n.id, (b.current("record", ident) or {}).get("version"))
                and key(params["version"]),
                "stale_snapshot",
            )
        extra = []
        if op in ("deduplicate", "dispute"):
            check(params.keys() <= COMMON | {"items"}, "arguments")
            ids = strings(params.get("items", []), 12)
            check(ids and ident not in ids, "correction_fields")
            extra = [(i, self.read(i, params)) for i in ids]
            for item, doc in [(ident, n), *extra]:
                b.preview.append(
                    doc.title
                    + " · "
                    + str(doc.occurred.date())
                    + " · "
                    + d.assigned[item].marker()
                    + " · "
                    + doc.body
                )
        selected = set(self.originals)
        linked = incoming(d, selected)
        describe(d, linked)
        personal = self_pins(d, selected | linked)
        b.pin("affected", ident, freeze(d, linked))
        if op in REVISE:
            self.revise(ident, n, params, linked)
            return tuple(self.changes)
        if op == "dispute":
            check(all(d.live[k].note.kind != "goal" for k in selected), "protected")
            for i in self.originals:
                self.slot[i]["conflict"] = dict(
                    case=self.rid, others=sorted(selected - {i})
                )
            b.preview.append(
                "反证与原件均保留，暂停作为结论和提炼依据。仅同题时请勿标记明确争议。"
            )
        elif op == "expire":
            check(params.keys() <= COMMON and n.kind != "goal", "correction_fields")
            check(not linked and not personal, "correction_dependency")
            self.archive(ident)
        elif op == "deduplicate":
            for i, other in extra:
                check(
                    other.kind == n.kind
                    and n.kind != "goal"
                    and other.part == n.part
                    and self.before[i]["matter"] == self.before[ident]["matter"]
                    and (
                        other.body.strip() == n.body.strip() or other.source == n.source
                    ),
                    "duplicate_basis",
                )
                check(
                    not incoming(d, {i}) and not self_pins(d, {i}),
                    "correction_dependency",
                )
                self.archive(i)
                b.preview.append(
                    "归档重复原件 · " + other.title + "。保留原版号和来源。"
                )
        elif op == "reclassify":
            check(params.keys() <= COMMON | {"part", "plan"}, "arguments")
            keep = bool(linked) or personal
            if n.kind == "goal":
                self.guard_goal(ident, linked)
                keep = False
            if not keep:
                self.archive(ident)
            self.add(
                ident,
                n,
                {k: params[k] for k in ("part", "plan") if k in params},
                separate=False,
                reference=keep,
            )
            if keep:
                self.slot[ident]["reference_for"] = self.created[0]
                b.preview.append(
                    "原件仍被引用，将保留为依据。新分类不会改变原有关系、经历和验收。"
                )
        else:
            parts = params.get("pieces")
            check(
                params.keys() <= COMMON | {"pieces"}
                and type(parts) is list
                and 2 <= len(parts) <= 8
                and len({digest(v) for v in parts}) == len(parts)
                and n.kind != "goal",
                "correction_fields",
            )
            for fields in parts:
                self.add(ident, n, fields, separate=True, reference=True)
        for i in self.originals:
            b.put("record", i, self.slot[i])
            if self.before[i]["matter"] not in dict(b.items("matter")):
                k = self.before[i]["matter"]
                b.put("matter", k, d.matters[k])
        items = [*self.originals, *self.created]
        editions = {i: d.live[i].note.id for i in self.originals}
        editions.update({i: i for i in self.created})
        b.put(
            "corrections",
            self.rid,
            dict(
                items=items,
                operation=op,
                before=self.before,
                generated=self.created,
                archived=self.archived,
                editions=editions,
            ),
        )
        b.receipt.update(
            correction_id=self.rid,
            record_id=ident,
            outputs=self.created,
            archived=self.archived,
        )
        return tuple(self.changes)
