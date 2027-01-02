"""已确认的人物调整只引用原件及其版本。重放时不复制原文，不恢复旧版本。"""

from __future__ import annotations

from ..kernel.model import check, key, text
from .contact_records import Person
from .portrait_history import SELF
from .portrait_safety import LINKED, active, evidence_versions, related, relation_key, requirements, safe_undo
from .portraits import Portraits
from .portrait_projection import GROUP, STRUCTURE, token
from .work_catalog import strings
from .work_people import EDITS, ORIGINS, PARTS, RESTORE, WITHDRAW
from .work_people_change import Changes, COMMON, NEW

PREFIXES = ("auto.", "piece.", "link.", "detail.")
# 自动整理的条目沿用依据原件的事项，不能接受无效的单独归置。
ATTACH_FIELDS = NEW - {"matter", "related"}


def handles(book, data):
    """功能名：选择联系人变动入口。适用条件：操作涉及自动整理的档案。子功能：保留正式资料既有维护流程。不适用条件：不改变普通笔记。"""
    return (
        data.get("operation") == "assign_contact"
        or any(
            isinstance(data.get(k), str) and data[k].startswith(PREFIXES)
            for k in ("target", "into", "person", "left", "right")
        )
        or (
            data.get("operation") == "undo_people"
            and key(data.get("target"))
            and book.current(GROUP, data["target"]) is not None
        )
    )


def direct_preview(data):
    """功能名：预览原话中的人物。适用条件：批准前。子功能：只列候选和整理条件。不适用条件：不传播待批副本。"""
    from .portrait_names import find_names, identity_cues, narrative, namesakes, supplement

    body = data.get("content", "")
    if not isinstance(body, str) or data.get("part") in (*PARTS, "person", "matter"):
        return []
    body = narrative(body, data.get("title"))
    mentions = supplement(body, find_names(body), (h["name"] for h in data.get("participants", ())))
    repeated = namesakes(body, mentions)
    names = dict.fromkeys(m.name for m in mentions)
    if not names:
        return []
    labels = []
    for word in list(names)[:12]:
        _, why = identity_cues(body, word, mentions) if word not in repeated else ("", "")
        labels.append(word + ("（" + why + "）" if why else "（待核对归属）"))
    return [
        "随最终原件一起整理 · "
        + "、".join(labels)
        + (" 等" if len(names) > 12 else ""),
        "明确的人物、经历和已说明的关系随原件生效。无法确定的只留线索，不另行申请。",
    ]


class Adjustment(Changes):
    """复用工作修订、审批、依据有效性和防重复提交校验。"""

    def apply(self, data):
        """功能名：校验和准备修订。适用条件：已按会话构建视图。子功能：记录影响、版本和原件。不适用条件：不审批、不改写来源。"""
        self.index = Portraits(self.people)
        self.journal = self.index.journal
        self.data = data
        self.cards = self.index.cards
        self.op = op = data.get("operation", data.get("part"))
        check(op in (*EDITS, *RESTORE, *WITHDRAW, *PARTS), "arguments")
        check(op in PARTS or text(data.get("reason"), 512), "reason")
        self.entries = self.journal.entries()
        self.records = set()
        self.book.preview.append("仅调整有依据的联系人资料，原始记忆保持不变。")
        if op == "undo_people":
            return self.undo()
        refs = self.evidence(
            data,
            op
            in (
                "merge_people",
                "split_person",
                "assign_contact",
                "correct_relation",
                "change_relation",
                *PARTS,
            ),
        )
        self.records.update(refs)
        submitted = tuple(refs)
        if op in STRUCTURE:
            ids, values = self.organize(refs)
        else:
            ids, values, refs = self.amend(refs)
        self.d.collaborate(data, records=sorted(self.records))
        if op in LINKED:
            check(related(self.index, ids, submitted), "unrelated_basis")
        case = dict(operation=op, people=ids, basis=refs, values=values)
        case["proof"] = evidence_versions(self.d, requirements(case))
        if op == "relation":
            case["sources"] = {ref: evidence_versions(self.d, [ref]) for ref in refs}
        self.book.put(GROUP, self.rid, case)
        self.book.receipt.update(
            person_id=values.get("created") or ids[-1]
            if op in ("merge_people", "split_person")
            else ids[0],
            change_id=self.rid,
        )
        if op in (*PARTS, "change_relation", "correct_relation"):
            self.book.receipt.update(entry_id=token("detail", self.rid))
            if op in ("relation", "change_relation", "correct_relation"):
                self.book.receipt["relation_id"] = token("detail", self.rid)
        return ()

    def subject(self, ident, version=None):
        """功能名：核对当前联系人。适用条件：整理与编辑。子功能：固定相关原件版号及创作者。不适用条件：不跨越私有范围。"""
        check(key(ident) and ident in self.cards, "person_target")
        s = self.cards[ident]
        check(not s.scope, "person_target")
        if s.native:
            self.card(s.id)
            self.records.add(s.id)
        else:
            check(s.papers, "person_target")
        self.records.update(p.note.id for p in s.papers)
        stamp = self.journal.version(s.id)
        if version is not None:
            check(
                version == (self.people.version(s.id) if s.native else stamp),
                "stale_snapshot",
            )
        self.book.pin("portrait", s.id, stamp)
        self.book.preview.append(
            " · ".join(
                filter(
                    None,
                    (
                        s.name,
                        s.caption,
                        self.index.codes[s.id],
                        str(len(s.papers)) + " 份整理依据",
                    ),
                )
            )
        )
        return s

    def undo(self):
        """功能名：撤销一项调整。适用条件：关联人和材料仍可明确确认。子功能：保留后续原件和纠正。不适用条件：不还原失效版本。"""
        data = self.data
        target = data.get("target")
        check(data.keys() <= COMMON | {"basis"} and key(target), "arguments")
        case = self.journal.cases.get(target)
        check(case and not case.get("reversed"), "person_undo")
        if self.d.who and self.book.origins.get((GROUP, target)) not in (
            "",
            self.d.who.sid,
        ):
            check(data.get("cross") is True, "collaboration")
        later = False
        for rid, other in self.book.items(GROUP):
            if rid == target:
                later = True
            if not later or rid == target or other.get("reversed"):
                continue
            if (
                other["values"].get("target") == token("detail", target)
                or case["values"].get("created") in other["people"]
            ):
                check(False, "person_undo")
            if case["operation"] in (
                "end_relation",
                "correct_relation",
                "change_relation",
            ) and case["values"].get("target") == other["values"].get("target"):
                check(False, "person_undo")
        for k in case["people"]:
            ident = self.journal.main(k)
            if ident not in SELF and ident in self.cards:
                self.subject(ident)
        self.d.collaborate(data, records=sorted(self.records | requirements(case)))
        if target in self.journal.suspended:
            self.book.preview.append("依据已变化，暂未采用。撤销后不会随来源恢复而重新生效。")
        self.book.get(GROUP, target, watch=True)
        self.book.preview.append(
            "仅撤销本次调整。后续原件保留，遗忘和纠正的旧版本不会被恢复。"
        )
        self.book.put(GROUP, target, dict(case, reversed=True))
        projected = Portraits(self.people)
        safe_undo(self.journal, target, self.entries, projected.journal)
        self.book.receipt.update(change_id=target, person_id=case["people"][0])
        return ()

    def organize(self, refs):
        """功能名：核对人物与资料归属。适用条件：明确指定当前编号。子功能：按有效原件移动或新拆出联系人。不适用条件：不复制模糊归属。"""
        data = self.data
        op = self.op
        source = self.subject(data.get("target"), data.get("version"))
        allowed = COMMON | {"basis"}
        if op == "edit_person":
            check(
                not source.native
                and data.keys()
                <= allowed | {"name", "caption", "aliases", "correction"}
                and type(data.get("correction", False)) is bool,
                "person_fields",
            )
            aliases = data.get("aliases", source.aliases)
            check(type(aliases) is list, "aliases")
            change = Person(
                data.get("name", source.name),
                data.get("caption", source.caption),
                tuple(aliases),
            )
            check(
                change != Person(source.name, source.caption, tuple(source.aliases)),
                "draft_unchanged",
            )
            self.book.preview.append(
                ("更正旧资料" if data.get("correction") else "从本次起变更称呼")
                + " · "
                + change.name
                + " · "
                + change.caption
                + " · "
                + "、".join(aliases)
            )
            return [source.id], dict(
                name=change.name,
                caption=change.caption,
                aliases=aliases,
                correction=data.get("correction", False),
            )
        if op == "assign_contact":
            word = data.get("name")
            check(
                data.keys() <= allowed | {"name"}
                and len(refs) == 1
                and text(word, 48)
                and any(
                    c["name"] == word and c["id"] == refs[0] and c["assignable"]
                    for c in self.index.loose
                ),
                "person_target",
            )
            self.book.preview.append(
                "只将本份原件中的「"
                + word
                + "」归入 "
                + source.name
                + "。不自动认定其他同名者。"
            )
            return [source.id], dict(name=word, edition=refs[0])
        if op == "merge_people":
            check(data.keys() <= allowed | {"into"}, "arguments")
            dest = self.subject(data.get("into"))
            check(
                source.id != dest.id and not (source.native and dest.native),
                "person_target",
            )
            if source.native:
                source, dest = dest, source
            check(len(self.journal.families[source.id]) == 1, "person_undo")
            self.book.preview.append(
                "并入 "
                + dest.name
                + "（"
                + self.index.codes[dest.id]
                + "），保留原有编号与依据。内部关系不再连线。"
            )
            return [source.id, dest.id], {}
        check(
            op == "split_person"
            and data.keys() <= allowed | {"into", "items", "name", "caption"},
            "arguments",
        )
        items = set(strings(data.get("items", []), 64))
        editions = {p.note.id: p for p in source.papers}
        entries = {
            v["id"]: v["edition"]
            for v in self.entries[source.id]
            if not v.get("maintained")
        }
        chosen = {entries.get(i, i) for i in items}
        check(
            chosen
            and chosen <= editions.keys()
            and (source.native or len(chosen) < len(editions)),
            "person_split",
        )
        values = dict(editions=sorted(chosen))
        ids = [source.id]
        if data.get("into"):
            dest = self.subject(data["into"])
            check(
                source.id != dest.id
                and not any(
                    dest.id in editions[i].members() for i in chosen
                ),
                "person_split",
            )
            ids.append(dest.id)
        else:
            person = Person(
                data.get("name", source.name), data.get("caption", "单独核对"), ()
            )
            values.update(
                created=token("auto", self.rid, "split"),
                name=person.name,
                caption=person.caption,
            )
        for edition in sorted(chosen):
            self.book.preview.append(
                "整份转移本人的经历和资料 · "
                + editions[edition].note.title
                + " · "
                + edition[-6:]
            )
        return ids, values

    def amend(self, refs):
        """功能名：记录独立认知、经历或正式关系。适用条件：提供可用原件。子功能：区分撤回、改错和结束。不适用条件：推测不能登记关系。"""
        data = self.data
        op = self.op
        origin = data.get("origin")
        vals = {}
        if op in PARTS or op in ("change_relation", "correct_relation"):
            check(
                type(origin) is str and origin in ORIGINS and origin != "legacy",
                "person_origin",
            )
            vals.update(origin=origin)
        if op in ("person_info", "experience"):
            check(
                data.keys()
                <= ATTACH_FIELDS | {"person", "topic", "statement", "commitment", "role", "conflicts"},
                "arguments",
            )
            card = self.subject(data.get("person"))
            topic = data.get("topic", self.d.view.live[refs[0]].title[:32])
            statement = data.get("statement")
            check(
                text(topic, 32)
                and type(data.get("commitment", False)) is bool
                and (
                    text(statement, 2048) or statement is None and origin != "inference"
                ),
                "person_info",
            )
            if op == "experience":
                check(text(data.get("role"), 24), "person_info")
                vals["role"] = data["role"]
            conflicts = strings(data.get("conflicts", []))
            check(
                set(conflicts)
                <= {r["id"] for r in self.entries[card.id] if r["kind"] != "relation"},
                "person_info",
            )
            vals.update(
                topic=topic,
                statement=statement,
                commitment=data.get("commitment", False),
                conflicts=conflicts,
            )
            check(
                not any(
                    x["operation"] == op
                    and x["people"] == [card.id]
                    and set(x["basis"]) == set(refs)
                    and x["values"] == vals
                    and not x.get("reversed")
                    for key, x in self.journal.cases.items() if key in self.journal.applied
                ),
                "duplicate_item",
            )
            self.book.preview.append(
                ORIGINS[origin] + " · " + topic + " · " + (statement or "")[:160]
            )
            return [card.id], vals, refs
        if op == "relation":
            check(
                data.keys() <= ATTACH_FIELDS | {"left", "right", "label", "symmetric"},
                "arguments",
            )
            people = [self.subject(data.get(k)).id for k in ("left", "right")]
            check(people[0] != people[1], "person_link")
        else:
            target = data.get("target")
            check(
                key(target)
                and data.keys() <= COMMON | {"basis", "label", "symmetric", "origin"},
                "arguments",
            )
            matches = [
                r
                for group in self.entries.values()
                for r in group
                if r["id"] == target
            ]
            # 同一关系会出现在双方名下。不同人物或不同主题可能共用旧条目编号，
            # 不能据此推断要修改哪一条，传入版本也不能排除同版的不同主题。
            identities = {
                (r["kind"], r["edition"], r.get("person"), r.get("topic"), r.get("left"), r.get("right"))
                for r in matches
            }
            check(len(identities) <= 1, "ambiguous_target")
            item = matches[0] if matches else None
            check(
                item and (item["kind"] == "relation") == (op != "remove_person_info"),
                "person_target",
            )
            if target.startswith("detail."):
                owners = [(GROUP, rid) for rid in self.journal.cases if token("detail", rid) == target]
                check(len(owners) == 1, "person_target")
                self.d.collaborate(data, operations=owners)
            check(
                not data.get("version") or data["version"] == item["version"],
                "stale_snapshot",
            )
            check(not item.get("ended") or op in WITHDRAW, "person_target")
            people = (
                [item["left"], item["right"]]
                if item["kind"] == "relation"
                else [item["person"]]
            )
            for k in people:
                if k not in SELF:
                    self.subject(k)
            if item["kind"] == "relation":
                from .portrait_links import combine
                shown = combine(self.d, self.entries[people[0]])
                companions = {s["id"] for g in shown if g["id"] == target for s in g.get("support", ())} - {target}
                if companions:
                    vals["companions"] = []
                    for r in self.entries[people[0]]:
                        if r["id"] not in companions:
                            continue
                        self.records.update(s["id"] for s in r["sources"])
                        self.book.pin("portrait_line", r["id"], r["version"])
                        vals["companions"].append([r["id"], r["edition"]])
                    self.d.collaborate(data, operations=[(GROUP, rid) for rid in self.journal.cases
                                                         if token("detail", rid) in companions])
                    self.book.preview.append("同一段关系的多份依据将一起处理。")
            vals.update(target=target, edition=item["edition"])
            self.book.pin("portrait_line", target, item["version"])
            self.book.preview.append(
                "当前 · "
                + item.get("label", item["topic"])
                + " · "
                + item["statement"][:100]
            )
            refs = list(dict.fromkeys([*refs, item["edition"]]))
            self.records.update(refs)
            if op in WITHDRAW or op == "end_relation":
                self.book.preview.append(
                    "仅移除这条关联。"
                    if op in WITHDRAW
                    else "从本次起结束，保留此前的关系。"
                )
                return people, vals, refs
        check(
            origin in ("user", "observed", "self_report")
            and text(data.get("label"), 32)
            and type(data.get("symmetric", False)) is bool,
            "person_link",
        )
        vals.update(label=data["label"], symmetric=data.get("symmetric", False))
        if op == "relation":
            check(len({self.people.source(r)["matter"] for r in refs}) == 1, "person_link")
        scope = (self.people.source(refs[0])["matter"] if op == "relation"
                 else item.get("relation_matter", item["matter"]))
        vals["relation_matter"] = scope
        slot = relation_key(*people, vals["label"], vals["symmetric"], scope)
        from .portrait_links import key_for
        matching = [r for r in self.entries[people[0]] if r["kind"] == "relation"
                    and not r.get("ended") and key_for(r) == slot and r["id"] != vals.get("target")]
        if matching:
            known = {s["id"] for r in matching for s in r["sources"]}
            check(op == "relation" and set(refs) - known, "duplicate_relation")
            self.book.preview.append("补充这段关系的独立依据，不重复展示。")
        self.book.preview.append(
            ("更正原有关系" if op == "correct_relation" else "登记关系")
            + " · "
            + data["label"]
            + " · "
            + ORIGINS[origin]
        )
        return people, vals, refs


def hints(d, data):
    """功能名：核对可选参与者提示。适用条件：助手提供原话中的称呼或分工。
    子功能：逐字核对、校验现有编号及同一分句的角色。不适用条件：不从附注创造姓名、经验或关系。
    """
    import re
    from .portrait_names import DROP, allowed, find_names, narrative, supplement, supported_role

    rows = data["participants"]
    body = data.get("content")
    check(
        type(rows) is list
        and 0 < len(rows) <= 16
        and text(body, 16000)
        and not DROP.search(body),
        "contact_hint",
    )
    out = {}
    lookup = None
    body = narrative(body, data.get("title"))
    checked = set()
    for row in rows:
        check(
            type(row) is dict and {"name"} <= row.keys() <= {"name", "person", "role"},
            "contact_hint",
        )
        name = row["name"]
        check(
            text(name, 48)
            and name == name.strip()
            and name in body
            and allowed(name)
            and name not in checked
            and not re.search(r"[，。；\r\n]", name),
            "contact_hint",
        )
        checked.add(name)
        if "role" in row:
            check(text(row["role"], 24), "contact_hint")
        if "person" in row:
            check(key(row["person"]), "contact_hint")
    mentions = supplement(body, find_names(body), checked)
    for row in rows:
        name = row["name"]
        if not any(m.name == name for m in mentions):
            check(any(name in m.name for m in mentions), "contact_hint")
            # 短名不能借已绑定的另一人编号，未绑定时按完整原话整理。
            check("person" not in row, "contact_hint")
            continue
        details = {}
        if "role" in row:
            if supported_role(body, mentions, name, row["role"]):
                details["role"] = row["role"]
            else:
                # 已明确指向的人仍须通过下方权限核对。孤立且无法核对归属的指派仍拒绝。
                check("person" in row or len(rows) > 1 or any(
                    m.name == name and re.search(r"(?:同事|同学|朋友|记住|老师|同伴)$", body[:m.start])
                    for m in mentions), "contact_hint")
        if "person" in row:
            ident = row["person"]
            if lookup is None:
                from .work_people import People

                lookup = Portraits(People(d))
            card = lookup.cards.get(ident)
            check(
                card
                and name in (card.name, *card.aliases)
                and not card.scope
                and data.get("area", "work") == "work",
                "contact_hint",
            )
            d.book.pin("person_hint", ident, lookup.journal.version(ident))
            details["person"] = ident
        out[name] = details
    return out


def review_hints(data):
    """功能名：逐项回报附注核对。适用条件：原申请已通过编号与范围检查。
    子功能：区分完整姓名、仅原话和未采信分工。不适用条件：不扩展到其他人的卡片和资料。
    """
    from .portrait_names import find_names, narrative, supplement, supported_role

    rows = data.get("participants", ())
    if not rows:
        return []
    body = narrative(data.get("content", ""), data.get("title"))
    mentions = supplement(body, find_names(body), (h["name"] for h in rows))
    result = []
    for row in rows:
        name = row["name"]
        if not any(m.name == name for m in mentions):
            names = sorted({m.name for m in mentions if name in m.name})
            result.append(dict(name=name, used=False, original=names,
                               hint="姓名只在较长的称呼中出现，未关联短名，按原话整理。"))
        elif "role" in row and not supported_role(body, mentions, name, row["role"]):
            result.append(dict(name=name, used=True, role_used=False,
                               hint="保留人物原话，分工没有得到原文支持，未作为现职。"))
        else:
            result.append(dict(name=name, used=True, role_used="role" in row))
    return result


def reflect(data):
    """功能名：组织单独的人物认知。适用条件：明确提供对应编号和核查来源。
    子功能：强制保留主观标记和适用条件。不适用条件：不把反思登记为关系或修改人格。
    """
    check(
        {"person", "kind", "basis", "content", "condition"}
        <= data.keys()
        <= {
            "title",
            "person",
            "kind",
            "basis",
            "content",
            "condition",
            "reason",
            "cross",
        }
        and text(data["condition"], 512)
        and text(data["content"], 1500)
        and text(data.get("title", "人物认知"), 32),
        "person_info",
    )
    return dict(
        part="person_info",
        origin="inference",
        person=data["person"],
        basis=data["basis"],
        topic=data.get("title", "人物认知"),
        statement=data["content"] + "（适用条件：" + data["condition"] + "）",
        **{field: data[field] for field in ("reason", "cross") if field in data},
    )
