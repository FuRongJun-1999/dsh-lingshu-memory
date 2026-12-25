"""识别明确写下的编目行。个人工作台和受管旧件共用同一套 Markdown 边界。"""

import re

HEADER = re.compile(r"#{0,6}\s*(功能名|用途|别名|同义词)\s*[:：]\s*(.+)")


def lines_of(body):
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
