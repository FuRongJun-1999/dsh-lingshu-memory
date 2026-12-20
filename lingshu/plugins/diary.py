"""Dated first-person observations and labelled trials."""

from .matching import Shelf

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
