"""Independent contact and undertaking material."""

from .search import Shelf

CONTACTS = Shelf(
    "contacts",
    "联系人",
    (
        "promise",
        "profile",
        "preference",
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
    """Owner review only. Don't derive a new commitment from an inferred date."""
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
