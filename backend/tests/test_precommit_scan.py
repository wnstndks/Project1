"""`scripts/precommit_scan.py`: repository hygiene and the held-symbol / secret scan.

Every repository and ledger here is made under `tmp_path`; the real ledger is never opened.
Symbols are synthetic (AAA is "in the seed", ZZZ and YYY are "held only"). Secret shapes are
built by concatenation so this file does not trip the scan it tests.
"""

import contextlib
import importlib.util
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "precommit_scan.py"
_spec = importlib.util.spec_from_file_location("precommit_scan_script", SCRIPT)
scan = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = scan
_spec.loader.exec_module(scan)


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def _write(repo: Path, rel: str, text: str) -> Path:
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "test@example.invalid")
    _git(root, "config", "user.name", "test")
    _git(root, "config", "core.autocrlf", "false")
    _write(root, ".gitignore", "*.db\n.env\n.env.*\n!.env.example\nbackend/artifacts/\n")
    _write(root, "README.md", "demo\n")
    _write(root, "backend/seed/load.py", 'DEMO = ["AAA", "BTC-USD"]\n')
    _write(root, "backend/app/notes.py", "line one\nline two\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "init")
    return root


def _ledger(path: Path, *symbols: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(path)) as conn:
        conn.execute("CREATE TABLE transactions (id INTEGER PRIMARY KEY, symbol TEXT)")
        conn.executemany("INSERT INTO transactions (symbol) VALUES (?)", [(s,) for s in symbols])
        conn.commit()
    return path


def _run(capsys, *argv: str) -> tuple[int, str]:
    code = scan.main(list(argv))
    return code, capsys.readouterr().out


def _result(out: str) -> str:
    return [line for line in out.splitlines() if line.startswith("RESULT ")][-1]


# --- hygiene -------------------------------------------------------------------------------


def test_clean_tree_passes(repo, capsys):
    code, out = _run(capsys, "hygiene", "--repo", str(repo))
    assert code == 0
    assert _result(out).startswith("RESULT ok")


def test_untracked_file_in_the_root_fails_and_nested_new_files_are_listed(repo, capsys):
    _write(repo, "h.json", "{}\n")
    _write(repo, "docs/dev/NEW.md", "new\n")
    code, out = _run(capsys, "hygiene", "--repo", str(repo))
    assert code == 1
    assert "저장소 루트에 추적 안 된 파일  h.json" in out
    assert "  docs/dev/NEW.md" in out  # listed, not a failure by itself
    assert "루트의 새 파일 1개" in _result(out)


def test_nested_new_file_alone_passes(repo, capsys):
    _write(repo, "docs/dev/NEW.md", "new\n")
    code, out = _run(capsys, "hygiene", "--repo", str(repo))
    assert code == 0, out
    assert "추적 안 된 새 파일 1개" in out


@pytest.mark.parametrize(
    "rel",
    [
        "backend/asset_manager.db",
        "demo.db",
        "backend/.env",
        "deploy/.env",
        "frontend/.env.local",
        "backend/artifacts/global/model.joblib",
    ],
)
def test_forced_add_of_a_forbidden_file_fails(repo, capsys, rel):
    _write(repo, rel, "x\n")
    _git(repo, "add", "-f", rel)
    code, out = _run(capsys, "hygiene", "--repo", str(repo))
    assert code == 1
    assert f"금지 파일  {rel}" in out


def test_env_example_is_allowed(repo, capsys):
    _write(repo, "backend/.env.example", "AM_SOMETHING=\n")
    _write(repo, "deploy/.env.example", "X=\n")
    _git(repo, "add", "-A")
    code, out = _run(capsys, "hygiene", "--repo", str(repo))
    assert code == 0, out


def test_forbidden_reason_table():
    assert scan.forbidden_reason("x/y/real.db") is not None
    assert scan.forbidden_reason("real.db-wal") is not None
    assert scan.forbidden_reason("a/.env") is not None
    assert scan.forbidden_reason("a/.env.production") is not None
    assert scan.forbidden_reason("a/.env.example") is None
    assert scan.forbidden_reason("backend/artifacts/x") is not None
    assert scan.forbidden_reason("frontend/artifacts/x") is None
    assert scan.forbidden_reason("docs/database.md") is None


# --- held symbols --------------------------------------------------------------------------


def test_held_symbol_in_a_new_file_is_reported_by_place_only(repo, tmp_path, capsys):
    db = _ledger(tmp_path / "ledger" / "real.db", "AAA", "ZZZ")
    _write(repo, "backend/app/new_module.py", "x = 1\nsym = 'ZZZ'\nok = 'AAA'\n")
    code, out = _run(capsys, "leaks", "--repo", str(repo), "--db", str(db))
    assert code == 1
    assert "backend/app/new_module.py:2" in out
    assert "backend/app/new_module.py:3" not in out  # AAA is in the seed
    assert "ZZZ" not in out  # the symbol itself is never printed
    assert "보유 종목 표기 1곳" in _result(out)


def test_held_symbol_in_an_added_line_of_a_tracked_file(repo, tmp_path, capsys):
    db = _ledger(tmp_path / "ledger" / "real.db", "ZZZ")
    _write(repo, "backend/app/notes.py", "line one\nline two\nnew ZZZ line\n")
    code, out = _run(capsys, "leaks", "--repo", str(repo), "--db", str(db))
    assert code == 1
    assert "backend/app/notes.py:3" in out
    assert "ZZZ" not in out
    # staged changes count too
    _git(repo, "add", "backend/app/notes.py")
    code, out = _run(capsys, "leaks", "--repo", str(repo), "--db", str(db))
    assert code == 1 and "backend/app/notes.py:3" in out


def test_whole_words_only(repo, tmp_path, capsys):
    db = _ledger(tmp_path / "ledger" / "real.db", "ZZZ")
    _write(repo, "backend/app/new_module.py", "ZZZZ xZZZ ZZZ9 zzz\n")
    code, out = _run(capsys, "leaks", "--repo", str(repo), "--db", str(db))
    assert code == 0, out


def test_coin_pair_is_also_found_by_its_base(repo, tmp_path, capsys):
    db = _ledger(tmp_path / "ledger" / "real.db", "KRW-YYY", "BTC-USD")
    _write(repo, "docs/x.md", "held YYY\nBTC is in the seed\n")
    code, out = _run(capsys, "leaks", "--repo", str(repo), "--db", str(db))
    assert code == 1
    assert "docs/x.md:1" in out and "docs/x.md:2" not in out
    assert "YYY" not in out


def test_file_name_with_a_held_symbol(repo, tmp_path, capsys):
    db = _ledger(tmp_path / "ledger" / "real.db", "ZZZ")
    _write(repo, "docs/mine_ZZZ.json", "{}\n")
    code, out = _run(capsys, "leaks", "--repo", str(repo), "--db", str(db))
    assert code == 1
    assert "(파일 이름)" in out
    assert "ZZZ" not in out.replace("mine_ZZZ", "")  # only the path itself carries it


def test_missing_ledger_is_skipped_and_said_so(repo, tmp_path, capsys):
    _write(repo, "docs/x.md", "ZZZ\n")
    code, out = _run(capsys, "leaks", "--repo", str(repo), "--db", str(tmp_path / "nope.db"))
    assert code == 0
    assert "티커 검사 건너뜀" in _result(out)


def test_unreadable_ledger_fails_closed(repo, tmp_path, capsys):
    bad = tmp_path / "ledger" / "broken.db"
    bad.parent.mkdir(parents=True)
    bad.write_bytes(b"not a database at all" * 100)
    code, out = _run(capsys, "leaks", "--repo", str(repo), "--db", str(bad))
    assert code == 1
    assert "장부 읽기 실패" in _result(out)


def test_ledger_is_opened_read_only(tmp_path):
    db = _ledger(tmp_path / "ledger" / "real.db", "ZZZ")
    before = db.read_bytes()
    assert scan.held_symbols(db) == {"ZZZ"}
    assert db.read_bytes() == before
    assert not (db.parent / "real.db-wal").exists()


# --- secrets -------------------------------------------------------------------------------

_SECRETS = {
    "anthropic": "key = '" + "sk-" + "ant-" + "api03-" + "A1b2C3d4E5f6G7h8" + "'",
    "aws": "AWS=" + "AKIA" + "ABCDEFGHIJKLMNOP",
    "pem": "-----BEGIN " + "RSA PRIVATE KEY-----",
    "email": "contact: someone.real" + "@" + "gmail.com",
    "github": "token " + "ghp_" + "a" * 36,
}


@pytest.mark.parametrize("kind", sorted(_SECRETS))
def test_secret_shapes_are_reported_by_place_only(repo, tmp_path, capsys, kind):
    text = _SECRETS[kind]
    _write(repo, "backend/app/conf_new.py", f"a = 1\n{text}\n")
    code, out = _run(capsys, "leaks", "--repo", str(repo), "--db", str(tmp_path / "nope.db"))
    assert code == 1
    assert "backend/app/conf_new.py:2" in out
    assert text not in out
    assert "비밀 형태 1곳" in _result(out)


def test_harmless_addresses_and_the_scanner_itself_pass(repo, tmp_path, capsys):
    _write(repo, "docs/y.md", "noreply@anthropic.com\ntest@example.invalid\n")
    _write(repo, "backend/scripts/precommit_scan.py", SCRIPT.read_text(encoding="utf-8"))
    code, out = _run(capsys, "leaks", "--repo", str(repo), "--db", str(tmp_path / "nope.db"))
    assert code == 0, out


def test_empty_ledger_says_there_was_nothing_to_check(repo, tmp_path, capsys):
    db = _ledger(tmp_path / "ledger" / "empty.db")
    code, out = _run(capsys, "leaks", "--repo", str(repo), "--db", str(db))
    assert code == 0
    assert "티커 검사 대상 없음" in _result(out)


def test_result_line_does_not_count_the_ledger(repo, tmp_path, capsys):
    # How many symbols the real ledger holds is private as well: no count of them is printed.
    db = _ledger(tmp_path / "ledger" / "real.db", "ZZZ", "YYY", "XXQ", "AAA", "WWV")
    code, out = _run(capsys, "leaks", "--repo", str(repo), "--db", str(db))
    assert code == 0, out
    assert "5개" not in out and "4개" not in out
