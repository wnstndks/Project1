"""Read holdings from broker app screenshots with a vision model + structured output.

Two interchangeable extractors share one prompt and output schema:
- OllamaExtractor: a local open-source vision model (free, the screenshot never leaves the PC).
- ClaudeExtractor: the Claude API (paid, most accurate). The only module importing the SDK.
Tests use FakeExtractor.
"""

import base64
import logging
from dataclasses import dataclass
from typing import Literal, Protocol

import anthropic
import httpx2 as httpx
from pydantic import BaseModel, Field, ValidationError

from app.services.errors import DomainError, UpstreamError

log = logging.getLogger(__name__)

# What the import page shows when reading a screenshot fails (ISSUE-083): one plain sentence
# that says what to do next, without setting names, provider or model names. The details go
# to the log for whoever runs the server.
READER_NOT_SET_UP = "사진 읽기 기능이 아직 설정되지 않았어요. 직접 입력으로 넣어 주세요"
IMAGE_NOT_READABLE = "이 사진을 읽지 못했어요. 보유 종목 화면을 PNG나 JPEG로 다시 올려 주세요"
READER_BUSY = "사진 읽기 요청이 몰려 잠시 쉬고 있어요. 1분쯤 뒤 다시 올려 주세요"
READER_DOWN = (
    "사진 읽기 서비스가 지금 답하지 않아요. 잠시 뒤 다시 올리거나 직접 입력으로 넣어 주세요"
)
READER_UNREACHABLE = "사진 읽기 서비스에 연결하지 못했어요. 인터넷 연결을 확인하고 다시 올려 주세요"
SCREENSHOT_DECLINED = (
    "이 사진은 읽을 수 없었어요. 보유 종목 부분만 담아 다시 올리거나 직접 입력으로 넣어 주세요"
)
RESULT_CUT_OFF = "사진에서 읽은 결과가 중간에 끊겼어요. 사진 수를 줄여 다시 올려 주세요"
LOCAL_READER_NOT_RUNNING = (
    "이 PC의 사진 읽기 프로그램이 꺼져 있어요. 프로그램을 켠 뒤 다시 올려 주세요"
)
LOCAL_READER_FAILED = "이 PC의 사진 읽기 프로그램이 답하지 못했어요. 잠시 뒤 다시 올려 주세요"
LOCAL_MODEL_MISSING = (
    "사진 읽기 모델이 아직 설치되지 않았어요. 가져오기 화면의 준비 안내를 따라 주세요"
)
RESULT_UNREADABLE = "사진에서 읽은 결과를 알아보지 못했어요. 잠시 뒤 다시 올려 주세요"


class ExtractedHolding(BaseModel):
    name: str = Field(description="Name exactly as shown in the screenshot, e.g. '애플' or 'Apple'")
    ticker: str | None = Field(
        description="US ticker (e.g. AAPL) or coin symbol (BTC, ETH, XRP, SOL); null if unsure"
    )
    ticker_shown: bool = Field(
        description="true only if the ticker symbol itself is printed in the screenshot"
    )
    asset_type: Literal["stock", "crypto"]
    quantity: str = Field(description="Quantity held as a plain decimal string, e.g. '12.5'")
    avg_price_usd: str | None = Field(
        description="Average purchase price per unit in USD as a decimal string; null if not shown"
    )
    avg_price_krw: str | None = Field(
        description="Average purchase price per unit in KRW (평균매수가) when shown in won; "
        "typical for coins on Upbit/Bithumb. Null if not shown"
    )
    cost_krw: str | None = Field(
        description="Total purchase amount in KRW (매입금액) as a decimal string; null if not shown"
    )
    # The next three are never written to the ledger. When the screen has no average price
    # (list views of 토스증권, 키움 and others), the service derives the purchase cost from
    # them: cost = market value - P&L, or market value / (1 + return / 100).
    market_value_krw: str | None = Field(
        description="Current market value of the position in KRW (평가금액) as displayed; "
        "null if not shown or shown only in dollars"
    )
    pnl_krw: str | None = Field(
        description="Unrealized profit or loss of the position in KRW (평가손익) exactly as "
        "displayed, WITH its sign, e.g. '-123456' or '+54000'; null if not shown or shown only "
        "in dollars"
    )
    return_pct: str | None = Field(
        description="Return percentage (수익률) exactly as displayed, with its sign, "
        "e.g. '+12.5' or '-3.2'; null if not shown"
    )
    confidence: Literal["high", "medium", "low"] = Field(
        description="low if any value was hard to read, the ticker is a guess, or it was "
        "unclear which number is the per-unit purchase price"
    )


class ExtractedStatement(BaseModel):
    holdings: list[ExtractedHolding]
    broker: str | None = Field(description="Broker app name if recognizable, else null")


@dataclass(frozen=True)
class Image:
    data: bytes
    media_type: str


class HoldingsExtractor(Protocol):
    def extract(self, images: list[Image]) -> ExtractedStatement: ...


SYSTEM_PROMPT = """\
You read screenshots of a Korean investor's brokerage or exchange app showing their current \
holdings (잔고, 보유종목) of US stocks and cryptocurrencies, and extract one entry per holding.

- Include every individual holding row. Skip totals, cash balances, and summary rows.
- Copy numbers exactly as displayed, without thousands separators. Never estimate a value \
that is not visible: use null instead.

How Korean broker apps lay out a holding (키움 영웅문, 토스증권, 삼성증권, 미래에셋, NH, KB, \
한국투자, 신한 and others): each row has the name, then several numbers, usually in this order: \
보유수량/잔고수량 (quantity), 평균단가/매입단가/평단/매수평균가 (average purchase price \
PER SHARE), 현재가 (current price), 평가손익 (unrealized profit, in won or dollars), \
수익률 (return in %, signed, often colored red or blue), 평가금액 (market value), \
매입금액 (total purchase amount) and 비중 (weight in %). Several apps print a won and a dollar \
figure for the same item next to each other, e.g. "$1,234.50 / 1,700,000원" or \
"+124,000원 (+8.2%)".

List views (토스증권, 키움, 삼성 and others) often show NO average price at all: the first line \
has the name, quantity and market value (평가금액, in won), and the second line the unrealized \
P&L in won with the return in percent, e.g. "-123,456원 (-7.89%)". In that case leave \
avg_price_usd and avg_price_krw null and copy 평가금액 into market_value_krw, 평가손익 into \
pnl_krw and 수익률 into return_pct, each with its sign. NEVER write the return percentage, with \
or without its sign, into avg_price_usd.

Field rules:
- avg_price_usd is ONLY the average purchase price per share (평균단가/매입단가/평단/매수평균가). \
It is never 수익률, 평가손익, 평가금액, 매입금액, 비중 or 현재가. For US stocks it is a dollar \
amount ($ or 달러), usually with two decimals, and it has about the same number of digits as \
the current price (현재가) in the same row. A number with a % sign or a +/- sign, or a number \
hundreds of times smaller or larger than the current price, is not the unit price. If you \
cannot tell which number is the unit price, set avg_price_usd to null and confidence to "low" \
instead of guessing.
- market_value_krw, pnl_krw, return_pct: the position's market value (평가금액), unrealized \
P&L (평가손익) and return (수익률) exactly as shown, with their signs; won amounts only. The \
app recomputes the purchase cost from them when no average price is shown.
- avg_price_krw: a per-unit average price shown in won (평균매수가/매수평균가), usual for coins \
on Upbit/Bithumb and for brokers that show US stocks in won.
- cost_krw: the total purchase amount in won (매입금액/투자원금/매수금액) exactly as shown. \
Always fill it, together with quantity, whenever it is visible: the app recomputes the unit \
price from them to cross-check avg_price_usd.
- Keep won amounts in the *_krw fields and dollar amounts in avg_price_usd. Never put a won \
amount or a total into a per-unit dollar field.
- Infer the US ticker from Korean or English company names (애플 -> AAPL, 엔비디아 -> NVDA). \
For ETFs use the exchange-traded ticker, never a mutual fund share class \
(Vanguard S&P 500 ETF -> VOO, not VFINX). A fund that changed its ticker goes under the \
current one: SPLG became SPYM on 2025-10-31, so write SPYM for either. \
Set ticker_shown to false whenever you inferred the \
ticker rather than read it. Coins are only BTC, ETH, XRP or SOL; use those symbols.
- Set confidence to "low" whenever a value is partly hidden, cut off, or ambiguous between \
columns.
- If the image does not show holdings, return an empty list.\
"""


class ClaudeExtractor:
    def __init__(self, model: str, api_key: str | None = None) -> None:
        # Without an explicit key the SDK resolves ANTHROPIC_API_KEY or an `ant` login profile.
        self.client = anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()
        self.model = model

    def extract(self, images: list[Image]) -> ExtractedStatement:
        content: list[dict] = [
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": img.media_type,
                    "data": base64.standard_b64encode(img.data).decode("ascii"),
                },
            }
            for img in images
        ]
        content.append({"type": "text", "text": "Extract the holdings from these screenshots."})

        try:
            response = self.client.beta.messages.parse(
                model=self.model,
                max_tokens=16000,
                system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": content}],
                output_format=ExtractedStatement,
                # Reading values off a screenshot is extraction, not deep reasoning.
                output_config={"effort": "low"},
                # On a safety decline, retry server-side on Anthropic's recommended model.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except (anthropic.AuthenticationError, TypeError) as exc:
            # The SDK raises TypeError when no credential source is configured at all. The
            # setting to fill (AM_ANTHROPIC_API_KEY) is in `.env.example`, not on the screen.
            log.warning("screenshot reader: API key missing or invalid (%s)", type(exc).__name__)
            raise DomainError(READER_NOT_SET_UP, code="reader_not_configured") from exc
        except anthropic.BadRequestError as exc:
            log.warning("screenshot reader: image rejected: %s", exc.message)
            raise DomainError(IMAGE_NOT_READABLE, code="image_not_readable") from exc
        except anthropic.RateLimitError as exc:
            log.warning("screenshot reader: rate limited")
            raise UpstreamError(READER_BUSY, code="reader_busy") from exc
        except anthropic.APIStatusError as exc:
            log.warning("screenshot reader: API error %s", exc.status_code)
            raise UpstreamError(READER_DOWN, code="reader_unavailable") from exc
        except anthropic.APIConnectionError as exc:
            log.warning("screenshot reader: connection failed: %s", exc)
            raise UpstreamError(READER_UNREACHABLE, code="reader_unavailable") from exc

        if response.stop_reason == "refusal":
            log.warning("screenshot reader: request declined")
            raise DomainError(SCREENSHOT_DECLINED, code="screenshot_declined")
        if response.stop_reason == "max_tokens" or response.parsed_output is None:
            log.warning("screenshot reader: incomplete result (%s)", response.stop_reason)
            raise UpstreamError(RESULT_CUT_OFF, code="reader_incomplete")
        return response.parsed_output


class OllamaExtractor:
    """Local vision model served by Ollama (https://ollama.com), using its JSON-schema output."""

    def __init__(self, model: str, base_url: str = "http://localhost:11434") -> None:
        self.model = model
        self.base_url = base_url.rstrip("/")
        # The first call loads the model into GPU memory, which can take a while.
        self.http = httpx.Client(timeout=300)

    def status(self) -> tuple[bool, str | None]:
        """(ready, problem). Ready means the server answers and the model is downloaded."""
        try:
            res = self.http.get(f"{self.base_url}/api/tags", timeout=3)
        except httpx.HTTPError:
            return False, "Ollama가 실행 중이 아닙니다. Ollama 앱을 실행하세요."
        names = {m.get("name") for m in res.json().get("models", [])}
        if self.model not in names and f"{self.model}:latest" not in names:
            return False, f"모델이 없습니다. 터미널에서 `ollama pull {self.model}`을 실행하세요."
        return True, None

    def extract(self, images: list[Image]) -> ExtractedStatement:
        body = {
            "model": self.model,
            "stream": False,
            "format": ExtractedStatement.model_json_schema(),
            "options": {"temperature": 0},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": "Extract the holdings from these screenshots. Reply with JSON only.",
                    "images": [base64.standard_b64encode(i.data).decode("ascii") for i in images],
                },
            ],
        }
        try:
            res = self.http.post(f"{self.base_url}/api/chat", json=body)
        except httpx.ConnectError as exc:
            log.warning("local screenshot reader: not running (%s)", exc)
            raise UpstreamError(LOCAL_READER_NOT_RUNNING, code="reader_unavailable") from exc
        except httpx.HTTPError as exc:
            log.warning("local screenshot reader: request failed: %s", exc)
            raise UpstreamError(LOCAL_READER_FAILED, code="reader_unavailable") from exc
        if res.status_code == 404:
            # The pull command is on the import page's setup guide (`status().problem`).
            log.warning("local screenshot reader: model %s not downloaded", self.model)
            raise DomainError(LOCAL_MODEL_MISSING, code="reader_not_configured")
        if res.status_code != 200:
            log.warning("local screenshot reader: error %s: %s", res.status_code, res.text[:200])
            raise UpstreamError(LOCAL_READER_FAILED, code="reader_unavailable")
        try:
            return ExtractedStatement.model_validate_json(res.json()["message"]["content"])
        except (KeyError, ValidationError) as exc:
            log.warning("local screenshot reader: unreadable result: %s", exc)
            raise UpstreamError(RESULT_UNREADABLE, code="reader_incomplete") from exc


DEMO_STATEMENT = ExtractedStatement(
    broker="데모 증권",
    holdings=[
        ExtractedHolding(
            ticker_shown=False,
            name="애플",
            ticker="AAPL",
            asset_type="stock",
            quantity="12",
            avg_price_usd="231.40",
            avg_price_krw=None,
            cost_krw="3,840,000",
            market_value_krw=None,
            pnl_krw=None,
            return_pct=None,
            confidence="high",
        ),
        ExtractedHolding(
            ticker_shown=False,
            name="엔비디아",
            ticker="NVDA",
            asset_type="stock",
            quantity="25",
            avg_price_usd="128.75",
            avg_price_krw=None,
            cost_krw="4,410,000",
            market_value_krw=None,
            pnl_krw=None,
            return_pct=None,
            confidence="high",
        ),
        ExtractedHolding(
            ticker_shown=False,
            name="비트코인",
            ticker="BTC",
            asset_type="crypto",
            quantity="0.031",
            avg_price_usd=None,
            avg_price_krw=None,
            cost_krw="3,520,000",
            market_value_krw=None,
            pnl_krw=None,
            return_pct=None,
            confidence="medium",
        ),
        ExtractedHolding(
            ticker_shown=False,
            name="팔란티어",
            ticker="PLTR",
            asset_type="stock",
            quantity="40",
            avg_price_usd="92.10",
            avg_price_krw=None,
            cost_krw=None,
            market_value_krw=None,
            pnl_krw=None,
            return_pct=None,
            confidence="low",
        ),
    ],
)


class FakeExtractor:
    """Returns a fixed statement; used by tests and when developing without an API key."""

    def __init__(self, statement: ExtractedStatement = DEMO_STATEMENT) -> None:
        self.statement = statement
        # Only the number of images per call is kept: a demo server must not retain uploads.
        self.calls: list[int] = []

    def extract(self, images: list[Image]) -> ExtractedStatement:
        self.calls.append(len(images))
        return self.statement
