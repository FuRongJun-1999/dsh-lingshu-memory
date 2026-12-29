"""由原账本和同库修订历史构成的可见事项及原件目录。名称只用于显示和定位。"""

from __future__ import annotations

from dataclasses import asdict
import unicodedata

from ..kernel.ledger import digest
from ..kernel.model import check, key, text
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
        self.matters = {i: v for i, v in book.items("matter") if self.can_read(v)}
        self.versions = {}
        self.roots = {}
        self.live = {}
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

    def visible(self, rid):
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
                or not self.allows(i)
                or self.view.editions[i].archived
                or note.archive_only
                or note.against
                or i in self.view.disputes
            ):
                return False
            queue.extend(note.references)
        return True

    def _place(self, item, event, route):
        """功能名：建立旧版事项的只读投影。适用条件：原件已可见但可能没有新归属登记。
        子功能：保留旧工作来源差别，私有内容独立，改名后仍按原编号恢复。不适用条件：不按同名合并旧会话。
        """
        if self.book.current("record", item):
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
        if item in self.entries:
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
            matches = [
                i
                for i, row in self.matters.items()
                if not row.get("merged")
                and name in {normalized(x) for x in (row["name"], *row["aliases"])}
                and (not row.get("private") or row["private"] == private)
            ]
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
        check(not data.get("archived") and not data.get("merged"), "matter_archived")
        self.book.pin("destination", ident, digest(data))
        return ident

    def assign(self, item, params, route, *, default):
        """功能名：登记一主多关联。适用条件：已准备新增可定位原件。
        子功能：可按名称建立主事项，关联只能指向已知事项，私有名称不公布。不适用条件：不复制原件，不改授权。
        """
        private = route.sid if route.area == "session" else None
        value = params.get("matter", default)
        check(type(value) is str, "matter_missing")
        main = self.lookup(value, create=True, private=private)
        related = strings(params.get("related", []))
        for other in related:
            check(other in self.matters and other != main, "references")
            self.lookup(other, private=private)
        self.book.put("record", item, dict(matter=main, related=related))
        self.book.receipt.update(record_id=item, matter_id=main)
        return self.matters[main]["name"]

    def matter_change(self, action, params, rid):
        """功能名：登记事项或更名。适用条件：通过两档写入口准备的新建或更新。
        子功能：校验显示名、旧名、确切前版并保持稳定编号。不适用条件：不能授权、修改人格或代替审批。
        """
        if action == "remember":
            check(
                {"part", "name"} <= params.keys() <= {"part", "name", "reason"},
                "arguments",
            )
            target = self.lookup(params["name"], create=True, rid=rid, explicit=True)
        else:
            check(
                action == "update_memory"
                and {"target", "operation", "name"}
                <= params.keys()
                <= {"target", "operation", "name", "version", "reason"}
                and params["operation"] == "rename",
                "arguments",
            )
            target = params["target"]
            check(key(target) and target in self.matters, "matter_missing")
            row = self.matters[target]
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
        )
        if item in self.people:
            return dict(
                info,
                part="person",
                edition=self.entries[item][0].note.id,
                **asdict(self.people[item]),
            )
        if item in self.links:
            return dict(
                info,
                part="relation",
                edition=self.entries[item][0].note.id,
                **asdict(self.links[item]),
            )
        n = self.live[item].note
        return dict(
            info,
            edition=n.id,
            part="plan" if n.kind == "goal" else n.part,
            title=at.get("display_title", n.title),
            occurred=n.occurred.isoformat(),
            editor=self.assigned[n.id].marker(),
            source=n.source,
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
            or item in self.links,
            "stale_target",
        )
        rows = []
        for entry in self.book.history.get((series, item), ()):
            entry = {k: v for k, v in entry.items() if k != "values"}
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

    def query(self, data):
        """功能名：查事项、原件目录或修订。适用条件：显式按编号、事项或类型调阅。
        子功能：关联入口去重，读到固定数量后标记截断。不适用条件：不把目录结果当作事实或授权凭据。
        """
        check(
            set(data) <= {"kind", "target", "query", "matter", "limit", "cross","author"},
            "arguments",
        )
        kind = data["kind"]
        target = data.get("target")
        check(target is None or key(target), "target")
        author=data.get("author")
        check(author is None or text(author,32),"arguments")
        if kind == "history":
            check(author is None,"arguments")
            return self.versions_of(self.roots.get(target, target))
        limit = data.get("limit", 30)
        phrase = data.get("query", "")
        check(
            type(limit) is int
            and 1 <= limit <= 100
            and type(phrase) is str
            and len(phrase) <= 256,
            "arguments",
        )
        items = []
        if kind == "matters":
            check(author is None,"arguments")
            for ident, row in self.matters.items():
                if target and target != ident:
                    continue
                current = self.book.current("matter", ident)
                items.append(
                    dict(
                        id=ident,
                        version=current["version"] if current else None,
                        **{k: v for k, v in row.items() if k != "private"},
                    )
                )
        else:
            check(kind in ("records", "people", "plans"), "arguments")
            main = data.get("matter")
            if main is not None:
                check(type(main) is str, "matter_missing")
                if main not in self.matters:
                    main = self.lookup(main)
            for item in (*self.live, *self.people, *self.links):
                if target and self.roots.get(target, target) != item:
                    continue
                if item in self.live and not self.visible(self.live[item].note.id):
                    continue
                doc = self.summary(item)
                if author and author not in (doc["creator"],doc.get("editor")):
                    continue
                if (
                    kind == "people"
                    and doc["part"] != "person"
                    or kind == "plans"
                    and doc["part"] != "plan"
                ):
                    continue
                if main and main not in (doc["matter"], *doc["related"]):
                    continue
                items.append(doc)
        if phrase:
            items = [
                r
                for r in items
                if any(
                    phrase.casefold() in str(r.get(k, "")).casefold()
                    for k in ("title", "name", "caption", "aliases")
                )
            ]
        return dict(
            status="found" if items else "unknown",
            items=items[:limit],
            truncated=len(items) > limit,
        )
