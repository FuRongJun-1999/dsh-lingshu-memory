"""从限定范围的有效材料选择联系人线索。显式检索与本轮联想分开。"""

from __future__ import annotations
import re
from .portraits import Portraits, native_ids
from .portrait_names import positions
from .work_people import People

GIFT = re.compile(r"礼物|礼品|送礼|送什么|送点什么|生日|贺礼|伴手礼")
WORK = re.compile(
    r"工作|项目|分工|开发|职责|负责|评审|交付|协作|开会|任务|洽谈|同事|合作|推进|谈方案"
)
DAILY = re.compile(
    r"吃饭|聚餐|到访|聊天|约会|见面|拜访|做客|喝茶|点菜|周末|请客|相处|联系"
)
TRAIL = re.compile(
    r"谁.{0,9}(参加|参与|出席|在场|一起|负责)|哪些人|都有谁|参与者|和谁一起|谁在场"
)
LINK = re.compile(r"关系|认不认识|什么人|什么朋友|怎么认识|师生|家人|校友|同学")
ASK = re.compile(
    r"是谁|什么人|人物|联系人|经历|记得|回忆|喜欢|爱好|偏好|依据|证据|自述|认知|提醒|答应|承诺|说好|约定|教训|错误|注意什么|待办|进度|近况|原话|哪位|介绍一下|了解一下"
)
EXPERIENCE = re.compile(
    r"错误|上次.{0,8}错|教训|失误|疏忽|弄错|踩坑|返工|未解决|别忘了|尚未|还没|未完成|避开|待定|待办|风险|仍需"
)
HOBBY = re.compile(
    r"喜欢|不爱|爱好|偏爱|最爱|讨厌|迷上|礼物|兴趣|过敏|忌口|爱吃|不喝|不吃|热爱"
)
AVOID = re.compile(
    r"喜欢|过敏|忌口|不吃|爱吃|喜欢喝|不喝|讨厌|不方便|习惯|沟通|称呼|口味|注意事项|请勿|不爱|不想"
)
PRIORITY = re.compile(r"答应|约定|承诺|说好|记得|提醒|计划|延期|推迟|答复|复查|不能忘")
PRIVATE = re.compile(
    r"住址|详细地址|家庭地址|身份证|手机号码|银行|工资|病历|家庭矛盾|诊断|药物|疾病|收入|薪水|工资卡|密码|电话是"
)


def scene(cue):
    """功能名：判断人物提问的场合。适用条件：明确提问或相关话题。子功能：依次识别经历、礼物、日常、关系和工作。不适用条件：不改变工作身份或查阅范围。"""
    if type(cue) is not str:
        return ""
    for mode, pattern in (
        ("event", TRAIL),
        ("gift", GIFT),
        ("daily", DAILY),
        ("relation", LINK),
        ("work", WORK),
        ("person", ASK),
    ):
        if pattern.search(cue):
            return mode
    return ""


def subjects(index, cue, visible):
    """功能名：定位确切人物。适用条件：当前可见称呼和有限范围。子功能：同名只按可核实的备注缩小。不适用条件：不据姓名推定同一人。"""
    by_name = {}
    for i, s in index.cards.items():
        if not s.native and not any(p.note.id in visible for p in s.papers):
            continue
        for word in (s.name, *s.aliases):
            if word in cue and len(word) > 1:
                by_name.setdefault(word, set()).add(i)
    chosen = {}
    for mention in positions(cue, by_name):
        word = mention.name
        ids = by_name[word]
        if len(ids) > 1:
            specific = {
                i
                for i in ids
                if index.cards[i].caption and index.cards[i].caption in cue
            }
            if len(specific) == 1:
                ids = specific
            else:
                return [], [
                    dict(id=i, name=index.cards[i].name, caption=index.cards[i].caption)
                    for i in sorted(ids)[:8]
                ]
        for key in ids:
            chosen.setdefault(key, mention.start)
    return list(chosen), []


def excerpt(row, mode, query):
    """功能名：选择同一条中的适用片段。适用条件：当前对象的可见经历。子功能：限制送礼、工作、日常和关系的上下文。不适用条件：不拼成新的引语。"""
    statement = row["statement"]
    if row.get("historical") or row.get("ended"):
        return ""
    if mode == "relation":
        return statement if row["kind"] == "relation" else ""
    if row["kind"] == "relation":
        return statement if mode == "person" and re.search("是谁|什么人|哪位", query) else ""
    if mode == "event":
        return statement if row["kind"] == "experience" else ""
    if mode == "person":
        if re.search("承诺|答应|约定|说好|提醒|待办|进度", query):
            return (
                statement
                if row["commitment"]
                or PRIORITY.search(statement)
                or EXPERIENCE.search(statement)
                else ""
            )
        if re.search("喜欢|爱好|偏好", query):
            return statement if HOBBY.search(statement) else ""
        if re.search("教训|错误", query):
            return statement if EXPERIENCE.search(statement) else ""
        return statement
    for clause in re.split(r"[。；;，,！？\n]", statement):
        if not clause.strip():
            continue
        if mode == "gift" and HOBBY.search(clause.replace("礼物", "")):
            return clause
        if (
            mode == "work"
            and not HOBBY.search(clause)
            and (
                WORK.search(clause)
                or PRIORITY.search(clause)
                or EXPERIENCE.search(clause)
            )
        ):
            return clause
        if mode == "daily" and (
            AVOID.search(clause) or DAILY.search(clause) or PRIORITY.search(clause)
        ):
            return clause
    return ""


def context(d, visible, cue, mode, automatic, filters):
    """功能名：同范围按人和共同经历找原件。适用条件：查询投影已经限定许可、时间和事项。
    子功能：记录原件、观点性质、分工、矛盾和仍有效承诺。不适用条件：不自动跨查、推测社交关系或认证材料。
    """
    native = native_ids(d, filters)
    if not visible and (not native or automatic):
        return {}
    refs = set(visible)
    people = People(d, source_scope=refs, native_scope=native,
                    archived=filters.get("include_archived", False))
    index = Portraits(people, eligible=refs)
    if automatic:
        parts = [p.strip() for p in re.split(r"[，,。；;！？!?\n]|另外|顺便|同时", cue) if p.strip()]
        scenes = [(p, scene(p)) for p in parts if scene(p) and any(subjects(index, p, visible))]
        if len(scenes) > 1:
            rows, guarded = {}, set()
            for part, purpose in scenes[:8]:
                branch = _selection(d, visible, part, purpose, automatic, index)
                guarded.update(branch.get("guarded", set()))
                for rid, fragments in branch.get("rows", {}).items():
                    group = rows.setdefault(rid, [])
                    for fragment in fragments:
                        if fragment not in group:
                            group.append(fragment)
            labels = {m.name for paper in index.sources for m in paper.names if m.name in cue}
            labels.update(word for s in index.cards.values() for word in (s.name, *s.aliases) if word in cue)
            guarded.update(paper.note.id for paper in index.sources if any(m.name in labels for m in paper.names))
            unrelated = "，".join(p for p in parts if not any(word in p for word in labels))
            return dict(automatic=True, guarded=guarded, rows=rows, ordinary=unrelated, cue=cue)
    return _selection(d, visible, cue, mode, automatic, index)


def _selection(d, visible, cue, mode, automatic, index):
    """功能名：按单一场合筛选。适用条件：限定当前人员及资料范围。
    子功能：分开核查人名、原话和场合。不适用条件：不把一人的歧义传给另一人的独立约定。
    """
    members, choices = subjects(index, cue, visible)
    guarded = {
        paper.note.id for paper in index.sources
        if any(m.name in cue for m in paper.names) or paper.members().intersection(members)
    }
    result = dict(automatic=automatic, guarded=guarded, cue=cue)
    if not automatic:
        # 只保留同一范围内确实有完整称呼的普通命中，带有其他人的偏好也不能冒充本人的结论。
        result["references"] = {
            paper.note.id for paper in index.sources if paper.note.id in guarded
            and (paper.members().intersection(members)
                 or positions(cue, {m.name for m in paper.names}))
        }
    if automatic and (guarded or members or choices):
        labels = {m.name for p in index.sources for m in p.names if m.name in cue}
        labels.update(word for s in index.cards.values() for word in (s.name, *s.aliases) if word in cue)
        # 普通事项单独接受相关性检查，不能借送礼等词把另一个人的资料传进来。
        result["ordinary"] = "，".join(
            part for part in re.split(r"[，,。；;！？!?\n]|另外|顺便|同时", cue)
            if part and not any(word in part for word in labels)
        )
    if choices:
        return dict(result, choices=choices, rows={})
    if not members and mode != "event":
        return dict(result, matched=True) if guarded else {}
    notes = index.journal.entries()
    selected = {}
    seen = set()
    if mode == "event" and not members:
        members = list(index.cards)
    for ident in members:
        card = index.cards[ident]
        candidates = notes[ident] + [
            index.people.item(i) for i in index.people.members[ident]
        ]
        from .portrait_links import combine
        candidates = combine(d, candidates)
        closed = {
            r.get("series")
            for r in candidates
            if r.get("series") and r.get("state") in ("已完成", "已取消", "已反馈")
        }
        for item in candidates:
            if not all(s["id"] in visible for s in item["sources"]):
                continue
            if item.get("duty_state") and mode == "work":
                continue
            if automatic and (
                item.get("duty_state") or item["origin"] in ("third_party", "inference")
                or item.get("check")
                or item.get("state") == "待核对"
            ):
                continue
            if item["kind"] == "relation" and (not item["recognized"] or item["origin"] in (
                "inference",
                "third_party",
            )):
                continue
            if automatic and item.get("series") in closed and (item["commitment"] or item.get("task")):
                continue
            basis = item["sources"][0]
            rid = basis["id"]
            n = d.view.live[rid]
            if automatic and (
                d.assigned[rid].area == "session"
                or PRIVATE.search(n.body)
                or n.origin == "retold"
            ):
                continue
            if mode == "event" and not (
                any(
                    k and len(k) > 1 and k in cue
                    for k in (n.title, n.event, item.get("place"), item.get("when"))
                    if k != "待整理"
                )
                or any(index.cards[k].name in cue for k in members if k == ident)
            ):
                continue
            if (
                mode == "relation"
                and len(members) > 1
                and not set(members) <= {item.get("left"), item.get("right")}
            ):
                continue
            snippet = excerpt(item, mode, cue)
            if not snippet:
                continue
            if automatic and snippet not in n.body:
                continue
            if mode == "event" and item.get("joint") and item.get("joint_excerpt"):
                snippet = item["joint_excerpt"]
            # 同一原件中的两项不同事实不能借用对方的片段或合并角色。
            if (rid, ident) in seen:
                continue
            seen.add((rid, ident))
            snippet = snippet[:240]
            key = (rid, snippet, item.get("event_id") or item["id"], item["origin_label"])
            facts = selected.setdefault(key, dict(scene=mode, people=[], excerpt=snippet,
                                                   kind=item["kind"], origin=item["origin_label"]))
            if item.get("reported_by"):
                facts["reported_by"] = item["reported_by"]
            person = dict(id=ident, name=card.name)
            if mode in ("event", "work") and item.get("role"):
                person["role"] = item["role"]
            if len(facts["people"]) < 8:
                facts["people"].append(person)
            if item.get("check") or item.get("conflicts") or item.get("duty_state"):
                facts["verify"] = "先核对时间、人物、场合与原件。"
            if mode == "relation" and item["kind"] == "relation":
                facts["relation"] = dict(
                    left=item["left_label"], right=item["right_label"],
                    label=item["label"], symmetric=item["symmetric"],
                )
            if item["commitment"] and item.get("state") not in ("已完成", "已取消", "已反馈"):
                facts["reminder"] = "先核对约定和最新进展。"
            elif EXPERIENCE.search(snippet):
                facts["reminder"] = "有相关未决事项或以往教训，请核对原件。"
    by_person = {}
    for fact in selected.values():
        for person in fact["people"]:
            by_person.setdefault(person["id"], []).append(fact)
    for records in by_person.values():
        if len(records) < 2:
            continue
        for field in ("喜欢", "喝", "吃"):
            yes = [
                r["excerpt"].split(field)[-1]
                for r in records
                if field in r["excerpt"] and "不" + field not in r["excerpt"]
            ]
            if any(
                "不" + field + suffix in r["excerpt"]
                for r in records
                for suffix in yes
                if suffix
            ):
                for record in records:
                    record["verify"]="对同一偏好有相反说法，请先对照人物、时间和场合。"
                break
    rows = {}
    for (rid, _, _, _), facts in selected.items():
        if not (automatic and facts.get("verify")):
            rows.setdefault(rid, []).append(facts)
    return dict(result, rows=rows, matched=True)
