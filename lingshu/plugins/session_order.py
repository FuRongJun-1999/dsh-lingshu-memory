"""仅在已指明场次的文本上读取序数。原件、检索词和其他顺序表达保持不变。"""

import re

from .matching import clean

_HAN = "一二三四五六七八九"
_NUMBER = str.maketrans(_HAN + "两", "1234567892")
SESSION = re.compile(r"第([一二三四五六七八九两1-9])场(?![馆地景所])次?")
NUMBERED = re.compile(r"[\d零一二三四五六七八九十两百千]场")
EXCLUDE = re.compile(r"不要|不查|不看|不是第|不含|非第|除外|排除|除了|别查|勿查|以外|之外|其他场|其它场|跳过|忽略|略过")


def number(word):
    """功能名：比较一至九的序数。适用条件：调用者已明确顺序语境。
    子功能：统一数字全半角、中文与口语两。不适用条件：数量、年月日和复合序数。
    """
    return clean(word).translate(_NUMBER)


def single(text):
    """功能名：确认唯一的场次。适用条件：一段已经规范化的文字。
    子功能：保留位置供核对前后活动描述。不适用条件：场地名、并列、范围以及排除请求。
    """
    hit = SESSION.search(text)
    if hit and len(NUMBERED.findall(text)) == 1 and not EXCLUDE.search(text):
        return hit
    return None
