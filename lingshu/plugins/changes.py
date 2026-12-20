"""Conservative Chinese cues for *review*. Only a separate owner action can write."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from ..kernel import Change, Horizon, Note
from ..kernel.ledger import digest
from ..kernel.model import check, key, text
from .matching import clean, tokens

# Abstain on questions, hypotheticals, negations and reports of someone else's words.
# A missed suggestion can still be entered through the ordinary manual editor.
_TENTATIVE = re.compile(
    r"""[?？“”‘’「」『』"']|吗|是否|是不是|要不要|怎么办|怎么|怎样|几点|哪天|能否|为什么|好不好|可不可以|"""
    r"如果|假如|假设|假若|倘若|(?:^|[,，])(?:万一|若(?!干))|要是|比如|举例|以为|一旦|打算|考虑|听说|据说|转述|引用|"
    r"可能|也许|或许|似乎|尚未|暂缓|提议|建议(?=先|改|撤|取|推|延)|准备|希望|好像|不确定|还没|"
    r"差(?:一)?点|险些|想要|(?:想|试图|计划|拟)(?:要|去|先)?(?:撤|取消|改|延|换|问|了解)|想试|想不想|要不|不排除|未必|说不定|"
    r"谁说|开玩笑|(?:他|她|对方|朋友|有人|同事|老[\u4e00-\u9fff]|小[\u4e00-\u9fff])说|"
    r"(?:吧|呢)[。!！\s]*$"
)
# Mentioning an operation, its failed attempt or a search for counterexamples
# does not assert the operation or supply the missing evidence.
_MENTION = re.compile(
    r"回想|回忆|记得那次|(?:那天|当时|上次|那回|那时)[^,，。]{0,8}(?:定下|决定|早就)|"
    r"(?:还没|没|不)(?:弄明白|清楚|知道|确定)[^,，。]{0,8}(?:哪|谁)|"
    r"演示|复习|(?:出现|程序|系统|软件|运行|安装|接口|代码|编译|启动|构建)报错|"
    r"(?:总是|每次|从来都?是|一向|平时|经常)[^,，。]{0,8}提前|"
    r"(?:省得|免得|避免|以防|怕|担心|恐怕|防止)(?:我|又|自己|再|会|一时){0,3}(?:记|写|抄|算|说|填|弄)错|"
    r"改到(?:后来|最后|后面|后头|一半|现在|这会|这个时候|这份上|这里|这儿|第[^,，。]{1,4}版|[一二三四五六七八九十0-9]+页)|"
    r"反证法|(?:按钮|操作说明|两个字|这几个字|这句话|名称解释)|"
    r"(?:撤回|撤销|改期|取消|更正)(?:操作|未成|失败|没成功|不成功|的原因)|"
    r"(?:待|等待|没有得到|尚未|还未)(?:查找|核实|确定|确认|批准)|"
    r"(?:纠正|更正)(?:一下|下)?[。!\s]*$|"
    r"(?:列举|请列出|讲解|介绍)[^，。；]{0,12}(?:方法|方式|步骤|流程)|"
    r"(?:申请|请求|提案|更正)[^，。；]{0,6}(?:被拒|遭拒|驳回|未通过|未获批|不批准)|"
    r"(?:上次|上回|上一次|当时|之前)[^，。；]{0,14}的原因|"
    r"(?:找出|寻找|找一找|请找|搜集|征集|查找|求)(?!了|到)[^，。；]{0,16}(?:反例|反证)|"
    r"(?:反例|反证)(?:找出|在哪|何在|是什么)"
)
_NEGATED = re.compile(
    r"(?:不|未|没|别|勿|无|禁止|取消|拒绝|否认|无需|并非|不能|不用|不要|没有|从未|并未|并没)"
    r"[^，。；,;!\n]{0,9}(?:改|延|提前|推迟|纠正|更正|(?:弄|写|抄|记|说|填|标|算|搞|录)(?:错|混|串|反|岔)|撤|取消|作废|收回|反证|反例|相反|矛盾|推翻)"
)
# For a new form of address or topic boundary, require a matching old
# convention, not just a nearby event, a profile, or an obligation. A change
# to the wording of a preference never edits a search signal or grants rights.
_NAMING = re.compile(
    r"(?:以后|往后|今后|从现在起)[^。；]{0,45}?"
    r"(?:(?:叫|喊|称呼)[我你](?!来|去|做|把|拿|回|起|帮|一下|提醒|开门|赶紧)|别(?:再)?叫(?![我你]))"
    r"(?=\w)"
)
_TOPIC = re.compile(
    r"(?:以后|往后|今后|从现在起)[^。；]{0,16}?(?:不要|不再|别)(?:再)?(?:主动)?"
    r"(?:提(?!醒|前|供|取|交|问|高|出|示)|聊|谈)(?=\w)"
)
_UNDERTAKING = re.compile(
    r"(?:答应|约好|承诺|说好)(?P<task>[^。；]{1,34}?)(?:的|这[个件]|那[个件])?(?:事|约定|承诺)[,，\s]*取消(?:哈|啦|了)?[。!\s]*$"
)
_NAME_NOTE = re.compile(r"称呼|称谓|昵称|外号|代称|[叫喊][我你]|称作")
_TOPIC_NOTE = re.compile(r"话题|提起|提及|谈论|聊天|聊到|主动提|别聊")
# A direct request not to keep this message applies across its sentences.
# Keep the bare verbs narrow: "别记错了" does not ask us to suppress a change.
_OPT_OUT = re.compile(
    r"(?:不要|不用|不必|无需|(?<![分区])别|请勿|禁止|不许)(?:再)?\s*"
    r"(?:(?:把|将)(?:这|那|刚才|上面|以上|它)[^。!?！？,，；;\n]{0,12}?)?"
    r"(?:记住|记录|保存|记下|记入|记到|记笔记|存入|存档|留档|"
    r"(?:写|存|放|记|留)(?:进|入|到|在)(?:我的|你的)?(?:长期|个人)?(?:记忆|日记|笔记|档案|备忘录|资料库)|"
    r"(?:记|存)(?=(?:这|那|刚才|以上)|[啊呀了吧啦]?(?:$|[\s。，,;；!！?？])))"
)
# A qualifier can occur either before or after a declaration. Only explicit
# references to the message (or a stand-alone disclaimer) span sentences.
# An unrelated "车票还没确认" has no bearing on a confirmed change to meeting time.
_REFERENCE = (
    r"(?:[这那](?:一|几)?(?:条|件|段|则|个|句|次)?"
    r"(?:消息|信息|通知|说法|变更|安排|话|事|内容)|"
    r"(?:上|前)一?[句条]|(?:刚才|上面)(?:那句|这句|那条|说的|的话)|以上)"
)
_UNVERIFIED = (
    r"(?:(?:还没(?:有)?|尚未|暂未|没有|未|待)(?:得到|能)?(?:核实|确认|证实|确定|核对)|"
    r"(?:还)?不确定|(?:先|暂时)?别(?:相信|信|当真))"
)
_DISCLAIMER = re.compile(
    rf"{_REFERENCE}(?:我|目前|暂时)?{_UNVERIFIED}|{_UNVERIFIED}{_REFERENCE}|"
    r"(?:刚才那句|上(?:一)?句|我刚才说的)(?:话)?(?:不算|当我没说)|"
    r"(?:^|[,，:：])(?:以上|这(?:个|些|条消息|句话)?|刚才那句)?"
    r"(?:都|也)?(?:只是|仅是|仅为|纯属|是)(?:个|一种|我的|本人的)?"
    r"(?:假设|假想|猜测|猜想|推测|传言|传闻|示例|例子|举例|演示|玩笑)"
)


def _contact_rules(s):
    return [
        match for cue in (_NAMING, _TOPIC, _UNDERTAKING) if (match := cue.search(s))
    ]


def _contact_target(n, match):
    if n.part != "contacts":
        return False
    original = clean(n.title + " " + n.body)
    if match.re is _UNDERTAKING:
        # A casual cancellation must name something in the earlier promise.
        # Generic words like “答应” and “这件事” aren't evidence of which one.
        if n.kind != "promise":
            return False
        task = re.sub(
            r"^(?:帮忙|给[我你]|帮[我你]|一起|去|要|会|今天|明天)+", "", match["task"]
        )
        return any(
            len(term) == 2 and term.isalnum() and term in original
            for term in tokens(task)
        )
    if n.kind not in ("preference", "agreement") or n.role == "duty":
        return False
    scope = _NAME_NOTE if match.re is _NAMING else _TOPIC_NOTE
    return bool(scope.search(original))


_CUES = (
    (
        "withdraw",
        re.compile(
            r"撤回|撤销|撤掉|作废|收回(?:前|原|这|那|上|刚|之|先|此)|(?:上|前|这)一?条不(?:算数|作数)"
        ),
    ),
    (
        "cancel",
        re.compile(
            r"取消(?:了|原|这|那|上|刚|之|先|安排|预约|约定|活动|会议)|"
            r"(?:行程|会议|活动|安排|约定|预约|报名|计划|演出|课程|聚会|这[个项次]|那[个项次])(?:已|正式)?取消"
        ),
    ),
    (
        "challenge",
        re.compile(
            r"反证|反例|相矛盾|(?:和|与)[^，。；]{1,24}(?:不符|相反|矛盾|不一致)|"
            r"无法复现|复测未通过|不支持原结论|推翻原结论|不相容的证据|(?:证据|结果)反驳"
        ),
    ),
    (
        "correct",
        re.compile(
            r"(?:你|您)(?:之前|刚才|上次)?猜[^,，。]{1,15}[,，]还真不是|猜错了|(?:之前|刚才|原来|先前|其实)(?:我)?(?:搞|弄|记)混了|"
            r"(?:说|记|弄)(?:混|串)了|更正|纠正|勘误|(?:写|记|抄|弄|说|填|录|搞|标|算)(?:错|反)了?|报错了(?:人|数|时|地|金)|"
            r"(?:记|说|写|填)岔了|(?:姓名|名字|生日|地址|号码|登记)[^，,。]{0,8}改过来|"
            r"改过来了?[,，](?:姓名|名字|生日|地址|号码|登记)|"
            r"有误|口误|笔误|(?:金额|人数|时间|日期|地点|原文|数字)不对|"
            r"(?:记|写|填)成了[^。；]{1,32}(?:其实|实际|应该)是|不是[^，。；]{1,30}[，, ]*而是"
        ),
    ),
    (
        "reschedule",
        re.compile(
            r"改期|延期|延后|延至|延到|推迟|推后|往后挪(?=到|至|[半一二三四五六七八九十两0-9]+(?:个?[时月周]|天|日|小时|分钟))|提前(?:到|至|了|[半零一二三四五六七八九十两0-9])|顺延"
        ),
    ),
    (
        "update",
        re.compile(
            r"(?:以后|今后|往后)不(?:再)?(?:叫|称作|用)[^，,。]{1,24}[，,](?:直接|只|就|改为)(?:叫|称作|用)|"
            r"(?:改在|改到|改至|挪到|挪至|移至|调整到|改为|改成|改用|换用|换成|调整为|变更为|从现在起|今后改|以后改)|"
            r"从(?:今天|明天|本周|下周|本月|下月)起(?:我)?(?:就是|不再)|(?:会|课|活动)(?:临时|干脆)?挪[^,，。]{1,10}开了"
        ),
    ),
)
_TIME = re.compile(
    r"周[一二三四五六日天末1-7]|星期|礼拜|[今明后]天|[今明]晚|[今明]早|下[月周]|[上中下]午|晚上|凌晨|清晨|傍晚|"
    r"[0-9零一二三四五六七八九十两]+\s*(?:[点时年月日分]|号(?!厅|楼|室|馆|线|门|桌|站)|:[0-9])|[0-9]{1,4}[-/][0-9]+"
)
_EDITABLE = frozenset(
    (
        "claim",
        "method",
        "goal",
        "message",
        "event",
        "promise",
        "profile",
        "preference",
        "agreement",
    )
)


@dataclass(frozen=True)
class Suggestion:
    relation: str
    target: str
    cue: str
    excerpt: str
    reason: str
    affected: tuple[str, ...]
    unreadable: tuple[str, ...]
    fingerprint: str


@dataclass(frozen=True)
class Review:
    status: str
    candidates: tuple[Suggestion, ...] = ()
    omitted: int = 0


# Keep a change of plan separate from describing how long editing took.
_NIGHT = re.compile(r"^(?:凌晨|深夜|半夜|后半夜|前半夜|天亮|天黑|傍晚)")
_SCHEDULE = re.compile(
    r"时间|安排|改期|议程|出发|开[场会]|集合|航班|开车|发车|值班|会议|预约|演[出唱]|活动|班次|交稿|截止"
)
_EDITING = re.compile(
    r"(?:修改|一直改|稿[件子]?[^,，。]{0,9}改|作业[^,，。]{0,9}改|改了[^,，。]{0,4}页)"
)
# A historical hedge or a denied cancellation can coexist with an explicit new fact.
# Never strip a question, a conditional or a request from the statement.
_PAST_HEDGE = re.compile(
    r"^(?:想起)?(?:上回|之前|前两天|上次|刚才)[^,，。?？]{0,24}(?:好像|似乎)[^,，。?？]{1,16}[,，]"
)
_NO_CANCEL = re.compile(
    r"(?:^|[,，])(?:活动|演出|会议|预约|约定|安排|报名)?(?:并没|没有|没|并未|未)取消[啊呀的了]*[。!！]?(?=[,，]|$)"
)


# The replacement field outranks incidental tokens (an address ending in
# “号”, a cafe named after a weekday, or a person's name containing “周一”).
_NON_TIME = re.compile(
    r"(?:地点|地址|门牌|场地|会场|房间|入口|号码|电话|费用|金额|票价|单价|姓名|"
    r"收件人|联系人|负责人|称呼|昵称)(?:已|临时|正式)?$"
)
_STREET = re.compile(
    r"(?:路|街|巷|弄|大道|胡同|小区)\s*[零〇一二三四五六七八九十百千两0-9]+\s*号"
)
_DURATION = r"[一二三四五六七八九十百两半0-9]+(?:个?(?:小时|刻钟|分钟|天|周|钟头)|个月)"
_EARLY = re.compile(rf"提前了?(?:{_DURATION})?(到(?:了)?|抵达|赶到|来|出门)")
_UNCHANGED = re.compile(r"(?:照常|如期|按原计划)[^。；]{0,24}取消")


def _replacement_time(before, after):
    if _NON_TIME.search(before.rstrip()):
        return False
    return bool(_TIME.search(_STREET.sub("", after[:20])))


def _arrival(s):
    """An early arrival is not itself a new schedule. Check what follows 到."""
    verb = _EARLY.search(s)
    if not verb:
        return False
    tail = re.split(r"[，。；,;!]", s[verb.end() :], maxsplit=1)[0]
    if not verb[1].startswith("到") or re.match(_DURATION, tail):
        return True
    return not _replacement_time("", tail)


def _clause(s):
    if re.search(r"(?:记|说|写|抄|填)(?:岔|错)了", s):
        s = _PAST_HEDGE.sub("", s)
    if re.search(r"延期|推迟|往后挪|挪到|延到|改到|改期", s):
        s = _NO_CANCEL.sub("", s)
    if _TENTATIVE.search(s) or _NEGATED.search(s) or _MENTION.search(s):
        return "uncertain", ""
    hits = {kind: m.group() for kind, pattern in _CUES if (m := pattern.search(s))}
    contact = _contact_rules(s)
    if len(contact) > 1:
        return "mixed", ""
    if contact:
        match = contact[0]
        relation = "cancel" if match.re is _UNDERTAKING else "update"
        hits[relation] = match.group()
    if not hits:
        return "no_cue", ""
    if "correct" in hits and "update" in hits:
        del hits["update"]
    if "update" in hits:
        cue = hits["update"]
        before, _, tail = s.partition(cue)
        after = re.split(r"[，。；,;!]", tail, maxsplit=1)[0]
        if (
            cue == "改到"
            and not _SCHEDULE.search(before)
            and (_NIGHT.match(after) or _EDITING.search(s))
        ):
            return "uncertain", ""
        if _replacement_time(before, after):
            if "reschedule" in hits and not re.search(
                r"申请(?:已经|已)?(?:获批|通过)", before
            ):
                return "mixed", ""
            del hits["update"]
            hits["reschedule"] = cue
        elif cue in ("挪到", "挪至") and not re.search(
            r"地点|会场|会议|活动|集合|地址|场地|房间", s
        ):
            return "no_cue", ""
    if len(hits) != 1:
        return "mixed", ""
    kind, cue = next(iter(hits.items()))
    if kind == "cancel" and _UNCHANGED.search(s):
        return "uncertain", ""
    if kind == "reschedule" and cue.startswith("提前") and _arrival(s):
        return "uncertain", ""
    return kind, cue


def _recognize(message):
    # Split statements before normalizing whitespace. An unrelated question
    # cannot cancel a definite correction in the previous sentence. Keep the
    # original excerpt for the operator; never put just that excerpt on file.
    if _OPT_OUT.search(message):
        return "opt_out", "", ""
    if re.search(r"开玩笑|只是举例|举个例|说着玩|仅作示例|假设如下|先别当真", message):
        return "uncertain", "", ""
    found = []
    uncertain = False
    quotes = {"“": "”", "‘": "’", "「": "」", "『": "』", '"': '"', "'": "'"}
    closing = None
    for part in re.findall(r"[^。！？!?；;\r\n]+[。！？!?；;]*", message):
        quoted = closing is not None
        for char in part:
            if closing is not None:
                if char == closing:
                    closing = None
            elif char in quotes:
                quoted = True
                closing = quotes[char]
        if quoted:
            uncertain = True
            continue
        normalized = clean(part)
        if _DISCLAIMER.search(normalized):
            return "unconfirmed", "", ""
        kind, cue = _clause(normalized)
        if kind == "mixed":
            return "mixed", "", ""
        if cue:
            found.append((kind, cue, part.strip()))
        elif kind == "uncertain":
            uncertain = True
    if len(found) > 1:
        return "mixed", "", ""
    if not found:
        return ("uncertain" if uncertain else "no_cue"), "", ""
    return found[0]


_FIELDS = (
    (
        "time",
        re.compile(r"日期|时间|到期|改期|几点|开场|原定|暂定|开幕|日程|排期|班次|期限"),
    ),
    ("place", re.compile(r"地点|地址|场地|会场|房间|入口|楼下|门口|[东西南北]门|号厅")),
    (
        "amount",
        re.compile(
            r"费用|票价|金额|单价|总价|开销|预算|[0-9一二三四五六七八九十百千万]元"
        ),
    ),
    ("person", re.compile(r"谁|姓名|名字|联系人|负责人|负责|昵称|称呼")),
)


def _priority(note, phrase, query, fields):
    # Similarity orders possible targets. It never resolves ambiguity on its own.
    # Remove the event label shared by all candidates before comparing fields.
    title = clean(note.title)
    content = clean(note.title + " " + note.body).replace(clean(note.event), "")
    overlap = len(query & tokens(content))
    matching = [f for f, p in _FIELDS if f in fields and p.search(content)]
    if (
        "time" in fields
        and (note.due or _TIME.search(_STREET.sub("", content)))
        and "time" not in matching
    ):
        matching.append("time")
    named = len(title) >= 2 and title != clean(note.event) and title in phrase
    reason = (
        "title"
        if named
        else matching[0]
        if matching
        else "terms"
        if overlap
        else "recent"
    )
    return (named, len(matching), overlap, note.occurred, note.id), reason


def suggest(view, event, message, *, focus=None, limit=8):
    """Inspect the active exact event only. No lookups in withdrawn/archived history."""
    check(text(event, 96) and text(message, 4000), "message")
    check(focus is None or key(focus), "target")
    check(type(limit) is int and 1 <= limit <= 32, "budget")
    kind, cue, excerpt = _recognize(message)
    phrase = clean(excerpt)
    if not cue:
        return Review(kind)
    contact = _contact_rules(phrase)
    items = [
        n
        for n in view.live.values()
        if n.event == event
        and (focus is None or focus == n.id)
        and not view.editions[n.id].archived
        and n.kind in _EDITABLE
        and n.origin in ("stated", "observed")
        and n.complete
        and not n.against
        and (kind in ("withdraw", "challenge") or n.root)
        and (not contact or _contact_target(n, contact[0]))
    ]
    if not items:
        return Review("no_target")
    if kind == "challenge" and not any(
        pair in view.enabled for pair in (("diary", "event"), ("library", "claim"))
    ):
        return Review("unavailable")
    focus_text = phrase.replace(clean(event), "")
    query = tokens(focus_text)
    # Incidental details in a schedule change (such as an unchanged venue)
    # must not promote a place-only note over the actual schedule.
    fields = (
        {"time"}
        if kind == "reschedule"
        else {f for f, p in _FIELDS if p.search(focus_text)}
    )
    ranks = {n.id: _priority(n, phrase, query, fields) for n in items}
    items.sort(key=lambda n: ranks[n.id][0], reverse=True)
    choices = []
    for n in items[:limit]:
        # Ending a commitment preserves past use. Cancelling a scheduled
        # event changes its current description. Neither erases the old words.
        relation = kind
        if kind == "cancel":
            relation = "close" if n.kind == "promise" else "cancel"
        target = frozenset((n.id,))
        loss = view.lost(target) - target
        affected = tuple(sorted(loss))
        unreadable = ()
        if len(view.readable()) != len(view.ready):
            unreadable = tuple(
                sorted(view.lost(target, require_readable=True) - target - loss)
            )
        stamp = digest(
            [
                asdict(view.scope),
                view.head,
                sorted(view.enabled),
                event,
                message,
                n.id,
                relation,
                affected,
                unreadable,
            ]
        )
        choices.append(
            Suggestion(
                relation,
                n.id,
                cue,
                excerpt,
                ranks[n.id][1],
                affected,
                unreadable,
                stamp,
            )
        )
    return Review(
        "choose" if len(items) > 1 else "proposed",
        tuple(choices),
        len(items) - len(choices),
    )


def confirm(
    engine,
    *,
    expected,
    token,
    now,
    event,
    message,
    target,
    fingerprint,
    title=None,
    body=None,
    due=None,
):
    """Recompute on the current owner view. An explicit, complete restatement is required.

    The caller supplies no operation, origin, source lineage, paths or permissions.
    For an uncertain write, use the ledger receipt by token before proposing again.
    """
    check(key(target) and key(token), "target")
    view = engine.snapshot(Horizon(now, now))
    check(view.head == expected, "stale_snapshot")
    choices = suggest(view, event, message, focus=target).candidates
    check(len(choices) == 1 and choices[0].fingerprint == fingerprint, "selection")
    relation = choices[0].relation
    old = view.live[target]
    if relation in ("withdraw", "close"):
        check(title is None and body is None and due is None, "restatement")
        change = Change(relation, target, utterance=message)
    else:
        check(text(title, 96) and text(body, 16000), "restatement")
        id = "review-" + digest([token, fingerprint])[:32]
        # New records have distinct ids, but a single owner restating two
        # facts must not appear as two independent sources on a knowledge page.
        if relation == "challenge":
            check(due is None, "due")
            part, kind = (
                ("diary", "event")
                if ("diary", "event") in view.enabled
                else ("library", "claim")
            )
            n = Note(
                id, part, kind, title, body, event, now, "owner", against=(old.id,)
            )
            change = Change("add", note=n, utterance=message)
        else:
            check(due is None or old.kind == "promise", "due")
            check(old.due is None or due is not None, "due")
            op = "correct" if relation == "correct" else "change"
            when = old.occurred if op == "correct" else now
            # Keep the old expiry and obligations. Old observations, costs, emotions
            # and tags (which can contain obsolete values) are not new evidence.
            n = Note(
                id,
                old.part,
                old.kind,
                title,
                body,
                event,
                when,
                "owner",
                role=old.role,
                until=old.until,
                due=due,
            )
            change = Change(op, old.id, n, message)
    return engine.submit((change,), expected=expected, token=token, known=now)
