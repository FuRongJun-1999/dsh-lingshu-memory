"""原话内部的说话人、事件状态和参与者。只处理有位置依据的片段。"""
from __future__ import annotations

import re

from . import portrait_voices as voices
from .portrait_names import NEGATIVE, find_names, supplement

CLAUSE = re.compile(r"[，,。；;！!\n]")
UNCLEAR = re.compile(r"不确定|未必|如果|假如|可能|是否|不一定|大概|疑似|存疑|传言|猜测|推测|也许|似乎|好像|或许|据称|据传|估计|貌似|听起来|我猜|看起来")
HEARSAY = re.compile(r"听说|听人说|听别人说|传闻|据说|据称|据传|转述|有人说|听闻|听到")
SELF_REPORT = re.compile(r"自述|告诉我|说自己|表示自己|本人说|说[他她]喜欢|我叫|(?:说|表示|称|提到)[，,：: ]+[他她我自]")
AI_VIEW = re.compile(r"(?:AI|灵枢|助手)(?:认为|觉得|推断|推测|判断)|我的推断|据此推测")
MY_VIEW = re.compile(r"我(?:一直)?(?:认为|觉得|感觉|猜|看来|眼里)|在我看来")
CONTEXT = re.compile(r"^(?:据说|听说|据称|据传|听闻|传闻|有人说|据我所知|我认为|我觉得|我猜|可能|似乎|也许|灵枢认为|灵枢推测|AI认为)$")
ANONYMOUS = re.compile(r"^(?:另一[个位名]|同[行伴]|其他|别人|有人|对方|旁人|路人|旁边|其余|同桌|他人|陌生人|在场者|小伙伴|另外|工作人员|同事|朋友|同行者|同行人|随行者|随行人员|一名|那位|一位)")
SWITCH = re.compile(r"^(?:后来|但|但是|而|不过|随后|接着|然后|改由|最终|实际|转由|改为|另由|已由|当时|这次|这时|由|换成|换作)+")
PERSONAL = re.compile(r"喜欢|喜爱|讨厌|爱吃|爱喝|不喝|偏好|擅长|过敏|说|告诉|认为|建议|觉得|负责|完成|交付|提交|答应|承诺")
GROUP = re.compile(r"(?:都|一起|共同|一同|全部|均|两人|大家|同样|同时|各自|和我|和他|和她)")
PAST = re.compile(r"已经|最终|后来|随后|终于|实际上|实际|如期|已|现已|之后|然后|后|并|但")
UNFINISHED = re.compile(r"(?:还没(?:有)?|尚未|未能|未|无法|不能|没能|并未|没有|未曾|不曾)(?:如期)?(?:完成|解决|交付|办完|送达|结清)")
BLOCKED = re.compile(r"(?:尚未|没(?:有|能)?|并[未不]|未能|未|拒绝|不能|不会|不曾|不再|非|不|无须|无需)(?:如期|实际|共同|和他|一起|明确|亲自|继续|再|正面|作出|正式|直接|共同参与|打算|计划|被|能|是|要){0,3}(?=取消|完成|延期|延期到|答应|约定|承诺|负责|推迟|作废|交付|参加|参与|出席|终止|共同|提出|担任|合作|一起|主导|协助|解决|安排|确认)")
FUTURE = re.compile(r"准备|计划|打算|预计|希望|有望|争取|即将|需要|拟|将|要|待|应|答应|约定|承诺|明天|下周")


def origin(text, note):
    """功能名：标记原话来源。适用条件：本人分句及直接相连的说话背景。
    子功能：区分转述、本人说法、讲述者观点和助手判断。不适用条件：存疑不抹掉原说话人，否定不自动视为转述。
    """
    if HEARSAY.search(text) or note.origin == "retold":
        return "third_party", "他人评价或转述"
    voice = voices.channel(text) if re.search(r"说|告诉|表示|写道|称|介绍|提到|转述", text) else None
    if voice:
        return (voice[0], "具名转述" if voice[0] == "third_party" else "本人自述")
    if AI_VIEW.search(text):
        return "inference", "AI 主观认知"
    if MY_VIEW.search(text):
        return "user", "讲述者评价"
    if SELF_REPORT.search(text) or re.search(r"说[，,：:]?[“「『\"][我他她]", text):
        return "self_report", "本人自述"
    if re.search(r"[^我](?:评价|觉得|认为|说他人)", text):
        return "third_party", "他人评价或转述"
    if UNCLEAR.search(text):
        return "third_party", "存疑线索"
    return "observed", "原件记载"


def progress(text, states):
    """功能名：提取同一件事先后的明示状态。适用条件：已按参与人、事件切分。
    子功能：保留延期后完成、取消后重开等顺序，分开预计、未完成和实际完成。不适用条件：不据推测变更任务状态。
    """
    steps = []
    for phrase in CLAUSE.split(text):
        if not phrase:
            continue
        if UNCLEAR.search(phrase) or re.search(r"打算取消|预计取消|计划取消", phrase):
            steps.append("待核对")
            continue
        found = []
        incomplete = list(UNFINISHED.finditer(phrase))
        blocked = {m.end() for m in BLOCKED.finditer(phrase)}
        for denial in incomplete:
            found.append((denial.start(), -2, "未完成"))
        for denial in BLOCKED.finditer(phrase):
            if not any(m.start() <= denial.start() < m.end() for m in incomplete):
                found.append((denial.start(), -1, "待核对"))
        for priority, (state, pattern) in enumerate(states):
            for hit in re.finditer(pattern, phrase):
                left = phrase[:hit.start()]
                if hit.start() in blocked:
                    continue
                if state == "已完成":
                    if any(m.start() <= hit.start() < m.end() for m in incomplete):
                        continue
                    context = PAST.split(left)[-1]
                    if FUTURE.search(context) or re.match(r"(?:将|要|拟|待|应)完成", hit[0]):
                        continue
                if state == "已计划" and any(phrase.startswith(prefix, hit.start()) for prefix in ("明天", "下周")):
                    if found or re.search(r"延期|约定|答应|推迟|商定|承诺|邀请|取消", phrase):
                        continue
                found.append((hit.start(), priority, state))
        for _, _, state in sorted(found):
            if not steps or steps[-1] != state:
                steps.append(state)
    return steps


def attributed(line, names, person):
    """功能名：分句跟踪本人原话。适用条件：一件经历可以有同场者、转述或多种分工。
    子功能：以原话位置判主语，沿用相邻引语背景，遇明确换人或匿名第三人即停。不适用条件：不通过代词猜多个人中指的是哪位。
    """
    context = ""
    focus = None
    single = len(set(names.values())) == 1
    for part in CLAUSE.split(line):
        part = part.strip()
        if not part:
            continue
        if CONTEXT.fullmatch(part):
            context = part
            focus = None
            continue
        hits = supplement(part, find_names(part), names)
        own = [m for m in hits if names.get(m.name) == person]
        if not hits:
            rest = SWITCH.sub("", part)
            if voices.switch_subject(rest) or ANONYMOUS.match(rest) or re.match(r"^(?:他们|她们|我们|我(?!觉得|认为|猜))", rest):
                context = ""
                focus = False
                continue
            if focus is False or (focus is None and not single):
                continue
            if re.match(r"^(?:他|她|自己|本人)", rest) and not single and not context:
                continue
            yield part, (context + "，" if context else "") + part, ""
            if not re.match(r"^(?:他|她|自己|本人|还|也|并)", rest):
                context = ""
            continue
        if not own:
            context = part if len(hits) == 1 and voices.SPEECH.fullmatch(part[hits[0].end:]) else ""
            focus = False
            continue
        if context and not (CONTEXT.fullmatch(context) and focus is None or voices.SPEECH.search(context)):
            context = ""
        # 明确再次点名、引述或两段动作时，切出对应原话，不拼接不同人的句子。
        selected = part
        roles = []
        if len(hits) > 1:
            tail = part[hits[-1].end:]
            if voices.AMBIGUOUS.search(part) and len({h.name for h in hits}) > 1:
                resolved = re.findall(r"(?:这里的|上文的|刚才的)?[“「]?([他她])[”」]?(?:指的是|是指|指|就是)([^，。；;！!？?\n]+)", line)
                if len(resolved) != 1 or names.get(resolved[0][1]) != person:
                    focus = False
                    context = ""
                    continue
                yield part, "转述，" + part, ""
                continue
            if voices.SELF.search(part):
                if hits[0] in own:
                    yield part, part, ""
                continue
            if voices.RELAY.fullmatch(part[hits[0].end:hits[1].start]):
                if hits[1] in own:
                    yield part[hits[1].start:], part, ""
                continue
            if PERSONAL.search(tail) and not GROUP.search(tail[:PERSONAL.search(tail).start()]):
                prefix = part[:hits[-1].start]
                if any(v.name == hits[-1].name for v in hits[:-1]) or PERSONAL.search(prefix):
                    selected = part[hits[-1].start:] if own[-1] == hits[-1] else prefix.rstrip("而但和与跟、时")
                elif re.match(r"(?:告诉|听|说|提到|转述|认为|觉得|看见|遇到|看到|遇见)", part[hits[0].end:]):
                    if own[-1] != hits[-1]:
                        continue
        for i, m in enumerate(hits):
            if m not in own:
                continue
            tail = part[m.end:hits[i + 1].start if i + 1 < len(hits) else None]
            roles.append(tail)
        focus = len(hits) == 1 or len({m.name for m in hits}) == 1
        attribution = (context + "，" if context else "") + selected
        yield selected, attribution, "、".join(roles)
        if focus and re.search(r"说|表示|告诉我|自述|称|认为|觉得|推断|猜", selected):
            context = selected
        elif not context or not CONTEXT.fullmatch(context):
            context = ""


def affirmative(tail, match):
    """功能名：检查动作是否成立。适用条件：已切出的本人分工。
    子功能：否定、推测与未发生的行为不入角色。不适用条件：不从一个未完成的动作推定其他动作的状态。
    """
    return not (NEGATIVE.search(tail[:match.start()]) or UNCLEAR.search(tail))
