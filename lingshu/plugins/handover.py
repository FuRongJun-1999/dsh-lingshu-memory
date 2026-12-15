"""An exact-event consumer of the generic, budgeted kernel plan."""

from framework.review_bundle import Node

from ..kernel.model import check
from ..kernel.parts import Plan, Slot


def handover(*, signed=False):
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
