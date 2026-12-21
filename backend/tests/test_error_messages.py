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

Messages in the files the app engineer rewrote must also end in "요". No message anywhere in
`app/` may paste an exception's own text into the sentence, under whatever name it was caught,
through a local variable or a helper's parameter (ISSUE-094; exceptions in `EXC_ALLOWED`).
Error classes are found under their local names too (`DomainError as Refuse`), a helper's
parameters read the call's arguments, and a placeholder that is a text parameter of the raising
function is read once per caller (`PARAMS_ALLOWED` lists the ones no caller resolves).

The collector resolves a message built from string literals, f-strings, `+`, `%`, `.format()`
on a constant (placeholders become "0"), module constants and constants imported from another
`app` module (`engine.WHAT_IF_OVER_100_KO`), local variables assigned only such text, and calls
to a module-level helper whose every `return` is such text (each return is one message). A
class that builds its own message in `__init__` (`OversellError`) is checked at its
`super().__init__`, not at the call. A refusal whose message still cannot be resolved is never
skipped silently (ISSUE-086): it must be listed, with its reason, in `UNRESOLVED_ALLOWED`; a new
one fails, and a listed one that no longer exists fails too, so the list cannot go stale.
"""

import ast
import itertools
import re
from collections import Counter
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1] / "app"
# The whole app: a refusal raised outside services and api (`app/strategy`, `app/security`)
# reaches the screen the same way (ISSUE-094).
SCANNED = [APP]
ROOTS = {"DomainError", "NotFoundError", "ConflictError", "UpstreamError"}

# Refusals whose message the collector cannot read from the source, per `file:function`, with how
# many such calls the function has and why that is acceptable. Keep it short: prefer changing the
# code so the message goes through a Korean constant or helper the collector can read.
_INPUT_ERROR = (
    "the engine's InputError.message_ko, read in test_input_error_sentences_are_plain_korean"
)
UNRESOLVED_ALLOWED: dict[str, tuple[int, str]] = {
    "services/coach.py:CoachService.apply_preset": (1, _INPUT_ERROR),
    "services/coach.py:CoachService._validate_policy": (1, _INPUT_ERROR),
    "services/coach.py:CoachService._cash_record": (1, _INPUT_ERROR),
    "services/coach.py:CoachService.pretrade": (1, _INPUT_ERROR),
    "services/coach.py:CoachService.what_if": (1, _INPUT_ERROR),
}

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
# No refusal anywhere may paste an exception's own text (ISSUE-094: the rule used to cover a
# few files only). A refusal that must is listed here per `file:function` with the reason;
# `test_exc_allowed_lists_only_live_refusals` keeps the list from going stale.
EXC_ALLOWED: dict[str, str] = {}

# Text parameters of a raising function that no caller resolves to a constant, per
# `file:function:parameter`, with how many refusals use them and why that is acceptable.
_ROUTE_ID = (
    "a ticker or id the route took from its own path or body, shown back as the name the reader "
    "opened; never words from an exception or the engine"
)
PARAMS_ALLOWED: dict[str, tuple[int, str]] = {
    "api/predictions.py:training_status:symbol": (1, _ROUTE_ID),
    "services/corporate_actions.py:CorporateActionService.set_withholding:symbol": (1, _ROUTE_ID),
    "services/forecasts.py:ForecastService.forecast:symbol": (2, _ROUTE_ID),
    "services/glossary.py:GlossaryService.mine:term_id": (1, _ROUTE_ID),
    "services/learn.py:LearnService._lesson:lesson_id": (1, _ROUTE_ID),
    "services/predictions.py:_load:symbol": (1, _ROUTE_ID),
}
# The exception's own text: `{exc}`, `{exc!r}`, `{exc:…}`, `{exc.args…}`, `{str(exc)}`. A named
# field of the exception (`{exc.short}`, a number the engine put there) is not its text.
EXC_PLACEHOLDER = re.compile(
    r"\{(exc|e|err|error)(?:![rsa]|:[^}]*|\.args\b[^}]*)?\}|\{str\((exc|e|err|error)\)\}"
)


MAX_VARIANTS = 64
# `.format` fields ("{{" and "}}" are literal braces) and `%` conversions ("%%" is a literal %).
FORMAT_FIELD = re.compile(r"\{\{|\}\}|\{([^{}]*)\}")
PERCENT_FIELD = re.compile(r"%%|%(?:\([^)]*\))?[-#0 +]*(?:\*|\d+)?(?:\.\d+)?[diouxXeEfFgGcrsa]")
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)


def _product(parts: list[list[str]]) -> list[str]:
    return ["".join(p) for p in itertools.islice(itertools.product(*parts), MAX_VARIANTS)]


class _Module:
    """One parsed source file: module-level assignments, functions and `app` imports."""

    def __init__(self, path: Path, source: str | None = None):
        self.path = path
        self.tree = ast.parse(source if source is not None else path.read_text(encoding="utf-8"))
        self.parents = {c: n for n in ast.walk(self.tree) for c in ast.iter_child_nodes(n)}
        self.functions = {
            n.name: n
            for n in self.tree.body
            if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)
        }
        self.assigns: dict[str, ast.AST] = {}
        self.imports: dict[str, tuple[str, str | None]] = {}  # name -> (module, attribute)
        for stmt in self.tree.body:
            if isinstance(stmt, ast.Assign):
                for target in stmt.targets:
                    if isinstance(target, ast.Name):
                        self.assigns[target.id] = stmt.value
            elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                if stmt.value is not None:
                    self.assigns[stmt.target.id] = stmt.value
            elif isinstance(stmt, ast.ImportFrom) and stmt.level == 0 and stmt.module:
                if stmt.module == "app" or stmt.module.startswith("app."):
                    for a in stmt.names:
                        self.imports[a.asname or a.name] = (stmt.module, a.name)
            elif isinstance(stmt, ast.Import):
                for a in stmt.names:
                    if a.name.startswith("app.") and a.asname:
                        self.imports[a.asname] = (a.name, None)

    def scope(self, node: ast.AST) -> ast.AST | None:
        """The innermost function around `node` (None at module level)."""
        while node in self.parents:
            node = self.parents[node]
            if isinstance(node, FUNCTIONS):
                return node
        return None

    def enclosing_class(self, node: ast.AST) -> ast.ClassDef | None:
        while node in self.parents:
            node = self.parents[node]
            if isinstance(node, ast.ClassDef):
                return node
        return None

    def qualname(self, scope: ast.AST | None) -> str:
        names = []
        node = scope
        while node is not None:
            if isinstance(node, ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
                names.append(node.name)
            node = self.parents.get(node)
        return ".".join(reversed(names)) or "<module>"


_MODULES: dict[Path, _Module] = {}


def _module(path: Path) -> _Module:
    if path not in _MODULES:
        _MODULES[path] = _Module(path)
    return _MODULES[path]


def _module_path(dotted: str) -> Path | None:
    base = APP.parent.joinpath(*dotted.split("."))
    for p in (base.with_suffix(".py"), base / "__init__.py"):
        if p.is_file():
            return p
    return None


def _params(fn: ast.AST) -> set[str]:
    a = fn.args
    every = a.posonlyargs + a.args + a.kwonlyargs + [x for x in (a.vararg, a.kwarg) if x]
    return {x.arg for x in every}


def _bound_names(node: ast.AST) -> set[str]:
    """Names bound by a statement other than a plain assignment."""
    targets: list[ast.AST] = []
    if isinstance(node, ast.For | ast.AsyncFor | ast.NamedExpr | ast.comprehension):
        targets.append(node.target)
    elif isinstance(node, ast.With | ast.AsyncWith):
        targets += [i.optional_vars for i in node.items if i.optional_vars is not None]
    elif isinstance(node, ast.ExceptHandler) and node.name:
        return {node.name}
    return {x.id for t in targets for x in ast.walk(t) if isinstance(x, ast.Name)}


def _own_nodes(fn: ast.AST):
    """The nodes of a function body, without nested functions and classes."""
    stack = list(ast.iter_child_nodes(fn))
    while stack:
        node = stack.pop()
        yield node
        if not isinstance(node, FUNCTIONS + (ast.ClassDef,)):
            stack.extend(ast.iter_child_nodes(node))


# String methods that hand their receiver's text on.
TEXT_METHODS = frozenset(
    {"format", "join", "strip", "lstrip", "rstrip", "lower", "upper", "replace", "removesuffix"}
)


def _except_names(scope: ast.AST | None) -> set[str]:
    """Names bound by `except … as NAME` in a function body (any name, not only `exc`)."""
    if scope is None or isinstance(scope, ast.Lambda):
        return set()
    return {n.name for n in _own_nodes(scope) if isinstance(n, ast.ExceptHandler) and n.name}


def _bind_args(fn: ast.AST, call: ast.Call, mod: "_Module", scope: ast.AST | None) -> dict:
    """The call's arguments by the parameter of `fn` they fill: name -> (node, module, scope).
    A method called as `obj.name(…)` skips its `self`/`cls`."""
    a = fn.args
    positional = [x.arg for x in a.posonlyargs + a.args]
    if isinstance(call.func, ast.Attribute) and positional and positional[0] in ("self", "cls"):
        positional = positional[1:]
    out: dict = {}
    for name, arg in zip(positional, call.args, strict=False):
        if not isinstance(arg, ast.Starred):
            out[name] = (arg, mod, scope)
    for k in call.keywords:
        if k.arg:
            out[k.arg] = (k.value, mod, scope)
    return out


class _Resolver:
    """Every text a message expression can take, or None when one of them cannot be read.

    With `keep`, placeholders stay as `{their source}` (to spot a pasted `{exc}`): a placeholder
    that carries an exception, under whatever name it was caught (`except … as problem`) or
    through a local variable or a helper's parameter, is written `{exc}`. Otherwise a
    placeholder becomes its own resolved text when it has one, else "0".

    A module helper's parameters are bound to the call's arguments (`_ko("English")` reads the
    English). `bindings` pre-binds the parameters of the function that raises (from its call
    sites, see `_param_variants`); a parameter left unbound is recorded in `params_hit`."""

    def __init__(self, keep: bool, bindings: dict | None = None):
        self.keep = keep
        self.depth = 0
        self.bindings: dict[int, dict] = dict(bindings or {})
        self.params_hit: set[tuple[ast.AST, str]] = set()

    def _tainted(self, node: ast.AST, mod: _Module, scope: ast.AST | None, depth: int = 0) -> bool:
        """Whether an exception's own text reaches `node` whole: an `except` name (any name), a
        local variable assigned from one, or a bound helper parameter whose argument is one,
        through `str()`, f-strings, `+`, `.format` and the like. A named field (`exc.short`)
        or a value a function derives from the text (`_display(match.group(1))`) is not the
        exception's text; `exc.args` is."""
        if depth > 8 or scope is None or isinstance(scope, ast.Lambda):
            return False

        def again(n: ast.AST) -> bool:
            return self._tainted(n, mod, scope, depth + 1)

        if isinstance(node, ast.Name):
            if node.id in _except_names(scope):
                return True
            bound = self.bindings.get(id(scope), {}).get(node.id)
            if bound is not None and node.id in _params(scope):
                return self._tainted(bound[0], bound[1], bound[2], depth + 1)
            return any(
                again(s.value)
                for s in _own_nodes(scope)
                if isinstance(s, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == node.id for t in s.targets)
            )
        if isinstance(node, ast.Attribute):
            return node.attr == "args" and again(node.value)
        if isinstance(node, ast.Call):
            func = node.func
            if getattr(func, "id", None) in ("str", "repr", "format"):
                return any(again(a) for a in node.args)
            if isinstance(func, ast.Attribute) and func.attr in TEXT_METHODS:
                return again(func.value) or any(again(a) for a in node.args)
            return False
        if isinstance(node, ast.JoinedStr | ast.FormattedValue | ast.BinOp | ast.Subscript):
            return any(again(c) for c in ast.iter_child_nodes(node))
        if isinstance(node, ast.IfExp):
            return again(node.body) or again(node.orelse)
        return False

    def texts(self, node: ast.AST, mod: _Module, scope: ast.AST | None) -> list[str] | None:
        if self.depth > 25:
            return None
        self.depth += 1
        try:
            return self._texts(node, mod, scope)
        finally:
            self.depth -= 1

    def _placeholder(self, node: ast.AST, mod: _Module, scope: ast.AST | None) -> list[str]:
        if self.keep:
            # The exception's own text under whatever name it travels is written `{exc}`, so
            # `EXC_PLACEHOLDER` sees it (ISSUE-094: `except ValueError as problem`).
            if self._tainted(node, mod, scope):
                return ["{exc}"]
            return ["{" + ast.unparse(node) + "}"]
        return self.texts(node, mod, scope) or ["0"]

    def _texts(self, node: ast.AST, mod: _Module, scope: ast.AST | None) -> list[str] | None:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return [node.value]
        if isinstance(node, ast.JoinedStr):
            parts = []
            for v in node.values:
                if isinstance(v, ast.FormattedValue):
                    parts.append(self._placeholder(v.value, mod, scope))
                else:
                    parts.append([str(getattr(v, "value", ""))])
            return _product(parts)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            a, b = self.texts(node.left, mod, scope), self.texts(node.right, mod, scope)
            return None if a is None or b is None else _product([a, b])
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
            templates = self.texts(node.left, mod, scope)
            if templates is None:
                return None
            fill = self._placeholder(node.right, mod, scope)[0] if self.keep else "0"
            return [
                PERCENT_FIELD.sub(lambda m: "%" if m.group(0) == "%%" else fill, t)
                for t in templates
            ]
        if isinstance(node, ast.IfExp):
            a, b = self.texts(node.body, mod, scope), self.texts(node.orelse, mod, scope)
            return None if a is None or b is None else a + b
        if isinstance(node, ast.Call):
            return self._call(node, mod, scope)
        if isinstance(node, ast.Name):
            return self._name(node.id, mod, scope)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            target = self._imported_module(node.value.id, mod)
            if target is not None and node.attr in target.assigns:
                return self.texts(target.assigns[node.attr], target, None)
        return None

    def _imported_module(self, name: str, mod: _Module) -> _Module | None:
        if name not in mod.imports:
            return None
        module, attr = mod.imports[name]
        path = _module_path(module if attr is None else f"{module}.{attr}")
        return _module(path) if path is not None else None

    def _name(self, name: str, mod: _Module, scope: ast.AST | None) -> list[str] | None:
        if scope is not None and not isinstance(scope, ast.Lambda):
            if name in _params(scope):
                bound = self.bindings.get(id(scope), {}).get(name)
                if bound is not None:
                    return self.texts(bound[0], bound[1], bound[2])
                self.params_hit.add((scope, name))
                return None
            values: list[ast.AST] = []
            for n in _own_nodes(scope):
                if isinstance(n, ast.Assign) and any(
                    isinstance(t, ast.Name) and t.id == name for t in n.targets
                ):
                    values.append(n.value)
                elif (
                    isinstance(n, ast.AnnAssign | ast.AugAssign)
                    and getattr(n.target, "id", None) == name
                ):
                    if isinstance(n, ast.AugAssign) or n.value is None:
                        return None
                    values.append(n.value)
                elif name in _bound_names(n):
                    return None  # a loop, `with … as`, `:=` or `except … as`: not plain text
            if values:
                out: list[str] = []
                for v in values:
                    t = self.texts(v, mod, scope)
                    if t is None:
                        return None
                    out += t
                return out
        if name in mod.assigns:
            return self.texts(mod.assigns[name], mod, None)
        if name in mod.imports:
            module, attr = mod.imports[name]
            path = _module_path(module)
            if attr is not None and path is not None:
                target = _module(path)
                if attr in target.assigns:
                    return self.texts(target.assigns[attr], target, None)
        return None

    def _call(self, node: ast.Call, mod: _Module, scope: ast.AST | None) -> list[str] | None:
        func = node.func
        if isinstance(func, ast.Attribute) and func.attr == "format":
            templates = self.texts(func.value, mod, scope)
            if templates is None:
                return None
            kwargs = {k.arg: k.value for k in node.keywords if k.arg}
            out: list[str] = []
            for template in templates:
                parts: list[list[str]] = []
                pos = 0
                last = 0
                for m in FORMAT_FIELD.finditer(template):
                    parts.append([template[last : m.start()]])
                    last = m.end()
                    if m.group(1) is None:
                        parts.append([m.group(0)[0]])
                        continue
                    key = re.split(r"[.\[!:]", m.group(1), maxsplit=1)[0]
                    if key == "":
                        arg = node.args[pos] if pos < len(node.args) else None
                        pos += 1
                    elif key.isdigit():
                        i = int(key)
                        arg = node.args[i] if i < len(node.args) else None
                    else:
                        arg = kwargs.get(key)
                    if arg is None:
                        parts.append(["{" + m.group(1) + "}" if self.keep else "0"])
                    else:
                        parts.append(self._placeholder(arg, mod, scope))
                parts.append([template[last:]])
                out += _product(parts)
            return out
        target, fn = None, None
        if isinstance(func, ast.Name) and func.id in mod.functions:
            target, fn = mod, mod.functions[func.id]
        elif isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
            other = self._imported_module(func.value.id, mod)
            if other is not None and func.attr in other.functions:
                target, fn = other, other.functions[func.attr]
        if fn is None:
            return None
        returns = [n for n in _own_nodes(fn) if isinstance(n, ast.Return)]
        if not returns:
            return None
        # The helper's parameters read the call's arguments (ISSUE-094: an English argument
        # handed to a Korean helper). Parameters hit while a helper could not be read at all
        # are dropped: they never reach the message as text.
        saved_binding, saved_hits = self.bindings.get(id(fn)), set(self.params_hit)
        self.bindings[id(fn)] = _bind_args(fn, node, mod, scope)
        try:
            out = []
            for r in returns:
                t = None if r.value is None else self.texts(r.value, target, fn)
                if t is None:
                    self.params_hit = saved_hits
                    return None
                out += t
            return out
        finally:
            if saved_binding is None:
                self.bindings.pop(id(fn), None)
            else:
                self.bindings[id(fn)] = saved_binding


def _error_classes(mods: list[_Module]) -> set[str]:
    """`DomainError` and every class in the app deriving from it (OversellError, …)."""
    names = set(ROOTS)
    changed = True
    while changed:
        changed = False
        for mod in mods:
            for node in ast.walk(mod.tree):
                if isinstance(node, ast.ClassDef) and node.name not in names:
                    bases = {
                        b.id if isinstance(b, ast.Name) else getattr(b, "attr", "")
                        for b in node.bases
                    }
                    if bases & names:
                        names.add(node.name)
                        changed = True
    return names


def _is_super_init(node: ast.Call) -> bool:
    return (
        isinstance(node.func, ast.Attribute)
        and node.func.attr == "__init__"
        and isinstance(node.func.value, ast.Call)
        and getattr(node.func.value.func, "id", None) == "super"
    )


def _message_arg(node: ast.Call) -> ast.AST | None:
    args = list(node.args) + [k.value for k in node.keywords if k.arg == "message"]
    return args[0] if args else None


def _passes_through(mod: _Module, node: ast.Call) -> bool:
    """`super().__init__(message)` where `message` is the `__init__`'s own parameter: the class
    hands the caller's message on (DomainError), so the callers are checked instead."""
    arg, scope = _message_arg(node), mod.scope(node)
    return isinstance(arg, ast.Name) and scope is not None and arg.id in _params(scope)


def _builders(mods: list[_Module], classes: set[str]) -> set[str]:
    """Error classes that make their own message in `__init__` (`OversellError(symbol, …)`):
    the arguments at the call are not the message; the `super().__init__` is checked."""
    kinds: dict[str, str] = {}
    bases: dict[str, set[str]] = {}
    for mod in mods:
        for node in ast.walk(mod.tree):
            if not (isinstance(node, ast.ClassDef) and node.name in classes):
                continue
            bases[node.name] = {
                getattr(b, "id", None) or getattr(b, "attr", "") for b in node.bases
            }
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == "__init__":
                    supers = [
                        c for c in ast.walk(item) if isinstance(c, ast.Call) and _is_super_init(c)
                    ]
                    through = supers and all(_passes_through(mod, c) for c in supers)
                    kinds[node.name] = "pass" if through else "build"
    changed = True
    while changed:
        changed = False
        for name, parents in bases.items():
            if name not in kinds:
                inherited = {kinds[p] for p in parents if p in kinds}
                if inherited:
                    kinds[name] = "build" if "build" in inherited else "pass"
                    changed = True
    return {n for n, k in kinds.items() if k == "build"}


def _aliases(mod: _Module, classes: set[str]) -> dict[str, str]:
    """Local names of the error classes in one module: `from … import DomainError as Refuse`
    and `Refuse = DomainError` (ISSUE-094)."""
    out = {name: attr for name, (_, attr) in mod.imports.items() if attr in classes}
    for name, value in mod.assigns.items():
        if isinstance(value, ast.Name) and value.id in classes:
            out[name] = value.id
    return out


# Parameter types whose value is never words (a count, an amount, a date): a placeholder of
# such a parameter needs no caller.
NOT_TEXT_TYPES = re.compile(r"^(int|float|Decimal|bool|date|datetime)\b")


def _text_param(fn: ast.AST, name: str) -> bool:
    a = fn.args
    for x in a.posonlyargs + a.args + a.kwonlyargs:
        if x.arg == name:
            return x.annotation is None or not NOT_TEXT_TYPES.match(ast.unparse(x.annotation))
    return True


def _call_sites(mods: list[_Module], fn: ast.AST) -> list[tuple[_Module, ast.Call]]:
    """Calls of `fn` by its name anywhere in the scanned code (`f(…)` for a module function,
    `obj.f(…)` for a method)."""
    out = []
    for m in mods:
        for c in ast.walk(m.tree):
            if not isinstance(c, ast.Call):
                continue
            if getattr(c.func, "id", None) == fn.name or getattr(c.func, "attr", None) == fn.name:
                out.append((m, c))
    return out


def _param_variants(mods, mod, arg, scope, hits, keep):
    """ISSUE-094: a message whose placeholder is a parameter of the function that raises is
    read again once per call site, with the parameter bound to that caller's argument. Returns
    (texts, parameters no caller resolves)."""
    texts: list[str] = []
    unresolved: set[str] = set()
    for fn, pname in hits:
        if not _text_param(fn, pname):
            continue
        sites = _call_sites(mods, fn)
        resolved_any = False
        for cmod, call in sites:
            bound = _bind_args(fn, call, cmod, cmod.scope(call)).get(pname)
            if bound is None:
                continue
            r = _Resolver(keep=keep, bindings={id(fn): {pname: bound}})
            t = r.texts(arg, mod, scope)
            if t is None or (not keep and _Resolver(keep=False).texts(*bound) is None):
                unresolved.add(pname)
                continue
            texts += t
            resolved_any = True
        if not resolved_any:
            unresolved.add(pname)
    return texts, unresolved


def _collect(
    mods: list[_Module] | None = None,
) -> tuple[list[tuple[str, int, str, str, str]], Counter, Counter]:
    """Messages as (file relative to app/, line, text with placeholders filled, text with
    placeholder sources, file:function); the refusals whose message could not be read, per
    file:function; and the text parameters of the raising function that no caller resolves,
    per file:function:parameter. `mods` defaults to every file under `SCANNED`."""
    if mods is None:
        mods = [_module(p) for root in SCANNED for p in sorted(root.rglob("*.py"))]
    classes = _error_classes(mods)
    builders = _builders(mods, classes)
    out: list[tuple[str, int, str, str, str]] = []
    unresolved: Counter = Counter()
    params: Counter = Counter()
    for mod in mods:
        rel = mod.path.relative_to(APP).as_posix()
        aliases = _aliases(mod, classes)
        for node in ast.walk(mod.tree):
            if not isinstance(node, ast.Call):
                continue
            if _is_super_init(node):
                cls = mod.enclosing_class(node)
                if cls is None or cls.name not in classes or _passes_through(mod, node):
                    continue
            else:
                name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
                name = aliases.get(name, name)
                if name not in classes or name in builders:
                    continue
            arg = _message_arg(node)
            if arg is None:
                continue
            scope = mod.scope(node)
            r = _Resolver(keep=False)
            texts = r.texts(arg, mod, scope)
            if texts is None:
                unresolved[f"{rel}:{mod.qualname(scope)}"] += 1
                continue
            keep = _Resolver(keep=True)
            sources = keep.texts(arg, mod, scope) or texts
            hits = {(fn, p) for fn, p in r.params_hit if fn is scope}
            if hits:
                more, missing = _param_variants(mods, mod, arg, scope, hits, keep=False)
                texts = texts + more
                more_src, _ = _param_variants(mods, mod, arg, scope, hits, keep=True)
                sources = sources + more_src
                for p in missing:
                    params[f"{rel}:{mod.qualname(scope)}:{p}"] += 1
            source = " | ".join(dict.fromkeys(sources))
            qual = f"{rel}:{mod.qualname(scope)}"
            out += [(rel, node.lineno, text, source, qual) for text in dict.fromkeys(texts)]
    return out, unresolved, params


MESSAGES, UNRESOLVED, UNRESOLVED_PARAMS = _collect()


def test_the_collector_finds_the_refusals():
    """Guard against a collector that silently finds nothing (a renamed class, a moved file)."""
    files = {m[0] for m in MESSAGES}
    assert len(MESSAGES) > 40
    assert {"services/ledger.py", "services/transactions.py", "services/coach.py"} <= files
    # Outside services and api too (ISSUE-094): the demo guard's refusal lives in app/security.
    assert "security/demo.py" in files
    # The oversell message is built in OversellError.__init__, via super().__init__.
    assert any(m[0] == "services/ledger.py" and "팔 수 없어요" in m[2] for m in MESSAGES)


def test_no_refusal_is_skipped_silently():
    """ISSUE-086: a refusal whose message the collector cannot read is listed with its reason,
    and the list holds nothing that is no longer there."""
    allowed = Counter({k: n for k, (n, _) in UNRESOLVED_ALLOWED.items()})
    new = UNRESOLVED - allowed
    gone = allowed - UNRESOLVED
    assert not new, (
        f"refusal messages the test cannot read: {dict(new)}. Build them from a Korean constant "
        "or helper (or list them in UNRESOLVED_ALLOWED with the reason)."
    )
    assert not gone, f"UNRESOLVED_ALLOWED lists calls that are no longer there: {dict(gone)}"
    assert all(reason.strip() for _, reason in UNRESOLVED_ALLOWED.values())


def test_the_collector_reads_every_message_shape():
    """The shapes that used to be skipped (ISSUE-086) are read, and the ones it cannot read are
    reported, never dropped. Checked on a small module written for the purpose."""
    import textwrap

    source = textwrap.dedent(
        """
        from app.services.errors import DomainError
        from app.services import rules as svc

        HELLO_KO = "안녕 {name}"

        def _helper(flag):
            if flag:
                return f"{flag} 하나예요"
            return HELLO_KO.format(name="둘")

        def shapes(exc, flag):
            msg = "지역 변수예요"
            raise DomainError(msg)
            raise DomainError(HELLO_KO.format(name=flag))
            raise DomainError("퍼센트 %s예요" % flag)
            raise DomainError(_helper(flag))
            raise DomainError(svc.HISTORY_EMPTY_KO)
            raise DomainError(str(exc))
            raise DomainError(exc.args[0])
        """
    )
    mod = _Module(APP / "services" / "_shapes_probe.py", source)
    found, missing = [], 0
    for node in ast.walk(mod.tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "DomainError":
            texts = _Resolver(keep=False).texts(_message_arg(node), mod, mod.scope(node))
            if texts is None:
                missing += 1
            else:
                found += texts
    assert sorted(found) == sorted(
        [
            "지역 변수예요",
            "안녕 0",
            "퍼센트 0예요",
            "0 하나예요",  # both returns of the helper
            "안녕 둘",
            rules_module().HISTORY_EMPTY_KO,
        ]
    )
    assert missing == 2  # str(exc) and exc.args[0]: reported, not dropped


@pytest.mark.parametrize(
    "rel,line,text,source,qual", MESSAGES, ids=[f"{m[0]}:{m[1]}" for m in MESSAGES]
)
def test_refusal_is_plain_korean(rel, line, text, source, qual):
    assert HANGUL.search(text), f"{rel}:{line} has no Korean: {text!r}"
    traces = [name for name, pattern in RAW_TRACES.items() if pattern.search(text)]
    assert not traces, f"{rel}:{line} carries {traces}: {text!r}"
    assert not BANNED.search(text), f"{rel}:{line} uses a banned word: {text!r}"


@pytest.mark.parametrize(
    "rel,line,text,source,qual",
    [m for m in MESSAGES if m[0] in REWRITTEN],
    ids=[f"{m[0]}:{m[1]}" for m in MESSAGES if m[0] in REWRITTEN],
)
def test_rewritten_refusal_reads_as_a_sentence(rel, line, text, source, qual):
    assert text.rstrip().rstrip(".").endswith("요"), f"{rel}:{line} does not end in 요: {text!r}"


@pytest.mark.parametrize(
    "rel,line,text,source,qual", MESSAGES, ids=[f"{m[0]}:{m[1]}" for m in MESSAGES]
)
def test_refusal_pastes_no_exception_text(rel, line, text, source, qual):
    """Everywhere in the app, not only in the rewritten files (ISSUE-094); a refusal that may
    is listed in `EXC_ALLOWED` with its reason."""
    if qual in EXC_ALLOWED:
        return
    assert not EXC_PLACEHOLDER.search(source), f"{rel}:{line} pastes an exception: {source!r}"


def test_exc_allowed_lists_only_live_refusals():
    """A listed refusal that no longer pastes an exception (or no longer exists) fails, so the
    list cannot go stale."""
    pasting = {m[4] for m in MESSAGES if EXC_PLACEHOLDER.search(m[3])}
    assert set(EXC_ALLOWED) <= pasting, set(EXC_ALLOWED) - pasting
    assert all(reason.strip() for reason in EXC_ALLOWED.values())


def test_every_parameter_placeholder_is_read_from_its_callers():
    """ISSUE-094: a refusal whose text placeholder is a parameter of the function that raises
    (`f"…{reason}"`) is read once per caller with that caller's argument (so an English
    argument fails `test_refusal_is_plain_korean`). A parameter no caller resolves is listed in
    `PARAMS_ALLOWED` with the reason; a new one fails, and a listed one that is gone fails."""
    allowed = Counter({k: n for k, (n, _) in PARAMS_ALLOWED.items()})
    new = UNRESOLVED_PARAMS - allowed
    gone = allowed - UNRESOLVED_PARAMS
    assert not new, (
        f"parameter placeholders no caller resolves: {dict(new)}. Pass a Korean constant, or "
        "list them in PARAMS_ALLOWED with the reason."
    )
    assert not gone, f"PARAMS_ALLOWED lists parameters that are no longer there: {dict(gone)}"
    assert all(reason.strip() for _, reason in PARAMS_ALLOWED.values())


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


def test_input_error_sentences_are_plain_korean():
    """ISSUE-090: the coach service shows the engine's `InputError.message_ko` as it is (the
    calls listed in UNRESOLVED_ALLOWED). Every `InputError(...)` in the engine is read here with
    the same resolver: each must resolve and be one plain Korean sentence ending in "요", and
    the labels it names fields by carry no English."""
    from app.strategy import coach as engine

    mod = _module(APP / "strategy" / "coach.py")
    found, unread = [], []
    for node in ast.walk(mod.tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "InputError":
            texts = _Resolver(keep=False).texts(_message_arg(node), mod, mod.scope(node))
            if texts is None:
                unread.append(node.lineno)
            else:
                found += [(node.lineno, t) for t in texts]
    assert not unread, f"InputError messages the test cannot read, strategy/coach.py:{unread}"
    assert len({line for line, _ in found}) >= 15
    for line, text in found:
        assert HANGUL.search(text), f"coach.py:{line} {text!r}"
        assert text.rstrip().rstrip(".").endswith("요"), f"coach.py:{line} {text!r}"
        traces = [name for name, pattern in RAW_TRACES.items() if pattern.search(text)]
        assert not traces, f"coach.py:{line} carries {traces}: {text!r}"
        assert not BANNED.search(text), f"coach.py:{line} {text!r}"
    for field, label in engine.INPUT_FIELD_LABELS_KO.items():
        assert HANGUL.search(label) and not re.search(r"[A-Za-z]", label), (field, label)


# --- shapes the collector used to miss (ISSUE-094) -------------------------------------------

_HDR = "from app.services.errors import DomainError\n"
SHAPES_CAUGHT = {
    "alias import": (
        "services/_probe.py",
        "from app.services.errors import DomainError as Refuse\n"
        "def f(x):\n    raise Refuse('Policy value is invalid')\n",
    ),
    "alias assignment": (
        "services/_probe.py",
        _HDR + "Refuse = DomainError\ndef f(x):\n    raise Refuse('Policy value is invalid')\n",
    ),
    "exception under another name": (
        "services/_probe.py",
        _HDR + "def f(x):\n    try:\n        int(x)\n    except ValueError as problem:\n"
        "        raise DomainError(f'정책이 잘못되었어요: {problem}')\n",
    ),
    "exception through a local": (
        "services/_probe.py",
        _HDR + "def f(x):\n    try:\n        int(x)\n    except ValueError as problem:\n"
        "        why = str(problem)\n        raise DomainError(f'정책이 잘못되었어요: {why}')\n",
    ),
    "exception in a file outside the old list": (
        "services/portfolio_probe.py",
        _HDR + "def f(x):\n    try:\n        int(x)\n    except ValueError as exc:\n"
        "        raise DomainError(f'값을 읽지 못했어요: {exc}')\n",
    ),
    "exception through a helper": (
        "services/_probe.py",
        _HDR + "def _ko(reason):\n    return f'거절했어요: {reason}'\n"
        "def f(x):\n    try:\n        int(x)\n    except ValueError as err:\n"
        "        raise DomainError(_ko(err))\n",
    ),
    "English argument to a Korean helper": (
        "services/_probe.py",
        _HDR + "def _ko(reason):\n    return f'거절했어요: {reason}'\n"
        "def f(x):\n    raise DomainError(_ko('Input should be a valid number'))\n",
    ),
    "parameter placeholder with an English caller": (
        "services/_probe.py",
        _HDR + "def _inj(reason):\n    raise DomainError(f'거절했어요: {reason}')\n"
        "def caller():\n    _inj('Input should be a valid number')\n",
    ),
    "parameter placeholder no caller resolves": (
        "services/_probe.py",
        _HDR + "def _inj(reason):\n    raise DomainError(f'거절했어요: {reason}')\n"
        "def caller(x):\n    _inj(x)\n",
    ),
    "refusal outside services and api": (
        "strategy/_probe.py",
        _HDR + "def f():\n    raise DomainError('Something went wrong here')\n",
    ),
}
SHAPES_CLEAN = {
    "plain Korean": (
        "services/_probe.py",
        _HDR + "def f(x):\n    raise DomainError('값을 다시 확인해 주세요.')\n",
    ),
    "a named field of the exception": (
        "services/_probe.py",
        _HDR + "def f(x):\n    try:\n        int(x)\n    except ValueError as exc:\n"
        "        raise DomainError(f'{exc.short}일보다 짧게 적어 주세요')\n",
    ),
    "a Korean caller of a parameter placeholder": (
        "services/_probe.py",
        _HDR + "def _inj(reason):\n    raise DomainError(f'거절했어요: {reason}')\n"
        "def caller():\n    _inj('값이 커요')\n",
    ),
    "a number parameter": (
        "services/_probe.py",
        _HDR + "def _inj(n: int):\n    raise DomainError(f'{n}개까지 넣어 주세요')\n"
        "def caller(x):\n    _inj(len(x))\n",
    ),
}


def _shape_problems(rel: str, source: str) -> list[str]:
    """What the checks of this file would say about one small module written for the purpose."""
    mod = _Module(APP / rel, source)
    messages, unresolved, params = _collect([mod])
    problems = [f"unreadable {k}" for k in unresolved] + [f"param {k}" for k in params]
    for _, line, text, source_text, _ in messages:
        if not HANGUL.search(text) or any(p.search(text) for p in RAW_TRACES.values()):
            problems.append(f"text {line}: {text!r}")
        if EXC_PLACEHOLDER.search(source_text):
            problems.append(f"exc {line}: {source_text!r}")
    if not messages and not unresolved:
        problems.append("nothing collected")
    return problems


@pytest.mark.parametrize("name", list(SHAPES_CAUGHT))
def test_the_collector_catches_each_shape(name):
    rel, source = SHAPES_CAUGHT[name]
    problems = _shape_problems(rel, source)
    assert problems and "nothing collected" not in problems, name


@pytest.mark.parametrize("name", list(SHAPES_CLEAN))
def test_the_collector_passes_each_clean_shape(name):
    rel, source = SHAPES_CLEAN[name]
    assert _shape_problems(rel, source) == [], name


# --- an exception's own text in a caveat or reason that is not a refusal (ISSUE-094) ----------
# The checks above read refusals. A sentence that is not one (a learn caveat, a window reason)
# can paste the text too: `except ValueError as exc: reason = str(exc)`. In `app/services`,
# turning a caught exception into text (`str(exc)`, `f"{exc}"`, `"…".format(exc)`) is allowed
# only where the text goes to a stored error column or a log-like field the screen words for
# itself, listed here per `file:function` with why. A new one fails; a stale entry fails too.
EXC_TEXT_ALLOWED: dict[str, str] = {
    "services/coach.py:CoachService._actual": (
        "engine.twr_index refuses with its own Korean sentences (TWR_*_KO), shown as they are"
    ),
    "services/events.py:EventService._fetch": "stored `event_syncs.error`, never shown as is",
    "services/forecasts.py:ForecastTraining.start.run": "training job state for the operator",
    "services/fundamentals.py:FundamentalsService._fetch": "stored error column (fundamentals)",
    "services/predictions.py:TrainingJobs.start.run": "training job state for the operator",
    # Helpers that are handed the exception.
    "services/congress.py:_short": "stored `congress_docs` / `congress_syncs` error column",
    "services/gurus.py:_short": "stored `guru_syncs.error`",
    "services/news.py:_Refreshes.note_failure": (
        "goes out in `NewsOut.warnings`; the news card only counts them and words them itself"
    ),
    "services/rules.py:_settings_problem_ko": (
        "only searched for whose rule it is; the sentence is SETTINGS_INVALID_KO"
    ),
}


def _exc_text_uses() -> dict[str, list[int]]:
    """`file:function` → lines where a caught exception becomes text in `app/services`."""
    found: dict[str, list[int]] = {}
    for path in sorted((APP / "services").glob("*.py")):
        rel = path.relative_to(APP).as_posix()
        for key, lines in _exc_text_in(rel, path.read_text(encoding="utf-8")).items():
            found.setdefault(key, []).extend(lines)
    return found


def _exc_text_in(rel: str, source: str) -> dict[str, list[int]]:
    """`rel:function` → lines in `source` where a caught exception (the `as` name of an
    enclosing `except`, or a parameter annotated as one: a helper it is handed to) is turned
    into text: `str(x)`/`repr(x)`, `f"{x}"`, `.format(x)`.
    A log call passing the exception as an argument (`log.warning("%s", exc)`) is not text."""
    found: dict[str, list[int]] = {}

    def handed(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> frozenset[str]:
        args = (*fn.args.posonlyargs, *fn.args.args, *fn.args.kwonlyargs)
        return frozenset(
            a.arg
            for a in args
            if a.annotation is not None
            and re.search(r"(Exception|Error)\b", ast.unparse(a.annotation))
        )

    def as_text(node: ast.AST, caught: frozenset[str]) -> bool:
        def is_caught(x: ast.AST) -> bool:
            return isinstance(x, ast.Name) and x.id in caught

        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            return node.func.id in ("str", "repr") and any(is_caught(a) for a in node.args)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            args = [*node.args, *(k.value for k in node.keywords)]
            return node.func.attr == "format" and any(is_caught(a) for a in args)
        return isinstance(node, ast.FormattedValue) and is_caught(node.value)

    def visit(node: ast.AST, qual: tuple[str, ...], caught: frozenset[str]) -> None:
        if isinstance(node, ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            qual = (*qual, node.name)
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            caught = caught | handed(node)
        if isinstance(node, ast.ExceptHandler) and node.name:
            caught = caught | {node.name}
        if as_text(node, caught):
            found.setdefault(f"{rel}:{'.'.join(qual)}", []).append(getattr(node, "lineno", 0))
        for child in ast.iter_child_nodes(node):
            visit(child, qual, caught)

    visit(ast.parse(source), (), frozenset())
    return found


def test_no_caveat_or_reason_pastes_an_exception_text():
    found = _exc_text_uses()
    new = {k: v for k, v in found.items() if k not in EXC_TEXT_ALLOWED}
    assert new == {}, (
        f"Turn the exception into a Korean sentence chosen by case (log the original): {new}"
    )
    stale = sorted(k for k in EXC_TEXT_ALLOWED if k not in found)
    assert stale == [], stale


def test_the_exception_text_check_catches_the_learn_shape():
    """The ISSUE-094 shape (`services/learn.py` before the fix) is caught."""
    source = (
        "def build(h):\n"
        "    try:\n"
        "        replay = run(h)\n"
        "    except ValueError as exc:\n"
        "        reason = str(exc)\n"
        "        caveats.append(REPLAY_SKIPPED_KO.format(reason=reason))\n"
        "    try:\n"
        "        run(h)\n"
        "    except ValueError as problem:\n"
        "        caveats.append(f'계산하지 못했어요: {problem}')\n"
    )
    assert _exc_text_in("services/x.py", source) == {"services/x.py:build": [5, 10]}
    # `.format` with the exception and a log call that passes it as an argument
    other = (
        "def run():\n"
        "    try:\n"
        "        go()\n"
        "    except OSError as err:\n"
        "        log.warning('failed: %s', err)\n"
        "        note = REASON_KO.format(error=err)\n"
    )
    assert _exc_text_in("services/y.py", other) == {"services/y.py:run": [6]}
    # The fixed learn caveat chooses a Korean sentence: nothing collected there any more.
    assert not any(k.startswith("services/learn.py:") for k in _exc_text_uses())


def test_the_exception_text_check_sees_a_helper_that_is_handed_the_exception():
    """`services/news.py` moved its text into `note_failure(…, exc)` and dropped out of sight."""
    source = (
        "class Memory:\n"
        "    def note(self, name: str, exc: Exception) -> None:\n"
        "        self.failed[name] = str(exc) or type(exc).__name__\n"
        "def short(error: 'NewsDataError | None', *, limit: int) -> str:\n"
        "    return f'{error}'[:limit]\n"
        "def plain(text: str) -> str:\n"
        "    return str(text)\n"
        "def run():\n"
        "    try:\n"
        "        go()\n"
        "    except OSError as err:\n"
        "        Memory().note('x', err)\n"
    )
    assert _exc_text_in("services/z.py", source) == {
        "services/z.py:Memory.note": [3],
        "services/z.py:short": [5],
    }
