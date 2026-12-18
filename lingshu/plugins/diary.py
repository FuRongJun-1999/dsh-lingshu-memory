"""Dated first-person observations and labelled trials."""

from .search import Shelf

DIARY = Shelf(
    "diary",
    "日记",
    (
        "message",
        "event",
        "feeling",
        "trial",
        "feedback",
        "filing",
        "schedule",
        "episode",
        "event_link",
    ),
)
