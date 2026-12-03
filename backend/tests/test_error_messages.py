"""Every refusal the API sends is a plain Korean sentence the reader can act on (ISSUE-083).

The screen shows a server refusal as it is only when it reads as Korean (`errorLine` in
`frontend/src/lib/errorText.ts`); anything else becomes a generic "입력한 값을 확인해 주세요", and
the reason the reader must fix (sold more than held, a date in the future) is lost. So every
message given to `DomainError` and its subclasses in `app/services` and `app/api` is collected
from the source (AST, f-string placeholders filled with "0") and checked:

* it contains Hangul;
* it carries no trace a beginner cannot read: a backtick, a setting name (`AM_…`), a
  snake_case field name, three English words in a row, an exception or provider/model name;
* it has none of the words the coach and learn rules ban ("추천", "사세요", "오를", …) and not
  "사고 나면" (also read as 사고 = accident).

Messages in the files the app engineer rewrote must also end in "요" and must not paste an
exception's own text (`{exc}`) into the sentence.
"""

import ast
import re
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1] / "app"
SCANNED = [APP / "services", APP / "api"]
ROOTS = {"DomainError", "NotFoundError", "ConflictError", "UpstreamError"}

HANGUL = re.compile(r"[가-힣]")
RAW_TRACES = {
    "backtick": re.compile(r"`"),
    "setting name": re.compile(r"AM_[A-Z]"),
    "snake_case": re.compile(r"[a-z]+_[a-z]"),
    "three English words": re.compile(r"[A-Za-z]+\s+[A-Za-z]+\s+[A-Za-z]+"),
    "exception name": re.compile(r"Error|Exception|Traceback"),
    "provider or model": re.compile(
        r"yfinance|Yahoo|Upbit|Ollama|Claude|Anthropic|GDELT|FinBERT|LightGBM|OpenFIGI", re.I
    ),
}
BANNED = re.compile(r"추천|사세요|파세요|오를|예상 수익|사고 나면|사고 난")

# Files whose refusals the app engineer rewrote for ISSUE-083 (style: ends in "요", no `{exc}`).
REWRITTEN = {
    "services/ledger.py",
    "services/transactions.py",
    "services/corporate_actions.py",
    "services/benchmarks.py",
    "services/gurus.py",
    "services/rules.py",
    "services/predictions.py",
    "services/forecasts.py",
    "api/predictions.py",
}
EXC_PLACEHOLDER = re.compile(r"\{(exc|e|err|error)\b[^}]*\}|\{str\((exc|e|err)\)\}")


def _text(node: ast.AST, consts: dict[str, str], keep_source: bool = False) -> str | None:
    """A string literal, f-string, `+` of those, or a module constant. f-string placeholders
    become "0", or `{their source}` with `keep_source`."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        parts = []
        for v in node.values:
            if isinstance(v, ast.FormattedValue):
                parts.append("{" + ast.unparse(v.value) + "}" if keep_source else "0")
            else:
                parts.append(str(getattr(v, "value", "")))
        return "".join(parts)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        a, b = _text(node.left, consts, keep_source), _text(node.right, consts, keep_source)
        return None if a is None or b is None else a + b
    if isinstance(node, ast.Name):
        return consts.get(node.id)
    return None


def _module_constants(tree: ast.Module) -> dict[str, str]:
    out: dict[str, str] = {}
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
            target = stmt.targets[0]
            if isinstance(target, ast.Name):
                value = _text(stmt.value, out)
                if value is not None:
                    out[target.id] = value
    return out


def _trees() -> dict[Path, ast.Module]:
    return {
        p: ast.parse(p.read_text(encoding="utf-8"))
        for root in SCANNED
        for p in sorted(root.rglob("*.py"))
    }


def _error_classes(trees: dict[Path, ast.Module]) -> set[str]:
    """`DomainError` and every class in the app deriving from it (OversellError, …)."""
    names = set(ROOTS)
    changed = True
    while changed:
        changed = False
        for tree in trees.values():
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef) and node.name not in names:
                    bases = {
                        b.id if isinstance(b, ast.Name) else getattr(b, "attr", "")
                        for b in node.bases
                    }
                    if bases & names:
                        names.add(node.name)
                        changed = True
    return names


def _messages() -> list[tuple[str, int, str, str]]:
    """(file relative to app/, line, message with "0" placeholders, message with source)."""
    trees = _trees()
    classes = _error_classes(trees)
    out = []
    for path, tree in trees.items():
        rel = path.relative_to(APP).as_posix()
        consts = _module_constants(tree)
        error_class_bodies = [
            n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.name in classes
        ]
        super_calls = {
            id(c)
            for cls in error_class_bodies
            for c in ast.walk(cls)
            if isinstance(c, ast.Call)
            and isinstance(c.func, ast.Attribute)
            and c.func.attr == "__init__"
            and isinstance(c.func.value, ast.Call)
            and getattr(c.func.value.func, "id", None) == "super"
        }
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
            if name not in classes and id(node) not in super_calls:
                continue
            args = list(node.args) + [k.value for k in node.keywords if k.arg == "message"]
            if not args:
                continue
            text = _text(args[0], consts)
            if text is None:
                continue
            source = _text(args[0], consts, keep_source=True) or text
            out.append((rel, node.lineno, text, source))
    return out


MESSAGES = _messages()


def test_the_collector_finds_the_refusals():
    """Guard against a collector that silently finds nothing (a renamed class, a moved file)."""
    files = {m[0] for m in MESSAGES}
    assert len(MESSAGES) > 40
    assert {"services/ledger.py", "services/transactions.py", "services/coach.py"} <= files
    # The oversell message is built in OversellError.__init__, via super().__init__.
    assert any(m[0] == "services/ledger.py" and "팔 수 없어요" in m[2] for m in MESSAGES)


@pytest.mark.parametrize("rel,line,text,source", MESSAGES, ids=[f"{m[0]}:{m[1]}" for m in MESSAGES])
def test_refusal_is_plain_korean(rel, line, text, source):
    assert HANGUL.search(text), f"{rel}:{line} has no Korean: {text!r}"
    traces = [name for name, pattern in RAW_TRACES.items() if pattern.search(text)]
    assert not traces, f"{rel}:{line} carries {traces}: {text!r}"
    assert not BANNED.search(text), f"{rel}:{line} uses a banned word: {text!r}"


@pytest.mark.parametrize(
    "rel,line,text,source",
    [m for m in MESSAGES if m[0] in REWRITTEN],
    ids=[f"{m[0]}:{m[1]}" for m in MESSAGES if m[0] in REWRITTEN],
)
def test_rewritten_refusal_reads_as_a_sentence(rel, line, text, source):
    assert text.rstrip().rstrip(".").endswith("요"), f"{rel}:{line} does not end in 요: {text!r}"
    assert not EXC_PLACEHOLDER.search(source), f"{rel}:{line} pastes an exception: {source!r}"


def test_rule_check_sentences_are_plain_korean():
    """The rule check's history and skipped sentences are module constants shown as they are."""
    from app.services import rules

    for name in (
        "HISTORY_NOT_FOUND_KO",
        "HISTORY_UNAVAILABLE_KO",
        "HISTORY_EMPTY_KO",
        "SKIPPED_REASON_KO",
        "STORED_SETTINGS_INVALID_KO",
        "SETTINGS_INVALID_KO",
    ):
        text = getattr(rules, name)
        assert HANGUL.search(text) and text.rstrip(".").endswith("요"), name
        assert not [n for n, p in RAW_TRACES.items() if p.search(text)], name
    assert "AAPL 종목 규칙에" in rules._settings_problem_ko(
        ValueError("targets[AAPL].target_weight_pct must be a percentage in (0, 100)")
    )
    assert rules._settings_problem_ko(ValueError("crypto.cut_loss_pct must be …")).startswith(
        "코인 규칙에"
    )


class _DownMarket:
    """A provider outage for a known symbol (`PriceUnavailableError`, 502)."""

    def get_history(self, symbol, *args, **kwargs):
        from app.services.market_data import PriceUnavailableError

        raise PriceUnavailableError(symbol)


def test_provider_outage_reasons_carry_no_exception_name():
    """ISSUE-084: the reasons the rule check and the coach send to the screen when past prices
    cannot be had are plain words, never "(PriceUnavailableError)"."""
    from datetime import date

    from app.services.coach import CoachService
    from app.services.rules import RuleService

    rule_service = RuleService.__new__(RuleService)
    rule_service.market = _DownMarket()
    bars, reason = rule_service._bars("AAA", date(2026, 11, 30))
    assert bars is None and reason == rules_module().HISTORY_UNAVAILABLE_KO

    coach = CoachService.__new__(CoachService)
    coach.market = _DownMarket()
    series, reason = coach._bars("AAA", date(2026, 1, 1))
    assert series is None and HANGUL.search(reason)
    assert not [n for n, p in RAW_TRACES.items() if p.search(reason)], reason


def test_provider_outage_leaves_one_holding_empty_instead_of_failing():
    """ISSUE-084: a holding with nothing cached and the provider down gets no previous close and
    an empty mini chart; the rest of the summary still answers (no made-up values)."""
    from datetime import datetime

    from app.data.provider import Quote
    from app.services.portfolio import PortfolioService

    service = PortfolioService.__new__(PortfolioService)
    service.market = _DownMarket()
    quote = Quote("AAA", 10.0, datetime(2026, 11, 30, 15))
    assert service._prev_close("AAA", quote) is None

    from datetime import date
    from decimal import Decimal

    from app.db.models import AssetType, Currency
    from app.services.ledger import Position

    held = Position("AAA", AssetType.STOCK, currency=Currency.USD, quantity=Decimal(1))
    service._positions = lambda: {"AAA": held}
    service.today = lambda: date(2026, 11, 30)
    lines = service.sparklines()
    assert [(s.symbol, s.closes) for s in lines] == [("AAA", [])]


def rules_module():
    from app.services import rules

    return rules
