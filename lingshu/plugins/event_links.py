"""同一事项内持有人登记的版本关系。控制记录不加入事实的支持或反证路径。"""

from collections import defaultdict, deque
from dataclasses import asdict, dataclass

from ..kernel import Change, Horizon, Ledger, View
from ..kernel.model import check, key, text
from .catalog_records import annotation, decode
from .changes import _OPT_OUT
from .matching import clean

KIND = ("diary", "event_link")
ACTIONS = {"save_event_link", "remove_event_link"}
DIRECTED = {"contains", "requires"}
TYPES = DIRECTED | {"related", "exclude"}
ENDPOINTS = {
    ("diary", "event"),
    ("diary", "message"),
    ("contacts", "promise"),
    ("contacts", "agreement"),
    ("library", "goal"),
    ("library", "claim"),
}
MAX_LINKS = 128


@dataclass(frozen=True)
class Link:
    source: str
    target: str
    relation: str

    def __post_init__(self):
        """功能名：检查两端和方向。
        适用条件：持有人选择了一个所属、前提、相关或排除关系。
        子功能：禁止自连、空编号和未登记的类型。
        不适用条件：编号正确不代表原件可用。
        """
        check(
            key(self.source) and key(self.target) and self.source != self.target,
            "event_endpoint",
        )
        check(type(self.relation) is str and self.relation in TYPES, "event_relation")


def endpoints(view, event):
    """功能名：限定能进入关系图的原件。
    适用条件：持有人选定了一个事项及其可用部件。
    子功能：按事项重算可读性，排除不完整、争议、拒绝记录及用途不符的内容。
    不适用条件：同名、标签相似和历史上曾可见都不能替代当前检查。
    """
    check(text(event, 96), "event")
    result = {}
    for ident in view.readable(event):
        n = view.live[ident]
        if (n.part, n.kind) not in ENDPOINTS or n.against or not n.complete:
            continue
        if n.kind == "message" and (
            not n.root
            or n.origin != "stated"
            or n.role != "normal"
            or _OPT_OUT.search(clean(n.body))
        ):
            continue
        result[ident] = n
    return result


def _validate(links):
    """功能名：检查整组关系的结构。
    适用条件：同一事项的登记已解码，尚未依照可见性删边。
    子功能：一对原件只接受一种关系，子项只有一个直接上级，包含和前提不能联合成环。
    不适用条件：相关边不传递，也不能据图上没有边推断没有依赖。
    """
    check(len(links) <= MAX_LINKS, "event_capacity")
    pairs = set()
    assigned = set()
    children = defaultdict(list)
    indegree = defaultdict(int)
    for link in links:
        pair = frozenset((link.source, link.target))
        check(pair not in pairs, "event_duplicate")
        pairs.add(pair)
        if link.relation == "contains":
            check(link.target not in assigned, "event_parent")
            assigned.add(link.target)
        if link.relation in DIRECTED:
            children[link.source].append(link.target)
            indegree.setdefault(link.source, 0)
            indegree[link.target] += 1
    queue = deque(k for k, v in indegree.items() if not v)
    while queue:
        for k in children[queue.popleft()]:
            indegree[k] -= 1
            if not indegree[k]:
                queue.append(k)
    check(not any(indegree.values()), "event_cycle")


class Register:
    def __init__(self, view, event):
        """功能名：恢复当前事件登记。
        适用条件：已启用日记的事件关系控制种类。
        子功能：核对管理封签、结构和事项，保持对确切原件版本的绑定。
        不适用条件：不可直接向外提供本对象或其内部编号表。
        """
        check(KIND in view.enabled, "unavailable")
        self.event = event
        self.items = endpoints(view, event)
        self.links = {}
        for row in view.controls:
            n = row.note
            if (
                (n.part, n.kind) != KIND
                or n.event != event
                or row.state != "live"
                or row.archived
            ):
                continue
            payload = decode(view.scope, row)
            check(
                type(payload) is dict
                and set(payload) == {"source", "target", "relation"},
                "event_relation",
            )
            self.links[n.id] = Link(**payload)
        _validate(self.links.values())

    def branch(self, root):
        """功能名：展开可达事件并保留前提缺口。
        适用条件：当前根节点可读，持有人查看已登记的结构。
        子功能：按层展开包含和前提，双向相关与上级只展示一跳，同条关系只交付一次，失效端点只给管理入口。
        不适用条件：可读前提不等于前提已满足，不递归追查排除项或越过失效端点。
        """
        check(key(root) and root in self.items, "event_endpoint")
        seen = {root}
        shown = set()
        queue = deque([(root, 0)])
        rows = []
        while queue:
            here, depth = queue.popleft()
            for version, edge in self.links.items():
                if version in shown:
                    continue
                backward = edge.target == here
                if backward:
                    if edge.relation == "exclude" or (
                        here != root and edge.relation != "related"
                    ):
                        continue
                    there = edge.source
                elif edge.source == here:
                    there = edge.target
                else:
                    continue
                item = self.items.get(there)
                shown.add(version)
                rows.append(
                    {
                        "id": version,
                        "source": here,
                        "target": there if item else None,
                        "relation": edge.relation,
                        "depth": depth + 1,
                        "incoming": backward,
                        "title": item.title if item else None,
                        "kind": item.kind if item else None,
                        "state": "missing" if not item else "readable",
                    }
                )
                if (
                    item
                    and not backward
                    and edge.relation in DIRECTED
                    and there not in seen
                ):
                    seen.add(there)
                    queue.append((there, depth + 1))
        return rows

    def edit(self, view, action, args, when):
        """功能名：登记、换版或解除一条关系。
        适用条件：持有人明确选择两端和类型，修改时给出原登记编号。
        子功能：新建时复核两个版本，解除时只撤下管理记录，不改动原件。
        不适用条件：禁止把失效的旧端点自动重定向到新版本。
        """
        if action == "remove_event_link":
            check(key(args["id"]) and args["id"] in self.links, "event_version")
            return Change("withdraw", args["id"])
        prior = args["previous"]
        link = Link(args["source"], args["target"], args["relation"])
        check(link.source in self.items and link.target in self.items, "event_endpoint")
        if prior is not None:
            check(
                key(prior)
                and prior in self.links
                and (self.links[prior].source, self.links[prior].target)
                == (link.source, link.target),
                "event_version",
            )
            check(self.links[prior] != link, "event_duplicate")
        _validate([v for k, v in self.links.items() if k != prior] + [link])
        if prior is not None:
            when = next(r.note.occurred for r in view.controls if r.note.id == prior)
        return annotation(
            view.scope,
            args["token"],
            *KIND,
            "事件关系",
            self.event,
            when,
            asdict(link),
            prior,
        )


def run(engine, action, args, *, expected, now):
    """功能名：提交持有人明确指定的关系变更。
    适用条件：本机持有人已经核对当前摘要和完整请求。
    子功能：按照原版本复算重复请求，令牌复用时由账本核对变更内容。
    不适用条件：不在检索、重建或模型调用时自动登记。
    """
    check(type(action) is str and action in ACTIONS and type(args) is dict, "fields")
    fields = {"event", "token"} | (
        {"id"}
        if action == "remove_event_link"
        else {"source", "target", "relation", "previous"}
    )
    check(set(args) == fields and key(args["token"]), "fields")
    log = engine._load()
    receipt = log.lookup(args["token"])
    if receipt["status"] == "committed":
        index = receipt["revision"] - 1
        now = log.commits[index].known
        log = Ledger(log.scope, log.commits[:index])
    check(expected == log.head, "stale_snapshot")
    view = View(log, Horizon(now, now), engine.registry.enabled)
    change = Register(view, args["event"]).edit(view, action, args, now)
    return asdict(
        engine.submit((change,), expected=expected, token=args["token"], known=now)
    )
