"""出行分支的窄规则。将票价、购买、请客和随行决定分别保留为原话支持的说法。"""

import re
from dataclasses import dataclass
from itertools import groupby

from .changes import _MENTION, _OPT_OUT
from .event_clues import _CONDITIONAL
from .matching import clean

GROUPS = {
    "transport": ("ride", "fare"),
    "tickets": ("order", "price", "offer"),
    "company": ("bring",),
}
_QUERIES = {
    "transport": re.compile(r"拼车|打车|顺风车|车费|路费|怎么去|交通"),
    "tickets": re.compile(r"票价|门票|买票|购票|退票|票钱|谁请|请客|票买|票退|票多少"),
    "company": re.compile(
        r"带不带|带上|带去|带谁|同行|随行|跟谁|是否带|带.{1,8}(?:吗|么|去|不)"
    ),
}
_SIGN = re.compile(r"拼车|顺风车|车费|路费|票价|门票|买票|购票|退票|带")
_UNSAFE = re.compile(
    r"计划|打算|似乎|暂定|没定|未定|没决定|不确定|尚未确定|待核|待查|有误|假的|不实|传言|猜|要不要|是否|别当真|"
    r"想买|准备|考虑|建议|还在想|上次|上回|那次|以前|去年|原先|(?:吧|吗|呢)[。!\s]*$"
)
_DENIAL = re.compile(
    r"(?:不|未|没|否认|并非|别|勿|无需|禁止).{0,6}(?:取消|作废|退|更正|改|请|平摊|均摊|对半分|约好|定好|确定|确认|决定|安排|一起|说好)"
)
_AMOUNT = r"(?:[0-9]{1,6}(?:\.[0-9]{1,2})?|[零〇一二两三四五六七八九十百千万]{1,10})(?:元|块钱|块)"
_PRICE = re.compile(
    r"(?:门票|票价)(?:每张|一张|单价|价格|现在|改为|改成了?|改到|更正为|其实|是|为|要|只要|[: ]){0,4}("
    + _AMOUNT
    + r")(?:每张|一张|/张)?"
)
_OFFER = re.compile(
    r"(?:我|她|他|对方|[\u4e00-\u9fff]{2,4})(?:来)?请(?:客|了|门票|$|[ (])"
)
_OFFER_NEXT = re.compile(
    r"^(?:[\u4e00-\u9fff]{1,5}说)?(?:我|她|他|对方)(?:来)?请(?:客|了)?$"
)
_BRING_NO = re.compile(
    r"(?:^|[ ，,。:])([\u4e00-\u9fff]{1,8}?)(?:就|决定|这次|还是)?不带(?:了|去|$)"
)
_BRING = re.compile(
    r"(?:(?:我|决定|不)带(?:上|着)?|带上|带着)([\u4e00-\u9fff]{1,8}?)(?:了|去|一起|同行|$|[ (])"
)
_REVISION = re.compile(r"改成|改为|改到|更正|纠正|说错|最终决定|重新|还是决定")
_ORDER_TRANSITIONS = {
    ("unbought", "purchased"),
    ("purchased", "refunded"),
    ("unbought", "refunded"),
    ("arranged", "cancelled"),
    ("arranged", "changed"),
    ("changed", "cancelled"),
}


@dataclass(frozen=True)
class Clue:
    field: str
    value: str
    status: str
    revised: bool
    start: int
    end: int


def select(question):
    """功能名：按问题限制出行分支。
    适用条件：持有人提出具体查证问题，或留空查看全图。
    子功能：同一问题可选多组，未命中返回空选区。
    不适用条件：不把未知问法当作查看全部的许可。
    """
    if question is None:
        return tuple(GROUPS)
    return tuple(k for k, p in _QUERIES.items() if p.search(clean(question)))


def _transport(s):
    """功能名：分辨同行交通与费用安排。
    适用条件：同一短句有拼车、顺风车或车费明示。
    子功能：分开约车、变更、取消及分摊说法。
    不适用条件：不把分摊建议计为付款，不推断实际乘车。
    """
    if re.search(
        r"不是|并非|没能|没法|未能|取消失败|取消不了|想要|再说|失败|能否|说不准|[出付]不|承担不|不成|不起",
        s,
    ):
        return
    if re.search(r"拼车|顺风车", s):
        if re.search(
            r"取消(?:了)?(?:拼车|顺风车)|(?:拼车|顺风车)(?:已|已经)?取消|不拼车了", s
        ):
            yield "ride", "cancelled"
        elif re.search(r"(?:拼车|顺风车)(?:时间)?(?:改到|改为|改成|提前|推迟|延期)", s):
            yield "ride", "changed"
        elif re.search(
            r"(?:约了|约好|说好|定好|确认|确定|决定|安排了|一起)(?:了|要)?(?:拼车|顺风车)|(?:拼车|顺风车)(?:已|已经)?(?:约好|定好|确认)",
            s,
        ):
            yield "ride", "arranged"
    if re.search(r"车费|路费", s):
        if re.search(r"对半分|平摊|均摊|各付一半|各出一半|aa制", s):
            yield "fare", "split"
        elif re.search(r"(?:车费|路费)(?:由)?(?:我|他|她)(?:来)?(?:出|付|承担)", s):
            yield "fare", "offered"


def _tickets(s):
    """功能名：核对票务的不同阶段。
    适用条件：短句明确指向门票或票价。
    子功能：将报价、请客意愿、买票和退票分别提取，保留中文金额字面。
    不适用条件：口头请客不是付款凭证，退票申请不证明退款到账。
    """
    if "车票" in s or "机票" in s or not re.search(r"门票|票价|买票|购票|退票", s):
        return
    if not re.search(
        r"车费|路费|总计|合计|一共|大约|预计|估计|大概|左右|起|上下|最低|最高|不是|并非|原价|原来|之前|以前|曾经|过去|说错了|[~至]",
        s,
    ):
        prices = _PRICE.findall(s)
        if len(prices) == 1 and len(re.findall(_AMOUNT, s)) == 1:
            yield "price", prices[0], "quoted"
    if (
        "门票" in s
        and _OFFER.search(s)
        and not re.search(r"请问|请假|申请|邀请|请教|请你|请大家|谁请", s)
    ):
        yield "offer", "提到请客", "offered"
    if re.search(
        r"说|转述|提醒|想|要去|申请|等待|待退|正在|失败|不|别|没能|并非|否认|能否|要买|会买|应该|提醒|再买|谁|之前|以前|原来",
        s,
    ):
        return
    if re.search(r"没|未", s) and re.search(r"后来|结果|终于|但|又|最终|接着", s):
        return
    if re.search(
        r"门票(?:还)?(?:没有|没|尚未|未)(?:买|购)|(?:没有|没|未)(?:买|购)(?:好|到)?(?:门)?票",
        s,
    ):
        yield "order", "未购票", "unbought"
    elif re.search(r"没|未|尚|打算|并非", s):
        return
    elif re.search(
        r"门票(?:已|已经)?退(?:了|掉|完|回)|已(?:经)?退票|退票成功|退了门票|门票买了又退了",
        s,
    ):
        yield "order", "已退票", "refunded"
    elif "退" not in s and re.search(
        r"门票(?:(?:今天|昨天|前天)(?:早上|上午|下午|晚上)?)?(?:已|已经)?(?:买好|买了|买到|购入|购得|已买|已购)|门票已经(?:买|购)|(?:已|已经)(?:买票|购票)|买(?:了|好|到)[\u4e00-\u9fff]{0,8}?门票|(?:购|买)票成功",
        s,
    ):
        yield "order", "已购票", "purchased"


def _company(s):
    """功能名：识别明确的随行选择。
    适用条件：单个称呼与带上或不带的决定同时出现。
    子功能：保留原话称呼，拒绝多对象和猜测。
    不适用条件：不认证联系人、不推断物种，不把选择当作已经出席。
    """
    if re.search(
        r"带不带|要带|说|建议|别带|不能带|不让带|不准带|禁止带|忘了|没|尚未|不想|不打算|愿意|犹豫|想带|一定带|不是|只带|带来|顺带|携带|带宽|能带|可以带|不要带|带上了|[、及]",
        s,
    ):
        return
    if s.count("带") != 1 or re.search(r"不(?!带).{0,8}带|想要带|试试带|是否能", s):
        return
    m = _BRING_NO.search(s)
    if not m:
        m = _BRING.search(s)
    if (
        m
        and m[1] not in ("我", "他", "她", "它", "这次", "就", "决定", "了", "去")
        and not re.search(
            r"和|与|去|带|还是|的|这次|展|活动|决定|觉得|约好|谁|不", m[1]
        )
    ):
        yield "bring", m[1], "leave" if "不带" in s else "bring"


def extract(body, groups):
    """功能名：为每项说法保留可核对的原文区间。
    适用条件：输入是已获准、已关联的单条本人原话和要求查看的分支。
    子功能：在原始字符上分句，规范化仅用于识别；先排除拒记、假设和疑问，再逐项识别。
    不适用条件：不将连续句自动解释为因果关系，不补写未说明的金额或人员身份。
    """
    plain = clean(body)
    if (
        not _SIGN.search(plain)
        or _OPT_OUT.search(plain)
        or _CONDITIONAL.search(plain)
        or _MENTION.search(plain)
    ):
        return []
    clues = []
    previous = None
    for piece in re.finditer(r"[^,，。；;！!\r\n]+", body):
        prior = previous
        previous = None
        s = clean(piece[0])
        if not s or _UNSAFE.search(s) or _DENIAL.search(s):
            continue
        revised = bool(_REVISION.search(s))

        def add(field, value, status, *, revised=revised, piece=piece):
            """功能名：记录说法及原文位置。
            适用条件：已识别一条单独的子项。
            子功能：用原文字符的半开区间定位，保留是否明确更正。
            不适用条件：不以规范化字符串位置代替原件下标。
            """
            clues.append(
                Clue(field, value, status, revised, piece.start(), piece.end())
            )

        if "transport" in groups:
            for field, state in _transport(s):
                add(
                    field,
                    {
                        "cancelled": "取消拼车",
                        "changed": "拼车有调整",
                        "arranged": "约好拼车",
                        "split": "分摊车费",
                        "offered": "提到承担费用",
                    }[state],
                    state,
                )
        if "tickets" in groups:
            for fact in _tickets(s):
                add(*fact)
            if (
                prior is not None
                and body[prior.end() : piece.start()].strip() in (",", "，")
                and _OFFER_NEXT.fullmatch(s)
            ):
                clues.append(
                    Clue(
                        "offer",
                        "提到请客",
                        "offered",
                        revised,
                        prior.start(),
                        piece.end(),
                    )
                )
            if "门票" in s and not re.search(
                r"车费|路费|不|未|没|请|车票|机票|付|退|申请|餐", s
            ):
                previous = piece
        if "company" in groups:
            for fact in _company(s):
                add(*fact)
    if any(c.field == "ride" and c.status == "arranged" for c in clues) and re.search(
        r"(?:后来|最后|实际|但|结果|不过|又|还是).{0,6}(?:没|未|不)(?:有)?(?:约好|定好|约成|拼成|确认|决定)",
        plain,
    ):
        clues = [c for c in clues if c.field != "ride" or c.status != "arranged"]
    return clues


def resolve(rows):
    """功能名：复算一个分支字段的当前说法。
    适用条件：输入只包含同一活动、同一字段和同一对象的可读证据。
    子功能：按发生时刻分组，只有明确更正或允许的单向进展才能替换旧值，保留历史证据。
    不适用条件：不能按编号裁决同刻冲突，待核线索不得参与表决。
    """
    rows = sorted(rows, key=lambda r: (r["at"], r["id"], r["start"]))
    current = []
    for _, group in groupby(rows, key=lambda r: r["at"]):
        batch = list(group)
        values = {(r["status"], r["value"]) for r in batch}
        before = {(r["status"], r["value"]) for r in current}
        if len(values) == 1 and (
            any(r["revised"] for r in batch)
            or len(before) == 1
            and (current[0]["status"], batch[0]["status"]) in _ORDER_TRANSITIONS
        ):
            current = []
        current.extend(batch)
    mixed = len({(r["status"], r["value"]) for r in current}) > 1
    return {
        "status": "conflict" if mixed else current[0]["status"],
        "value": None if mixed else current[0]["value"],
        "sources": list(dict.fromkeys(r["id"] for r in current)),
        "history": rows,
    }
