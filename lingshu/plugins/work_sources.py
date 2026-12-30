"""事项视图使用的引用清单。只从已核对的原件和控制记录恢复。"""

from __future__ import annotations

from dataclasses import asdict

from ..kernel import Rejected
from ..kernel.model import check
from .catalog_records import decode
from .contact_records import Experience, Item, Person, Relation

KINDS = {
    "self_pin": "六问确认",
    "schedule": "排期与验收",
    "workpoint": "工作安排",
    "episode": "经历",
    "filing": "编目",
}


def references(value, ids):
    """功能名：识别明确的原件或管理记录编号。适用条件：经复核的登记数据。
    子功能：按完整值核对嵌套的选择、依据和实际记录编号。不适用条件：不从普通正文推断关系。
    """
    matched = set()
    stack = [value]
    while stack:
        entry = stack.pop()
        if isinstance(entry, dict):
            stack.extend(entry.values())
            stack.extend(entry)
        elif isinstance(entry, (list, tuple)):
            stack.extend(entry)
        elif isinstance(entry, str) and entry in ids:
            matched.add(entry)
    return matched


def collect(directory):
    """功能名：恢复原件、关系和控制记录的关联。适用条件：同一实例和同一时点视图。
    子功能：按首版定位依赖，按当前版核查来源，隐藏或无法解释的记录只作阻断条件。
    不适用条件：不把编号、同名关系或六问登记视为读权，也不拿隐藏材料作预览。
    """
    d = directory
    d.refs = {}
    d.opaque = set()
    d.facets = {}
    d.supplement = {}
    d.control_versions = {}
    rows = d.view.controls
    for row in rows:
        n = row.note
        first = d.roots.get(row.predecessor, n.id)
        d.roots[n.id] = first
        d.control_versions.setdefault(first, []).append(row)
    ids = set(d.assigned)
    for row in d.view.history:
        n = row.note
        if row.state == "live":
            d.refs[d.roots[n.id]] = {d.roots.get(k, k) for k in n.references}
    details = {}
    for row in rows:
        n = row.note
        if row.state != "live" or row.archived:
            continue
        root = d.roots[n.id]
        if root in d.entries:
            data = d.entries[root][1]
            fields = asdict(data)
        elif n.part == "contacts" and n.kind in (
            "person",
            "contact_item",
            "relation",
            "experience",
        ):
            # 对不可读的指针同样登记反向阻断，但不返回内容。
            from ..kernel.ledger import loads

            try:
                fields = loads(n.body)
            except (Rejected, ValueError, TypeError, KeyError):
                d.opaque.add(root)
                continue
        else:
            try:
                fields = decode(d.view.scope, row)
            except (Rejected, ValueError, TypeError, KeyError):
                d.opaque.add(root)
                continue
        found = references(fields, ids)
        if n.event in ids:
            found.add(n.event)
        d.refs[root] = {d.roots.get(k, k) for k in found} - {root}
        details[root] = (row, fields, found)
        if (
            not d.allows(root, d.cross)
            or not d.allows(n.id, d.cross)
            or any(not d.allows(k) for k in found)
        ):
            continue
        d.facets[root] = row
    # 来自有权限的控制记录也可能间接指向受限材料。
    blocked = set(details) - d.facets.keys()
    while True:
        extra = {i for i, refs in d.refs.items() if refs & blocked} - blocked
        if not extra:
            break
        blocked.update(extra)
    d.blocked = blocked
    for root in blocked:
        d.facets.pop(root, None)
        d.links.pop(root, None)
    for root, row in d.facets.items():
        n = row.note
        if root in d.entries:
            data = d.entries[root][1]
            if (
                isinstance(data, (Item, Experience))
                and data.person in d.people
                and d.visible(data.source)
            ):
                d.supplement[root] = (
                    "经历" if isinstance(data, Experience) else "人物资料",
                    data.matter,
                )
            if isinstance(data, (Person, Relation)):
                continue
        elif n.kind == "self_pin":
            d.supplement[root] = (KINDS[n.kind], n.event)
        elif n.kind in ("schedule", "workpoint"):
            # 排期、验收和任务说明由任务本身携带，避免重复列项。
            pass
        if root in d.supplement:
            d._place(root, d.supplement[root][1], d.assigned[root])
    for item in (*d.people, *d.links, *d.supplement):
        d.versions[item] = d.control_versions.get(item, [])
    for item, detail in d.book.items("contact_detail"):
        if item in d.refs:
            d.refs[item].update(d.roots.get(ref,ref) for ref in detail.get("basis",[]))
    for item, slots in d.book.items("person_slot"):
        if item in d.refs:
            d.refs[item].update(slots[k] for k in ("person","left","right") if k in slots)
    for item, match in d.book.items("person_map"):
        if item in d.refs and match.get("into"):
            d.refs[item].add(match["into"])
    for item, task in d.book.items("task"):
        if item in d.refs:
            plan = task["detail"]
            for k in ("depends", "evidence", "tests", "deliverables"):
                d.refs[item].update(d.roots.get(ref, ref) for ref in plan.get(k, []))
    for item, meta in d.book.items("record"):
        if item in d.refs and meta.get("depends"):
            d.refs[item].update(d.roots.get(k, k) for k in meta["depends"])


def self_pins(d,items):
    """功能名：核对人格六问依赖。适用条件：事项整理、人物归属和记忆修订前。
    子功能：只返回所选范围的影响数量和所见版本，不传正文。不适用条件：不能替持有人更换依据。
    """
    selected=set(items)
    pins=[]
    for token,values in d.book.items("six"):
        if selected.intersection(values["refs"]):
            pins.append(d.book.current("six",token)["version"])
    if pins:
        from ..kernel.ledger import digest
        d.book.pin("personal",digest(sorted(selected)),digest(sorted(pins)))
        message=f"涉及人格六问的 {len(pins)} 条已选依据，原版失效时须重新核对。不会改写人格。"
        if message not in d.book.preview:
            d.book.preview.append(message)
    return bool(pins)


def scope(directory, selected, *, bulk=False):
    """功能名：查明移动所需的相关项。适用条件：已经筛选的可读编号集合。
    子功能：展开同一事项内的原件、人物关系、经历、计划和核对依据，区分只需跟随的控制记录。
    不适用条件：不显示受限项目的编号和名称，不允许略过缺失的引用。
    """
    d = directory
    check(not d.opaque, "dependency_unknown")
    records = set(d.all_items())
    active = set(selected)
    visited = set()
    links = {}
    for item, refs in d.refs.items():
        for ref in refs:
            links.setdefault(item, set()).add(ref)
            links.setdefault(ref, set()).add(item)
    todo = list(active)
    controls = set()
    outside = set()
    while todo:
        item = todo.pop()
        if item in visited:
            continue
        visited.add(item)
        for neighbour in links.get(item, ()):
            if neighbour in visited:
                continue
            if neighbour not in records:
                check(
                    neighbour in d.facets and neighbour not in d.blocked,
                    "dependency_unknown",
                )
                controls.add(neighbour)
            else:
                check(d.valid(neighbour, check_matter=False) or bulk and d.changed_basis(neighbour),
                      "dependency_unknown")
                if neighbour not in selected:
                    if neighbour in d.people:
                        # 人物卡可以参与多个事项，无需随每段经历移动。
                        outside.add(neighbour)
                        continue
                    if d.placement(neighbour)["matter"] not in {
                        d.placement(i)["matter"] for i in selected
                    }:
                        outside.add(neighbour)
                        continue
                    active.add(neighbour)
            todo.append(neighbour)
    return active, controls, outside
