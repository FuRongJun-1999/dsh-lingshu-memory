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
    r"别提|不要提|不要主动|不想谈|别提醒|别说|不要提醒|停止联想|保持安静"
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
    line = normalize_label(text)
    if _QUIET.search(line):
        return ()
    return tuple(
        topic
        for topic, names in _CUES.items()
        if any(
            word in line
            and (
                topic != "雨天"
                or not re.search(r"(?:没|没有|不|不会|不是|并非)" + word, line)
            )
            for word in names
        )
    )
