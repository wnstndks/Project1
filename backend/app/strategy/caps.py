"""One holding's share and one verdict against a cap, for every screen (ISSUE-123).

The rule check, the before-buy check, the diagnosis and the learn page each compared a
weight with "한 종목 최대 비중" on their own: the rule check left the written-down cash out of
the whole, and "near the cap" was "within 2 points" on one screen and "above 90% of it" on
another. Both answers live here. Pure and standard library only, so any module may use it.
"""

from collections.abc import Mapping
from typing import Literal

# Percentage-point noise allowed before a value counts as past a limit there, so a weight
# sitting exactly on its cap is not above it.
PCT_TOL = 1e-9
# Above this share of a limit (its last tenth) a value is "near" it. A display threshold, not
# a limit: the limits themselves are the user's standard.
NEAR_LIMIT = 0.9

LimitStatus = Literal["ok", "warn", "over"]


def limit_status(value: float, limit: float, near: float = NEAR_LIMIT) -> LimitStatus:
    """ "over" above the limit, "warn" ("가까움") above `near` of it, else "ok". Exactly on the
    limit is "warn" and exactly on `near` of it is "ok"."""
    if value > limit + PCT_TOL:
        return "over"
    if value > limit * near + PCT_TOL:
        return "warn"
    return "ok"


def holding_shares(values: Mapping[str, float], cash: float | None = None) -> dict[str, float]:
    """Each holding's percent of the whole: the holdings' value today plus the cash the user
    wrote down (None: not written down, so the holdings alone). One unit for all amounts.
    All 0 when the whole is 0."""
    whole = sum(values.values()) + (cash or 0.0)
    return {s: v / whole * 100 if whole > 0 else 0.0 for s, v in values.items()}


__all__ = ["NEAR_LIMIT", "PCT_TOL", "LimitStatus", "holding_shares", "limit_status"]
