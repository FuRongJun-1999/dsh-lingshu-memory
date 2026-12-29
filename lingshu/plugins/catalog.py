"""只按本次持有人视图建立分类目录，不切词，不读取原件正文。"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import date

from ..kernel import Rejected, Selection
from ..kernel.ledger import sequence
from ..kernel.model import check, key, text
from .catalog_records import Files, Filing, path_ok
from .life_calendar import calendar_fields

FIELDS = (
    "collection",
    "part",
    "session",
    "person",
    "event",
    "object",
    "purpose",
    "tag",
    "topic",
    "kind",
    "origin",
    "status",
    "role",
    "source",
    "filed",
)
MULTI = ("person", "topic", "object", "collection", "tag", "purpose")


def _day(value):
    """功能名：核对目录筛选日期。
    适用条件：提供十个字符的公历日期。
    子功能：按年月日解析，要求原字符串与标准写法一致且年份在 1900 至 2199 之间。
    不适用条件：不接受周日期或相对日期，不把日期换算成时间点。
    """
    check(type(value) is str and len(value) == 10, "date")
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise Rejected("date") from None
    check(parsed.isoformat() == value and 1900 <= parsed.year <= 2199, "date")
    return value


def _value(field, value):
    """功能名：核对单项筛选值。
    适用条件：上层已确认维度名，值为字符串。
    子功能：按所属维度检查编号、目录路径、状态枚举或文本长度。
    不适用条件：不查目录中是否已有该值，不决定读取资格。
    """
    if field in ("session", "person", "object", "source", "kind", "part"):
        return key(value)
    if field == "collection":
        return path_ok(value)
    if field == "filed":
        return value in ("yes", "no")
    if field == "status":
        return value in ("ready", "disputed", "pending", "archived", "historical")
    if field == "origin":
        return value in ("stated", "observed", "inferred", "retold", "imagined")
    if field == "role":
        return value in ("normal", "duty", "personal", "review")
    return text(value, 96 if field == "event" else 48)


def _group(raw):
    """功能名：核对一组包含或排除条件。
    适用条件：筛选按维度列出字符串数组。
    子功能：拒绝未知维度、空数组、超量、非法取值和重复项，复制每个数组。
    不适用条件：不在这里判断包含与排除是否矛盾。
    """
    check(type(raw) is dict and set(raw) <= set(FIELDS), "filters")
    group = {}
    for field, values in raw.items():
        check(
            type(values) is list
            and 1 <= len(values) <= 32
            and all(type(s) is str and _value(field, s) for s in values)
            and len(set(values)) == len(values),
            "filters",
        )
        group[field] = list(values)
    return group


def checked(raw):
    """功能名：整理完整的目录筛选条件。
    适用条件：持有人指定包含、排除、全部满足或起止日期。
    子功能：核对字段、允许同时满足的维度、同值冲突和日期先后，补齐省略的空条件。
    不适用条件：不能把未知条件静默删掉后扩大搜索范围。
    """
    check(
        type(raw) is dict
        and set(raw) <= {"include", "exclude", "all", "since", "through"},
        "filters",
    )
    include, exclude = (_group(raw.get(k, {})) for k in ("include", "exclude"))
    every = sequence(raw.get("all", []))
    check(
        len(every) <= len(MULTI)
        and all(k in MULTI and k in include for k in every)
        and len(set(every)) == len(every)
        and all(
            not set(v).intersection(exclude.get(k, ())) for k, v in include.items()
        ),
        "filters",
    )
    dates = {k: _day(raw[k]) for k in ("since", "through") if k in raw}
    check(dates.get("since", "") <= dates.get("through", "9999"), "date")
    return {"include": include, "exclude": exclude, "all": list(every), **dates}


def _people(view, index):
    """功能名：汇集人物与原件共同确定的经历主题。
    适用条件：当前视图已启用完整人物标注，其他范围返回空关联。
    子功能：按人物和来源版本配对，优先采用明确经历标签，再补资料关联和关系依据，单列待核推断。
    不适用条件：不从正文猜测参与者，不把同一原件的另一人主题套给当前人。
    """
    if not any(part == "contacts" for part, _ in view.enabled):
        return {}, {}
    from .contact_records import KINDS

    if not all(("contacts", kind) in view.enabled for kind in KINDS):
        return {}, {}
    from .life_events import TOPICS, life_kind
    from .network import Network

    net = Network(view, index=index)
    topics = {}
    for entry in net.experiences.values():
        if life_kind(view, entry.source) not in (None, "inference"):
            topics.setdefault((entry.person, entry.source), entry.topic)
    for p, k in net.pins:
        n = view.live[k]
        topics.setdefault(
            (p, k), "待核推断" if n.origin == "inferred" else TOPICS[n.kind]
        )
    for pairs in net.relations.values():
        for edge in pairs.values():
            for k in edge["evidence"]:
                for p in (edge["left"], edge["right"]):
                    topics.setdefault((p, k), TOPICS[view.live[k].kind])
    return net.people, topics


def _combine(sets, every):
    """功能名：合并同一维度的候选编号。
    适用条件：给定若干编号集合和是否要求全部满足。
    子功能：复制首组后按要求取交集或并集，没给集合时返回空集。
    不适用条件：不改动原索引，不处理跨维度关联。
    """
    acc = None
    for ids in sets:
        if acc is None:
            acc = set(ids)
        elif every:
            acc.intersection_update(ids)
        else:
            acc.update(ids)
    return acc or set()


class _Postings:
    """保留目录字段、人物标注和编号关联，不保留整份视图、原件正文和排序结果。"""

    def __init__(self, view, history, index):
        """功能名：建立本次目录各维度的编号索引。
        适用条件：提供持有人视图、历史开关及可选的人物索引。
        子功能：按原件发生日、当前状态、编目和分类上级登记编号，另存人物与主题配对。
        不适用条件：不保存原件正文，不据目录命中断言条目可引用。
        """
        files = Files(view)
        self.names = files.names
        self.files = files.items
        empty = Filing()
        self.postings = {k: defaultdict(set) for k in FIELDS}
        self.by_pair = defaultdict(set)
        self.days = {}
        self.calendar = defaultdict(set)
        add = self.postings
        readable = view.readable()
        for row in view.history:
            if not history and (row.archived or row.state != "live"):
                continue
            n = row.note
            k = n.id
            self.days[k] = calendar_fields(n.occurred)["day"]
            self.calendar[self.days[k]].add(k)
            for field in ("part", "kind", "event", "role", "origin", "source"):
                add[field][getattr(n, field)].add(k)
            status = (
                "archived"
                if row.archived
                else "historical"
                if row.state != "live"
                else "disputed"
                if k in view.disputes
                else "ready"
                if k in readable
                else "pending"
            )
            add["status"][status].add(k)
            filing = files.items.get(k, empty)
            for field, heading in filing.headings():
                add[field][heading.id].add(k)
            for value in (*n.tags, *filing.tags):
                add["tag"][value].add(k)
            for value in filing.purposes:
                add["purpose"][value].add(k)
            for path in filing.collections:
                parts = path.split("/")
                for count in range(1, len(parts) + 1):
                    add["collection"]["/".join(parts[:count])].add(k)
            add["filed"]["yes" if filing.collections else "no"].add(k)
        self.all_ids = frozenset(self.days)
        self.dates = sorted(self.calendar)
        self.people, pairs = _people(view, index)
        for (person, k), topic in pairs.items():
            if k in self.days:
                add["person"][person].add(k)
                add["topic"][topic].add(k)
                self.by_pair[person, topic].add(k)


class CatalogIndex:
    """每次会话只缓存一份索引。时效、反证或其他状态变化时重建。"""

    def __init__(self):
        """功能名：初始化一次会话的目录缓存。
        适用条件：宿主希望在同一会话重复使用已建索引。
        子功能：清空匹配条件和缓存内容，留待首次请求构建。
        不适用条件：不在构造时打开账本或预载人物资料。
        """
        self.clear()

    def clear(self):
        """功能名：丢弃会话内的目录缓存。
        适用条件：视图发生变化或持有人结束本次使用。
        子功能：同时释放匹配条件和对应的编号索引。
        不适用条件：不删除账本或改变原有编目。
        """
        self._key = self._postings = self._editions = None

    def postings(self, view, history, index):
        """功能名：判断目录索引是否仍可复用。
        适用条件：已提供本次视图和历史开关。
        子功能：比较范围、部件、版本、对象、归档与有效状态、可读集合和反对关系，变化时重建。
        不适用条件：不能只凭账本版本判定状态未变，不沿用旧的授权结论。
        """
        assignment = getattr(index,"revision",())
        if self._editions is view.editions and self._key[3] == history and self._key[-1] == assignment:
            return self._postings
        identity = (
            view.scope,
            view.enabled,
            view.head,
            history,
            view.horizon.subject,
            tuple((r.note.id, r.state, r.archived) for r in view.history),
            tuple((r.note.id, r.state, r.archived) for r in view.controls),
            view.readable(),
            frozenset(view.disputes),
            frozenset(k for k, proof in view.proofs.items() if proof.objections),
            assignment,
        )
        if identity != self._key:
            self.clear()
            self._postings = _Postings(view, history, index)
            self._key = identity
        self._editions = view.editions
        return self._postings


class Catalog:
    """供持有人浏览和筛选目录，浏览过程无需将原件交给排序器。"""

    def __init__(self, view, *, history=False, index=None, cache=None):
        """功能名：打开当前持有人的目录。
        适用条件：给定视图、历史开关及可选缓存。
        子功能：按需复用或重建索引，保留本次视图用于核对编号和争议。
        不适用条件：不把开启历史当成恢复已撤回的原件，不向排序器发送原文。
        """
        check(type(history) is bool, "filters")
        self.view = view
        data = (
            cache.postings(view, history, index)
            if cache is not None
            else _Postings(view, history, index)
        )
        self.postings = data.postings
        self.by_pair = data.by_pair
        self.days = data.days
        self.calendar = data.calendar
        self._all = data.all_ids
        self.dates = data.dates
        self.names = data.names
        self.files = data.files
        self.people = data.people

    def _match(self, base, include, every):
        """功能名：按包含条件收窄候选。
        适用条件：已经排除指定日期之外和明确排除的编号。
        子功能：不同维度取交集，同维度按要求取并集或交集，人物和主题同时出现时核对配对。
        不适用条件：不能用两名参与者各自满足的一项条件拼出虚假的同人经历。
        """
        ids = base
        people = include.get("person")
        topics = include.get("topic")
        for field, values in include.items():
            if topics and people and field in ("person", "topic"):
                continue
            ids = ids.intersection(
                _combine(
                    (self.postings[field].get(v, ()) for v in values), field in every
                )
            )
        if people and topics:
            # 同一份原件里不同人物的经历主题可能完全不同。
            ids = ids.intersection(
                _combine(
                    (
                        _combine(
                            (self.by_pair.get((p, t), ()) for t in topics),
                            "topic" in every,
                        )
                        for p in people
                    ),
                    "person" in every,
                )
            )
        return ids

    def _base(self, spec):
        """功能名：按日期和排除条件建立候选底集。
        适用条件：筛选规格已经核对。
        子功能：保留两个端点之间或恰好在端点的发生日，再移除任一排除项命中的编号。
        不适用条件：不套用包含项和文本相关性，不修改目录内容。
        """
        start = spec.get("since", "")
        end = spec.get("through", "9999")
        if not spec["exclude"] and "since" not in spec and "through" not in spec:
            return self._all
        days = self.dates[
            bisect_left(self.dates, start) : bisect_right(self.dates, end)
        ]
        ids = set().union(*(self.calendar[day] for day in days))
        for field, values in spec["exclude"].items():
            for value in values:
                ids.difference_update(self.postings[field].get(value, ()))
        return ids

    def select(self, filters):
        """功能名：把目录选择绑定到当前视图。
        适用条件：持有人提交一套筛选条件。
        子功能：先验条件，再依次处理底集与包含项，返回和视图绑定的不可变编号集合。
        不适用条件：不交付正文，不能把选择结果套用到另一个快照。
        """
        spec = checked(filters)
        ids = self._match(self._base(spec), spec["include"], spec["all"])
        return Selection(self.view, frozenset(ids))

    def browse(self, filters):
        """功能名：浏览原件地址和争议提示。
        适用条件：需要按发生时间倒序展示当前筛选结果。
        子功能：稳定排列编号，标出仅供核对的争议项及争议组是否跨出筛选结果。
        不适用条件：不自动展开筛选以外的材料，打开原文仍须另行检查。
        """
        view = self.view
        selected = self.select(filters).ids
        ids = sorted(
            selected, key=lambda k: (view.editions[k].note.occurred, k), reverse=True
        )
        groups = {view.disputes[k] for k in ids if k in view.disputes}
        outside = any(not g <= selected for g in groups)
        return {
            "ids": ids,
            "flags": {
                k: {"use": "review", "readable": False}
                for k in ids
                if k in view.disputes
            },
            "disputed": bool(groups),
            "review_limited": outside,
            "review_outside": outside,
        }

    def _option(self, field, value, count):
        """功能名：补齐单个筛选选项的显示信息。
        适用条件：维度取值来自这份索引，已算出该条件下的数量。
        子功能：人物显示同名区分码等标注，会话和物品补充登记名称，其他维度保留值和数量。
        不适用条件：不查找未登记的人物或原件，不靠同名合并编号。
        """
        result = {"value": value, "count": count}
        if field == "person":
            entry = self.people[value]
            result.update(
                name=entry["name"],
                code=entry["code"],
                caption=entry["caption"],
                aliases=entry["aliases"],
            )
        if field in ("session", "object"):
            result["name"] = self.names[field, value]
        return result

    def describe(self, filters):
        """功能名：统计可继续选择的目录项。
        适用条件：持有人要查看检索排序前的分面数量。
        子功能：保留其他维度和排除限制，全部满足模式继续约束同维度选项，按人物和主题配对复算，再按数量和取值排序。
        不适用条件：零计数项仍可展示，数量不表示正文有权读出或已进入本次材料。
        """
        spec = checked(filters)
        base = self._base(spec)
        include, every = spec["include"], spec["all"]
        matched = self._match(base, include, every)
        result = {}
        for field, postings in self.postings.items():
            other = {k: v for k, v in include.items() if k != field or k in every}
            candidates = (
                matched if other == include else self._match(base, other, every)
            )
            options = []
            for value, ids in postings.items():
                if candidates is self._all:
                    options.append(self._option(field, value, len(ids)))
                    continue
                pool = candidates.intersection(ids)
                # 计数只看同一人物与主题的配对，排除共同参与者各自的经历。
                if pool and (
                    field == "topic"
                    and "person" in other
                    or field == "person"
                    and "topic" in other
                ):
                    pair = {k: other[k] for k in ("person", "topic") if k in other}
                    pair[field] = [*pair.get(field, ()), value]
                    pool = self._match(pool, pair, every)
                options.append(self._option(field, value, len(pool)))
            result[field] = sorted(options, key=lambda o: (-o["count"], o["value"]))
        return {"total": len(self.days), "selected": len(matched), "options": result}
