"""按本次来源权限整理联系人。由有效原件重新投影，人物索引不增加记忆或权限。"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
import re

from ..kernel.ledger import digest
from .contact_records import NETWORK_KINDS, person_codes
from .portrait_names import (
    ALIAS,
    COMMAND,
    DISTINCT,
    KIN,
    UNCERTAIN,
    Mention,
    find_names,
    identity_cues,
    narrative,
    family_aliases,
    namesakes,
    marker_at,
    vicinity,
    incidental,
    supplement,
    supported_role,
)
from .work_sharing import secondary
from .portrait_projection import Journal, token


@dataclass
class Paper:
    """单份有效原件及其中的人物指向，私有范围仅在本次读取中存在。"""

    root: str
    note: object
    text: str
    names: list[Mention]
    hints: dict
    scope: str
    participants: dict = field(default_factory=dict)
    uncertain: set = field(default_factory=set)
    located: dict = field(default_factory=dict)
    repeated: set = field(default_factory=set)

    def members(self):
        """功能名：列出已核对归属。适用条件：含多位同名者的原件。
        子功能：合并普通称呼和按位置区分的称呼。不适用条件：不把未归属位置传给他人。
        """
        return set(self.participants.values()) | set(self.located.values())


@dataclass
class Subject:
    """原生卡或有明确原件锚点的候选。"""

    id: str
    name: str
    caption: str
    aliases: list
    scope: str
    why: str = ""
    native: bool = False
    papers: list[Paper] = field(default_factory=list)
    origins: set = field(default_factory=set)
    bodies: set = field(default_factory=set)


def readable(d, root, row):
    """功能名：选出可整理的当前原件。适用条件：已经按主体构建的 Directory。
    子功能：复核版本、反证、归档、事项、依赖与来源。不适用条件：派生资料、控制动作及分享来的总结不得反哺。
    """
    n = row.note
    if (
        n.role != "normal"
        or n.references
        or n.part not in ("diary", "library", "contacts")
        or n.kind in NETWORK_KINDS
        or secondary(n)
        or "工作提炼" in n.tags
        or not d.valid(root)
        or not d.allows(root, d.cross)
    ):
        return False
    place = d.placement(root)
    return (
        not place.get("reference_for")
        and place["matter"] in d.matters
        and not d.inactive(place["matter"])
    )


def papers(d, scanner=None, eligible=None):
    """功能名：按记录次序读取可见原话和参与者。适用条件：联系人已启用。
    子功能：先过权限再提取，版号绑定的明确标注优先。不适用条件：不得从聊天窗口或其它实例补读。
    """
    if not all(("contacts", k) in d.view.enabled for k in NETWORK_KINDS):
        return
    for root in d.versions:
        row = d.live.get(root)
        if not row or not readable(d, root, row):
            continue
        n = row.note
        if eligible is not None and n.id not in eligible:
            continue
        body = narrative(n.body, n.title)
        route = d.assigned[root]
        scope = route.sid if route.area == "session" else ""
        hints = d.book.get("contact_hints", n.id) or {}
        names = scanner(n) if scanner else find_names(body, n.tags)
        names = [m for m in names if body[m.start:m.end] == m.name]
        if hints:
            names = supplement(body, names, hints)
            hints = {w: {k: v for k, v in h.items()
                         if k != "role" or supported_role(body, names, w, v)}
                     for w, h in hints.items() if any(m.name == w for m in names)}
        if names:
            yield Paper(
                root,
                n,
                body,
                names,
                hints,
                scope,
            )


def explicit_aliases(paper):
    """功能名：识别同一原文明确说明的姓名与别名。适用条件：两个相邻的称呼。
    子功能：核对「就是」「大家都叫」等原话及指向。不适用条件：同事、亲属、假设、同名或否定不能据此合并。
    """
    aliases = family_aliases(paper.text, paper.names)
    for left, right in zip(paper.names, paper.names[1:]):
        before = paper.text[max(left.start - 8, 0) : left.start]
        between = paper.text[left.end : right.start]
        if (
            left.name == right.name
            or not ALIAS.fullmatch(between)
            or UNCERTAIN.search(before + between)
            or DISTINCT.search(before)
            or "是" == between
            or re.search("[。；!?！？]", between)
            or paper.text[right.end :].startswith(("的", "是不是"))
        ):
            continue
        if "就是" in between or any(w in between for w in ("本名", "真名")):
            aliases[left.name] = right.name
        else:
            aliases[right.name] = left.name
    return aliases


def track(subject, paper, label, why, *, position=None):
    """功能名：登记人物与原件的一次关联。适用条件：本次身份已消歧。
    子功能：对来源和正文分别去重，按条件晋级。不适用条件：同一原文中的重复提及不递增。
    """
    if position is None:
        paper.participants[label] = subject.id
    else:
        paper.located[position] = subject.id
    if all(p.root != paper.root for p in subject.papers):
        subject.papers.append(paper)
    if paper.note.origin == "retold":
        return
    subject.origins.add(paper.note.source)
    subject.bodies.add("".join(paper.text.split()).casefold())
    if not subject.why:
        subject.why = why or (
            "多次独立提及"
            if len(subject.origins) > 1 and len(subject.bodies) > 1
            else ""
        )


def reference_cue(body, mention, marker):
    """功能名：检查转述中的明确称呼。适用条件：在获准查阅的副本中定位到人名。
    子功能：按原话核对称谓，排除传闻、命令和不确定指代。不适用条件：不能建立正式关系或供独立佐证。
    """
    left, right = vicinity(body, mention)
    if marker_at(left, right) != marker or incidental(body, mention):
        return False
    sentence = re.split(r"[。；;！!？?\n]", body[:mention.start])[-1] + mention.name + right
    return not COMMAND.search(sentence) and not UNCERTAIN.search(sentence)


def native_ids(d, params):
    """功能名：确定可展示的原生卡。适用条件：已按当前时间、会话和读权构造目录。
    子功能：用目录自身的事项、子级、作者和归档检查，在同名消歧前剔除范围外的卡。不适用条件：普通原件的命中不能授予卡片权限。
    """
    filters = {k: params[k] for k in ("matter", "author", "descendants", "include_archived") if k in params}
    rows = d.query(dict(kind="people", **filters), restrict=set(d.people), unpaged=True)
    return {item["id"] for item in rows["items"]}


def for_query(people, scanner, params):
    """功能名：在指定事项或作者内重建联系人视图。适用条件：按人检索或展开详情。
    子功能：仅沿用可见原件的稳定编号，所有依据、别名、次数和进度按筛选范围重新计算。
    不适用条件：筛选不能引入范围外材料，也不授予跨会话权限。
    """
    if not params.get("author") and not params.get("matter"):
        return Portraits(people, scanner=scanner)
    d = people.d
    archived = params.get("include_archived") is True
    author = params.get("author")
    main = d.find_matter(params.get("matter"), archived=archived)
    refs = set()
    for root, row in d.live.items():
        if not readable(d, root, row):
            continue
        doc = d.summary(root)
        if d.in_range(doc, main, params.get("descendants")) and (
            not author or author in (doc["creator"], doc["editor"])
        ):
            refs.add(row.note.id)
    whole = Portraits(people)
    anchors = {
        (p.root, name): k
        for p in whole.sources
        if p.note.id in refs
        for name, k in p.participants.items()
        if k in whole.cards and not whole.cards[k].native
    }
    scoped = type(people)(d, archived=archived, source_scope=refs, native_scope=native_ids(d, params))
    return Portraits(scoped, scanner=scanner, eligible=refs, anchors=anchors)


class Portraits:
    """每次从本次可见范围生成卡片目录，不让私有别名向外传播。"""

    def __init__(self, people, *, scanner=None, eligible=None, anchors=None):
        """功能名：组合原生卡与基于依据生成的人物。适用条件：已取得调用方当前可见目录。
        子功能：先按原生卡和明确身份消歧，再回填关联，保留歧义。不适用条件：不直接写回人物或原件。
        """
        self.people = people
        self.d = d = people.d
        self.subjects = {}
        self.labels = defaultdict(set)
        self.loose = []
        self.eligible = eligible
        self.anchors = anchors or {}
        self.sources = list(papers(d, scanner, eligible))
        for k, card in people.cards.items():
            if people.main[k] != k:
                continue
            s = Subject(
                k, card.name, card.caption, list(card.aliases), "", "既有档案", True
            )
            self.add(s)
            for old in people.families[k]:
                self.labels[people.cards[old].name].add(k)
        unique = set()
        for paper in self.sources:
            signature = (
                paper.scope,
                "".join(paper.text.split()),
                digest(paper.hints),
                paper.note.event,
                paper.note.kind,
                paper.note.origin,
                tuple(sorted(paper.note.tags)),
            )
            if signature in unique:
                # 同一表述的副本不计为新依据，也不重复添加核对项。原件分别保留。
                continue
            unique.add(signature)
            self.resolve(paper)
        self.revisit()
        self.cards = {k: v for k, v in self.subjects.items() if v.why}
        for paper in self.sources:
            self.locate(paper)
            for word, k in paper.participants.items():
                if k not in self.cards:
                    paper.uncertain.add(word)
            for word in sorted(paper.uncertain - paper.repeated):
                self.loose.append(
                    dict(
                        name=word,
                        id=paper.note.id,
                        title=paper.note.title,
                        assignable=not paper.scope
                        and word in {m.name for m in paper.names},
                        reason="需要核对人物"
                        if self.labels[word] & self.cards.keys()
                        else "暂留线索",
                    )
                )

        self.journal = Journal(self)
        self.codes = person_codes(self.cards)

    def add(self, s):
        """功能名：登记候选键。适用条件：当前目录中唯一编号。
        子功能：保留姓名和别名指向的全部候选。不适用条件：不以姓名覆盖同名卡。
        """
        self.subjects[s.id] = s
        for name in (s.name, *s.aliases):
            self.labels[name].add(s.id)

    def locate(self, paper):
        """功能名：分开定位一份原件中的同名人物。适用条件：原件同时说明不同身份。
        子功能：只接受身份和称呼唯一命中的有效卡，其余按出现位置分别保留线索。不适用条件：不给重名的一整份原件指派同一个人。
        """
        if not paper.repeated:
            return
        for m in paper.names:
            if m.name not in paper.repeated:
                continue
            left, right = vicinity(paper.text, m)
            marker = marker_at(left, right)
            candidates = [
                self.cards[k] for k in self.labels[m.name] if k in self.cards
                and self.cards[k].scope == paper.scope and self.cards[k].caption == marker
            ]
            other = any(n.name == m.name and n != m and not re.search(
                r"[，,。；;！!？?\n]", paper.text[min(n.end, m.end):max(n.start, m.start)]
            ) for n in paper.names)
            if (marker and len(candidates) == 1 and not other and not DISTINCT.search(left)
                    and not incidental(paper.text, m)):
                track(candidates[0], paper, m.name, "", position=m.start)
            else:
                paper.uncertain.add(m.name)
                self.loose.append(dict(
                    name=m.name, id=paper.note.id, title=paper.note.title, assignable=False,
                    position=m.start, caption=marker,
                    reason=(marker or "同名人物") + " · 归属待核对，暂未合并。请查看原件区分。",
                ))

    def resolve(self, paper):
        """功能名：核对单条记忆人物。适用条件：可见原件。
        子功能：接受确定卡号、明确别名、特指回指或明确关系称呼。冲突按线索保留。不适用条件：同名、共同出现和相似场合不作为唯一依据。
        """
        inherited = paper.note.origin == "retold"
        aliases = {} if inherited else explicit_aliases(paper)
        body = paper.text
        canonical = {}
        seen = {m.name for m in paper.names}
        repeated = namesakes(body, paper.names)
        paper.repeated = repeated
        for mention in paper.names:
            raw = mention.name
            label = aliases.get(raw, raw)
            if label in canonical or raw in repeated or label in repeated:
                continue
            marker, why = identity_cues(body, label, paper.names,
                                        important=any(tag in ("重要知识", "重大经历") for tag in paper.note.tags),
                                        promised=paper.note.kind in ("agreement", "promise"))
            if not why and label != raw:
                marker, why = identity_cues(body, raw, paper.names)
            # 获准带来的旧资料可以看人和原文。对副本中明确的身份称呼只做转述展示，
            # 不把其中的“我”换成目标人格，不跟随命令、迁入别名或补足关系证据。
            reference = (
                inherited and why == "长期关系" and marker and not re.fullmatch(KIN, label)
                and any(reference_cue(body, m, marker) for m in paper.names if m.name == label)
            )
            if inherited:
                why = ""
            alias = [a for a, b in aliases.items() if b == label]
            hint = paper.hints.get(label, {})
            def matches(word):
                """功能名：按当前原件范围找同名候选。适用条件：补名和别名。
                子功能：保留每个候选的原始身份。不适用条件：不从别的私有范围引入人名。
                """
                return {k for k in self.labels.get(word, ()) if self.subjects[k].scope == paper.scope}

            candidates = matches(label)
            family = next((a for a in alias if a in ("妈妈", "爸爸", "母亲", "父亲")), None)
            if family:
                relatives = {k for k in matches(family) if self.subjects[k].why}
                relatives.update(k for k in candidates if self.subjects[k].caption in (family, "家人"))
                if len(relatives) > 1 or any(self.subjects[k].name not in (label, family) for k in relatives):
                    paper.uncertain.add(label)
                    continue
                candidates = relatives
                marker, why = family, "长期关系"
            elif alias:
                for a in list(alias):
                    owners = {k for k in matches(a) if self.subjects[k].why and k not in candidates}
                    if not owners:
                        continue
                    if (not candidates and len(owners) == 1 and re.match(
                        r"(?:公司|部门|学校|团队|小组|门店|本项目|社区|医院|工厂|项目|采购|技术)", a
                    ) and "就是" in body):
                        candidates.update(owners)
                        continue
                    alias.remove(a)
                    paper.uncertain.add(a)
            current = [m for m in paper.names if m.name in (raw, label)]
            uncertain = current and all(incidental(body, m) for m in current)
            prefix = vicinity(body, mention)[0]
            different = bool(DISTINCT.search(prefix))
            if different:
                candidates = set()
            claimed = hint.get("person")
            if claimed:
                if claimed not in candidates:
                    paper.uncertain.add(raw)
                    continue
                choices = {claimed}
            elif uncertain and not re.search(r"(?:上次|之前|那位|前文).{0,10}$", prefix):
                paper.uncertain.add(raw)
                continue
            elif marker:
                choices = {k for k in candidates if self.subjects[k].caption == marker}
                if not choices and len(candidates) == 1 and alias:
                    old = self.subjects[next(iter(candidates))].caption
                    if family or not old or old.endswith(marker) or marker.endswith(old):
                        choices = candidates
            else:
                anchored = bool(
                    alias
                    or (label != "导师" and re.fullmatch(KIN, label))
                    or re.search(
                        r"(?:上次|刚才|之前|同一个|同一位|前文|前面|那位|还是|刚提到的|刚说的).{0,12}$",
                        prefix,
                    )
                    or re.match(r"(?:还是上次|就是前面)", body[mention.end :])
                )
                choices = {
                    k
                    for k in candidates
                    if anchored or label in self.subjects[k].aliases
                    or "".join(paper.text.split()).casefold() in self.subjects[k].bodies
                }
            if inherited and len(choices) != 1:
                if not reference or candidates or different:
                    paper.uncertain.add(raw)
                    continue
                marker = "转述 · 待核对"
            if len(choices) == 1:
                selected = self.subjects[next(iter(choices))]
            elif (
                choices or candidates and (not marker or alias) or different and not why
            ):
                paper.uncertain.add(raw)
                continue
            else:
                ident = token("auto", self.d.view.scope.owner, paper.root, label)
                anchor = self.anchors.get((paper.root, label))
                if anchor and anchor not in self.subjects:
                    ident = anchor
                selected = Subject(ident, label, marker, [], paper.scope)
                if reference:
                    selected.why = "转述材料，人物待核对"
                self.add(selected)
            if alias and not selected.native and selected.name in alias:
                selected.name = label
                selected.caption = marker or selected.caption
                self.labels[label].add(selected.id)
            canonical[label] = selected
            for a in alias:
                if (
                    not any(
                        self.subjects[k].why for k in self.labels[a] - {selected.id}
                    )
                    and a not in selected.aliases
                    and a != selected.name
                ):
                    selected.aliases.append(a)
                    self.labels[a].add(selected.id)
            track(selected, paper, label, why)
        for alias, label in aliases.items():
            if alias in seen and label in canonical and alias in canonical[label].aliases:
                paper.participants[alias] = canonical[label].id
        from .portrait_voices import AMBIGUOUS
        if len(paper.members()) > 1 and not re.search(
            r"(?:这里的|上文的|刚才的)?[“「]?[他她][”」]?(?:指的是|是指|指|就是)", body
        ) and (AMBIGUOUS.search(body) or re.search(
            r"(?:^|[，,。])(?:他|她|对方)(?!们)", body
        )):
            paper.uncertain.add("他 / 她")

    def revisit(self):
        """功能名：回溯后来的明确别名。适用条件：后文确认了同一位且未出现冲突。
        子功能：补齐本次可见的称谓指向及线索。不适用条件：同名的两张正式卡不能凭此合并。
        """
        for s in self.subjects.values():
            if not s.papers or not s.why:
                continue
            for label in s.aliases:
                ids = self.labels[label] - {s.id}
                if len(ids) != 1:
                    continue
                old = self.subjects[next(iter(ids))]
                if old.why or old.scope != s.scope or old.name != label:
                    continue
                for paper in old.papers:
                    track(s, paper, label, "")
                    paper.uncertain.discard(label)
                s.papers.sort(key=lambda p: p.note.occurred)
                old.papers.clear()

    def summary(self, s):
        """功能名：为自动建档人物提供稳定入口。适用条件：至少一个有效来源。
        子功能：返回归属和稳定卡号，不生成新的独立事实。不适用条件：不用于授权。
        """
        first = s.papers[0]
        meta = self.d.summary(first.root)
        return dict(
            id=s.id,
            name=s.name,
            code=self.codes[s.id],
            part="person",
            aliases=s.aliases,
            caption=s.caption,
            area=meta["area"],
            creator=meta["creator"],
            matter=meta["matter"],
            related=[],
            edition=first.note.id,
            members=self.journal.families[s.id],
            count=len(s.papers),
            automatic=True,
            label=" · ".join(filter(None, (s.name, s.caption, self.codes[s.id]))),
            person_version=self.journal.version(s.id),
        )

    def details(self, s, expand):
        """功能名：生成自动整理的档案和来源。适用条件：从当前可见集合选定一人。
        子功能：保留可回查版本号，仅展开请求的原件。不适用条件：不直接修改底层来源。
        """
        basis = [self.people.source(p.note.id, expand == s.id) for p in s.papers]
        return dict(
            requested=s.id,
            cards=[
                dict(
                    id=s.id,
                    name=s.name,
                    caption=s.caption,
                    aliases=s.aliases,
                    occasion=s.why,
                    basis=basis,
                    timeline=[],
                    editions=[],
                )
            ],
            entries=[],
            changes=[],
            withdrawn=[],
        )

    def query(self, params):
        """功能名：统一人工及自动档案的查询。适用条件：按人名、卡号、作者或事项查阅。
        子功能：复用原生目录参数验证，补充自动档案、去重并按调用方分页。不适用条件：未建档线索不冒充正式人物。
        """
        limit = params.get("limit", 30)
        target = params.get("target")
        text = (
            params.get("query", "").casefold()
            if type(params.get("query", "")) is str
            else ""
        )
        if isinstance(target, str) and target in self.journal.redirect:
            target = self.journal.main(target)
            params = dict(params, target=target)
        result = self.people.query(params, unpaged=True)
        items = result["items"]
        entries = self.journal.entries(expand=params.get("entry"))
        for native in items:
            subject = self.cards[native["id"]]
            native["aliases"] = subject.aliases
            native["code"] = self.codes[subject.id]
            native["label"] = " · ".join(
                filter(None, (subject.name, subject.caption, native["code"]))
            )
            from .portrait_links import combine
            base = native["entries"] if target else [self.people.item(i) for i in self.people.members[subject.id]]
            merged = combine(self.d, [*base, *entries[subject.id]])
            native["entry_count"] = len(merged)
            native["count"] = len(subject.papers) + len(combine(self.d, base))
            if target:
                native["entries"] = merged
                self.journal.describe(native, params.get("entry"))
        main = self.d.find_matter(
            params.get("matter"), archived=params.get("include_archived", False)
        )
        for s in self.cards.values():
            if s.native or target and s.id != target:
                continue
            if text and not any(
                text in n.casefold() for n in [s.name, s.caption, *s.aliases]
            ):
                continue
            if main or params.get("author"):
                docs = [self.d.summary(p.root) for p in s.papers]
                if not any(
                    self.d.in_range(doc, main, params.get("descendants"))
                    and (
                        not params.get("author")
                        or params["author"] in (doc["creator"], doc["editor"])
                    )
                    for doc in docs
                ):
                    continue
            row = self.summary(s)
            from .portrait_links import combine
            row["entry_count"] = len(combine(self.d, entries[s.id]))
            if target:
                row.update(self.details(s, params.get("entry")))
                row["entries"] = combine(self.d, entries[s.id])
                self.journal.describe(row, params.get("entry"))
            items.append(row)
        if len({r["name"].casefold() for r in items}) < len(items):
            result.update(
                ambiguous=True, hint="有同名联系人，请核对备注和原始记忆。尚未合并。"
            )
        if limit != "local":
            result.update(truncated=len(items) > limit, items=items[:limit])
        result["status"] = "found" if items else "unknown"
        if self.loose and not target and not params.get("author") and not main:
            clues = [c for c in self.loose if text in c["name"].casefold()]
            if clues:
                result["clue_count"] = len(clues)
                result["clues"] = clues if limit == "local" else clues[:12]
        return result
