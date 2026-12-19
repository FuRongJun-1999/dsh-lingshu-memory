"""Compatibility alias for source-only shadow experiments. One lock registry."""
import sys

from lingshu.adapters import durability

sys.modules[__name__] = durability
