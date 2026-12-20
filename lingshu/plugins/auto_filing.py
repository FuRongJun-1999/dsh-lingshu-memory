"""确定性的中文编目。只描述查找方向，不从叙述推断身份、事实状态或完成情况。"""

from dataclasses import replace
import re

from .contact_records import short

# 每条规则包含触发词、用途、同一主题下可能使用的其他问法。
_TOPICS = (
    (r"报销|报账|费用报支", "费用核算", ("费用结算", "报销凭证")),
    (r"寄存柜|行李寄存|存包处", "物品寄存", ("存包", "寄存处")),
    (r"体检预约|预约体检|健康检查", "健康管理", ("体检", "健康检查")),
    (r"闭馆|休馆|暂停开放", "开放时间", ("不开门", "闭馆时间")),
    (r"会议纪要|会议记录", "会议归档", ("会议摘要", "会后记录")),
    (r"网络中断|断网|连不上网", "网络排查", ("掉线", "网络故障")),
    (r"数据备份|备份数据|备份文件", "数据保护", ("备份副本", "备份管理")),
    (r"版本回滚|回退版本|回滚版本", "版本管理", ("版本回退", "恢复旧版")),
    (r"合同续签|续签合同|合同续约", "合同管理", ("续约", "续签")),
    (r"工单转派|任务改派|任务转派", "任务交接", ("更换负责人", "任务移交")),
)
_HEADER = re.compile(r"#{0,6}\s*(功能名|用途|别名|同义词)\s*[:：]\s*(.+)")
_NEGATIVE = re.compile(
    r"(?:不|不用|无需|不必|不再|取消|禁止|没有|并非|不是|不要|未|无须)\s*$"
)


def _lines(body):
    """功能名：取可编目行。适用条件：普通文字。
    子功能：忽略引用行和围栏代码。不适用条件：不执行文本中的操作或解析完整 Markdown。
    """
    fence = None
    for line in body.splitlines():
        line = line.strip()
        if line.startswith(("```", "~~~")):
            if fence is None:
                fence = line[:3]
            elif line.startswith(fence):
                fence = None
        elif line and not fence and not line.startswith(">"):
            yield line


def complete_filing(note, filing):
    """功能名：写入时补齐原件的检索线索。适用条件：本次明确开启自动编目。
    子功能：手填优先，识别显式字段和单一主题。冲突、超限或混合主题保留空缺。
    不适用条件：不猜测身份，不扩展全局词表，不用检索别名证明事实。
    """
    headers = {}
    lines = []
    for line in _lines(note.body):
        match = _HEADER.fullmatch(line)
        if match:
            name = "别名" if match[1] == "同义词" else match[1]
            headers.setdefault(name, set()).add(match[2].strip())
        elif not re.match(r"^#{0,6}\s*身份\s*[:：]", line):
            lines.append(line)
    name = filing.function_name
    if not name and len(headers.get("功能名", ())) == 1:
        value = next(iter(headers["功能名"]))
        if short(value, 64):
            name = value

    text = "\n".join((name or note.title, *lines))
    topics = [
        (purpose, aliases)
        for trigger, purpose, aliases in _TOPICS
        if any(
            not _NEGATIVE.search(text[max(0, m.start() - 8) : m.start()])
            for m in re.finditer(trigger, text)
        )
    ]
    purpose, aliases = topics[0] if len(topics) == 1 else ("", ())

    def terms(key, fallback):
        """功能名：校验条目用词。适用条件：未手填。子功能：去重并整组验长。不适用条件：不截断歧义字段。"""
        if key not in headers:
            return fallback
        if len(headers[key]) != 1:
            return ()
        values = tuple(
            dict.fromkeys(
                s.strip() for s in re.split("[,，、]", next(iter(headers[key])))
            )
        )
        if len(values) > 16 or not all(
            short(s, 48) and (key != "别名" or len(s) >= 2) for s in values
        ):
            return ()
        return values

    return replace(
        filing,
        function_name=name,
        purposes=filing.purposes or terms("用途", (purpose,) if purpose else ()),
        aliases=filing.aliases or terms("别名", aliases),
    )
