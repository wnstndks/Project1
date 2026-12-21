"""Pre-commit checks that need no network and no project imports (standard library only).

`scripts/precommit.ps1` (repository root) runs both before any test suite:

    py -3.11 backend/scripts/precommit_scan.py hygiene --repo .
    py -3.11 backend/scripts/precommit_scan.py leaks   --repo . [--db backend/asset_manager.db]

hygiene  Fails when a staged, unstaged, untracked or tracked path is a database or a copy of
         one (`x.db`, `x.db3`, `x.sqlite*`, their `-wal`/`-shm`/`-journal` files and backups
         such as `x.db.bak`), a SQL dump (`x.sql`, `x.sql.gz`), an env file (`.env`, `.env.*`
         except `.env.example`, `.env~`,
         `.env-*`, `.envrc`, `prod.env`, `env.local`, so `deploy/.env` too) or under
         `backend/artifacts/`, and when a new file, untracked or staged, sits directly in the
         repository root (a stray `h.json`). It lists every untracked file so a new file is
         never committed unseen.

leaks    Opens the real ledger read-only (`?mode=ro`), takes the symbols in `transactions`
         (plus `BTC` for `BTC-USD` / `KRW-BTC`, and `BRK.B` for `BRK-B`) and looks for them as
         whole words (case as stored, `_` counts as a separator) in what this commit would add:
         the added lines of the index (`git diff --cached HEAD`, what `git commit` records, so
         a line staged and then deleted from the working tree is still found) and of the
         working tree (`git diff HEAD`), every untracked text file line by line whatever its
         size, UTF-16 text (Windows PowerShell 5.1 `>` output) decoded, and the names of new
         and renamed files. A symbol that
         appears as a whole word (here `_` joins words, so `SEED_NOTE` does not allow `NOTE`) in
         `backend/seed/` (the demo ledger) or in the default benchmark list of
         `backend/app/config.py` (shown to every user) is allowed. It also looks for secret
         shapes: API keys (Anthropic, OpenAI, AWS, GitHub, Google), Slack tokens, private key
         blocks, scrypt password hashes, tokens shaped like a Cloudflare tunnel token or a JWT,
         values of settings named `…KEY`/`…SECRET`/`…TOKEN`/`…PASSWORD`/`…HASH` (any case,
         quoted or not, see `_SECRET_SETTING_LOOSE` for how code constants are told apart), and
         e-mail addresses other than placeholder domains and the commit trailer's
         `noreply@anthropic.com`. Binary files are not read; new and changed images, PDFs and
         other binaries (a NUL byte) are listed as a warning (a screenshot of a real account is
         the usual way one gets in), and UTF-16 text files are named as a warning too.
         A hit prints `path:line` and the kind only, never the matched text, so the symbol or
         the secret does not land in a terminal log or a conversation. No ledger file means
         the symbol check is skipped (said so in the result line, not silently); a ledger that
         cannot be read fails closed.

Each command ends with one `RESULT ok|fail <summary>` line (the PowerShell script puts the
summary in its table) and exits 0 or 1.
"""

from __future__ import annotations

import argparse
import re
import sqlite3
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

DEFAULT_DB = "backend/asset_manager.db"
SEED_DIR = "backend/seed"
CONFIG_FILE = "backend/app/config.py"
# How much of a file decides "binary" (a NUL byte in it).
SNIFF_BYTES = 8192

# A database file, its WAL/journal companions and copies: the extension, then the end of the
# name or a separator that starts a suffix (`x.db-wal`, `x.db.bak`, `x.sqlite-journal`, `x.db~`).
_DB_NAME = re.compile(r"\.(?:db|db3|sqlite|sqlite3)(?:$|[.\-~])")
# A SQL dump (`dump.sql`, `ledger.sql.gz`). Migrations here are Alembic Python files and the
# repository tracks no `.sql` file, so any one is a copy of a database.
_SQL_DUMP = re.compile(r"\.sql(?:$|[.\-~])")
_ENV_STAGE = re.compile(r"env\.(?:local|dev|development|prod|production|staging|test)(?:[.~].*)?")

# Never read for their content; listed as a warning when new.
BINARY_EXTENSIONS = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".bmp",
        ".tif",
        ".tiff",
        ".heic",
        ".heif",
        ".ico",
        ".pdf",
        ".zip",
        ".gz",
        ".7z",
        ".xlsx",
        ".xls",
        ".docx",
        ".pptx",
        ".hwp",
        ".mp4",
        ".mov",
        ".joblib",
        ".pkl",
        ".parquet",
    }
)

# Shapes only. Each pattern needs real key characters right after its prefix, so this file's
# own source (a "[" or "(" follows every prefix) does not match itself.
SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Anthropic API 키", re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}")),
    ("OpenAI API 키", re.compile(r"\bsk-(?:proj|svcacct|admin)-[A-Za-z0-9_\-]{8,}")),
    ("AWS 액세스 키", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    (
        "GitHub 토큰",
        re.compile(r"\b(?:ghp|gho|ghs|ghu)_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}"),
    ),
    ("개인 키 블록", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    (
        "scrypt 비밀번호 해시",
        re.compile(r"scrypt\$\d+\$\d+\$\d+\$[A-Za-z0-9+/=_\-]{8,}\$[A-Za-z0-9+/=_\-]{8,}"),
    ),
    # A Cloudflare tunnel token is base64 of a JSON object ("eyJ…"), as is a JWT.
    ("터널 토큰·JWT 형태", re.compile(r"\beyJ[A-Za-z0-9_\-+/]{30,}")),
    ("Google API 키", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}")),
    ("Slack 토큰", re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{10,}")),
)

# A setting whose name says it is secret, written the way env files and shells write one:
# `AM_SESSION_SECRET=…`, `export FINNHUB_API_KEY=…` (no space before `=`, so a code constant
# `PASSWORD = "test-only …"` or `STORAGE_KEY = '…'` is not one). Values that are references or
# placeholders (`${X}`, `<…>`, `%X%`, anything saying fake/example/dummy) are not values, nor
# are short ones (< 8 characters) or plain words (no digit and < 20 characters: a prose
# "…_HASH=non-numeric" or a test's `'stale-duplicate'`). YAML `KEY: value` goes through the
# stricter `_SECRET_SETTING_LOOSE` below, since prose writes "…_HASH: non-numeric" too.
_SECRET_SETTING = re.compile(
    r"(?<![A-Za-z0-9_])(?:[A-Z][A-Z0-9]*_)*(?:KEY|SECRET|TOKEN|PASSWORD|PASSWD|HASH)"
    r"=['\"]?(?P<value>[^\s'\"`#,;|)\]>·]{8,})"
)
_PLACEHOLDER_START = ("$", "<", "{", "%", "*", "...", "…")
_PLACEHOLDER_WORDS = ("fake", "dummy", "example", "placeholder", "changeme", "your-", "your_")


def _looks_like_placeholder(value: str) -> bool:
    low = value.lower()
    return value.startswith(_PLACEHOLDER_START) or any(w in low for w in _PLACEHOLDER_WORDS)


# The same kind of setting in any other spelling: lower case and quoted keys
# (`"session_secret": "…"`), spaces around `=` (`AM_SESSION_SECRET = …`). Code writes those
# shapes too (`PASSWORD = "test-only passphrase 0001"`, `STORAGE_KEY = 'asset-manager.currency'`,
# `"cache_key": "fundamentals"`), so here the value must look like key material: one run of
# 16+ characters from the base64/hex/token alphabet with no space or dot (a sentence, a dotted
# name or an attribute access is not one) holding both a letter and a digit (a plain word or
# constant name is not one), then a quote or the end of the token.
_SECRET_SETTING_LOOSE = re.compile(
    r"(?<![A-Za-z0-9_])(?:[A-Za-z][A-Za-z0-9]*[_\-])*(?:key|secret|token|password|passwd|hash)"
    r"['\"]?[ \t]*[:=][ \t]*['\"]?(?P<value>[A-Za-z0-9+/=_\-]{16,})(?![A-Za-z0-9+/=_\-.(\[])",
    re.IGNORECASE,
)

_EMAIL = re.compile(
    r"(?<![A-Za-z0-9._%+\-])(?P<local>[A-Za-z0-9._%+\-]+)@"
    r"(?P<domain>[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,})\b"
)
_EMAIL_ALLOWED = frozenset({"noreply@anthropic.com", "git@github.com"})
_EMAIL_ALLOWED_DOMAINS = frozenset(
    {"example.com", "example.org", "example.net", "users.noreply.github.com"}
)
_EMAIL_ALLOWED_TLDS = (".example", ".invalid", ".test", ".localhost", ".local")
# "name@390.png" is a screenshot file name (page at a width), not an address.
_FILE_EXTENSION_TLDS = frozenset(
    {"png", "jpg", "jpeg", "gif", "webp", "svg", "txt", "log", "json", "md", "html", "css"}
    | {"js", "mjs", "ts", "tsx", "py", "csv", "pdf", "yml", "yaml", "toml", "ps1", "sh"}
)


@dataclass
class Report:
    ok: bool = True
    lines: list[str] = field(default_factory=list)
    summary: str = ""

    def emit(self) -> int:
        for line in self.lines:
            print(line)
        print(f"RESULT {'ok' if self.ok else 'fail'} {self.summary}")
        return 0 if self.ok else 1


def git_bytes(repo: Path, *args: str) -> bytes:
    done = subprocess.run(
        ["git", "-c", "core.quotepath=off", "-C", str(repo), *args],
        capture_output=True,
        check=True,
    )
    return done.stdout


def git(repo: Path, *args: str) -> str:
    return git_bytes(repo, *args).decode("utf-8", errors="replace")


def _names(out: str) -> list[str]:
    return [p for p in out.split("\0") if p]


def untracked_paths(repo: Path) -> list[str]:
    return _names(git(repo, "ls-files", "--others", "--exclude-standard", "-z"))


def new_paths(repo: Path) -> list[str]:
    """Paths this commit would create: untracked files, and files added or renamed against
    HEAD (staged), by their new name."""
    staged = _names(git(repo, "diff", "HEAD", "--name-only", "-z", "--diff-filter=AR"))
    return sorted(set(untracked_paths(repo)) | set(staged))


# --- hygiene -------------------------------------------------------------------------------


def forbidden_reason(path: str) -> str | None:
    """Why this repository path must never be committed, or None."""
    p = PurePosixPath(path.replace("\\", "/"))
    name = p.name.lower()
    if _DB_NAME.search(name):
        return "데이터베이스 파일·사본"
    if _SQL_DUMP.search(name):
        return "SQL 덤프(.sql)"
    if name != ".env.example" and (
        name.startswith(".env") or name.endswith(".env") or _ENV_STAGE.fullmatch(name)
    ):
        return "환경 설정(.env) 파일"
    parts = p.parts
    if len(parts) >= 2 and parts[0] == "backend" and parts[1] == "artifacts":
        return "모델 산출물(backend/artifacts)"
    return None


ISSUES_FILE = "docs/dev/ISSUES.md"
ISSUE_FIELDS = ("현상", "원인", "근거", "해결", "검증")
_ISSUE_HEAD = re.compile(r"^### \[ISSUE-(\d{3,})\] \S")
# A heading meant as an issue head in any other shape: no brackets, another level, two spaces,
# another hyphen (U+2011 …) or none, lower case. It would not count as a section, so its own
# missing lines would go unseen. Nothing but issues is a third-level heading in this file, so any
# other one ("### 이슈 3", "### 3. …") is a head in the wrong shape too (ISSUE-133).
_ISSUE_HEAD_LIKE = re.compile(r"^\s*(?:#{3}|#+\W*(?:ISSUE|이슈)\W{0,3}\d)", re.IGNORECASE)
_SECTION_END = re.compile(r"^#{1,3} ")
_ISSUE_FIELD = re.compile(r"^- (현상|원인|근거|해결|검증)(?:\([^)]*\))?:(.*)")
_WORD = re.compile(r"\w")
# Sections written before the format was fixed (October 2026) that may hold two 원인 lines, with
# why; every other rule applies to them too. Checked against the whole file on 2026-12-04. A
# section from 2026-11 on never goes here: fix the section instead.
ISSUES_FORMAT_EXCEPTIONS: dict[int, str] = {
    39: "2026-10-22: 원인을 '확인된 부분'과 '가설' 두 줄로 나눠 적음",
    40: "2026-10-23: 원인을 '확인'과 '가설' 두 줄로 나눠 적음",
}


def _issue_fields(body: list[str]) -> list[tuple[str, bool]]:
    """(field name, has words) for each field line of a section. The words may follow the colon
    or stand in the lines under it, up to the next `- …` line at the margin."""
    fields: list[tuple[str, bool]] = []
    open_field = False
    for line in body:
        m = _ISSUE_FIELD.match(line)
        if m:
            fields.append((m.group(1), bool(_WORD.search(m.group(2)))))
        elif open_field and not line.startswith("- ") and _WORD.search(line):
            fields[-1] = (fields[-1][0], True)
        open_field = m is not None or (open_field and not line.startswith("- "))
    return fields


def issues_structure_problems(text: str) -> list[str]:
    """Each section `### [ISSUE-n] title` holds one `- 현상` → `- 원인` → `- 근거` → `- 해결`
    → `- 검증` line, in that order (a parenthesised tail such as `- 원인(가설):` is allowed,
    other `- …` lines may sit between), each with words of its own ("미확인." counts, a dash
    does not), and the numbers rise through the file without a repeat. A heading that names an
    issue in any other shape is a problem of its own, and so is a file without a single section.
    Returns one Korean line per problem, empty when the file is in shape."""
    problems: list[str] = []
    sections: list[tuple[int, list[str]]] = []
    current: list[str] | None = None
    for lineno, line in enumerate(text.removeprefix("﻿").splitlines(), start=1):
        head = _ISSUE_HEAD.match(line)
        if head:
            current = []
            sections.append((int(head.group(1)), current))
        elif _ISSUE_HEAD_LIKE.match(line):
            current = None
            problems.append(
                f"ISSUES.md 절 구조: {lineno}번째 줄 머리 모양이 다름(### [ISSUE-번호] 제목)"
            )
        elif _SECTION_END.match(line):
            current = None
        elif current is not None:
            current.append(line)
    if not sections:
        problems.append("ISSUES.md 절 구조: 절이 0개")
    previous: int | None = None
    seen: set[int] = set()
    for number, body in sections:
        name = f"ISSUE-{number:03d}"
        if number in seen:
            problems.append(f"ISSUES.md 절 구조: {name} 번호 중복")
        elif previous is not None and number < previous:
            problems.append(
                f"ISSUES.md 절 구조: {name}이 ISSUE-{previous:03d} 뒤에 있음(번호 역순)"
            )
        seen.add(number)
        previous = number if previous is None else max(previous, number)
        found = _issue_fields(body)
        fields = [field_name for field_name, _ in found]
        problems += [
            f"ISSUES.md 절 구조: {name} {field_name} 줄이 비어 있음"
            for field_name, has_words in found
            if not has_words
        ]
        if number in ISSUES_FORMAT_EXCEPTIONS and fields[1:3] == ["원인", "원인"]:
            del fields[2]
        for field_name in ISSUE_FIELDS:
            count = fields.count(field_name)
            if count != 1:
                problems.append(f"ISSUES.md 절 구조: {name} {field_name} 줄 {count}개")
        if all(fields.count(f) == 1 for f in ISSUE_FIELDS) and fields != list(ISSUE_FIELDS):
            order = [f for f in fields if f in ISSUE_FIELDS]
            problems.append(f"ISSUES.md 절 구조: {name} 줄 순서 {'→'.join(order)}")
    return problems


def issues_file_problems(repo: Path) -> list[str] | None:
    """`issues_structure_problems` of ISSUES.md as the working tree holds it and, when this
    commit changes it, as the index holds it (what `git commit` records). None when the
    repository has no such file; a file this change deletes is a problem."""
    in_head = bool(_names(git(repo, "ls-tree", "--name-only", "-z", "HEAD", ISSUES_FILE)))
    staged = bool(git(repo, "diff", "--cached", "--name-only", "HEAD", "--", ISSUES_FILE))
    versions = [(_version_bytes(repo, WORKTREE, ISSUES_FILE), "")]
    if staged:
        versions.append((_version_bytes(repo, INDEX, ISSUES_FILE), "  [스테이지된 내용]"))
    if not in_head and all(data is None for data, _ in versions):
        return None
    problems: list[str] = []
    for data, tag in versions:
        if data is None:
            found = ["ISSUES.md 절 구조: 파일이 지워짐"]
        else:
            # PowerShell 5.1 `>` writes UTF-16; a BOM is dropped by the check itself.
            utf16 = content_kind(data[:SNIFF_BYTES]) == "utf16"
            found = issues_structure_problems(
                data.decode("utf-16" if utf16 else "utf-8", "replace")
            )
        problems += [p + tag for p in found if p not in problems]
    return problems


def hygiene(repo: Path) -> Report:
    staged = _names(git(repo, "diff", "--cached", "--name-only", "-z", "--diff-filter=ACMR"))
    unstaged = _names(git(repo, "diff", "--name-only", "-z"))
    untracked = untracked_paths(repo)
    tracked = _names(git(repo, "ls-files", "-z"))
    staged_new = _names(git(repo, "diff", "--cached", "--name-only", "-z", "--diff-filter=AR"))

    report = Report()
    bad: dict[str, str] = {}
    for where, paths in (
        ("스테이지", staged),
        ("미스테이지", unstaged),
        ("추적 안 됨", untracked),
        ("이미 추적 중", tracked),
    ):
        for path in paths:
            reason = forbidden_reason(path)
            if reason and path not in bad:
                bad[path] = f"{where}: {reason}"
    root_strays = sorted({p for p in [*untracked, *staged_new] if "/" not in p})

    for path, why in sorted(bad.items()):
        report.lines.append(f"금지 파일  {path}  ({why})")
    for path in root_strays:
        where = "추적 안 됨" if path in untracked else "스테이지됨"
        report.lines.append(f"저장소 루트에 새 파일  {path}  ({where})")
    if untracked:
        report.lines.append(f"추적 안 된 새 파일 {len(untracked)}개:")
        report.lines.extend(f"  {p}" for p in sorted(untracked))
    issue_problems = issues_file_problems(repo)
    report.lines.extend(issue_problems or [])
    report.ok = not bad and not root_strays and not issue_problems
    report.summary = ", ".join(
        [
            f"금지 파일 {len(bad)}개",
            f"루트의 새 파일 {len(root_strays)}개",
            f"추적 안 된 새 파일 {len(untracked)}개",
            f"ISSUES.md 절 구조 위반 {len(issue_problems)}개"
            if issue_problems is not None
            else "ISSUES.md 없음(절 구조 검사 건너뜀)",
        ]
    )
    return report


# --- leaks ---------------------------------------------------------------------------------


def held_symbols(db: Path) -> set[str] | None:
    """Symbols in the ledger's transactions, or None when there is no ledger file. Opens the
    file read-only; any error reading it propagates (the caller fails closed)."""
    if not db.is_file():
        return None
    uri = f"{db.resolve().as_uri()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    try:
        rows = conn.execute("SELECT DISTINCT symbol FROM transactions").fetchall()
    finally:
        conn.close()
    return {str(r[0]).strip() for r in rows if r[0] is not None and str(r[0]).strip()}


def symbol_variants(symbol: str) -> set[str]:
    """The spellings a symbol shows up in: itself, the coin without its quote currency
    (`BTC-USD`, `KRW-BTC` → `BTC`), and the dotted share class (`BRK-B` → `BRK.B`)."""
    s = symbol.upper()
    out = {s}
    if s.endswith("-USD"):
        out.add(s[: -len("-USD")])
    if s.startswith("KRW-"):
        out.add(s[len("KRW-") :])
    if "-" in s:
        out.add(s.replace("-", "."))
    return {v for v in out if v}


def word_pattern(token: str) -> re.Pattern[str]:
    """A held symbol in added text: `_` separates words, so `ZZZ_notes` is a hit."""
    return re.compile(rf"(?<![A-Za-z0-9]){re.escape(token)}(?![A-Za-z0-9])")


def corpus_word_pattern(token: str) -> re.Pattern[str]:
    """A symbol in the public corpus: `_` joins words, so the seed's `SEED_NOTE` does not
    make `NOTE` public."""
    return re.compile(rf"(?<![A-Za-z0-9_]){re.escape(token)}(?![A-Za-z0-9_])")


_UTF16_BOMS = (b"\xff\xfe", b"\xfe\xff")


def content_kind(head: bytes) -> str:
    """The kind of content: "utf16" for text with a UTF-16 byte order mark (what Windows
    PowerShell 5.1 `>` and `Out-File` write), "binary" for anything else with a NUL byte,
    else "text"."""
    if head.startswith(_UTF16_BOMS):
        return "utf16"
    return "binary" if b"\0" in head[:SNIFF_BYTES] else "text"


def file_kind(path: Path) -> str:
    if path.suffix.lower() in BINARY_EXTENSIONS:
        return "binary"
    try:
        with path.open("rb") as fh:
            return content_kind(fh.read(SNIFF_BYTES))
    except OSError:
        return "binary"


def is_binary(path: Path) -> bool:
    return file_kind(path) == "binary"


def _utf16_lines(data: bytes) -> list[str]:
    return data.decode("utf-16", errors="replace").splitlines()


def _text_lines(path: Path) -> Iterator[str]:
    """Lines of a text file, streamed (no size limit); UTF-16 files are decoded whole."""
    if file_kind(path) == "utf16":
        yield from _utf16_lines(path.read_bytes())
        return
    with path.open("r", encoding="utf-8", errors="replace", newline=None) as fh:
        for line in fh:
            yield line.rstrip("\n")


def public_corpus(repo: Path) -> str:
    """Text whose symbols are public already: the demo seed and the default benchmarks."""
    chunks: list[str] = []
    seed = repo / SEED_DIR
    if seed.is_dir():
        for p in sorted(seed.rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts and not is_binary(p):
                chunks.append("\n".join(_text_lines(p)))
    config = repo / CONFIG_FILE
    if config.is_file():
        m = re.search(r"benchmarks:\s*str\s*=\s*\"([^\"]*)\"", config.read_text("utf-8", "replace"))
        if m:
            chunks.append(m.group(1).replace(",", " "))
    return "\n".join(chunks)


_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


# Where an added line was seen. A commit takes the index, not the working tree, so both are
# read: the index diff is what `git commit` records now, the working-tree diff is what
# `git commit -a` (or the next `git add`) would record.
INDEX = "index"
WORKTREE = "worktree"
NEW = "new"
_DIFFS = ((INDEX, ("--cached", "HEAD")), (WORKTREE, ("HEAD",)))


@dataclass
class Unread:
    """Files whose content is not scanned line by line, or is scanned after decoding."""

    binaries: set[str] = field(default_factory=set)
    utf16: set[str] = field(default_factory=set)


def _diff_lines(
    repo: Path, source: str, args: tuple[str, ...], unread: Unread
) -> Iterator[tuple[str, int, str, str]]:
    diff = git(repo, "diff", *args, "--no-color", "--no-ext-diff", "-U0", "--diff-filter=ACMRT")
    path: str | None = None
    lineno = 0
    for raw in diff.splitlines():
        if raw.startswith("+++ "):
            target = raw[4:]
            path = target[2:] if target.startswith("b/") else None
            # A binary that git shows as text (a PDF without NUL bytes) is not read either.
            if path is not None and PurePosixPath(path).suffix.lower() in BINARY_EXTENSIONS:
                unread.binaries.add(path)
                path = None
            continue
        if raw.startswith("--- ") or raw.startswith("diff --git"):
            continue
        m = _HUNK.match(raw)
        if m:
            lineno = int(m.group(1))
            continue
        if path is None:
            continue
        if raw.startswith("+"):
            yield (path, lineno, raw[1:], source)
            lineno += 1
        elif raw.startswith(" "):
            lineno += 1


def _binary_changes(repo: Path, args: tuple[str, ...]) -> list[str]:
    """Paths git counts as binary in this diff (`--numstat` shows `-  -`): images, files with a
    NUL byte, UTF-16 text. Their lines never reach `_diff_lines`."""
    tokens = git(repo, "diff", *args, "--numstat", "-z", "--diff-filter=ACMRT").split("\0")
    out: list[str] = []
    i = 0
    while i < len(tokens):
        parts = tokens[i].split("\t")
        if len(parts) != 3:
            i += 1
            continue
        if parts[2]:
            path, i = parts[2], i + 1
        else:  # a rename: "added\tdeleted\t", then the old and the new path
            path, i = (tokens[i + 2] if i + 2 < len(tokens) else ""), i + 3
        if path and parts[0] == "-" and parts[1] == "-":
            out.append(path)
    return out


def _version_bytes(repo: Path, source: str, path: str) -> bytes | None:
    """The bytes of `path` as the index (`source == INDEX`) or the working tree holds it."""
    try:
        if source == INDEX:
            return git_bytes(repo, "show", f":{path}")
        return (repo / path).read_bytes()
    except (OSError, subprocess.CalledProcessError):
        return None


def added_lines(repo: Path, unread: Unread | None = None) -> Iterator[tuple[str, int, str, str]]:
    """(path, line number, text, source) for every line this commit would add, from the index
    and from the working tree. Line 0 is the path itself for a new or renamed file. UTF-16
    files are decoded and read whole; other binaries go to `unread.binaries`, unread."""
    unread = unread if unread is not None else Unread()
    for source, args in _DIFFS:
        yield from _diff_lines(repo, source, args, unread)
        for path in _binary_changes(repo, args):
            data = None
            if PurePosixPath(path).suffix.lower() not in BINARY_EXTENSIONS:
                data = _version_bytes(repo, source, path)
            if data is not None and content_kind(data[:SNIFF_BYTES]) == "utf16":
                unread.utf16.add(path)
                for i, line in enumerate(_utf16_lines(data), start=1):
                    yield (path, i, line, source)
            else:
                unread.binaries.add(path)
    untracked = set(untracked_paths(repo))
    for rel in new_paths(repo):
        yield (rel, 0, rel, NEW)
        full = repo / rel
        if rel not in untracked or not full.is_file():
            continue  # a staged new file's content came through the diffs above
        kind = file_kind(full)
        if kind == "binary":
            unread.binaries.add(rel)
            continue
        if kind == "utf16":
            unread.utf16.add(rel)
        for i, line in enumerate(_text_lines(full), start=1):
            yield (rel, i, line, NEW)


def secret_kinds(text: str) -> set[str]:
    """The kinds of secret shape in one line (empty when none)."""
    kinds = {kind for kind, pattern in SECRET_PATTERNS if pattern.search(text)}
    for m in _SECRET_SETTING.finditer(text):
        value = m.group("value")
        if _looks_like_placeholder(value):
            continue
        if any(c.isdigit() for c in value) or len(value) >= 20:
            kinds.add("비밀 설정 값")
            break
    for m in _SECRET_SETTING_LOOSE.finditer(text):
        value = m.group("value")
        if _looks_like_placeholder(value):
            continue
        if any(c.isdigit() for c in value) and any(c.isalpha() for c in value):
            kinds.add("비밀 설정 값")
            break
    for m in _EMAIL.finditer(text):
        address = m.group(0).lower()
        domain = m.group("domain").lower()
        if address in _EMAIL_ALLOWED or domain in _EMAIL_ALLOWED_DOMAINS:
            continue
        if domain.endswith(_EMAIL_ALLOWED_TLDS):
            continue
        if domain.rsplit(".", 1)[-1] in _FILE_EXTENSION_TLDS:
            continue
        kinds.add("이메일 주소")
        break
    return kinds


def leaks(repo: Path, db: Path) -> Report:
    report = Report()
    notes: list[str] = []

    held: set[str] | None = set()
    try:
        held = held_symbols(db)
    except sqlite3.Error as exc:
        report.ok = False
        report.lines.append(
            f"실제 장부를 읽지 못함({type(exc).__name__}): 티커 검사를 할 수 없어 실패로 둡니다"
        )
        notes.append("장부 읽기 실패")
        held = set()
    else:
        if held is None:
            notes.append(f"티커 검사 건너뜀(장부 파일 없음: {db})")
            held = set()
        elif not held:
            notes.append("장부에 거래가 없어 티커 검사 대상 없음")

    patterns: list[re.Pattern[str]] = []
    short: set[str] = set()
    if held:
        corpus = public_corpus(repo)
        tokens: set[str] = set()
        for sym in held:
            tokens |= symbol_variants(sym)
        short = {t for t in tokens if len(t) < 2}
        checked = sorted(t for t in tokens - short if not corpus_word_pattern(t).search(corpus))
        patterns = [word_pattern(t) for t in checked]
        # No counts of the ledger's symbols in the output: how many there are is private too.
        notes.append(
            "장부 종목 검사함(seed·기본 비교 종목에 나오는 표기는 허용"
            + (", 한 글자 표기는 낱말 검색이 의미 없어 건너뜀" if short else "")
            + ")"
        )

    # (path, line) → the sources it was seen in; a line seen only in the index is one the
    # working tree no longer shows but the commit would still carry.
    hit_sources: dict[tuple[str, int], set[str]] = {}
    secret_sources: dict[tuple[str, int, str], set[str]] = {}
    unread = Unread()
    scanned = 0
    for path, lineno, text, source in added_lines(repo, unread):
        scanned += 1
        if patterns and any(p.search(text) for p in patterns):
            hit_sources.setdefault((path, lineno), set()).add(source)
        for kind in secret_kinds(text):
            secret_sources.setdefault((path, lineno, kind), set()).add(source)

    def where(path: str, lineno: int, sources: set[str]) -> str:
        place = f"{path} (파일 이름)" if lineno == 0 else f"{path}:{lineno}"
        if sources == {INDEX}:
            place += "  [스테이지된 내용: 작업 트리에서 지웠어도 커밋에 들어감]"
        return place

    for (path, lineno), sources in sorted(hit_sources.items()):
        report.lines.append(f"실제 보유 종목 표기  {where(path, lineno, sources)}")
    for (path, lineno, kind), sources in sorted(secret_sources.items()):
        report.lines.append(f"비밀 형태({kind})  {where(path, lineno, sources)}")
    created = set(new_paths(repo))
    new_bins = sorted(p for p in unread.binaries if p in created)
    changed_bins = sorted(p for p in unread.binaries if p not in created)
    for path in new_bins:
        report.lines.append(f"경고: 새 이미지·바이너리(내용은 읽지 않음, 직접 열어 확인)  {path}")
    for path in changed_bins:
        report.lines.append(
            f"경고: 바뀐 이미지·바이너리·NUL 포함 파일(내용은 읽지 않음, 직접 열어 확인)  {path}"
        )
    for path in sorted(unread.utf16):
        report.lines.append(
            f"경고: UTF-16 글 파일(PowerShell 5.1 `>` 출력일 수 있음, 내용은 풀어서 검사함)  {path}"
        )

    hits: set[tuple[str, int]] = set(hit_sources)
    # Places, not kinds: one line can show two shapes (`key = 'sk-ant-…'`).
    secret_places = {(path, lineno) for path, lineno, _ in secret_sources}
    report.ok = report.ok and not hits and not secret_places
    report.summary = ", ".join(
        [
            f"보유 종목 표기 {len(hits)}곳",
            f"비밀 형태 {len(secret_places)}곳",
            f"검사한 줄 {scanned}개",
            *([f"경고: 새 이미지·바이너리 {len(new_bins)}개(직접 확인)"] if new_bins else []),
            *(
                [f"경고: 바뀐 이미지·바이너리 {len(changed_bins)}개(직접 확인)"]
                if changed_bins
                else []
            ),
            *([f"경고: UTF-16 글 파일 {len(unread.utf16)}개"] if unread.utf16 else []),
            *notes,
        ]
    )
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("hygiene", "leaks"))
    parser.add_argument("--repo", default=".", help="repository root")
    parser.add_argument("--db", default=None, help=f"ledger to read (default <repo>/{DEFAULT_DB})")
    args = parser.parse_args(argv)
    repo = Path(args.repo).resolve()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        if args.command == "hygiene":
            return hygiene(repo).emit()
        db = Path(args.db) if args.db else repo / DEFAULT_DB
        return leaks(repo, db).emit()
    except subprocess.CalledProcessError as exc:
        print(f"git 실행 실패: {' '.join(map(str, exc.cmd[3:]))}")
        print("RESULT fail git 실행 실패")
        return 1


if __name__ == "__main__":
    sys.exit(main())
