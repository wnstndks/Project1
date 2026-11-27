"""What a holding is, in one badge and one plain line (plan L, part B): a stock with its
sector, an ETF with what it holds, or a coin.

The words come from `data.etf_catalog` (static, checked against the issuers' own pages); the
only live input is a stock's Yahoo sector, read through the fundamentals cache (24 hours,
fail-soft: a failed lookup leaves the line out, it never guesses). Coins and catalog ETFs need
no lookup at all. A fund outside the catalog is recognised as an ETF when the fundamentals
cache says it has no company statements; it gets the badge and no line.

Facts about the asset, not a signal, a rule check or advice. Leveraged and inverse funds carry
the catalog's daily-reset caution wherever the line is shown.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from app.data.etf_catalog import asset_kind, describe, etf_info, sector_info
from app.services.fundamentals import FundamentalsService


@dataclass(frozen=True)
class AssetKindView:
    symbol: str
    kind: str  # stock | etf | coin
    label_ko: str  # the badge: 주식 / ETF / 코인
    one_line_ko: str | None  # None: nothing checked to say
    caution_ko: str | None  # leveraged / inverse ETFs only
    name_ko: str | None  # the catalog's Korean name of an ETF, with its issuer
    short_ko: str | None  # the same name without the issuer, for narrow rows
    sector_ko: str | None  # a stock's sector name, when known


class AssetKindService:
    def __init__(self, fundamentals: FundamentalsService) -> None:
        self.fundamentals = fundamentals

    def describe(self, symbols: Sequence[str]) -> list[AssetKindView]:
        """One view per distinct symbol, in the order given."""
        wanted = list(dict.fromkeys(symbols))
        # Only stocks need the sector; a fund outside the catalog also shows up here as a
        # "stock" until the cache says it has no statements.
        lookups = [s for s in wanted if asset_kind(s) == "stock"]
        views = {v.symbol: v for v in self.fundamentals.get_many(lookups)} if lookups else {}
        out = []
        for s in wanted:
            view = views.get(s)
            sector = view.data.sector if view is not None and view.data is not None else None
            is_etf = True if view is not None and not view.supported else None
            kind, label, line = describe(s, sector, is_etf=is_etf)
            info = etf_info(s) if kind == "etf" else None
            sec = sector_info(sector) if kind == "stock" else None
            out.append(
                AssetKindView(
                    symbol=s,
                    kind=kind,
                    label_ko=label,
                    one_line_ko=line,
                    caution_ko=info.caution_ko if info is not None else None,
                    name_ko=info.name_ko if info is not None else None,
                    short_ko=info.short_ko if info is not None else None,
                    sector_ko=sec.name_ko if sec is not None else None,
                )
            )
        return out
