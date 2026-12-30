"""面向本机持有人的关系网。按事项和依据筛选，不从路径推断身份、权限、亲疏或直接关系。"""

from __future__ import annotations

from collections import defaultdict

from ..kernel.model import check, key, text
from .contact_records import Experience, Person, Relation, records, tentative
from .contact_sources import SOURCE_KINDS as SOURCE_KINDS
from .contact_sources import category, source_ok
from .matching import clean


def _card(stable, row, value):
    """功能名：组合一张带版本和时间的展示卡。
    适用条件：已将控制记录解码为不可变的标注对象。
    子功能：保留稳定编号、当前版、发生与获知时间及到期时间，合入标注字段。
    不适用条件：不读取引用正文，不保证标注陈述为真。
    """
    n = row.note
    return {
        "id": stable,
        "edition": n.id,
        "since": n.occurred.isoformat(),
        "known": row.known.isoformat(),
        "until": n.until.isoformat() if n.until else None,
        # 冻结的标注字段只含标量或字符串元组。
        **vars(value),
    }


def _check_matter(matter):
    # 未选择事项时显示空画布，禁止混合多个事项。
    """功能名：核对选择的事项。
    适用条件：浏览人物详情或关系图，允许暂未选择事项。
    子功能：只接受空选择或长度合规的事项名称。
    不适用条件：空选择不等于合并所有事项。
    """
    check(matter is None or text(matter, 96), "matter")


class ContactIndex:
    """会话内只缓存已解码的标注。原件和反证会随时间改变，每次都用新视图判断关联。"""

    def __init__(self):
        """功能名：初始化单会话标注索引。
        适用条件：宿主希望复用已解码的标注。
        子功能：以空的版本条件和记录集启动。
        不适用条件：不加载人物资料，不决定检索资格。
        """
        self.clear()

    def clear(self):
        """功能名：释放上次解码的标注。
        适用条件：会话结束或缓存条件变化。
        子功能：同时复位版本条件和记录元组。
        不适用条件：不撤回登记，不改动账本。
        """
        self._key = None
        self._rows = ()

    def rows(self, view):
        """功能名：取得与当前视图匹配的标注版本。
        适用条件：已经限定范围、账本版本及启用的部件。
        子功能：核对控制记录的编号、状态和归档标志，变化时重解码，保留到期项供历史处理。
        不适用条件：不缓存原件的当前可读结论，不把到期关系恢复为可通行的边。
        """
        version = (
            view.scope,
            view.head,
            view.enabled,
            tuple((r.note.id, r.state, r.archived) for r in view.controls),
        )
        if self._key != version:
            self.clear()
            self._rows = tuple(records(view, include_expired=True))
            self._key = version
        return self._rows


class Network:
    """每份核对过的视图单独装配。先筛选，再建立邻接表、计数并应用遍历限额。"""

    def __init__(self, view, *, index=None):
        """功能名：将可见标注装配为单次查询的人物与关系。
        适用条件：持有人视图已经完成时间和部件筛选，可提供同会话的标注索引。
        子功能：先建立人物，再按事项、来源版本和资格分别登记可用、待核、到期以及可撤回的标注。
        不适用条件：不将经历当关系，不将待核或到期的连线用于寻路。
        """
        self.view = view
        self.people = {}
        self.editions = {}
        self.matters = {}
        self.review_matters = {}
        self.ended = defaultdict(list)
        self.relations = defaultdict(dict)
        self.adjacent = defaultdict(list)
        self.items = defaultdict(list)
        self.review = defaultdict(list)
        self.taken = {}
        self.pins = set()
        self.experiences = {}
        rows = (
            index.rows(view)
            if index is not None
            else tuple(records(view, include_expired=True))
        )
        # 允许撤回已到期的标注及其历史。到期项不能用于寻路。
        self.removable = {row.note.id: chain for _, row, _, chain in rows}
        codes = defaultdict(list)
        for stable, row, data, chain in rows:
            if isinstance(data, Person):
                self.people[stable] = _card(stable, row, data)
                codes[stable[-6:]].append(stable)
                self.editions[row.note.id] = (row.note, data, chain)
        for code, ids in codes.items():
            for id in ids:
                self.people[id]["code"] = code if len(ids) == 1 else id
        for stable, row, data, chain in rows:
            if isinstance(data, Person):
                continue
            link = isinstance(data, Relation)
            parties = (data.left, data.right) if link else (data.person,)
            if any(p not in self.people for p in parties):
                continue
            matter = data.matter
            refs = data.evidence if link else (data.source,)
            # 撤回、停用或归档的资料不产生可见标注或待核提示。
            if any(
                k not in view.editions
                or view.editions[k].archived
                or view.editions[k].revision > row.revision
                or view.editions[k].note.event != matter
                for k in refs
            ):
                continue
            if isinstance(data, Experience):
                # 经历只负责参与标注，不能据此创建关系、授予权限或证明事实。
                if not tentative(row.note):
                    self.experiences[row.note.id] = data
                self.editions[row.note.id] = (row.note, data, chain)
                continue
            valid = not tentative(row.note) and (
                all(source_ok(view, k, matter) for k in refs)
                if link
                else category(view, data.source, matter)
            )
            if row.state == "expired":
                # 依据已变时持有人仍可撤回可见历史，此清单不用于当前路径或反查。
                self.review_matters[matter] = None
                card = _card(stable, row, data)
                card["evidence_status"] = "available" if valid else "changed"
                for p in parties:
                    self.ended[p, matter].append(card)
                continue
            self.editions[row.note.id] = (row.note, data, chain)
            if not valid:
                self.review_matters[matter] = None
                disputed = any(
                    k in view.proofs and view.proofs[k].objections for k in refs
                )
                review = {
                    "edition": row.note.id,
                    "kind": row.note.kind,
                    "reason": "disputed" if disputed else "changed",
                }
                for p in parties:
                    self.review[p, matter].append(review)
                continue
            card = _card(stable, row, data)
            if link:
                if data.identity in self.taken:
                    continue
                self.taken[data.identity] = row.note.id
                self.relations[matter][stable] = card
                for p in parties:
                    self.adjacent[p, matter].append(card)
            else:
                if (data.person, data.source) in self.pins:
                    continue
                self.pins.add((data.person, data.source))
                self.items[data.person, matter].append({**card, "category": valid})
            self.matters[matter] = None

    def directory(self, query=""):
        """功能名：按名称、附注、区分码或别名查人物。
        适用条件：目录已构建，可用空查询列出全部可见人物。
        子功能：规范化检索串并过滤各卡，另列有内容及仅供复核的事项。
        不适用条件：不按同名合并人物，不通过匹配认定身份。
        """
        check(query == "" or text(query, 96), "query")
        term = clean(query)
        return {
            "people": [
                p
                for p in self.people.values()
                if not term
                or any(
                    term in clean(s)
                    for s in (p["name"], p["caption"], p["code"], *p["aliases"])
                )
            ],
            "matters": list(self.matters),
            "review_matters": [m for m in self.review_matters if m not in self.matters],
        }

    def detail(self, *, person, matter, include_relations=True):
        """功能名：查看一个人在一个事项中的资料和状态。
        适用条件：人物在目录中，事项与是否列出关系已明确。
        子功能：按争议、已知、未知区分状态，返回资料、待核标注及历史，按需显示当前关系。
        不适用条件：仅有推断时不能据此声称已知，不显示其他事项的资料。
        """
        check(type(include_relations) is bool, "fields")
        _check_matter(matter)
        check(key(person) and person in self.people, "missing_target")
        pair = person, matter
        items = self.items[pair]
        relations = self.adjacent[pair]
        review = self.review[pair]
        disputed = any(r["reason"] == "disputed" for r in review)
        known = relations or any(i["category"] != "inference" for i in items)
        return {
            "person": self.people[person],
            "matter": matter,
            "status": "disputed" if disputed else "known" if known else "unknown",
            "items": items,
            "relations": relations if include_relations else [],
            "review": review,
            "ended": self.ended[pair],
        }

    def inspect(self, *, person, matter, edition):
        """功能名：展开指定人物和事项下的一条待核标注。
        适用条件：持有人明确选中待核版本。
        子功能：从该组待核记录定位原标注，返回类型、原因、归属、期限与登记字段。
        不适用条件：不跨人或跨事项查找，不输出不可见反证的编号。
        """
        check(key(person) and text(matter, 96) and key(edition), "selection")
        entry = next(
            (r for r in self.review[person, matter] if r["edition"] == edition), None
        )
        check(entry is not None, "missing_target")
        note, data, _ = self.editions[edition]
        return {
            **entry,
            "id": note.event,
            **vars(data),
            "until": note.until.isoformat() if note.until else None,
        }

    def references(self, *, source, offset=0, limit=16):
        """功能名：从原件版本反查人物与关系。
        适用条件：指定的原件仍在可见历史内且未归档，分页参数合规。
        子功能：限定原件事项，按显式资料关联和关系的依据编号分页返回。
        不适用条件：不按正文提到的姓名扩展，不用其他版本替代。
        """
        check(
            key(source)
            and source in self.view.editions
            and not self.view.editions[source].archived,
            "missing_reference",
        )
        check(
            type(offset) is int
            and 0 <= offset <= 1_000_000
            and type(limit) is int
            and 1 <= limit <= 64,
            "budget",
        )
        matter = self.view.editions[source].note.event
        links = []
        for (person, topic), items in self.items.items():
            if topic == matter and any(i["source"] == source for i in items):
                links.append({"kind": "person", "person": self.people[person]})
        for e in self.relations[matter].values():
            if source in e["evidence"]:
                links.append(
                    {
                        "kind": "relation",
                        "id": e["id"],
                        "label": e["label"],
                        "symmetric": e["symmetric"],
                        "left": self.people[e["left"]],
                        "right": self.people[e["right"]],
                    }
                )
        return {
            "matter": matter,
            "links": links[offset : offset + limit],
            "more": len(links) > offset + limit,
        }

    def sources(self, *, person=None):
        """功能名：列出可供关联的来源编号。
        适用条件：为关系或已选人物选择资料。
        子功能：筛选本次有效类别，排除已与该人关联的资料，仅在指定人物时列出带标记的推断。
        不适用条件：不返回正文，不把推断提供给关系登记。
        """
        if person is not None:
            check(key(person) and person in self.people, "missing_target")
        rows = []
        for k, n in self.view.live.items():
            kind = category(self.view, k, n.event)
            if (
                kind
                and (person is not None or kind != "inference")
                and (person, k) not in self.pins
            ):
                rows.append({"id": k, "matter": n.event, "category": kind})
        return {"sources": rows[::-1]}

    def scene(self, *, matter, start, selected=None, **options):
        """功能名：在同一时点交还关系图和所选卡片。
        适用条件：指定事项和起点，可附上希望查看的节点或连线。
        子功能：只接受图内选中项，默认回到起点，合并可见引用和推断依据的最近到期时间。
        不适用条件：不展开图外卡片，关系自身期限仍随边返回。
        """
        picked = {"kind": "person", "id": start}
        graph = self.graph(matter=matter, start=start, **options)
        if selected is not None:
            check(
                type(selected) is dict
                and set(selected) == {"kind", "id"}
                and selected["kind"] in ("person", "relation")
                and key(selected["id"]),
                "selection",
            )
            choices = graph["nodes" if selected["kind"] == "person" else "edges"]
            if any(row["id"] == selected["id"] for row in choices):
                picked = dict(selected)
        detail = None
        if picked["kind"] == "person":
            detail = self.detail(
                person=picked["id"], matter=matter, include_relations=False
            )
        at = self.view.horizon.valid_at
        refs = {k for e in graph["edges"] for k in e["evidence"]}
        if detail:
            for item in detail["items"]:
                k = item["source"]
                refs.add(k)
                if item["category"] == "inference":
                    refs.update(self.view.live[k].references)
        # 各条关系的期限单独随可见边返回。
        visible = [self.view.live[k].until for k in refs if self.view.live[k].until]
        return {
            "graph": graph,
            "selected": picked,
            "detail": detail,
            "as_of": at.isoformat(),
            "next_expiry": min(visible).isoformat() if visible else None,
        }

    def graph(self, *, matter, start, **options):
        """功能名：返回一个事项内的邻域或目标路径。
        适用条件：明确起点、事项与可选方向、目标和搜索上限。
        子功能：只给寻路器传入当前人物和合格关系，按返回编号补上层数及原关系。
        不适用条件：不翻转原始关系的归属，不从路径推断直接相识或信任。
        """
        from .network_paths import Link, walk

        _check_matter(matter)
        edges = self.relations[matter]
        links = tuple(
            Link(k, e["left"], e["right"], e["symmetric"]) for k, e in edges.items()
        )
        path = walk(tuple(self.people), links, start=start, **options)
        return {
            "matter": matter,
            "status": path.status,
            "truncated": path.truncated,
            "steps": path.steps,
            "nodes": [
                {**self.people[k], "depth": d}
                for k, d in zip(path.nodes, path.depths, strict=True)
            ],
            "edges": [edges[k] for k in path.edges],
        }
