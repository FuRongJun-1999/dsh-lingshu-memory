"""主包和工作台共用的函数说明字段。"""

import re

_FIELDS = ("功能名", "适用条件", "子功能", "不适用条件")
_MARKER = re.compile(r"(功能名|不适用条件|适用条件|子功能)\s*[：:]")


def incomplete_fields(text: str) -> list[str]:
    """功能名：找出缺失、重复或空白的函数说明字段。
    适用条件：已按源码语法取出当前定义的说明，允许中英文冒号或多行。
    子功能：按完整标签分段，分别查找适用和不适用条件，排除只有标点的说明。
    不适用条件：不负责定位定义，不推断说明与实际行为是否一致。
    """
    parts = _MARKER.split(text)
    names, values = parts[1::2], parts[2::2]
    return [
        name
        for name in _FIELDS
        if names.count(name) != 1
        or not any(c.isalnum() for c in values[names.index(name)])
    ]
