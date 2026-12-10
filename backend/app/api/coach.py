"""The portfolio coach (DECISIONS.md D-033): the user's own policy and the checks built on it.

Not a forecast, not a stock pick and not advice; nothing here places an order. The policy
routes are cheap; the others load years of bars and the rule checks, so they run off the
event loop.
"""

from fastapi import APIRouter, Depends, Query
from fastapi.concurrency import run_in_threadpool

from app.deps import get_coach_service, get_stress_service
from app.schemas.coach import (
    DiagnosisOut,
    PatternsOut,
    PolicyIn,
    PolicyOut,
    PresetIn,
    PresetsOut,
    PretradeOut,
    RebalanceOut,
    ReviewOut,
    WhatIfOut,
)
from app.schemas.stress import StressOut
from app.services.coach import PRETRADE_MAX_KRW, CoachService
from app.services.errors import DomainError
from app.services.stress import StressService

router = APIRouter(prefix="/coach", tags=["coach"])

WEIGHT_NOT_NUMBER_KO = "비중에는 숫자만 적어 주세요"


@router.get("/policy", response_model=PolicyOut)
def get_policy(service: CoachService = Depends(get_coach_service)):
    """The policy form's data. A stored row that cannot be read answers with the defaults and
    `stored_invalid`, so the form can be drawn and saving it repairs the row (ISSUE-092)."""
    return service.policy_payload(recover=True)


@router.put("/policy", response_model=PolicyOut)
def put_policy(body: PolicyIn, service: CoachService = Depends(get_coach_service)):
    return service.update_policy(
        body.policy.model_dump(), body.cash.model_dump() if body.cash is not None else None
    )


@router.get("/presets", response_model=PresetsOut)
def get_presets(service: CoachService = Depends(get_coach_service)):
    """The three "내 기준" choices and which one is in use."""
    return service.presets()


@router.put("/preset", response_model=PresetsOut)
def put_preset(body: PresetIn, service: CoachService = Depends(get_coach_service)):
    """Choose one of the three: its limits go into the policy and the rule settings."""
    return service.apply_preset(body.name)


@router.get("/diagnosis", response_model=DiagnosisOut)
async def get_diagnosis(service: CoachService = Depends(get_coach_service)):
    return await run_in_threadpool(service.diagnosis)


@router.get("/rebalance", response_model=RebalanceOut)
async def get_rebalance(service: CoachService = Depends(get_coach_service)):
    return await run_in_threadpool(service.rebalance)


@router.get("/patterns", response_model=PatternsOut)
async def get_patterns(service: CoachService = Depends(get_coach_service)):
    return await run_in_threadpool(service.patterns)


@router.get("/pretrade", response_model=PretradeOut)
async def get_pretrade(
    symbol: str = Query(min_length=1, max_length=20, description="A US ticker or one of the coins"),
    amount_krw: float = Query(gt=0, le=PRETRADE_MAX_KRW, description="The buy, in won"),
    service: CoachService = Depends(get_coach_service),
):
    """Before a buy (D-039): what this amount changes against the user's own policy. A read:
    nothing is placed or stored, so it also answers in the read-only demo (for the demo's
    own symbols; the `symbol` parameter goes through the demo guard)."""
    return await run_in_threadpool(service.pretrade, symbol, amount_krw)


def _csv(raw: str) -> list[str]:
    return [part.strip() for part in raw.split(",") if part.strip()]


@router.get("/what-if", response_model=WhatIfOut)
async def get_what_if(
    symbols: str = Query(min_length=1, max_length=4000, description="Comma-separated holdings"),
    weights_pct: str = Query(
        min_length=1,
        max_length=4000,
        description="Comma-separated weights in percent, in the order of `symbols`",
    ),
    service: CoachService = Depends(get_coach_service),
):
    """Today's weights against the ones given, over the diagnosis windows (D-039): how much
    each mix moved and its deepest fall, never a return. Held symbols only."""
    weights: list[float] = []
    for part in _csv(weights_pct):
        try:
            weights.append(float(part))
        except ValueError as exc:
            # What was typed is not repeated back (ISSUE-090).
            raise DomainError(WEIGHT_NOT_NUMBER_KO, code="invalid_what_if") from exc
    return await run_in_threadpool(service.what_if, _csv(symbols), weights)


@router.get("/stress", response_model=StressOut)
async def get_stress(service: StressService = Depends(get_stress_service)):
    """Past crashes applied to the money held today (plan M-B): fixed past windows, never a
    forecast. A read: the first call may load long index histories into the price cache."""
    return await run_in_threadpool(service.report)


@router.get("/review", response_model=ReviewOut)
async def get_review(
    month: str | None = Query(None, pattern=r"^\d{4}-\d{2}$", description="YYYY-MM"),
    service: CoachService = Depends(get_coach_service),
):
    return await run_in_threadpool(service.review, month)
