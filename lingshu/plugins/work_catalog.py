"""由原账本和同库修订历史构成的可见事项及原件目录。名称只用于显示和定位。"""

from __future__ import annotations

from dataclasses import asdict
import unicodedata

from ..kernel.ledger import digest
from ..kernel.model import Rejected, check, key, text
from . import work_sources, work_sharing
from .contact_records import NETWORK_KINDS, Person, Relation, records


def normalized(value):
    """功能名：统一名称比较。适用条件：用户提供短名称。
    子功能：统一空白、全半角和大小写。不适用条件：不把相似名称认作同一对象。
    """
    check(
        text(value, 96)
        and value == value.strip()
        and not any(c in value for c in "\r\n\t"),
        "name",
    )
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def strings(values, limit=16):
    """功能名：核对编号列表。适用条件：引用不重复的一组现有对象。
    子功能：检查长度、字符与重复值。不适用条件：不决定对象可见性。
    """
    check(
        isinstance(values, list)
        and len(values) <= limit
        and all(map(key, values))
        and len(set(values)) == len(values),
        "references",
    )
    return values


class Directory:
    """只在一次请求内有效。读权来自原件的实际归属，与事项链接独立。"""

    def __init__(self, view, assigned, who, book, *, cross=True):
        """功能名：按历史版本和实际读权生成目录。适用条件：同一时刻、同一实例、已识别会话或本机持有人。
        子功能：恢复可读原件、人物与旧事项编号，保留首版与当前版对应。不适用条件：不接管缺失归属，不登记任何新授权。
        """
        self.view, self.assigned, self.who, self.book = view, assigned, who, book
        self.cross = cross
        self.matters = {i: v for i, v in book.items("matter") if self.can_read(v)}
        self.versions = {}
        self.roots = {}
        self.live = {}
        self.disputed = {i for i, r in book.items("record") if r.get("conflict")}
        self.people = {}
        self.links = {}
        self.entries = {}
        for row in view.history:
            n = row.note
            first = self.roots.get(row.predecessor, n.id)
            self.roots[n.id] = first
            if not self.allows(n.id, cross) or not self.allows(first, True):
                continue
            self.versions.setdefault(first, []).append(row)
            if row.state == "live" and not row.archived and not n.archive_only:
                self.live[first] = row
                self._place(first, n.event, assigned[first])
        if all(("contacts", kind) in view.enabled for kind in NETWORK_KINDS):
            for stable, row, data, history in records(view):
                if not self.allows(stable, cross) or not self.allows(
                    row.note.id, cross
                ):
                    continue
                self.entries[stable] = (row, data, history)
                if isinstance(data, Person):
                    self.people[stable] = data
                elif isinstance(data, Relation):
                    self.links[stable] = data
                if isinstance(data, (Person, Relation)):
                    self._place(
                        stable,
                        data.matter if isinstance(data, Relation) else "人物",
                        assigned[stable],
                    )
        self.links = {
            i: v
            for i, v in self.links.items()
            if v.left in self.people
            and v.right in self.people
            and all(self.visible(ref) for ref in v.evidence)
        }

        work_sources.collect(self)

    def all_items(self):
        """功能名：当前资料编号。适用条件：已套用本人读权的事项视图。
        子功能：稳定顺序列出原件、人物、关系、经历和六问登记。不适用条件：不包含待批和不可见资料。
        """
        return (*self.live, *self.people, *self.links, *self.supplement)

    def valid(self, item, *, check_matter=True):
        """功能名：核对当前材料可用性。适用条件：调用者已确定稳定编号。
        子功能：核对版本状态、可见来源和受限依赖。不适用条件：不据此宣称资料事实正确。
        """
        return item not in self.blocked and (
            self.visible(self.live[item].note.id, check_matter=check_matter)
            if item in self.live
            else item in self.people or item in self.links or item in self.supplement
        )

    def edition(self, item):
        """功能名：当前可见版本号。适用条件：业务目录中已查到的对象。
        子功能：取得原件或控制记录的准确现行版本。不适用条件：不推断未保存版本。
        """
        row = self.live.get(item) or self.facets.get(item)
        # 归档与恢复核对结构版本时，上游事项可能正由本次操作临时切换。
        check(row and (self.valid(item, check_matter=False) or self.changed_basis(item)), "stale_target")
        return row.note.id

    def lineage(self, ident):
        """功能名：从事项回溯到根。适用条件：唯一父项和当前可见目录。
        子功能：拒绝循环、自指和不存在的父项。不适用条件：不按照名称自行寻找新父项。
        """
        path = []
        while ident is not None:
            check(ident in self.matters and ident not in path, "matter_tree")
            path.append(ident)
            ident = self.matters[ident]["parent"]
        return path

    def path(self, ident):
        """功能名：显示事项完整路径。适用条件：已核对事项读权。
        子功能：从根节点到当前事项提供名称。不适用条件：不作为授予访问的依据。
        """
        return " / ".join(
            self.matters[i]["name"] for i in reversed(self.lineage(ident))
        )

    def inactive(self, ident):
        """功能名：检查归档状态。适用条件：事项或子事项。
        子功能：处理父项一同归档与合并后隐藏。不适用条件：不删除实际记录。
        """
        return any(
            self.matters[i].get("archived") or self.matters[i].get("merged")
            for i in self.lineage(ident)
        )

    def matches(self, value, private=None):
        """功能名：查找同名事项。适用条件：显示名称或别名。
        子功能：限定可见范围和当前活动项，保留同名不同编号供选择。不适用条件：不按相似度合并。
        """
        name = normalized(value)
        matches = [
            i
            for i, row in self.matters.items()
            if not row.get("merged")
            and name in {normalized(x) for x in (row["name"], *row["aliases"])}
            and (not row.get("private") or row["private"] == private)
        ]
        return [i for i in matches if not self.inactive(i)] or matches

    def can_read(self, values):
        """功能名：过滤受限事项。适用条件：已核对原始归属的目录项。
        子功能：私有名称只留在原聊天或持有人视图。不适用条件：不扩大关联原件读权。
        """
        return (
            self.who is None
            or not values.get("private")
            or self.who.sid == values["private"]
        )

    def allows(self, rid, cross=True):
        """功能名：沿原版路由核对可见性。适用条件：当前身份或持有人视图。
        子功能：拒绝路由缺失和越界私有原件。不适用条件：不因事项目录可见直接授予原文。
        """
        route = self.assigned.get(rid)
        return bool(route and (not self.who or route.allows(self.who, cross)))

    def collaborate(self, params, *, records=(), matters=(), operations=()):
        """功能名：核对修改对象的原始归属。适用条件：对象已通过可见性检查的同人格请求。
        子功能：逐个确认原作者，跨会话由助手声明协作并说明原因，保留版本历史。
        不适用条件：不能以姓名、短码或协作声明接管私有记录。本机持有人另走原有确认流程。
        """
        if self.who is None:
            return
        authors = set()
        for ident in records:
            root = self.roots.get(ident, ident)
            rows = self.versions.get(root)
            current = self.entries[root][0] if root in self.entries else rows[-1] if rows else None
            for key in {ident, root, current.note.id if current else root}:
                route = self.assigned.get(key)
                check(route and route.allows(self.who, True), "stale_target")
                authors.add(route.sid)
        for ident in matters:
            check(ident in self.matters, "matter_missing")
            origin = self.book.origins.get(("matter", ident))
            if origin is None:
                # 旧版投影的来源必须从实际成员恢复，不能按同名判断。
                members = [i for i in self.all_items() if self.placement(i)["matter"] == ident]
                check(members, "matter_missing")
                authors.update(self.assigned[i].sid for i in members)
            else:
                authors.add(origin)
        for operation in operations:
            origin = self.book.origins.get(operation)
            check(origin is not None, "stale_target")
            authors.add(origin)
        # 空来源是持有人直接保存的本机记录，沿用既有共用范围，不冒认另一聊天。
        if authors - {self.who.sid, ""}:
            check(params.get("cross") is True, "collaboration")
            check(text(params.get("reason"), 512), "reason")

    def known_chain(self, rid):
        """功能名：确认旧依据仍能定位。适用条件：处理历史修复或待核对义务。
        子功能：按准确版号遍历有读权的历史，缺件、受限或不透明时返回空集。
        不适用条件：这只证明能定位，不能据此交付旧正文、认定事实或完成任务。
        """
        seen, todo = set(), [rid]
        while todo:
            k = todo.pop()
            if k in seen:
                continue
            root = self.roots.get(k)
            row = self.view.editions.get(k)
            if (root not in self.versions or not row or not self.allows(k, self.cross)
                    or root in self.blocked or root in self.opaque or row.note.archive_only):
                return set()
            seen.add(k)
            todo.extend(row.note.references)
        return seen

    def changed_basis(self, item, *, active=False):
        """功能名：区分有据可查的历史引用和不明依赖。适用条件：仅清点归属、归档或提示复查。
        子功能：旧版有明确后继，关联仍在授权范围且原件未撤回。不适用条件：不能用旧版证明任务、替代新事实或解开争议。
        """
        row = self.live.get(item)
        if not row or not row.note.references:
            return False
        chain = self.known_chain(row.note.id)
        changed = False
        for k in chain:
            root = self.roots[k]
            if (root not in self.live or root in self.disputed or self.view.editions[k].archived
                    or k in self.view.disputes or self.live[root].note.id in self.view.disputes
                    or self.view.editions[k].note.against
                    or active and self.inactive(self.placement(root)["matter"])):
                return False
            changed |= self.live[root].note.id != k
        return changed

    def sources(self, rid, *, independent=False):
        """功能名：归集最终原始来源。适用条件：引用有效的现行资料。
        子功能：穿过多层提炼和拆分，按原始来源去重。结案证明不能只来自计划和承诺。
        不适用条件：不判断原文的真假或两次描述是否是同一件现实事件。
        """
        if not self.visible(rid):
            return set()
        found, visited, pending = set(), set(), [rid]
        while pending:
            k = pending.pop()
            if k in visited:
                continue
            visited.add(k)
            note = self.view.live[k]
            if note.references:
                pending.extend(note.references)
                continue
            if independent and (
                note.kind in ("goal", "promise", "agreement")
                or work_sharing.secondary(note)
            ):
                continue
            found.add(note.source)
        return found

    def visible(self, rid, *, check_matter=True):
        """功能名：核对引用当前可用。适用条件：依据要交给本次读者。
        子功能：剔除归档、争议、失效与受限来源及其派生结果。不适用条件：不作事实核准。
        """
        seen = set()
        queue = [rid]
        while queue:
            i = queue.pop()
            if i in seen:
                continue
            seen.add(i)
            note = self.view.live.get(i)
            if (
                not note
                or self.roots.get(i, i) in self.disputed
                or not self.allows(i)
                or self.view.editions[i].archived
                or note.archive_only
                or note.against
                or i in self.view.disputes
            ):
                return False
            if check_matter and i != rid:
                root = self.roots.get(i)
                # 当前范围可见的共同提炼可能引用另一项工作的原件。仍检查原件的现时效力，
                # 但不能因未请求跨查而隐藏已批准的提炼，也不能把依据编号交付给该聊天。
                if root is None or not self.allows(root):
                    return False
                place = self.book.get("record", root)
                if place and (place["matter"] not in self.matters or self.inactive(place["matter"])):
                    return False
            queue.extend(note.references)
        return True

    def _place(self, item, event, route):
        """功能名：建立旧版事项的只读投影。适用条件：原件已可见但可能没有新归属登记。
        子功能：保留旧工作来源差别，私有内容独立，改名后仍按原编号恢复。不适用条件：不按同名合并旧会话。
        """
        slot = self.book.get("record", item)
        if slot and slot["matter"] in self.matters:
            return
        private = route.sid if route.area == "session" else None
        ident = (
            "legacy." + digest([self.view.scope.owner, route.job, private, event])[:32]
        )
        self.matters.setdefault(
            ident,
            dict(
                name=event,
                aliases=[],
                parent=None,
                archived=False,
                private=private,
                legacy=True,
            ),
        )

    def placement(self, item, *, watch=False):
        """功能名：定位一份原件的事项。适用条件：稳定记录编号已核对。
        子功能：返回主事项及关联，旧原件按原始来源恢复。不适用条件：不按名称改写原文。
        """
        data = self.book.get("record", item, watch=watch)
        if data is not None:
            return data
        route = self.assigned[item]
        if item in self.supplement:
            name = self.supplement[item][1]
        elif item in self.entries:
            doc = self.entries[item][1]
            name = doc.matter if isinstance(doc, Relation) else "人物"
        else:
            name = self.live[item].note.event
        private = route.sid if route.area == "session" else None
        return dict(
            matter="legacy."
            + digest([self.view.scope.owner, route.job, private, name])[:32],
            related=[],
        )

    def lookup(self, value, *, create=False, rid=None, private=None, explicit=False):
        """功能名：定位唯一事项。适用条件：明确编号或可辨名称。
        子功能：优先已有编号和唯一名称，找不到时按需要建新编号，歧义拒绝。不适用条件：不猜测相似名称和读权。
        """
        if value in self.matters and not explicit:
            ident = value
        else:
            name = normalized(value)
            check(
                explicit or not value.startswith(("matter.", "legacy.")),
                "matter_missing",
            )
            matches = self.matches(value, private)
            check(explicit or len(matches) <= 1, "matter_ambiguous")
            if explicit or not matches:
                check(create, "matter_missing")
                ident = (
                    "matter."
                    + digest(
                        [self.view.scope.owner, rid if explicit else name, private]
                    )[:32]
                )
                check(
                    ident not in self.matters
                    and self.book.current("matter", ident) is None,
                    "matter_ambiguous",
                )
                data = dict(
                    name=value, aliases=[], archived=False, parent=None, private=private
                )
                self.matters[ident] = data
                self.book.put("matter", ident, data)
                self.book.pin("destination", ident, digest(data))
                return ident
            ident = matches[0]
        data = self.matters[ident]
        check(not data.get("private") or private == data["private"], "matter_missing")
        check(not self.inactive(ident), "matter_archived")
        self.book.pin("destination", ident, digest(data))
        return ident

    def assign(self, item, params, route, *, default):
        """功能名：登记一主多关联。适用条件：已准备新增可定位原件。
        子功能：可按名称建立主事项，关联只能指向已知事项，私有名称不公布。不适用条件：不复制原件，不改授权。
        """
        private = route.sid if route.area == "session" else None
        value = params.get("matter", default)
        check(type(value) is str, "matter_missing")
        related = strings(params.get("related", []))
        candidates = (
            []
            if value in self.matters
            else [k for k in self.matches(value, private) if not self.inactive(k)]
        )
        # 隐式收件位置不代表指定他人的事项。显式目标、曾用名和次关联都需核对。
        destinations = set(related)
        if "matter" in params:
            destinations.update([value] if value in self.matters else candidates)
        self.collaborate(params, matters=destinations)
        if len(candidates) > 1:
            check(
                len(candidates) <= 100 and not set(related).intersection(candidates),
                "matter_ambiguous",
            )
            for other in related:
                self.lookup(other, private=private)
            for ident in sorted(candidates):
                self.lookup(ident, private=private)
                self.book.choices.append(
                    dict(id=ident, label=self.path(ident) + " · " + ident[-6:])
                )
            self.book.pin("candidates", item, digest(self.book.choices))
            self.book.preview.append(
                "有多个同名事项，请先选择要放入的位置。还没有保存。"
            )
            return value
        main = self.lookup(value, create=True, private=private)
        for other in related:
            check(other in self.matters and other != main, "references")
            self.lookup(other, private=private)
        self.book.put("record", item, dict(matter=main, related=related))
        self.book.receipt.update(record_id=item, matter_id=main)
        return self.matters[main]["name"]

    def matter_change(self, action, params, rid, *, approval=None):
        """功能名：登记事项或更名。适用条件：通过两档写入口准备的新建或更新。
        子功能：校验显示名、旧名、确切前版并保持稳定编号。不适用条件：不能授权、修改人格或代替审批。
        """
        if action == "remember":
            check(
                {"part", "name"}
                <= params.keys()
                <= {"part", "name", "reason", "parent", "aliases", "separate", "cross"}
                and type(params.get("separate", False)) is bool,
                "arguments",
            )
            parent = params.get("parent")
            check(
                parent is None
                or key(parent)
                and parent in self.matters
                and not self.matters[parent].get("private")
                and not self.inactive(parent),
                "matter_tree",
            )
            if parent:
                self.collaborate(params, matters=[parent])
                self.book.pin("destination", parent, digest(self.matters[parent]))
            aliases = (
                [*params.get("aliases", [])]
                if isinstance(params.get("aliases", []), list)
                else None
            )
            check(
                aliases is not None
                and len(aliases) <= 16
                and len({normalized(v) for v in [params["name"], *aliases]})
                == len(aliases) + 1,
                "name",
            )
            same = [
                k
                for k in self.matches(params["name"])
                if self.matters[k]["parent"] == parent
            ]
            if same and not params.get("separate") and approval is not None:
                # 只有工作台预览和带本次预览回执的明确决定能进入此处。
                active = sorted(k for k in same if not self.inactive(k))
                check(active, "matter_archived")
                check(len(active) <= 99, "matter_ambiguous")
                reusable = [k for k in active if not aliases or aliases == self.matters[k]["aliases"]]
                if approval == "options":
                    for k in active:
                        self.book.pin("destination", k, digest(self.matters[k]))
                        if k in reusable:
                            try:
                                self.collaborate(params, matters=[k])
                            except Rejected as error:
                                if str(error) != "collaboration":
                                    raise
                                continue
                            detail = " · "+k[-6:] if len(reusable)>1 else ""
                            self.book.choices.append(dict(id=k, label="沿用「"+self.path(k)+"」"+detail))
                    self.book.choices.append(dict(id="separate", label="另建独立事项「"+params["name"]+"」"))
                    if len(self.book.choices) > 1:
                        next_step = "已有同名或曾用名相同的事项，请点选最终去向。"
                    elif reusable:
                        next_step = ("已有同名事项由另一段聊天管理。这次没有申请协作，只能另建。"
                                     "想沿用原事项，请让助手核对并说明协作原因后再申请。")
                    else:
                        next_step = "已有同名事项，但别名不同。可以另建，或让助手核对名称后再申请。"
                    self.book.preview.extend(["原申请要新建「"+params["name"]+"」。", next_step])
                    return
                if approval == "separate":
                    same = []
                else:
                    check(approval in reusable, "stale_snapshot")
                    same = [approval]
            elif approval not in (None,"options"):
                check(False,"stale_snapshot")
            if same and not params.get("separate"):
                check(len(same) == 1, "matter_ambiguous")
                target = same[0]
                check(not self.inactive(target), "matter_archived")
                check(
                    not aliases or aliases == self.matters[target]["aliases"],
                    "matter_ambiguous",
                )
                self.collaborate(params, matters=[target])
                self.book.pin("destination", target, digest(self.matters[target]))
                self.book.put("reuse", rid, dict(matter=target))
                self.book.receipt.update(reused=True)
                self.book.preview.append(
                    "沿用已有事项「" + self.path(target) + "」，不再新建。"
                )
            else:
                target = self.lookup(
                    params["name"], create=True, rid=rid, explicit=True
                )
                self.matters[target].update(parent=parent, aliases=aliases)
                self.book.put("matter", target, self.matters[target])
                self.book.preview.append("新增事项「" + self.path(target) + "」。")
        else:
            check(
                action == "update_memory"
                and {"target", "operation", "name"}
                <= params.keys()
                <= {"target", "operation", "name", "version", "reason", "cross"}
                and params["operation"] == "rename",
                "arguments",
            )
            target = params["target"]
            check(key(target) and target in self.matters, "matter_missing")
            row = self.matters[target]
            check(not self.inactive(target), "matter_archived")
            self.collaborate(params, matters=[target])
            before = self.book.current("matter", target)
            if "version" in params:
                check(
                    before and before["version"] == params["version"], "stale_snapshot"
                )
            name = params["name"]
            clean = normalized(name)
            check(name != row["name"] and not row.get("merged"), "unchanged")
            aliases = [
                v
                for v in dict.fromkeys([*row["aliases"], row["name"]])
                if normalized(v) != clean
            ]
            self.book.put("matter", target, {**row, "name": name, "aliases": aliases})
            self.book.preview.append(
                "事项「"
                + self.path(target)
                + "」改为「"
                + name
                + "」，保留旧名和全部原件。"
            )
        self.book.receipt.update(matter_id=target)

    def summary(self, item):
        """功能名：概览一项可读材料。适用条件：当前实例、当前可见原件或人物。
        子功能：沿首版返回稳定号、现行版、来源与主次归属。不适用条件：不展开隐私和未生效内容。
        """
        at = self.placement(item)
        current = self.book.current("record", item)
        info = dict(
            id=item,
            version=current["version"] if current else None,
            matter=at["matter"],
            related=[r for r in at["related"] if r in self.matters],
            creator=self.assigned[item].marker(),
            area=self.assigned[item].area,
        )
        if item in self.people:
            other = (self.book.get("person_map", item) or {}).get("into")
            if other in self.people:
                info["merged_into"] = other
            return dict(
                info,
                part="person",
                edition=self.entries[item][0].note.id,
                **asdict(self.people[item]),
            )
        if item in self.links:
            from .work_people import project

            original = self.links[item]
            mapped = project(self.book, item, original)
            if (
                mapped is None
                or mapped.left not in self.people
                or mapped.right not in self.people
            ):
                info["historical_only"] = True
                mapped = original
            elif mapped != original:
                info["original"] = dict(left=original.left, right=original.right)
            raw = asdict(mapped)
            raw["original_matter"] = raw.pop("matter")
            return dict(
                info, part="relation", edition=self.entries[item][0].note.id, **raw
            )
        if item in self.supplement:
            row = self.facets[item]
            return dict(
                info,
                part=row.note.kind,
                title=self.supplement[item][0],
                edition=row.note.id,
                basis=sorted(self.refs.get(item, set())),
            )
        n = self.live[item].note
        if at.get("derived_from") and self.allows(at["derived_from"], self.cross):
            info.update(
                derived_from=at["derived_from"], basis_edition=at["basis_edition"]
            )
        if at.get("reference_for") in self.live:
            info["reference_for"] = at["reference_for"]
        return dict(
            info,
            edition=n.id,
            part="plan" if n.kind == "goal" else n.part,
            title=at.get("display_title", n.title),
            occurred=n.occurred.isoformat(),
            editor=self.assigned[n.id].marker(),
            source=n.source,
            **work_sharing.receipt(n),
        )

    def versions_of(self, item):
        """功能名：回看修订线索。适用条件：已经按真实来源核对可见的稳定编号。
        子功能：保留各版操作、来源、作者、时间和原因。不适用条件：不返回已撤回正文和其他聊天的内部凭据。
        """
        series = "matter" if item in self.matters else "record"
        check(
            series == "matter"
            or item in self.live
            or item in self.people
            or item in self.links
            or item in self.supplement,
            "stale_target",
        )
        rows = []
        for entry in self.book.history.get((series, item), ()):
            values = entry["values"]
            entry = {k: v for k, v in entry.items() if k != "values"}
            if series == "matter":
                entry.update(
                    name=values["name"],
                    parent=values.get("parent"),
                    archived=values.get("archived", False),
                )
            elif values.get("matter") in self.matters:
                entry.update(
                    matter=values["matter"],
                    related=[i for i in values.get("related", []) if i in self.matters],
                )
            rows.append(entry)
        history = [
            dict(
                edition=row.note.id,
                author=self.assigned[row.note.id].marker(),
                known=row.known.isoformat(),
                occurred=row.note.occurred.isoformat(),
                source=row.note.source,
                state=row.state,
            )
            for row in self.versions.get(item, ())
        ]
        return dict(status="found", id=item, revisions=rows, editions=history)

    def find_matter(self, value, *, archived=False):
        """功能名：限定查阅事项。适用条件：正文、目录或任务查询。
        子功能：使用现行编号、名称或可见别名，显式查归档时允许按旧事项定位。不适用条件：不创建事项，不从同名猜测。
        """
        if value is None:
            return None
        check(type(value) is str, "matter_missing")
        if value in self.matters:
            return value
        matches = self.matches(value, self.who.sid if self.who else None)
        check(len(matches) <= 1, "matter_ambiguous")
        check(matches, "matter_missing")
        check(archived or not self.inactive(matches[0]), "matter_archived")
        return matches[0]

    def in_range(self, doc, main, children):
        """功能名：判断现行主事项及关联。适用条件：已检查可见范围。
        子功能：直接所属、关联和按需包含下级共用同一口径。不适用条件：不凭历史事件名判断。
        """
        return not main or any(
            main in (self.lineage(i) if children else [i])
            for i in (doc["matter"], *doc["related"])
        )

    def query(self, data, *, restrict=None, obligations=(), unpaged=False):
        """功能名：查事项、原件目录或修订。适用条件：显式按编号、事项或类型调阅。
        子功能：关联入口去重，读到固定数量后标记截断。不适用条件：不把目录结果当作事实或授权凭据。
        """
        check(
            set(data)
            <= {
                "kind",
                "target",
                "query",
                "matter",
                "limit",
                "cross",
                "author",
                "include_archived",
                "descendants",
            },
            "arguments",
        )
        kind = data["kind"]
        target = data.get("target")
        check(target is None or key(target), "target")
        archived = data.get("include_archived", False)
        children = data.get("descendants", False)
        check(type(archived) is bool and type(children) is bool, "arguments")
        check(not children or data.get("matter"), "arguments")
        author = data.get("author")
        check(author is None or text(author, 32), "arguments")
        if kind == "history":
            check(author is None, "arguments")
            return self.versions_of(self.roots.get(target, target))
        limit = data.get("limit", 30)
        local = self.who is None and limit == "local"
        if local:
            limit = 1 + len(self.matters) + len(self.all_items())
        phrase = data.get("query", "")
        check(
            type(limit) is int
            and (local or 1 <= limit <= 100)
            and type(phrase) is str
            and len(phrase) <= 256,
            "arguments",
        )
        items = []
        if kind == "matters":
            check(author is None and "matter" not in data, "arguments")
            for ident, row in self.matters.items():
                if target and target != ident:
                    continue
                current = self.book.current("matter", ident)
                if row.get("merged") or self.inactive(ident) and not archived:
                    continue
                items.append(
                    dict(
                        id=ident,
                        version=current["version"] if current else None,
                        path=self.path(ident),
                        inactive=bool(self.inactive(ident)),
                        restricted=bool(row.get("private")),
                        **{k: v for k, v in row.items() if k != "private"},
                    )
                )
        else:
            check(kind in ("records", "people", "plans"), "arguments")
            main = self.find_matter(data.get("matter"), archived=archived)
            for item in self.all_items():
                if restrict is not None and item not in restrict:
                    continue
                if target and self.roots.get(target, target) != item:
                    continue
                if not self.valid(item) and not (kind == "plans" and item in obligations):
                    continue
                doc = self.summary(item)
                if doc.get("reference_for") and not target:
                    continue
                if author and author not in (doc["creator"], doc.get("editor")):
                    continue
                if (
                    kind == "people"
                    and doc["part"] != "person"
                    or kind == "plans"
                    and not (
                        doc["part"] == "plan"
                        or item in self.live
                        and self.live[item].note.kind
                        in ("promise", "agreement", "event")
                    )
                ):
                    continue
                if not archived and self.inactive(doc["matter"]):
                    continue
                if not self.in_range(doc, main, children):
                    continue
                if kind == "records":
                    doc["record_id"] = item
                    doc["matter_name"] = self.matters[doc["matter"]]["name"]
                    if self.inactive(doc["matter"]):
                        doc["archived"] = True
                items.append(doc)
        if phrase:
            items = [
                r
                for r in items
                if any(
                    phrase.casefold() in str(r.get(k, "")).casefold()
                    for k in ("title", "name", "caption", "aliases")
                )
                or kind == "records" and r["id"] in self.live
                and phrase.casefold() in self.live[r["id"]].note.body.casefold()
            ]
        return dict(
            status="found" if items else "unknown",
            items=items if unpaged else items[:limit],
            truncated=not unpaged and len(items) > limit,
        )
