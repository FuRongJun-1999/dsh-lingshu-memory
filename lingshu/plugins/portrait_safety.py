"""联系人调整的版本约束、关系判重和撤销试算。只比较本次获准读取的资料。"""

from collections import Counter

from ..kernel.ledger import digest
from ..kernel.model import check
from .work_catalog import normalized
from .work_people import WITHDRAW


LINKED = ("merge_people", "split_person", "correct_relation", "change_relation")


def evidence_versions(directory, refs, *, through=None):
    """功能名：给依据记录失效边界。适用条件：已有查阅权的原件版本。
    子功能：纳入归属、过期、争议及上级归档历史，恢复来源也不会自动批准旧调整。
    不适用条件：不复制原文，不因另一人的无关笔记而暂停本次决定。
    """
    book = directory.book
    pins = []
    for ref in sorted(set(refs)):
        root = directory.roots.get(ref)
        if root not in directory.live:
            return None
        place = directory.placement(root)["matter"]
        if place not in directory.matters:
            return None
        revisions = [
            row["version"] for row in book.history.get(("record", root), ())
            if (not through or row["at"] <= through)
            and (row["values"].get("correction") or row["values"].get("conflict"))
        ]
        for matter in directory.lineage(place):
            revisions.extend(
                row["version"] for row in book.history.get(("matter", matter), ())
                if (not through or row["at"] <= through) and row["values"].get("archived")
            )
        # 纯移动不改变原件的实际依据，读取权限和当前可用性由调用者逐件核实。
        versions = [row for row in book.history.get(("record", root), ()) if row["values"].get("matter")]
        pins.append([ref, versions[0]["values"]["matter"] if versions else place, revisions])
    return digest(pins)


def requirements(case):
    """功能名：列出调整必需的所有来源。适用条件：新增或回放联系人调整。
    子功能：整批拆分和线索核对保留每份选择的原版。不适用条件：不要求其他独立资料一同有效。
    """
    values = case["values"]
    return set(case["basis"]).union(values.get("editions", ()))


def related(index, people, refs):
    """功能名：核对新提交的整理依据。适用条件：合并、拆分、更正或变更关系。
    子功能：每份证据须能定位到至少一端人物或已有的本人材料。不适用条件：同一事项或任意可读材料都不能单独作证。
    """
    linked = {paper.note.id for k in people if k in index.cards for paper in index.cards[k].papers}
    for k in people:
        if k in index.people.cards:
            for entry in index.people.members[k]:
                linked.update(index.people.refs(entry, index.people.rows[entry][1]))
    return bool(refs and set(refs) <= linked)


def relation_key(left, right, label, symmetric, matter):
    """功能名：确定现行关系所指。适用条件：已核实关系两端和事项。
    子功能：仅对称关系忽略方向，合作关系分事项。不适用条件：不把旧阶段当作现行关系。
    """
    pair = tuple(sorted((left, right))) if symmetric else (left, right)
    kind = normalized(label)
    if kind in ("合作", "合作伙伴"):
        kind = "协作"
    scope = matter if kind in ("协作", "同事", "搭档", "项目成员", "组员", "合作方") else None
    return pair, kind, symmetric, scope


def active(entries):
    """功能名：清点有效关系。适用条件：当前或试算出来的联系人条目。
    子功能：一对人物共用同一条关系，只按左端统计一次。不适用条件：不删除历史或改写任一端。
    """
    return Counter(
        relation_key(who, row["right"], row["label"], row["symmetric"], row.get("relation_matter", row["matter"]))
        for who, group in entries.items() for row in group
        if row.get("left") == who and not row.get("ended")
    )


def safe_undo(old, target, entries, new):
    """功能名：核对撤销的完整投影。适用条件：已在未提交的工作副本中撤销一个决定。
    子功能：比较移除、归属、结束和现行关系，拒绝让相关决定失效或意外恢复资料。
    不适用条件：不阻止无关的增补，不允许恢复已遗忘的正文。
    """
    after = new.entries()
    check((old.applied - {target}) <= new.applied, "person_undo")
    case = old.cases[target]
    if target in old.applied:
        source = case["people"][0]
        if case["operation"] == "split_person":
            restored = new.index.cards.get(new.main(source))
            check(restored and set(case["values"]["editions"]) <= {p.note.id for p in restored.papers},
                  "person_undo")
        elif case["operation"] == "merge_people":
            check(source in new.index.cards and new.main(source) != new.main(case["people"][1]), "person_undo")
    counts = active(entries)
    check(all(n <= max(1, counts[key]) for key, n in active(after).items()), "person_undo")
    available = {(r["id"], r["edition"]) for rows in after.values() for r in rows}
    for rid in old.applied - {target}:
        case = old.cases[rid]
        if case["operation"] in WITHDRAW:
            values = case["values"]
            check((values["target"], values["edition"]) not in available, "person_undo")
