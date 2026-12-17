"""Statements, hypotheses, objectives and reusable methods."""

from .search import Shelf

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
        "saved_search",
        "checklist",
        "excerpt",
        "bookmark",
    ),
)
