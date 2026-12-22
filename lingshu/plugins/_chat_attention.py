"""对话中是否值得主动核对一个旧约。仅产出候选，由宿主决定是否使用。"""

import re

from ._chat_association import checking, restricted
from ._chat_index import Due, Index, Query
from ._chat_terms import _ASK, _KEEP, _STOP, terms
from .chat_dates import (
    _ACK,
    _BIND,
    _DOUBT,
    _IMPORTANT,
    _NOTIFY,
    cancelled,
    date_changes,
)

_CLOSE = re.compile(
    "延期|推迟|(?:已经|临时|确定)?(?:改期(?!到)|取消)|往后延|延后|不(?:再|用)?去了|不用.{0,4}提醒|不去啦|不需要了|不用去了|办完了|作废|不约了|搞定了|已(?:经)?.{0,5}(?:完成|去过|办好|取回|取了|弄好|结束)|(?:不要|别)(?:再)?(?:提|提醒|管)|忘掉|甭管|别再说|撤回|不办了|算了吧|已经缴清|提前.{0,6}(?:交完|办完|取了)"
)
_HELLO = re.compile(
    r"你好|在吗|早啊|早安|起床|醒了|午[安好]|晚上好|说点啥|聊两句|最近怎么样|过得咋样|过得怎么样|到家|下班|没什么事|没啥事|没什么特别|今天好|天[气凉冷热]|出门|上班|吃饭|倒杯|泡[了杯]|坐下"
)
_FOCUS = re.compile(
    "说到|顺便问|想问|之前|那个|那件|打算|准备|我想|下次|帮我|继续|[取起]名|你觉得|给.*建议|接着|写|发给|要不要|怎么|还记得|叫什么|推荐|安排一下"
)
_WEAK = re.compile(
    "没[有个]?(?:什么|啥)(?:事|特别|想|好|可|精神|干|劲|人)?|不知[道]?(?:干|做|说)点?(?:什么|啥)|过得(怎么|咋)样"
)
_IGNORE = re.compile(
    "就想|只想|不想.{0,5}(?:再|[说听聊想])|不需要.*建议|发泄一下|抱怨一下|不说了|说点别的|只听|帮我保密|别瞎猜|别往心里|别管|隐私|跟你吐槽|纯吐槽|只想静|换个话题"
)
_MATTER = re.compile(
    "生日|约|去|参加|请|截止|通知|纪念日|约好|回话|给.*回|见面|赶|上班|报名|要交|解禁|要给|要还|决定|答应|应该|一趟|答复|送|欠|拿|记得|来|到期|提醒"
)
_TRANSIT = re.compile(
    r"早[安上啊好呀]|晚[安上好]|在[吗嘛]|[醒困]|出发|起[了床来]|等[车人]|收拾|动身|下班|上班|洗漱|闹钟|忙完|出门|回[家来]|[刚一]到|到.{0,5}了|到单位|路上|休息|闲|无聊|没[啥事]|没什么|[发放]空|睡|坐[了一下]|[喝泡倒].{0,4}[茶水]|早饭|午饭|时间|几[点号]|[几点]钟|今天.*打算|做什么|有空|天气|缓[缓一]|窗[口外]|工作日|周[一二三四五六日天]|吃完[早午晚]?饭"
)
_PERSONAL = re.compile(
    "心[烦累堵]|不想|真难|不舒服|失落|情绪|讨厌|很烦|压力|想哭|不开心|有点烦|崩溃|我是不是|累死|害怕|难受|算了|听听就好|不提了|不说了"
)
_EXPLICIT = re.compile(
    "提醒|日[程历]|约定|安排|别忘|今天.*[有要]什么|是不是忘|几[号点]|今天.{0,6}该|对.{1,6}说|之前|上次|记得|建议|还记|要不要|你觉得|打算|准备|[过要]来|怎么办|能不能|先前|来着|有没有|回[去趟]|去看|帮|聊[点什]|[哪谁]|推荐|想问|我想|当时|过[去来]|会不会|我该"
)
_REQUEST = re.compile(
    "想|打算|准备|要[给去带来做]|约|来[吃看玩]|晚[饭上]|见面|请客|做[饭菜]|带什么|选|帮|推荐|答应|还记得|上次|那[个次件]|要不要|问|聊聊|你说|写|哪|几个|给.{1,6}发|过来|继续|约|记得|说要"
)
_DIRECT = re.compile(
    r"你觉得|你说|麻烦你|推荐|安排一下|帮忙|帮我|给.{0,4}建议|继续.{0,6}(?:写|编|讲)|接着|起个头|续写|往下编|接下来呢|该[不怎]|怎么样|对不对|记不清|还记得"
)
_PEOPLE = re.compile(
    "朋友|同事|家人|客人|领导|父母|家里|短信|群里|发给|别忘|相片|图片|微信|消息|说啥|聊点|见面|吃饭|爸|妈|爷|奶|哥|妹|姐|弟|聚餐|做客|推荐|吃啥|选|怎么|哪张"
)
_TIMEQ = re.compile(
    "今天|明天|昨天|周[一二三四五六日末]|礼拜|星期|下个?月|今晚|有没有安排|有空|日程|冲突|别忘|提醒|到期|截止|还记得今天"
)


def _closures(text: str):
    """功能名：找旧约的变化线索。适用条件：读到本轮或后续原话。
    子功能：合并取消、完成与带目标时标的改期。不适用条件：不将“提前到货”当成改期。
    """
    yield from _CLOSE.finditer(text)
    yield from date_changes(text)


def _changed(ix: Index, q: Query, d: Due) -> bool:
    """功能名：复查取消、改期、办完或刚提过。适用条件：已找到日期。
    子功能：按相同的改期依据核对相邻轮、关联原句和本次临时回复。不适用条件：不能保证找全远处的省略指代。
    """
    i = d.pos
    keys = ix.tokens[i]
    if not keys or cancelled(ix.rows[i].user, d.hint.start):
        return True
    if q.keys & keys and any(_closures(q.text)):
        return True
    adjacent = set(range(i + 1, min(len(ix), i + 3) + 1))
    for j in set(d.links) | adjacent | set(range(q.cut + 1, len(ix) + 1)):
        if j <= i:
            continue
        u = ix.rows[j].user
        close = j in adjacent and (ix.time[j] - ix.time[i]).total_seconds() <= 1200
        for match in _closures(u):
            # “如果下雨就不去了”只提供前提，没有确认条件已经成立。
            clause = u[max(match.start() - 18, 0) : match.start()]
            if re.search(r"(?:如果|假如|要是|除非|万一)[^。！？\n]{0,16}$", clause):
                continue
            lead = re.split(r"[，,。！？；;\n]", clause[-4:])[-1]
            if re.search(
                "不(?:会|用|想|要)|没有|没打算|没说|没准|担心|万一|假如|如果", lead
            ):
                continue
            nearby = terms(u[max(match.start() - 26, 0) : match.end() + 24]) & keys
            if close and len(u) < 35:
                return True
            if len(nearby) > 1 and any(len(ix.posts[t]) < 50 for t in nearby):
                return True
            if any(len(ix.posts[t]) < 9 for t in nearby):
                return True
        if j > q.cut:
            mentioned = keys & terms(ix.rows[j].assistant)
            if _STOP.search(u):
                return True
            if len(mentioned) >= 2 and any(len(ix.posts[g]) < 24 for g in mentioned):
                return True
            if len(mentioned) >= 4 and not ix.tokens[j] & keys:
                return True
    return False


def _pause(ix: Index, q: Query) -> bool:
    """功能名：判断当前是否有插话的空隙。适用条件：已允许回忆。子功能：区分问候、已展开话题和明确请求。不适用条件：不决定用户授权。"""
    if not q.calm or q.blocked or _PERSONAL.search(q.text):
        return False
    if re.search("提醒|日程|安排|[有没]什么事|约定", q.text):
        return True
    if len(ix) - q.cut >= 3 and not _HELLO.search(q.text):
        return False
    return bool(_TRANSIT.search(q.text))


def due_now(ix: Index, q: Query) -> list[Due]:
    """功能名：列出值得核对的届期原话。适用条件：当日或晚间预告明日。子功能：重读承诺、时效、变化和当前意图。不适用条件：不能创建已确认的日程。"""
    text = q.text
    if not q.calm or q.blocked or _IGNORE.search(text):
        return []
    if (
        _ASK.search(_WEAK.sub("", text))
        and not _TIMEQ.search(text)
        and not _HELLO.search(text)
    ):
        return []
    for i in range(max(len(ix) - 2, q.cut + 1), len(ix) + 1):
        if _STOP.search(ix.rows[i].user):
            return []
    free = not _FOCUS.search(text) and len(text) < 90
    if not free and not (_HELLO.search(text) or _TIMEQ.search(text)):
        return []
    selected = []
    for d in ix.due(q):
        if d.pos > q.cut or restricted(ix, d.pos):
            continue
        m = d.hint
        gap = (m.on - q.at.date()).days
        row = ix.rows[d.pos]
        snippet = row.user[max(0, m.start - 37) : m.start + len(m.phrase) + 46]
        ack = bool(_ACK.search(row.assistant))
        asked = bool(_NOTIFY.search(snippet))
        important = bool(_IMPORTANT.search(snippet))
        active = asked or important or ack or _BIND.search(snippet)
        if gap != 0 and not (gap == 1 and q.at.hour >= 19 and (ack or asked)):
            continue
        if _DOUBT.search(snippet) and not ack and not important:
            continue
        if not active and (not free or d.score < 3.9 or not _MATTER.search(snippet)):
            continue
        if d.score < 3.3 and not (ack or asked):
            continue
        if _changed(ix, q, d):
            continue
        score = d.score + 2 * ack + 1.1 * asked + 0.5 * important
        selected.append(Due(score, d.pos, m, d.links))
    return sorted(selected, key=lambda x: (x.score, x.pos), reverse=True)[:4]


def plan(ix: Index, q: Query, limit: int):
    """功能名：按眼前需求分配阅读空间。适用条件：单个对话窗口。子功能：叫停只留现场，日常闲聊缩减旧话，追问与到期各留位置。不适用条件：不是耗时或模型词元承诺。"""
    n = len(ix)
    thread = (
        " ".join(ix.rows[i].user for i in range(max(q.cut + 1, n - 4), n + 1))
        + " "
        + q.text
    )
    decision = bool(re.search("我是不是(?:还|也|就)?(?:要|得|应该|该|需要)", q.text))
    asking = bool(
        q.asked or checking(q) or decision or _REQUEST.search(_KEEP.sub("", thread))
    )
    simple = (
        not asking
        and (len(q.text) <= 35 or bool(_HELLO.search(q.text)))
        and not _PEOPLE.search(q.text)
    )
    quiet = (
        q.blocked
        or bool(_IGNORE.search(q.text))
        or (not q.calm and not q.asked and not decision)
    )
    # 普通陈述也找候选。没有明确请求时，须另行复核原话是否适合此刻提及。
    if not _EXPLICIT.search(q.text) and any(
        _STOP.search(ix.rows[i].user) for i in range(max(q.cut + 1, n - 1), n + 1)
    ):
        quiet = True
    items = [] if quiet or not _pause(ix, q) else due_now(ix, q)
    # “我想”“约我”等会影响阅读配额，不能据此把普通陈述当成查阅请求。
    automatic = not (
        q.asked or checking(q) or decision or _DIRECT.search(q.text) or items
    )
    if quiet:
        limit = min(limit, 960)
    elif simple and not items:
        limit = min(limit, 620)
    elif not asking and not items:
        limit = min(limit, 1350)
    elif items and not asking:
        limit = min(limit, 1850)
    elif not items:
        limit = min(limit, 2700)
    return thread, asking, simple, quiet, items, limit, automatic


_TASK = re.compile(
    r"忘[记带]|没[有带]\S{0,5}[钱卡带]|[寄发订买付借换还转交送写读查找改拿挑选点翻看退备列填约修签申请](?:书|给|个|本|件|完|了|来|去|一|下|出|回|的|人|钱|表|东西|笔|单|成)|来人|我[要想该]|准备|帮|上次|上回|不知[道]?[该买]|怎么|聊点|[要能]不[要能]|不想|[先再]给|提醒我|有[个件]事|不[对该会]|得[找换去买带]|打算|任务|刚[收付]|开会|同事|告诉|安排一下|[付收]款|订单|[送收寄]货|[开还]车|打电话|选择|计划|晚点要|记得|答应|[想得要]听|想[找看翻去买问做试换吃]|不知道[该要]"
)
_REQUESTED = re.compile(
    "提醒|日[程历]|约定|安排|[有没]什么事|别忘|今天.*[有要]什么|是不是忘|几[号点]|今天.{0,6}该"
)
_Q = re.compile(
    "帮|拿主意|去不去|打算|我想|有[个件]事|有没有|问你|给.+[发买选]|建议|我该|提醒我|说说|算[算下]|[哪谁怎几?？]|能不能|麻烦|合适|成不成|不对|我记得|是不是|来着|你说过|想想|要是|要不要|为[啥什]|明天|过几天|上次|上回|之前|你[看觉得说想]|记不清|还得|那个|还是|对[吧吗不]|[呢吗不]$|给[他她]|还有|记得|[安可]排|计划|推荐|填|买|选|[继续接]着|以后|以前|之前|准备"
)
_HINT = re.compile(
    "早[啊呀好安上]|起[床来]|醒了|泡[了杯]|闲|坐下|空|晚安|睡|上班|出门|下班|等[车人]|刚到|聊会|休息|饭|风|天气|雨|冷|困|累|无聊|阳台|咖啡|闹钟|洗[了完]|吹风|午休|打卡|躺|茶|窗外|刚刚回|到家|路上|没事|洗漱|猫|午安|回家"
)


def calendar_pause(q: Query) -> bool:
    """功能名：只在短暂空隙查独立日期线索。适用条件：宿主已有自己的常规检索。子功能：回顾、具体任务与已展开的问句让原渠道处理。不适用条件：不处理完整日程清单。"""
    text = q.text
    if q.past or _TASK.search(text) or _PERSONAL.search(text):
        return False
    if not (
        _REQUESTED.search(text)
        or _TRANSIT.search(text)
        or re.search(
            "早[，。 ]|刚[醒到]|过得[怎咋]|起床|下班|天[还没亮]|干点[啥什]|空闲|透口气|刚回|打个招呼|忙完了|手头|清闲|无聊|歇口气|这[一]?[天晚]上|凌晨|洗完|风[好真]大|冷[死啊]|早$|[零一二两三四五六七八九十0-9]点",
            text,
        )
    ):
        return False
    if len(text) >= 64 or q.asked:
        stripped = re.sub(
            r"没[有]?(?:什么|啥)(?:事|干)?|不知道(?:干|做|说)点?(?:什么|啥)|最近怎么样|今天过得怎么样",
            "",
            text.strip(),
        )
        if len(text) > 98 or _Q.search(stripped) or _ASK.search(stripped):
            return False
        if len(text) > 10 and not (_HINT.search(text) or _HELLO.search(text)):
            return False
    return True


def calendar_only(ix: Index, q: Query) -> list[Due]:
    """功能名：生成日期卡。适用条件：日常空隙。子功能：共用到期判断和保密过滤。不适用条件：不调阅私事。"""
    return due_now(ix, q) if calendar_pause(q) else []
