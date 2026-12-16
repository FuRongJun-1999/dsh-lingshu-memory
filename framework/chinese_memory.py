"""A small Chinese question grammar. No inference of owner, dates, consent or polarity."""

import re

from framework.memory_view import Judgment, MemoryView, normalize_label

_DRINKS = {
    "拿铁": (
        "拿铁咖啡",
        "拿鐵咖啡",
        "拿铁",
        "拿鐵",
        "latte",
        "cafe latte",
        "caffè latte",
    ),
    "美式": ("美式咖啡", "美式", "americano"),
    "卡布奇诺": ("卡布奇诺", "cappuccino"),
    "咖啡": ("咖啡", "coffee"),
    "可乐": ("可乐", "可口可乐", "cola"),
    "奶茶": ("奶茶",),
}
_PARENT = {"拿铁": "咖啡", "美式": "咖啡", "卡布奇诺": "咖啡"}
_FIELDS = {
    "甜度": (
        "加不加糖",
        "要不要放糖",
        "要不要加糖",
        "要不要糖",
        "放不放糖",
        "要糖",
        "糖",
        "甜度",
        "需要糖",
        "加糖",
        "放糖",
        "不加糖",
        "无糖",
        "不放糖",
    ),
    "温度": ("温度", "加冰", "要不要加冰", "冰的", "热的", "不加冰", "去冰", "冷热"),
    "奶类": ("奶类", "奶种", "什么奶", "用什么奶"),
}
_OBJECT = {alias: k for k, names in _DRINKS.items() for alias in names}
_ATTRIBUTE = {alias: k for k, names in _FIELDS.items() for alias in names}


def _choices(mapping):
    return "|".join(map(re.escape, sorted(mapping, key=len, reverse=True)))


# Match the whole question. Unknown qualifiers must not be silently removed.
_QUESTION = re.compile(
    r"(?:请问|帮我查一下)?\s*(?:我(?:喝|的)?)?\s*"
    rf"(?P<object>{_choices(_OBJECT)})\s*(?:的|需要|是否|要|应该)?\s*"
    rf"(?P<attribute>{_choices(_ATTRIBUTE)})\s*(?:吗|呢|如何|怎样)?[?。!]?"
)
_CUES = {
    "雨天": ("下雨", "雨天", "暴雨", "下起了雨", "阵雨", "雨伞"),
    "重试": ("重试", "再发一次", "补发", "重新发送", "重发", "重新提交"),
    "回执": ("回执", "没收到确认", "签收", "确认单", "没回音"),
    "交付": ("交付", "交接", "递交", "发送报告"),
    "版本": ("版本", "修订", "旧版", "新版"),
}
# The object often sits between a refusal and the action (e.g. 别把回执说出来).
# A quiet request anywhere suppresses this turn. A negated event only removes its own cue.
_REFUSAL = re.compile(
    r"(?:不要(?!忘)|不希望|不愿意|不想|不准|不许|不需要|不应|不能|不得|不可以|不必|不再|"
    r"拒绝|无需|停止|暂停|关闭|取消|禁止|请勿|避免|不用|(?<![特分区识鉴辨类级性差告个离辞道诀])别(?!忘))"
)
_MENTION = re.compile(
    r"(?:提(?!交|高|升|前|炼|问)|说|谈|讲|联想|回忆|听|聊|讨论|唤起|推送|引用|展示|显示|"
    r"打扰|看见|看到|推荐|透露|转述|复述|转发|发给|告诉|公开|分享|对外|播报|通知|弹出)"
)
_QUIET = re.compile(
    r"(?:保持安静|暂时静默|请安静|闭嘴|静音|不讨论|不提醒|不提及|不唤起|不展示|不推荐|不推送|不打扰|不转述)"
    r"|(?:提醒|提示|推送|联想|通知|推荐)(?:先|都|暂时|给我){0,3}(?:关掉|停一下|停掉|关闭|取消|暂停|停止)"
)
_FRONTED = re.compile(
    r"(?:再|继续|主动|自动|先|你|直接|给我|随意|擅自|总是){0,4}(?:把|将)"
)
_NEGATED_RAIN = re.compile(
    r"(?:无|没|没有|不|不再|不会|不是|并非|未|不可能)(?:是|在|再|出现|遇到)?$"
)


def ask_chinese(view, text):
    """Answer a single attribute with its value and references, never an inferred yes/no."""
    if (
        type(view) is not MemoryView
        or type(text) is not str
        or not 0 < len(text) <= 240
    ):
        raise ValueError("INVALID_QUESTION")
    match = _QUESTION.fullmatch(normalize_label(text))
    if not match:
        return Judgment("clarify")
    entity = _OBJECT[match["object"]]
    attribute = _ATTRIBUTE[match["attribute"]]
    return view.resolve("fact", entity, attribute, parent=_PARENT.get(entity))


def topics_chinese(text):
    """Optional cues for an owner preview. Matching a topic never establishes an event."""
    if type(text) is not str or not 0 < len(text) <= 300:
        raise ValueError("INVALID_CUE_TEXT")
    line = "".join(normalize_label(text).split())
    if _QUIET.search(line):
        return ()
    for sentence in re.split(r"[。!?;.]", line):
        carry = False
        for clause in re.split(r"[,、:]+", sentence):
            if carry and _MENTION.search(clause):
                return ()
            refusal = _REFUSAL.search(clause)
            if refusal and _MENTION.search(clause, refusal.end()):
                return ()
            # Only an explicit 把/将 construction may continue across one soft pause.
            carry = bool(refusal and _FRONTED.match(clause, refusal.end()))
    return tuple(
        topic
        for topic, names in _CUES.items()
        if any(
            (topic != "雨天" or not _NEGATED_RAIN.search(line[: hit.start()]))
            and not line[: hit.start()].endswith(("不是", "并非"))
            for word in names
            for hit in re.finditer(re.escape(word), line)
        )
    )
