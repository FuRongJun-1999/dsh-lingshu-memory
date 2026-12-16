"""Shared count range for budgets and the historical host contract."""

MAX = (1 << 53) - 1


def integer(v):
    """A non-negative, exactly interoperable integer. Booleans are flags."""
    return type(v) is int and 0 <= v <= MAX
