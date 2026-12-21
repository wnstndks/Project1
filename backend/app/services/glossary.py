"""The glossary (plan L-2): one plain card per word the app uses, and for some words one
"내 돈으로 보면" example built from my own records.

The cards are static content (`app.learn.glossary`, the quant researcher's). The examples are
facts about my ledger and past prices, built only from what other services already compute:

- `sp500`: the same money in SPY on the days I traded (`BenchmarkService.compare`);
- `concentration`: the largest holding's weight, beside my own one-stock limit;
- `drawdown`: the largest holding, valued at what I hold now, through its deepest fall of the
  past year (`CoachService.price_facts_for`, the before-buy check's arithmetic);
- `fx`: the currency part of my P&L from the ledger (`Summary.fx_pnl_krw`);
- `etf`: which of my holdings are ETFs and what each holds (`data.etf_catalog`).

Not a signal, not a forecast and not advice. Past figures carry the past-is-not-future
caveat. No colour or arrows are sent: the screen shows these as plain sentences.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.data.etf_catalog import asset_kind, etf_info
from app.learn import glossary
from app.services.benchmarks import BenchmarkService
from app.services.coach import CoachService
from app.services.errors import DomainError, NotFoundError
from app.services.limits import effective_limits, recorded_cash_krw
from app.services.portfolio import Holding, PortfolioService
from app.services.stress import CASH_EXCLUDED_KO, StressService
from app.strategy import coach as engine
from app.strategy.caps import holding_shares
from app.strategy.risk import INDEX_FUNDS

log = logging.getLogger(__name__)

PAST_CAVEAT_KO = "지난 가격으로 계산한 사실이에요. 과거는 미래를 보장하지 않습니다."
NO_EXAMPLE_KO = "이 말은 내 기록으로 보여 줄 예시가 없어요."
NO_HOLDINGS_KO = "아직 넣은 종목이 없어 내 기록으로 볼 예시가 없어요."
NO_DATES_KO = (
    "모든 거래가 같은 날이라 비교할 기간이 없어요. 가져오기에서 '대략 언제 샀어요?'를 고르면 "
    "계산돼요."
)
NO_BENCHMARK_KO = "SPY 시세를 불러오지 못해 계산하지 못했어요."
SP500_LINE_KO = (
    "내가 산 날마다 같은 돈을 S&P500을 따라가는 ETF인 SPY에 넣었다면 지금 {other}이에요."
)
SP500_MINE_KO = "내 투자는 지금 {mine}이에요."
SP500_NOTE_KO = "수수료·세금은 빼고 계산했어요."
# No particle right after a ticker: "AAPL이" and "NVDA이" cannot both be right (ISSUE-125).
TOP_WEIGHT_KO = "가장 큰 종목은 {symbol}, 내 투자의 {pct}%예요."
# With written-down cash: over the same whole as the cap in the next line (ISSUE-123).
TOP_WEIGHT_CASH_KO = "가장 큰 종목은 {symbol}, 현금까지 넣은 전체의 {pct}%예요."
# Fits a saved standard and the default one alike: no "내 기준" (ISSUE-117).
CAP_KO = "지금 점검 기준의 한 종목 최대 비중은 {cap}%예요."
# A broad index fund has its own cap, the one every other screen uses for it (ISSUE-131).
CAP_INDEX_KO = "지금 점검 기준의 지수 ETF 최대 비중은 {cap}%예요."
DRAWDOWN_LINE_KO = "{symbol} 지금 가진 만큼({amount})을 들고 있었다면, {sentence}."
DRAWDOWN_NONE_KO = "{symbol}의 지난 가격을 불러오지 못했어요: {reason}"
FX_LINE_KO = "달러로 산 종목에서 환율이 움직여 생긴 손익이 지금 {sign}{amount}이에요."
FX_ZERO_KO = "달러로 산 종목에서 환율 때문에 생긴 손익은 지금 거의 없어요."
FX_NONE_KO = "달러로 산 종목이 없어 환율 때문에 생기는 손익이 없어요."
ETF_LINE_KO = "{symbol}: {line}"
ETF_UNKNOWN_KO = "{symbol}: ETF예요. 안에 무엇이 들었는지는 운용사 설명을 확인해 주세요."
ETF_NONE_KO = "지금 가진 종목 중 ETF는 없어요."
# `drawdown` from "과거 폭락이 지금 내 돈에 오면" (plan M-B): the deepest of the past crashes
# that covers most of my money, applied to what I hold now.
STRESS_DRAWDOWN_KO = (
    "{name}({start}~{end}) 때처럼 내려가면, 지금 내 돈 {now}이 가장 낮을 때 {trough}이 돼요."
)
STRESS_DROP_PCT_KO = "그때 고점 대비 {pct}% 하락이에요."
STRESS_LEFT_OUT_KO = "그때 시세가 없는 {amount}은 빼고 계산했어요."
# A scenario stands in for "my money" only when it covers this much of it (the stress
# module's own threshold for comparing with the tolerance).
STRESS_MIN_COVERAGE_PCT = 75.0


def _month_ko(d: date) -> str:
    return f"{d.year}년 {d.month}월"


@dataclass(frozen=True)
class Mine:
    term_id: str
    example_kind: str | None
    available: bool
    lines_ko: tuple[str, ...]
    caveat_ko: str | None
    reason_ko: str | None


def _display(symbol: str) -> str:
    return symbol.removesuffix("-USD")


class GlossaryService:
    def __init__(
        self,
        portfolio: PortfolioService,
        benchmarks: BenchmarkService,
        coach: CoachService,
        stress: StressService | None = None,
    ) -> None:
        self.portfolio = portfolio
        self.benchmarks = benchmarks
        self.coach = coach
        self.stress = stress

    def terms(self) -> dict:
        return {
            "terms": [glossary.to_dict(t) for t in glossary.GLOSSARY.values()],
            "load_errors": [
                {"id": k, "error": v} for k, v in sorted(glossary.GLOSSARY_LOAD_ERRORS.items())
            ],
        }

    def mine(self, term_id: str) -> Mine:
        term = glossary.get_term(term_id)
        if term is None:
            raise NotFoundError(f"'{term_id}' 용어를 찾을 수 없습니다", code="unknown_term")
        kind = term.example_kind
        if kind is None:
            return Mine(term.id, None, False, (), None, NO_EXAMPLE_KO)
        holdings = [h for h in self.portfolio.holdings() if h.quantity > 0]
        if not holdings and kind != "fx":
            return Mine(term.id, kind, False, (), None, NO_HOLDINGS_KO)
        build = {
            "sp500": self._sp500,
            "concentration": self._concentration,
            "drawdown": self._drawdown,
            "fx": self._fx,
            "etf": self._etf,
        }[kind]
        return build(term.id, holdings)

    # --- the five examples -----------------------------------------------------------------

    def _sp500(self, term_id: str, _: list[Holding]) -> Mine:
        result = self.benchmarks.compare(["SPY"])
        mine = result.mine
        if len({p.date for p in mine}) < 2:
            return Mine(term_id, "sp500", False, (), None, NO_DATES_KO)
        points = result.benchmarks[0].points if result.benchmarks else []
        if not points:
            return Mine(term_id, "sp500", False, (), None, NO_BENCHMARK_KO)
        last = points[-1]
        mine_at = [p for p in mine if p.date <= last.date]
        if not mine_at:
            return Mine(term_id, "sp500", False, (), None, NO_BENCHMARK_KO)
        lines = (
            SP500_LINE_KO.format(other=engine.won_ko(max(last.value_krw, 0.0))),
            SP500_MINE_KO.format(mine=engine.won_ko(max(mine_at[-1].market_value_krw, 0.0))),
            SP500_NOTE_KO,
        )
        return Mine(term_id, "sp500", True, lines, PAST_CAVEAT_KO, None)

    def _concentration(self, term_id: str, holdings: list[Holding]) -> Mine:
        top = max(holdings, key=lambda h: h.weight)
        cash_krw = recorded_cash_krw(self.coach.db, self.coach.market)
        if cash_krw:
            values = {h.symbol: float(h.market_value_krw) for h in holdings}
            words, pct = TOP_WEIGHT_CASH_KO, holding_shares(values, cash_krw)[top.symbol]
        else:
            words, pct = TOP_WEIGHT_KO, float(top.weight)
        lines = [words.format(symbol=_display(top.symbol), pct=f"{pct:.0f}")]
        try:
            self.coach.get_policy()  # unreadable: no cap line, as the coach refuses it too
            limits = effective_limits(self.coach.db, self.coach.settings)
            # The cap of this very symbol: an index fund has its own (ISSUE-131).
            cap: float | None = limits.symbol_cap(top.symbol) * 100
        except DomainError as exc:
            # A stored policy that cannot be read: the example goes without the cap line.
            log.warning("glossary concentration example without the cap: %s", exc)
            cap = None
        if cap is not None:
            cap_line = CAP_INDEX_KO if top.symbol in INDEX_FUNDS else CAP_KO
            lines.append(cap_line.format(cap=f"{float(cap):g}"))
        return Mine(term_id, "concentration", True, tuple(lines), None, None)

    def _stress_lines(self) -> tuple[str, ...] | None:
        """The deepest past crash that covers most of my money, as plain lines, or None when
        there is none (nothing usable, or the stress check could not run)."""
        if self.stress is None:
            return None
        try:
            report = self.stress.report()
        except (DomainError, ValueError) as exc:
            log.warning("stress example for the glossary failed: %s", exc)
            return None
        usable = [
            s
            for s in report["scenarios"]
            if s["drop_pct"] is not None
            and s["coverage_pct"] is not None
            and s["coverage_pct"] >= STRESS_MIN_COVERAGE_PCT
            and s["drop_krw"] > 0
        ]
        if not usable:
            return None
        s = max(usable, key=lambda x: (x["drop_pct"], x["id"]))
        lines = [
            STRESS_DRAWDOWN_KO.format(
                name=s["name_ko"],
                start=_month_ko(s["start"]),
                end=_month_ko(s["end"]),
                now=engine.won_ko(s["value_now_krw"]),
                trough=engine.won_ko(max(s["value_trough_krw"], 0.0)),
            ),
            STRESS_DROP_PCT_KO.format(pct=f"{s['drop_pct']:.0f}"),
        ]
        if s["excluded_value_krw"] >= 1:
            lines.append(STRESS_LEFT_OUT_KO.format(amount=engine.won_ko(s["excluded_value_krw"])))
        lines.append(CASH_EXCLUDED_KO)
        return tuple(lines)

    def _drawdown(self, term_id: str, holdings: list[Holding]) -> Mine:
        stress = self._stress_lines()
        if stress is not None:
            return Mine(term_id, "drawdown", True, stress, PAST_CAVEAT_KO, None)
        top = max(holdings, key=lambda h: h.weight)
        amount = float(top.market_value_krw)
        name = _display(top.symbol)
        if amount < 1:
            return Mine(term_id, "drawdown", False, (), None, NO_HOLDINGS_KO)
        facts, err = self.coach.price_facts_for(
            top.symbol, str(top.currency.value), amount, self.coach.today()
        )
        if facts is None:
            reason = DRAWDOWN_NONE_KO.format(symbol=name, reason=err)
            return Mine(term_id, "drawdown", False, (), None, reason)
        if not facts.usable or facts.worst_drop_pct is None or facts.worst_value_krw is None:
            reason = DRAWDOWN_NONE_KO.format(symbol=name, reason=facts.reason_ko)
            return Mine(term_id, "drawdown", False, (), None, reason)
        period = "지난 1년" if facts.full_year else "시세가 있는 기간"
        sentence = engine.worst_drop_sentence_ko(
            amount, facts.worst_value_krw, facts.worst_drop_pct, period
        )
        line = DRAWDOWN_LINE_KO.format(symbol=name, amount=engine.won_ko(amount), sentence=sentence)
        caveats = [c for c in facts.caveats_ko if c != engine.PRICE_FACTS_CAVEAT_KO]
        return Mine(term_id, "drawdown", True, (line, *caveats), PAST_CAVEAT_KO, None)

    def _fx(self, term_id: str, holdings: list[Holding]) -> Mine:
        if not any(str(h.currency.value) == "USD" for h in holdings):
            return Mine(term_id, "fx", True, (FX_NONE_KO,), None, None)
        fx = self.portfolio.summary().fx_pnl_krw
        if abs(fx) < Decimal("1000"):
            return Mine(term_id, "fx", True, (FX_ZERO_KO,), None, None)
        sign = "+" if fx > 0 else "−"
        line = FX_LINE_KO.format(sign=sign, amount=engine.won_ko(float(abs(fx))))
        return Mine(term_id, "fx", True, (line,), None, None)

    def _etf(self, term_id: str, holdings: list[Holding]) -> Mine:
        lines = []
        for h in holdings:
            if asset_kind(h.symbol) != "etf":
                continue
            info = etf_info(h.symbol)
            name = _display(h.symbol)
            if info is None:
                lines.append(ETF_UNKNOWN_KO.format(symbol=name))
            else:
                lines.append(ETF_LINE_KO.format(symbol=name, line=info.one_line_ko))
                if info.caution_ko:
                    lines.append(info.caution_ko)
        return Mine(term_id, "etf", True, tuple(lines) or (ETF_NONE_KO,), None, None)
