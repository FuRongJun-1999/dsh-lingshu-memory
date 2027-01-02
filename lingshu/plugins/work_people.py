"""按可见范围汇总原生人物、资料、关系与可逆的归属修订。"""

from __future__ import annotations

from dataclasses import asdict, replace
from collections import defaultdict

from ..kernel.ledger import digest, loads
from ..kernel.model import check, key
from .contact_records import (
    NETWORK_KINDS,
    Person,
    Relation,
    Experience,
    records,
    tentative,
)
from .contact_sources import source_ok
from .matching import clean as normalized

ORIGINS = {
    "self_report": "本人自述",
    "user": "用户提供",
    "observed": "实际观察",
    "third_party": "第三方转述",
    "inference": "AI 推断",
    "legacy": "旧版登记",
}
OCCASIONS = {
    "explicit": "明确要求",
    "long_term": "长期互动",
    "cooperation": "重要合作",
    "commitment": "存在承诺",
}
PARTS = ("person_info", "experience", "relation")
EDITS = ("edit_person", "change_relation", "correct_relation", "end_relation")
RESTORE = ("merge_people", "split_person", "undo_people", "assign_contact")
WITHDRAW = ("withdraw_relation", "remove_person_info")


def fields(data):
    """功能名：找出参与者字段。适用条件：已校验的人物关联控制记录。
    子功能：区分双方和个人经历。不适用条件：不按姓名识别人物。
    """
    return ("left", "right") if isinstance(data, Relation) else ("person",)


def project(book, stable, data):
    """功能名：应用此次可见的人物归属。适用条件：原始人物、经历和直接关系。
    子功能：应用逐项调整，再沿合并指向归并。不适用条件：不重写原链，不把关系当授权。
    """
    if isinstance(data, Person):
        return data
    change = book.get("person_slot", stable) or {}
    result = {}
    for field in fields(data):
        ident = change.get(field, getattr(data, field))
        result[field] = (book.get("person_map", ident) or {}).get("into") or ident
    if isinstance(data, Relation) and result["left"] == result["right"]:
        return None
    return replace(data, **result)


class ContactRows:
    """在当前工作台中为原生关系网呈现归并后的参与者。"""

    def __init__(self, index, book):
        """功能名：准备工作台投影。适用条件：当前版工作台已持有实例锁。
        子功能：复用原生控件解码索引。不适用条件：不修改原始索引或历史回看。
        """
        self.index = index
        self.book = book
        self.revision = tuple(
            entries[-1]["version"]
            for (group, _), entries in book.history.items()
            if group in ("person_map", "person_slot")
        )

    def rows(self, view):
        """功能名：列出当前原生人物记录。适用条件：工作台查询当前关系网。
        子功能：过滤已并入卡片和内部关系。不适用条件：不将未获证实的线索升级成证据。
        """
        raw = self.index.rows(view)
        available = {i for i, _, data, _ in raw if isinstance(data, Person)}
        output = []
        for i, row, data, chain in raw:
            if (
                isinstance(data, Person)
                and (self.book.get("person_map", i) or {}).get("into") in available
            ):
                continue
            item = project(self.book, i, data)
            if item is not None:
                output.append((i, row, item, chain))
        return tuple(output)


class People:
    """读取当前卡片并保留原卡映射与查证线索。"""

    def __init__(self, d, *, archived=False, source_scope=None, native_scope=None):
        """功能名：核对当前人物集合。适用条件：已按聊天权限过滤的目录。
        子功能：建立同名且互异的主体、现行关联、已结束关系和来源索引。不适用条件：不交付不可见原件或失效结论。
        """
        self.d = d
        self.source_scope = source_scope
        self.book = d.book
        self.cards = {
            i: p
            for i, p in d.people.items()
            if (native_scope is None or i in native_scope)
            and d.valid(i) and (archived or not d.inactive(d.placement(i)["matter"]))
        }
        self.mapped = {
            i: (self.book.get("person_map", i) or {}).get("into") for i in self.cards
        }
        self.main = {i: m if m in self.cards else i for i, m in self.mapped.items()}
        self.families = defaultdict(list)
        for i, m in self.main.items():
            self.families[m].append(i)
        self.all = {}
        self.rows = {}
        self.members = defaultdict(list)
        if not all(("contacts", k) in d.view.enabled for k in NETWORK_KINDS):
            return
        for i, row, data, chain in records(d.view, include_expired=True):
            if isinstance(data, Person):
                continue
            self.all[i] = row, data, chain
            if not (d.allows(i, d.cross) and d.allows(row.note.id, d.cross)):
                continue
            if any(getattr(data, k) not in self.cards for k in fields(data)):
                continue
            mapped = project(self.book, i, data)
            if not mapped or any(
                getattr(mapped, k) not in self.cards for k in fields(mapped)
            ):
                continue
            if row.state != "expired" and (
                i not in d.links and i not in d.supplement or not d.valid(i)
            ):
                # 单独核实同段关系的多份原件，一份过期不废掉其他独立证明。
                if not (isinstance(data, Relation) and i not in d.blocked and i in d.entries
                        and i not in d.disputed and self.refs(i, data)):
                    continue
            main = (self.book.get("record", i) or {}).get("matter")
            if main and (main not in d.matters or not archived and d.inactive(main)):
                continue
            refs = self.refs(i, data)
            if not refs or not all(self.source(k) for k in refs):
                continue
            self.rows[i] = row, mapped, chain
            for k in fields(mapped):
                self.members[getattr(mapped, k)].append(i)

    def source(self, ref, full=False):
        """功能名：回到确切来源。适用条件：人物页、直接关联及其全部依据。
        子功能：按原版、归档、事项和授权重查，按需展开正文。不适用条件：不自动改引新版本。
        """
        if self.source_scope is not None and ref not in self.source_scope:
            return None
        d = self.d
        i = d.roots.get(ref)
        if (
            i not in d.live
            or d.live[i].note.id != ref
            or not d.valid(i)
            or not d.allows(ref, d.cross)
        ):
            return None
        m = d.placement(i)["matter"]
        if m not in d.matters or d.inactive(m):
            return None
        n = d.live[i].note
        item = dict(
            id=ref,
            record=i,
            title=n.title,
            kind=n.kind,
            at=n.occurred.isoformat(),
            author=d.assigned[ref].marker(),
            matter=m,
            path=d.path(m),
            source=n.source,
        )
        if full:
            item["content"] = n.body
        return item

    def refs(self, i, data):
        """功能名：列举直接来源号。适用条件：关系、人物资料及经历。
        子功能：保留原始依据与额外校对材料。不适用条件：不以关系人其他经历补证。
        """
        base = data.evidence if isinstance(data, Relation) else (data.source,)
        refs = list(dict.fromkeys((*base, *(self.book.get("contact_detail", i) or {}).get("basis", []))))
        if isinstance(data, Relation):
            return [k for k in refs if self.source(k)]
        return refs

    def label(self, i):
        """功能名：显示人物辨认信息。适用条件：选择同名卡或关联人物。
        子功能：姓名、备注与短号并列。不适用条件：短号不能代替正式卡号。
        """
        p = self.cards[i]
        return " · ".join(filter(None, (p.name, p.caption, i[-6:])))

    def version(self, i):
        """功能名：固定人物当前状态。适用条件：编辑或调整归属前。
        子功能：绑定真实版号、登记、合并及拆分状态。不适用条件：不替代对依据的逐条重查。
        """
        d = self.d
        row = (d.entries[i] if i in d.people else self.all[i])[0]
        return digest(
            [
                row.note.id,
                row.state,
                *[
                    (self.book.current(group, i) or {}).get("version")
                    for group in (
                        "record",
                        "person_map",
                        "person_slot",
                        "contact_detail",
                    )
                ],
            ]
        )

    def history(self, i):
        """功能名：追溯卡片及关系的各次变动。适用条件：已确定可读的人物或关联。
        子功能：显示原有姓名、任职、别名、关系和登记时间，补充本次操作依据。不适用条件：不暴露已撤回正文或私有依据。
        """
        d = self.d
        rows = []
        for v in d.control_versions.get(i, ()):
            n = v.note
            if not d.allows(n.id, d.cross) or v.archived or v.state == "withdrawn":
                continue
            data = loads(n.body)
            if n.kind == "person":
                sample = {k: data[k] for k in ("name", "caption", "aliases")}
            elif n.kind == "relation":
                sample = dict(label=data["label"])
            else:
                sample = {k: data[k] for k in ("role", "topic") if k in data}
            rows.append(
                dict(
                    edition=n.id,
                    author=d.assigned[n.id].marker(),
                    at=v.known.isoformat(),
                    occurred=n.occurred.isoformat(),
                    state=v.state,
                    **sample,
                )
            )
        timeline = []
        for group in ("contact_detail", "person_map", "person_slot"):
            for v in self.book.history.get((group, i), ()):
                values = v["values"]
                basis = [self.source(k) for k in values.get("basis", [])]
                usable = all(basis)
                timeline.append(
                    dict(
                        at=v["at"],
                        author=v["author"],
                        action=values.get("action", group),
                        reason=v["reason"] if usable else "依据已变化，请重新核对",
                        basis=basis if usable else [],
                        actor=v["actor"],
                    )
                )
        return dict(editions=rows, timeline=sorted(timeline, key=lambda v: v["at"]))

    def item(self, i, expand=None):
        """功能名：分列认知、关系与经历。适用条件：有确切原件的现行或已结束条目。
        子功能：注明来源、时间、角色和证据状态。不适用条件：推断和普通笔记均不成为已核准事实。
        """
        row, data, _ = self.rows[i]
        saved = self.book.get("contact_detail", i) or {}
        refs = self.refs(i, data)
        sources = [self.source(k, expand == i) for k in refs]
        origin = saved.get("origin", "legacy")
        relation = isinstance(data, Relation)
        kind = (
            "relation"
            if relation
            else "experience"
            if isinstance(data, Experience)
            else "person_info"
        )
        original = self.all[i][1]
        record = self.book.get("record", i) or {}
        main = record.get("matter", sources[0]["matter"])
        result = dict(
            id=i,
            edition=row.note.id,
            version=self.version(i),
            kind=kind,
            origin=origin,
            origin_label=ORIGINS[origin],
            at=row.note.occurred.isoformat(),
            ended=row.note.until.isoformat() if row.note.until else None,
            author=self.d.assigned[row.note.id].marker(),
            original={k: getattr(original, k) for k in fields(data)},
            topic=saved.get("topic") or getattr(data, "topic", sources[0]["title"]),
            statement=saved.get("statement") or sources[0]["title"],
            role=getattr(data, "role", None),
            matter=main,
            path=self.d.path(main) if main in self.d.matters else sources[0]["path"],
            sources=sources,
            commitment=any(r["kind"] in ("promise", "agreement") for r in sources)
            or saved.get("commitment", False),
            verified=not tentative(row.note)
            and origin not in ("inference", "third_party")
            and not saved.get("statement")
            and all(source_ok(self.d.view, k, data.matter) for k in refs),
            check="AI 推断，需核对" if origin == "inference" else None,
            conflicts=[v for v in saved.get("conflicts", []) if v in self.rows],
            **self.history(i),
        )
        if relation:
            result.update(
                relation_matter=saved.get("relation_matter", main),
                left=data.left,
                right=data.right,
                label=data.label,
                symmetric=data.symmetric,
                left_label=self.label(data.left),
                right_label=self.label(data.right),
            )
        else:
            result.update(person=data.person)
        return result

    def details(self, i, expand=None):
        """功能名：打开人物卡及归属历史。适用条件：通过稳定人物编号定位。
        子功能：跨事项归集可用来源，分开同题分歧、明确矛盾和已结束关系。不适用条件：不按同名自动合并。
        """
        items = [self.item(k, expand) for k in self.members[i]]
        by_id = {v["id"]: v for v in items}
        groups = defaultdict(list)
        for r in items:
            if r["kind"] != "relation":
                groups[" ".join(r["topic"].casefold().split())].append(r)
            for conflict in r["conflicts"]:
                if conflict in by_id:
                    for x in (r, by_id[conflict]):
                        x.update(check="材料相互矛盾，请对照原件", verified=False)
        for rows in groups.values():
            if len({r["statement"] for r in rows}) > 1:
                for r in rows:
                    r.update(verified=False, check=r["check"] or "同题内容不同，请核对")
        cards = []
        for k in self.families[i]:
            detail = self.book.get("contact_detail", k) or {}
            cards.append(
                dict(
                    id=k,
                    **asdict(self.cards[k]),
                    **self.history(k),
                    occasion=OCCASIONS.get(detail.get("occasion"), "既有人物卡"),
                    basis=[
                        s
                        for ref in detail.get("basis", [])
                        if (s := self.source(ref, expand == k))
                    ],
                )
            )
        changes = []
        for token, case in self.book.items("people_change"):
            if not all(k in self.cards for k in case["people"]):
                continue
            if any(k in self.families[i] for k in case["people"]):
                changes.append(
                    dict(
                        id=token,
                        operation=case["operation"],
                        people=case["people"],
                        reversed=case.get("reversed", False),
                        at=self.book.current("people_change", token)["at"],
                    )
                )
        retired = []
        for key, meta in self.book.items("contact_detail"):
            if (
                meta.get("action") not in WITHDRAW
                or key in self.rows
                or not self.d.allows(key, self.d.cross)
            ):
                continue
            if i in [self.main.get(p) for p in meta.get("people", [])]:
                last = self.book.current("contact_detail", key)
                retired.append(
                    dict(
                        id=key,
                        action=meta["action"],
                        at=last["at"],
                        reason=last["reason"],
                        basis=[
                            s
                            for ref in meta.get("basis", [])
                            if (s := self.source(ref))
                        ],
                        author=last["author"],
                    )
                )
        return dict(cards=cards, entries=items, changes=changes, withdrawn=retired)

    def query(self, data, *, unpaged=False):
        """功能名：查卡和辨别同名人物。适用条件：按关键词查询、按正式编号查详情。
        子功能：原卡号可追到当前归属，保留异名及同名候选。不适用条件：不用姓名授权写入。
        """
        params = dict(data)
        target = params.get("target")
        expand = params.pop("entry", None)
        check(expand is None or target and key(expand), "arguments")
        if target:
            check(key(target), "person_target")
            params["target"] = self.main.get(target, target)
        requested = params.get("limit", 30)
        check(
            type(requested) is int
            and 1 <= requested <= 100
            or requested == "local"
            and self.d.who is None,
            "arguments",
        )
        result = self.d.query(params, restrict=set(self.cards), unpaged=True)
        limit = len(result["items"]) if requested == "local" else requested
        names = set()
        ambiguous = False
        items = []
        done = set()
        for card in result["items"]:
            i = self.main[card["id"]]
            if i in done:
                continue
            done.add(i)
            summary = self.d.summary(i)
            name = normalized(summary["name"])
            ambiguous |= name in names
            names.add(name)
            if not unpaged and len(items) >= limit:
                continue
            summary.update(
                label=self.label(i),
                person_version=self.version(i),
                members=self.families[i],
                count=len(self.members[i]),
            )
            if target:
                summary.update(requested=target, **self.details(i, expand))
            items.append(summary)
        result["items"] = items
        result["truncated"] = len(done) > limit
        if ambiguous:
            result.update(
                ambiguous=True, hint="有同名人物，请核对备注和卡号后选择。尚未合并。"
            )
        if result["truncated"]:
            result["hint"] = result.get("hint", "") + "还有匹配的人物。请用备注缩小范围，或增大 limit（最多 100）。"
        return result
