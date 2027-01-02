"""用可撤销的归属映射整理人物，不搬运原始资料或重新授予权限。"""

from __future__ import annotations

from ..kernel.ledger import digest
from ..kernel.model import check, key
from .contact_records import Relation
from .work_catalog import strings
from .work_people import fields
from .work_sources import self_pins
from .work_people_change import COMMON, Changes


class Match(Changes):
    """处理明确同一人的合并、错误条目的归还和映射撤销。"""

    def summary(self, ids, data, *, undo=False):
        """功能名：预览受影响的所有可见联系。适用条件：合并、拆分、撤销前。
        子功能：列出任职别名、经历、承诺、依据、原卡及关联版本，缺资料则停止。不适用条件：不按数量或名字决定是否同一人。
        """
        p, d, b = self.people, self.d, self.book
        cross = data.get("cross", False)
        check(not d.opaque, "dependency_unknown")
        families = {k for i in ids for k in p.families[p.main[i]]}
        check(
            all(
                d.allows(i, cross) and d.assigned[i].area != "session" for i in families
            ),
            "person_target",
        )
        d.collaborate(data, records=families)
        self_pins(d,families)
        cards = []
        for i in sorted(families):
            b.pin("person", i, p.version(i))
            row = p.cards[i]
            b.preview.append(
                p.label(i)
                + " · 别名 "
                + ("、".join(row.aliases) or "无")
                + " · 原卡 "
                + i
                + " → "
                + p.main[i]
            )
            cards.append([i, d.entries[i][0].note.id])
        evidence = []
        for i, (row, raw, chain) in p.all.items():
            slots = b.get("person_slot", i) or {}
            people = [slots.get(k, getattr(raw, k)) for k in fields(raw)]
            if not families.intersection(people):
                continue
            check(
                d.allows(i, cross)
                and d.assigned[i].area != "session"
                and all(k in p.cards for k in people),
                "dependency_unknown",
            )
            d.collaborate(data, records=[i, *people])
            unavailable = []
            for ref in p.refs(i, raw):
                if p.source(ref) and d.assigned[ref].area != "session":
                    continue
                check(undo and d.known_chain(ref) and d.assigned[ref].area != "session"
                      and d.allows(row.note.id, cross) and i not in d.blocked, "dependency_unknown")
                root = d.roots[ref]
                current = d.versions[root][-1]
                unavailable.append((ref, current.note.id, current.state, current.archived))
                b.get("record", root, watch=True)
            b.pin("person", i, p.version(i))
            for other in people:
                b.pin("person", other, p.version(other))
            if unavailable:
                b.preview.append("一条关联的依据已失效。只恢复原来的归属，旧资料继续保留在历史中。")
                evidence.append([i, row.note.id, row.state, unavailable])
                continue
            if i in p.rows:
                line = p.item(i)
                if isinstance(raw, Relation):
                    label = (
                        "关系 "
                        + line["left_label"]
                        + " → "
                        + line["label"]
                        + " → "
                        + line["right_label"]
                        + ("（已结束）" if line["ended"] else "")
                    )
                else:
                    label = (
                        ("经历 " if line["kind"] == "experience" else "资料 ")
                        + line["topic"]
                        + " · "
                        + line["statement"][:120]
                    )
                    if line["commitment"]:
                        label = "承诺 · " + label
                b.preview.append(label + " · " + line["path"] + " · " + i)
            else:
                check(
                    isinstance(raw, Relation) and len({p.main[k] for k in people}) == 1,
                    "dependency_unknown",
                )
                b.preview.append("归并期间不展示的内部关系 · " + raw.label + " · " + i)
            evidence.append([i, row.note.id, row.state])
        state = digest([cards, evidence])
        b.pin("people_state", ids[0], state)
        return state

    def apply(self, data):
        """功能名：创建或撤销一次归属调整。适用条件：已明确原卡、目标卡或原整理编号。
        子功能：批量调整指定参与者字段，检查合并后的新变动，阻止用旧预览覆盖。不适用条件：不撤销新写入的内容、已结束关系和已撤回原件。
        """
        p, d, b = self.people, self.d, self.book
        op = data["operation"]
        target = data.get("target")
        cross = data.get("cross", False)
        check(key(target) and data.get("reason"), "reason")
        allowed = COMMON | {"basis"}
        if op == "undo_people":
            check(data.keys() <= allowed, "arguments")
            case = b.get("people_change", target, watch=True)
            check(case and not case.get("reversed"), "person_undo")
            ids = case["people"]
            check(all(k in p.cards for k in ids), "person_undo")
            if d.who:
                check(
                    cross or case.get("creator") == digest([d.who.sid, d.who.job]),
                    "person_target",
                )
            d.collaborate(data, operations=[("people_change", target)])
            snapshot = self.summary(ids, data, undo=True)
            if snapshot != case["snapshot"]:
                b.preview.append(
                    "整理后资料有变化。撤销只还原归属，保留新增资料、当前版本、结束和撤回状态。"
                )
            self.evidence(data, False)
            for entry in case["adjustments"]:
                group, i = entry["group"], entry["item"]
                now = b.current(group, i)
                check(now and now["request"] == target, "person_undo")
                b.put(group, i, entry["before"])
            b.put("people_change", target, dict(case, reversed=True))
            b.preview.append("撤销该次整理，恢复原卡与仍生效的关系。")
            b.receipt.update(change_id=target, person_id=ids[0])
            return ()
        source = self.card(target)
        dest = self.card(data.get("into"))
        check(
            source != dest
            and ("version" not in data or data["version"] == p.version(source)),
            "stale_snapshot",
        )
        ids = [source, dest]
        refs = self.evidence(data)
        b.preview.append("核对依据 · " + "、".join(p.source(k)["title"] for k in refs))
        snapshot = self.summary(ids, data)
        adjustments = []
        if op == "merge_people":
            check(data.keys() <= allowed | {"into"}, "arguments")
            check(len(p.families[source]) == 1, "person_undo")
            adjustments.append(
                dict(
                    group="person_map",
                    item=source,
                    before=b.get("person_map", source) or {},
                )
            )
            b.put("person_map", source, dict(into=dest, action=op, basis=refs))
            b.preview.append(
                "并入 "
                + p.label(dest)
                + "。保留两张原卡和各自的资料。两卡之间的关系暂不展示。"
            )
        else:
            check(
                op == "split_person" and data.keys() <= allowed | {"into", "items"},
                "arguments",
            )
            items = strings(data.get("items", []), 100)
            check(items and set(items) <= set(p.members[source]), "person_split")
            for i in items:
                _, obj, _ = p.rows[i]
                changes = b.get("person_slot", i) or {}
                check(
                    not any(getattr(obj, k) == dest for k in fields(obj)),
                    "person_split",
                )
                slot = next(k for k in fields(obj) if getattr(obj, k) == source)
                adjustments.append(dict(group="person_slot", item=i, before=changes))
                b.put(
                    "person_slot",
                    i,
                    dict(changes, action=op, basis=refs, **{slot: dest}),
                )
                b.preview.append(
                    "将 " + i + " 的 " + p.label(source) + " 改归 " + p.label(dest)
                )
        b.put(
            "people_change",
            self.rid,
            dict(
                people=ids,
                creator=digest([d.who.sid, d.who.job]) if d.who else None,
                operation=op,
                snapshot=snapshot,
                adjustments=adjustments,
                basis=refs,
            ),
        )
        b.receipt.update(change_id=self.rid, person_id=dest)
        return ()
