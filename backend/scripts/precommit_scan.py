"""Pre-commit checks that need no network and no project imports (standard library only).

`scripts/precommit.ps1` (repository root) runs both before any test suite:

    py -3.11 backend/scripts/precommit_scan.py hygiene --repo .
    py -3.11 backend/scripts/precommit_scan.py leaks   --repo . [--db backend/asset_manager.db]

hygiene  Fails when a staged, unstaged, untracked or tracked path is a database (`*.db`,
         `*.sqlite*`, their WAL/journal files), an env file (`.env`, `.env.*` except
         `.env.example`, so `deploy/.env` too) or under `backend/artifacts/`, and when an
         untracked file sits directly in the repository root (a stray `h.json`). It lists every
         untracked file so a new file is never committed unseen.

leaks    Opens the real ledger read-only (`?mode=ro`), takes the symbols in `transactions`
         (plus `BTC` for `BTC-USD` / `KRW-BTC`, and `BRK.B` for `BRK-B`) and looks for them as
         whole words in what this commit would add: the added lines of `git diff HEAD` (staged
         and unstaged) and the whole of every untracked file, file names included. A symbol
         that appears in `backend/seed/` (the demo ledger) or in the default benchmark list of
         `backend/app/config.py` (shown to every user) is allowed. It also looks for secret
         shapes (Anthropic/AWS/GitHub keys, private key blocks, personal e-mail addresses).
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
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

DEFAULT_DB = "backend/asset_manager.db"
SEED_DIR = "backend/seed"
CONFIG_FILE = "backend/app/config.py"
# Files larger than this are not read whole (none of ours are; a dump would be).
MAX_SCAN_BYTES = 5_000_000

_DB_SUFFIXES = (
    ".db",
    ".db-wal",
    ".db-shm",
    ".db-journal",
    ".db.partial",
    ".sqlite",
    ".sqlite3",
    ".sqlite3-wal",
    ".sqlite3-shm",
)

# Shapes only. Each pattern needs real key characters right after its prefix, so this file's
# own source (a "[" follows every prefix) does not match itself.
SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Anthropic API 키", re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}")),
    ("AWS 액세스 키", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    (
        "GitHub 토큰",
        re.compile(r"\b(?:ghp|gho|ghs|ghu)_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}"),
    ),
    ("개인 키 블록", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    (
        "개인 이메일 주소",
        re.compile(
            r"[A-Za-z0-9._%+\-]+@(?:gmail|googlemail|naver|daum|hanmail|kakao|nate|outlook"
            r"|hotmail|live|icloud|me|yahoo|proton|protonmail)\.(?:com|net|me)\b",
            re.IGNORECASE,
        ),
    ),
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


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "core.quotepath=off", "-C", str(repo), *args],
        capture_output=True,
        check=True,
    )
    return done.stdout.decode("utf-8", errors="replace")


def _names(out: str) -> list[str]:
    return [p for p in out.split("\0") if p]


# --- hygiene -------------------------------------------------------------------------------


def forbidden_reason(path: str) -> str | None:
    """Why this repository path must never be committed, or None."""
    p = PurePosixPath(path.replace("\\", "/"))
    name = p.name.lower()
    if name.endswith(_DB_SUFFIXES):
        return "데이터베이스 파일"
    if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
        return "환경 설정(.env) 파일"
    parts = p.parts
    if len(parts) >= 2 and parts[0] == "backend" and parts[1] == "artifacts":
        return "모델 산출물(backend/artifacts)"
    return None


def hygiene(repo: Path) -> Report:
    staged = _names(git(repo, "diff", "--cached", "--name-only", "-z", "--diff-filter=ACMR"))
    unstaged = _names(git(repo, "diff", "--name-only", "-z"))
    untracked = _names(git(repo, "ls-files", "--others", "--exclude-standard", "-z"))
    tracked = _names(git(repo, "ls-files", "-z"))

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
    root_strays = sorted(p for p in untracked if "/" not in p)

    for path, why in sorted(bad.items()):
        report.lines.append(f"금지 파일  {path}  ({why})")
    for path in root_strays:
        report.lines.append(f"저장소 루트에 추적 안 된 파일  {path}")
    if untracked:
        report.lines.append(f"추적 안 된 새 파일 {len(untracked)}개:")
        report.lines.extend(f"  {p}" for p in sorted(untracked))
    report.ok = not bad and not root_strays
    report.summary = ", ".join(
        [
            f"금지 파일 {len(bad)}개",
            f"루트의 새 파일 {len(root_strays)}개",
            f"추적 안 된 새 파일 {len(untracked)}개",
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
    return re.compile(rf"(?<![A-Za-z0-9]){re.escape(token)}(?![A-Za-z0-9])")


def _read_text(path: Path) -> str | None:
    """A text file's contents, or None for a binary or oversized file."""
    try:
        if path.stat().st_size > MAX_SCAN_BYTES:
            return None
        data = path.read_bytes()
    except OSError:
        return None
    if b"\0" in data[:8192]:
        return None
    return data.decode("utf-8", errors="replace")


def public_corpus(repo: Path) -> str:
    """Text whose symbols are public already: the demo seed and the default benchmarks."""
    chunks: list[str] = []
    seed = repo / SEED_DIR
    if seed.is_dir():
        for p in sorted(seed.rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts:
                text = _read_text(p)
                if text:
                    chunks.append(text)
    config = repo / CONFIG_FILE
    if config.is_file():
        m = re.search(r"benchmarks:\s*str\s*=\s*\"([^\"]*)\"", config.read_text("utf-8", "replace"))
        if m:
            chunks.append(m.group(1).replace(",", " "))
    return "\n".join(chunks)


_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def added_lines(repo: Path) -> list[tuple[str, int, str]]:
    """(path, line number, text) for every line this commit would add. Line 0 is the path
    itself for an untracked file."""
    out: list[tuple[str, int, str]] = []
    diff = git(repo, "diff", "HEAD", "--no-color", "--no-ext-diff", "-U0")
    path: str | None = None
    lineno = 0
    for raw in diff.splitlines():
        if raw.startswith("+++ "):
            target = raw[4:]
            path = target[2:] if target.startswith("b/") else None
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
            out.append((path, lineno, raw[1:]))
            lineno += 1
        elif raw.startswith(" "):
            lineno += 1
    for rel in _names(git(repo, "ls-files", "--others", "--exclude-standard", "-z")):
        out.append((rel, 0, rel))
        text = _read_text(repo / rel)
        if text is None:
            continue
        for i, line in enumerate(text.splitlines(), start=1):
            out.append((rel, i, line))
    return out


def leaks(repo: Path, db: Path) -> Report:
    report = Report()
    lines = added_lines(repo)
    notes: list[str] = []

    hits: set[tuple[str, int]] = set()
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
    if held:
        corpus = public_corpus(repo)
        tokens: set[str] = set()
        for sym in held:
            tokens |= symbol_variants(sym)
        short = {t for t in tokens if len(t) < 2}
        checked = sorted(t for t in tokens - short if not word_pattern(t).search(corpus))
        patterns = [word_pattern(t) for t in checked]
        for path, lineno, text in lines:
            if any(p.search(text) for p in patterns):
                hits.add((path, lineno))
        # No counts of the ledger's symbols in the output: how many there are is private too.
        notes.append(
            "장부 종목 검사함(seed·기본 비교 종목에 나오는 표기는 허용"
            + (", 한 글자 표기는 낱말 검색이 의미 없어 건너뜀" if short else "")
            + ")"
        )
    for path, lineno in sorted(hits):
        where = f"{path} (파일 이름)" if lineno == 0 else f"{path}:{lineno}"
        report.lines.append(f"실제 보유 종목 표기  {where}")

    secrets: set[tuple[str, int, str]] = set()
    for path, lineno, text in lines:
        for kind, pattern in SECRET_PATTERNS:
            if pattern.search(text):
                secrets.add((path, lineno, kind))
    for path, lineno, kind in sorted(secrets):
        report.lines.append(f"비밀 형태({kind})  {path}:{lineno}")

    report.ok = report.ok and not hits and not secrets
    report.summary = ", ".join(
        [
            f"보유 종목 표기 {len(hits)}곳",
            f"비밀 형태 {len(secrets)}곳",
            f"검사한 줄 {len(lines)}개",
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
