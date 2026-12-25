"""Independent contact and undertaking material."""

from .matching import Shelf

CONTACTS = Shelf(
    "contacts",
    "联系人",
    (
        "promise",
        "profile",
        "preference",
        "preference_choice",
        "agreement",
        "attention",
        "person",
        "relation",
        "contact_item",
        "experience",
        "filing",
        "schedule",
    ),
)


def agenda(view):
    """功能名：按到期时间列出联系人承诺。
    适用条件：持有人复核已给定的当前视图。
    子功能：只选明确登记日期的承诺，同一时间按编号排序。
    不适用条件：不从推测日期新建承诺，也不决定对外可见性。
    """
    return tuple(
        sorted(
            (
                n
                for n in view.live.values()
                if n.part == "contacts" and n.kind == "promise" and n.due
            ),
            key=lambda n: (n.due, n.id),
        )
    )
