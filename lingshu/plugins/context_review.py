"""受管宿主的只读复核。当前话题决定查哪些原件，原件的资格另行核对。"""

from . import knowledge
from .answer_review import Turn
from .chat_recall import Conversation
from .contact_records import Person, Relation, records
from .network import Network
from .recall_cues import CueQuery
from .matching import clean
from .turn_signals import Lexicon, TopicIndex, _matches, explicit_topics, interpret

_LEXICON = Lexicon()


class _Directory:
    def __init__(self, matter, allowed, denied):
        """功能名：限定关系网。适用条件：同库同事项。子功能：绑定两类过滤集合。不适用条件：不授予新权限。"""
        self.matter, self.allowed, self.denied = matter, allowed, denied

    def rows(self, view):
        """功能名：筛选可查关系。适用条件：有当前授权。
        子功能：排除撤回的控制链，要求关系的全部原件仍可查。
        不适用条件：不从经历或同名推断关系。
        """
        rows = []
        for stable, row, data, chain in records(view):
            if self.denied.intersection(chain):
                continue
            if isinstance(data, Person) or (
                isinstance(data, Relation)
                and data.matter == self.matter
                and self.allowed.issuperset(data.evidence)
            ):
                rows.append((stable, row, data, chain))
        return rows


def _relations(view, matter, allowed, denied, signals):
    """功能名：按当前称谓和关系查出处。适用条件：已登记的同事项关系。
    子功能：同名先暂缓，单人按关系名查直接边，两人查最多两跳的明确路径。
    不适用条件：没有原件的关系不可用，多跳不证明直接关系。
    """
    net = Network(view, index=_Directory(matter, allowed, denied))
    names = {}
    for ident, card in net.people.items():
        for name in (card["name"], *card["aliases"]):
            if len(name) >= 2:
                names.setdefault(clean(name), set()).add(ident)
    # 人名保留字面，不能用天气、技术或其他话题的同义词改名。
    found = []
    for name, people in names.items():
        if any(name in phrase and _matches(name, phrase) for phrase in signals.phrases):
            if len(people) != 1:
                return "ambiguous", ()
            found.extend(people)
    people = list(dict.fromkeys(found))
    if len(people) > 2:
        return "ambiguous", ()
    if not people:
        return None, ()
    if len(people) == 2:
        graph = net.graph(matter=matter, start=people[0], target=people[1], max_depth=2)
        if graph["truncated"]:
            return "limit", ()
        edges = graph["edges"]
        if not explicit_topics(
            _LEXICON,
            ("关系", "关联", "认识", "联系", *(e["label"] for e in edges)),
            signals,
        ):
            return None, ()
    else:
        edges = [
            edge
            for edge in net.adjacent[people[0], matter]
            if explicit_topics(_LEXICON, (edge["label"],), signals)
        ]
        if len(edges) > 1:
            return "ambiguous", ()
    return None, tuple(k for edge in edges for k in edge["evidence"])


def _dialog(view, ids, recent, query, lookup, matches):
    """功能名：复用对话联想与显式查证。适用条件：宿主确认的同会话用户原话按时间给出。
    子功能：临时附加最近轮，映射回原件，对反证、争议与预算不足暂缓。
    不适用条件：不把普通搜索补位、助手猜测或近期原话当成主动联想。
    """
    window = Conversation(view.head)
    rows = tuple(
        Turn(i, view.live[k].occurred.isoformat(), view.live[k].body)
        for i, k in enumerate(ids, 1)
    )
    cut = len(rows) - recent
    try:
        window.extend(view.head, rows[:cut])
        if lookup:
            only = (
                frozenset(i for i, k in enumerate(ids, 1) if matches(k))
                if matches
                else None
            )
            result = window.lookup(
                view.head, query, now=view.horizon.valid_at, only=only
            )
            selected = result.used_turns
        else:
            result = window.review(
                view.head, query, now=view.horizon.valid_at, recent=rows[cut:]
            )
            selected = tuple(
                item.turn for item in (*result.associations, *result.reminders)
            )
    except ValueError:
        return "invalid_history", ()
    if result.disputed_turns:
        return "conflict", ()
    if (
        result.status in ("budget", "stale", "incomplete")
        or result.omitted_due
        or result.omitted_recent
    ):
        return "incomplete", ()
    return None, tuple(ids[i - 1] for i in selected if i <= cut)


def review(view, matter, allowed, denied, query, ids, recent, lookup, filings):
    """功能名：复核本次关联的知识依据。适用条件：原件和编目已按当前授权收窄。
    子功能：合并话题、人物关系和对话线索，整组核对人工知识条目及每条依据路线。
    不适用条件：不写入、发布、执行或依据旧库标记恢复知识。
    """
    signals = interpret(query)
    if signals.quiet:
        return "quiet", {}, {}
    reason, links = _relations(view, matter, allowed, denied, signals)
    if reason:
        return reason, {}, {}
    cue = CueQuery(query) if lookup else None

    def matches(k):
        """功能名：按原件核对复合问句。适用条件：明确查证。子功能：绑定同版编目。不适用条件：不扩大原件集合。"""
        note = view.live[k]
        labels = (
            (note.title, *note.tags) if note.part in ("library", "contacts") else ()
        )
        return cue.score(note.body, filings.get(k), labels=labels) > 0

    condition = matches if cue and cue.compound else None
    topic, detail = TopicIndex(
        view, matter, (), _LEXICON, within=allowed, filings=filings
    ).choose(_LEXICON, signals, 128, condition=condition)
    if detail is None and topic != "no_match":
        return topic, {}, {}
    reason, dialogue = (
        _dialog(view, ids, recent, query, lookup, condition) if ids else (None, ())
    )
    if reason:
        return reason, {}, {}
    via = {}
    for label, keys in (
        ("relation", links),
        ("topic", (topic,) if detail else ()),
        ("lookup" if lookup else "association", dialogue),
    ):
        for k in keys:
            via.setdefault(k, set()).add(label)
    checks = {}
    if any(view.live[k].paths for k in via):
        entries = {e.id: e for e in knowledge.page(view, matter)}
        for k in tuple(via):
            n = view.live[k]
            if not n.paths:
                continue
            entry = entries.get(k)
            if (
                not entry
                or entry.category != "entry"
                or entry.status != "grounded"
                or not n.references <= allowed
                or any(not view.live[r].root for r in n.references)
            ):
                return "incomplete", {}, {}
            checks[k] = n.paths
            for r in sorted(n.references):
                via.setdefault(r, set()).add("evidence")
    if sum(len(view.live[k].body) for k in via) > 3200:
        return "budget", {}, {}
    return ("review" if checks else "candidates" if via else "empty"), via, checks
