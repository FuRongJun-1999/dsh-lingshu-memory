"""明确逐项询问时核对原件线索。只判断交付里能否指到对应项，不解释或改变检索排序。"""
from __future__ import annotations

from dataclasses import dataclass
import re

from ..kernel.model import check
from ..kernel.ledger import canonical, digest

_SUBJECT = r"[\u3400-\u9fffA-Za-z0-9·]{2,16}"
_EXPLICIT = re.compile(r"^(?:请|麻烦)?(?:你)?(?:帮我|替我)?(?:在记忆里|从记忆中)?"
                       r"(?:查一下|查查|查询|查找|查一查|查下|检索|核对一下|核对|查|找一下|找找)"
                       r"(?:记忆里|关于)?\s*(.+?)[。？?！!]*$")
_NAMES = re.compile(r"、|以及|还有|[和与及跟,，]")
_MEAL = re.compile(r"(.+?)(?:在)?(?:吃|喝|点|订)(.{1,20}?)(?:时|的|各自|各|分别|有|什么|哪些|要注意|有没有)*"
                   r"(口味|忌口|饮食偏好|偏好|喜好)")
_GENERAL = re.compile(r"(.+?)(?:各自|各|分别|两人|两位|二人)?(?:的|有什么|有哪些|有何)"
                      r"([\u3400-\u9fffA-Za-z0-9]{2,12})")
_LIMIT = re.compile(r"跳过|禁止|不用查|不查|别查|不要查|不再查|不补查|无需补|只(?:看|查|要|给|返回|限|在|用)|"
                    r"仅|最多|至多|前[一二三四五六七八九十百\d]+[项条个份页]|限[于制]|"
                    r"不[要用必].{0,6}(?:联想|记忆|查|找)|\b(?:skip|only|never|limit|top\s*\d+)\b", re.I)
_UNCERTAIN = re.compile(r"没有(?:记录|记载|说明|写|提|提到)|未(?:记录|说明|写|知|确认|提|核实)|不(?:清楚|知道|确定|详)|"
                        r"没(?:有)?记|不代表|待核对|无法确定|据说|听说|可能|猜测|[?？]")
_FLAVOUR = re.compile(r"忌口|不吃|不喝|不[能可]吃|口味(?:是|为|偏)|不喜欢|喜[欢爱]|不放|"
                        r"(?:多|少|别|要|不)放|不要(?:加|放)?[\u3400-\u9fff]|照常|免辣|去辣|微辣|偏[咸淡甜辣酸]|偏爱")
_FOOD = {"口味","忌口","饮食偏好","口味偏好"}
_WORD = re.compile(r"[\u3400-\u9fffA-Za-z0-9· ]{1,24}")


@dataclass(frozen=True)
class Ask:
    """本轮主动查的对象、要核对的内容和共有条件。"""
    subjects: tuple[str,...]
    topic: str
    context: str

    def signature(self):
        """功能名：同一轮去重。适用条件：接入能标识用户输入轮次。
        子功能：只保留对象与主题的摘要。不适用条件：不保存输入、原件或对话，不用于身份确认。
        """
        return digest([sorted(self.subjects),self.topic,self.context])

    def hit(self, item, who):
        """功能名：核对每一项是否有直接相关的原件线索。适用条件：已有通过读权、范围和当前有效性检查的结果。
        子功能：逐字对应对象和同段内容，排除转述、同题歧义与明确无记录的说法。不适用条件：不能证明原话为真。
        """
        if (item.get("needs_check") or item.get("channel","raw")!="raw" or item.get("basis")
                or item["use"] not in ("ready","incomplete")):
            return False
        title=item["title"]
        for part in re.split(r"[。！!\n；;]",item["content"]):
            line=title+" "+part
            if not part.strip() or who not in line or self.context not in line or _UNCERTAIN.search(part):
                continue
            if any(other!=who and other in line for other in self.subjects):
                continue
            if self.topic in _FOOD or self.context and self.topic in ("偏好","喜好"):
                if _FLAVOUR.search(part) and not re.search(r"(?:不要|不用|不放|别放)(?:餐具|纸袋|筷子|餐券|纸巾)",part):
                    return True
            elif self.topic in part or self.topic in title and who in title:
                return True
        return False

    def matches(self, rows):
        """功能名：逐项保留一条线索来源。适用条件：已筛选的原件集合。
        子功能：按原顺序匹配，区分同音异字。不适用条件：不把关联主题当人物或替用户作推断。
        """
        found={}
        for row in rows:
            for who in self.subjects:
                if who not in found and self.hit(row,who):
                    found[who]=row["id"]
        return found


def constrained(cue):
    """功能名：识别明确要求限定范围的查询。适用条件：自动处理当前一条输入前。
    子功能：数量、仅查指定位置和主动跳过不作无范围联想。不适用条件：不替客户端设置跨查或访问条件。
    """
    return bool(_LIMIT.search(cue) and re.search(r"查|找|搜|核对|看|检索|记忆|联想|recall|search",cue,re.I))


def asked(query, details=None):
    """功能名：识别主动查询中的逐项要求。适用条件：单一明确问句或助手转述的有界核对清单。
    子功能：限定同一主题、原问题中的对象，尊重明确数量、跳过或限制。不适用条件：不为闲聊、粘贴资料或含混对象追加查询。
    """
    if not isinstance(query,str) or not 1<=len(query)<=256 or _LIMIT.search(query):
        return None
    if details is not None:
        check(type(details) is dict and {"subjects","topic"}<=details.keys()<=
              {"subjects","topic","context"} and type(details["subjects"]) is list, "arguments")
        subjects,topic,context=details["subjects"],details["topic"],details.get("context","")
        check(2<=len(subjects)<=6 and all(isinstance(s,str) and _WORD.fullmatch(s)
              and len(s.strip())>=2 and s==s.strip() and s in query for s in subjects)
              and len(set(subjects))==len(subjects) and isinstance(topic,str) and
              _WORD.fullmatch(topic) and topic.strip() and isinstance(context,str) and
              (not context or _WORD.fullmatch(context) and context in query),"arguments")
        return Ask(tuple(subjects),topic,context)
    explicit=_EXPLICIT.fullmatch(query.strip())
    if not explicit:
        return None
    meal=_MEAL.fullmatch(explicit[1])
    general=_GENERAL.fullmatch(explicit[1]) if not meal else None
    if meal:
        names,context,topic=meal.groups()
    elif general:
        names,topic=general.groups()
        context=""
    else:
        return None
    subjects=_NAMES.split(names)
    if not 2<=len(subjects)<=6 or len(set(subjects))!=len(subjects) or any(
        not re.fullmatch(_SUBJECT,x) for x in subjects
    ):
        return None
    return Ask(tuple(subjects),topic,context)


def complete(ask,first,search,fit,*,prior=None):
    """功能名：合并同一次明确查询的原件。适用条件：首查已在当前读者、权限与事项内完成。
    子功能：所有缺项共用一次追加检索，只加入确有对应证据的原件，保留原条目顺序和响应边界。
    不适用条件：不自动扩大范围，不绕过停用、争议或原请求的限制，不承诺穷尽。
    """
    initial=first["items"]
    seen=ask.matches(initial)
    absent=[s for s in ask.subjects if s not in seen]
    additions=[]
    previous=prior==ask.signature()
    if absent and not previous:
        phrase=" ".join([*absent,ask.topic])
        scanned=search(phrase)
        for row in scanned:
            if row["id"] in seen.values():
                continue
            for name in absent:
                if name not in seen and ask.hit(row,name):
                    seen[name]=row["id"]
                    additions.append(row)
                    break
    # 保留原件的相对次序。仅在原预算放不下整份材料时先舍去不对应问题的线索。
    rows=[*initial,*additions]
    while True:
        matches=ask.matches(rows)
        missing=[s for s in ask.subjects if s not in matches]
        info=dict(queries=int(bool(absent) and not previous),topic=ask.topic,requested=absent,missing=missing,sources=matches)
        if previous:
            info['already_checked']=True
        packet=fit(rows,info,len(rows)<len(initial)+len(additions))
        if packet is not None:
            return packet
        if not rows:
            return first
        index=next((i for i in reversed(range(len(rows))) if rows[i]["id"] not in matches.values()),len(rows)-1)
        rows.pop(index)


def summary(info):
    """功能名：提示补查边界。适用条件：已形成当前交付清单。
    子功能：只说明是否补过以及是否仍有缺项。不适用条件：不把命中作为事实核准。
    """
    return ("已按原范围补查一次，本轮请勿再补查。" if info["queries"] or info.get("already_checked") else "首查已有各项线索，无需补查。")+(
        "仍缺对应原件，请逐项说明暂未查到。其他相关记录不能代替缺项。" if info["missing"] else "请按来源逐项核实，不要混淆同名或同音的人。")


def fit_text(packet, maximum):
    """功能名：按最终响应字节核对上限。适用条件：有补查说明的正文响应。
    子功能：核算完整回执和原件开销。不适用条件：不截断正文。
    """
    return packet if len(canonical(packet).encode("utf-8"))<=maximum else None
