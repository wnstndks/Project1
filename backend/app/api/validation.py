"""Request-validation refusals of the coach routes as one plain Korean sentence (ISSUE-090).

The schemas check ranges and types before a service sees the request (`goal_krw` below 0, a
cash amount that is not a number, a what-if weight that is not a number). FastAPI answers
those with a list in English that names the field ("Input should be greater than or equal to
0", loc `goal_krw`), which no screen may show. Under `/api/coach` the first problem becomes
one sentence that names the field by its on-screen label (the engine's `INPUT_FIELD_LABELS_KO`
and sentences), with `code="invalid_input"`. Every other route keeps FastAPI's own answer.
"""

import math
from collections.abc import Mapping, Sequence

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.services.coach import MONTH_FORMAT_KO
from app.strategy import coach as engine

COACH_PREFIX = "/api/coach"
INVALID_INPUT_CODE = "invalid_input"

# Query parameters of the coach routes that the engine's label table does not name.
EXTRA_LABELS_KO: dict[str, str] = {
    "weights_pct": "비중",
    "symbols": "종목",
    "amount_krw": "넣을 금액",
    "month": "달",
    "name": "기준",
    "detail": "메모",
}
FALLBACK_LABEL_KO = "입력한 값"
MISSING_KO = "{label} 칸을 채워 주세요"
GREATER_THAN_KO = "{label}에는 {lo}보다 큰 숫자를 적어 주세요"
LESS_THAN_KO = "{label}에는 {hi}보다 작은 숫자를 적어 주세요"
# Won amounts: the ceiling said in won the way people read it ("1,000억원"), never "1e+11".
AT_MOST_WON_KO = "{label}에는 {hi} 이하로 적어 주세요"
TOO_LONG_KO = "{label} 칸을 더 짧게 적어 주세요"
GENERIC_KO = "{label} 칸을 다시 확인해 주세요"
# A value outside the route's fixed choices (a preset name): "다시 골라 주세요", the same
# shape as the other input sentences (ISSUE-096).
CHOICE_KO: dict[str, str] = {"name": "기준 이름을 다시 골라 주세요"}
CHOICE_GENERIC_KO = "{label} 칸에서 다시 골라 주세요"
# A problem the request does not tie to a named field (a body that is not JSON or is a list):
# not "입력한 값의 값을…" (ISSUE-096).
GENERIC_UNLABELLED_KO = "입력한 내용을 다시 확인해 주세요"
# Fields whose values are won amounts.
WON_FIELDS = frozenset({"amount_krw", "goal_krw", "monthly_contribution_krw", "krw"})
# Fields that have their own sentence for a value the route's pattern refuses.
PATTERN_KO: dict[str, str] = {"month": MONTH_FORMAT_KO}


def _field(loc: Sequence[object]) -> str | None:
    """The last named part of the error's location (a list index is skipped)."""
    for part in reversed(loc):
        if isinstance(part, str) and part not in ("body", "query", "path"):
            return part
    return None


def _label(field: str | None) -> str:
    if field is None:
        return FALLBACK_LABEL_KO
    return engine.INPUT_FIELD_LABELS_KO.get(field) or EXTRA_LABELS_KO.get(field, FALLBACK_LABEL_KO)


def _bound(value: object) -> str:
    """A range bound as plain digits with thousands commas, never in scientific notation."""
    try:
        x = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return "0"
    if not math.isfinite(x):
        return "0"
    if x.is_integer():
        return f"{int(x):,}"
    return f"{x:,.6f}".rstrip("0").rstrip(".")


def _not_a_number(value: object) -> bool:
    """A value that went past the type check but is not a finite number ("nan", "inf")."""
    try:
        return not math.isfinite(float(value))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return False


def sentence_ko(error: Mapping[str, object]) -> str:
    """One validation error (pydantic's dict) as the sentence the screen shows."""
    field = _field(error.get("loc") or ())  # type: ignore[arg-type]
    label = _label(field)
    kind = str(error.get("type") or "")
    ctx = error.get("ctx") or {}
    assert isinstance(ctx, Mapping)
    if kind == "missing":
        return MISSING_KO.format(label=label)
    comparison = kind in ("greater_than_equal", "greater_than", "less_than_equal", "less_than")
    if comparison and _not_a_number(error.get("input")):
        return engine.INPUT_NOT_NUMBER_KO.format(label=label)
    if kind == "greater_than_equal":
        return engine.INPUT_AT_LEAST_KO.format(label=label, lo=_bound(ctx.get("ge")))
    if kind == "greater_than":
        return GREATER_THAN_KO.format(label=label, lo=_bound(ctx.get("gt")))
    if kind == "less_than_equal":
        if field in WON_FIELDS and not _not_a_number(ctx.get("le")):
            return AT_MOST_WON_KO.format(label=label, hi=engine.won_ko(float(ctx["le"])))  # type: ignore[arg-type]
        return engine.INPUT_AT_MOST_KO.format(label=label, hi=_bound(ctx.get("le")))
    if kind == "less_than":
        return LESS_THAN_KO.format(label=label, hi=_bound(ctx.get("lt")))
    if kind.startswith("date") or kind.startswith("datetime"):
        return engine.INPUT_NOT_DATE_KO.format(label=label)
    if kind in ("string_too_long", "too_long"):
        return TOO_LONG_KO.format(label=label)
    if kind.startswith(("decimal", "float", "int", "finite_number")):
        return engine.INPUT_NOT_NUMBER_KO.format(label=label)
    if kind == "string_pattern_mismatch" and field in PATTERN_KO:
        return PATTERN_KO[field]
    if kind in ("literal_error", "enum") and label != FALLBACK_LABEL_KO:
        return CHOICE_KO.get(field or "", CHOICE_GENERIC_KO.format(label=label))
    if label == FALLBACK_LABEL_KO:
        return GENERIC_UNLABELLED_KO
    return GENERIC_KO.format(label=label)


async def _coach_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    if not request.url.path.startswith(COACH_PREFIX):
        return await request_validation_exception_handler(request, exc)
    errors = exc.errors()
    detail = sentence_ko(errors[0]) if errors else GENERIC_UNLABELLED_KO
    return JSONResponse(status_code=422, content={"detail": detail, "code": INVALID_INPUT_CODE})


def install(app: FastAPI) -> None:
    app.add_exception_handler(RequestValidationError, _coach_validation_error)  # type: ignore[arg-type]
