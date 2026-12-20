"""以需要交接的同一事项为范围，按内核的通用阅读额度检查所需原件。"""

from framework.review_bundle import Node

from ..kernel.model import check
from ..kernel.parts import Plan, Slot


def handover(*, signed=False):
    """功能名：生成同一事项的交接核对表。
    适用条件：宿主指定是否要求责任承诺。
    子功能：把图书馆方法和日记实测列为必需项，按要求把联系人明确承诺列为必需或可选。
    不适用条件：不接受其他事项代填，不代替签名、任务执行或验收。
    """
    check(type(signed) is bool, "signed")
    return Plan(
        (
            Node("handover", "group"),
            Node("review", "group", "handover"),
            Node("method", "method", "review"),
            Node("run", "run", "review"),
            Node("responsible", "responsible", "handover", required=signed),
        ),
        (
            Slot("method", "library", ("method",), same_event=True),
            Slot(
                "run",
                "diary",
                ("event", "feedback", "trial"),
                ("observed",),
                same_event=True,
            ),
            Slot("responsible", "contacts", ("promise",), ("stated",), same_event=True),
        ),
    )
