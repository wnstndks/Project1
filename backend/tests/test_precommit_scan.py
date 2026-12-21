"""`scripts/precommit_scan.py`: repository hygiene and the held-symbol / secret scan.

Every repository and ledger here is made under `tmp_path`; the real ledger is never opened.
Symbols are synthetic (AAA is "in the seed", ZZZ and YYY are "held only"). Secret shapes are
built by concatenation so this file does not trip the scan it tests.
"""

import contextlib
import importlib.util
import re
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
    assert "저장소 루트에 새 파일  h.json  (추적 안 됨)" in out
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


# --- ISSUE-093: what verifier 6 found the gate let through ---------------------------------
NO_DB = "no-ledger.db"


def _leaks(capsys, repo: Path, db: Path) -> tuple[int, str]:
    return _run(capsys, "leaks", "--repo", str(repo), "--db", str(db))


def test_093a_staged_new_file_in_the_root_fails(repo, capsys):
    _write(repo, "h.json", "{}\n")
    _git(repo, "add", "h.json")
    code, out = _run(capsys, "hygiene", "--repo", str(repo))
    assert code == 1
    assert "저장소 루트에 새 파일  h.json  (스테이지됨)" in out


def test_093a_file_moved_into_the_root_fails(repo, capsys):
    _git(repo, "mv", "backend/app/notes.py", "notes.py")
    code, out = _run(capsys, "hygiene", "--repo", str(repo))
    assert code == 1
    assert "저장소 루트에 새 파일  notes.py" in out


def test_093b_staged_new_file_named_after_a_held_symbol(repo, tmp_path, capsys):
    db = _ledger(tmp_path / "ledger" / "real.db", "ZZZ")
    _write(repo, "docs/mine_ZZZ.json", "{}\n")
    _git(repo, "add", "-A")
    code, out = _leaks(capsys, repo, db)
    assert code == 1
    assert "docs/mine_ZZZ.json (파일 이름)" in out


def test_093b_renamed_file_named_after_a_held_symbol(repo, tmp_path, capsys):
    db = _ledger(tmp_path / "ledger" / "real.db", "ZZZ")
    _git(repo, "mv", "backend/app/notes.py", "backend/app/ZZZ_notes.py")
    code, out = _leaks(capsys, repo, db)
    assert code == 1
    assert "backend/app/ZZZ_notes.py (파일 이름)" in out


@pytest.mark.parametrize(
    "rel",
    [
        "backend/asset_manager.db.bak",
        "backend/asset_manager.db.backup",
        "backend/copy.sqlite-wal",
        "backend/demo.sqlite-journal",
        "backend/data.db3",
        "backend/data.sqlite3.old",
        "backend/x.db~",
        "backend/.env~",
        "backend/.env-local",
        "backend/.envrc",
        "backend/prod.env",
        "backend/env.local",
        "frontend/env.production",
        "backend/.env.example.bak",
    ],
)
def test_093c_copies_of_databases_and_env_files_fail(repo, capsys, rel):
    _write(repo, rel, "x\n")
    _git(repo, "add", "-f", rel)
    code, out = _run(capsys, "hygiene", "--repo", str(repo))
    assert code == 1
    assert f"금지 파일  {rel}" in out


@pytest.mark.parametrize(
    "rel",
    [
        "backend/app/db/models.py",
        "docs/database.md",
        "docs/schema.dbml",
        "frontend/src/vite-env.d.ts",
        "frontend/src/env.ts",
        "backend/app/environment.py",
        "backend/.env.example",
    ],
)
def test_093c_ordinary_names_are_not_forbidden(rel):
    assert scan.forbidden_reason(rel) is None


_SECRETS_093 = {
    "scrypt": "AM_AUTH_PASSWORD_HASH='scrypt$"
    + "16384$8$1$"
    + "c2FsdHNhbHRzYWx0c2FsdA==$"
    + "aGFzaGhhc2hoYXNoaGFzaGhhc2g="
    + "'",
    "session": "AM_SESSION_" + "SECRET=" + "Qm9vZ3lQb3BCb29neVBvcEJvb2d5",
    "tunnel": "TUNNEL_" + "TOKEN: " + "ey" + "J" + "hIjoiMTIzNDU2Nzg5MGFiY2RlZiIsInQiOiJh",
    "openai": "key='" + "sk-" + "proj-" + "A1b2C3d4E5f6G7h8I9j0" + "'",
    "finnhub": "export AM_FINNHUB_API_" + "KEY=" + "c1a2b3c4d5e6f7g8h9i0",
    "custom-domain email": "AM_SEC_USER_AGENT=asset-app someone" + "@" + "example-family.kr",
    "yahoo.co.kr": "mail someone" + "@" + "yahoo.co.kr",
    "uppercase naver": "MAIL SOMEONE" + "@" + "NAVER.COM",
}


@pytest.mark.parametrize("kind", sorted(_SECRETS_093))
def test_093d_more_secret_shapes_are_reported_by_place_only(repo, tmp_path, capsys, kind):
    text = _SECRETS_093[kind]
    _write(repo, "docs/conf_new.md", f"a\n{text}\n")
    code, out = _leaks(capsys, repo, tmp_path / NO_DB)
    assert code == 1, out
    assert "docs/conf_new.md:2" in out
    assert text not in out


@pytest.mark.parametrize(
    "line",
    [
        "Co-Authored-By: Claude <noreply" + "@" + "anthropic.com>",
        "AM_SEC_USER_AGENT=asset-manager you" + "@" + "example.com",
        "test" + "@" + "example.invalid",
        "AM_SESSION_" + "SECRET=",
        "AM_SESSION_" + "SECRET=${AM_SESSION_SECRET}",
        "AM_AUTH_PASSWORD_" + "HASH=<hash_password 출력>",
        'PASSWORD = "test-only passphrase 0001"',
        "const STORAGE_KEY = 'asset-manager.currency'",
        "react" + "@" + "18.3.1 and openapi-typescript" + "@" + "7",
        "`AM_AUTH_PASSWORD_HASH=`·`AM_SESSION_SECRET=`",
    ],
)
def test_093d_placeholders_and_code_constants_pass(repo, tmp_path, capsys, line):
    _write(repo, "docs/conf_new.md", f"{line}\n")
    code, out = _leaks(capsys, repo, tmp_path / NO_DB)
    assert code == 0, out


def test_093e_new_image_is_listed_as_a_warning_and_not_read(repo, tmp_path, capsys):
    db = _ledger(tmp_path / "ledger" / "real.db", "ZZZ")
    (repo / "docs").mkdir(exist_ok=True)
    (repo / "docs" / "shot.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00ZZZ 1,234,567")
    (repo / "docs" / "report.pdf").write_bytes(b"%PDF-1.7 ZZZ")
    _git(repo, "add", "docs/report.pdf")  # staged new binaries are listed too
    code, out = _leaks(capsys, repo, db)
    assert code == 0, out  # a warning, not a failure: the content is not read
    assert "경고: 새 이미지·바이너리(내용은 읽지 않음, 직접 열어 확인)  docs/shot.png" in out
    assert "경고: 새 이미지·바이너리(내용은 읽지 않음, 직접 열어 확인)  docs/report.pdf" in out
    assert "경고: 새 이미지·바이너리 2개(직접 확인)" in _result(out)
    assert "ZZZ" not in out.replace("shot.png", "")


def test_093e_text_file_over_5mb_is_read_line_by_line(repo, tmp_path, capsys):
    db = _ledger(tmp_path / "ledger" / "real.db", "ZZZ")
    rows = 300_000
    _write(repo, "docs/big.csv", ("x," * 10 + "\n") * rows + "ZZZ,1\n")
    assert (repo / "docs" / "big.csv").stat().st_size > 5_000_000
    code, out = _leaks(capsys, repo, db)
    assert code == 1
    assert f"docs/big.csv:{rows + 1}" in out


def test_093f_an_underscore_word_in_the_seed_does_not_allow_the_symbol(repo, tmp_path, capsys):
    db = _ledger(tmp_path / "ledger" / "real.db", "NOTE")
    _write(repo, "backend/seed/load.py", 'DEMO = ["AAA"]\nSEED_NOTE = 1\n')
    _git(repo, "commit", "-qam", "seed identifier")
    _write(repo, "docs/x.md", "held NOTE 10\n")
    code, out = _leaks(capsys, repo, db)
    assert code == 1
    assert "docs/x.md:1" in out


def test_093f_a_symbol_followed_by_an_underscore_is_still_found(repo, tmp_path, capsys):
    db = _ledger(tmp_path / "ledger" / "real.db", "ZZZ")
    _write(repo, "docs/x.md", "ZZZ_position = 1\n")
    code, out = _leaks(capsys, repo, db)
    assert code == 1 and "docs/x.md:1" in out


def test_093g_no_powershell_variable_runs_into_korean_text():
    # "$n개" reads as a variable named "n개" in PowerShell; write "${n}개".
    ps1 = Path(__file__).resolve().parents[2] / "scripts" / "precommit.ps1"
    glued = re.compile(r"\$[A-Za-z_][A-Za-z0-9_]*[가-힣]")
    lines = ps1.read_text(encoding="utf-8-sig").splitlines()
    bad = [
        i
        for i, line in enumerate(lines, start=1)
        if not line.lstrip().startswith("#") and glued.search(line)
    ]
    assert bad == []


# --- ISSUE-103: what verifier 7 found ------------------------------------------------------
STAGED_TAG = "[스테이지된 내용: 작업 트리에서 지웠어도 커밋에 들어감]"


def test_103_n1_a_staged_line_deleted_from_the_working_tree_is_still_found(repo, tmp_path, capsys):
    db = _ledger(tmp_path / "ledger" / "real.db", "ZZZ")
    _write(repo, "docs/x.md", "held ZZZ 10\n")
    _git(repo, "add", "docs/x.md")
    _write(repo, "docs/x.md", "held nothing\n")
    code, out = _leaks(capsys, repo, db)
    assert code == 1
    assert f"실제 보유 종목 표기  docs/x.md:1  {STAGED_TAG}" in out
    assert "ZZZ" not in out


def test_103_n1_the_commit_takes_the_index_not_the_working_tree(repo, tmp_path):
    # Why the index has to be read: the same steps, then `git commit`, record the staged line.
    _write(repo, "docs/x.md", "held ZZZ 10\n")
    _git(repo, "add", "docs/x.md")
    _write(repo, "docs/x.md", "held nothing\n")
    _git(repo, "commit", "-qm", "what the index holds")
    committed = subprocess.run(
        ["git", "-C", str(repo), "show", "HEAD:docs/x.md"], capture_output=True, check=True
    ).stdout.decode("utf-8")
    assert committed.splitlines() == ["held ZZZ 10"]


def test_103_n1_an_unstaged_line_is_found_without_the_staged_tag(repo, tmp_path, capsys):
    db = _ledger(tmp_path / "ledger" / "real.db", "ZZZ")
    _write(repo, "backend/app/notes.py", "line one\nline two\nZZZ\n")
    code, out = _leaks(capsys, repo, db)
    assert code == 1
    assert "backend/app/notes.py:3" in out and STAGED_TAG not in out


def test_103_n2_a_changed_tracked_image_is_listed(repo, tmp_path, capsys):
    db = _ledger(tmp_path / "ledger" / "real.db", "ZZZ")
    icon = repo / "frontend" / "public" / "icon.png"
    icon.parent.mkdir(parents=True)
    icon.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00clean")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "icon")
    icon.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00ZZZ 1,234,567")
    code, out = _leaks(capsys, repo, db)
    assert code == 0, out  # a warning: images are not read
    line = "경고: 바뀐 이미지·바이너리·NUL 포함 파일(내용은 읽지 않음, 직접 열어 확인)"
    assert f"{line}  frontend/public/icon.png" in out
    assert "경고: 바뀐 이미지·바이너리 1개(직접 확인)" in _result(out)


def test_103_n3_a_new_utf16_file_is_decoded_and_named(repo, tmp_path, capsys):
    db = _ledger(tmp_path / "ledger" / "real.db", "ZZZ")
    (repo / "docs").mkdir(exist_ok=True)
    (repo / "docs" / "log.txt").write_bytes("first\r\nheld ZZZ 10 shares\r\n".encode("utf-16"))
    code, out = _leaks(capsys, repo, db)
    assert code == 1
    assert "docs/log.txt:2" in out
    assert "경고: UTF-16 글 파일(PowerShell 5.1 `>` 출력일 수 있음, 내용은 풀어서 검사함)" in out
    assert "경고: UTF-16 글 파일 1개" in _result(out)
    assert "새 이미지·바이너리" not in out


def test_103_n3_utf16_big_endian_too(repo, tmp_path, capsys):
    db = _ledger(tmp_path / "ledger" / "real.db", "ZZZ")
    (repo / "docs").mkdir(exist_ok=True)
    (repo / "docs" / "be.txt").write_bytes(b"\xfe\xff" + "ZZZ\n".encode("utf-16-be"))
    code, out = _leaks(capsys, repo, db)
    assert code == 1 and "docs/be.txt:1" in out


def test_103_n4_a_tracked_file_rewritten_as_utf16_is_decoded(repo, tmp_path, capsys):
    db = _ledger(tmp_path / "ledger" / "real.db", "ZZZ")
    notes = repo / "backend" / "app" / "notes.py"
    notes.write_bytes("held ZZZ 10\r\n".encode("utf-16"))
    code, out = _leaks(capsys, repo, db)
    assert code == 1
    assert "backend/app/notes.py:1" in out
    assert "UTF-16 글 파일 1개" in _result(out)
    _git(repo, "add", "backend/app/notes.py")  # staged: the index blob is decoded as well
    notes.write_text("clean\n", encoding="utf-8")
    code, out = _leaks(capsys, repo, db)
    assert code == 1
    assert f"backend/app/notes.py:1  {STAGED_TAG}" in out


def test_103_n5_a_tracked_text_file_that_gains_a_nul_byte_is_listed(repo, tmp_path, capsys):
    db = _ledger(tmp_path / "ledger" / "real.db", "ZZZ")
    _write(repo, "docs/t.csv", "a,b\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "csv")
    (repo / "docs" / "t.csv").write_bytes(b"a,b\n\x00\nZZZ,10\n")
    code, out = _leaks(capsys, repo, db)
    assert "바뀐 이미지·바이너리·NUL 포함 파일(내용은 읽지 않음, 직접 열어 확인)  docs/t.csv" in out
    assert "ZZZ" not in out


_SECRETS_103 = {
    "n6 lower-case quoted json key": '{"session_'
    + 'secret": "'
    + "Qm9vZ3lQb3BCb29neVBvcEJvb2d5UG9w"
    + '"}',
    "n7 spaces around =": "AM_SESSION_" + "SECRET = " + "Qm9vZ3lQb3BCb29neVBvcEJvb2d5UG9w",
    "n7 yaml": "  api_" + "key: " + "c1a2b3c4d5e6f7g8h9i0",
    "n10 google": "maps: " + "AI" + "za" + "SyA1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q",
    "n11 slack": "slack " + "xo" + "xb-" + "123456789012-1234567890123-AbCdEfGhIjKl",
}


@pytest.mark.parametrize("kind", sorted(_SECRETS_103))
def test_103_more_secret_shapes(repo, tmp_path, capsys, kind):
    text = _SECRETS_103[kind]
    _write(repo, "docs/conf_new.md", f"a\n{text}\n")
    code, out = _leaks(capsys, repo, tmp_path / NO_DB)
    assert code == 1, out
    assert "docs/conf_new.md:2" in out
    assert text not in out


@pytest.mark.parametrize(
    "line",
    [
        # code constants: a sentence, a dotted name, an attribute, a word, a number
        'PASSWORD = "test-only passphrase 0001"',
        "STORAGE_KEY = 'asset-manager.currency'",
        '"cache_key": "fundamentals:held"',
        "api_key = settings.anthropic_api_key",
        "MAX_TOKENS = 4096",
        "session_secret: str = Field(default='', repr=False)",
        # prose and test fixtures already in the repository
        "`AM_AUTH_PASSWORD_" + "HASH: non-numeric` 오류",
        "'TUNNEL_" + "TOKEN=fake-token-value',",
        "ROOM1_PASSWORD_" + "HASH='stale-duplicate'",
        "`verify-L8\\pages390\\home" + "@" + "390.png`",
    ],
)
def test_103_code_constants_prose_and_fixtures_pass(repo, tmp_path, capsys, line):
    _write(repo, "docs/conf_new.md", f"{line}\n")
    code, out = _leaks(capsys, repo, tmp_path / NO_DB)
    assert code == 0, out


@pytest.mark.parametrize("rel", ["backend/dump.sql", "backup/ledger.sql.gz", "x.SQL"])
def test_103_sql_dumps_are_forbidden(rel):
    assert scan.forbidden_reason(rel) == "SQL 덤프(.sql)"


def test_103_sql_named_things_that_are_not_dumps_pass():
    assert scan.forbidden_reason("backend/app/db/sqlalchemy_types.py") is None
    assert scan.forbidden_reason("docs/sql-notes.md") is None


# --- ISSUES.md section structure ------------------------------------------------------------


def _issue(number: int, *fields: str, title: str = "제목") -> str:
    lines = [f"### [ISSUE-{number:03d}] {title}"]
    lines += [f"- {f}: 내용" for f in fields]
    return "\n".join(lines) + "\n"


FULL = ("현상", "원인", "근거", "해결", "검증")
HEADER = "# ISSUES\n\n## 상태 요약\n- 해결: 이 줄은 절 밖이라 세지 않는다\n\n"


def test_issues_well_formed_sections_pass():
    text = (
        HEADER
        + _issue(1, *FULL)
        + "\n"
        + _issue(2, "현상(스크래치, 합성 티커)", "원인(가설)", "근거", "메모", "해결", "검증")
        + "\n"
        + _issue(7, *FULL)
    )
    assert scan.issues_structure_problems(text) == []


def test_issues_a_fix_line_pushed_under_the_next_section():
    # The ISSUE-089/090 slip: an edit put the next heading before the 검증 line.
    text = (
        _issue(89, "현상", "원인", "근거", "해결")
        + _issue(90, "현상", "원인", "근거")
        + "- 검증: 089의 검증\n- 해결: 미정.\n- 검증: 미확인.\n"
    )
    assert scan.issues_structure_problems(text) == [
        "ISSUES.md 절 구조: ISSUE-089 검증 줄 0개",
        "ISSUES.md 절 구조: ISSUE-090 검증 줄 2개",
    ]


def test_issues_two_verification_lines():
    text = _issue(5, *FULL, "검증")
    assert scan.issues_structure_problems(text) == ["ISSUES.md 절 구조: ISSUE-005 검증 줄 2개"]


def test_issues_numbers_out_of_order_and_repeated():
    text = _issue(3, *FULL) + _issue(2, *FULL) + _issue(3, *FULL)
    assert scan.issues_structure_problems(text) == [
        "ISSUES.md 절 구조: ISSUE-002이 ISSUE-003 뒤에 있음(번호 역순)",
        "ISSUES.md 절 구조: ISSUE-003 번호 중복",
    ]


def test_issues_lines_in_the_wrong_order():
    text = _issue(4, "현상", "원인", "근거", "검증", "해결")
    assert scan.issues_structure_problems(text) == [
        "ISSUES.md 절 구조: ISSUE-004 줄 순서 현상→원인→근거→검증→해결"
    ]


def test_issues_a_numbered_fix_line_is_not_a_fix_line():
    # "- 해결 1차(…):" is not "- 해결:" or "- 해결(…):"; such a section needs one 해결 line.
    text = _issue(50, "현상", "원인", "근거", "해결 1차(리드 결정)", "해결 2차", "검증")
    assert scan.issues_structure_problems(text) == ["ISSUES.md 절 구조: ISSUE-050 해결 줄 0개"]


def test_issues_exceptions_are_only_october_sections():
    assert set(scan.ISSUES_FORMAT_EXCEPTIONS) <= {39, 40}
    assert all(reason.startswith("2026-10-") for reason in scan.ISSUES_FORMAT_EXCEPTIONS.values())


def test_hygiene_fails_on_a_malformed_issues_file(repo, capsys):
    _write(repo, "docs/dev/ISSUES.md", _issue(1, *FULL) + _issue(2, "현상", "원인", "근거", "해결"))
    code, out = _run(capsys, "hygiene", "--repo", str(repo))
    assert code == 1
    assert "ISSUES.md 절 구조: ISSUE-002 검증 줄 0개" in out
    assert "ISSUES.md 절 구조 위반 1개" in _result(out)


def test_hygiene_without_an_issues_file_says_it_skipped(repo, capsys):
    code, out = _run(capsys, "hygiene", "--repo", str(repo))
    assert code == 0
    assert "ISSUES.md 없음(절 구조 검사 건너뜀)" in _result(out)


# --- ISSUE-119: heads in another shape, other encodings, the staged version ------------------
ISSUES = "docs/dev/ISSUES.md"
HEAD_SHAPE = "머리 모양이 다름(### [ISSUE-번호] 제목)"


@pytest.mark.parametrize(
    "head",
    [
        "### ISSUE-002 대괄호 없음",
        "## [ISSUE-002] 두 단계",
        "#### [ISSUE-002] 네 단계",
        "###  [ISSUE-002] 빈칸 두 개",
        "###[ISSUE-002] 빈칸 없음",
        " ### [ISSUE-002] 들여씀",
        "### [ISSUE‑002] 다른 하이픈",
        "### [ISSUE–002] 다른 하이픈",
        "### [ISSUE 002] 하이픈 없음",
        "### [issue-002] 소문자",
        "### [ISSUE-002]",
        "### [ISSUE-2] 두 자리 모자람",
    ],
)
def test_119_a_head_in_another_shape_is_a_problem(head):
    # Full fields under it too: the shape alone is refused.
    text = _issue(1, *FULL) + head + "\n" + "".join(f"- {f}: 내용\n" for f in FULL)
    assert scan.issues_structure_problems(text) == [
        f"ISSUES.md 절 구조: 7번째 줄 {HEAD_SHAPE}",
    ]


def test_119_other_headings_and_mentions_are_not_heads():
    text = HEADER + _issue(1, *FULL) + "## 다음 할 일(ISSUE-001 뒤)\n- ISSUE-001 참고\n[ISSUE-1]\n"
    assert scan.issues_structure_problems(text) == []


@pytest.mark.parametrize("text", ["", "# ISSUES\n\n## 상태 요약\n"])
def test_119_a_file_without_sections_is_a_problem(text):
    assert scan.issues_structure_problems(text) == ["ISSUES.md 절 구조: 절이 0개"]


def test_119_an_exception_covers_two_causes_only():
    assert scan.issues_structure_problems(_issue(39, "현상", "원인", "원인", *FULL[2:])) == []
    assert len(scan.issues_structure_problems(_issue(39, "현상"))) == 4


@pytest.mark.parametrize("encoding", ["utf-8-sig", "utf-16", "utf-16-be"])
def test_119_bom_and_utf16_files_are_read(repo, capsys, encoding):
    path = _write(repo, ISSUES, "")
    bom = b"\xfe\xff" if encoding == "utf-16-be" else b""
    path.write_bytes(bom + (_issue(1, *FULL) + _issue(2, *FULL)).encode(encoding))
    code, out = _run(capsys, "hygiene", "--repo", str(repo))
    assert code == 0, out
    path.write_bytes(bom + (_issue(1, "현상") + _issue(2, *FULL)).encode(encoding))
    code, out = _run(capsys, "hygiene", "--repo", str(repo))
    assert code == 1 and "ISSUE-001 검증 줄 0개" in out


def test_119_the_staged_version_is_checked_as_well(repo, capsys):
    good = _issue(1, *FULL)
    _write(repo, ISSUES, good)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "issues")
    _write(repo, ISSUES, good + _issue(2, "현상", "원인", "근거", "해결"))
    _git(repo, "add", ISSUES)
    _write(repo, ISSUES, good + _issue(2, *FULL))
    code, out = _run(capsys, "hygiene", "--repo", str(repo))
    assert code == 1
    assert "ISSUES.md 절 구조: ISSUE-002 검증 줄 0개  [스테이지된 내용]" in out
    _git(repo, "add", ISSUES)
    code, out = _run(capsys, "hygiene", "--repo", str(repo))
    assert code == 0, out


def test_119_a_fault_already_committed_and_now_fixed_passes_before_it_is_staged(repo, capsys):
    _write(repo, ISSUES, _issue(1, "현상"))
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "broken")
    _write(repo, ISSUES, _issue(1, *FULL))
    code, out = _run(capsys, "hygiene", "--repo", str(repo))
    assert code == 0, out


def test_119_a_deleted_issues_file_fails(repo, capsys):
    path = _write(repo, ISSUES, _issue(1, *FULL))
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "issues")
    path.unlink()
    code, out = _run(capsys, "hygiene", "--repo", str(repo))
    assert code == 1 and "ISSUES.md 절 구조: 파일이 지워짐" in out


def test_119_the_repository_file_is_in_shape():
    path = Path(__file__).resolve().parents[2] / ISSUES
    assert scan.issues_structure_problems(path.read_text(encoding="utf-8")) == []


# --- ISSUE-133: heads in Korean words, fields without words ----------------------------------


@pytest.mark.parametrize(
    "head",
    ["### 이슈 3", "### 이슈 3 제목", "## 이슈-003 제목", "###이슈3", "### 3. 제목", "#### 메모"],
)
def test_133_a_head_in_other_words_is_a_problem(head):
    text = _issue(1, *FULL) + head + "\n" + "".join(f"- {f}: 내용\n" for f in FULL)
    assert scan.issues_structure_problems(text) == [
        f"ISSUES.md 절 구조: 7번째 줄 {HEAD_SHAPE}",
    ]


@pytest.mark.parametrize("field_name", FULL)
@pytest.mark.parametrize("rest", ["", "   ", " —", " .", "\n", "\n  - ", "\n- 메모: 다른 줄"])
def test_133_a_field_without_words_is_a_problem(field_name, rest):
    text = _issue(1, *FULL).replace(f"- {field_name}: 내용", f"- {field_name}:{rest}")
    text += _issue(2, *FULL)
    assert scan.issues_structure_problems(text) == [
        f"ISSUES.md 절 구조: ISSUE-001 {field_name} 줄이 비어 있음",
    ]


@pytest.mark.parametrize(
    "rest", [" 미확인.", "\n  - 아래 줄에 적음", "\n\n  - 빈 줄 뒤", "\n  ```\n  code\n  ```"]
)
def test_133_words_after_the_colon_or_below_it_are_enough(rest):
    for field_name in FULL:
        text = _issue(1, *FULL).replace(f"- {field_name}: 내용", f"- {field_name}(메모):{rest}")
        assert scan.issues_structure_problems(text) == []


def test_133_the_gate_fails_on_an_empty_verification_line(repo, capsys):
    _write(repo, ISSUES, _issue(1, *FULL[:4]) + "- 검증:\n")
    code, out = _run(capsys, "hygiene", "--repo", str(repo))
    assert code == 1 and "ISSUE-001 검증 줄이 비어 있음" in out
    assert "ISSUES.md 절 구조 위반 1개" in _result(out)
