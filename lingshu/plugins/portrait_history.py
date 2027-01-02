"""将获准的原始表述分成人物视角、事件进展和有明确依据的关系。"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
import re

from ..kernel.ledger import digest
from . import portrait_duties, portrait_voices
from .portrait_names import KIN, SOCIAL, DROP, SPECULATION, positions, supported_role, find_names
from .portrait_statements import (
    UNCLEAR, HEARSAY, BLOCKED, ANONYMOUS, SWITCH, attributed, affirmative, progress, origin,
)

# 移植 v0.12.1 reldate 的陈述日锚点、周一周首和相对日算法。保留日期精度，正文不改写。
DAYS = {
    "大前天": -3,
    "前天": -2,
    "昨天": -1,
    "昨日": -1,
    "今日": 0,
    "今天": 0,
    "明天": 1,
    "明日": 1,
    "后天": 2,
    "大后天": 3,
}
DATES = re.compile(
    r"(?<!\d)(?:[12]\d{3}[-年/]\d{1,2}[-月/]\d{1,2}[日号]?|[12]\d{3}年(?:\d{1,2}月)?|\d{1,2}月\d{1,2}[日号]|[上下本这](?:周|星期)[一二三四五六日天]|大?[前后]天|[昨明今][天日]|[上下]个?月|去年|今年|明年|大学期间|小时候|(?:\d{1,2}|[一二两三四五六七八九十]{1,3})年前|几年前|前些年|最近|[上下]周|周[一二三四五六日天])"
)
PLACE = re.compile(
    r"(?:居住在|工作地点(?:是|在)|调到|搬到|移居|迁往|出差到|定在|改到|住在|去|在|到|从|前往)([\u4e00-\u9fffA-Za-z]{2,12}?)(?=讨论|谈|参加|举行|开会|工作|办公|负责|一起|上班|生活|居住|创业|见面|集合|碰面|搬|吃饭|学习|认识|上学|开|读书|[，,。；;！!\s]|$)"
)
VENUE = re.compile(
    r"^.{0,10}(?:馆|厅|院|校|门口|小区|路|街|市|省|楼|层|公园|书店|公司|会议室|餐厅|广场|咖啡店|车站)$"
)
TOPICS = (
    ("沟通偏好", r"称呼|沟通|联系时|希望叫|不方便|请勿|忌口|不喝|过敏|注意事项"),
    ("观点与建议", r"建议|观点|方法是|提议|看法|认为|评价|觉得"),
    ("兴趣与习惯", r"喜欢|爱好|兴趣|习惯|讨厌|爱吃|不吃|不爱|热爱|迷上"),
    ("能力与特长", r"擅长|专长|技能|拿手|精通|善于|熟悉"),
    ("教育背景", r"学校|就读|上学|毕业|大学期间|专业是|学位|入学"),
    (
        "身份与分工",
        r"任职|担任|晋升|职务|转岗|就职|离职|入职|总监|负责人|负责|医生|经理|主任|工程师|设计师|老师|上任",
    ),
    ("工作地点", r"工作地点|(?:在|调到|转到|去).{1,12}(?:工作|上班|办公)"),
    ("生活背景", r"住在|居住|住址|搬|迁居|家乡|家庭|定居|移居"),
    ("基本资料", r"生日|出生|年龄|岁|本名|外号|别名|昵称|又名"),
)
STATES = (
    ("已取消", r"取消|作废|不去了|不再参加|终止"),
    ("已延期", r"延期|延后|推迟|改期|改到|改为|另约"),
    ("后续反馈", r"事后|反馈|跟进|发来照片|复盘"),
    ("已约定", r"答应|承诺|说好|保证|约定|约好|确认参加|商定"),
    ("提议", r"建议|提议|提出"),
    ("已邀请", r"邀请|邀约"),
    (
        "已计划",
        r"打算|计划|准备|预计|将于|下周|明天|将要|拟于|将完成|想要|希望|争取|预期|要完成|应完成|需要完成|待完成|拟完成|有望|即将",
    ),
    ("进行中", r"正在|进行中|开始|着手"),
    (
        "已完成",
        r"完成|实际参加|已经举行|如期(?:参加|举行|举办|交付|抵达)|办完|搞定|已交付|交付了|解决了|结束了",
    ),
)
ACTIONS = re.compile(
    r"(?:负责|担任|承担|负责了|主导|负责的是|提出|决定|反对|认为|主持|协助|同意|完成|承诺|答应|提供|给出|表示|邀请|安排|建议|记录|分享|负责起|批准|执行|参加|参与|带领|解释|反馈|跟进|提交|负责起)[^，,。；;！!\n]{1,36}"
)
CLOSE = re.compile(
    r"(?:结束(?:了)?|终止(?:了)?|停止(?:了)?|不再是|解除(?:了)?)(?:本次|这次|双方的)?(合作伙伴|合作关系|合作|协作|同事|朋友|搭档|师生关系|婚姻|上下级关系)(?!的)"
)
PAIR = re.compile(
    r"(?:一直|正式|已经|现在|曾经)?(?:是|成了|成为了?|结为)(?:一对|多年的?|多年)?("
    + SOCIAL
    + r")(?:$|[，, ]|了|关系)"
)
JOINT = re.compile(
    r"(?:共同|一起|合作|联手)(?:负责|创办|开发|筹备|完成|建设|维护|组织|创业|运营|编写|策划|实施|设计|建设|制作|研究|承担|交付)|开始合作"
)
INVERSE = {
    "老师": "学生",
    "导师": "学生",
    "师傅": "徒弟",
    "学生": "老师",
    "徒弟": "师傅",
    "上级": "下属",
    "下属": "上级",
    "爸爸": "子女",
    "妈妈": "子女",
    "父亲": "子女",
    "母亲": "子女",
    "女儿": "父母",
    "儿子": "父母",
    "姐姐": "弟妹",
    "哥哥": "弟妹",
    "妻子": "配偶",
    "丈夫": "配偶",
    "老公": "配偶",
    "老婆": "配偶",
    "太太": "配偶",
}
SELF = {"speaker.user": "我（原话中的讲述者）", "speaker.ai": "灵枢"}


def marked_day(note):
    """功能名：核对相对表述的锚点。适用条件：只有一个明确资料标注日或原件日期。
    子功能：优先标注的自然日，否则按原记录时钟计算。不适用条件：不以重建当天平移历史。
    """
    dates = [
        tag.removeprefix("资料标注日期 ")
        for tag in note.tags
        if tag.startswith("资料标注日期 ")
    ]
    if len(dates) == 1:
        try:
            return date.fromisoformat(dates[0])
        except ValueError:
            pass
    return None


def stated_day(note):
    """功能名：取得相对日锚点。适用条件：当前原件的时间表达。
    子功能：只将合法标注日作为标注，没有时使用原件记载时间。不适用条件：记录时间不等于事件发生时间。
    """
    return marked_day(note) or note.occurred.astimezone().date()


def past_year(raw):
    """功能名：解读确切相对年份。适用条件：带有明确年数的历史叙述。
    子功能：识别阿拉伯数字和百年内常用中文年数。不适用条件：不估算“几年前”或“十多年前”。
    """
    digits = "零一二三四五六七八九"
    m = re.fullmatch(
        r"([1-9][0-9]?|[一二三四五六七八九]?十[一二三四五六七八九]?|[一二两三四五六七八九])年前",
        raw,
    )
    if not m:
        return None
    number = m[1].replace("两", "二")
    if number.isdigit():
        return int(number)
    if "十" not in number:
        return digits.index(number)
    tens, ones = number.split("十")
    return 10 * digits.index(tens or "一") + digits.index(ones or "零")


def occurrence(note, text):
    """功能名：保留事件发生日期及原话精度。适用条件：单个事件片段。
    子功能：解析完整日期、相对日、相对月份和周，年、月与模糊词不补零日。不适用条件：不猜不合法日期和无锚点的星期。
    """
    hits = list(DATES.finditer(text))
    mark = marked_day(note)
    base = mark or note.occurred.astimezone().date()
    if not hits:
        return (mark.isoformat(), "资料标注") if mark else ("", "时间未注明")
    m = next((hit for hit in hits if len(re.findall(r"\d+", hit[0])) == 3), hits[0])
    raw = m[0]
    try:
        years = past_year(raw)
        if years and years < base.year:
            return f"{base.year - years:04}", raw
        if raw in DAYS:
            return (base + timedelta(days=DAYS[raw])).isoformat(), raw
        if raw in ("去年", "今年", "明年"):
            return str(base.year + {"去": -1, "今": 0, "明": 1}[raw[0]]), raw
        if re.fullmatch(r"[上下]个?月", raw):
            year, month = divmod(
                base.year * 12 + base.month - 1 + (1 if raw[0] == "下" else -1), 12
            )
            return f"{year:04}-{month + 1:02}", raw
        if raw[0] in "上下本这" and raw[-1] in "一二三四五六日天":
            delta = (
                {"上": -7, "下": 7}.get(raw[0], 0)
                + min(6, "一二三四五六日天".index(raw[-1]))
                - base.weekday()
            )
            return (base + timedelta(days=delta)).isoformat(), raw
        numbers = list(map(int, re.findall(r"\d+", raw)))
        if len(numbers) == 3:
            return date(*numbers).isoformat(), raw
        if numbers and "年" in raw:
            if len(numbers) == 1:
                return str(numbers[0]), raw
            return date(*numbers, 1).isoformat()[:7], raw
    except (ValueError, OverflowError):
        pass
    return "", raw


def place(text):
    """功能名：找出地点线索。适用条件：动词明确引出地点的原话。
    子功能：保留旧版处所后缀并接受明确工作、居住和会面地点。不适用条件：不以偏好或时间作为地点。
    """
    for m in PLACE.finditer(text):
        word = m[1]
        if DATES.search(word) or re.search(
            r"还|什么|有人|可能|讨论|一起|继续|认为|该|完成|这个|那位|不是|计划|办事|自己|处理|约好|已经|正在|参加",
            word,
        ):
            continue
        if (
            VENUE.fullmatch(word)
            or re.match(
                "讨论|见面|谈|开会|工作|生活|居住|办公|上班|创业|吃饭", text[m.end() :]
            )
            or m[0].startswith(("搬到", "住在", "移居", "迁往", "工作地点"))
        ):
            return word
    return ""


def phase(text):
    """功能名：核对事件进展。适用条件：一件事有计划、延期、否定或最终结果。
    子功能：按原话顺序返回最终有效状态。不适用条件：不代替正式计划验收。
    """
    steps = progress(text, STATES)
    return steps[-1] if steps else "经历记录"


def pieces(paper):
    """功能名：把一条回忆中的多次经历拆回时间点。适用条件：不同时间引导的独立分句。
    子功能：保留同次事件的参与者与分工，长期经历用日期切开。不适用条件：不拆分一个日期区间。
    """
    if paper.repeated:
        for num, part in enumerate(re.finditer(r"[^，,。；;！!？?\n]+", paper.text)):
            located = {}
            for hit in paper.names:
                if part.start() <= hit.start < part.end():
                    key = paper.located.get(hit.start, paper.participants.get(hit.name))
                    if key:
                        located[hit.name] = key
            if located:
                yield num, part.group().strip(), located
        return
    parts = re.split(
        r"(?<=[，,。；;！\n])\s*(?=(?:在)?(?:[12]\d{3}(?:年|[-/])|[前昨明今后]天|后来|去年|今年|第二天|次日|大学期间|小时候))",
        paper.text,
    )
    dated = []
    for part in parts:
        for text in re.split(r"(?<=[，,])", part):
            if (dated and not dated[-1].rstrip().endswith(("。", "；", "！"))
                    and (DATES.search(re.split(r"[。；！!\n]", text, 1)[0])
                         or DATES.search(re.split(r"[。；！!\n]", dated[-1])[-1]))
                    and not portrait_voices.SPEECH.search(dated[-1].strip())
                    and positions(text, paper.participants)
                    and positions(dated[-1], paper.participants)
                    and not re.search(r"、|一起|一同|共同|讨论", dated[-1])):
                dated.append(text)
            elif dated and dated[-1].endswith(("，", ",")):
                dated[-1] += text
            else:
                dated.append(text)
    parts = dated
    # 同一原件可以记下几件彼此独立的经历。新句明确另有人物时，不把他们视作同场。
    clauses = []
    for part in parts:
        for i, sentence in enumerate(re.split(r"(?<=[。；;！!\n])", part)):
            if not sentence.strip():
                continue
            clarification = re.match(r"^(?:这里的|上文的|刚才的)?[“「]?[他她][”」]?(?:指的是|是指|指|就是)", sentence.strip())
            if clarification and clauses and portrait_voices.AMBIGUOUS.search(clauses[-1]):
                clauses[-1] += sentence
                continue
            if (
                i
                and clauses
                and not find_names(sentence)
                and not positions(sentence, paper.participants)
                and not ANONYMOUS.match(SWITCH.sub('', sentence.strip()))
                and not portrait_voices.switch_subject(sentence.strip())
                and not DROP.search(sentence)
            ):
                clauses[-1] += sentence
            else:
                clauses.append(sentence)
    ids = set(paper.participants.values())
    for num, line in enumerate(clauses):
        if not line.strip() or DROP.search(line) or portrait_voices.switch_subject(line.strip()) and not positions(line, paper.participants):
            continue
        present = {m.name: paper.participants[m.name] for m in positions(line, paper.participants)}
        if (
            not present
            and len(ids) == 1
            and re.match(
                r"(?:在)?(?:[12]\d{3}年|后来|次日|第二天|去年|今年|大学期间|小时候)",
                line,
            )
        ):
            present = paper.participants
        if present:
            yield num, line.strip(), present


def perspective(line, names, person):
    """功能名：取得同一件事中此人的分工与片段。适用条件：已经定位参与方。
    子功能：逐个分句核对主语，多人出现时不向前猜测代词。不适用条件：不补入其他人的行为。
    """
    relevant, roles = [], []
    for part, context, tail in attributed(line, names, person):
        if part:
            relevant.append(part)
        action = ACTIONS.search(tail)
        if (action and affirmative(tail, action) and not portrait_duties.condition(context)
                and not (UNCLEAR.search(context) or HEARSAY.search(context))):
            roles.append(action[0])
    return "，".join(dict.fromkeys(relevant)), "、".join(dict.fromkeys(roles))


def edges(line, names):
    """功能名：识别有依据的关系和变更。适用条件：原话直接说明方向或共同承担某事。
    子功能：分开身份、正式关系、共同经历、单向承认与结束。不适用条件：不从评价、转述、共同出现、否定或计划建立关系。
    """
    reported = False
    for phrase in re.split(r"[，,。；;！!\n]", line):
        inherited, reported = reported, bool(re.fullmatch(r"据说|听说|转述|传闻|可能|似乎|有人说|我猜|猜测", phrase))
        if (
            inherited or reported or DROP.search(phrase) or BLOCKED.search(phrase)
            or re.search(r"(?:未|没|不(?:曾|会)|拒绝|并未)(?:一起|共同|结束|停止|终止|解除|合作|确认)", phrase)
            or SPECULATION.search(phrase)
            or re.search(
                r"认为|觉得|据说|听说|推断|判断|假如|可能|似乎|也许|好像|欣赏|希望|计划|准备|打算|将要|将会|从未|不是|并非|没有|还没|猜|尚未|预计|未曾|转述|想成为|要成为",
                phrase,
            )
        ):
            continue
        present = sorted(
            (m.start, m.name, names[m.name]) for m in positions(phrase, names)
        )
        if not present:
            continue
        # “刚才说的赵红”回指谈过的人。只略过紧贴首位姓名的回指，后面仍可能有真正的转述。
        start = present[0][0]
        pointer = re.fullmatch(r"我?(?:刚才|刚|上次|之前|前面|前文)说(?:过|到)?的", phrase[:start].strip())
        asserted = re.search(r"(?:说|表示|声称).+是", phrase[start:] if pointer else phrase)
        # 转述他人的说法不能推成事实。只有讲话者明确承认自己与对方的关系才保留方向。
        if asserted and not (
            len(present) == 2
            and re.search(r"是(?:自己|他|她)的(?:" + SOCIAL + r")", phrase)
        ):
            continue
        if len(present) == 1:
            pos, word, a = present[0]
            pre, after = phrase[:pos].rstrip(), phrase[pos + len(word) :].lstrip()
            end = CLOSE.search(phrase)
            m = re.match(
                r"(?:现在|一直|以前|曾经)?(?:是|成了|成为了?)(我|灵枢)(?:的)?("
                + SOCIAL
                + r")",
                after,
            )
            other = re.search(
                r"(我|灵枢)(?:的|有(?:一)?[位个名])?("
                + SOCIAL
                + r")(?:叫|是|的|名叫)?$",
                pre,
            )
            if m and re.match(r"的|[\u4e00-\u9fff]{2,4}的", after[m.end() :]):
                m = None
            x = m or other
            pair = re.search(r"(我|灵枢)(?:和|与|跟|、)$", pre)
            other_way = re.match(r"(?:和|与|跟|、)(我|灵枢)", after)
            if pair or other_way:
                speaker = (pair or other_way)[1]
                tail = after[other_way.end() :] if other_way else after
                together = PAIR.match(tail)
                if (
                    together
                    and together[1] not in INVERSE
                    and not re.fullmatch(KIN, together[1])
                ):
                    yield (
                        a,
                        "speaker.ai" if speaker == "灵枢" else "speaker.user",
                        together[1],
                        True,
                        False,
                    )
                    continue
            if x:
                yield (
                    a,
                    "speaker.ai" if x[1] == "灵枢" else "speaker.user",
                    x[2],
                    False,
                    False,
                )
            elif (
                re.fullmatch(KIN, word)
                and word != "导师"
                and not pre.endswith(("的", "他", "她"))
            ):
                yield (
                    a,
                    "speaker.user",
                    {"我妈": "妈妈", "我爸": "爸爸"}.get(word, word),
                    False,
                    False,
                )
            elif end and "我" in phrase:
                yield a, "speaker.user", end[1].removesuffix("关系"), True, True
            elif (
                JOINT.search(phrase)
                and "我" in phrase
                and not re.search("听|说|看到|知道", phrase)
            ):
                yield a, "speaker.user", "协作", True, False
            continue
        if len(present) != 2 or present[0][2] == present[1][2]:
            continue
        (i, x, a), (j, y, b) = present
        middle = phrase[i + len(x) : j]
        after = phrase[j + len(y) :]
        direct = re.match(r"的(" + SOCIAL + r")(?=$|[ ，,。！!]|了$)", after)
        kin = re.fullmatch(r"的(" + SOCIAL + r")(?:叫|是)", middle)
        if direct and middle in ("是", "成为", "一直是"):
            yield a, b, direct[1], False, False
        elif kin:
            yield b, a, kin[1], False, False
        elif re.fullmatch(r"(?:与|跟|和|、)(?:上次的|上次那位|之前的|那位)?", middle):
            if end := CLOSE.search(after) or re.fullmatch(r"(?:的)?(同事|合作伙伴|合作|协作|朋友|搭档)关系(?:已经|已)?(?:结束|终止|解除)了?", after):
                yield a, b, end[1].removesuffix("关系"), True, True
            elif rel := PAIR.match(after):
                yield a, b, rel[1], True, False
            elif mutual := re.fullmatch(r"(?:双方|两人|都|共同|彼此|互相|相互){1,3}(?:确认|承认|认可|互认)(?:对方|彼此)?(?:是|为)?(好朋友|朋友|好友|挚友|闺蜜|情侣|恋人)", after):
                yield a, b, mutual[1], True, False
            elif JOINT.search(after):
                yield a, b, "协作", True, False
        elif middle in ("称", "承认", "说", "表示", "声称") and (
            rel := re.match(r"是(?:自己|他|她)的(" + SOCIAL + r")(?=$|[ ，,。！!]|了$)", after)
        ):
            yield b, a, rel[1], False, False


def _item(index, paper, num, kind, text, day, raw, expand, *, context=None):
    """功能名：生成一条引用原件的视角。适用条件：来源在本次读取内有效。
    子功能：附发生时间、资料时间、来源、事项和编号。不适用条件：不会生成独立原件。
    """
    source = paper.note
    code = "piece." + digest([paper.root, num, kind, text])[:32]
    src = index.people.source(source.id, code == expand)
    k, label = origin(context or text, source)
    voice = portrait_voices.channel(context or text) if k in ("third_party", "self_report") else None
    doubt = bool(UNCLEAR.search(context or text))
    if doubt:
        label += " · 存疑"
    return dict(
        id=code,
        kind=kind,
        automatic=True,
        edition=source.id,
        at=source.occurred.isoformat(),
        when=day,
        time_label=raw,
        author=src["author"],
        matter=src["matter"],
        path=src["path"],
        statement=text[:512],
        origin=k,
        origin_label=label,
        **({"reported_by": voice[1]} if voice else {}),
        verified=False,
        topic=source.title,
        editions=[],
        timeline=[],
        commitment=False,
        ended=None,
        sources=[src],
        check="说法存疑，请核对原件" if doubt else "只作认知参考" if k in ("inference", "third_party") else None,
    )


def gathering(line, names, hints):
    """功能名：核对同一事件的实际参与依据。适用条件：同一段原件出现多位联系人。
    子功能：查明共同活动、同场参会或分别承担的具体分工。不适用条件：同句出现、单方看法、关系声明或转述不构成共同经历。
    """
    if UNCLEAR.search(line) or BLOCKED.search(line) or HEARSAY.search(line) or re.search(
        r"认为|觉得|推断|假如|欣赏|并未参加|没有参加",
        line,
    ):
        return False
    roles = {
        k
        for word, k in names.items()
        if hints.get(word, {}).get("role") and supported_role(line, positions(line, names), word, hints[word]["role"])
    }
    if len(roles) > 1:
        return True
    for phrase in re.split(r"[。；;！!\n]", line):
        mentioned = {names[m.name] for m in positions(phrase, names)}
        if len(mentioned) < 2:
            continue
        if JOINT.search(phrase) or re.search(
            r"共同(?:参加|出席|参与)|(?:一起|一同|先后)(?:去|来|到|前往|吃|谈|逛|参|见|约|跑|看|做|办|学习|开会|处理|上课|排练)|讨论|会谈|参会|出席|会面|碰面|见面|聚会|聚餐|参加|参与|开会|相约|一起度过|共同经历|同场",
            phrase,
        ):
            return True
    return False


def joint_evidence(line, names, hints):
    """功能名：定位一段可共同引用的原话。适用条件：原件有多人共同活动或紧邻的明确分工。
    子功能：在重新点名、单方描述和无关分句处截断，要求参与者全部在场。不适用条件：不将整件原文当作每个人的经历。
    """
    members = set(names.values())
    roles = set()
    begin = None
    for clause in re.finditer(r"[^，,。；;！!\n]+", line):
        part = clause.group()
        seen = set()
        hits = positions(part, names)
        for hit in hits:
            if names[hit.name] in seen:
                part = part[:hit.start].rstrip("时而但和与跟、")
                break
            seen.add(names[hit.name])
        if seen == members and gathering(part, names, {}):
            return part
        if part != clause.group() or len(seen) != 1 or not any(
            hints.get(m.name, {}).get("role")
            and supported_role(part, hits, m.name, hints[m.name]["role"])
            for m in hits
        ):
            begin = None
            roles.clear()
            continue
        if begin is None:
            begin = clause.start()
        roles.update(seen)
        if roles == members:
            return line[begin:clause.end()]
    return ""


def timeline(index, *, expand=None):
    """功能名：构造有来源的事件、资料与关系。适用条件：仅本次读取允许的人物和原件。
    子功能：按事件共享编号，细分角色和时间，将明确后续进展串联，按关系分别核对有效期。不适用条件：不创建推测关系或自动替用户完成任何任务。
    """
    output = defaultdict(list)
    active = defaultdict(list)
    series = {}
    dated = []
    for paper in index.sources:
        for num, line, names in pieces(paper):
            day, raw = occurrence(paper.note, line)
            dated.append(
                (
                    day or stated_day(paper.note).isoformat(),
                    paper,
                    num,
                    line,
                    names,
                    day,
                    raw,
                )
            )
    # 允许事后补记较早发生的事件。相同日期仍按原始记载顺序，不以姓名推算时间。
    dated.sort(key=lambda x: x[0])
    for _, paper, num, line, names, day, raw in dated:
        members = sorted(set(names.values()) & index.cards.keys())
        if not members:
            continue
        event = "event." + digest([paper.root, num])[:32]
        place_name = place(line)
        matter = index.d.placement(paper.root)["matter"]
        key = (matter, paper.note.title, tuple(members))
        if key not in series or not re.search(
            r"上次|这次|原定|之前|延期|改期|改到|最终|如期|取消|反馈|事后|继续|随后|同一",
            line,
        ):
            series[key] = event
        people = [dict(person=k, name=index.cards[k].name) for k in members]
        joint = (
            len(members) > 1
            and paper.note.origin != "retold"
            and gathering(line, names, paper.hints)
        )
        shared = joint_evidence(line, names, paper.hints) if joint else ""
        for k in members:
            part, role = perspective(line, names, k)
            if not part:
                continue
            named = next((w for w, i in names.items() if i == k), None)
            hint = paper.hints.get(named, {})
            if "role" in hint and not supported_role(line, positions(line, names), named, hint["role"]):
                hint = {}
            fragments = list(attributed(line, names, k))
            described = "，".join(context for _, context, _ in fragments)
            final = fragments[-1][1] if fragments else part
            steps = progress(part, STATES)
            status = steps[-1] if steps else "经历记录"
            item = _item(index, paper, num, "experience", part, day, raw, expand, context=described)
            item.update(
                person=k,
                event_id=event,
                series=series[key],
                participants=people if joint else [],
                joint=joint,
                role=hint.get("role") or role or "原文提及",
                place=place_name,
                state=status,
                stages=steps,
                commitment=(status == "已约定" or paper.note.kind in ("agreement", "promise", "goal"))
                and item["origin"] not in ("third_party", "inference")
                and not (BLOCKED.search(final) or UNCLEAR.search(final) or HEARSAY.search(final))
                and status not in ("已取消", "已完成"),
            )
            duty = portrait_duties.condition(described)
            if duty and not role:
                item.update(duty_state=duty, role="原文提及", historical=duty == "过去")
                if not re.search("答应|约定|承诺", described):
                    item["commitment"] = False
            if shared:
                item["joint_excerpt"] = shared[:240]
            if paper.note.kind == "goal":
                from .work_tasks import Agenda, STATES as task_states

                task = Agenda(index.d, index.d.view.horizon.valid_at).cards.get(
                    paper.root
                )
                if task:
                    item.update(
                        task=paper.root,
                        state=task_states.get(task["state"], task["state"]),
                    )
            if (
                item["origin"] not in ("inference", "user", "third_party")
                or item["commitment"] or (item["origin"] == "third_party" and item.get("reported_by"))
            ):
                output[k].append(item)
            for sample, context, _ in fragments:
                if not sample:
                    continue
                matches = [
                    topic for topic, pattern in TOPICS if re.search(pattern, sample)
                    and not (topic == "身份与分工" and (BLOCKED.search(sample) or portrait_duties.condition(context)))
                ]
                if not matches and origin(context, paper.note)[0] in (
                    "inference",
                    "user",
                    "third_party",
                    "self_report",
                ):
                    matches = ["认知与评价"]
                for topic in matches:
                    fact = _item(
                        index, paper, num, "person_info", sample, day, raw, expand, context=context
                    )
                    fact.update(
                        topic=topic, person=k, event_id=event, place=place(sample)
                    )
                    output[k].append(fact)
        if paper.note.origin == "retold" or paper.note.kind == "goal":
            continue
        for left, right, label, symmetric, closed in edges(line, names):
            if (
                left not in index.cards
                or right not in SELF
                and right not in index.cards
            ):
                continue
            from .portrait_safety import relation_key

            from .portrait_links import original_matter
            scope = original_matter(index.d, paper.note.id)
            slot = relation_key(left, right, label, symmetric, scope)
            if closed:
                # 归一后的合作仍按方向、双方与事项分开，未命中时只保留原话。
                if not active.get(slot) or len(active[slot]) != 1:
                    continue
                for rel in active.pop(slot):
                    if all(source["id"] != paper.note.id for source in rel["sources"]):
                        rel["sources"].append(index.people.source(paper.note.id, rel["id"] == expand))
                    rel.update(
                        ended=day or paper.note.occurred.isoformat(),
                        end_documented=not bool(day),
                        end_label=raw,
                        end_source=paper.note.id,
                    )
                continue
            if active.get(slot):
                current = active[slot][-1]
                if not any(s["id"] == paper.note.id for s in current["sources"]):
                    current["sources"].append(
                        index.people.source(paper.note.id, current["id"] == expand)
                    )
                continue
            phrase = next(
                (part for part in re.split(r"[，,。；;！!\n]", line)
                 if (left, right, label, symmetric, closed) in edges(part, names)), line
            )
            rel = _item(index, paper, num, "relation", phrase, day, raw, expand)
            rel.update(
                left=left,
                right=right,
                label=label,
                relation_matter=scope,
                symmetric=symmetric,
                place=place_name,
                left_label=index.cards[left].name,
                right_label=SELF[right] if right in SELF else index.cards[right].name,
                reverse=label if symmetric else INVERSE.get(label),
                event_id=event,
                id="link." + digest([paper.root, num, left, right, label])[:32],
            )
            if rel["id"] == expand:
                rel["sources"] = [index.people.source(paper.note.id, True)]
            active[slot].append(rel)
            output[left].append(rel)
            if right not in SELF:
                output[right].append(rel)
    portrait_duties.reassigned(output, dated, index)
    for entries in output.values():
        entries.sort(key=sort_key, reverse=True)
        portrait_voices.claims(entries)
        latest = {}
        for r in entries:
            if r["kind"] != "person_info" or r["origin"] != "observed":
                continue
            if r["topic"] in ("工作地点", "生活背景") and r["place"]:
                first = latest.setdefault(r["topic"], r)
                if first["place"] != r["place"]:
                    if (
                        first["when"]
                        and r["when"]
                        and first["when"] > r["when"]
                        or re.search("搬|转|改|调到|迁", first["statement"])
                        and first["at"] > r["at"]
                    ):
                        r.update(historical=True)
                    else:
                        first["check"] = r["check"] = "地点记录不一致，请核对时间与原件"
    return output


def sort_key(item):
    """功能名：年月和自然日排序。适用条件：条目有记录时间。
    子功能：优先按原话日期排列，缺失时按记入时间。不适用条件：不补写未说明的日期。
    """
    return (item.get("when") or item["at"][:10], item["at"])
