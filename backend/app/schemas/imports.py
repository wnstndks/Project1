from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from app.db.models import AssetType, Currency
from app.schemas.common import Num


class ImportStatusOut(BaseModel):
    configured: bool
    engine: str  # "ollama" | "claude" | "fake"
    model: str
    problem: str | None


class PreviewRowOut(BaseModel):
    name: str
    symbol: str | None
    asset_type: AssetType
    quantity: Num | None
    currency: Currency
    avg_price: Num | None
    cost_krw: Num | None
    implied_fx: Num | None
    price_estimated: bool
    ticker_guessed: bool
    confidence: str
    status: str
    message: str | None
    # A doubt about the unit price on an `ok` row (e.g. 20x away from the current price, or
    # equal to the displayed return %). The user can still import the row after fixing the
    # price; the frontend leaves such rows unselected by default.
    warning: str | None
    current_quantity: Num | None
    diff: str | None
    delta_quantity: Num | None
    delta_price: Num | None
    # Where the row came from: read off a screenshot, or typed in on the import page.
    origin: Literal["screenshot", "manual"]


class PreviewOut(BaseModel):
    broker: str | None
    rows: list[PreviewRowOut]


class ManualRowIn(BaseModel):
    """A holding typed in on the import page instead of read from a screenshot."""

    asset_type: AssetType
    symbol: str = Field(min_length=1, max_length=20)
    quantity: Decimal = Field(gt=0, max_digits=20, decimal_places=8)
    # Omitted: the current price is used and the row comes back `price_estimated`.
    avg_price: Decimal | None = Field(
        None, gt=0, max_digits=20, decimal_places=8, description="In currency"
    )
    currency: Currency = Currency.USD


class ManualIn(BaseModel):
    rows: list[ManualRowIn] = Field(min_length=1, max_length=100)


class CommitRowIn(BaseModel):
    asset_type: AssetType
    symbol: str = Field(min_length=1, max_length=20)
    quantity: Decimal = Field(gt=0, max_digits=20, decimal_places=8)
    currency: Currency = Currency.USD
    price: Decimal = Field(gt=0, max_digits=20, decimal_places=8, description="In currency")
    fx_rate: Decimal | None = Field(None, gt=0, max_digits=20, decimal_places=6)
    # The won purchase amount shown on screen for this row, sent when the dollar price was
    # derived from it (`price_estimated`). With no `fx_rate`, the server re-derives the price
    # at the trade date's rate so the won amount stays what the screen said.
    cost_krw: Decimal | None = Field(None, gt=0, max_digits=24, decimal_places=4)
    # This row's purchase date and whether it is a rough pick, when the rows of one commit
    # were bought at different times (one "대략 언제 샀어요?" answer per group). Omitted: the
    # request's `trade_date` / `date_estimated`. Every row is still written all or nothing.
    trade_date: date | None = None
    date_estimated: bool | None = None


class CommitIn(BaseModel):
    # The default purchase date for rows that do not carry their own.
    trade_date: date
    rows: list[CommitRowIn] = Field(min_length=1, max_length=100)
    # True when `trade_date` is a rough pick ("대략 언제 샀어요?": about a month, three months…
    # ago), not the real buy date. The trades' note then says so, and stock rows move back to
    # the last US session on or before that date.
    date_estimated: bool = False


class CommitOut(BaseModel):
    created: int
