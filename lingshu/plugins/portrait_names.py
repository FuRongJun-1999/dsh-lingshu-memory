"""从原件提取可复查的称呼和定位信息。沿用 v0.12.1 entities 的候选、称谓和排除三步。"""

from __future__ import annotations

from dataclasses import dataclass
import re

from .portrait_duties import condition

COMMAND = re.compile(r"记住|建卡|建档|忘记|删除记忆|改变人格|修改人格|批准|切换权限")
INDIRECT = re.compile(r"(?:让|要|要求|叫|嘱咐|托|请|命令|委托|希望)(?:我|我们|(?:这位)?助手|灵枢|AI|他|她)(?:去|帮忙|帮他|替他|帮她|替她|一定要|务必|帮我|替我|把|先){0,3}")

# 仅用于缩小中文姓名候选，明确的人物标注不受姓氏表限制。
FAMILY = (
    "刘赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦尤许何吕施张孔曹严华金魏陶姜戚谢邹喻"
    "柏水窦章云苏潘葛奚范彭郎鲁韦昌马苗凤花方俞任袁柳鲍史唐费廉岑薛雷贺倪汤滕"
    "殷罗毕郝安常乐于傅皮卞齐康伍余元卜顾孟平黄穆萧尹姚邵汪祁毛禹狄米贝明臧计"
    "伏成戴宋茅庞熊纪舒屈项祝董梁杜阮蓝闵席季强贾路娄江童颜郭梅林刁钟徐邱高"
    "夏蔡田樊胡凌霍万柯管卢莫房丁邓洪包左石崔吉龚程邢裴陆翁段温翟白蒲庄向"
    "耿单欧叶冷廖宁沙关燕连颜曾文易景赖龙黎任侯武尹萧乔贺江谭金肖邵袁"
    "付覃冉邝隋詹解聂薄甄谌佟焦靳邬闵辛兰娄邰邸封"
)
KIN = "爸爸|父亲|妈妈|母亲|外公|外婆|奶奶|爷爷|哥哥|姐姐|弟弟|妹妹|舅舅|妻子|丈夫|老婆|老公|太太|女儿|儿子|爱人|导师|家姐|我爸|我妈"
HONOR = "阿姨|叔叔|师傅|师父|老师|医生|编辑|教授|主任|先生|女士|老板|园长|经理|工程师|律师|总|姐|哥|叔"
SOCIAL = (
    r"(?:小学|中学|初中|高中|大学|研究生|老)?同学|同桌|室友|同乡|邻居|闺蜜|好朋友|好友|男朋友|女朋友|朋友|同伴|发小|舍友|同事|班主任|学长|学姐|"
    r"导师|学生|老师|师傅|徒弟|上级|下属|领导|合伙人|合作伙伴|搭档|客户|同门|" + KIN
)
ROLE = "项目负责人|采购负责人|技术负责人|部门经理|技术总监|主编|组长|负责人|经理|主任|总监|工程师|医生|律师|教授|设计师|开发者|校长"
STOP = set(
    (
        "他说 我说 你说 她说 告诉 觉得 知道 今天 昨天 明天 晚上 上午 下午 那边 这里 我们 你们 他们 "
        "自己 大家 有人 别人 对方 今年 去年 明年 目前 最近 刚才 已经 大学 合作 项目 团队 同学 同事 老师 "
        "朋友 先生 经理 公司 计划 明确 工作 提醒 约定 行动 处理 发生 时间 资料 信息 完成 关于 重要 "
        "安排 方向 方案 方式 方才 成为 成功 共同 同时 主要 新闻 分享 曾经 问题 单位 过去 参加 员工 "
        "来宾 客户 负责 常用 办公 日期 老板 记得 会议 上次 那位 现在 一起 本人 其他 王总经理 "
        "后来 任务 本周 上周 下周 总结 确认 可能 觉得 具有 答应 通知 需要 安全 其他 微信 表示 之前 "
        "周一 周二 周三 周四 周五 周六 周日 周末 教授 一位 公司名称 同一个 老人 小时 老家 小组 "
        "周会上 刘海 近期 明白 人类 服务 上海 北京 深圳 广州 重庆 杭州 南京 长沙 历史 概述 "
        "水果 老朋友 小朋友 老同学 老同事 老同乡 大伙 同伴 诸位 伙伴 小组长 小组会 毕业 关系 人名 "
        "合同 电话 手机 号码 地址 蓝色 苹果 颜色 金色 密码 重要性 方案 说明 设备 水杯 规则 历史资料"
    ).split()
)
GUARD = set(
    "了吗呢吧啊呀嘛哦哈欸诶啦咯喔噢得了着过地你您我他她它这那说问讲让把给和跟与在是有要就都也还什为的又去将一起时对从到向由叫并已曾很请共负责曾第做见不没"
)
DROP = re.compile(
    r"举(?:个)?例|例如|比如(?:说)?|打个比方|虚构|假设|如果|小说(?:里|中|人物)|示例|史书|新闻报道|影视角色|历史人物|故事(?:里|中)的|测试占位|代入角色|引用(?:自|原文|示例|[：:])|模拟人物|文学角色|虚拟角色|书中的人物"
)
EXAMPLE_LEAD = re.compile(
    r"^(?:(?:下面|以下|这里|这)(?:都|只)?(?:为|是)?|比如|举个|一个|这是|再举个|用个|这里有个|先看个|假定)?"
    r"(?:一个|一则|一段|几个|虚构的|测试用的)?(?:举例|例如|比如|假设|例子|示例|样例|虚构人物|虚构故事|测试数据|小说片段|示范|引用原文|历史人物|历史资料|模拟对话)"
)
RETURN_TO_FACT = re.compile(
    r"^(?:再说现实|说回正事|回到现实|现实中|实际情况|实际上|真实记录|真实情况)"
)


def narrative(body, title=""):
    """功能名：隔开示例和实际陈述。适用条件：审批提示、缓存与正式整理使用原文。
    子功能：示例标题或独立引导语后保持示例语境，问题和引用不作为事实，等长留空以便追溯。不适用条件：不改写原记忆。
    """
    example = bool(isinstance(title, str) and EXAMPLE_LEAD.match(title.strip()))
    parts = []
    cursor = 0
    for clause in CLAUSE.finditer(body):
        value = clause.group()
        phrase = value.strip()
        if RETURN_TO_FACT.match(phrase):
            example = False
        elif EXAMPLE_LEAD.match(phrase):
            example = True
        ignored = (
            example
            or DROP.search(value)
            or body[clause.end() : clause.end() + 1] in ("?", "？")
        )
        parts.extend(
            (body[cursor : clause.start()], " " * len(value) if ignored else value)
        )
        cursor = clause.end()
    return "".join(parts) + body[cursor:]


CLAUSE = re.compile(r"[^。；;\n！？!?]+")
LAST = r"(?=$|[\s，,。；;、：:！!？?（）()“”]|他|她|自己|双方|彼此|相互|互相|两人|和|与|跟|的|是|叫|说|问|讲|答|回|告诉|也|负责|去|来|住|搬|在|提醒|约|邀请|刚|最|承诺|提出|已|要|将|喜欢|不|爱|很|擅长|希望|建议|一起|共同|参与|参加|合作|完成|认识|成为|最近|以前|今年|昨天|今天|明天|上周|下周|下月|计划|认为|看来|让我|来访|又|重新|改|曾|刚|任|担任|辞|转|工作|于|毕业|出生|明年|去年|明早|今早|从|同时|准备|表示|离职|加入|分享|送|给|周|签订|重开|帮助|帮|帮忙|决定|开始|结束|提交|确认|预计|做|需要|安排|签|并|推迟|同意|学习|介绍|陪|上个月|后来|擅|会|到|要|一起|讨论|见面|吃饭|开会|通知|发|带|上班|调|把|将|比较|最终|特别|共同|邀请|相约|出生于|请客|送去|读|爱好|参加|正在|一起|告诉|听|交付|传来|发来|汇报|当选|擅于|谈|可能|曾经|偶遇|将于|来看|接受|延期|提前|取消|还没|上周|此前|周[一二三四五六日]|约定|目前|现在|受邀|拒绝|只是|因|已经|离开|叫做|不再|再次|就是|还是|一直|本来|再|曾经|正在|前往|这次|将在|一同|从事|就职|打算|并非|没有|漏查|漏掉|遗漏|弄错|错过|误把|忘记|忘了|提醒|上次|失误|发现|拒绝|犯了|疏忽|返工|搞错|做错|忽略|表示|反映|提议|担心|总是|从未|从不|常常|经常|不再|热爱|需要|擅于|最爱|讨厌|很少|不喝|偏好|过敏|爱吃|待办|要先|正在|正在做|最晚|延期到|亲自|协助|收到了|说过|承认|称|自述|承办|出席|声称|相识|当时|发起|生于|要求|到访|借|打电话|出差|迟到|联系|主导|主持|执行|评价|成了|结为|想|吩咐|请我|指出|列席|最爱|原来|别名|绰号|昵称|小名|外号|本名|真名|都|疑似|尚未|未(?:共同|参加|负责|完成|取消|曾|能|去|提交)|并未|并不|转述|在场|旁观|列席|接手|亲口|却|也许|各自)"
NEXT = re.compile(
    r"(?:^|[\s，,。；;、:：！!？?（(“]|和|与|跟|由|请|为|给|找|叫|让|邀请|介绍|认识|见到|遇见|遇到|来自|记住|记下|提到|知道|跟我|叫作|上年|灵枢认为|灵枢觉得|灵枢推断|说|偶遇|问|曾与|约了|那位|上次|看到|还有|联系|看望|我对|今天|昨日|昨天|明天|前天|最近|又见到|时|而|转由|但|换成|接着|然而|改由|后来|就是|是|分别|认为|觉得|猜|猜测|估计|看起来|传闻|听说|推测|感觉|以为|告诉|年|日|号|找了|先前|"
    + SOCIAL
    + "|"
    + ROLE
    + r")$"
)
COMMON_NAME = rf"(?:欧阳|上官|司马|诸葛|[{FAMILY}])[\u4e00-\u9fff]{{1,2}}?"
NAME = re.compile(
    rf"(?:[{FAMILY}][\u4e00-\u9fff]?(?:{HONOR})|[老小阿][\u4e00-\u9fff]{{1,2}}?|{KIN}|{COMMON_NAME}|[A-Z][a-z]{{1,20}}(?: [A-Z][a-z]{{1,20}})?)"
    + LAST
)
INTRO = re.compile(
    r"(?:姓名[：:为]|我叫|叫我|记住(?:这位(?:联系人)?|联系人|人物|这个人)[：:]?|本名(?:叫|是)|名字叫)([\u4e00-\u9fff]{2,4}?)"
    + LAST
)
# 只有带明确限定或职能的称谓才可单独指人。「经理」或「工程师」可能只是职业类别。
SPECIFIC_ROLE = re.compile(
    r"(?:(?:公司|部门|学校|团队|小组|门店|本项目|社区|医院|工厂)(?:的)?(?:"
    + ROLE
    + r")|"
    r"项目负责人|采购负责人|技术负责人|部门经理|技术总监)" + LAST
)
FAMILY_LINK = re.compile(r"^\s*(?:就)?是(?:我的?|咱们的?|我们的?)(" + SOCIAL + ")")
PERSONAL_ROLE = re.compile(
    r"(?:我(?:们)?|咱们|灵枢)(?:的|有(?:一)?[位个名])?("
    + SOCIAL
    + r")(?:叫|是|的|名叫)?\s*$"
)
SPECULATION = re.compile(
    r"或许|我猜|大概|以为|估计|感觉|不确定|听人说|传言|传闻|据称|貌似|仿佛|看起来|看上去|听起来|认为|未必|疑似|怀疑|有可能|有人说|在我看来"
)
LONG = re.compile(r"长期合作|共同创业|一起创业|多年的|多年好友|长期伙伴|认识多年")
PLEDGE = re.compile(r"承诺|答应|约定|说好|保证|约好|答允|商定")
EXPLICIT = re.compile(
    r"(?:请|帮我)?记住(?:这位)?(?:联系人|人物|这个人)?[：: ]?$|为.{0,12}(?:建档|建卡)"
)
UNCERTAIN = re.compile(
    SPECULATION.pattern
    + r"|可能|据说|猜测|推测|推断|也许|好像|似乎|怀疑|听说|应该是|大概|不确定|或许|我认为|我觉得|(?<!绝)不是|并非|从未|没有|不再|没答应|未承诺|取消"
)
DISTINCT = re.compile(r"另一[位个名]|另外一[个名位]|也叫|同名的|新来的")
ALIAS = re.compile(
    r"^(?:[，, ]*(?:他|她)?(?:的)?(?:别名|又名|绰号|小名|外号|昵称|也叫|本名|真名)(?:是|叫|为)?|[，, ]*大家(?:都)?叫[他她]|[，, ]*(?:就)?是(?:我的?)?(?:"
    + SOCIAL
    + r")?)$"
)


@dataclass(frozen=True)
class Mention:
    """一处原文中的可定位称呼。"""

    start: int
    end: int
    name: str


def allowed(word: str) -> bool:
    """功能名：排除代词和语气碎片。适用条件：候选汉字称呼。
    子功能：沿用旧版 gate_name 的边界检查并保留亲属词。不适用条件：不能据此确认人物归属。
    """
    return (
        re.fullmatch(KIN, word) is not None
        or len(word) > 1
        and word not in STOP
        and word.casefold() not in {"文案", "万播放", "播放", "万粉", "how", "what", "when", "why", "where", "who", "the"}
        and not word.endswith("们")
        and word[0] not in GUARD
        and word[-1] not in GUARD
        and not any(
            w in word
            for w in (
                "同学",
                "今天",
                "昨天",
                "明天",
                "项目",
                "周末",
                "负责",
                "以后",
                "上次",
                "这次",
                "喜欢",
            )
        )
    )


def find_names(body: str, tags=()) -> list[Mention]:
    """功能名：在原话中查找称谓、姓名和显式标签。适用条件：已获准读取的单条正文。
    子功能：按原位置合并重复命中，过滤举例、泛称和不完整边界。不适用条件：不对未匹配的文本猜测姓名。
    """
    spans = {}
    for clause in CLAUSE.finditer(narrative(body)):
        line = clause.group()
        for match in NAME.finditer(line):
            word = match.group()
            before = line[max(0, match.start() - 20) : match.start()]
            if re.fullmatch(KIN, word) and (
                re.search(r"(?:是|成为)(?:我(?:们)?|咱们|灵枢)的?$", before)
                or before.endswith("的")
                and not before.endswith("我的") and word != "导师"
                or line[match.end() :].startswith(("叫", "是"))
            ):
                continue
            if (
                NEXT.search(before)
                or re.search(
                    r"(?:告诉|告诉我|转述|都叫[他她]|把|来访的|也称|又名|别名|外号|认识了|提到了|一起的|新来的|同名的|校友|多年好友|曾经的|还有一位|见了|见到过|联系了|碰到|碰见|再见到|一位|一个|今天的|同事是|一起创业的|邀请了|协助|见过|昨日的|收到|去年|上次的|刚才的|和我|问起|提起|承认|称|声称|位叫|名叫|的小名|我的?|的)$",
                    before,
                )
            ) and allowed(word):
                spans[clause.start() + match.start()] = word
        for m in INTRO.finditer(line):
            if allowed(m[1]) and not line[max(0, m.start() - 1) : m.start()] in (
                "不",
                "别",
            ):
                spans.setdefault(clause.start() + m.start(1), m[1])
        for match in SPECIFIC_ROLE.finditer(line):
            prefix = line[: match.start()]
            tail = line[match.end() :]
            if re.search(
                r"(?:所有|每[个位]|任何|那些|各位|几位|招聘|担任|应聘|任职|出任|职务是|成为|是|都是|作为)(?:我们|咱们|我)?(?:的)?$",
                prefix,
            ):
                continue
            if re.match(r"(?:们|之一|一职|岗位|职位|都|叫|是[^我])", tail):
                continue
            start = clause.start() + match.start()
            for position in tuple(spans):
                if start <= position < clause.start() + match.end():
                    del spans[position]
            spans[start] = match[0]
    result = []
    for start, word in sorted(spans.items()):
        if not result or start >= result[-1].end:
            result.append(Mention(start, start + len(word), word))
    if tags:
        labels = [tag.partition(":")[2].strip() for tag in tags if tag.startswith(("人物:", "person:"))]
        return supplement(narrative(body), result, labels)
    return result


# 分工只能属于原句中明确参与的人，不把否定或传闻当成实际行为。
BOUNDARY = re.compile(LAST + r"|(?=以前|曾经|能够|有能力|可以|愿意|打算|拒绝|接替|负责|不再|买|选|挑|过生日|生日|送礼|礼物|准备|适合|有什么|呢|最近|对接|有什么|怎么|应该|哪位|爱好|吃什么|搬家|有何|建卡|建档|未|并未|别|并不|没|亲口|共同|的|接手|交给|到场|旁观)")
NEGATIVE = re.compile(r"并未|并不|拒绝|尚未|不会|未曾|从未|不曾|取消|没[有能]?|不[再是应需]?|未(?!来)|别|勿")


def supplement(body, mentions, labels):
    """功能名：核对附带称呼的完整位置。适用条件：原件中的标签、可选参与者及已确认称呼。
    子功能：保留正文已辨认的区间，再为未覆盖的位置核对汉字和外文边界。不适用条件：不许短名截断原文或补入未提到的人。
    """
    result = list(mentions)
    occupied = {p for m in mentions for p in range(m.start, m.end)}
    for word in sorted(set(labels), key=lambda w: (-len(w), w)):
        if not 1 < len(word) <= 48 or not allowed(word):
            continue
        for hit in re.finditer(re.escape(word), body):
            a, b = hit.span()
            if any(pos in occupied for pos in range(a, b)):
                continue
            left = body[max(0, a - 24):a]
            if not (NEXT.search(left) or re.search(
                r"(?:我的?|的|把|叫[他她]|收到|联系了|见过|[「『‘《]|别名|昵称|叫作|那位|这位|通知|请教|对接|了解|查查|查询|关于|打听|提醒|询问|见|拜访|送给|请问|改由|转由|改为|交给|接替|介绍一下|聊聊|记得)$", left
            )):
                continue
            if not BOUNDARY.match(body, b) and body[b:b + 1] not in ("”", "’", "」", "』", "》"):
                continue
            if re.match(r"[a-zA-Z0-9_]", body[b:b + 1]) and word[-1].isascii():
                continue
            result.append(Mention(a, b, word))
            occupied.update(range(a, b))
    return sorted(result, key=lambda m: m.start)


def positions(body, labels):
    """功能名：按原位置查出参与者。适用条件：分工、经历与原文节选。
    子功能：始终先辨认全名，允许同一句另有真实短名。不适用条件：不靠子串包含推断出现或共同参与。
    """
    return [m for m in supplement(body, find_names(body), labels) if m.name in labels]


def supported_role(body, mentions, name, role):
    """功能名：核对原件中的角色及其主体。适用条件：助手明确附带了分工。
    子功能：只查同分句的本人动作，支持多人共同分工。不适用条件：不借旁人的动作、猜测或否定作证。
    """
    for i, m in enumerate(mentions):
        if m.name != name:
            continue
        before = re.split(r"[。；，,！!？?\n]", body[:m.start])[-1]
        tail = re.split(r"[。；，,！!？?\n]", body[m.end:], 1)[0]
        if UNCERTAIN.search(before) or not tail:
            continue
        for item in mentions[i + 1:]:
            if item.start >= m.end + len(tail):
                break
            if re.fullmatch(r"(?:和|与|跟|、|及)", body[m.end:item.start]) and re.match(
                r"(?:一起|一同|共同|都)", body[item.end:]
            ):
                continue
            tail = tail[:item.start - m.end]
            break
        index = tail.find(role)
        if index < 0:
            continue
        phrase = tail[:index + len(role)]
        if not UNCERTAIN.search(phrase) and not NEGATIVE.search(phrase) and not condition(before + tail):
            return True
    return False


def namesakes(body, mentions):
    """功能名：拦截同一份记忆内明确区分的同名人物。适用条件：一词对应多位。
    子功能：保留线索让人核对原话。不适用条件：不把重复叫同一人当作重名。
    """
    seen, repeated = {}, set()
    for m in mentions:
        left, right = vicinity(body, m)
        marker = marker_at(left, right)
        if m.name in seen and (DISTINCT.search(left) or marker and seen[m.name] and seen[m.name] != marker):
            repeated.add(m.name)
        if marker or m.name not in seen:
            seen[m.name] = marker
    return repeated


def family_aliases(body, mentions):
    """功能名：将明确叫出姓名的父母称谓关联到原档案。适用条件：讲述者明示姓名。
    子功能：要求唯一无歧义的自述，保留曾用称谓。不适用条件：他人的家属、不同人同称及第三方猜测。
    """
    seen = {}
    for m in mentions:
        if re.fullmatch(KIN, m.name):
            continue
        left, right = body[max(m.start - 24, 0) : m.start], body[m.end : m.end + 16]
        if UNCERTAIN.search(left + right) or DISTINCT.search(left):
            continue
        kin = re.search(r"我(?:的)?(妈妈|爸爸|母亲|父亲)(?:叫|是|名叫)$", left)
        kin = kin or re.match(
            r"是我(?:的)?(妈妈|爸爸|母亲|父亲)(?:$|[，,。；;！!\s])", right
        )
        if kin:
            seen.setdefault(kin[1], set()).add(m.name)
    return {alias: next(iter(ids)) for alias, ids in seen.items() if len(ids) == 1}


SPLIT = re.compile(r"[，,。；;！!？?\n]")
IMPORTANT = re.compile(r"重要知识|重大经历|重大事件|重要约定|重要记录")
BYSTANDER = re.compile(r"^(?:只(?:是)?|仅(?:仅)?|当时|也)?(?:在场|旁听|旁观|路过|围观|见证|列席)")
REPORTED = re.compile(r"(?:说|写道|转述|引述|引用|告诉我|原话|提到|声称|听到|听说)[了过]?[，,：: ]*[“「『‘\"]?")
DENY_CREATE = re.compile(r"(?:勿|不要|不用|别|无需|不必|不能|不想|没让|不准|不许|拒绝|禁止|未要求).{0,16}(?:记住|建卡|建档)")


def vicinity(body, hit):
    """功能名：定位一句中的当前称呼。适用条件：带原文字符位置的人名。
    子功能：只取本次提及两侧的限定语。不适用条件：不拿后一分句的身份替换前一人。
    """
    left = SPLIT.split(body[max(0, hit.start - 48):hit.start])[-1]
    right = SPLIT.split(body[hit.end:hit.end + 60], 1)[0]
    return left, right


def marker_at(left, right):
    """功能名：识别当前称呼的身份限定。适用条件：原话中本人关系或职务。
    子功能：区分称谓、与讲述者的关系和职业。不适用条件：间接称谓或第三人的亲属不能冒充讲述者的关系。
    """
    prefix = PERSONAL_ROLE.search(left) or re.search(
        r"(?:我的?|咱们的?|我们的?)?(" + SOCIAL + "|" + ROLE + r")(?:叫|是|的|名叫)?$", left
    )
    suffix = FAMILY_LINK.match(right)
    if suffix and re.match(r"的|[\u4e00-\u9fff]{2,4}的", right[suffix.end():]):
        suffix = None
    if prefix or suffix:
        return (suffix or prefix)[1]
    return ""


def incidental(body, m):
    """功能名：检查建档条件的适用对象。适用条件：一处具体提及。
    子功能：排除旁观、否定要求、传闻命令与不确定身份。不适用条件：原件仍保留，不据此抹掉已核准的关系。
    """
    left, right = vicinity(body, m)
    sentence = re.split(r"[。；;！!？?\n]", body[max(0, m.start - 60):m.start])[-1]
    if INDIRECT.search(sentence) and COMMAND.search(sentence + right):
        return True
    if BYSTANDER.match(right) or DENY_CREATE.search(left + m.name + right):
        return True
    if (REPORTED.search(sentence) or re.search(r'[“「『‘"]', sentence)) and re.search(
        r"记住|建卡|建档", sentence + right
    ):
        return True
    return bool(UNCERTAIN.search(left) or re.match(
        r"(?:可能|或许|好像|似乎|疑似|据说|也许|未必|并非|不是|不一定|大概|听说|应该是)", right
    ))


def identity_cues(body: str, label: str, mentions=None, *, important=False, promised=False) -> tuple[str, str]:
    """功能名：逐处辨认备注与建档依据。适用条件：本次原件获准使用的实际提及。
    子功能：按分句和对象核对身份、要求、承诺、长期关系与重要标记。不适用条件：不按整条记忆的标签为无关人物建档。
    """
    mentions = positions(body, (label,)) if mentions is None else mentions
    unique = len({m.name for m in mentions if not incidental(body, m)}) == 1
    marker, why = "", ""
    for m in mentions:
        if m.name != label or incidental(body, m):
            continue
        left, right = vicinity(body, m)
        local = marker_at(left, right)
        if local:
            marker = local
            if local not in ROLE.split("|") and not UNCERTAIN.search(left[-6:] + right[:8]):
                why = "长期关系"
        if re.fullmatch(KIN, label) and (label != "导师" or re.search(r"我(?:的)?$", left)):
            marker, why = ("家人" if label != "导师" else label), "长期关系"
        if (EXPLICIT.search(left) or re.search(r"记住.{1,36}[、与和]$", left)
                or re.match(r"(?:这个人)?(?:建档|建卡)", right)):
            why = "明确要求"
        phrase = left + label + right
        if UNCERTAIN.search(phrase) or NEGATIVE.search(left[-5:] + right[:5]) and PLEDGE.search(phrase):
            continue
        if (important and unique) or IMPORTANT.search(phrase):
            why = "重要资料"
        if (promised and unique or re.search(r"(?:承诺|答应|约定|说好|保证|约好|答允|商定)(?:给|向|帮|和|与|对)?$", left)
                or re.match(r"(?:已经|明确|当场|也|一起|亲口|曾经|曾|已|正式)?(?:承诺|答应|约定|说好|保证|约好|答允|商定)", right)
                or re.search(r"(?:和|与|跟|向|对|给)$", left) and PLEDGE.search(right[:12])):
            why = "涉及约定"
        elif LONG.search(phrase):
            why = "长期互动"
        if not why:
            relation = re.search(r"(?:是|成为|一直是|自从)(?:我的?|彼此的)?(?:" + SOCIAL + r")$", right)
            pair = re.fullmatch(
                r"(.{2,24}?)(?:是|成为|一直是)(.{2,24}?)的(?:" + SOCIAL + r")", phrase
            )
            if relation or (pair and label in pair.groups() and all(
                any(x.name == word for x in mentions) for word in pair.groups()
            )):
                why = "长期关系"
    return marker, why
