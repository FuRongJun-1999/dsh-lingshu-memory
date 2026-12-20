"""主动联想的有限候选复核。只说明哪句用户原话值得再看，不认定内容为真。"""

from dataclasses import dataclass
from math import log
import re
from typing import Literal

from ._chat_index import Index, Query, equivalent_terms
from ._chat_terms import _BOUND, _LOW, _REVISE, _STOP, terms
from .chat_dates import _DOUBT, _VOID
from .turn_signals import _negated

# 发言本身的用途高于词面分数。不能凭“像”把转述、猜测或秘密主动带进话题。
_PRIVATE = re.compile(
    r"保密|秘密|隐私|别.{0,6}(?:告诉|外传|提起|让.{0,4}知道)|不.{0,4}(?:外传|告诉别人|主动提|方便说)|"
    r"当[着面].{0,8}面|就在.{0,4}旁边|门牌|身份证|密码|手机号|验证码|银行卡|住址"
)
_NAME = re.compile(r"这个人|这个名字|这个称呼|这个网名|这个地名|这个外号")
_GUEST = re.compile(r"来访|做客|来家|招待|过来|请客|聚餐|来吃饭|待客")
_MEAL = re.compile(
    r"吃|喝|菜|口味|过敏|忌口|做饭|招待|清蒸|红烧|凉拌|糖醋|白灼|煲汤|主食|面食"
)
_KIN = {
    "爸": ("我爸", "父亲", "爸爸", "老爸", "的爸"),
    "妈": ("我妈", "母亲", "妈妈", "老妈", "的妈"),
}
_PARENT = re.compile(r"父亲|母亲|爸爸|妈妈|老爸|老妈|爸|妈")
_PREFIX = re.compile(r"[\s，。！？、；,:：!?]|改给|给|替|帮|为|请问|关于|招待")
_PERSON = re.compile(
    r"师父|师傅|老师|同事|同学|室友|邻居|客户|朋友|妈妈|爸爸|父亲|母亲|姐姐|妹妹|弟弟|哥哥|爷爷|奶奶|外婆|外公"
)
_UNSURE = re.compile(r"听说|好像|没准|猜[的测]|假设|也许|有可能|未确认|没证实|[?？]")
_STORY = re.compile(r"编故事|故事|设定|续写|接着编|接着写|往下编|剧情|小说|角色|主人公")
_REPORTED = re.compile(
    r"《[^》]{1,80}》|(?:电影|电视剧|电视|视频|画面|屏幕|镜头|书|小说|戏|故事|游戏)[里中上]|"
    r"看.{0,6}(?:电影|视频|电视剧|小说|的戏)|"
    r"(?:(?:朋友|同事|同学|邻居|室友|客户)[\u3400-\u9fff]{0,3}|别人|亲戚|家人|表妹|表哥|表姐|表弟|他|她)"
    r"(?:刚刚|刚才|当时|刚)?(?:跟我|对我|和我)?(?:说|讲|发来|提到)|"
    r"(?:说|转述|原话是|发来)[，,:： ]*[“「『\"]"
)
_TODAY = re.compile(r"今天|今日|今晚|今早|今晨|今儿|今夜|这一天")
_PAST_DATE = re.compile(r"昨天|昨日|昨晚|昨夜|昨儿|前天|前晚|上一次|上次|上回|那天")
_SENTENCE = re.compile(r"[。！？!?；;\n]+")
_QUOTE = re.compile(r"[“「『\"][^”」』\"]{1,500}[”」』\"]")
_RESOLVED = (
    (
        "雨天",
        re.compile(
            r"雨(?:已经|也|刚)?停了|(?:已经|现在|刚|又)?(?:放晴|天晴)了|不下雨了"
        ),
    ),
    ("停电", re.compile(r"来电了|恢复供电|供电(?:已经)?恢复")),
    ("断网", re.compile(r"恢复联网|网络(?:已经)?恢复|网又通了|连上网了")),
)
_RESUME = re.compile(
    r"继续|接着|还没讲完|往下|上回编|续写|再讲|下[一回]段|起个?头|好久没[编讲写]"
)
_LEARNED = re.compile(
    r"结果|后来才|才知道|才明白|才发现|经验|教训|要用|得用|踩[过了]?坑|下次改|发现|上回|第一次|上次"
)
_FOLLOW_UP = re.compile(
    r"^(?:嗯[，, ]*|好[的吧]?[，, ]*)?(?:那我|那还|还要|还得|还有什么|然后呢|接下来|除此之外)"
)
_WHO = re.compile(
    r"(同事|同学|室友|邻居|客户|朋友|表姐|表妹|表哥|表弟|同桌|同乡)([\u3400-\u9fff]{2})"
)
_CONDITION = re.compile(
    r"从不|不爱|讨厌|只爱|需要|应当|"
    r"喜欢|偏爱|只点|最爱|爱吃|爱喝|吃素|不沾|忌辣|忌甜|我怕|向来|"
    r"每[逢次]|要是|如果|遇到|一旦|只要|除非|就得|的时候|之前得|不能|忌口|过敏|一定要|记得|得先|只[吃喝用]|不[吃喝碰]|必须|千万|务必|习惯|偏好"
)
_COMMIT = re.compile(r"答应|说好|约好|提醒我|记着|帮我记|下次|下回|还欠|别忘|记一下")
_ACTION = re.compile(
    r"要去|要给|要带|要做|来做客|来访|来家|点了杯|要喝|想喝|冲杯|泡杯|想来一杯|准备出门|收拾|"
    r"准备|买|挑|选|点菜|做饭|做菜|饭菜|菜单|菜谱|吃饭|招待|接待|带上|打算|要来|过来|出门|出发|路上|去看|动身|碰到|遇到|打电话|拜访|出差|送礼|见面|怎么办|想去|还得|又要|还要"
)
_PREVIOUS = re.compile(
    r"^(?:不对|刚才|刚刚|上[一句条]|这[一句条]|那[一句条]|说错|记错|弄错|改成|取消|撤回|作废|算了|不用了)"
)
_WITHDRAW = re.compile(
    r"撤回|取消|不用了|作废|算了|不算|别再|忘掉|弄错|记错|说错|已经.{0,6}(?:办完|交了|结束|完成)|不再"
)
_CORRECT = re.compile(
    r"更正|改成|改用|换成|改到|修正|改口|纠正|说错了|重新定|最新|以后改|现在改"
)
_POLARITY = re.compile(r"(?:不(?:再)?|没法|不能|从不)(?:吃|喝|喜欢|用|要|去|碰|爱)")
_POSITIVE = re.compile(r"(?:爱|喜欢|总是|经常|习惯|只)(?:吃|喝|用|去|买)?")
_NOISE = frozenset(
    "路上 来路 回来 回去 过来 起来 进去 最近 下午 下班 上班 每天 一下 每次 东西 时间 电话 一遍 上次 地方 睡觉 旁边 时候 话题 记得 注意 一定 知道 每次 应该 感觉 也许 听见 事情 这些 那些 "
    "了我 我的 的时候 最近 现在 一起 那个 他们 还是 这个 时候 一点 真的 这么 自己 这样 好像 以后 准备 下午 晚上 早上 上午 今天 刚才 已经 但是 因为 终于 刚刚 大家".split()
)
_COUNT = re.compile(
    r"[零一二三四五六七八九十两百千万0-9]+[页遍个轮月日号次年点步件天分下张条秒层米]|周[一二三四五六日天末]|星期|礼拜"
)
_CHECK_FACT = re.compile(
    r"到底|究竟|当时|有没有|是不是|矛盾|怎么说的|以哪个为准|冲突|说过|核对|哪[种个次]说法|([能行好对开会可去])不\1|喜不喜欢|愿不愿意"
)
_CLAUSE = re.compile(r"[。！？!?；;\n，,]")
_CLOSED = re.compile(r"撤回|取消|作废|别再|忘掉|不再|已经.{0,6}(?:办完|交了|结束|完成)")
_RECURRING = re.compile(r"每(?:次|逢|周|天|年)|一直|习惯|通常|过敏|向来|以后都")
_DONE = re.compile(
    r"(?:已[经]?|不用|不必|不需要|不想|无需).{0,5}(?:带|拿|买|穿|备|交|还|用)|(?:带|装|穿|拿|备|买|交|还)(?:好|齐|上|完)?了"
)


def checking(q: Query) -> bool:
    """功能名：识别核对请求。适用条件：自然会话。子功能：区分重看原话和提出建议。不适用条件：不负责授权。"""
    return q.past or bool(_CHECK_FACT.search(q.text))


def restricted(ix: Index, i: int) -> bool:
    """功能名：检查原话的使用边界。适用条件：自然对话候选。子功能：保护叫停、保密和敏感原轮。不适用条件：不能替代宿主脱敏。"""
    row = ix.rows[i]
    return bool(
        _STOP.search(row.user)
        or _PRIVATE.search(row.user)
        or _PRIVATE.search(row.assistant)
    )


def _specific(word: str) -> bool:
    """功能名：核对关联词。适用条件：用户两次都提过。子功能：排除数量片段、虚词和跨词碎片。不适用条件：不保证分词无误。"""
    return not (
        word in _NOISE
        or word.isdigit()
        or _COUNT.fullmatch(word)
        or _CONDITION.fullmatch(word)
        or any(ch in _LOW for ch in word)
    )


def _occasion(ix: Index, q: Query) -> str:
    """功能名：在菜单追问中找回刚说过的来客。
    适用条件：当前没有指明新的对象，最近三轮用户提过餐饮或来访。
    子功能：只采纳半小时内的用户原话，换题、取消和更换来客后停止回找。
    不适用条件：不从助手猜测的人名补全指代。
    """
    text = q.text
    if (
        not _MEAL.search(text)
        or _PERSON.search(text)
        or re.search("我[爸妈]|别人|其他人|另一|换成|改给|给.{1,5}(?:做|买|点)", text)
    ):
        return text
    for i in range(len(ix), max(q.cut, len(ix) - 3), -1):
        prior = ix.rows[i].user
        if (
            (q.at - ix.time[i]).total_seconds() > 1800
            or restricted(ix, i)
            or _WITHDRAW.search(prior)
            or _VOID.search(prior)
            or re.search("不来|不用|改天|换人|不吃了", prior)
        ):
            break
        if _GUEST.search(prior) or _MEAL.search(prior):
            return prior + " " + text
        if _PERSON.search(prior):
            break
    return text


def _parent(text: str) -> tuple[str, str] | None:
    """功能名：限定父母称谓的归属。适用条件：一位亲属的直接称谓。
    子功能：区分说话人和明确属主，保留第三方称呼原文，多人或嵌套关系暂缓。
    不适用条件：不推断代词所指，不据称谓建立联系人或认定身份。
    """
    matches = _PARENT.finditer(text)
    first = next(matches, None)
    if first is None:
        return None
    if next(matches, None) is not None:
        return "", ""
    prefix = _PREFIX.split(text[: first.start()])[-1]
    if prefix == "的":
        return "", ""
    owner = prefix.removesuffix("的")
    if owner.endswith("我"):
        owner = "我"
    role = "爸" if first[0] == "父亲" or "爸" in first[0] else "妈"
    return owner or "我", role


def _guests(ix: Index, text: str, cut: int) -> dict[int, str]:
    """功能名：交叉核对来客与饮食条件。
    适用条件：说到一位亲属来访，或正在为其准备餐饮。
    子功能：按亲属称谓及所属人找原话，须同时出现饮食线索。
    不适用条件：不能拿他人的父母、同音人名或一条无关往事补齐条件。
    """
    if not (_GUEST.search(text) or _MEAL.search(text)):
        return {}
    target = _parent(text)
    if not target or not target[0] or _negated(text, _PARENT.search(text).start()):
        return {}
    found = {}
    for name in _KIN[target[1]]:
        for pos, user, _ in ix.posts.get(name, ())[-32:]:
            if user and pos <= cut:
                u = ix.rows[pos].user
                if (
                    name in u
                    and _MEAL.search(u)
                    and (_CONDITION.search(u) or _BOUND.search(u))
                    and _parent(u) == target
                ):
                    found.setdefault(pos, name)
    return {i: found[i] for i in sorted(found, reverse=True)[:6]}


@dataclass(frozen=True)
class Association:
    """可追溯的用户原话线索。turn 是本次交付的原轮，anchors 均出自该轮用户正文。"""

    turn: int
    kind: str
    anchors: tuple[str, ...]


def _opposed(a: str, b: str, keys: tuple[str, ...]) -> bool:
    """功能名：发现相反表述。适用条件：已匹配同一具体词。子功能：比较肯定与否定偏好。不适用条件：不能消解指代。"""
    if any(r != t and n == m for r, n in _WHO.findall(a) for t, m in _WHO.findall(b)):
        return False
    if not (_POLARITY.search(a) or _POLARITY.search(b)):
        return False
    for k in keys:
        equivalents = equivalent_terms(k)
        if not any(term in b for term in equivalents):
            continue
        left = [s for s in _CLAUSE.split(a) if k in s]
        right = [s for s in _CLAUSE.split(b) if any(term in s for term in equivalents)]
        for x in left[:3]:
            for y in right[:3]:
                negx, negy = bool(_POLARITY.search(x)), bool(_POLARITY.search(y))
                if negx == negy:
                    continue
                neg, pos = (x, y) if negx else (y, x)
                disagree = _POLARITY.search(neg)
                agree = _POSITIVE.search(pos)
                if disagree and agree:
                    # 同是雨天，喜欢喝茶和不喜欢喝咖啡可以同时成立。
                    obj = neg[disagree.end() :].lstrip("吃喝用").rstrip("了的")
                    other = pos[agree.end() :].lstrip("吃喝用").rstrip("了的")
                    if (
                        0 < len(obj) <= 6
                        and 0 < len(other) <= 6
                        and obj not in other
                        and other not in obj
                    ):
                        continue
                    return True
    return False


def _separate(
    ix: Index, pos: int, later: int, keys: tuple[str, ...], *, reply: bool = False
) -> bool:
    """功能名：识别同一条件下单独变更的对象。
    适用条件：如同属雨天的短靴和蓝伞，后文只取消蓝伞。
    子功能：要求另一条原句同时出现条件和特有的对象词，泛指取消仍全部暂缓。
    不适用条件：不处理无法回指的代词。
    """
    v = ix.rows[later].assistant if reply else ix.rows[later].user
    if re.search("都|一律|全部|一切|统统|所有|一起", v):
        return False
    cues = sorted(
        (len(ix.posts[t]), t)
        for t in (terms(v) if reply else ix.tokens[later]) - ix.tokens[pos]
        if 1 < len(ix.posts.get(t, ())) <= 16
        and _specific(t)
        and not _WITHDRAW.search(t)
        and not _CORRECT.search(t)
    )
    for _, term in cues[:6]:
        for i, user, _ in ix.posts[term]:
            if (
                i < later
                and user
                and any(k in ix.rows[i].user for k in keys)
                and not restricted(ix, i)
            ):
                return True
    return False


def _history(ix: Index, q: Query, pos: int, keys: tuple[str, ...]):
    """功能名：查可能影响当前线索的原轮。适用条件：有已定位的用户原词。子功能：合并现场、相邻轮、已知别名与物件，报告同词检查是否受限。不适用条件：未找到不保证没有变化。"""
    recent = range(q.cut + 1, len(ix) + 1)
    check = set(recent)
    context = False
    if pos < len(ix):
        check.add(pos + 1)
    aliases = tuple(dict.fromkeys(t for key in keys for t in equivalent_terms(key)))
    for key in aliases:
        bucket = ix.posts.get(key if key.isascii() else key[:2], ())
        # 只认完整用户词，过早而无法覆盖后续修订的原话不自动提及。
        if len(bucket) > 48 and pos < bucket[-48][0]:
            context = True
        check.update(j for j, f, _ in bucket[-48:] if f and key in ix.rows[j].user)
    # 改口常常只提物件。如“下雨带防水袋”后说“防水袋取消”，无需再说下雨。
    objects = sorted(
        (len(ix.posts[t]), t)
        for t in ix.tokens[pos] - _NOISE
        if not any(t in k for k in aliases)
        and 1 < len(ix.posts[t]) <= 48
        and _specific(t)
    )[:6]
    for _, t in objects:
        check.update(j for j, f, _ in ix.posts[t] if j > pos and f)
    return sorted(check), aliases, objects, context


def _mentioned(
    ix: Index, pos: int, j: int, keys: tuple[str, ...], aliases: tuple[str, ...]
) -> bool:
    """功能名：检查本轮是否已经提过。适用条件：当前临时对话。子功能：区分只有话题相同和同一物件。不适用条件：不据此认定用户已采纳。"""
    row = ix.rows[j]
    spoken = terms(row.assistant)
    matches = sum(
        len(ix.posts[t]) <= 8 and _specific(t) and not any(t in k for k in keys)
        for t in ix.tokens[pos] & spoken
    )
    direct = matches >= 2 or (
        matches == 1
        and (
            len(row.assistant) <= 12
            or re.search("带上|记得|别忘|还要|千万|拿上|备好", row.assistant)
        )
    )
    return bool(
        direct
        or (
            any(k in row.assistant for k in aliases)
            and not _separate(ix, pos, j, aliases, reply=True)
        )
    )


def _review(
    ix: Index, q: Query, pos: int, keys: tuple[str, ...]
) -> set[int] | Literal["context", "hold"]:
    """功能名：复核候选是否仍可作为主动联想。
    适用条件：同一窗口内有可回看的用户原句。
    子功能：返回相反表述的位置。空集表示未见冲突，检查受限或刚提过只供追问，撤回则不交付。
    不适用条件：不能穷尽未登记的关系，存在反证时不靠票数放行。
    """
    u = ix.rows[pos].user
    if (
        q.text.strip() == u.strip()
        or _WITHDRAW.search(q.text)
        or _CORRECT.search(q.text)
    ):
        return "hold"
    # 扩展过称谓的候选也须沿同一组称谓回查改口和反证。
    parent = _parent(u) if _MEAL.search(u) else None
    family = _KIN.get(parent[1], ()) if parent else ()
    check, aliases, objects, context = _history(ix, q, pos, keys + family)
    opposed = set()
    for j in check:
        if j == pos:
            continue
        row = ix.rows[j]
        v = row.user
        other = _parent(v) if family else None
        if (
            other
            and other[0]
            and other != parent
            and not (_STOP.search(v) or _PRIVATE.search(v))
        ):
            continue
        if j > q.cut and _mentioned(ix, pos, j, keys, aliases):
            context = True
        shared = any(k in v for k in aliases)
        object_match = any(t in v for _, t in objects)
        adjacent = (
            j == pos + 1
            and row.turn == ix.rows[pos].turn + 1
            and (ix.time[j] - ix.time[pos]).total_seconds() <= 1200
            and _PREVIOUS.match(v.strip())
        )
        if j > pos and (shared or object_match or adjacent and len(v) < 42):
            if _STOP.search(v) or _PRIVATE.search(v):
                # 单独交代的一条新私密要求不改变同条件下其他对象的可见性。
                if (
                    not object_match
                    and not adjacent
                    and re.match(r"^(?:这条)?请?保密[，,:：]", v)
                    and _CONDITION.search(v)
                    and not re.search("之前|上次|前面|全部|所有|都", v)
                ):
                    continue
                if shared or adjacent:
                    return "hold"
                context = True
            if _WITHDRAW.search(v) or _CORRECT.search(v):
                if (
                    shared
                    and not object_match
                    and not adjacent
                    and _separate(ix, pos, j, aliases)
                ):
                    continue
                if _CLOSED.search(v) or adjacent:
                    return "hold"
                context = True
        if not shared or (j < pos and _CORRECT.search(u)):
            continue
        if family and other == parent:
            # 只在本次对照里对齐同一人的称谓，原件和交付锚点保持原样。
            role = family[1]
            opposite = _opposed(_PARENT.sub(role, u), _PARENT.sub(role, v), (role,))
        else:
            opposite = _opposed(u, v, keys)
        if opposite:
            if j > q.cut or restricted(ix, j):
                return "hold"
            opposed.add(j)
    return "context" if context and not opposed else opposed


@dataclass(frozen=True)
class _Scene:
    """同一轮共用的用户线索。限定候选来源，并保留同名者的全部角色。"""

    pool: tuple[int, ...]
    aliases: dict[int, str]
    roles: dict[str, set[str]]
    requested: dict[str, set[str]]
    focus: frozenset[str]
    people: list[str]
    parent: tuple[str, str] | None
    meal: bool
    fiction: bool
    purpose: bool
    confirm: bool


def _scene(ix: Index, q: Query, order: list[int]) -> _Scene:
    """功能名：固定本轮语境。适用条件：允许读旧话。子功能：合并按词召回的原轮、别名、称谓和用户刚明确的对象。不适用条件：不向历史写入现场。"""
    previous = ix.rows[-1].user if len(ix) > q.cut else ""
    fiction = bool(_STORY.search(q.text + " " + previous) and _RESUME.search(q.text))
    purpose = q.asked or bool(_ACTION.search(q.text))
    occasion = _occasion(ix, q)
    aliases = {**ix.aliases(q), **_guests(ix, occasion, q.cut)}
    if not aliases and len(ix) > q.cut and _FOLLOW_UP.search(q.text.strip()):
        prior = ix.rows[-1].user
        if not restricted(ix, len(ix)) and not re.search(
            "不会|不去|不用|不再|没[有下]|不需要", q.text
        ):
            aliases = ix.aliases(Query.parse(prior, q.at, q.cut))
    pool = tuple(dict.fromkeys([*order, *aliases]))
    roles = {}
    requested = {}
    for role, name in _WHO.findall(occasion):
        requested.setdefault(name, set()).add(role)
    for i in pool:
        if i <= q.cut:
            for role, name in _WHO.findall(ix.rows[i].user):
                if name in occasion:
                    roles.setdefault(name, set()).add(role)
    confirm = checking(q)
    focus = terms(occasion) if occasion != q.text else q.keys
    if fiction and previous:
        focus |= terms(previous)
    activity = bool(_MEAL.search(occasion) or _GUEST.search(occasion))
    people = _PERSON.findall(occasion)
    return _Scene(
        pool,
        aliases,
        roles,
        requested,
        focus,
        people,
        _parent(occasion),
        activity,
        fiction,
        purpose,
        confirm,
    )


def _kind(u: str, alias: str | None, fiction: bool, count: int) -> str | None:
    """功能名：区分原话用途。适用条件：已找到共同线索。子功能：区分故事、待核承诺、条件和经历。不适用条件：不确认承诺已生效。"""
    if _STORY.search(u):
        return "story" if fiction else None
    if _COMMIT.search(u):
        return "promise"
    if (
        _CONDITION.search(u)
        or _BOUND.search(u)
        or (alias and re.search("带|拿|备|放在|记在|装好|改用|换用", u))
    ):
        return "condition"
    if count >= 2 and _LEARNED.search(u):
        return "experience"
    return None


def _outside(ix: Index, q: Query, i: int, alias: str | None) -> bool:
    """功能名：核对当时的条件是否还适用。
    适用条件：用户曾经提过的单次事项或眼前已结束的情况。
    子功能：按发言地日期解释当天限定语，用当前明确的恢复状态排除过时提示。
    不适用条件：不能凭沉默推断已经恢复，也不替用户确认约定。
    """
    for topic, ended in _RESOLVED:
        if not alias or alias not in equivalent_terms(topic):
            continue
        for match in ended.finditer(q.text):
            lead = q.text[max(0, match.start() - 8) : match.start()]
            if not (
                _negated(q.text, match.start())
                or re.search("未$|如果|假如|万一|等到", lead)
            ):
                return True
    u = ix.rows[i].user
    if _RECURRING.search(u):
        return False
    if not ix.dates[i] and _PAST_DATE.search(u) and not _COMMIT.search(u):
        return True
    if not (ix.dates[i] or _TODAY.search(u)):
        return False
    if ix.time[i].utcoffset() != q.at.utcoffset():
        return True
    if ix.dates[i]:
        return any(m.on != q.at.date() for m in ix.dates[i])
    return ix.time[i].date() != q.at.date()


def _candidate(
    ix: Index, q: Query, scene: _Scene, i: int, rank: int, *, automatic: bool
) -> tuple[float, Association] | Literal["hold"] | None:
    """功能名：核对单条原件的语义与当前用途。
    适用条件：属于已选的话题和可读历史。
    子功能：匹配对象、否定与时效，返回待复核的候选、仅作背景的空值或禁止补位的标记。
    不适用条件：后续更正、反证和重复提及还须另行检查。
    """
    roles, requested = scene.roles, scene.requested
    fiction, purpose, confirm = scene.fiction, scene.purpose, scene.confirm
    row = ix.rows[i]
    u = row.user
    if scene.parent and not fiction and (scene.parent[0] or scene.meal):
        parent = _parent(u)
        if (parent or scene.meal) and (not scene.parent[0] or parent != scene.parent):
            return "hold"
    # 话题相符并不足以把两个同名对象的偏好互换。
    if any(
        name in u
        and (len(choices) > 1 or name in requested)
        and (
            len(requested.get(name, ())) != 1
            or not any(r + name in u for r in requested.get(name, ()))
        )
        for name, choices in roles.items()
    ):
        return "hold"
    if restricted(ix, i):
        return "hold"
    if not fiction and _REPORTED.search(u):
        return None if confirm else "hold"
    if _WITHDRAW.search(u):
        return None if confirm else "hold"
    if _VOID.search(u) or (
        not (fiction and _STORY.search(u)) and (_UNSURE.search(u) or _DOUBT.search(u))
    ):
        return None
    shared = (ix.tokens[i] & scene.focus) - _NOISE
    if any(
        _negated(q.text, q.text.find(x))
        for x in shared
        if x in q.text and not _CONDITION.fullmatch(x)
    ):
        return None if confirm else "hold"
    # 高频双字只能辅助排序，不能单独开启跨话题联想。
    named = {name for name in roles if name in u}
    named_activity = any(t in u for t in scene.people) or bool(named)
    if named_activity and not fiction and bool(_MEAL.search(u)) != scene.meal:
        # 仅仅说起同一个人，不把他的饮食限制带入无关活动，反之亦然。
        return "hold" if automatic else None
    hits = sorted(
        (len(ix.posts[x]), x) for x in shared if x in u and (_specific(x) or x in named)
    )
    rare = [x for f, x in hits if f <= min(100, max(8, len(ix) * 0.02))]
    alias = scene.aliases.get(i)
    if not rare and not alias:
        return None
    kind = _kind(u, alias, fiction, len(rare))
    if not kind:
        return None
    # 只对能定位日期的单次要求判断是否适用。历史查证可看原话，不能当成本轮提醒。
    if kind in ("condition", "promise") and _outside(ix, q, i, alias):
        return None if confirm else "hold"
    if (
        kind in ("condition", "promise")
        and _PAST_DATE.search(q.text)
        and not re.search(
            "今天|今晚|现在|明天|这次|下次|这回|接下来|准备|打算|又要", q.text
        )
    ):
        return None
    if automatic and not (
        fiction
        or purpose
        or alias
        or (len(rare) >= 2 and (kind == "experience" or _CONDITION.search(u)))
    ):
        return None
    if (
        not alias
        and not fiction
        and len(rare) < 2
        and not (purpose and _CONDITION.search(u))
    ):
        return None
    anchors = tuple(dict.fromkeys(([alias] if alias else []) + rare))[:3]
    if _DONE.search(q.text) and any(
        _specific(x) and (not alias or x not in alias) for x in shared
    ):
        return "hold"
    score = sum(log((len(ix) + 1) / (f + 0.5)) for f, _ in hits[:4])
    score += (
        2 * bool(alias)
        + 2 * bool(_REVISE.search(u))
        + 2 * bool(ix.topics[i] & q.topics)
        + 8 / (rank + 2)
    )
    return score, Association(row.turn, kind, anchors)


def choose(
    ix: Index, q: Query, order: list[int], *, automatic: bool
) -> tuple[dict[int, Association], set[int], tuple[int, ...]]:
    """功能名：在多个候选间核对可提及的条件。
    适用条件：当前话题允许翻阅，由宿主确认的单一可读历史前缀。
    子功能：整轮、别称并行找材，查用户说过的条件、偏好或约定，独立复核后按原话去重。
    不适用条件：不把助手猜测、转述、临时回复和故事设定提升为事实。
    """
    if (
        q.blocked
        or _PRIVATE.search(q.text)
        or _VOID.search(q.text)
        or _NAME.search(q.text)
    ):
        return {}, set(order), ()
    if _REPORTED.search(q.text) and not (
        _STORY.search(q.text) and _RESUME.search(q.text)
    ):
        # 引述或剧情中的情况不能当作用户身边的事实。另一句仍可独立触发。
        local = "。".join(
            part
            for part in _SENTENCE.split(_QUOTE.sub("“…”", q.text))
            if part.strip() and not _REPORTED.search(part)
        )
        if not local:
            return {}, set() if checking(q) else set(order), ()
        q = Query.parse(local, q.at, q.cut)
    scene = _scene(ix, q, order)
    confirm = scene.confirm
    options = []
    held = set()
    disputed = set()
    for rank, i in enumerate(scene.pool):
        if i > q.cut:
            continue
        proposal = _candidate(ix, q, scene, i, rank, automatic=automatic)
        if proposal == "hold":
            held.add(i)
            continue
        if proposal is None:
            continue
        score, item = proposal
        against = _review(ix, q, i, item.anchors)
        if against == "hold":
            held.add(i)
            continue
        if against == "context":
            if not (q.asked or confirm):
                held.add(i)
            continue
        if against:
            disputed.add(i)
            disputed.update(against)
            continue
        options.append((score, i, item))
    chosen = {}
    seen = set()
    for _, i, item in sorted(options, reverse=True):
        body = ix.rows[i].user.strip()
        if body not in seen and i not in disputed:
            chosen[i] = item
            seen.add(body)
    # 追问时仅完整交付双方原话。同名、不可提及或太多待核证据都不能只留其中一方。
    pairs = ()
    if (confirm or q.asked) and len(disputed) <= 6 and not disputed & held:
        pairs = tuple(sorted(disputed))
    return chosen, held | disputed, pairs
