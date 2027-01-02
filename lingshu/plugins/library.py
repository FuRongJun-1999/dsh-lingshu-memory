"""Statements, hypotheses, objectives and reusable methods."""

from ..kernel import builtin_parts
from .matching import Shelf

LIBRARY = Shelf(
    "library",
    "图书馆",
    builtin_parts.LIBRARY,
)
