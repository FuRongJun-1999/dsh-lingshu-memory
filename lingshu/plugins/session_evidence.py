"""核对已授权候选的活动、地区、场次及变化。只给本轮交付加说明，不修改原件。"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta

from .matching import clean
from .session_order import EXCLUDE, NUMBERED, SESSION, number, single

_BREAK = re.compile(r"[,，。.!?;！？；\n]")
_STOP = re.compile(r"取消|作废|撤销|撤消|撤回|停办|失效|无效")
_PAUSE = re.compile(r"停赛|暂停|中止|中断")
_END = re.compile(r"终止|结束|完赛|散场|已完成|闭幕|已落幕")
_MOVE = re.compile(r"推迟|延期|改期|延后|改到|改至|改在|改为")
_RESUME = re.compile(r"恢复(?:进行|举办|举行|正常)?|重新(?:开始|举行|举办|开放)|复赛|重启")
_CONTINUE = re.compile(r"照常|按原计划|正常(?:进行|举行|举办)|正在进行|已经?开始|开赛了|进行中")
_UNSURE = re.compile(r"听说|传闻|据说|传言|网传|可能|或许|未确定|未确认|尚待|待定|似乎|疑似|预计|拟取消|是否|要是|如果|假如|万一|[?吗？]")
_LIMIT = re.compile(r"(?:并|并没)?(?:没有|没|并未|并非|不会|不再|不曾|未曾|从未|尚未|还未|未|不|无须|无需)(?:被|正式|宣布|再|会|要|予以|决定|确定|已经|已|暂停)*$")
_CHANGE = ((_STOP, "已取消"), (_PAUSE, "已暂停"), (_END, "已结束"),
           (_MOVE, "已改期"), (_RESUME, "已恢复"), (_CONTINUE, "正常进行"))
_WHEN = re.compile(
    r"(?:\d{4}(?:年|-))?\d{1,2}(?:月|-)\d{1,2}[日号]?|"
    r"(?:上|下|本|这)?(?:周|星期|礼拜)[一二三四五六日天末]|(?:[昨今明后前]天|[今昨明][早晚])|"
    r"(?:上午|下午|早上|晚上|中午|傍晚)?[一二三四五六七八九十两\d]{1,3}(?:点半?|时|:\d{2})"
)
_DATE = re.compile(r"(?:(\d{4})(?:年|-))?(\d{1,2})(?:月|-)(\d{1,2})[日号]?")
_MONTH = re.compile(r"^(?:(?:\d{4}年)?\d{1,2}月(?:\d{1,2}[日号])?|\d{4}-\d\d-\d\d)")
_PREFIX = re.compile(
    r"^(?:(?:我想|我打算|我要|我准备|帮我|请|麻烦|给我|一下|查一下|查询|查|找一下|找|看看|"
    r"想问|问|参加|关于|想知道|我还记得|记得|还记得|听说|据说|传闻|是否|说明|回顾|总结|之前|"
    r"过去|以前|上次|当时|历史|现在|最新|目前|明天|今天|昨天|下周[一二三四五六日天]?|的|下)\s*)+"
)
_SUFFIX = re.compile(
    r"的|吗|呢|在(?:哪|何|[东南西北]|[一二三四五六七八九\d])|[到去]?哪|如何|有没|有没有|什么|是否|还(?:会|开|办)|"
    r"怎么|为何|为什么|因|历史|过程|回顾|状态|最新|当前|变化|之前|原定|据说|听说|可能|已|并|尚未|没有|未|不会|被|将|"
    r"取消|撤[消销回]|作废|停办|中止|停赛|终止|暂停|暂时|推迟|改期|延期|改在|改到|延后|完赛|结束|"
    r"照常|正常|按原计划|重新|恢复|开赛了|正在|进行中|开始了|今天|明天|昨天|上周|下周|周[一二三四五六日天]|"
    r"安排|入口|地点|地址|时间|详情|集合|报到|签到|碰头|需要|请带|提醒|通知|[东西南北]门|[，,。?？:：!；;]"
)
_ACTIVITY = re.compile(r"([\w]{1,32}(?:赛|展|课|会|营|坊|班|讲座|活动|演出|典礼|聚餐|考试|演练|比赛|表演|训练|跑))(?=已经|已|被|将|临时|推迟|停办|停赛|取消|恢复|终止|延期|结束|改期|中止)")
_INTENTS = (
    ("回顾", re.compile("回顾|全过程|整个过程|来龙去脉|时间线|历程|流程变化")),
    ("原因", re.compile("为何|为什么|原因|怎么会|因何")),
    ("历史", re.compile("过去|上次|以前|历史|之前|当时|原来|原定|曾经|回忆|昨天")),
    ("状态", re.compile("是否|状态|怎么了|有没|还办|还开|取消|改期|推迟|延期|中止|终止|停赛|停办|恢复|结束")),
)
_CLOSED = frozenset(("已取消", "已暂停", "已结束", "原时间失效", "待核对", "日期已过"))


@dataclass(frozen=True)
class Event:
    region: str
    activity: str
    ordinal: str
    stamp: str = ""
    combined: str = ""


@dataclass(frozen=True)
class Finding:
    event: Event
    state: str = ""
    when: str = ""
    denied: bool = False


def request(query):
    """功能名：提取明确的单场问题。适用条件：已交付查阅入口的字面问题。
    子功能：保留活动、地区、场次、时间和查询目的。不适用条件：数量、编号、排除、并列和范围。
    """
    text = clean(query)
    match = single(text)
    if not match or text.count("第") != 1:
        return None, ""
    intent = next((key for key, pattern in _INTENTS if pattern.search(text)), "当前")
    return _event(text, match), intent


def _event(text, match):
    """功能名：分离活动与序数两侧的字样。适用条件：单场分句或单场问句。
    子功能：保留月份限定，支持活动在序数之前。不适用条件：不猜地区边界，不替换活动别名。
    """
    left = _PREFIX.sub("", text[:match.start()].strip(" ,、:")).strip()
    stamp = _MONTH.match(left)
    if stamp:
        left = left[stamp.end():].lstrip(" 的")
    right = _SUFFIX.split(text[match.end():].lstrip(), 1)[0].strip()
    when = _WHEN.search(right)
    if when:
        right = re.sub(r"(?:将于|计划于|在|于)$", "", right[:when.start()])
    combined = ""
    if left and not right:
        if "的" in left:
            left, right = left.rsplit("的", 1)
        else:
            combined, left = left, ""
    return Event(left, right, number(match[1]), stamp[0] if stamp else "", combined)


def _expired(when, spoken, today):
    """功能名：按原话日期比较明确的过去时间。适用条件：有保存或资料标注日。
    子功能：处理年月日与相对天数。不适用条件：不依据保存时间单独判定活动已经举行。
    """
    match = _DATE.search(when)
    if match:
        try:
            return date(int(match[1] or spoken.year), int(match[2]), int(match[3])) < today
        except ValueError:
            return None
    for word, days in (("昨天", -1), ("前天", -2), ("今天", 0), ("明天", 1), ("后天", 2)):
        if word in when:
            return (today - spoken).days > days
    return False


def _status(text, spoken, today, event):
    """功能名：按分句核对活动变化。适用条件：已经按场次分离的原件。
    子功能：仅在有新时间时采用改期，保留否定及传闻的区别。不适用条件：不对外认证活动真实状态。
    """
    state, when, denied = "", "", False
    previous = ""
    for clause in _BREAK.split(text):
        if not clause:
            continue
        # 邻场已在上层分开。同一段的其他活动也不能撤销或恢复当前活动。
        name = _ACTIVITY.search(clause)
        if not SESSION.search(clause) and name and not (
            name[1] in ("这场比赛", "这场活动", "本场比赛", "本次活动", "本场活动")
            or event.activity and name[1].endswith(event.activity)
            or event.combined and event.combined.endswith(name[1])
        ):
            previous = ""
            continue
        changes = sorted((m.start(), m.end(), label)
                         for pattern, label in _CHANGE for m in pattern.finditer(clause))
        times = _WHEN.findall(clause)
        doubtful = _UNSURE.search(previous) or _UNSURE.search(clause)
        previous = clause[-8:]
        if (changes and doubtful) or "时间待定" in clause or "尚未确定" in clause:
            state, when = "待核对", ""
            continue
        if times and not changes and not state:
            when = times[-1]
        for index, end, label in changes:
            if _LIMIT.search(clause[:index]):
                denied = True
                continue
            state, when = label, ""
            if label in ("已改期", "已恢复", "正常进行"):
                value = _WHEN.search(clause[end:])
                if value:
                    when = value[0]
                elif label == "已改期":
                    state = "原时间失效"
    if not when and state == "原时间失效":
        after = tuple(_MOVE.finditer(text))[-1].end()
        value = _WHEN.search(text, after)
        if value and re.match(r"\s*[, ]\s*(?:新时间(?:为|是)?|改为|改在|安排在|定在)?$", text[after:value.start()]):
            when, state = value[0], "已改期"
    if when and state not in _CLOSED:
        expired = _expired(when, spoken, today)
        if expired is not False:
            state = "日期已过" if expired else "待核对"
    return state, when, denied


def _findings(row, spoken, today):
    """功能名：关联同一份原件里的活动及变化。适用条件：只读已筛选的题名与正文。
    子功能：按明确的下一场截断状态，题名与正文重申同场时合并。不适用条件：不把邻场状态跨句套用。
    """
    text = clean(row["title"]) + "。" + clean(row["content"])
    matches = list(SESSION.finditer(text))
    if not matches:
        return []
    if len(matches) != len(NUMBERED.findall(text)) or EXCLUDE.search(text):
        return [Finding(Event("", "", ""), "待核对")]
    found = []
    for i, match in enumerate(matches):
        start = max((m.end() for m in _BREAK.finditer(text, matches[i-1].end() if i else 0, match.start())),
                    default=matches[i-1].end() if i else 0)
        fragment = text[start:]
        event = _event(fragment, SESSION.search(fragment))
        end = len(text)
        if i + 1 < len(matches):
            more = tuple(_BREAK.finditer(text, match.end(), matches[i + 1].start()))
            end = more[-1].start() if more else matches[i + 1].start()
        before = text[:start] if not i and len(matches) == 1 else ""
        state, when, denied = _status(before + text[start:end], spoken, today, event)
        if found:
            prev = found[-1]
            if not event.region and not event.combined and event.activity in ("", prev.event.activity):
                event = replace(event, region=prev.event.region, activity=prev.event.activity, stamp=prev.event.stamp)
            if event == prev.event:
                found[-1] = Finding(event, state or prev.state, when or prev.when, denied or prev.denied)
                continue
        found.append(Finding(event, state, when, denied))
    return found


def _compare(asked, observed):
    """功能名：比对用户所问与每条原件。适用条件：已知场次与可见字段。
    子功能：注明名称、场次及地区的匹配和差异。不适用条件：未给的条件不视作一致。
    """
    if asked.combined and observed.region and observed.activity and asked.combined == observed.region + observed.activity:
        asked = replace(asked, region=observed.region, activity=observed.activity, combined="")
    if observed.combined and asked.region and asked.activity and observed.combined == asked.region + asked.activity:
        observed = replace(observed, region=asked.region, activity=asked.activity, combined="")

    def compare(a, b):
        """功能名：比较已知条件。适用条件：标准化后的同一字段。
        子功能：区分缺少条件与明确不符。不适用条件：不推导缩写。
        """
        return "未指定" if not a else "待核对" if not b else "一致" if a == b else "不符"

    result = dict(region=compare(asked.region, observed.region),
                  activity=compare(asked.activity, observed.activity),
                  ordinal=compare(asked.ordinal, observed.ordinal))
    if asked.stamp:
        result["date"] = compare(asked.stamp, observed.stamp)
    if asked.combined or observed.combined:
        result["region"] = result["activity"] = compare(asked.combined, observed.combined) if (
            asked.combined and observed.combined and asked.combined == observed.combined) else "待核对"
    return observed, result


def _moment(row):
    """功能名：比较变化发生次序。适用条件：可见原件和本地已存资料日期。
    子功能：有标注日时不把导入先后当成真实变更顺序。不适用条件：同一天矛盾的旧资料不自动裁定。
    """
    occurred = datetime.fromisoformat(row["occurred"]).astimezone()
    return ((date.fromisoformat(row["source_date"]), "") if "source_date" in row
            else (occurred.date(), occurred.isoformat()))


def _key(row, event):
    """功能名：限定状态核对范围。适用条件：同一活动和同一可见范围。
    子功能：隔开事项、原件与总结、非共同工作的其他聊天。不适用条件：不凭编号合并不明活动。
    """
    scope = row.get("matter"), row["channel"], row["area"], row["task"] if row["area"] != "common" else ""
    return scope, event, "" if event.activity or event.combined else row["id"]


def _latest(history):
    """功能名：核对标注日和最新变化。适用条件：同一活动的同一场次。
    子功能：明确变化优先，日期相同但没有先后依据时保留分歧。不适用条件：不以写入次序覆盖标注日期。
    """
    if not history:
        return "", "", ""
    newest = max(moment for moment, _, _ in history)
    values = [(moment, finding, rid) for moment, finding, rid in history if moment[0] == newest[0]]
    if all(moment[1] for moment, _, _ in values):
        values = [v for v in values if v[0] == newest]
    if len({(v.state, v.when) for _, v, _ in values}) != 1:
        return "待核对", "", ""
    _, finding, rid = values[0]
    return finding.state, finding.when, rid


def arrange(query, rows, *, automatic, incomplete, today):
    """功能名：在可交付的本轮结果中核对场次。适用条件：已执行访问、版本、人物和敏感原件过滤。
    子功能：保留原件和字面匹配，分开历史与当前，含疑点的候选只供查证。不适用条件：不新增原件或提升权限。
    """
    asked, intent = request(query)
    if not asked and (not automatic or not any("场" in r["title"] + r["content"] for r in rows)):
        return rows
    history, details = {}, {}
    for row in rows:
        moment = _moment(row)
        items = _findings(row, moment[0], today)
        if not items:
            continue
        if asked:
            choices = [f for f in items if f.event.ordinal == asked.ordinal]
            target = (choices or items)[0]
            observed, checks = _compare(asked, target.event)
            if len(choices) > 1 or len(items) > 1 and not choices:
                checks["activity"] = "待核对"
            if row.get("contact") or row.get("contact_notice"):
                checks["activity"] = "待核对"
        else:
            target = items[0]
            observed, checks = target.event, {}
        key = _key(row, observed)
        if target.state:
            history.setdefault(key, []).append((moment, target, row["id"]))
        details[row["id"]] = target, key, checks, len(items)

    result = []
    for row in rows:
        rid = row["id"]
        if rid not in details:
            if not asked:
                result.append((1, row))
                continue
            if automatic:
                continue
            _, checks = _compare(asked, Event("", "", ""))
            row.update(reference_only=True, session=dict(source=rid, intent=intent, checks=checks, state="待核对"))
            result.append((1, row))
            continue
        finding, key, checks, count = details[rid]
        event = key[1]
        status, when, source = _latest(history.get(key))
        state = status or finding.state or "未见变更"
        certain = not any(v in ("不符", "待核对") for v in checks.values())
        current = certain and state not in _CLOSED and (not source or source == rid)
        if automatic:
            # 即便输入未点名第几场，也不把取消或早已结束的单场当成提醒。
            if (not current or count != 1 or incomplete or intent not in ("", "当前")
                    or (not asked and "第" in query and "场" in query)
                    or not (event.activity or event.combined)):
                continue
            result.append((1, row))
            continue
        info = dict(source=rid, intent=intent, region=event.region, activity=event.activity or event.combined,
                    ordinal=event.ordinal, checks=checks, state=state, current=current)
        if finding.denied:
            info["negated_change"] = True
        if finding.state:
            info["record_state"] = finding.state
        if source:
            info["change_source"] = source
        if when or finding.when:
            info["time_text"] = when or finding.when
        if incomplete:
            info["scope_incomplete"] = True
        row["session"] = info
        if not current:
            row["reference_only"] = True
        # 同档保持原相关度。仅明确的查询条件及变化依据可改变优先级。
        tier = 1
        if certain and (event.activity or event.combined):
            if intent == "状态":
                tier = -1 if source == rid else 0
            elif intent == "原因":
                tier = -1 if finding.state in _CLOSED or finding.state == "已改期" else 0
            elif intent in ("历史", "回顾"):
                tier = 0
            elif source and source != rid:
                tier = 2
            elif current:
                tier = -1 if source == rid and state in ("已恢复", "已改期") else 0
        result.append((tier, row))
    if not asked:
        return [row for _, row in result]
    literal_title = clean(query)
    result.sort(key=lambda pair: (
        0 if pair[1]["use"] == "ready" and clean(pair[1]["title"]) == literal_title else 1,
        pair[1]["channel"] != "raw", pair[0],
    ))
    return [row for _, row in result]
