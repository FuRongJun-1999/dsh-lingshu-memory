"""Dated first-person observations and labelled trials."""

from ..kernel import builtin_parts
from .matching import Shelf

DIARY = Shelf(
    "diary",
    "日记",
    builtin_parts.DIARY,
)
