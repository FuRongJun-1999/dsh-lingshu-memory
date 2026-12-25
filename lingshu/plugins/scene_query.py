"""按同一段原话里的多个线索找候选，不能借此确认事实。"""

import re

from .turn_signals import Lexicon

_WORDS = Lexicon()
_BREAK = re.compile(r"[\s，,、]+")
_SENTENCE = re.compile(r"[。！？!?；;\r\n]")
_SPAN = 200


class SceneQuery:
    """只解析已经显式请求查询日记的短语，沿用现有话题词表。"""

    def __init__(self, query):
        """功能名：拆出必要词。适用条件：字面查找落空。
        子功能：保留非同义词部分，按最长词拆出话题和其他对象，限制查询规模。
        不适用条件：丢掉单字限定、跨句拼接、任意分词或改写原文。"""
        words = []
        for fragment in _BREAK.split(query.casefold()):
            start = 0
            for found in _WORDS.pattern.finditer(fragment):
                if found.start() > start:
                    words.append(fragment[start : found.start()])
                words.append(_WORDS.names[found[0]])
                start = found.end()
            if start < len(fragment):
                words.append(fragment[start:])
        self.patterns = []
        self.anchor = ""
        if not 1 <= len(words) <= 6 or any(len(w) < 2 for w in words):
            return
        for word in words:
            forms = {a for a, term in _WORDS.names.items() if term == word}
            if not forms and len(word) > len(self.anchor):
                self.anchor = word
            forms.add(word)
            self.patterns.append(
                re.compile(
                    "|".join(map(re.escape, sorted(forms, key=lambda a: (-len(a), a))))
                )
            )
        if len(words) == 1 and self.anchor:
            self.patterns.clear()

    def locate(self, body):
        """功能名：定位组合证据。适用条件：原话或其折叠副本。
        子功能：同句内按顺序找全各个短语，返回首词位置，未齐返回负数。
        不适用条件：用近邻替代缺失的必要条件或推出因果。"""
        if not self.patterns:
            return -1
        for first in self.patterns[0].finditer(body):
            start, pos = first.span()
            end = start + _SPAN
            for other in self.patterns[1:]:
                match = other.search(body, pos, end)
                if not match:
                    break
                pos = match.end()
            else:
                if not _SENTENCE.search(body, start, pos):
                    return start
        return -1
