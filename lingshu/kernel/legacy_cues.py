"""从旧件提取有限检索线索。条件只收窄交付，重要度只在同等候选间分先后。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from unicodedata import normalize

from .filing_headers import HEADER, lines_of
from .legacy_header import content, parse_header
from .model import check, short
from .records import _day

_SLOTS = {"observation_position", "observation_tool", "existence_constraint", "weather"}
_MAX_TERMS = 64
# 原先 8192 字的前缀装不下 1024 个完整排除标题。长文超过此数仍为待核。
_MAX_EXCLUSIONS = 1024
# 0.12.1 mdcg.SYNONYM_GROUPS_WEIGHTED 中双方权重至少 0.8 的组。
# “检测”和“识别”等并不等价。只在明确标签上做一次弱联想，不进入主动调阅。
_RELATED = (
    ("视觉", "图像", "图片", "画面"),
    ("语义", "含义", "意思", "意义"),
    ("识别", "检测"),
    ("转换", "转化", "变换"),
    ("实验", "试验"),
    ("评测", "评估", "benchmark"),
    ("智能", "智能体"),
    ("语音", "声音", "音频"),
    ("对话", "聊天"),
)
_CAPTIONS = {"功能名": "function_name", "别名": "aliases", "同义词": "synonyms"}
_BOUNDARY = re.compile(r"#{1,6}\s*(生效条件|适用条件|不适用条件)\s*[:：]\s*(.+)")


def fold(value):
    """功能名：生成旧词项检索键。适用条件：已取到一条原话或一个检索词。
    子功能：兼容全角输入、大小写与首尾空白。不适用条件：规范化身份、路径或证据。
    """
    return normalize("NFKC", value).casefold().strip()


def _label(value):
    """功能名：筛选短词。适用条件：旧件的单个词项或条件值。
    子功能：只接受含文字或数字的单行短文本。不适用条件：把对象、表达式或编号指针展开成词。
    """
    if short(value, 128):
        term = fold(value)
        if len(term) <= 128 and any(ch.isalnum() for ch in term):
            return term
    return None


def _window(value):
    """功能名：解释旧条件的时间窗。适用条件：成对的 Unix 秒或毫秒。
    子功能：逐端折算，拒绝颠倒和不明确的时间。不适用条件：推断旧记录发生日或入库日。
    """
    if (
        type(value) is list
        and len(value) == 2
        and all(type(x) in (int, float) and 0 <= x < 10**14 for x in value)
    ):
        left, right = (x / 1000 if x >= 10**11 else x for x in value)
        if left <= right:
            return [left, right]
    return None


def _headings(raw, fm, terms):
    """功能名：读取旧件编目与适用边界。
    适用条件：可解码的旧件，正文可能包含围栏或引用。
    子功能：全篇查适用限制，只有前 8192 字内的完整标题能补充头部缺少的编目词。
    不适用条件：从叙述提取事实或把标题中的自然语言前提当作已满足。
    """
    if b"#" not in raw:
        return False, []
    body = content(raw)
    pending = False
    exclusions = []
    # 解析完整的行和围栏状态。即使限制行跨过编目上限，也不能放宽主动调阅。
    for line in lines_of(body):
        if line.startswith("#") and (restriction := _BOUNDARY.fullmatch(line)):
            pending = True
            if restriction[1] == "不适用条件":
                exclusions.append(restriction[2].strip())
                if len(exclusions) == _MAX_EXCLUSIONS:
                    break
    prefix = body if len(body) <= 8192 else body[:8192].rpartition("\n")[0]
    headings = {}
    for line in lines_of(prefix):
        if line.startswith("#") and (m := HEADER.fullmatch(line)) and m[1] in _CAPTIONS:
            headings.setdefault(_CAPTIONS[m[1]], set()).add(m[2].strip())
    for field, values in headings.items():
        if fm.get(field) or len(values) != 1:
            continue
        value = values.pop()
        words = [value] if field == "function_name" else re.split("[,，、]", value)
        if len(words) <= _MAX_TERMS:
            for word in words:
                if name := _label(word.strip()):
                    terms.setdefault(name, []).append(field)
    return pending, exclusions


def _related(terms):
    """功能名：补充旧词组的单跳联想。适用条件：原件明确登记了完整标签或功能名。
    子功能：剔除已有词项并固定顺序。不适用条件：改写人物、别名、观测条件或资格。
    """
    words = set()
    for group in _RELATED:
        if any(set(terms.get(word, ())) & {"tags", "function_name"} for word in group):
            words.update(group)
    return sorted(words.difference(terms))


def project(raw: bytes) -> dict:
    """功能名：抽取可重建的旧件检索目录。适用条件：已核对摘要和交付资格的旧原件。
    子功能：区分标签、别名、功能、条件和排除项，保留有效重要度，未知条件转人工复核。
    不适用条件：解释旧核验标记、跟随引用、读取作者或把高分变成授权。
    """
    fm = parse_header(raw)
    terms = {}
    for name in ("tags", "aliases", "synonyms", "function_name"):
        items = fm.get(name)
        if type(items) is str:
            items = [items]
        elif name == "function_name":
            continue
        if type(items) is list:
            for item in items[:_MAX_TERMS]:
                if term := _label(item):
                    terms.setdefault(term, []).append(name)
                    if name == "tags" and term.startswith("domain:"):
                        if domain := _label(term[7:].strip()):
                            terms.setdefault(domain, []).append("tags")
    heading_limit, exclusions = _headings(raw, fm, terms)
    conditions = fm.get("condition_space")
    pending = (conditions is not None and type(conditions) is not dict) or any(
        fm.get(key) not in (None, "", [], {})
        for key in (
            "condition",
            "condition_ref",
            "valid_from",
            "valid_until",
            "effective_from",
            "effective_until",
            "valid_since",
            "starts_at",
            "expires_at",
            "expire_at",
            "expiry",
            "validUntil",
            "deadline",
        )
    )
    pending |= heading_limit
    slots, window = {}, None
    if type(conditions) is dict:
        for name, value in conditions.items():
            if value is None or value == "":
                continue
            if name == "time_window":
                window = _window(value)
                pending |= window is None
                # 旧 nodefile 的全时窗哨兵没有观测日期要求，也不证明知识长期有效。
                if window == [0, 9_999_999_999]:
                    window = None
            elif name in _SLOTS and (label := _label(value)):
                slots[name] = label
                terms.setdefault(label, []).append("condition_space")
            else:
                pending = True
    negative = fm.get("non_applicable_conditions", [])
    if type(negative) is str:
        negative = [negative]
    excluded = [label for value in exclusions if (label := _label(value))]
    if type(negative) is list:
        pending |= len(negative) > _MAX_TERMS
        for item in negative[:_MAX_TERMS]:
            if term := _label(item):
                excluded.append(term)
            elif item:
                pending = True
    elif negative is not None:
        pending = True
    score = fm.get("importance")
    if type(score) not in (float, int) or not 0 <= score <= 1:
        score = None
    return dict(
        terms=terms,
        related=_related(terms),
        importance=score,
        slots=slots,
        window=window,
        excluded=excluded,
        pending=pending,
    )


def _word(ch):
    """功能名：识别西文词内边界。适用条件：已折叠的单个字符。
    子功能：保留字母、数字和下划线的完整性。不适用条件：中文分词或指代消解。
    """
    return ch.isascii() and (ch.isalnum() or ch == "_")


def contains(query, term):
    """功能名：在自然问句中定位完整旧词。适用条件：已折叠的单个词项。
    子功能：单字只整问匹配，避免从长编号内截取短号。不适用条件：将部分相似认成同义词。
    """
    if query == term:
        return True
    if len(term) < 2:
        return False
    i = query.find(term)
    while i >= 0:
        end = i + len(term)
        if not (i and _word(term[0]) and _word(query[i - 1])) and not (
            end < len(query) and _word(term[-1]) and _word(query[end])
        ):
            return True
        i = query.find(term, i + 1)
    return False


@dataclass(frozen=True, repr=False)
class Context:
    """与记录时间、使用目的及阅读资格分开的查询条件。"""

    query: str
    observation_position: str | None = None
    observation_tool: str | None = None
    observed_on: str | None = None

    def __post_init__(self):
        """功能名：检查旧知识适用条件。适用条件：宿主或用户明确给出筛选项。
        子功能：校验观测位置、工具和观测日，统一问句检索键。不适用条件：按查询词替用户推断环境。
        """
        for value in (self.observation_position, self.observation_tool):
            check(value is None or _label(value), "condition")
        if self.observed_on is not None:
            _day(self.observed_on)
        query = fold(self.query)
        check(len(query) <= 512, "condition")
        object.__setattr__(self, "query", query)

    def assess(self, projection):
        """功能名：判断原件条件与检索上下文。适用条件：受管旧件仍指向旧内容。
        子功能：排除明确不符和排除词命中，时间窗按 UTC 日求交，未解条件保留待核标记。
        不适用条件：由一次匹配肯定自然语言前提或把候选当作可执行指令。
        """
        slots = projection["slots"]
        unresolved = projection["pending"] or bool(projection["excluded"])
        for term in projection["excluded"]:
            if any(
                contains(value, term)
                for value in (
                    self.query,
                    fold(self.observation_position or ""),
                    fold(self.observation_tool or ""),
                )
            ):
                return None
        for name, value in slots.items():
            given = getattr(self, name, None)
            if given is None:
                unresolved = True
            elif fold(given) != value:
                return None
        window = projection["window"]
        if window:
            if self.observed_on is None:
                unresolved = True
            else:
                day = (
                    date.fromisoformat(self.observed_on) - date(1970, 1, 1)
                ).days * 86400
                if day > window[1] or day + 86400 <= window[0]:
                    return None
        if unresolved:
            return "needs_review"
        return "compatible" if slots or window else "unspecified"

    def match(self, projection):
        """功能名：说明候选来自哪些字段。适用条件：通过当前读者和版本检查的旧件。
        子功能：区分整问与句中命中，只返回字段类型、待核状态与旧分值。不适用条件：披露原始头、提取权限或改变核验状态。
        """
        state = self.assess(projection)
        if state is None:
            return None
        terms = projection["terms"]
        matched = {
            field
            for term in terms
            if contains(self.query, term)
            for field in terms[term]
        }
        if not matched and any(contains(self.query, t) for t in projection["related"]):
            matched.add("related")
        return dict(
            fields=sorted(matched),
            conditions=state,
            importance=projection["importance"],
            exact=self.query in terms,
            use="reference_only",
        )
