"""事项树与原件归属操作。预览和提交共用可见目录，变化以同库版本单批保存。"""

from __future__ import annotations

from ..kernel import Rejected
from ..kernel.ledger import digest
from ..kernel.model import check, key
from ..kernel.protection import SERIES, flags as protection_flags
from .work_catalog import normalized, strings
from .work_sources import scope,self_pins

OPERATIONS = {
    "reparent": {"parent"},
    "aliases": {"aliases"},
    "move": {"matter", "related", "items", "include_dependencies"},
    "merge_matter": {"into"},
    "split_matter": {"items", "name", "parent", "include_dependencies"},
    "archive": set(),
    "restore": set(),
    "undo": set(),
}


class Dependencies(Rejected):
    """仅供当前读者选择的已核实依赖。"""

    def __init__(self, items):
        """功能名：提供可选的同行项目。适用条件：确认有权知晓且未选择联动。
        子功能：给调用者稳定编号和可识别题名。不适用条件：不返回不可读记录的数量或其他线索。
        """
        super().__init__("dependencies")
        self.related = items


def label(d, item):
    """功能名：取得已获读权的短标题。适用条件：已定位原件和归属。
    子功能：区分人物、关系、普通资料及其他登记。不适用条件：不显示隐藏依据名称。
    """
    info = d.summary(item)
    return info.get("title") or info.get("name") or info.get("label") or "关联记录"


def proof(d, items, controls=()):
    """功能名：记录本次预览涉及的引用。适用条件：能够逐个查看有关资料。
    子功能：核实原件现行版、管理记录版本和相关登记的前版，供实际提交复核。不适用条件：不拿名称代替版本。
    """
    for item in sorted(items):
        ident = d.edition(item)
        d.book.pin("edition", item, ident)
        d.book.get("record", item, watch=True)
        d.book.get("task", item, watch=True)
    for item in sorted(controls):
        d.book.pin("control", item, d.facets[item].note.id)


def check_version(d, target, params, series):
    """功能名：核对调用者指定的前版。适用条件：有稳定编号和可见现行版本。
    子功能：按业务版本拒绝旧预览。不适用条件：不把空旧库标记当作可任意修改的版本。
    """
    if "version" in params:
        row = d.book.current(series, target)
        check(row and row["version"] == params["version"], "stale_snapshot")


class Organizer:
    """单项操作的只读计算和同批变化集合。"""

    def __init__(self, directory, rid):
        """功能名：准备一次事项变更。适用条件：已绑定实例、快照和真实读权。
        子功能：捕获变更前目录和原件的有效归属。不适用条件：不在构造时保存任何内容。
        """
        self.d = directory
        self.rid = rid
        self.book = directory.book
        self.old = {}
        self.handled = set()
        self.extra = set()
        self.control = set()
        self.watch = set()
        self.family = set()
        self.locations = set()
        self.existing = set(directory.matters)
        self.placements = {i: directory.placement(i) for i in directory.all_items()}

    def node(self, ident, *, archived=False):
        """功能名：读取涉及的事项。适用条件：本次操作允许对应归档状态。
        子功能：沿完整路径锁定可见名称、私有边界和版本。不适用条件：不激活已合并的别名入口。
        """
        d = self.d
        check(
            key(ident) and ident in d.matters and not d.matters[ident].get("merged"),
            "matter_missing",
        )
        check(archived or not d.inactive(ident), "matter_archived")
        for parent in d.lineage(ident):
            if ("matter", parent) not in self.old:
                self.book.pin("tree", parent, digest(d.matters[parent]))
                self.book.get("matter", parent, watch=True)
        return d.matters[ident]

    def locations_of(self, series, ident, before, after):
        """功能名：收集归属调整的来源和目的。适用条件：移动、改挂、合并、拆分及其撤销。
        子功能：没有文字差异的目标也按实际归属核对。不适用条件：不将本次新建的节点视为他人所有。
        """
        if series == "matter":
            self.locations.add(ident)
            for row in (before, after):
                if row:
                    self.locations.update((row.get("parent"), row.get("merged")))
        else:
            for row in (before, after):
                self.locations.update((row["matter"], *row["related"]))

    def put(self, series, ident, before, after):
        """功能名：记录变更前后。适用条件：本次变更内的原归属、事项或新节点。
        子功能：只存第一次所见的旧值，支持整批撤销。不适用条件：不把中间投影当成已生效状态。
        """
        self.locations_of(series, ident, before, after)
        if before == after:
            return
        self.old.setdefault((series, ident), before)
        self.book.put(series, ident, after)
        if series == "matter":
            self.d.matters[ident] = after

    def check_not_protected(self, ids: set[str]) -> None:
        """功能名：阻止归档带不可遗忘标记的原件。适用条件：已核准协作范围，准备归档或撤销恢复。
        子功能：逐项核对成员原件的保护标记，未知或受保护即拒绝整批。
        不适用条件：不改变不可覆盖的判断，不处理单条原件的归档入口。
        """
        for i in sorted(ids):
            rows = self.d.versions.get(i, ())
            if not rows:
                # 控制条目没有普通原件链。若仍有保护记录，不能推断其可归档。
                check(self.book.get(SERIES, i, watch=True) is None, "protection_unknown")
                continue
            guard = protection_flags(self.book, [r.note.id for r in rows], watch=True)
            check(guard is not None, "protection_unknown")
            check(not guard["protected"], "cannot_forget")

    def descendants(self, target):
        """功能名：找出当前事项和全部下级。适用条件：可见单父树。
        子功能：拒绝损坏的链，绑定直接或间接变更。不适用条件：不按照名称扩展范围。
        """
        return {
            k
            for k, v in self.d.matters.items()
            if not v.get("merged") and target in self.d.lineage(k)
        }

    def members(self, group, *, related=False):
        """功能名：清点本次变更影响的成员。适用条件：整项归档、拆分或合并。
        子功能：按主次归属核对可见及不可见分支，相关资料不完整时不交付详情。不适用条件：不输出未授权记录的名称和数量。
        """

        def matches(row):
            """功能名：判定归属。适用条件：当前归类记录。
            子功能：按编号比较主事项和可选关联。不适用条件：不按旧名匹配。
            """
            return row["matter"] in group or (
                related and bool(group.intersection(row["related"]))
            )

        for i, meta in self.book.items("record"):
            if matches(meta) and meta.get("edition", True) is not None:
                if i not in self.placements:
                    # 旧分类、过期与撤销产生的归档版仍留在历史，不属于当前批次。
                    rows = self.d.versions.get(i, ())
                    check(rows and rows[-1].archived and self.d.known_chain(rows[-1].note.id),
                          "dependency_unknown")
                    self.book.pin("archived", i, rows[-1].note.id)
                    self.book.get("record", i, watch=True)
        ids = {i for i, pos in self.placements.items() if matches(pos)}
        self.book.pin(
            "membership", digest([sorted(group), related]), digest(sorted(ids))
        )
        return ids

    def dependencies(self, items, include, *, bulk=False):
        """功能名：核对完整移动范围。适用条件：目标事项和所选原件明确。
        子功能：查反向引用、前提、经历、计划与验收登记，给出可读依赖的联动清单。不适用条件：不越过资料范围。
        """
        check(type(include) is bool, "arguments")
        d = self.d
        for i in items:
            check(i in self.placements and (d.valid(i, check_matter=False) or bulk and d.changed_basis(i)),
                  "stale_target")
        all_items, controls, external = scope(d, items, bulk=bulk)
        if bulk and any(d.changed_basis(i) for i in all_items | external):
            self.book.preview.append("部分资料仍引用旧版。归属调整会保留历史，不会让旧依据重新生效。")
        missing = all_items - items
        if missing and not include:
            raise Dependencies([dict(id=i, title=label(d, i)) for i in sorted(missing)])
        self.control.update(controls)
        self.handled.update(items if bulk else all_items)
        self.extra.update(external | (missing if bulk else set()))
        proof(d, all_items | external, controls)
        self_pins(d,all_items|external|controls)
        if controls or external or missing:
            self.book.preview.append(
                f"关联核对涉及 {len(missing)} 项同组资料、{len(controls)} 份排期或验收登记、{len(external)} 项其他来源。原件编号和依据保留。"
            )
        return items if bulk else all_items

    def place(self, i, main, links):
        """功能名：重新定位整条版本链。适用条件：已核对主次事项与依赖。
        子功能：检查目标读者，保留原版和关联，不改原文、依据与时间。不适用条件：不允许公开原件带上私有事项标识。
        """
        d = self.d
        old = self.placements[i]
        route = d.assigned[i]
        for ident in (main, *links):
            row = self.node(ident)
            check(
                not row.get("private")
                or (route.area == "session" and row["private"] == route.sid),
                "matter_scope",
            )
        check(main not in links and len(links) == len(set(links)) <= 16, "references")
        after = {**old, "matter": main, "related": list(links)}
        if old != after:
            original = old["matter"]
            self.node(original)
            if (
                not self.book.current("matter", original)
                and ("matter", original) not in self.book.edits
            ):
                self.book.put("matter", original, d.matters[original])
            self.put("record", i, old, after)
            self.book.preview.append(
                "「"
                + label(d, i)
                + "」 从「"
                + d.path(original)
                + "」归入「"
                + d.path(main)
                + "」。"
            )

            if old["related"] != list(links):
                self.book.preview.append(
                    "该原件的关联事项将改为 "
                    + ("、".join(d.path(k) for k in links) or "无")
                    + "。"
                )

    def parent(self, ident, parent):
        """功能名：校验单一父事项。适用条件：已有或即将创建的事项。
        子功能：拒绝自指、后代、数组、另一私有范围和已归档位置。不适用条件：不替用户猜测父项。
        """
        if parent is None:
            return
        check(key(parent) and ident != parent, "matter_tree")
        d = self.d
        row = self.node(parent)
        check(ident not in d.lineage(parent), "matter_tree")
        check(row.get("private") == d.matters[ident].get("private"), "matter_scope")

    def move(self, source, params, *, split=False):
        """功能名：独立、批量移动或拆分资料。适用条件：有权读取所选完整版本和目的事项。
        子功能：核对关联，预览已有目标，保留未点选的原有关联。不适用条件：不更换原件可见性或任意合并正文。
        """
        d = self.d
        ids = strings(params.get("items", []), 100)
        check(all(i in self.placements for i in ids), "stale_target")
        if split:
            old = self.node(source)
            check(
                ids and all(self.placements[i]["matter"] == source for i in ids),
                "references",
            )
            destination = d.lookup(
                params.get("name"),
                create=True,
                rid=self.rid,
                explicit=True,
                private=old.get("private"),
            )
            parent = params.get("parent", old["parent"])
            self.parent(destination, parent)
            self.put(
                "matter",
                destination,
                None,
                {**d.matters[destination], "parent": parent},
            )
            self.watch.add(destination)
        else:
            destination = params.get("matter", self.placements[source]["matter"])
            self.node(destination)
            check(source not in ids, "references")
            ids = [source, *ids]
        batch = self.dependencies(set(ids), params.get("include_dependencies", False))
        for item in sorted(batch):
            old = self.placements[item]
            if split:
                check(old["matter"] == source, "dependency_unknown")
            links = (
                strings(params["related"])
                if "related" in params and item in ids
                else [i for i in old["related"] if i != destination]
            )
            self.place(item, destination, links)
        check(any(k == "record" for k, _ in self.old), "unchanged")
        self.book.receipt.update(matter_id=destination, moved=len(batch))

    def merge(self, source, into):
        """功能名：合并两项事项。适用条件：持有人或当前准许的助手明确指定来源和去向。
        子功能：原件与次关联去重迁移，直接子项挂在新位置，旧名作为别名，保留可撤销快照。不适用条件：不能合入自己的后代或改变可见范围。
        """
        d = self.d
        first = self.node(source)
        next_row = self.node(into)
        check(source not in d.lineage(into), "matter_tree")
        check(first.get("private") == next_row.get("private"), "matter_scope")
        ids = self.members({source}, related=True)
        self.dependencies(ids, True, bulk=True)
        self.watch.add(source)
        self.book.preview.append(
            "把「"
            + d.path(source)
            + "」合入已有事项「"
            + d.path(into)
            + "」。不合并或删除原文。"
        )
        for i in sorted(ids):
            old = self.placements[i]
            dest = into if old["matter"] == source else old["matter"]
            links = list(
                dict.fromkeys(into if k == source else k for k in old["related"])
            )
            self.place(i, dest, [k for k in links if k != dest])
        for child in sorted(self.descendants(source)):
            row = d.matters[child]
            if row["parent"] == source:
                self.put("matter", child, row, dict(row, parent=into))
        aliases = [*next_row["aliases"], first["name"], *first["aliases"]]
        by_name = {
            normalized(n): n
            for n in aliases
            if normalized(n) != normalized(next_row["name"])
        }
        self.put(
            "matter", into, next_row, dict(next_row, aliases=list(by_name.values()))
        )
        self.put("matter", source, first, dict(first, merged=into, archived=True))
        self.book.receipt.update(matter_id=into, moved=len(ids))

    def undo(self, target: str) -> bool:
        """功能名：撤销一次归属调整。适用条件：全部相关前版、控制登记和可见范围仍符合原操作。
        子功能：核对成员和新引用，再创建恢复版，返回是否需要复查归档保护。不适用条件：不覆盖后来修改、新增子项或已转入的其他资料。
        """
        d = self.d
        saved = self.book.get("arrangement", target, watch=True)
        check(saved and not saved.get("reversed"), "stale_target")
        for series, item, old in saved["before"]:
            check(
                series == "record"
                and item in self.placements
                or series == "matter"
                and item in d.matters,
                "stale_target",
            )
            current = self.book.current(series, item)
            check(current and current["request"] == target, "stale_snapshot")
            self.book.get(series, item, watch=True)
        for ident in saved["watch"]:
            affected = {
                k
                for k, v in d.matters.items()
                if v["parent"] == ident and not v.get("merged")
            }
            check(
                not affected
                and self.members({ident}, related=True) <= set(saved["handled"]),
                "stale_snapshot",
            )
        for series, ident, old in saved["before"]:
            current = d.matters[ident] if series == "matter" else self.placements[ident]
            self.locations_of(series, ident, old, current)
        family = set(saved.get("family", ()))
        self.locations.update(family)
        if family:
            check(self.descendants(saved["target"]) == family, "stale_snapshot")
            check(self.members(family) == set(saved["handled"]), "stale_snapshot")
        rearchive = any(
            series == "matter" and old and old.get("archived")
            and not d.matters[item].get("archived")
            for series, item, old in saved["before"]
        )
        if saved["handled"]:
            self.dependencies(set(saved["handled"]), True, bulk=True)
            check(self.signature() == saved["signature"], "stale_snapshot")
        # 先完整恢复树的投影，避免逐项校验时新旧父节点混杂。
        for series, item, old in saved["before"]:
            if series == "matter":
                if old is None:
                    old = dict(d.matters[item], archived=True, merged="undone")
                d.matters[item] = old
                self.book.put(series, item, old)
        for series, item, old in saved["before"]:
            if series == "matter":
                row = d.matters[item]
                if row["parent"]:
                    self.parent(item, row["parent"])
                if not row.get("merged"):
                    self.book.preview.append(
                        "恢复事项「" + d.path(item) + "」的原有设置与位置。"
                    )
            else:
                route = d.assigned[item]
                for dest in [old["matter"], *old["related"]]:
                    node = self.node(dest)
                    check(
                        not node.get("private")
                        or (route.area == "session" and route.sid == node["private"]),
                        "matter_scope",
                    )
                self.book.put(series, item, old)
                self.book.preview.append(
                    "将「"
                    + label(d, item)
                    + "」恢复到「"
                    + d.path(old["matter"])
                    + "」。"
                )
        for i in d.matters:
            d.lineage(i)
        self.book.put("arrangement", target, dict(saved, reversed=self.rid))
        self.book.preview.append("恢复这次调整前的归属和层级，保留本次调整与撤销历史。")
        self.book.receipt.update(reversed=target)
        return rearchive

    def signature(self):
        """功能名：核对撤销的引用边界。适用条件：原件与管理记录均可核实。
        子功能：绑定同组记录、实际依赖版和控制版本。不适用条件：不根据题名或数量确认相同。
        """
        d = self.d
        return digest(
            [
                [
                    i,
                    d.edition(i),
                    sorted(d.refs.get(i, set())),
                    (d.book.current("task", i) or {}).get("version"),
                ]
                for i in sorted(self.handled | self.extra)
            ]
            + [[i, d.facets[i].note.id] for i in sorted(self.control)]
        )

    def apply(self, params):
        """功能名：按已知动作生成变更集。适用条件：合法的原件和事项编号。
        子功能：处理树层级、别名、归档恢复、移动、合并、拆分与撤销，绑定业务版本和预览，核对协作范围后复查归档保护。
        不适用条件：不自行发布、不执行审批，不利用整理提升读权。
        """
        d = self.d
        op = params.get("operation")
        target = params.get("target")
        check(
            op in OPERATIONS
            and key(target)
            and set(params)
            <= {"operation", "target", "version", "reason", "cross"} | OPERATIONS[op],
            "arguments",
        )
        if op == "undo":
            rearchive = self.undo(target)
            d.collaborate(params, operations=[("arrangement", target)], records=self.handled,
                          matters=self.locations & self.existing)
            if rearchive:
                self.check_not_protected(self.handled)
            return
        if op == "move":
            check(target in self.placements, "stale_target")
            check_version(d, target, params, "record")
            self.move(target, params)
        else:
            check_version(d, target, params, "matter")
            row = self.node(target, archived=op == "restore")
            if op == "merge_matter":
                self.merge(target, params.get("into"))
            elif op == "split_matter":
                self.move(target, params, split=True)
            else:
                path = d.path(target)
                if op == "reparent":
                    check("parent" in params, "arguments")
                    parent = params["parent"]
                    self.parent(target, parent)
                    new = dict(row, parent=parent)
                    self.book.preview.append(
                        "把「"
                        + path
                        + "」放到"
                        + ("「" + d.path(parent) + "」下。" if parent else "最上层。")
                    )
                elif op == "aliases":
                    aliases = params.get("aliases")
                    check(isinstance(aliases, list) and len(aliases) <= 24, "name")
                    check(
                        len({normalized(v) for v in [*aliases, row["name"]]})
                        == len(aliases) + 1,
                        "name",
                    )
                    new = dict(row, aliases=aliases)
                    self.book.preview.append(
                        "更新「"
                        + path
                        + "」的别名为 "
                        + ("、".join(aliases) or "无")
                        + "。保留原名称和编号。"
                    )
                else:
                    archived = op == "archive"
                    check(archived != row["archived"], "unchanged")
                    if not archived and row["parent"]:
                        self.node(row["parent"])
                    self.family = self.descendants(target)
                    ids = self.members(self.family)
                    self.dependencies(ids, True, bulk=True)
                    new = dict(row, archived=archived)
                    self.book.preview.append(
                        ("归档" if archived else "恢复")
                        + "「"
                        + path
                        + "」及下级事项，共涉及 "
                        + str(len(ids))
                        + " 项资料。原文与关联保留。"
                    )
                self.put("matter", target, row, new)
                self.book.receipt["matter_id"] = target
        check(self.old, "unchanged")
        d.collaborate(params, records=self.handled, matters=(self.locations & self.existing) | self.family)
        if op == "archive":
            self.check_not_protected(self.handled)
        self.book.pin(
            "arrange",
            self.rid,
            digest([sorted(self.handled), self.signature(), self.book.preview]),
        )
        self.book.put(
            "arrangement",
            self.rid,
            dict(
                operation=op,
                before=[[s, i, v] for (s, i), v in self.old.items()],
                watch=sorted(self.watch),
                family=sorted(self.family),
                target=target,
                handled=sorted(self.handled),
                signature=self.signature(),
            ),
        )
        self.book.receipt.update(arrangement_id=self.rid)
