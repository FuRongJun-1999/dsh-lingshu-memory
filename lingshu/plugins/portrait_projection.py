"""按当前权限和来源回放人物调整。"""

from ..kernel.ledger import digest
from .portrait_links import original_matter
from .portrait_history import INVERSE, SELF, timeline
from .portrait_safety import LINKED, evidence_versions, related, requirements
from .work_people import PARTS, WITHDRAW, ORIGINS

GROUP = "portrait_action"
STRUCTURE = ("merge_people", "split_person", "edit_person", "assign_contact")


def token(prefix, *parts):
    """功能名：生成派生条目的局部编号。适用条件：输入包含原件稳定编号或实例。
    子功能：对有序成分摘要，分开人、事件、线索与归属。不适用条件：编号不是访问凭证。
    """
    return prefix + "." + digest(list(parts))[:32]


class Journal:
    """针对当前可见资料重放，不能据历史授权扩大当前范围。"""

    def __init__(self, index):
        """功能名：按顺序重放。适用条件：原件有效性和权限已经核对。子功能：绑定版本和受影响的人。不适用条件：不恢复失效依据。"""
        self.index = index
        self.book = index.d.book
        self.redirect = {}
        self.cases = {}
        self.applied = set()
        self.suspended = set()
        self.extra = []
        self.families = {k: [k] for k in index.cards}
        self.original = {
            k: (s.name, s.caption, list(s.aliases)) for k, s in index.cards.items()
        }
        for rid, case in self.book.items(GROUP):
            if (
                index.d.who
                and not index.d.cross
                and self.book.origins.get((GROUP, rid)) not in ("", index.d.who.sid)
            ):
                continue
            refs = requirements(case)
            accessible = {r for r in refs if (index.eligible is None or r in index.eligible)
                          and index.d.allows(r, index.d.cross)
                          and index.d.allows(index.d.roots.get(r, r), index.d.cross)}
            if case["operation"] == "relation" and case.get("sources") and accessible:
                available = [r for r in case["basis"] if r in accessible and index.people.source(r)
                             and case["sources"].get(r) == evidence_versions(index.d, [r])]
                if available:
                    case = dict(case, basis=available, proof=evidence_versions(index.d, available))
                    refs = set(available)
            if not refs <= accessible:
                continue
            visible = all(index.people.source(ref) for ref in refs)
            people = all(k in index.cards or k in SELF for k in case["people"])
            if not visible or not people:
                # 仅在允许核对全部原件归属的无筛选目录保留最少的操作回执。
                if index.eligible is None and (any(k in index.cards for k in case["people"])
                                               or not case.get("reversed") and case["operation"] in PARTS):
                    self.cases[rid] = case
                    self.suspended.add(rid)
                continue
            self.cases[rid] = case
            if case.get("reversed"):
                continue
            operation = case["operation"]
            if operation not in (*WITHDRAW, "end_relation"):
                proof = case.get("proof")
                if not proof:
                    # 旧调整未记录有效性边界。只使用原操作当时可核实的资料。
                    original = self.book.history[GROUP, rid][0]
                    proof = evidence_versions(index.d, refs, through=original["at"])
                    if operation in LINKED and not related(index, case["people"], case["basis"]):
                        self.suspended.add(rid)
                        continue
                if not proof or evidence_versions(index.d, refs) != proof:
                    self.suspended.add(rid)
                    continue
            if operation in STRUCTURE:
                if self.arrange(rid, case):
                    self.applied.add(rid)
                else:
                    self.suspended.add(rid)
            else:
                self.extra.append((rid, case))
        self.families = {
            i: members for i, members in self.families.items() if i in index.cards
        }

    def arrange(self, rid, case):
        """功能名：按原件改变归属。适用条件：人员均可见。子功能：姓名修订、归并、按份拆出、核对线索。不适用条件：不盲分同名材料。"""
        index = self.index
        op = case["operation"]
        changes = case["values"]
        source = index.cards[case["people"][0]]
        if op == "edit_person":
            source.name, source.caption, source.aliases = (
                changes["name"],
                changes["caption"],
                list(changes["aliases"]),
            )
            return True
        if op == "assign_contact":
            for paper in index.sources:
                if paper.note.id != changes["edition"]:
                    continue
                word = changes["name"]
                if word not in paper.uncertain or word in paper.repeated:
                    continue
                paper.participants[word] = source.id
                paper.uncertain.discard(word)
                index.loose[:] = [
                    r
                    for r in index.loose
                    if (r["id"], r["name"]) != (paper.note.id, word)
                ]
                if all(p.root != paper.root for p in source.papers):
                    source.papers.append(paper)
                return True
            return False
        if len(case["people"]) == 2:
            target = index.cards[case["people"][1]]
        else:
            ident = changes["created"]
            target = type(source)(
                ident,
                changes["name"],
                changes["caption"],
                [],
                source.scope,
                "已核对归属",
            )
        selected = [
            p
            for p in source.papers
            if op == "merge_people" or p.note.id in changes["editions"]
        ]
        if not selected or (op == "split_person" and len(selected) != len(changes["editions"])):
            return False
        if (
            op == "split_person"
            and len(selected) == len(source.papers)
            and not source.native
        ):
            return False
        if op == "merge_people":
            self.redirect[source.id] = target.id
            self.families[target.id].extend(self.families[source.id])
            for word in (source.name, *source.aliases):
                if word != target.name and word not in target.aliases:
                    target.aliases.append(word)
            del index.cards[source.id]
        if target.id not in index.cards:
            index.cards[target.id] = target
            self.families[target.id] = [target.id]
            self.original[target.id] = (target.name, target.caption, [])
        existing = {p.root for p in target.papers}
        for paper in selected:
            paper.participants = {
                w: target.id if i == source.id else i
                for w, i in paper.participants.items()
            }
            paper.located = {
                pos: target.id if i == source.id else i
                for pos, i in paper.located.items()
            }
            if paper.root not in existing:
                target.papers.append(paper)
        moved = {p.root for p in selected}
        source.papers[:] = [p for p in source.papers if p.root not in moved]
        return True

    def main(self, k):
        """功能名：查找当前主档。适用条件：已经重放。子功能：跟随有向归并。不适用条件：不把别名当编号。"""
        while k in self.redirect:
            k = self.redirect[k]
        return k

    def version(self, k):
        """功能名：计算归属快照。适用条件：目标可见。子功能：包括原件版号、姓名和调整版本。不适用条件：不回传未授权来源。"""
        s = self.index.cards[k]
        return digest(
            [
                k,
                s.name,
                s.caption,
                s.aliases,
                [p.note.id for p in s.papers],
                [
                    self.book.current(GROUP, i)["version"]
                    for i, r in self.cases.items()
                    if self.involves(k, r)
                ],
            ]
        )

    def involves(self, k, case):
        """功能名：判断调整范围。适用条件：已经重放。子功能：考虑拆出和合并。不适用条件：不基于显示名。"""
        return (
            any(self.main(i) == k for i in case["people"])
            or case["values"].get("created") == k
        )

    def describe(self, row, expand):
        """功能名：补齐核对历史。适用条件：查看可见联系人。子功能：给出发起人、时间、依据和理由。不适用条件：不回填已失效原文。"""
        k = row["id"]
        for rid, case in self.cases.items():
            if not self.involves(k, case):
                continue
            original = self.book.history[GROUP, rid][0]
            if rid in self.suspended:
                row["changes"].append(dict(
                    id=rid, operation=case["operation"], at=original["at"],
                    reversed=case.get("reversed", False), suspended=True,
                    hint="依据已变化，暂未采用。可撤销本次整理，或按现有原件重新核对。"
                ))
                continue
            meta = dict(
                id=rid,
                operation=case["operation"],
                at=original["at"],
                author=original["author"],
                reason=original["reason"],
                reversed=case.get("reversed", False),
                people=case["people"],
            )
            row["changes"].append(meta)
            for change in self.book.history[GROUP, rid]:
                row["cards"][0]["timeline"].append(
                    dict(
                        action="undo_people"
                        if change["values"].get("reversed")
                        else case["operation"],
                        author=change["author"],
                        at=change["at"],
                        reason=change["reason"],
                        actor=change["actor"],
                        basis=[
                            self.index.people.source(r, expand == k)
                            for r in case["basis"]
                        ],
                    )
                )
            if case["operation"] == "edit_person" and not case.get("reversed"):
                row["cards"][0]["editions"].append(
                    dict(
                        **case["values"],
                        at=original["at"],
                        occurred=original["at"],
                        author=original["author"],
                    )
                )
        for ident in self.families[k][1:]:
            name, caption, aliases = self.original[ident]
            row["cards"].append(
                dict(
                    id=ident,
                    name=name,
                    caption=caption,
                    aliases=aliases,
                    basis=[],
                    occasion="合并前",
                    timeline=[],
                    editions=[],
                )
            )

    def entries(self, expand=None):
        """功能名：投影经历和变动。适用条件：有权查看的联系人。子功能：区分纠正、变更、结束和撤回。不适用条件：不让推断成为正式关系。"""
        output = timeline(self.index, expand=expand)
        for rid, case in self.extra:
            self.suspended.add(rid)
            op = case["operation"]
            vals = case["values"]
            saved = self.book.history[GROUP, rid][0]
            ident = token("detail", rid)
            people = [self.main(k) for k in case["people"]]
            if len(set(people)) != len(people):
                continue
            if not all(i in self.index.cards or i in SELF for i in people):
                continue
            sources = [
                self.index.people.source(ref, expand == ident) for ref in case["basis"]
            ]
            previous = None
            if op not in PARTS:
                previous = next(
                    (
                        r
                        for r in output[people[0]]
                        if r["id"] == vals["target"] and r["edition"] == vals["edition"]
                    ),
                    None,
                )
                if not previous:
                    continue
                self.applied.add(rid)
                self.suspended.discard(rid)
                linked = [previous] + [r for r in output[people[0]] if
                                       [r["id"], r["edition"]] in vals.get("companions", [])]
                if op in WITHDRAW or op == "correct_relation":
                    for k in people:
                        if k in output:
                            output[k][:] = [r for r in output[k] if r not in linked]
                    if op in WITHDRAW:
                        continue
                else:
                    for changed in linked:
                        changed.update(ended=saved["at"], end_label="变更登记", end_documented=True, end_source=rid)
                    if op == "end_relation":
                        continue
            self.applied.add(rid)
            self.suspended.discard(rid)
            kind = op if op in PARTS else "relation"
            first = sources[0]
            origin = vals["origin"]
            stamp = previous["at"] if op == "correct_relation" else saved["at"]
            row = dict(
                id=ident,
                automatic=True,
                maintained=True,
                edition=first["id"],
                kind=kind,
                at=stamp,
                author=saved["author"],
                origin=origin,
                origin_label=ORIGINS[origin],
                matter=first["matter"],
                path=first["path"],
                sources=sources,
                topic=vals.get("topic") or first["title"],
                statement=vals.get("statement") or first["title"],
                commitment=vals.get("commitment", False),
                role=vals.get("role"),
                verified=False,
                ended=None,
                editions=[],
                timeline=[],
                check="主观认知，需核对"
                if origin in ("inference", "third_party")
                else None,
            )
            if previous:
                row["editions"].append(
                    dict(
                        occurred=previous["at"],
                        at=previous["at"],
                        author=previous["author"],
                        label=previous.get("label"),
                    )
                )
            if kind == "relation":
                left, right = people
                label = vals["label"]
                row.update(
                    left=left,
                    right=right,
                    relation_matter=vals.get("relation_matter") or original_matter(
                        self.index.d, first["id"], through=saved["at"]),
                    left_label=self.index.cards[left].name,
                    right_label=SELF.get(right) or self.index.cards[right].name,
                    label=label,
                    symmetric=vals["symmetric"],
                    reverse=label if vals["symmetric"] else INVERSE.get(label),
                )
            else:
                row.update(person=people[0])
                if vals.get("conflicts"):
                    row["check"] = "材料相互矛盾，请对照原件"
                    for r in output[people[0]]:
                        if r["id"] in vals["conflicts"]:
                            r.update(check=row["check"], verified=False)
            for k in people:
                if k not in SELF:
                    output[k].insert(0, row)
        for rows in output.values():
            for r in rows:
                r["version"] = digest(
                    [
                        r["id"],
                        r["edition"],
                        r.get("ended"),
                        r.get("person"),
                        r.get("left"),
                        r.get("right"),
                    ]
                )
        return output
