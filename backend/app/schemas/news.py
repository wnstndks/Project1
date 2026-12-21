from datetime import date, datetime

from pydantic import BaseModel, ConfigDict


class ArticleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    published_at: datetime
    source: str
    headline: str
    url: str
    positive: float
    negative: float
    neutral: float


class NewsDayOut(BaseModel):
    date: date
    tone: float | None
    volume: int | None


class NewsOut(BaseModel):
    symbol: str
    articles: list[ArticleOut]
    days: list[NewsDayOut]
    finnhub_enabled: bool
    # False on a server without the FinBERT libraries (torch, transformers): headlines are
    # then neither fetched nor scored, and the screen says so instead of showing a score.
    sentiment_enabled: bool
    # One line per source whose newest data is not in this answer: its last attempt failed, or
    # it is still being fetched.
    warnings: list[str]
    # True while a source is still being fetched behind this answer: asking again in a few
    # seconds can bring more. False while every source that is missing is held back after a
    # failure (an hour), so a screen that asks again only on True does not keep asking.
    refreshing: bool
