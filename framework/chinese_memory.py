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
_QUIET = re.compile(
    r"(?:不要|不希望|不愿意|不想|不准|别|拒绝|无需|停止|禁止|请勿|避免|不用)"
    r"(?:你|再|继续|对我|主动|向我|自动|去|总是|任何|跟我){0,4}"
    r"(?:提|说|谈|讲|联想|回忆|听|聊|讨论|唤起|推送|引用|展示|显示|打扰)"
    r"|保持安静|暂时静默|闭嘴"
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
