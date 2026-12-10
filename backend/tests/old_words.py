"""The shared list of old screen names and words, and the scan of server source for them.

The list is `frontend/src/lib/oldScreenWords.json`, read by this module and by
`frontend/src/lib/sourceWords.test.ts`, so a name added once is refused on both sides
(ISSUE-115: three lists that did not match let the same slip through three times).

The scan reads every string in `backend/app` from the syntax tree: plain strings, the literal
parts of f-strings and strings joined with `+`. Comments and docstrings (any string that stands
alone as a statement) are for engineers and are not read.
"""

import ast
import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
APP = REPO / "backend" / "app"
LIST_FILE = REPO / "frontend" / "src" / "lib" / "oldScreenWords.json"

OLD_WORDS: dict[str, str] = {
    entry["old"]: entry["now"]
    for entry in json.loads(LIST_FILE.read_text(encoding="utf-8"))["words"]
}

# (file under backend/app, word) → why that file may use it. An entry whose file no longer uses
# the word is stale and fails `test_old_words.py`.
EXEMPT: dict[tuple[str, str], str] = {
    ("learn/content/diversification_basics.py", "%포인트"): "두 비중의 차이를 세는 법을 가르침",
    ("learn/content/rebalancing_bands.py", "%포인트"): "허용 오차(이탈 폭)라는 개념을 가르침",
}

_HANGUL = re.compile(r"[가-힣]")
# A space in a name matches any run of whitespace: a line break inside the string hides nothing.
_PATTERNS = {old: re.compile(r"\s+".join(map(re.escape, old.split()))) for old in OLD_WORDS}


def old_words_in(text: str) -> list[str]:
    return [old for old, pattern in _PATTERNS.items() if pattern.search(text)]


def _joined(node: ast.expr) -> str | None:
    """The text of a string expression, "\\0" standing for each value put into it; None when
    the expression is not a string."""
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else None
    if isinstance(node, ast.JoinedStr):
        return "".join(
            v.value if isinstance(v, ast.Constant) and isinstance(v.value, str) else "\0"
            for v in node.values
        )
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _joined(node.left), _joined(node.right)
        if left is None and right is None:
            return None
        return (left if left is not None else "\0") + (right if right is not None else "\0")
    return None


def strings_in(source: str) -> list[tuple[int, int, str]]:
    """(first line, last line, text) of every string expression outside docstrings."""
    found: list[tuple[int, int, str]] = []

    def visit(node: ast.AST) -> None:
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            return  # a docstring or any other bare string
        if isinstance(node, ast.expr):
            text = _joined(node)
            if text is not None:
                found.append((node.lineno, node.end_lineno or node.lineno, text))
                # The values inside an f-string or a sum may hold strings of their own.
                for child in ast.walk(node):
                    if isinstance(child, ast.FormattedValue):
                        visit(child.value)
                    elif isinstance(child, ast.BinOp):
                        for side in (child.left, child.right):
                            if _joined(side) is None:
                                visit(side)
                return
        for child in ast.iter_child_nodes(node):
            visit(child)

    visit(ast.parse(source))
    return found


def app_sources() -> dict[str, str]:
    """Path under backend/app → source, for every Python file there."""
    return {
        path.relative_to(APP).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(APP.rglob("*.py"))
    }


def offenders(sources: dict[str, str]) -> list[str]:
    """`file:line  old → now` for every old word in a Korean string, exemptions aside."""
    out: list[str] = []
    for rel, source in sources.items():
        lines = source.splitlines()
        for first, last, text in strings_in(source):
            if not _HANGUL.search(text):
                continue
            for old in old_words_in(text):
                if (rel, old) in EXEMPT:
                    continue
                at = next((n for n in range(first, last + 1) if old in lines[n - 1]), first)
                hit = f"{rel}:{at}  {old} → {OLD_WORDS[old]}"
                if hit not in out:
                    out.append(hit)
    return out


def stale_exemptions(sources: dict[str, str]) -> list[str]:
    """Exemptions whose file is gone or no longer uses the word in a string."""
    return [
        f"{rel}: {old}"
        for rel, old in EXEMPT
        if not any(old in old_words_in(text) for _, _, text in strings_in(sources.get(rel, "")))
    ]
