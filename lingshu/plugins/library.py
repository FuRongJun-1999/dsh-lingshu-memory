"""Statements, hypotheses, objectives and reusable methods."""

from .matching import Shelf

LIBRARY = Shelf(
    "library",
    "图书馆",
    (
        "claim",
        "goal",
        "method",
        "hypothesis",
        "asset",
        "filing",
        "schedule",
        "workpoint",
        "self_pin",
        "retrospect",
        "nomination",
        "saved_search",
        "checklist",
        "excerpt",
        "bookmark",
    ),
)
