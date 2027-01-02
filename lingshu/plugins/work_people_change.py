"""复用联系人原生控制记录，分离人物归属、证据状态和人格。"""

from __future__ import annotations

from dataclasses import replace

from ..kernel import Change
from ..kernel.ledger import digest
from ..kernel.model import check, key, text
from .contact_records import Person, Relation, Experience, Item, annotate, tentative
from .work_catalog import strings
from .work_people import EDITS, ORIGINS, OCCASIONS, WITHDRAW, People, fields

COMMON = {"operation", "target", "cross", "version", "reason"}
NEW = {"part", "basis", "origin", "matter", "related", "reason", "cross"}


class Changes:
    """准备一个可原子保存或逐条批准的人物变更。"""

    def __init__(self, d, rid, route):
        """功能名：初始化人物写入视图。适用条件：本次请求的真实路由。
        子功能：重查当前人物、来源和版本。不适用条件：不提供审批操作。
        """
        self.d, self.book, self.rid, self.route = d, d.book, rid, route
        self.people = People(d)

    def card(self, i):
        """功能名：按现行卡号定位。适用条件：修改人物或指定一方。
        子功能：阻止使用姓名、过期映射或隐藏人物写入。不适用条件：不用同名猜测目标。
        """
        p = self.people
        check(
            key(i)
            and p.main.get(i) == i
            and not self.d.inactive(self.d.placement(i)["matter"])
            and self.d.assigned[i].area != "session",
            "person_target",
        )
        self.book.pin("person", i, p.version(i))
        return i

    def evidence(self, data, required=True):
        """功能名：核对人物依据。适用条件：当前可见的已保存来源。
        子功能：校验完整引用和隐私，锁定原版及归属。不适用条件：不接受草稿、隐藏或私有材料。
        """
        refs = strings(data.get("basis", []), 8)
        check(bool(refs) or not required, "person_basis")
        for ref in refs:
            value = self.people.source(ref)
            check(value and self.d.assigned[ref].area != "session", "person_basis")
            self.book.pin("person_source", ref, digest(value))
        return refs

    def new_card(self, data, person):
        """功能名：登记建卡原因。适用条件：明确要求或有依据的长期互动、合作与承诺。
        子功能：不把偶然提及或普通记录自动当作人物卡。不适用条件：不替换已存在的同名人物。
        """
        occasion = data.get("occasion", "explicit")
        check(type(occasion) is str and occasion in OCCASIONS, "person_occasion")
        basis = self.evidence(data, occasion != "explicit")
        if occasion == "long_term":
            check(len(basis) >= 2 and len(set().union(*(self.d.sources(i) for i in basis))) >= 2,
                  "person_basis")
        change = annotate(self.d.view, self.rid, person)
        i = change.note.id
        self.d.assign(i, data, self.route, default="人物")
        self.book.put(
            "contact_detail",
            i,
            dict(action="create_person", occasion=occasion, basis=basis),
        )
        self.book.receipt.update(person_id=i)
        self.book.preview.append(
            "创建独立人物卡 · " + OCCASIONS[occasion] + "。同名不会合并。"
        )
        return (change,)

    def attach(self, data):
        """功能名：登记带有来源的直接关系、认知和经历。适用条件：各参与者均有独立卡号。
        子功能：按主来源保留原生关联，区分推断和确证。不适用条件：不凭关系放权或覆盖人格。
        """
        p = self.people
        kind = data["part"]
        refs = self.evidence(data)
        origin = data.get("origin")
        check(
            type(origin) is str and origin in ORIGINS and origin != "legacy",
            "person_origin",
        )
        source = self.d.view.live[refs[0]]
        detail = dict(origin=origin, basis=refs, action=kind)
        if kind == "relation":
            check(
                data.keys() <= NEW | {"left", "right", "label", "symmetric"}
                and text(data.get("label"), 32),
                "person_link",
            )
            left = self.card(data.get("left"))
            right = self.card(data.get("right"))
            check(
                left != right
                and all(self.d.view.live[r].event == source.event for r in refs),
                "person_link",
            )
            relation = Relation(
                left,
                right,
                data["label"],
                source.event,
                data.get("symmetric", False),
                tuple(refs),
            )
            check(
                all(
                    not isinstance(item, Relation)
                    or row.state == "expired"
                    or item.identity != relation.identity
                    for row, item, _ in p.rows.values()
                ),
                "duplicate_relation",
            )
            obj = relation
            self.book.preview.append(
                p.label(left) + " → " + data["label"] + " → " + p.label(right)
            )
        else:
            check(
                data.keys()
                <= NEW
                | {"person", "topic", "statement", "conflicts", "commitment"}
                | ({"role"} if kind == "experience" else set()),
                "person_fields",
            )
            person = self.card(data.get("person"))
            topic = data.get("topic", source.title[:32])
            check(
                text(topic, 32) and type(data.get("commitment", False)) is bool,
                "person_info",
            )
            if "statement" in data or origin == "inference":
                check(text(data.get("statement"), 2048), "person_info")
            conflicts = strings(data.get("conflicts", []), 8)
            for other in conflicts:
                check(
                    other in p.members[person]
                    and not isinstance(p.rows[other][1], Relation),
                    "person_info",
                )
                self.book.pin("contact_conflict", other, p.version(other))
            if kind == "experience":
                check(text(data.get("role"), 24), "person_info")
                obj = Experience(person, refs[0], source.event, data["role"], topic)
            else:
                obj = Item(person, refs[0], source.event)
            detail.update(
                topic=topic,
                statement=data.get("statement"),
                conflicts=conflicts,
                commitment=data.get("commitment", False),
            )
            for old in p.members[person]:
                _, prior, _ = p.rows[old]
                old_meta = self.book.get("contact_detail", old) or {}
                check(
                    prior != obj
                    or any(
                        detail.get(k) != old_meta.get(k)
                        for k in ("topic", "origin", "statement", "basis")
                    ),
                    "duplicate_item",
                )
            self.book.preview.append(p.label(person) + " · " + topic)
        participants = [left, right] if kind == "relation" else [person]
        self.d.collaborate(data, records=participants)
        clue = origin in ("inference", "third_party") or bool(detail.get("conflicts"))
        change = annotate(self.d.view, self.rid, obj, clue=clue)
        i = change.note.id
        # 只引用其他人公开的依据不改变其原件和所属事项。
        default = self.d.placement(self.d.roots[refs[0]])["matter"]
        if "matter" not in data and self.d.who and not data.get("cross"):
            from .work_destinations import permitted
            if not permitted(self.d, data, [default]):
                default = "人物"
        self.d.assign(i, data, self.route, default=default)
        if kind == "relation":
            detail["relation_matter"] = self.d.placement(i)["matter"]
        self.book.put("contact_detail", i, detail)
        self.book.receipt.update(entry_id=i)
        if kind == "relation":
            self.book.receipt["relation_id"] = i
        self.book.preview.append(
            "来源 · " + ORIGINS[origin] + "。保存关联不会核准事实。"
        )
        return (change,)

    def current(self, data):
        """功能名：重查要修改的现行卡或关联。适用条件：改名、任职变动、关系维护与撤回。
        子功能：核对作者、权限、版本及原始关系。不适用条件：不能跨越私有聊天。
        """
        i = data.get("target")
        p = self.people
        check(
            key(i)
            and (i in p.cards or i in p.rows)
            and self.d.allows(i, data.get("cross", False))
            and self.d.assigned[i].area != "session",
            "person_target",
        )
        if i in p.cards:
            self.card(i)
            row, obj, chain = self.d.entries[i]
        else:
            row, obj, chain = p.all[i]
            for who in fields(obj):
                self.card(getattr(p.rows[i][1], who))
        targets = [i] if i in p.cards else [i, *(getattr(p.rows[i][1], f) for f in fields(obj))]
        self.d.collaborate(data, records=targets)
        version = p.version(i)
        check("version" not in data or version == data["version"], "stale_snapshot")
        self.book.pin("person", i, version)
        return i, row, obj, chain

    def edit(self, data):
        """功能名：按原编号修订人物或关系。适用条件：改错、记录新情况、结束或撤回有据关系。
        子功能：锁定原版与新依据，保留旧任职和结束时间。不适用条件：不改关系两端，不改人格。
        """
        i, row, old, chain = self.current(data)
        op = data["operation"]
        check(op in EDITS + WITHDRAW and data.get("reason"), "reason")
        detail = self.book.get("contact_detail", i) or {}
        refs = self.evidence(data, op in ("correct_relation", "change_relation"))
        detail.update(action=op)
        if refs:
            detail.update(basis=refs)
        before = row.note
        view = self.d.view
        if op == "edit_person":
            check(
                isinstance(old, Person)
                and data.keys()
                <= COMMON | {"name", "caption", "aliases", "basis", "correction"}
                and {"name", "caption", "aliases"} & data.keys()
                and type(data.get("correction", False)) is bool,
                "person_fields",
            )
            aliases = data.get("aliases", list(old.aliases))
            check(type(aliases) is list, "aliases")
            new = Person(
                data.get("name", old.name),
                data.get("caption", old.caption),
                tuple(aliases),
            )
            check(old != new, "draft_unchanged")
            changes = (
                annotate(
                    view,
                    self.rid,
                    new,
                    previous=before,
                    correct=data.get("correction", False),
                ),
            )
            self.book.preview.extend(
                [
                    "原人物 · " + self.people.label(i) + " · " + "、".join(old.aliases),
                    "修改为 · "
                    + new.name
                    + " · "
                    + new.caption
                    + " · "
                    + "、".join(new.aliases),
                ]
            )
            self.book.receipt.update(person_id=i)
        else:
            link = isinstance(old, Relation)
            check(link == (op != "remove_person_info"), "person_target")
            if op in WITHDRAW:
                check(data.keys() <= COMMON | {"basis"}, "arguments")
                detail["people"] = [
                    getattr(self.people.rows[i][1], k) for k in fields(old)
                ]
                changes = tuple(Change("withdraw", k) for k in chain)
                self.book.preview.append("只撤回此项关联，原件和其他人物不变。")
            else:
                check(row.state == "live", "person_target")
                detail.setdefault("relation_matter", self.d.placement(i)["matter"])
                self.book.preview.append("原关系 · " + old.label + " · " + i[-6:])
                if op == "end_relation":
                    check(data.keys() <= COMMON | {"basis"}, "arguments")
                    changes = (
                        annotate(
                            view,
                            self.rid,
                            old,
                            previous=before,
                            correct=True,
                            until=view.horizon.valid_at,
                            clue=tentative(before),
                        ),
                    )
                    self.book.preview.append("在本次登记时间结束关系，保留历史。")
                else:
                    check(
                        data.keys()
                        <= COMMON | {"label", "basis", "symmetric", "origin"}
                        and all(self.d.view.live[k].event == old.matter for k in refs),
                        "person_link",
                    )
                    new = replace(
                        old,
                        label=data.get("label", old.label),
                        symmetric=data.get("symmetric", old.symmetric),
                        evidence=tuple(refs),
                    )
                    origin = data.get("origin", detail.get("origin"))
                    check(
                        type(origin) is str
                        and origin in ORIGINS
                        and origin != "legacy",
                        "person_origin",
                    )
                    check(
                        new != old or origin != detail.get("origin"), "draft_unchanged"
                    )
                    check(
                        all(
                            k == i
                            or not isinstance(obj, Relation)
                            or r.state == "expired"
                            or obj.identity != new.identity
                            for k, (r, obj, _) in self.people.rows.items()
                        ),
                        "duplicate_relation",
                    )
                    from .portrait_safety import relation_key
                    slot = relation_key(new.left, new.right, new.label, new.symmetric, detail["relation_matter"])
                    for other, (record, candidate, _) in self.people.rows.items():
                        if other == i or not isinstance(candidate, Relation) or record.state == "expired":
                            continue
                        scope = self.people.item(other)["relation_matter"]
                        check(slot != relation_key(candidate.left, candidate.right, candidate.label,
                                                   candidate.symmetric, scope), "duplicate_relation")
                    detail.update(origin=origin)
                    changes = (
                        annotate(
                            view,
                            self.rid,
                            new,
                            previous=before,
                            correct=op == "correct_relation",
                            clue=origin in ("inference", "third_party"),
                        ),
                    )
                self.book.receipt.update(relation_id=i)
            self.book.receipt.update(entry_id=i)
        self.book.put("contact_detail", i, detail)
        place = (
            self.d.placement(i, watch=True)
            if i in self.d.entries
            else self.book.get("record", i)
        )
        if place:
            self.book.put(
                "record",
                i,
                dict(place, edition=changes[0].note.id if changes[0].note else None),
            )
        if op == "withdraw_relation":
            from .portrait_links import combine
            rows = [self.people.item(k) for k in self.people.members[old.left] if k in self.people.rows]
            for group in combine(self.d, rows):
                if group["id"] != i:
                    continue
                for companion in group.get("support", ()):
                    other = companion["id"]
                    if other == i:
                        continue
                    self.d.collaborate(data, records=[other])
                    self.book.pin("person", other, self.people.version(other))
                    changes += tuple(Change("withdraw", k) for k in self.people.all[other][2])
                    self.book.put("contact_detail", other, dict(action=op, people=[old.left, old.right]))
                    slot = self.d.placement(other, watch=True)
                    self.book.put("record", other, dict(slot, edition=None))
                    self.book.preview.append("同一段关系的另一份依据也会解除关联，原件仍保留。")
        self.book.receipt.update(record_id=i)
        return changes
