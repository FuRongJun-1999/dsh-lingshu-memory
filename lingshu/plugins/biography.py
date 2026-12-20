"""按明确标注生成人物经历。每条以人物编号和原件版本配对，不靠姓名、日期或原话猜测参与者。"""

from __future__ import annotations

from collections import defaultdict

from ..kernel.model import check, key, text
from .life_calendar import calendar_fields, page
from .life_events import TOPICS, life_kind, require_life
from .matching import clean

PIN_ROLES = {
    "profile": "自述关联人",
    "promise": "承诺关联人",
    "interaction": "资料关联人",
    "inference": "推断涉及者",
}


def _listing(rows, offset, limit):
    """功能名：取出一页已经筛选的记录。
    适用条件：偏移和页长均为整数且在规定范围内。
    子功能：切取本页，给出匹配总数和后续页标记。
    不适用条件：不按页长限制原件资格检查。
    """
    check(
        type(offset) is int
        and 0 <= offset <= 1_000_000
        and type(limit) is int
        and 1 <= limit <= 100,
        "budget",
    )
    return {
        "rows": rows[offset : offset + limit],
        "offset": offset,
        "limit": limit,
        "total": len(rows),
        "more": offset + limit < len(rows),
    }


def _source(view, note, kind):
    """功能名：为一份经历生成可定位的目录行。
    适用条件：调用方已经按本次视图判定来源类别。
    子功能：保留原件编号、题名、事项、类别、部件、来源和双时间，推断单列主题。
    不适用条件：不附带原文，不用标题推断参与人。
    """
    return {
        "source": note.id,
        "title": note.title,
        "matter": note.event,
        "kind": note.kind,
        "part": note.part,
        "origin": note.origin,
        "category": kind,
        "topic": "待核推断" if kind == "inference" else TOPICS[note.kind],
        "known": view.editions[note.id].known.isoformat(),
        **calendar_fields(note.occurred),
    }


def sources(view, *, query="", matter=None, offset=0, limit=40):
    """功能名：列出可由持有人标注经历的原件。
    适用条件：人物经历所需部件已经启用，可附加题名、事项与分页条件。
    子功能：按当前视图复核来源，排除推断，按发生时间与编号倒序，返回一页目录行。
    不适用条件：不要求先建立人物关系图，不自动展开正文。
    """
    require_life(view)
    check(query == "" or text(query, 96), "query")
    check(matter is None or text(matter, 96), "matter")
    term = clean(query)
    rows = []
    for k, n in view.live.items():
        if matter is not None and n.event != matter:
            continue
        if term and term not in clean(n.title) and term not in clean(n.event):
            continue
        kind = life_kind(view, k)
        if kind not in (None, "inference"):
            rows.append((n, kind))
    rows.sort(key=lambda r: (r[0].occurred, r[0].id), reverse=True)
    result = _listing(rows, offset, limit)
    result["rows"] = [_source(view, n, kind) for n, kind in result["rows"]]
    return result


_PREVIEW = 16


def _role(link, p):
    """功能名：从该人的角度说明其在关系中的位置。
    适用条件：传入的关系确实涉及该人物。
    子功能：按对称标记和端点生成双方、发起方或指向方的文字。
    不适用条件：不颠倒原来的方向，不推断其他职责。
    """
    side = "发起方" if link["left"] == p else "指向方"
    return link["label"] + " · " + ("双方" if link["symmetric"] else side)


def _credits(row, links, person):
    """功能名：汇总该人在同一份原件中的角色。
    适用条件：已有可用的经历标注、资料指针或关系依据。
    子功能：依次合并手工角色、关联类别和关系角色，去重计数，只展示前十六项。
    不适用条件：不以预览长度替代总数，不自动认领义务。
    """
    roles = {}
    if row["role"]:
        roles[row["role"]] = None
    if row["pinned"]:
        roles[PIN_ROLES[row["category"]]] = None
    for link in links:
        roles[_role(link, person)] = None
    return {"roles": list(roles)[:_PREVIEW], "role_count": len(roles)}


class Biography:
    """只为选中的人物整理经历，分页后再查询同页的共同参与者。"""

    def __init__(self, net):
        """功能名：为当前人物网准备经历查询。
        适用条件：已有同一视图的人物和可见资料。
        子功能：保存本次关系网和视图，确认经历标注所需类型。
        不适用条件：不切换读者或时间，不跨视图拼接经历。
        """
        self.net = net
        self.view = net.view
        require_life(self.view)

    def _person(self, person):
        """功能名：凭稳定编号找到一张可见人物卡。
        适用条件：已指定一个当前人物。
        子功能：核对编号和在册状态后交还对应卡片。
        不适用条件：不按姓名或别名猜测所指对象。
        """
        check(key(person) and person in self.net.people, "missing_target")
        return self.net.people[person]

    def _pending(self, edition, entry):
        """功能名：说明一条经历标注为何需要复核。
        适用条件：已确定来源暂时不可用于正式经历。
        子功能：根据可见反对状态区分争议或其他变动，保留原标注的定位信息。
        不适用条件：不附带反证编号，不替持有人重新标注。
        """
        k = entry.source
        disputed = k in self.view.proofs and self.view.proofs[k].objections
        return {
            "edition": edition,
            "source": k,
            "matter": entry.matter,
            "reason": "disputed" if disputed else "changed",
            "role": entry.role,
            "topic": entry.topic,
        }

    def review(self, *, person, offset=0, limit=40):
        """功能名：分页列出指定人物待核的经历。
        适用条件：人物仍可见且已有经历标注。
        子功能：按当前原件资格重查，挑出不再适用或只能作为推断的标注。
        不适用条件：不将待核记录并入正式经历，不自动撤回。
        """
        self._person(person)
        return _listing(
            [
                self._pending(edition, e)
                for edition, e in self.net.experiences.items()
                if e.person == person
                and life_kind(self.view, e.source) in (None, "inference")
            ],
            offset,
            limit,
        )

    def _bindings(self, sources, *, person=None):
        """功能名：按来源版本汇合人物、明确标注与关系。
        适用条件：传入的来源集合已按视图核对。
        子功能：保留登记顺序，按来源与人物配对，同一人去重，可只收集指定人物的关系。
        不适用条件：不从推断生成正式参与标注，不按同名跨版本拼接。
        """
        people = defaultdict(dict)
        manual = {}
        links = defaultdict(list)
        if not sources:
            return people, manual, links
        for edition, entry in self.net.experiences.items():
            p, k = entry.person, entry.source
            if k not in sources or self.view.live[k].origin == "inferred":
                continue
            people[k][p] = None
            if person is None:
                manual.setdefault((p, k), (edition, entry))
        for (p, _), items in self.net.items.items():
            for item in items:
                k = item["source"]
                if k in sources:
                    people[k][p] = None
        for edges in self.net.relations.values():
            for edge in edges.values():
                for k in edge["evidence"]:
                    if k not in sources:
                        continue
                    for p in (edge["left"], edge["right"]):
                        people[k][p] = None
                        if person is None or p == person:
                            links[p, k].append(edge)
        return people, manual, links

    def people(self, *, source, offset=0, limit=40):
        """功能名：查看一份来源所涉及的人。
        适用条件：来源编号有效且本次可用于经历或带标记的推断。
        子功能：对参与者去重分页，合并人物、主题及角色，另行给出是否可标注。
        不适用条件：不允许给推断登记正式参与者。
        """
        check(key(source), "missing_reference")
        kind = life_kind(self.view, source)
        check(kind is not None, "missing_reference")
        people, manual, links = self._bindings({source})
        chunk = _listing(list(people[source]), offset, limit)
        result = []
        for p in chunk.pop("rows"):
            edition, entry = manual.get((p, source), (None, None))
            row = _source(self.view, self.view.live[source], kind)
            row.update(
                pinned=(p, source) in self.net.pins, role=entry.role if entry else None
            )
            result.append(
                {
                    "person": self._person(p),
                    "topic": entry.topic if entry else row["topic"],
                    "edition": edition,
                    "role": row["role"],
                    **_credits(row, links[p, source], p),
                }
            )
        return {**chunk, "people": result, "assignable": kind != "inference"}

    def _expiry(self, refs):
        # 当前原件仍有效时，关系的另一份依据到期也会改变共同参与者列表。
        """功能名：找到经历内容可能变化的最近期限。
        适用条件：已知参与当前人物经历的来源集合。
        子功能：合并原件、推断所引原件、关联关系及其所有依据的期限，有期限时取最早者。
        不适用条件：不承诺到期前不会发生更正、撤回或权限变化。
        """
        if not refs:
            return None
        times = [self.view.live[k].until for k in refs]
        for k in refs:
            note = self.view.live[k]
            if note.origin == "inferred":
                times.extend(self.view.live[r].until for r in note.references)
        for edges in self.net.relations.values():
            for edge in edges.values():
                if refs.isdisjoint(edge["evidence"]):
                    continue
                times.append(self.net.editions[edge["edition"]][0].until)
                times.extend(self.view.live[k].until for k in edge["evidence"])
        end = min(filter(None, times), default=None)
        return end.isoformat() if end else None

    def _calendar(self, person, include_inferences):
        """功能名：按人物和原件版本整理经历。
        适用条件：人物已经选择，是否包含待核推断由调用者明确给定。
        子功能：先收手工标注，再补资料与关系，按来源去重，另计待核数及推断数。
        不适用条件：不把推断计作已确认经历，不用名称判断是否同一人。
        """
        rows = {}
        pending = count = 0

        def ensure(k, kind):
            """功能名：为正在汇总的来源保留一行。
            适用条件：当前资料已匹配指定人物，且在当前视图可用。
            子功能：首次出现时建立目录行和空标注字段，再次出现时返回已有行。
            不适用条件：不在重复经过同一原件时覆盖先前角色和主题。
            """
            if k not in rows:
                row = _source(self.view, self.view.live[k], kind)
                row.update(edition=None, role=None, pinned=False)
                rows[k] = row
            return rows[k]

        for edition, entry in self.net.experiences.items():
            if entry.person != person:
                continue
            kind = life_kind(self.view, entry.source)
            if kind in (None, "inference"):
                pending += 1
                continue
            row = ensure(entry.source, kind)
            if row["edition"] is None:
                row.update(edition=edition, topic=entry.topic, role=entry.role)
        for (p, _), items in self.net.items.items():
            if p != person:
                continue
            for item in items:
                kind = item["category"]
                if kind == "inference":
                    count += 1
                    if not include_inferences:
                        continue
                ensure(item["source"], kind)["pinned"] = True
        for (p, _), links in self.net.adjacent.items():
            if p != person:
                continue
            for link in links:
                for k in link["evidence"]:
                    if k not in rows:
                        ensure(k, life_kind(self.view, k))
        return rows, pending, count

    def life(self, *, person, include_inferences=False, **options):
        """功能名：分页展示一个人的经历及共同参与者。
        适用条件：已选择一名人物并明确查询条件，推断开关为布尔值。
        子功能：按原件整理后筛选分页，只为本页补齐角色、关系、其他参与者预览及总数，另报待核与最近到期。
        不适用条件：不返回原话，不把共同参与当作直接关系，不把预览当作全部名单。
        """
        who = self._person(person)
        check(type(include_inferences) is bool, "fields")
        rows, pending, count = self._calendar(person, include_inferences)
        result = page(list(rows.values()), **options)
        selected = {r["source"] for r in result["rows"]}
        people, _, links = self._bindings(selected, person=person)
        for row in result["rows"]:
            k = row["source"]
            edges = links[person, k]
            row.update(_credits(row, edges, person))
            row["link_count"] = len(edges)
            row["links"] = [
                {f: link[f] for f in ("id", "label", "left", "right", "symmetric")}
                for link in edges[:_PREVIEW]
            ]
            peers = people[k]
            row["peer_count"] = len(peers) - 1
            row["peers"] = []
            for peer in peers:
                if peer != person:
                    p = self._person(peer)
                    row["peers"].append(
                        {f: p[f] for f in ("id", "name", "caption", "code")}
                    )
                    if len(row["peers"]) == _PREVIEW:
                        break
        return {
            **result,
            "person": who,
            "inferences": count,
            "pending": pending,
            "as_of": self.view.horizon.valid_at.isoformat(),
            "next_expiry": self._expiry(set(rows)),
        }
